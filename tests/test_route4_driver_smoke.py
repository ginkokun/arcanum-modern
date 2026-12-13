"""Rootless Deck integration test. Uses an existing SDK and synthetic data."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch

driver = Path(__file__).resolve().parents[1] / "tools/deck/route4-driver-smoke.py"
planner_tests = Path(__file__).with_name("test_route4_plan.py")
scope_parent, = sys.argv[1:]
# Obtain the real planner's plan using its existing synthetic metadata fixture.
sys.argv[1:] = []
with contextlib.redirect_stdout(io.StringIO()):
    plan = runpy.run_path(str(planner_tests))["plan"]



def call(scope, plan):
    proc = subprocess.run([sys.executable, "-IB", driver, scope], input=json.dumps(plan),
                          text=True, capture_output=True, timeout=100,
                          env=dict(os.environ, CONTAINER_HOST="unix:///nonexistent-route4-test.sock",
                                   CONTAINER_CONNECTION="untrusted-remote"))
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def check_cleanup(scope, failure):
    api = runpy.run_path(str(driver))
    cid = "a" * 64
    calls = []

    def podman(*args, check=True):
        calls.append(args)
        if args[0] == "create":
            if failure == "create":
                raise subprocess.CalledProcessError(125, args, output=cid)
            return subprocess.CompletedProcess(args, 0, stdout=cid)
        if args[:2] == ("container", "inspect"):
            owner = next(a.split("=", 1)[1] for a in calls[0] if a.startswith("org.arcanum.route4.owner="))
            label = "foreign" if failure == "owner" else owner
            observed_id = ("b" * 64) if failure == "id" else cid
            metadata = dict(Id=observed_id, Config={"Labels": {"org.arcanum.route4.owner": label}},
                            HostConfig={"NetworkMode": "host"})
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps([metadata]))
        if args[:2] == ("container", "exists"):
            return subprocess.CompletedProcess(args, 1)
        assert args == ("rm", "--force", cid), args
        return subprocess.CompletedProcess(args, 0)

    with patch.dict(api["exercise"].__globals__, podman=podman):
        try:
            api["exercise"]("classic", scope, scope / "fixture", "c" * 64)
        except (api["Blocked"], subprocess.CalledProcessError):
            pass
        else:
            raise AssertionError("invalid container was accepted")
    remaining = calls[1:]
    if failure == "create":
        assert not remaining
    elif failure in ("owner", "id"):
        assert remaining == [("container", "inspect", cid)]
    else:
        assert remaining == [("container", "inspect", cid), ("container", "inspect", cid),
                             ("rm", "--force", cid), ("container", "exists", cid)]


with tempfile.TemporaryDirectory(dir=scope_parent) as tmp:
    for case in ("create", "owner", "id", "isolation"):
        directory = Path(tmp) / case
        directory.mkdir()
        check_cleanup(directory, case)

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
