"""Check the real Linux bench fixture code on test doubles and pre-start refusals."""
import json
import re
import signal
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "source/src"
with tempfile.TemporaryDirectory(prefix="s5-fixture-no-assets-") as directory:
    work = Path(directory)
    source = work / "fixture.c"
    fixture = (SRC / "bench_scenario_fixture.inc").read_text().replace('"/run/s5-fixture-gate"', '"gate"')
    source.write_text(Path(__file__).with_name("fixture_build.c").read_text()
                      .replace("/* PARSER */", (SRC / "bench_scenario_parse.inc").read_text())
                      .replace("/* BUILD */", fixture)
                      .replace("/* ROUTE */", (SRC / "bench_scenario_route_probe.inc").read_text())
                      .replace("/* CONTROL */", (SRC / "bench_scenario_route_control.inc").read_text()))
    binary = work / "fixture"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    native = subprocess.run([binary], cwd=work, capture_output=True, text=True)
    assert native.returncode == 0, native.stderr
    print(native.stdout, end="")
    prefix = "ARC_ROUTE_PROBE "
    rows = [json.loads(line.removeprefix(prefix)) for line in native.stdout.splitlines() if line.startswith(prefix)]
    start = [row for row in rows if row["event"] == "dialog_started"]
    assert start == [{"event": "dialog_started", "script": 17, "pc_tile": [61, 62],
                      "npc_tile": [71, 72], "elapsed_ms": 1234}]
    control_prefix = "ARC_ROUTE_CONTROL "
    control = [json.loads(line.removeprefix(control_prefix)) for line in native.stdout.splitlines()
               if line.startswith(control_prefix)]
    same = {"tile": [90226, 84176], "origin": [242860, -3487680]}
    load = {"event": "load", **same, "elapsed_ms": 0}
    def passed(elapsed, count=0):
        return [load, {"event": "hold_end", **same, "elapsed_ms": elapsed},
                {"event": "teardown", "completed": True, "reason": "end",
                 "fidget_onsets": count, "first_fidget_elapsed_ms": 4_000 if count else None}]
    def stopped(reason="route_control_active_goal", goal_type=None, fidget=False):
        goal = [{"event": "active_goal", "goal_type": goal_type,
                 "fidget": fidget, "elapsed_ms": 4_000}] if goal_type is not None else []
        return [load, *goal, {"event": "teardown", "completed": False, "reason": reason,
                              "fidget_onsets": 0, "first_fidget_elapsed_ms": None}]
    assert control == [*passed(60_000), *passed(30_000, 1),
                       *stopped(goal_type=2, fidget=True), *stopped(goal_type=3),
                       *stopped(goal_type=2, fidget=True), *passed(30_000, 2),
                       *stopped(goal_type=2, fidget=True),
                       *stopped(goal_type=-1), *stopped("route_control_tile_changed"),
                       *passed(30_000, 2)]
    progress = [row for row in rows if row["event"] == "progress"]
    assert len(progress) == 64 * 4
    assert all(row["hd"] == [1, 1, 0, 0, 0, 0, 0, 0] for row in progress)

    if sys.platform.startswith("linux"):
        # Synthetic process and deliberate signal, not the game. Disable
        # cores only for this process and verify native signal semantics.
        source.write_text(r"""#define _GNU_SOURCE
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <unistd.h>
""" + (SRC / "bench_scenario_crash.inc").read_text() + r"""
int main(int argc, char **argv) {
    const struct rlimit disabled = {0, 0};
    if ((argc != 2 && argc != 3) || setrlimit(RLIMIT_CORE, &disabled) != 0 || !scenario_crash_install()) return 2;
    if (argc == 3 && close(STDERR_FILENO) != 0) return 2;
    (void)raise(atoi(argv[1]));
    return 3;
}
""")
        subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror",
                        str(source), "-o", str(binary)], check=True)
        for sig in (signal.SIGSEGV, signal.SIGBUS, signal.SIGILL, signal.SIGFPE):
            died = subprocess.run([binary, str(int(sig))], capture_output=True, text=True)
            assert died.returncode == -sig, died
            assert re.fullmatch(r"ARC_CRASH signal=0x[0-9a-f]+ fault=0x0+ ip=0x[0-9a-f]+ "
                                r"sp=0x[0-9a-f]+ fp=0x[0-9a-f]+\n", died.stderr), died.stderr
        no_stderr = subprocess.run([binary, str(int(signal.SIGSEGV)), "closed"], capture_output=True, text=True)
        assert no_stderr.returncode == -signal.SIGSEGV and not no_stderr.stderr, no_stderr

    declined = [row for row in rows if row.get("result") == "refused"]
    assert len(declined) == 1
    assert declined[0]["game_time"] == [341, 1246], "refusal reused the pre-order game-time sample"
    assert declined[0]["tile"] == [90226, 84176] and declined[0]["offsets"] == [0, 0]

    if len(sys.argv) > 1:
        engine = Path(sys.argv[1]).resolve()
        env = dict(os.environ, SDL_VIDEO_DRIVER="invalid")
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "ARC_BENCH_SCENARIO", "ARC_BENCH_FIXTURE_BUILD",
                    "ARC_BENCH_FIXTURE_TOKEN", "ARC_BENCH_ROUTE_PROBE", "ARC_BENCH_ROUTE_CONTROL",
                    "ARC_BENCH_X11_ESCAPE", "SDL_EVENT_LOGGING"):
            env.pop(key, None)
        path = work / "walk.txt"
        path.write_bytes(b"load\nstill 3\nwalk 90228 84144\nstill 3\nsave\nend\n")
        cases = [
            ({"ARC_BENCH_SCENARIO": str(path)}, "ARC_SCENARIO ", "invalid_scenario_file"),
            ({"ARC_BENCH_ROUTE_PROBE": "1"}, "ARC_ROUTE_PROBE ", "route_probe_owned_entry_required"),
            ({"ARC_BENCH_ROUTE_CONTROL": "1"}, "ARC_ROUTE_CONTROL ", "route_control_owned_entry_required"),
            ({"ARC_BENCH_ROUTE_CONTROL": "1", "ARC_BENCH_ROUTE_PROBE": "1"},
             "ARC_ROUTE_CONTROL ", "route_control_owned_entry_required"),
            ({"ARC_BENCH_ROUTE_PROBE": "1", "ARC_BENCH_FIXTURE_BUILD": "1"},
             "ARC_ROUTE_PROBE ", "route_probe_owned_entry_required"),
            ({"ARC_BENCH_FIXTURE_BUILD": "1"}, "ARC_FIXTURE ", "fixture_owned_entry_required"),
            ({"ARC_BENCH_FIXTURE_BUILD": "1", "ARC_BENCH_SCENARIO": str(path),
              "ARC_BENCH_FIXTURE_TOKEN": "0" * 64}, "ARC_FIXTURE ", "fixture_owned_entry_required"),
        ]
        for change, prefix, reason in cases:
            result = subprocess.run([engine, "--renaissance-launcher"], cwd=work, env=env | change,
                                    timeout=5, capture_output=True, text=True)
            receipts = [json.loads(row[len(prefix):]) for row in result.stdout.splitlines() if row.startswith(prefix)]
            assert result.returncode == 1 and len(receipts) == 1, (result.stderr, result.stdout)
            assert receipts[0]["reason"] == reason and receipts[0]["keyboard"] == receipts[0]["mouse_buttons"] == 0
            assert not receipts[0].get("save_invoked")
        print('{"real_fixture_pre_start_refusals":7,"windows_opened":0,"game_launched":false}')
