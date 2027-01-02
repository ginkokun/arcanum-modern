#!/usr/bin/env python3
"""Rebuild the pieces of the panels over the world, and the slip that hints and messages lie on.

    python3 tools/world-panels/export.py [--browser PATH] [--output DIR] [--places DIR]

Materials and light are those of tools/game-windows; panels.js, sky.js, thermometer.js and slip.js have the parts. Nothing is cut out of
the original game: the signs on the buttons come from gamepad-wheel.png in game/modern-ui. The places
of the pieces on world-panels.png go to source/src/ui/modern_world_pieces.inc. A headless Chrome,
Chromium or Edge does the work, in several pages at once. A run takes about a minute.
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("game_windows_export", HERE.parent / "game-windows/export.py")
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)
scene = windows.scene
SCRIPTS = (HERE.parent / "game-windows/bench.js", HERE.parent / "game-windows/parts.js", HERE / "sky.js", HERE / "thermometer.js", HERE / "panels.js")

SIGNS = ("gear", "book", "map", "globe", "bag")
# What one page makes; the two panels and the log take longest. The order in the table is that of all lists.
WORK = (("bottom",), ("top",),
        tuple("key_" + name for name in SIGNS) + tuple("lit_" + name for name in SIGNS)
        + ("face_blank", "face_fight", "face_skills", "face_spells", "face_schematics", "face_cover"),
        ("purse", "coins", "frame_keys", "plate", "plate_on", "gauges", "key", "key_on", "tiny", "tiny_on", "sign_left", "sign_right", "sign_together", "sign_apart", "sign_plus",
         "liquid_health", "liquid_fatigue", "surface_health", "surface_fatigue", "bubble", "glass", "thread", "rings", "bar_health", "bar_fatigue", "bar_poison")
        + tuple("sand_%d" % i for i in range(15)),
        ("sky", "sky_pane") + tuple("moon_%d" % i for i in range(8)),
        # The fight
        ("order", "seat", "seat_on", "seat_wide", "seat_wide_on", "seat_can", "seat_can_wide", "seat_aim", "seat_aim_wide", "tube_ally", "tube_foe", "sign_cross",
         "eye", "scale", "scale_glass", "scale_rubbed", "scale_stays", "scale_taken", "scale_waits", "scale_missing", "scale_brim", "scale_index", "scale_point", "target", "target_seat", "rail", "post", "key_light", "spell_window", "thread_state", "purse_tall", "trough", "tube_health", "tube_fatigue", "tube_poison") + tuple("slat_%d" % i for i in range(5)) + tuple("slat_on_%d" % i for i in range(5)),
        ("log",),
        # The conversation
        ("talk_words", "talk_answers", "talk_glass", "talk_strap", "talk_up", "talk_down"),
        # What people say
        ("speech", "speech_shade", "speech_tail_shade"))


def page(browser, call):
    """What the call returns: pictures as data URLs and texts, by name."""
    source = "\n".join(name.read_text(encoding="utf-8") for name in SCRIPTS)
    with tempfile.TemporaryDirectory(prefix="world-panels-", ignore_cleanup_errors=True) as directory:
        file = Path(directory, "page.html")
        file.write_text(windows.PAGE % ("", source, "const layers=pictures=>" + call + ";", json.dumps({"wheel": scene.picture("gamepad-wheel.png")})), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=20000", "--dump-dom", file.as_uri(),
        ], capture_output=True, timeout=600, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    return found


def run(browser):
    made, places = {}, {}
    slip = windows.page(browser, "slip()", (HERE / "slip.js",))
    with ThreadPoolExecutor(len(WORK)) as pool:
        for found in pool.map(lambda names: page(browser, "makePanels(%s,pictures)" % json.dumps(names)), WORK):
            places |= json.loads(found.pop("places"))
            made |= found
    return slip | page(browser, "panelSheet(%s,%s,%s)" % (json.dumps([name for names in WORK for name in names]), json.dumps(places), json.dumps(made)))


if __name__ == "__main__":
    windows.main(__doc__, run)
