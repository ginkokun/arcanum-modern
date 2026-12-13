"""Rootless Deck integration test. Uses an existing SDK and synthetic data."""
import contextlib
import copy
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

driver = Path(__file__).resolve().parents[1] / "tools/deck/route4-driver-smoke.py"
planner_tests = Path(__file__).with_name("test_route4_plan.py")
scope_parent, = sys.argv[1:]
# Obtain the real planner's plan using its existing synthetic metadata fixture.
sys.argv[1:] = []
with contextlib.redirect_stdout(io.StringIO()):
    plan = runpy.run_path(str(planner_tests))["plan"]



def call(scope, plan):
    proc = subprocess.run([sys.executable, "-IB", driver, scope], input=json.dumps(plan),
                          text=True, capture_output=True, timeout=100)
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


with tempfile.TemporaryDirectory(dir=scope_parent) as tmp:
    scope = Path(tmp)
    assert call(scope, plan) == (1, {"result": "blocked", "reason": "unmarked synthetic workspace"})
    marker = scope / ".route4-synthetic-only"
    marker.touch()
    for field, value in (("argv", ["/bin/sh", "-c", "exit 0"]), ("cwd", "/game"),
                         ("env", {"ARC_HD_STORE": "/unrecognized"})):
        bad = copy.deepcopy(plan)
        bad["steps"][1][field] = value
        assert call(scope, bad) == (1, {"result": "blocked", "reason": "unknown operation, command or path"})
        assert list(scope.iterdir()) == [marker]
    code, result = call(scope, plan)
    assert code == 0 and result["result"] == "synthetic_pair_pass", result
    receipt, = (p for p in scope.iterdir() if p != marker)
    assert {p.name for p in receipt.iterdir()} == {"classic", "hd"}
    for mode in ("classic", "hd"):
        report = json.loads((receipt / mode / "result.json").read_bytes())
        assert report == {"mode": mode, "temporary_corners": mode == "hd", "network_interfaces": ["lo"]}
    assert call(scope, plan) == (1, {"result": "blocked", "reason": "pair already attempted"})
print("route4 disposable driver smoke passed")
