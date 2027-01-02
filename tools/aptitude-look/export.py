#!/usr/bin/env python3
"""Rebuild the finish of the panels over the world for a hero who leans to technology or to magick.

    python3 tools/aptitude-look/export.py [--browser PATH] [--output DIR] [--places DIR]

The panels, their materials and their light are those of tools/world-panels; look.js gives them the
wood and metal of each side and adds the fittings of every step. After a change of a panel this
script has to run again, so that the finish lies on it point for point. The wheels, the ball, the
stone and the pipes lie finished in traced/. Nothing is cut out of the original game.
The places of the pictures go to source/src/ui/modern_aptitude_pieces.inc. A headless Chrome,
Chromium or Edge does the work, four pages at once. A run takes one to two minutes.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("world_panels_export", HERE.parent / "world-panels/export.py")
panels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panels)
windows, scene = panels.windows, panels.scene
FITTED = ("bottom",), ("top",)
# These only change their wood and metal
TONED = (("plate", "plate_on", "purse", "purse_tall", "face_cover", "frame_keys", "key", "key_on", "tiny", "tiny_on", "eye", "scale", "scale_glass", "scale_rubbed", "target", "target_seat", "rail", "post", "spell_window", "trough"),
         ("order", "seat", "seat_on", "seat_wide", "seat_wide_on") + tuple("slat_%s%d" % (on, i) for on in ("", "on_") for i in range(5)),
         ("log",),
         ("talk_words", "talk_answers", "talk_glass", "talk_strap", "talk_up", "talk_down"))
# look.js gives the materials other values and reads what the light has made, so these lines of bench.js become open
OPEN = (("const brass=o=>", "let brass=o=>"), ("const clamp=", "const SIDE=%d,clamp="),
        ("g.putImageData(im,0,0);return cv}", "g.putImageData(im,0,0);Object.assign(this,{out,ow,oh,full});return cv}"))


def page(browser, side, call, pictures=None, scripts=(*panels.SCRIPTS, HERE.parent / "world-panels/slip.js", HERE / "finish.js", HERE / "look.js"), constants=""):
    """What the call returns: pictures as data URLs and texts, by name."""
    source = "\n".join(name.read_text(encoding="utf-8") for name in scripts)
    for old, new in OPEN:
        if source.count(old) != 1:
            raise SystemExit("bench.js has changed: " + old)
        source = source.replace(old, new.replace("%d", str(side)))
    if pictures is None:
        pictures = {"wheel": scene.picture("gamepad-wheel.png")} | {
            file.stem: "data:image/webp;base64," + base64.b64encode(file.read_bytes()).decode("ascii") for file in (HERE / "traced").glob("*.webp")}
    with tempfile.TemporaryDirectory(prefix="aptitude-look-", ignore_cleanup_errors=True) as directory:
        file = Path(directory, "page.html")
        file.write_text(windows.PAGE % (constants, source, "const layers=pictures=>" + call + ";", json.dumps(pictures)), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=20000", "--dump-dom", file.as_uri(),
        ], capture_output=True, timeout=600, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    return found


def run(browser):
    calls = [(side, "makeLook(%s,%s,pictures)" % (json.dumps(names), fitted)) for side in (1, 2)
             for names, fitted in [(names, "true") for names in FITTED] + [(names, "false") for names in TONED]] + [(side, "makeFilms(pictures)") for side in (1, 2)]
    lists = {(side, name): ([], {}) for side in (1, 2) for name in ("still", "live")}
    with ThreadPoolExecutor(4) as pool:
        for number, ((side, _), found) in enumerate(zip(calls, pool.map(lambda call: page(browser, *call), calls))):
            for name, pieces in json.loads(found["lists"]).items():
                for piece in pieces:
                    key = "q%d_%s" % (number, piece["picture"])
                    lists[side, name][1][key] = found[piece["picture"]]
                    lists[side, name][0].append(piece | {"picture": key})
        sheets = list(pool.map(lambda key: page(browser, key[0], "lookSheet(%s,%s,pictures)" % (json.dumps(key[1]), json.dumps(lists[key][0])), lists[key][1]), lists))
    table, heights = HEAD, []
    made = {}
    for sheet in sheets:
        table += sheet.pop("table").replace("&lt;", "<").replace("&gt;", ">")
        heights.append(sheet.pop("height"))
        made |= sheet
    for i, side in enumerate(("technology", "magick")):
        table = table.rstrip() + "\n" + ("" if i else "static const AptitudeSide aptitude_sides[] = {\n") + SIDE.format(side=side, still=heights[2 * i], live=heights[2 * i + 1])
    return made | {"modern_aptitude_pieces.inc": table + "};\n"}


HEAD = """/* Written by tools/aptitude-look/export.py: where the finish of both sides lies on its sheets. left and
 * top are the place on the panel, in pixels of its picture on world-panels.png. Step 0 is the whole panel
 * in the wood and metal of the side. */
typedef struct AptitudeFitting {
    short panel, step, x, y, w, h, left, top;
} AptitudeFitting;
enum { LOOK_LIGHT, LOOK_FACE, LOOK_TOP, LOOK_TOP_FACE, LOOK_OVER, LOOK_TRAIN, LOOK_NEEDLE, LOOK_NEEDLE_SHADE, LOOK_CAP, LOOK_BALL, LOOK_BEAD, LOOK_STONE, LOOK_DOT, LOOK_BOARD, LOOK_BOARD_END };
typedef struct AptitudeLight {
    short kind, step, from, to, face, x, y, w, h, left, top; /* seen while the step reached is one of from to to; face is the round button it falls on */
} AptitudeLight;
typedef struct AptitudeWay {
    short first, count;
    float length;
} AptitudeWay;
typedef struct AptitudeSide {
    const char *still, *live;
    int still_height, live_height; /* both are as wide as world-panels.png */
    const AptitudeFitting* fittings;
    int fitting_count;
    const AptitudeLight* lights;
    int light_count;
} AptitudeSide;
"""
SIDE = """    {{ "modern-ui/aptitude-{side}-still.png", "modern-ui/aptitude-{side}-live.png", {still}, {live},
        {side}_still, SDL_arraysize({side}_still), {side}_live, SDL_arraysize({side}_live) }},
"""

if __name__ == "__main__":
    windows.main(__doc__, run)
