#!/usr/bin/env python3
"""Dismiss a visually confirmed Arcanum welcome dialog on the docked Deck."""

import argparse
import re
import subprocess
import sys
import time


# SDL release-3.4.8, src/events/SDL_events.c:536-556,579-589,919-947.
# The SDL window ID isn't an XID. Follow focus in this game's own event log.
FOCUS = re.compile(rb"SDL EVENT: (SDL_EVENT_WINDOW_FOCUS_(?:GAINED|LOST)) "
                   rb"\(timestamp=(\d+) windowid=(\d+) event=\1 data1=-?\d+ data2=-?\d+\)")
KEY = re.compile(rb"SDL EVENT: SDL_EVENT_KEY_DOWN \(timestamp=(\d+) windowid=(\d+) "
                 rb"which=\d+ state=pressed repeat=(true|false) scancode=(\d+) keycode=(\d+) mod=0x[0-9a-fA-F]+\)")


def dismiss(window, receipt=None):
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
        receipt["send_raw_ns"] = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    subprocess.run(["xdotool", "key", "Escape"], check=True, timeout=2)
    if receipt is not None:
        receipt["command_ok"] = True


def observe(receipt, log, offset, sample, *, timed_out):
    """Classify only this welcome interval; never put raw log data in the report."""
    receipt["outcome"] = "inconclusive"
    if not receipt.get("command_ok") or not sample or sample.get("menu") != 2:
        return
    start, end = sample.get("tick_start"), sample.get("raw_ns")
    send, invite = receipt["send_raw_ns"], sample.get("invite")
    if not start or not end or not start < send < end or invite not in (0, 1):
        return
    receipt["invite_cleared"] = invite == 0
    receipt["logging_enabled"] = sample.get("event_logging") == 1
    if not receipt["logging_enabled"] or not 0 < offset <= len(log):
        return

    # X11_GetEventTimestamp uses SDL_GetTicksNS (src/video/x11/SDL_x11events.c:1041).
    # In this Linux build SDL subtracts tick_start from CLOCK_MONOTONIC_RAW.
    # Require both a new log record and an in-interval event timestamp: Podman
    # can deliver buffered pre-send keypresses after our byte boundary.
    focused, hits, position = None, [], 0
    for raw in log.splitlines(keepends=True):
        before = position < offset
        position += len(raw)
        line = raw.rstrip(b"\r\n")
        if b"SDL_EVENT_WINDOW_FOCUS_" in line:
            event = FOCUS.fullmatch(line)
            if not event or not raw.endswith(b"\n") or not before or position > offset:
                return
            name, timestamp, window = event.groups()
            if not 0 < int(timestamp) < send - start:
                return
            focused = int(window) if name.endswith(b"GAINED") else None
        elif b"SDL_EVENT_KEY_DOWN" in line and position > offset:
            event = KEY.fullmatch(line)
            if not event or not raw.endswith(b"\n") or before:
                return
            timestamp, window, repeat, scan, key = event.groups()
            elapsed = int(timestamp)
            if not 0 < elapsed <= end - start:
                return
            if (elapsed > send - start and int(window) == focused
                    and (repeat, scan, key) == (b"false", b"41", b"27")):
                hits.append(elapsed)
    if not focused or len(hits) > 1:
        return
    receipt["sdl_window"] = focused
    if hits:
        receipt["escape_sdl_ns"] = hits[0]
        if invite == 0:
            receipt["outcome"] = "received_dismissed"
        elif timed_out:
            receipt["outcome"] = "received_not_dismissed"
    elif timed_out and invite == 1:
        # Demand a live app log after the send, not an empty or stalled stream.
        from deck_world_log import parse
        if any(pos >= offset for pos, _, _ in parse(log)):
            receipt["outcome"] = "no_confirmed_receipt"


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
