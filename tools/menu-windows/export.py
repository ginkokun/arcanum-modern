#!/usr/bin/env python3
"""Rebuild the boards, plaques, divider and logo of the menu windows from the painted menus.

    python3 tools/menu-windows/export.py [--browser PATH] [--output DIR]

boards.js puts the two wide boards together from menu-board-plain.png, pieces.js lifts the
smaller parts off the menu pictures, and shadow.js stands the boards on the table that
tools/menu-scene calculates. Run tools/menu-scene/export.py first when its pictures have
changed. A headless Chrome, Chromium or Edge does the work. A run takes a few minutes.
"""
import argparse
import base64
import importlib.util
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SCENE = HERE.parent / "menu-scene"
spec = importlib.util.spec_from_file_location("menu_scene_export", SCENE / "export.py")
scene = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scene)


def run(browser, scripts, pictures):
    """The pictures, by file name, that layers() of the scripts returns in the page of the scene's tool."""
    source = "\n".join(path.read_text(encoding="utf-8") for path in scripts)
    with tempfile.TemporaryDirectory(prefix="menu-windows-", ignore_cleanup_errors=True) as directory:
        page = Path(directory, "page.html")
        page.write_text(scene.PAGE % (source, "", "", json.dumps(pictures)), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=4000", "--dump-dom", page.as_uri(),
        ], capture_output=True, timeout=900, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    return found


def export(browser, output):
    sources = {"main": "main-menu.png", "board": "menu-board.png", "plainBoard": "menu-board-plain.png"}
    made = run(browser, [HERE / "boards.js", HERE / "pieces.js"], {key: scene.picture(name) for key, name in sources.items()})
    pictures = {key: scene.picture(name) for key, name in scene.PICTURES.items()} | {"middle": made["menu-board-middle.png"]}
    made |= run(browser, [*(SCENE / name for name in ("scene.js", "motion.js", "layers.js")), HERE / "shadow.js"], pictures)
    for name, url in made.items():
        data = base64.b64decode(url.removeprefix("data:image/png;base64,"), validate=True)
        (output / name).write_bytes(data)
        print(name, "%dx%d" % struct.unpack(">II", data[16:24]), len(data), "bytes")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--browser", default=next(filter(None, map(shutil.which, scene.BROWSERS)), None))
    cli.add_argument("--output", type=Path, default=scene.ROOT / "game/modern-ui")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("No Chrome, Chromium or Edge found; name one with --browser")
    export(args.browser, args.output)
