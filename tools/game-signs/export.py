#!/usr/bin/env python3
"""Rebuild the signs of containers: a chest, a safe, a bin, a plant, junk, a body and three altars.

    python3 tools/game-signs/export.py [--browser PATH] [--output DIR]

signs.glsl models every one of them and follows the light through it, signs.js runs it. Nothing is
cut out of the original game. Their places go to source/src/ui/modern_game_signs.inc. The graphics
card works on two signs at once, for about ten minutes in all.
"""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)

WORK = (("chest",), ("junk",), ("safe",), ("bin",), ("body",), ("plant",), ("altar_good",), ("altar_neutral",), ("altar_evil",))
# Its table of places, under the names of this sheet.
NAMES = (("PIECE_", "SIGN_"), ("GAME_PIECES_", "GAME_SIGNS_"), ("game_pieces", "game_signs"), ("game-pieces", "game-signs"),
         ("tools/game-windows", "tools/game-signs"))


def page(browser, call):
    source = "const TRACED=%s;\n%s" % (json.dumps((HERE / "signs.glsl").read_text(encoding="utf-8")), (HERE / "signs.js").read_text(encoding="utf-8"))
    # OpenGL needs many minutes to prepare such a shader on Windows; the browser's own choice does not.
    return windows.page(browser, "(()=>{%s\nreturn %s})()" % (source, re.sub(r"^make\((.*),pictures\)$", r"makeSigns(\1)", call)), card=("--disable-gpu-watchdog",))


def named(text):
    for theirs, ours in NAMES:
        text = text.replace(theirs, ours)
    # modern_game_pieces.inc has the type already.
    return re.sub(r"typedef struct GamePiece \{.*?\} GamePiece;\n", "", text.replace("\r", ""), flags=re.S)


def run(browser):
    made, places = {}, {}
    for i in range(0, len(WORK), 2):
        two, where = windows.pieces(browser, WORK[i:i + 2], page)
        made |= two
        places |= where
    laid = page(browser, "sheet(%s,%s,%s,508)" % (json.dumps(list(made)), json.dumps(places), json.dumps(made)))
    return {named(name): text if text.startswith("data:") else named(text) for name, text in laid.items()}


if __name__ == "__main__":
    windows.main(__doc__, run)
