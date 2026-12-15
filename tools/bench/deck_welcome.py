#!/usr/bin/env python3
"""Dismiss a visually confirmed Arcanum welcome dialog on the docked Deck."""

import argparse
import re
import subprocess
import sys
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
                down and (repeat, scan, key) == (b"false", b"41", b"27"))
        elif line.startswith(b"SDL EVENT:") and b" (" not in line and (
                b"SDL_EVENT_WINDOW_FOCUS_GAINED".startswith(line.removeprefix(b"SDL EVENT: "))
                or b"SDL_EVENT_KEY_DOWN".startswith(line.removeprefix(b"SDL EVENT: "))):
            raise ValueError("truncated SDL evidence")


def prepare(receipt, log, sample):
    """Prove logging, clock and this one SDL window before spending the one send."""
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
    return log, start, now


def dismiss(window, receipt=None, *, prepare_send=None):
    """Send once. A successful xdotool command is not an SDL receipt."""
    if receipt is not None:
        receipt.update(outcome="inconclusive", target=window, command_ok=False)
    active = subprocess.check_output(
        ["xdotool", "getactivewindow"], text=True, timeout=2
    ).strip()
    if receipt is not None:
        receipt["active"] = int(active)
        # -f asks for actual X input focus, not its nearest top-level ancestor.
        receipt["input_focus"] = int(subprocess.check_output(
            ["xdotool", "getwindowfocus", "-f"], text=True, timeout=2
        ).strip())
        if receipt["input_focus"] != window:
            raise RuntimeError("X input focus differs from the test window; Escape not sent.")
    if active != str(window):
        raise RuntimeError("The test window lost focus before welcome dismissal.")
    if receipt is not None:
        try:
            baseline = prepare_send()
        except ValueError as error:
            receipt["reason"] = str(error)
            raise RuntimeError(f"{error}; Escape not sent") from error
        receipt["send_raw_ns"] = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        if receipt["send_raw_ns"] < baseline[2]:
            raise RuntimeError("SDL and driver clocks disagree; Escape not sent.")
    subprocess.run(["xdotool", "key", "Escape"], check=True, timeout=2)
    if receipt is not None:
        receipt["return_raw_ns"] = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        receipt["command_ok"] = True
        return baseline
    return None


def observe(receipt, log, baseline, sample, *, timed_out):
    """Report only this welcome interval; never put raw log data in the report."""
    receipt["outcome"] = "inconclusive"
    receipt.pop("escape_sdl_ns", None)
    receipt.pop("activity_sdl_ns", None)
    receipt["reason"] = "unverified dismissal sample"
    if not receipt.get("command_ok") or not sample or sample.get("menu") != 2:
        return
    prefix, start, _ = baseline
    end, invite = sample.get("raw_ns"), sample.get("invite")
    send, returned = receipt["send_raw_ns"], receipt["return_raw_ns"]
    if not end or not start < send <= returned < end or invite not in (0, 1):
        return
    receipt["invite_cleared"] = invite == 0
    receipt["logging_enabled"] = sample.get("event_logging") == 1
    if not receipt["logging_enabled"] or start != sample.get("tick_start"):
        receipt["reason"] = "SDL logging or clock epoch changed"
        return
    if not log.startswith(prefix):
        receipt["reason"] = "SDL log prefix changed"
        return

    # X11_GetEventTimestamp uses SDL_GetTicksNS (src/video/x11/SDL_x11events.c:1041).
    # An offset alone is unsafe: Podman can deliver buffered pre-send logs after
    # either X focus query. Require both a new record and an in-interval SDL tick.
    suffix = log[len(prefix):]
    hits, watermark = [], None
    try:
        for name, elapsed, window, escape in events(suffix or b"\n"):
            if name in LIFECYCLE:
                raise ValueError("SDL window or focus changed during dismissal")
            if window != receipt["sdl_window"]:
                if name in {b"KEY_DOWN", b"KEY_UP", b"EXPOSED"}:
                    raise ValueError("unverified SDL window during dismissal")
                continue
            if not 0 < elapsed <= end - start:
                raise ValueError("SDL event is outside the verified sample boundary")
            if escape and elapsed > send - start:
                hits.append(elapsed)
            if name in {b"KEY_DOWN", b"KEY_UP", b"EXPOSED"} and elapsed > returned - start:
                watermark = max(watermark or 0, elapsed)
    except ValueError as error:
        receipt["reason"] = str(error)
        return
    if len(hits) > 1:
        receipt["reason"] = "ambiguous Escape receipt"
        return
    if hits:
        receipt["escape_sdl_ns"] = hits[0]
    if watermark is not None:
        receipt["activity_sdl_ns"] = watermark
    if hits and not invite and not timed_out:
        receipt["outcome"] = "received_dismissed"
    elif timed_out and invite and watermark is not None:
        receipt["outcome"] = "received_not_dismissed" if hits else "no_confirmed_receipt"
    else:
        receipt["reason"] = "no confirmed Escape/dismissal or post-send activity watermark"
        return
    receipt.pop("reason")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("window", type=int, help="focused test window with the visible welcome dialog")
    args = parser.parse_args()
    try:
        dismiss(args.window)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
