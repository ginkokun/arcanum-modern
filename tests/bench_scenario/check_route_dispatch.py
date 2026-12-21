"""Compile the real bench dispatcher with private test-only entry and no engine process."""
import ast
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "source/src"
entry_test = ast.parse(Path(__file__).with_name("check_route_entry.py").read_text())
doubles = next(ast.literal_eval(n.value) for n in entry_test.body
               if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "HARNESS" for t in n.targets))
doubles = doubles.split('static void parse(')[0]
for exact, replacement in (
    ("static uint64_t scenario_now(void) { return clock_value; }", "static uint64_t scenario_now(void);"),
    ("static bool scenario_ok(void) { return inputs_ok; }", "static bool scenario_ok(void);"),
    ("static bool scenario_mode(void) { return display_ok; }", "static bool scenario_mode(void);"),
    ("static RouteSurveyGuardResult route_survey_run_once(RouteSurveyRun* run)\n{",
     "static void interrupt_survey(void);\nstatic RouteSurveyGuardResult route_survey_run_once(RouteSurveyRun* run)\n{\n    interrupt_survey();"),
):
    assert doubles.count(exact) == 1
    doubles = doubles.replace(exact, replacement)
engine = (SRC / "bench_scenario.inc").read_text()
body = engine[engine.index("typedef struct {"):engine.rindex("#endif")]
harness = Path(__file__).with_name("route_dispatch.c").read_text()
with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_dispatch.c"
    exe = Path(work) / "route_dispatch"
    assert harness.count("/* REAL DISPATCHER */") == 1
    src.write_text(doubles + harness.replace("/* REAL DISPATCHER */", body), encoding="ascii")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-function", "-I", SRC, src, "-o", exe], check=True)
    output = subprocess.run([exe], check=True, stdout=subprocess.PIPE, text=True).stdout
runs = {}
for line in output.splitlines():
    prefix, data = line.split(" ", 1)
    if prefix == "TEST":
        label = data
        assert label not in runs
        runs[label] = []
    else:
        assert prefix in {"ARC_TEST_ROUTE_DISPATCH", "ARC_ROUTE_SURVEY"}, line
        runs[label].append(json.loads(data))
for label, events in runs.items():
    expected = {
        "save_boundary": ("wrong_save_copy", False, ["identity", "teardown", "exit"]),
        "missing_teardown": ("engine_exited_early", False, ["identity", "exit"]),
        "arrival": ("end", True, ["identity", "walk_observed", "teardown", "exit"]),
        "concealed": ("end", True, ["identity", "teardown", "exit"]),
        "dialog": ("route_probe_dialog", False, ["identity", "dialog_started", "walk_observed", "teardown", "exit"]),
        "focus": ("own_window_lost_focus", False, ["identity", "walk_observed", "teardown", "exit"]),
        "input": ("unexpected_input_or_close", False, ["identity", "walk_observed", "teardown", "exit"]),
        "autosave": ("route_probe_autosave_requested", False, ["identity", "walk_observed", "teardown", "exit"]),
        "graphics": ("gameplay_generation_zoom_or_hd_changed", False, ["identity", "walk_observed", "teardown", "exit"]),
        "survey_time_limit": ("time_limit", False, ["identity", "teardown", "exit"]),
        "survey_focus": ("own_window_lost_focus", False, ["identity", "teardown", "exit"]),
        "survey_input": ("unexpected_input_or_close", False, ["identity", "teardown", "exit"]),
        "survey_autosave": ("route_probe_autosave_requested", False, ["identity", "teardown", "exit"]),
        "shutdown": ("main_loop_exit", False, ["identity", "walk_observed", "teardown", "exit"]),
    }[label]
    reason, completed, names = expected
    assert [ev["event"] for ev in events] == names, (label, events)
    if label != "missing_teardown":
        assert events[-2]["reason"] == reason and events[-2]["completed"] is completed
    assert events[-1]["reason"] == reason and events[-1]["completed"] is completed
    assert events[-1]["save_invoked"] is False
assert len(runs) == 14
print("test-only real dispatcher: native route entry plus owned lifecycle, outer stops and ordered teardown")
