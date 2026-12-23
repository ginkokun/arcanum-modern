"""Check the playback measurement tool on dummy devices, no game data.

usage: check_measure.py MEASURE_MOVIE CHECK_MEASURE_MOVIE
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from bink_fixture import bink

tool, faulty = (Path(argument).resolve() for argument in sys.argv[1:3])
frame_ms = 1000 / 30
TIMING = {"completed", "frames", "refresh_hz", "output", "late_over_one_frame", "missed_slots", "worst_late_ms"}


def measure(directory, program=tool, fault="", size=("320x200",), display="0"):
    environment = {**os.environ, "SDL_VIDEO_DRIVER": "dummy", "SDL_AUDIO_DRIVER": "dummy",
                   "SDL_RENDER_DRIVER": "software", "MEASURE_FAULT": fault}
    done = subprocess.run([program, "Logo.bik", display, *size], cwd=directory, env=environment,
                          capture_output=True, text=True, timeout=30)
    lines = done.stdout.splitlines()
    assert len(lines) <= 1, done
    receipt = json.loads(lines[0]) if lines else None
    print(json.dumps({"case": fault or "real", "exit": done.returncode, "receipt": receipt}))
    return done.returncode, receipt


def measured(result, output, refresh=None):
    code, r = result
    assert code == 0 and r["result"] == "measured" and r["completed"] and r["frames"] == 60, r
    assert r["display"] == 0 and r["output"] == output and r["vsync"] == 1 and r["sound"], r
    assert r["refresh_hz"] == refresh and r["elapsed_ms"] >= 59 * frame_ms - 5, r


with tempfile.TemporaryDirectory(prefix="arcanum-movie-") as directory:
    code, r = measure(directory, faulty)
    assert code == 1 and r["result"] == "failed" and r["completed"] is False, r
    folder = Path(directory) / "modern-ui/hd-movies/800"
    folder.mkdir(parents=True)
    (folder / "Logo.bik").write_bytes(bink(320, 160, lead_audio=struct.pack("<I", 1920) + bytes(72),
                                           audio_rate=14400, every_frame=True, count=60))
    # The real tool must not call the dummy device's timer vertical sync,
    # although SDL itself reports it as on.
    code, r = measure(directory)
    assert (code, r["reason"]) == (3, "vsync_unverified") and not TIMING & r.keys(), r
    measured(measure(directory, faulty), "320x200")
    measured(measure(directory, faulty, size=()), "1024x768")
    measured(measure(directory, faulty, "known_refresh"), "320x200", 59.94)
    # A window manager that needs several waits is not a failure.
    measured(measure(directory, faulty, "slow_window_manager"), "320x200")
    assert measure(directory, display="1") == (2, None)

    # Whatever the screen did not grant or does not say, no timing comes out.
    before = ("vsync_request", "position_request", "size_request", "window_not_settled", "display_unknown",
              "wrong_display", "mode_unknown", "window_size", "output_size_unknown", "output_size",
              "window_size_unknown", "vsync_unknown", "vsync_off", "vsync_unverified")
    cases = [(fault, ("320x200",), "before", fault) for fault in before]
    cases += [(fault, (), "before", fault) for fault in ("fullscreen_request", "window_mode", "display_size_unknown")]
    cases += [("moved_while_playing", ("320x200",), "after", "wrong_display"),
              ("mode_changed", ("320x200",), "after", "mode_changed")]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda case: measure(directory, faulty, case[0], case[1]), cases))
    for (fault, _, when, reason), (code, r) in zip(cases, results):
        assert code == 3 and r["result"] == "inconclusive" and not TIMING & r.keys(), (fault, code, r)
        assert (r["when"], r["reason"], r["requested_display"]) == (when, reason, 0), (fault, r)
print(f"PASS: measurement receipts, {len(cases)} screen faults refused")
