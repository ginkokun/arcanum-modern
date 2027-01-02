#!/usr/bin/env python3
"""Rebuild the pieces of the windows that are not the inventory: spells, skills, schematics,
sleep, fate and amounts.

    python3 tools/game-fittings/export.py [--browser PATH] [--output DIR]

fittings.js has the pieces; materials, light and the common pieces come from tools/game-windows.
Nothing is cut out of the original game. The places of the pieces go to
source/src/ui/modern_game_fittings.inc. A run takes under a minute.
"""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)

# What one page makes; the first takes longest. The order on the sheet is that of both lists.
WORK = (("paper",), ("field", "plate", "tabs"), ("clock", "box"), ("title", "sign", "skill", "slate", "key", "bar", "screw", "plus", "previous", "next", "gears",
        "lamp", "less", "more", "most", "compass", "compass_on", "axle"))
# Its table of places, under the names of this sheet.
NAMES = (("PIECE_", "FITTING_"), ("GAME_PIECES_", "GAME_FITTINGS_"), ("game_pieces", "game_fittings"), ("game-pieces", "game-fittings"),
         ("tools/game-windows", "tools/game-fittings"))


def page(browser, call):
    return windows.page(browser, "(()=>{%s\nreturn %s})()" % ((HERE / "fittings.js").read_text(encoding="utf-8"), call))


def named(text):
    for theirs, ours in NAMES:
        text = text.replace(theirs, ours)
    # modern_game_pieces.inc has the type already.
    return re.sub(r"typedef struct GamePiece \{.*?\} GamePiece;\n", "", text.replace("\r", ""), flags=re.S)


def run(browser):
    made, places = windows.pieces(browser, WORK, page)
    laid = page(browser, "sheet(%s,%s,%s)" % (json.dumps(list(made)), json.dumps(places), json.dumps(made)))
    return {named(name): text if text.startswith("data:") else named(text) for name, text in laid.items()}


if __name__ == "__main__":
    windows.main(__doc__, run)
