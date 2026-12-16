#!/usr/bin/env python3
"""Run inside the check container: start the game and sample its state, read-only."""

import json
import os
import struct
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

GAME = Path("/game/arcanum-modern")


PROBE_FIELDS = ("window", "escape_code", "count", "other_count", "last_ns",
                "last_window", "last_code", "last_state", "last_sent", "last_serial")


def read_probe(read, symbols):
    if not any(k.startswith("bench_x11_") for k in symbols):
        return {}
    if {k for k in symbols if k.startswith("bench_x11_")} != {
            "bench_x11_" + field for field in PROBE_FIELDS}:
        raise ValueError("incomplete X11 probe symbol table")

    def snapshot():
        return {field: read("<Q", "bench_x11_" + field)[0] for field in PROBE_FIELDS}

    first, second = snapshot(), snapshot()
    return {"x11": first if first == second else None}


def thread_sample(proc):
    """Optional main-thread evidence. Never persist syscall arguments or addresses."""
    state = number = None
    with suppress(OSError, IndexError):
        state = (proc / "stat").read_bytes().rsplit(b") ", 1)[1][:1].decode("ascii", "replace")
    with suppress(OSError, ValueError, IndexError):
        number = int((proc / "syscall").read_bytes().split()[0])
    return {"thread_state": state, "syscall": number}


def main():
    symbols = json.loads(Path("/run/symbols.json").read_text())
    launch_raw = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    game = subprocess.Popen([str(GAME), "--renaissance-launcher", "-geometry=1720x720"])
    Path("/private/app.pid").write_text(f"{game.pid}\n")
    try:
        proc = Path(f"/proc/{game.pid}")
        for _ in range(250):
            if game.poll() is not None:
                return game.returncode
            with suppress(FileNotFoundError):
                if (proc / "exe").resolve(strict=True) == GAME:
                    break
            time.sleep(0.02)
        base = next(int(line.split("-", 1)[0], 16)
                    for line in (proc / "maps").read_text().splitlines()
                    if line.endswith(str(GAME)) and line.split()[2] == "00000000")
        with (proc / "mem").open("rb", buffering=0) as mem, \
                Path("/private/state.jsonl").open("x", buffering=1) as out:
            def read(fmt, name, offset=0):
                size = struct.calcsize(fmt)
                return struct.unpack(fmt, os.pread(mem.fileno(), size, base + symbols[name] + offset))

            while game.poll() is None:
                try:
                    count, selected = read("<ii", "mainmenu_ui_load_game_window_info", 200)
                    tick_start = read("<Q", "tick_start")[0]
                    ping = read("<I", "tig_ping_timestamp")[0]
                    invite = read("<B", "tutorial_invite")[0]
                    probe = read_probe(read, symbols)
                    raw_ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
                    print(json.dumps({
                        "raw_ns": raw_ns,
                        **probe,
                        "event_logging": read("<i", "SDL_EventLoggingVerbosity")[0],
                        "tick_start": tick_start if launch_raw <= tick_start <= raw_ns else None,
                        "ns": time.monotonic_ns(),
                        "origin": [read("<q", "location_origin_x")[0], read("<q", "location_origin_y")[0]],
                        "menu": read("<i", "mainmenu_ui_window_type")[0],
                        "menu_active": read("<B", "mainmenu_ui_active")[0],
                        "invite": invite,
                        "ping": ping,
                        **(thread_sample(proc) if invite else {}),
                        "saves": count, "selected": selected,
                        "mouse": list(read("<ii", "tig_mouse_state", 28)),
                        "logical": [read("<i", "hrp_iso_window_width")[0],
                                    read("<i", "hrp_iso_window_height")[0]],
                        "scrolling": read("<B", "is_scrolling")[0],
                        "world_zoom": round(read("<f", "world_zoom")[0], 4),
                    }), file=out)
                except (OSError, struct.error):
                    break
                time.sleep(0.02)
    finally:
        # Sampling ends when the game's memory goes away; let its own exit finish first.
        with suppress(subprocess.TimeoutExpired):
            game.wait(timeout=5)
        with suppress(ProcessLookupError):
            if game.poll() is None:
                game.terminate()
        game.wait()
    return game.returncode


if __name__ == "__main__":
    sys.exit(main())
