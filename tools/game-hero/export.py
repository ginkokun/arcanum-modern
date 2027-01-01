#!/usr/bin/env python3
"""Rebuild the pieces of the character sheet.

    python3 tools/game-hero/export.py [--browser PATH] [--output DIR]

hero.js has the pieces; materials, light and the old frame come from tools/game-windows, the signs on
the dials and keys from character-sheet.png and gamepad-wheel.png in game/modern-ui. Nothing is cut out of
the original game. The places of the pieces go to source/src/ui/modern_game_hero.inc.
"""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)

# What one page makes. The order on the sheet is that of all lists.
WORK = (("words", "scale", "lens"), ("names", "table", "dial", "needle", "cap", "pointer"), ("panel", "portrait", "plate", "oval", "less", "more", "large_less", "large_more"),
        ("seat", "small_seat", "ornament", "lens_glass", "portrait_glass", "ring", "square", "liquid", "tube", "shade", "light", "screw"),
        ("life", "fatigue", "skills", "tech", "magick", "schemes", "combat", "thief", "social", "craft"),
        ("works0", "works1", "works2", "works3"), ("wheels0", "wheels1"), ("wheels2", "wheels3"))
# Its table of places, under the names of this sheet.
NAMES = (("PIECE_", "HERO_"), ("GAME_PIECES_", "GAME_HERO_"), ("game_pieces", "game_hero"), ("game-pieces", "game-hero"),
         ("tools/game-windows", "tools/game-hero"))


def page(browser, call):
    art = json.dumps({"sheet": windows.scene.picture("character-sheet.png"), "wheel": windows.scene.picture("gamepad-wheel.png")})
    return windows.page(browser, "(()=>{const ART=%s;%s\nreturn %s})()" % (art, (HERE / "hero.js").read_text(encoding="utf-8"), call))


def named(text):
    for theirs, ours in NAMES:
        text = text.replace(theirs, ours)
    # modern_game_pieces.inc has the type already.
    return re.sub(r"typedef struct GamePiece \{.*?\} GamePiece;\n", "", text.replace("\r", ""), flags=re.S)


def run(browser):
    made, places = windows.pieces(browser, WORK, lambda browser, call: page(browser, call.replace("make(", "craft(").replace(",pictures", "")))
    laid = page(browser, "sheet(%s,%s,%s).then(o=>({...o,'modern_game_pieces.inc':o['modern_game_pieces.inc']+movingTable()}))" % (json.dumps(list(made)), json.dumps(places), json.dumps(made)))
    return {named(name): text if text.startswith("data:") else named(text) for name, text in laid.items()}


if __name__ == "__main__":
    windows.main(__doc__, run)
