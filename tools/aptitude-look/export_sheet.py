#!/usr/bin/env python3
"""Rebuild the finish of the character sheet for somebody who leans to technology or to magick.

    python3 tools/aptitude-look/export_sheet.py [--browser PATH] [--output DIR] [--places DIR]

The pieces of the sheet, the case, the keys and the cards are those of tools/game-hero, tools/game-windows and
tools/game-fittings, drawn in the wood and metal of each side and laid where the plain ones lie on their sheets.
sheet.js adds what comes with every step. After a change of one of them this script has to run again, so that
the finish lies on it point for point. The governor and the ball lie finished in traced/. Nothing is cut out of
the original game. The places go to source/src/ui/modern_aptitude_sheet_pieces.inc. Four pages work at once;
a run takes a little over three minutes.
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


look = module("aptitude_look_export", HERE / "export.py")
hero = module("game_hero_export", HERE.parent / "game-hero/export.py")
fittings = module("game_fittings_export", HERE.parent / "game-fittings/export.py")
windows, scene = look.windows, look.scene
TABLES = scene.ROOT / "source/src/ui"
# What the sheet takes from the sheets of the other windows, and the page that makes it there
KEYS = {"PIECE": ("button", "button_on", "well", "card", "seam", "up", "down"), "FITTING": ("sign", "previous", "next")}
SCENES = {1: ("edges", "number", "steelwork", "stems", "NAMES", "TABLE", "field", "films"),
          2: ("edges", "number", "steelwork", "stems", "NAMES", "TABLE", "works0", "works1", "works2", "works3", "largeBall", "films")}


def page(browser, side, call, pictures=None, script=None):
    """Like that of the panels. script is a file whose names stay its own."""
    game = HERE.parent / "game-windows"
    if script:
        art = {"sheet": scene.picture("character-sheet.png"), "wheel": scene.picture("gamepad-wheel.png")}
        call = "(()=>{const ART=%s;%s\nreturn %s})()" % (json.dumps(art), "\n".join(file.read_text(encoding="utf-8") for file in script), call)
    return look.page(browser, side, call, pictures, (game / "bench.js", game / "parts.js", HERE / "finish.js"), "const CASTINGS={};")


def places(file):
    """[name, left, top] of every piece on its sheet, with its edge of shade."""
    text = (TABLES / file).read_text(encoding="utf-8")
    return {name.lower(): (int(x) - int(edge), int(y) - int(edge)) for name, x, y, edge in re.findall(r"\[(?:HERO|PIECE|FITTING)_(\w+)\] = \{ (\d+), (\d+), \d+, \d+, (\d+),", text)}


def size(file, prefix):
    return [int(re.search(prefix + r"_%s = (\d+)" % side, (TABLES / file).read_text(encoding="utf-8"))[1]) for side in ("WIDTH", "HEIGHT")]


def jobs(side):
    """Everything one side needs: what it is, and the page that makes it."""
    actions = {"actions": scene.picture("inventory-actions.png")}
    yield "board", lambda browser: page(browser, side, "make(['board'],pictures)", actions)
    yield "PIECE", lambda browser: page(browser, side, "make(%s,pictures)" % json.dumps(next(names for names in windows.WORK if "button" in names)), actions)
    yield "FITTING", lambda browser: page(browser, side, "make(%s,pictures)" % json.dumps(next(names for names in fittings.WORK if "sign" in names)), actions, [HERE.parent / "game-fittings/fittings.js"])
    for names in hero.WORK:
        if side == 1 or not names[0].startswith(("works", "wheels")):
            yield "hero", lambda browser, names=names: page(browser, side, "toned(%s)" % json.dumps(names), {}, [HERE.parent / "game-hero/hero.js", HERE / "sheet.js"])
    for name in SCENES[side]:
        yield "sheet", lambda browser, name=name: page(browser, side, "makeSheet(%s,pictures)" % json.dumps(name), None, [HERE.parent / "game-hero/hero.js", HERE / "sheet.js"])


def assemble(browser, side, results):
    """The three sheets of a side and the lines of its table. results are (kind, what its page returned)."""
    name, rows, pictures, tones = ("technology", "magick")[side - 1], [], {}, {}
    for number, (kind, found) in enumerate(results):
        if kind == "hero":
            tones |= found
        elif kind == "board":
            board = found["board"]
        elif kind in KEYS:
            edges = json.loads(found["places"])
            for key in KEYS[kind]:
                pictures[key] = found[key]
                rows.append({"owner": "%s_%s" % (kind, key.upper()), "layer": kind, "step": 0, "picture": key, "left": -edges[key]["edge"], "top": -edges[key]["edge"]})
        else:
            for row in json.loads(found["lists"])["rows"]:
                key = "q%d_%s" % (number, row["picture"])
                pictures[key] = found[row["picture"]]
                rows.append(row | {"picture": key})
    script = [HERE.parent / "game-hero/hero.js", HERE / "sheet.js"]
    laid = [(key, *at) for key, at in places("modern_game_hero.inc").items() if key in tones]
    made = page(browser, side, "again(%s,%d,%d,pictures,%s)" % (json.dumps(laid), *size("modern_game_hero.inc", "GAME_HERO"), json.dumps("aptitude-%s-hero.png" % name)), tones, script)
    made |= {"aptitude-%s-board.png" % name: board} | page(browser, side, "finishSheet(%s,pictures)" % json.dumps(rows), pictures, script)
    return made


def run(browser):
    work = [(side, *job) for side in (1, 2) for job in jobs(side)]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda job: (job[0], job[1], job[2](browser)), work))
        made = list(pool.map(lambda side: assemble(browser, side, [(kind, found) for of, kind, found in results if of == side]), (1, 2)))
    return finish(made)


def finish(made):
    table, sides, pictures = HEAD, "static const SheetSide sheet_sides[] = {\n", {}
    for name, side in zip(("technology", "magick"), made):
        table += side.pop("table")
        sides += '    { "modern-ui/aptitude-%s-hero.png", "modern-ui/aptitude-%s-board.png", "modern-ui/aptitude-%s-sheet.png", %s, %s_sheet, SDL_arraysize(%s_sheet) },\n' % (name, name, name, side.pop("height"), name, name)
        pictures |= side
    return pictures | {"modern_aptitude_sheet_pieces.inc": table + sides + "};\n"}


HEAD = """/* Written by tools/aptitude-look/export_sheet.py: where the finish of the character sheet lies for both sides. */
enum {
    LOOK_CORNER = HERO_COUNT, /* four: the corners of the case */
    LOOK_NUT = LOOK_CORNER + 4,
    LOOK_CREST, /* two: the middle of the upper and of the lower edge */
    LOOK_STEM = LOOK_CREST + 2, /* three: pipes or roots between the columns */
    LOOK_COUPLING = LOOK_STEM + 3, /* two: on the upper and on the lower rim of the black field */
    LOOK_ENGINE = LOOK_COUPLING + 2, /* the governor or the large ball, from its middle */
    LOOK_GOVERNOR,
    LOOK_SPHERE,
    LOOK_PEARL,
    LOOK_SPARK,
    LOOK_DARK,
    LOOK_LAMP_FRAME, /* light of the lower number, or of the upper, on the frame of a skill */
    LOOK_ENGINE_FRAME, /* and that of the large ball */
};
typedef enum SheetLayer {
    LOOK_LAID,
    LOOK_ABOVE, /* over what moves */
    LOOK_LIT, /* adds light */
    LOOK_FILM,
    LOOK_PIECE, /* a piece of game-pieces.png in the metal of the side */
    LOOK_FITTING, /* the same of game-fittings.png */
} SheetLayer;
typedef struct SheetLook {
    short owner, layer, step, x, y, w, h;
    float left, top; /* from the place of its owner, in pixels of the picture */
} SheetLook;
typedef struct SheetSide {
    const char *hero, *board, *look; /* the first two are as large as game-hero.png and game-board.png */
    int height;
    const SheetLook* rows;
    int count;
} SheetSide;
"""

if __name__ == "__main__":
    windows.main(__doc__, run)
