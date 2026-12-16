"""Check the real Linux bench fixture code on test doubles and pre-start refusals."""
import json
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
    source.write_text(Path(__file__).with_name("fixture_build.c").read_text().replace(
        "/* PARSER */", (SRC / "bench_scenario_parse.inc").read_text()).replace("/* BUILD */", fixture).replace("/* ROUTE */", (SRC / "bench_scenario_route_probe.inc").read_text()))
    binary = work / "fixture"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    native = subprocess.run([binary], cwd=work, capture_output=True, text=True)
    assert native.returncode == 0, native.stderr
    print(native.stdout, end="")
    prefix = "ARC_ROUTE_PROBE "
    rows = [json.loads(line.removeprefix(prefix)) for line in native.stdout.splitlines() if line.startswith(prefix)]
    declined = [row for row in rows if row.get("result") == "refused"]
    assert len(declined) == 1
    assert declined[0]["game_time"] == [341, 1246], "refusal reused the pre-order game-time sample"
    assert declined[0]["tile"] == [90226, 84176] and declined[0]["offsets"] == [0, 0]

    if len(sys.argv) > 1:
        engine = Path(sys.argv[1]).resolve()
        env = dict(os.environ, SDL_VIDEO_DRIVER="invalid")
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "ARC_BENCH_SCENARIO", "ARC_BENCH_FIXTURE_BUILD",
                    "ARC_BENCH_FIXTURE_TOKEN", "ARC_BENCH_ROUTE_PROBE", "ARC_BENCH_X11_ESCAPE", "SDL_EVENT_LOGGING"):
            env.pop(key, None)
        path = work / "walk.txt"
        path.write_bytes(b"load\nstill 3\nwalk 90228 84144\nstill 3\nsave\nend\n")
        cases = [
            ({"ARC_BENCH_SCENARIO": str(path)}, "ARC_SCENARIO ", "invalid_scenario_file"),
            ({"ARC_BENCH_ROUTE_PROBE": "1"}, "ARC_ROUTE_PROBE ", "route_probe_owned_entry_required"),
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
        print('{"real_fixture_pre_start_refusals":5,"windows_opened":0,"game_launched":false}')
