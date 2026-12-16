"""Interpret the preexisting SDL/TIG welcome receipt; no display or input calls."""

import re
import time


# SDL release-3.4.8, src/events/SDL_events.c:536-566,579-592,919-947.
WINDOW = re.compile(rb"SDL EVENT: (SDL_EVENT_WINDOW_[A-Z_]+) "
                    rb"\(timestamp=(\d+) windowid=(\d+) event=\1 data1=-?\d+ data2=-?\d+\)")
KEY = re.compile(rb"SDL EVENT: (SDL_EVENT_KEY_DOWN|SDL_EVENT_KEY_UP) \(timestamp=(\d+) windowid=(\d+) "
                 rb"which=\d+ state=(pressed|released) repeat=(true|false) scancode=(\d+) keycode=(\d+) mod=0x[0-9a-fA-F]+\)")
LIFECYCLE = {b"SHOWN", b"HIDDEN", b"DESTROYED", b"MINIMIZED", b"FOCUS_GAINED", b"FOCUS_LOST"}


def events(log):
    """Yield only supported receipt evidence from complete pinned-format log lines."""
    if not log.endswith(b"\n"):
        raise ValueError("partial SDL log boundary")
    for line in log.split(b"\n")[:-1]:
        if b"SDL EVENT:" in line and not line.startswith(b"SDL EVENT: "):
            raise ValueError("unrecognized SDL log prefix")
        if line.startswith(b"SDL EVENT: SDL_EVENT_WINDOW_"):
            event = WINDOW.fullmatch(line)
            if not event:
                raise ValueError("unrecognized SDL window event")
            name, timestamp, window = event.groups()
            yield name.removeprefix(b"SDL_EVENT_WINDOW_"), int(timestamp), int(window), False
        elif line.startswith(b"SDL EVENT: SDL_EVENT_KEY_"):
            event = KEY.fullmatch(line)
            if not event:
                raise ValueError("unrecognized SDL keyboard event")
            name, timestamp, window, state, repeat, scan, key = event.groups()
            down = name == b"SDL_EVENT_KEY_DOWN"
            if down != (state == b"pressed"):
                raise ValueError("inconsistent SDL keyboard event")
            yield (b"KEY_DOWN" if down else b"KEY_UP"), int(timestamp), int(window), (
                (repeat, scan, key) == (b"false", b"41", b"27"))
        elif line.startswith(b"SDL EVENT:") and b" (" not in line and (
                b"SDL_EVENT_WINDOW_FOCUS_GAINED".startswith(line.removeprefix(b"SDL EVENT: "))
                or b"SDL_EVENT_KEY_DOWN".startswith(line.removeprefix(b"SDL EVENT: "))):
            raise ValueError("truncated SDL evidence")


MS = 1_000_000
FRESH = 500 * MS


def validated_pings(rows, start):
    """TIG stamps each menu iteration before the SDL pump, in truncated SDL ms."""
    previous_raw, previous_ping = 0, 0
    for row in rows:
        raw, ping = row.get("raw_ns"), row.get("ping")
        if row.get("event_logging") != 1 or row.get("tick_start") != start:
            raise ValueError("SDL clock epoch or logging changed")
        if row.get("menu") != 2 or row.get("invite") not in (0, 1):
            raise ValueError("unverified menu state")
        if type(raw) is not int or raw <= previous_raw or type(ping) is not int or not 0 < ping < 2**32:
            raise ValueError("missing ping or invalid observer clock")
        if ping < previous_ping or ping * MS > raw - start:
            raise ValueError("TIG ping decreased or led the SDL clock")
        previous_raw, previous_ping = raw, ping
        yield ping


def prepare(receipt, log, samples):
    """Prove logging, clock and this one SDL window before spending the one send."""
    sample = samples[-1] if samples else None
    if not sample or sample.get("menu") != 2 or sample.get("invite") != 1:
        raise ValueError("no fresh welcome flag before Escape")
    start, now = sample.get("tick_start"), sample.get("raw_ns")
    receipt["logging_enabled"] = sample.get("event_logging") == 1
    if not receipt["logging_enabled"] or not start or not now or start >= now:
        raise ValueError("SDL clock or logging is unavailable")
    shown, focused = set(), None
    for name, elapsed, window, _ in events(log):
        if name not in LIFECYCLE:
            continue
        if not window or not 0 < elapsed <= now - start:
            raise ValueError("unverified SDL window clock before Escape")
        if name == b"SHOWN":
            shown.add(window)
        elif name == b"FOCUS_GAINED":
            focused = window
        elif focused == window:
            focused = None
    if shown != {focused} or focused is None:
        raise ValueError("no unique shown and focused SDL window before Escape")
    receipt["sdl_window"] = focused
    recent = [row for row in samples if row["raw_ns"] > now - FRESH]
    pings = list(validated_pings(recent, start))
    if len(set(pings)) < 2 or any(row["raw_ns"] - start - ping * MS >= FRESH
                                 for row, ping in zip(recent, pings)):
        raise ValueError("no fresh advancing TIG ping before Escape")
    receipt["ping_before_send_ms"] = pings[-1]
    # At the actual send, both observations must still be inside the gate.
    earlier = max(row["raw_ns"] for row in recent if row["ping"] != pings[-1])
    return log, start, sample, earlier, len(samples) - 1


