#!/usr/bin/env python3
"""Rebuild what the log book has beside the open book of tools/game-papers: its ribbon and the marks in ink.

    python3 tools/game-book/export.py [--browser PATH] [--output DIR]

Nothing is cut out of the original game, and no word stands on any of them. Their places go to
source/src/ui/modern_game_book.inc. A run takes a few seconds.
"""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "game-fittings/fittings.js", HERE.parent / "game-papers/papers.js", HERE / "book.js"
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)

WORK = (("ribbon", "star", "star_full", "pin", "pin_full"),)
# Its table of places, under the names of this sheet.
NAMES = (("PIECE_", "BOOK_"), ("GAME_PIECES_", "GAME_BOOK_"), ("game_pieces", "game_book"), ("game-pieces", "game-book"),
         ("tools/game-windows", "tools/game-book"))


def page(browser, call):
    source = "\n".join(file.read_text(encoding="utf-8") for file in SOURCES)
    return windows.page(browser, "(()=>{%s\nreturn %s})()" % (source, call.replace("make(", "makePapers(")))


def named(text):
    for theirs, ours in NAMES:
        text = text.replace(theirs, ours)
    # modern_game_pieces.inc has the type already.
    return re.sub(r"typedef struct GamePiece \{.*?\} GamePiece;\n", "", text.replace("\r", ""), flags=re.S)


def run(browser):
    made, places = windows.pieces(browser, WORK, page)
    laid = page(browser, "sheet(%s,%s,%s,128)" % (json.dumps(list(made)), json.dumps(places), json.dumps(made)))
    return {named(name): text if text.startswith("data:") else named(text) for name, text in laid.items()}


if __name__ == "__main__":
    windows.main(__doc__, run)
