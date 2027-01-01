#!/usr/bin/env python3
"""Rebuild tools/launcher/assets/signs.png: the website, Discord and GitHub as brass signs.

    python3 tools/launcher-ui/export-signs.py [--browser PATH] [--output DIR]

signs.js draws them, bench.js of tools/game-windows models them as reliefs and lights them, and a
headless Chrome, Chromium or Edge does the work in a few seconds. Nothing is taken from the game.
"""
import argparse
import base64
import importlib.util
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
spec = importlib.util.spec_from_file_location("menu_scene_export", TOOLS / "menu-scene/export.py")
scene = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scene)
# Internal pixels per unit, and pixels of the picture per unit: enough for a window at 400 %.
SCALE, PICTURE = 8, 4


def export(browser, output):
    scripts = [(path).read_text(encoding="utf-8") for path in (TOOLS / "game-windows/bench.js", HERE / "signs.js")]
    with tempfile.TemporaryDirectory(prefix="launcher-signs-", ignore_cleanup_errors=True) as directory:
        page = Path(directory, "page.html")
        page.write_text(scene.PAGE % (f"const K={SCALE},O={PICTURE};", *scripts, "0"), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=4000", "--dump-dom", page.as_uri(),
        ], capture_output=True, timeout=300, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    for name, url in found.items():
        data = base64.b64decode(url.removeprefix("data:image/png;base64,"), validate=True)
        (output / name).write_bytes(data)
        print(name, "%dx%d" % struct.unpack(">II", data[16:24]), len(data), "bytes")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--browser", default=next(filter(None, map(shutil.which, scene.BROWSERS)), None))
    cli.add_argument("--output", type=Path, default=TOOLS / "launcher/assets")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("No Chrome, Chromium or Edge was found; name one with --browser")
    export(args.browser, args.output)
