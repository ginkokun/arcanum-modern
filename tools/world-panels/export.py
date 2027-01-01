#!/usr/bin/env python3
"""Rebuild game-slip.png, on which lies what pops up over the world or only tells something.

    python3 tools/world-panels/export.py [--browser PATH] [--output DIR]

Materials and light are those of tools/game-windows; slip.js has the shape. Nothing is cut out of the
original game. A headless Chrome, Chromium or Edge does the work. A run takes about half a minute.
"""
import argparse
import base64
import importlib.util
from pathlib import Path
import shutil
import struct

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)
scene = windows.scene


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--browser", default=next(filter(None, map(shutil.which, scene.BROWSERS)), None))
    cli.add_argument("--output", type=Path, default=scene.ROOT / "game/modern-ui")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("No Chrome, Chromium or Edge was found; name one with --browser")
    for name, text in windows.page(args.browser, "slip()", (HERE / "slip.js",)).items():
        data = base64.b64decode(text.removeprefix("data:image/png;base64,"), validate=True)
        (args.output / name).write_bytes(data)
        print(name, "%dx%d" % struct.unpack(">II", data[16:24]), len(data), "bytes")
