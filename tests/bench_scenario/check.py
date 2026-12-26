"""Asset-free checks for the real scenario parser and pre-start engine gates."""

import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PARSER = ROOT / "source/src/bench_scenario_parse.inc"
MENU = ROOT / "source/src/ui/mainmenu_ui.c"
TRACE = ROOT / "source/first_party/tig/src/bench_trace.c"
ALIGN = ROOT / "source/src/bench_scenario_align.inc"
SCENARIO = ROOT / "source/src/bench_scenario.inc"
SCROLL = ROOT / "source/src/game/scroll.h"
prefix = r"""
#include <assert.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
"""
parser = r"""
static void parse(const char* body, bool expected) {
    ScenarioPlan plan = {.count = 99};
    assert(scenario_parse((const unsigned char*)body, strlen(body), &plan) == expected);
    if (!expected) assert(plan.count == 99);
    else assert(plan.steps[0].op == SC_LOAD && plan.steps[plan.count - 1].op == SC_END);
}
"""
menu = r"""
enum { MM_WINDOW_MAINMENU = 2, MM_WINDOW_SINGLE_PLAYER = 5, MM_WINDOW_LOAD_GAME = 7 };
static bool mainmenu_ui_active, mainmenu_ui_gsi_loaded, interrupted, menu_ready, tutorial;
static int mainmenu_ui_window_type, dword_5C3FB8, select_calls, load_calls;
static struct { int cnt; } mainmenu_ui_load_game_window_info;
static struct { int count; } mainmenu_ui_gsl;
static struct { int version; } mainmenu_ui_gsi;
static bool modern_tutorial_active(void) { return tutorial; }
static bool bench_scenario_interrupted(void) { return interrupted; }
static bool bench_scenario_menu_ready(void) { return menu_ready; }
static void mainmenu_ui_close(bool back) { assert(!back); mainmenu_ui_active = false; }
static void mainmenu_ui_open(void) { assert(!mainmenu_ui_active); mainmenu_ui_active = true; }
static void modern_mainmenu_save_select(int index) {
    assert(index == 0 && mainmenu_ui_window_type == MM_WINDOW_LOAD_GAME); ++select_calls;
}
static void sub_5480C0(int action) {
    assert(action == 2 && mainmenu_ui_window_type == MM_WINDOW_LOAD_GAME);
    ++load_calls;
    if (dword_5C3FB8) mainmenu_ui_active = false;
}
static void prepare(int count, int version, bool result) {
    mainmenu_ui_active = mainmenu_ui_gsi_loaded = menu_ready = true;
    interrupted = tutorial = false;
    mainmenu_ui_window_type = MM_WINDOW_MAINMENU;
    mainmenu_ui_load_game_window_info.cnt = mainmenu_ui_gsl.count = count;
    mainmenu_ui_gsi.version = version;
    dword_5C3FB8 = result;
    select_calls = load_calls = 0;
}
"""
cases = r"""
static bool ready(void) { return true; }
int main(void) {
    uint64_t keys, buttons;
    assert(!bench_scenario_event(SDL_EVENT_KEY_DOWN, false) && !event_fixture_interrupted());
    bench_scenario_arm(ready);
    assert(!bench_scenario_event(0, false) && !event_fixture_interrupted());
    assert(!bench_scenario_event(SDL_EVENT_WINDOW_FOCUS_LOST, false) && !event_fixture_interrupted());
    assert(bench_scenario_event(SDL_EVENT_WINDOW_FOCUS_LOST, true) && event_fixture_interrupted());
    // Gain within the same SDL drain must not clear the interruption.
    assert(!bench_scenario_event(SDL_EVENT_WINDOW_FOCUS_GAINED, true));
    assert(bench_scenario_focus_lost() && event_fixture_interrupted());
    assert(bench_scenario_event(SDL_EVENT_KEY_UP, false) && event_fixture_interrupted());
    assert(bench_scenario_event(SDL_EVENT_MOUSE_BUTTON_DOWN, false));
    assert(bench_scenario_event(SDL_EVENT_MOUSE_BUTTON_UP, false));
    assert(bench_scenario_event(SDL_EVENT_QUIT, false));
    bench_scenario_inputs(&keys, &buttons);
    assert(keys == 1 && buttons == 2);
    parse("load\nstill 4\npan -100 0\nstill 4\npan 0 0\nend\n", true);
    parse("load\nstill 30\nstill 30\npan 0 -200\nend\n", true);
    parse("load\nstill 3\nalign 244272 -3487068\nstill 10\npan -100 0\nend\n", true);
    parse("load\nstill 3\nalign 2147483647 -2147483648\nend\n", true);
    parse("load\nstill 3\nalign 2147483648 -2147483648\nend\n", false);
    parse("load\nstill 3\nalign 2147483647 -2147483649\nend\n", false);
    parse("load\nalign 0 0\nstill 3\nend\n", false);
    parse("load\nstill 3\nstill 10\nalign 0 0\nend\n", false);
    parse("load\nstill 3\nalign 0 0\nalign 0 0\nend\n", false);
    parse("load\nstill 3\nalign 0  0\nend\n", false);
    parse("load\nstill 3\nalign 0 -0\nend\n", false);
    parse("load\nstill 3\nalign 00000 0\nend\n", false);
    parse("load\nstill 3\nalign 0 0 extra\nend\n", false);
    parse("load\nstill 3\npan -2147483648 0\nend\n", false);
    parse("load\nstill 0\nend\n", false);
    parse("load\nstill 01\nend\n", false);
    parse("load\nstill 31\nend\n", false);
    parse("load\nstill 30\nstill 30\nstill 1\nend\n", false);
    parse("load\nstill 4\npan -201 0\nend\n", false);
    parse("load\nstill 4\npan -0 0\nend\n", false);
    parse("load\nstill 4\npan 1  0\nend\n", false);
    parse("load\nstill 4\nload\nend\n", false);
    parse("load\nstill 4\nend\nquit\n", false);
    parse("load\nstill 4\nend", false);
    parse("load\r\nstill 4\nend\n", false);
    parse("load\npan 0 0\nend\n", false);
    parse("still 1\nend\n", false);
    prepare(1, 25, true);
    assert(mainmenu_bench_load() && select_calls == 1 && load_calls == 1 && !mainmenu_ui_active);
    prepare(0, 25, true);
    assert(!mainmenu_bench_load() && !select_calls && !load_calls);
    prepare(2, 25, true);
    assert(!mainmenu_bench_load() && !select_calls && !load_calls);
    prepare(1, 24, true);
    assert(!mainmenu_bench_load() && select_calls == 1 && !load_calls);
    prepare(1, 25, false);
    assert(!mainmenu_bench_load() && load_calls == 1);
    prepare(1, 25, true); tutorial = true;
    assert(!mainmenu_bench_load() && !select_calls && !load_calls);
    prepare(1, 25, true); interrupted = true;
    assert(!mainmenu_bench_load() && !select_calls && !load_calls);
    puts("{\"parser\":\"pass\",\"load_branch_with_test_doubles\":\"pass\",\"input_gate\":\"pass\"}");
}
"""

