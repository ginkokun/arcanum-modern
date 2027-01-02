#!/usr/bin/env python3
"""Rebuild what lies in the windows that are read: letters, books, newspapers, telegrams and plaques.

    python3 tools/game-papers/export.py [--browser PATH] [--output DIR]

papers.js has the things; the paper itself comes from tools/game-fittings, materials and light from
tools/game-windows. Nothing is cut out of the original game, and no word stands on any of them. Their
places go to source/src/ui/modern_game_papers.inc. A run takes about a minute.
"""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
FITTINGS = HERE.parent / "game-fittings"
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)

# What one page makes; the first takes longest. The order on the sheet is that of all lists.
WORK = (("book",), ("sheet",), ("plaque",), ("pad", "holder_left", "holder_right", "holder_low_left", "holder_low_right",
        "stitch", "stitch_down", "fold", "slip", "point", "point_up", "lozenges", "lozenges_down", "ornament"))
# Its table of places, under the names of this sheet.
NAMES = (("PIECE_", "PAPER_"), ("GAME_PIECES_", "GAME_PAPERS_"), ("game_pieces", "game_papers"), ("game-pieces", "game-papers"),
         ("tools/game-windows", "tools/game-papers"))


def page(browser, call):
    source = "\n".join(file.read_text(encoding="utf-8") for file in (FITTINGS / "fittings.js", HERE / "papers.js"))
    return windows.page(browser, "(()=>{%s\nreturn %s})()" % (source, call.replace("make(", "makePapers(")))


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
