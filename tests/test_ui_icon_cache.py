#!/usr/bin/env python3
"""MRV-848: run check-ui-icon-cache from an engine build on a synthetic fixture.

Usage: test_ui_icon_cache.py BUILD_DIR/check-ui-icon-cache
The probe compiles the production icon cache from modern_ui.c against the
repository's pinned SDL3. Fails if the probe is missing or reports another SDL
version or renderer, or if any scenario fails.
"""
from pathlib import Path
import json
import re
import struct
import subprocess
import sys
import tempfile
import zlib

root = Path(__file__).resolve().parents[1]
if len(sys.argv) != 2:
    sys.exit("usage: test_ui_icon_cache.py PATH/check-ui-icon-cache (build it from source/ first)")
probe = Path(sys.argv[1]).resolve()
if not probe.is_file():
    sys.exit(f"{probe}: missing; build the check-ui-icon-cache target")
pinned = re.search(r'GIT_TAG "release-(\d+\.\d+\.\d+)"', (root / "source/third_party/sdl3/CMakeLists.txt").read_text())[1]


def png(path, size, seed, data=None):
    rows = b"".join(b"\0" + b"".join(bytes((seed, x & 255, y & 255, 255)) for x in range(size)) for y in range(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows) if data is None else data) + chunk(b"IEND", b""))


with tempfile.TemporaryDirectory(prefix="arcanum-icon-cache-") as directory:
    media = Path(directory)
    for number in [*range(0, 65), *range(100, 172)]:
        png(media / f"icon{number:05d}.png", 256, number & 255)
    png(media / "icon00300.png", 128, 30)
    for number in range(400, 416):
        png(media / f"icon{number:05d}.png", 64, number & 255)
    # Valid 256x256 header, undecodable image data.
    png(media / "icon00950.png", 256, 0, data=b"not zlib data")
    (media / "icon00900.png").write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    png(media / "icon00902.png", 1025, 7)
    result = subprocess.run([probe, media], capture_output=True, text=True, timeout=300)

sys.stderr.write(result.stderr)
lines = result.stdout.strip().splitlines()
report = json.loads(lines[-1]) if lines else {}
print(json.dumps(report, sort_keys=True))
scenarios = ("classic_513", "classic_current_frame_full", "hd_65", "hd_full_frame_70", "hd_current_frame_full",
             "hd_failed_admission", "hd_mixed_sizes", "hd_insufficient_reclaim", "slot_prefers_classic", "fallback_release",
             "clock_full_table", "equipment_cover")
problems = []
if report.get("sdl_compiled") != pinned or report.get("sdl_linked") != pinned:
    problems.append(f"SDL3 {report.get('sdl_compiled')}/{report.get('sdl_linked')}, pinned {pinned}")
if report.get("renderer") != "software":
    problems.append(f"renderer {report.get('renderer')!r}, expected 'software'")
problems += [f"{name} failed" for name in scenarios if report.get(name) is not True]
if result.returncode != 0 or report.get("failures") != 0:
    problems.append(f"probe exit {result.returncode}, failures {report.get('failures')}")
if problems:
    sys.exit("FAIL: " + "; ".join(problems))
print("ui icon cache: pass")