def read_keys(receipt, log, prefix, start, end):
    """Log silence is never evidence that the game loop is alive."""
    if not log.startswith(prefix):
        raise ValueError("SDL log prefix changed")
    for name, elapsed, window, escape in events(log[len(prefix):] or b"\n"):
        if name in LIFECYCLE:
            raise ValueError("SDL window or focus changed during dismissal")
        if window != receipt["sdl_window"]:
            if name in {b"KEY_DOWN", b"KEY_UP", b"EXPOSED"}:
                raise ValueError("unverified SDL window during dismissal")
            continue
        if not 0 < elapsed <= end - start:
            raise ValueError("SDL event is outside the verified sample boundary")
        if name not in {b"KEY_DOWN", b"KEY_UP"}:
            continue
        if elapsed <= receipt["send_raw_ns"] - start or not escape:
            raise ValueError("buffered, repeated or unexpected keyboard input")
        if name == b"KEY_DOWN" and "escape_sdl_ns" not in receipt:
            receipt["escape_sdl_ns"] = elapsed
        elif (name == b"KEY_UP" and receipt.get("escape_sdl_ns", elapsed + 1) <= elapsed
              and "key_up_sdl_ns" not in receipt):
            receipt["key_up_sdl_ns"] = elapsed
        else:
            raise ValueError("ambiguous Escape receipt")


def classify(receipt, log, baseline, samples, deadline, rendered):
    prefix, start, before, _, index = baseline
    send, returned = receipt["send_raw_ns"], receipt["return_raw_ns"]
    now = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    if rendered is None:
        boundary = deadline
        if not deadline <= now < deadline + FRESH:
            raise ValueError("missed the menu timeout evidence boundary")
    else:
        boundary = rendered
        if not returned < rendered <= now < deadline:
            raise ValueError("visual menu confirmation exceeded the deadline")
    # Post-deadline samples can never make a stalled loop alive or clear the invite.
    # Truncate after the first excluded sample; don't cherry-pick later rows.
    rows = []
    for row in samples[index:]:
        if type(row.get("raw_ns")) is not int:
            raise ValueError("invalid observer clock")
        if row["raw_ns"] >= boundary:
            break
        rows.append(row)
    if not rows or rows[0] != before:
        raise ValueError("missing observer baseline")
    pings = list(validated_pings(rows, start))
    end = rows[-1]["raw_ns"]
    if not receipt.get("command_ok") or not start < send <= returned < end or not 0 < boundary - end < FRESH:
        raise ValueError("unverified dismissal sample boundary")
    if any(b["raw_ns"] - a["raw_ns"] >= FRESH for a, b in zip(rows, rows[1:])):
        raise ValueError("observer gap during dismissal")

    cleared = next((row["raw_ns"] for row in rows if not row["invite"]), None)
    if cleared is not None and (cleared <= send or any(r["invite"] for r in rows if r["raw_ns"] > cleared)):
        raise ValueError("inconsistent welcome transition")
    after = sorted({ping for ping in pings if ping * MS > returned - start})
    read_keys(receipt, log, prefix, start, end)
    event = receipt.get("escape_sdl_ns")
    threshold = event if event else returned - start
    alive = boundary - start - pings[-1] * MS < FRESH and len({p for p in pings if p * MS > threshold}) >= 2
    receipt.update(invite_cleared=cleared is not None, invite_cleared_raw_ns=cleared,
                   pings_after_return=len(after), ping_first_after_return_ms=after[0] if after else None,
                   ping_last_ms=pings[-1], ping_gap_max_ms=max(b - a for a, b in zip(pings, pings[1:])),
                   alive_at_end=alive)
    if cleared is not None:
        if not event or event >= cleared - start or rendered is None:
            raise ValueError("no confirmed Escape before visual dismissal within the deadline")
        return "received_dismissed"  # Caller already verified the rendered menu.
    if rendered is not None:
        raise ValueError("welcome still open")
    if not alive:
        receipt.update(thread_state=rows[-1].get("thread_state"), syscall=rows[-1].get("syscall"))
        return "loop_not_alive"
    return "received_not_dismissed" if event else "no_confirmed_receipt"


def observe(receipt, log, baseline, samples, *, deadline_raw_ns, rendered_raw_ns=None):
    """Re-evaluate complete evidence; never retain a tentative success or raw log."""
    receipt["outcome"] = "inconclusive"
    for field in ("escape_sdl_ns", "key_up_sdl_ns", "reason", "invite_cleared", "invite_cleared_raw_ns",
                  "pings_after_return", "ping_first_after_return_ms", "ping_last_ms", "ping_gap_max_ms",
                  "alive_at_end"):
        receipt.pop(field, None)
    try:
        receipt["outcome"] = classify(receipt, log, baseline, samples, deadline_raw_ns, rendered_raw_ns)
    except ValueError as error:
        receipt["reason"] = str(error)