with tempfile.TemporaryDirectory(prefix="mrv839-no-assets-") as directory:
    work = Path(directory)
    source = MENU.read_text()
    start = source.index("static bool mainmenu_bench_load(void)\n{")
    fn = source[start:source.index("\n}", start) + 2]
    fixture = work / "test.c"
    event_code = TRACE.read_text().split("static bool (*scenario_before_load)(void);")[-1].rsplit("#endif", 1)[0]
    event_code = "static bool (*scenario_before_load)(void);" + event_code
    event_code = event_code.replace("bench_scenario_menu_ready", "event_fixture_menu_ready")
    event_code = event_code.replace("bench_scenario_interrupted", "event_fixture_interrupted")
    event_types = re.findall(r"case (SDL_EVENT_[A-Z_]+):", event_code)
    enum = "enum { SDL_EVENT_WINDOW_FOCUS_GAINED, " + ", ".join(event_types) + " };\n"
    fixture.write_text(prefix + PARSER.read_text() + parser + menu + fn + enum + event_code + cases)
    run = work / "test"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(fixture), "-o", str(run)], check=True)
    subprocess.run([run], check=True)

    scroll = SCROLL.read_text()
    scroll_api = scroll[scroll.index("typedef enum ScrollDirection"):scroll.index("typedef void (*ScrollFunc)")]
    scroll_api += scroll[scroll.index("enum { SCROLL_BENCH_DIRECTIONS"):scroll.index("bool scroll_bench_active")]
    engine = SCENARIO.read_text()
    structures = engine[engine.index("typedef struct {"):engine.index("// This clock")]
    guards = engine[engine.index("static bool scenario_ok(void)\n{"):engine.index("static void scenario_emit_boundary")]
    body = engine[engine.index("static int scenario_exit(void)"):engine.rindex("#endif")]
    align_case = Path(__file__).with_name("align.c").read_text()
    fixture.write_text(prefix + PARSER.read_text() + scroll_api
                       + '''#define LOCATION_GET_X(v) ((v)&0xFFFFFFFF)
#define LOCATION_GET_Y(v) (((v) >> 32) & 0xFFFFFFFF)
typedef struct { int64_t tile; int offset_x, offset_y; } FixtureState;
typedef struct { int unused; } BenchPathTrace;
typedef struct { FixtureState last; BenchPathTrace preview; bool saved, save_invoked; } FixtureBuild;
typedef struct { int unused; } RouteProbe;
typedef struct { int unused; } RouteControl;
static BenchPathTrace path_bench_trace_latest(void) { return (BenchPathTrace){0}; }
static void path_bench_trace_end(void) {}
static void fixture_trace_json(const BenchPathTrace* trace) { (void)trace; }
static bool route_probe_valid_stop(const char* reason) { (void)reason; return false; }
static const char* route_control_step(RouteControl* control, const FixtureState* st, uint64_t now, uint64_t deadline, bool* done)
{ (void)control;(void)st;(void)now;(void)deadline;(void)done;return "unexpected_control"; }
static const char* route_probe_state_reason(const RouteProbe* probe, const FixtureState* st)
{ (void)probe; (void)st; return NULL; }
typedef struct {
    uint64_t generation, requested, shown, incomplete, rejected, output, texture, pack, memory;
} BenchScenarioCounts;
static const char* route_probe_step(RouteProbe* probe, const FixtureState* st, const BenchScenarioCounts* w, uint64_t now, uint64_t deadline, bool* done)
{ (void)probe;(void)st;(void)w;(void)now;(void)deadline;(void)done;return "unexpected_probe"; }
static bool fixture_valid_stop(const char* reason) { (void)reason; return false; }
static bool modern_autosave_bench_fixture_requested(void) { return false; }
static bool fixture_state_read(FixtureState* s, bool read_goal) { (void)s; (void)read_goal; return false; }
static bool fixture_state(FixtureState* s) { return fixture_state_read(s, true); }
static const char* fixture_build_step(FixtureBuild* b, const FixtureState* s,
    uint64_t n, const char* t, bool* c) {
    (void)b; (void)s; (void)n; (void)t; (void)c; return "unexpected_fixture_mode";
}
'''
                       + align_case.replace("/* PLAN */", ALIGN.read_text())
                         .replace('typedef struct {\n    uint64_t generation, requested, shown, incomplete, rejected, output, texture, pack, memory;\n} BenchScenarioCounts;', "").replace("/* STATE */", structures).replace("/* ENGINE GUARD */", guards)
                         .replace("/* ENGINE TICK */", body))
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    "-I", str(SCROLL.parent), str(fixture), "-o", str(run)], check=True)
    subprocess.run([run], check=True)

    scrolling = SCROLL.with_suffix(".c").read_text()
    native_start = scrolling.index("void scroll_bench_start(int direction)\n{")
    native_end = scrolling.index("\n}\n", native_start) + len("\n}\n")
    native = scrolling[native_start:native_end]
    bridge_start = scrolling.index("bool scroll_bench_steps(")
    bridge = scrolling[bridge_start:scrolling.index("#endif", bridge_start)]
    diagnostic = scrolling[scrolling.index("static bool scroll_bench_record_rate;"):
                           scrolling.index("bool scroll_bench_active(void)")]
    rate_case = Path(__file__).with_name("scroll_rate.c").read_text()
    pan_start = engine.index("            // The original timed steps of an arrow key")
    pan = engine[pan_start:engine.index("            return true;", pan_start)]
    fixture.write_text(prefix + scroll_api + '#define ARC_BENCH_SCENARIO_LINUX 1\n'
                       + rate_case.replace("/* OBSERVATION */", diagnostic).replace("/* NATIVE SCROLL START */", native)
                         .replace("/* BENCH BRIDGE */", bridge).replace("/* ENGINE PAN */", pan))
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    "-I", str(SCROLL.parent), str(fixture), "-o", str(run)], check=True)
    subprocess.run([run], check=True)

    if len(sys.argv) > 1:
        engine = Path(sys.argv[1]).resolve()

        def engine_refuses(path, reason, **overrides):
            env = dict(os.environ, ARC_BENCH_SCENARIO=str(path), SDL_VIDEO_DRIVER="invalid")
            env.pop("DISPLAY", None)
            env.pop("WAYLAND_DISPLAY", None)
            env.pop("ARC_BENCH_X11_ESCAPE", None)
            env.pop("SDL_EVENT_LOGGING", None)
            env.update(overrides)
            result = subprocess.run([engine, "--renaissance-launcher"], cwd=work, env=env,
                                    capture_output=True, text=True, timeout=5)
            assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
            receipts = [json.loads(line.removeprefix("ARC_SCENARIO "))
                        for line in result.stdout.splitlines() if line.startswith("ARC_SCENARIO ")]
            assert receipts == [{"event": "exit", "outcome": "invalid", "reason": reason,
                                 "keyboard": 0, "mouse_buttons": 0, "player_quit": False}], receipts

        input_path = work / "plan"
        cases = (b"load\nstill 1\nunknown\nend\n", b"load\nstill 1\x00\nend\n",
                 b"load\n" + b"still 1\n" * 22 + b"end\n", b"x" * 4096)
        for payload in cases:
            input_path.write_bytes(payload)
            engine_refuses(input_path, "invalid_scenario_file")
        input_path.write_bytes(b"load\nstill 1\nend\n")
        engine_refuses(input_path, "isolated_fixture_marker_required")
        engine_refuses(input_path, "input_payload_logging_not_allowed", SDL_EVENT_LOGGING="1")
        engine_refuses(input_path, "input_payload_logging_not_allowed", ARC_BENCH_X11_ESCAPE="1")
        alias = work / "alias"
        alias.symlink_to(input_path)
        engine_refuses(alias, "invalid_scenario_file")
        fifo = work / "fifo"
        os.mkfifo(fifo)
        engine_refuses(fifo, "invalid_scenario_file")
        print('{"engine_early_refusals":"pass","game_started":false,"windows_opened":0}')
