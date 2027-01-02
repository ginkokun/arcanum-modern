#!/usr/bin/env python3
"""Rebuild the wood and metal of all windows of the game for a hero who leans to technology or to magick.

    python3 tools/aptitude-look/export_windows.py [--browser PATH] [--output DIR] [--places DIR]

The pieces are those of tools/game-windows, tools/game-fittings and tools/game-papers and the slip of
tools/world-panels, drawn in the materials of each side. windows.js keeps what differs from the plain pictures in
game/modern-ui. After a change of one of them this script has to run again. The case itself comes from
export_sheet.py. The places go to source/src/ui/modern_aptitude_windows_pieces.inc. A run takes about two minutes.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("aptitude_sheet_export", HERE / "export_sheet.py")
sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sheet)
FITTINGS, PAPERS = HERE.parent / "game-fittings/fittings.js", HERE.parent / "game-papers/papers.js"
# What has wood or metal, and what one page makes of it. Signs, marks and the shadows of what can be worn have none.
WORK = {
    "PIECES": (("tray", "counter"), ("doll",), ("steel", "card", "well", "name", "face", "lens"),
               ("strip", "strip_on", "strip_cut", "seam", "button", "button_on", "up", "down", "groove", "thumb", "slot", "sort", "drop", "use", "gamble", "art",
                "plate", "plate_on", "small_face", "pin", "small_board", "small_on")),
    "FITTINGS": (("paper",), ("field", "plate", "tabs"), ("clock", "box"),
                 ("title", "sign", "skill", "slate", "key", "bar", "screw", "plus", "previous", "next", "gears", "lamp", "less", "more", "most", "compass", "compass_on", "axle")),
    "PAPERS": (("book",), ("pad",)),
    "SLIP": ((),),
}
FILES = {"PIECES": "game-pieces", "FITTINGS": "game-fittings", "PAPERS": "game-papers", "SLIP": "game-slip"}


def plain(name):
    return "data:image/png;base64," + base64.b64encode((sheet.scene.ROOT / "game/modern-ui" / (FILES[name] + ".png")).read_bytes()).decode("ascii")


def draw(browser, side, kind, names):
    """The pieces of one page in the materials of the side, and of them what differs."""
    actions, finish = {"actions": sheet.scene.picture("inventory-actions.png")}, [HERE / "windows.js"]
    if kind == "SLIP":
        made = {"slip": sheet.page(browser, side, "slip()", {}, [HERE.parent / "world-panels/slip.js"])["game-slip.png"]}
        at = {"slip": (0, 0)}
    else:
        scripts = {"PIECES": None, "FITTINGS": [FITTINGS], "PAPERS": [FITTINGS, PAPERS]}[kind]
        made = sheet.page(browser, side, "%s(%s,pictures)" % ("makePapers" if kind == "PAPERS" else "make", json.dumps(names)), actions, scripts)
        at = sheet.places("modern_%s.inc" % FILES[kind].replace("-", "_"))
        names = made.keys() & at.keys()
        made = {name: made[name] for name in names}
    rows = [{"sheet": kind, "name": name, "x": at[name][0], "y": at[name][1]} for name in made]
    return sheet.page(browser, side, "windowParts(%s,pictures)" % json.dumps(rows), {kind: plain(kind)} | {kind + name: picture for name, picture in made.items()}, finish)


def run(browser):
    jobs = [(side, kind, names) for side in (1, 2) for kind, pages in WORK.items() for names in pages]
    rows, pictures = {1: [], 2: []}, {1: {}, 2: {}}
    with ThreadPoolExecutor(4) as pool:
        for number, ((side, *_), found) in enumerate(zip(jobs, pool.map(lambda job: draw(browser, *job), jobs))):
            for part in json.loads(found["lists"])["parts"]:
                key = "q%d_%s" % (number, part["picture"])
                pictures[side][key] = found[part["picture"]]
                rows[side].append(part | {"picture": key})
        made = list(pool.map(lambda side: sheet.page(browser, side, "windowSheet(%s,pictures)" % json.dumps(rows[side]), pictures[side], [HERE / "windows.js"]), (1, 2)))
    table, sides, files = HEAD, "static const WindowSide window_sides[] = {\n", {}
    for name, side in zip(("technology", "magick"), made):
        table += side.pop("table")
        sides += '    { "modern-ui/aptitude-%s-windows.png", %s, %s_windows, SDL_arraysize(%s_windows) },\n' % (name, side.pop("height"), name, name)
        files |= side
    return files | {"modern_aptitude_windows_pieces.inc": table + sides + "};\n"}


HEAD = """/* Written by tools/aptitude-look/export_windows.py: where the wood and metal of all windows lies for both sides. */
typedef struct WindowTone {
    short coat, x, y, w, h, left, top; /* the last two are its place on the sheet whose copy it is laid on */
} WindowTone;
typedef struct WindowSide {
    const char* path;
    int height; /* it is as wide as game-pieces.png */
    const WindowTone* rows;
    int count;
} WindowSide;
"""

if __name__ == "__main__":
    sheet.windows.main(__doc__, run)
