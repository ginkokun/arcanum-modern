"""Walk the synthetic screens with real capture, OCR and clicks. Refuses the real desktop.

usage: check_isolated.py ASSETS [SCENARIO...]    (started by run_isolated.sh)
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import screens
import window

# scenario: (outcome, clicks)
EXPECTED = {
    "full": ("play", 7), "returning": ("play", 4),
    "always_blank": ("no_known_screen_after_launch", 0), "foreign": ("no_known_screen_after_launch", 0),
    "frozen": ("no_known_screen_after_main_menu", 1), "back": ("went_back_to_main_menu", 2), "skipped": ("skipped_single_player", 1),
    "wrong_character_screen": ("no_known_screen_after_new_or_ready", 3),
    "only_silent_dialogue": ("no_known_screen_after_ready_character", 4),
    "only_dialogue": ("no_known_screen_after_ready_character", 4), "only_combat": ("combat_not_expected", 4),
    "only_no_hud": ("no_known_screen_after_ready_character", 4),
}


def check(scenario, assets, folder):
    env = dict(os.environ, SDL_VIDEODRIVER="x11")
    log, frame, states = folder / f"{scenario}.log", folder / "frame.ppm", []
    limits = screens.LIMITS if EXPECTED[scenario][0] == "play" else (16, 16, 16)
    with log.open("wb") as out:
        child = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("synthetic_ui.py")), scenario, assets], env=env, stdout=out, stderr=subprocess.STDOUT)
    started = time.monotonic()
    try:
        for _ in range(40):
            time.sleep(.5)
            try:
                w = int(window.run(["xdotool", "getactivewindow"], env=env))
                if str(child.pid) in window.run(["xprop", "-id", str(w), "_NET_WM_PID"], env=env):
                    break
            except window.ToolError:
                pass
        else:
            raise RuntimeError("own_window_not_found")

        def look():
            window.capture(w, frame, env)
            width, height = window.size(w, env)
            return window.Reader(frame, screens.density(height), env), width, height

        try:
            screens.walk(look, lambda x, y: window.click(w, x, y, env), lambda x, y: window.move(w, x, y, env), time.sleep, time.monotonic, states.append, limits)
            outcome = "play"
        except screens.Stop as stop:
            outcome = str(stop)
    except Exception as error:
        outcome = "error:" + str(error)
        print(json.dumps({"scenario": scenario, "error": getattr(error, "detail", None)}), file=sys.stderr, flush=True)
    finally:
        child.terminate()
        child.wait(5)
    lines = log.read_text().splitlines()
    clicks = [line for line in lines if line.startswith("click")]
    misses = sum(line.endswith("miss") for line in clicks)
    ok = (outcome, len(clicks)) == EXPECTED[scenario] and not misses
    print(json.dumps({"scenario": scenario, "ok": ok, "outcome": outcome, "states": states, "clicks": len(clicks), "missed": misses,
                      "seconds": round(time.monotonic() - started, 1), **({} if ok else {"log": lines[-6:]})}), flush=True)
    return ok


if __name__ == "__main__":
    if os.environ.get("EDGE_LOCATION_ISOLATED") != "1" or not os.environ.get("XDG_RUNTIME_DIR", "").startswith("/dev/shm/edge-location."):
        sys.exit("refused: start this with run_isolated.sh")
    window.self_test()
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as tmp:
        window.private_path = tmp
        results = [check(s, sys.argv[1], Path(tmp)) for s in sys.argv[2:] or EXPECTED]
    print("PASS" if all(results) else "FAIL", len(results))
    sys.exit(not all(results))
