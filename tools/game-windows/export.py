#!/usr/bin/env python3
"""Rebuild the board and the pieces of the windows of the game: inventory, trade and what follows them.

    python3 tools/game-windows/export.py [--browser PATH] [--output DIR]

bench.js models every part as a relief and lights it, parts.js has the pieces, castings.js and
castings.glsl the places of things that are not worn, chest.glsl the sign of a container. Nothing is cut out of the original game:
only the three signs of the action plates come from inventory-actions.png in game/modern-ui.
The places of the pieces on their sheet go to source/src/ui/modern_game_pieces.inc. A headless
Chrome, Chromium or Edge with WebGL 2 does the work, in several pages at once. A run takes about a minute.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("menu_scene_export", HERE.parent / "menu-scene/export.py")
scene = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scene)
PAGE = scene.PAGE.replace('o[name].toDataURL("image/png")', 'o[name].toDataURL?o[name].toDataURL("image/png"):o[name]')


# What one page makes; the first list takes longest. The order on the sheet is that of all lists.
WORK = (("board",), ("tray", "shield"), ("doll", "cuirass"), ("boots", "sword", "helm", "neck", "ring", "fist"),
        ("steel", "card", "well", "counter", "name", "face", "lens", "strip", "strip_on", "strip_cut", "seam", "button", "button_on",
         "up", "down", "groove", "thumb", "slot", "sort", "drop", "use", "gamble", "art", "red", "blue", "plate", "plate_on",
         "small_face", "pin", "small_board", "small_on", "mark_no", "mark_low", "mark_gold", "halo"),
        ("chest",))


def page(browser, call, scripts=(), card=("--use-angle=gl",)):
    """What the call returns: pictures as data URLs and texts, by name. scripts are read after those of this folder,
    card says how the browser shall use the graphics card."""
    source = "\n".join((HERE / name).read_text(encoding="utf-8") for name in ("bench.js", "parts.js", "castings.js", *scripts))
    shapes = "".join("const %s=%s;" % (name, json.dumps((HERE / file).read_text(encoding="utf-8"))) for name, file in (("SHAPES", "castings.glsl"), ("CHEST", "chest.glsl")))
    with tempfile.TemporaryDirectory(prefix="game-windows-", ignore_cleanup_errors=True) as directory:
        file = Path(directory, "page.html")
        file.write_text(PAGE % (shapes, source, "const layers=pictures=>" + call + ";", json.dumps({"actions": scene.picture("inventory-actions.png")})), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", *card, "--ignore-gpu-blocklist", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=20000", "--dump-dom", file.as_uri(),
        ], capture_output=True, timeout=600, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    return found


def pieces(browser, work, page=page):
    """The pictures that the pages of work make, by name, and their places."""
    made, places = {}, {}
    with ThreadPoolExecutor(len(work)) as pool:
        for found in pool.map(lambda names: page(browser, "make(%s,pictures)" % json.dumps(names)), work):
            places |= json.loads(found.pop("places"))
            made |= found
    return made, places


def run(browser):
    made, places = pieces(browser, WORK)
    board = made.pop("board")
    return {"game-board.png": board} | page(browser, "sheet(%s,%s,%s)" % (json.dumps(list(made)), json.dumps(places), json.dumps(made)))


def main(description, run):
    """The command line of this script and of those that make other sheets with its tools."""
    cli = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--browser", default=next(filter(None, map(shutil.which, scene.BROWSERS)), None))
    cli.add_argument("--output", type=Path, default=scene.ROOT / "game/modern-ui")
    cli.add_argument("--places", type=Path, default=scene.ROOT / "source/src/ui")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("No Chrome, Chromium or Edge was found; name one with --browser")
    for name, text in run(args.browser).items():
        if text.startswith("data:"):
            data = base64.b64decode(text.removeprefix("data:image/png;base64,"), validate=True)
            (args.output / name).write_bytes(data)
            print(name, "%dx%d" % struct.unpack(">II", data[16:24]), len(data), "bytes")
        else:
            (args.places / name).write_text(text, encoding="utf-8", newline="\n")
            print(name)


if __name__ == "__main__":
    main(__doc__, run)
