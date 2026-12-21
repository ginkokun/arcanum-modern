"""Synthetic gate tests; aa_compare.py exercises the trace reader separately."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import slice_accept as s


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def sample(folder, path, route, selected):
    slot = int(folder.name)
    size, scene = route["logical"], route["scene"]
    start = (s.bench.PLAN["logical"].index(size)*5+list(s.bench.PLAN["scenes"]).index(scene))*20
    physical = size == s.PRIMARY and slot in (11, 12, 15, 16, 19)
    w, h = map(int, size.split("x"))
    data = dict(n=6, seconds=60, p95_ms=16, p99_ms=17, miss_pct=0, bytes_per_flip=w*h*(12 if physical else 4))
    delay = stall if physical and route["entry"] == "warm-2" else 0
    data.update(observer_input_to_interactive_ms=1000+delay, all_paths_longest_gap_ms=20+delay)
    return ("a"*64, 1, 0), start+slot+1, f"{slot:064x}", f"{20+slot:064x}", data


with tempfile.TemporaryDirectory() as tmp, patch.object(s.bench, "run", sample):
    root, stall = Path(tmp), 0
    proof = dict(dict.fromkeys(s.CHECKS, True), **dict.fromkeys(s.HASHES, "a"*64),
                 output="3440x1440", fixed_hz=59.97, commit="1"*40, private="sensitive")
    write(root/"proof.json", proof)
    for size, scene, entry in s.CELLS:
        cell = root/size/scene/entry
        route = dict(logical=size, scene=scene, entry=entry, fixed_hz=59.97, tolerance_ms=500,
                     settings_sha256="b"*64, expected={k:k for k, _ in s.bench.cues(scene)})
        write(cell/"route.json", route)
        for slot in range(20):
            if scene == "transition":
                write(cell/str(slot)/"markers.json", {"observations": [[0, 1+s.ENTRIES.index(entry)]]})
            if size == s.PRIMARY and slot in (11, 12, 15, 16, 19):
                v = dict(dict.fromkeys(s.REASONS, 0), hd=4, rejected=1)
                counts = {"static": v, "actor": v}
                witness = cell/str(slot)/"visible.json"
                write(witness, counts)
    report = s.qualify(root)
    assert report["verdict"] == "pass" and "sensitive" not in json.dumps(report)
    stall = 9000
    assert s.qualify(root)["failures"] == ["1720x720/transition/warm-2/"+metric for metric in
                                          ("observer_input_to_interactive_ms", "all_paths_longest_gap_ms")]
    stall = 0
    write(cell/"route.json", dict(route, expected=list(route["expected"])))
    bad = s.qualify(root)
    assert bad["verdict"] == "inconclusive" and bad["gaps"] == ["3440x1440/transition/warm-5"]
    write(cell/"route.json", route)
    v["hd"] = 1
    write(witness, counts)
    assert s.qualify(root)["verdict"] == "fail"
    proof.update(owner_motion=None, protected_after="f"*64, picks=False)
    write(root/"proof.json", proof)
    report = s.qualify(root)
    assert "owner_motion" in report["gaps"] and {"picks", "protected"} <= set(report["failures"])
    assert report["verdict"] == "fail"
    assert s.pacing([20, 20]*5 + [20, 22]*4+[20, 19], False) == "fail"
    assert s.pacing([20, 20]*5 + [20, 21]*5, False) == "gap"
    assert s.pacing([0, 2]*5 + [0, 2]*5, True) == "gap"
    assert s.pacing([0, 0]*5 + [0, 1.01]*5, True) == "fail"
    assert s.pacing([None]*20, True) == "gap"

if __name__ == "__main__":
    # CI runs only the authored mount/transport/fixture mocks, never Podman.
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "test_s5_stationary_mountinfo", "test_s5_stationary_podman",
         "test_s5_stationary_mount_fixture", "test_s5_mount_fixture_cleanup",
         "test_s5_mount_fixture_history", "test_s5_stationary_history", "test_s5_stationary_backend",
         "test_s5_stationary_provider", "test_s5_stationary_kernel_whiteout",
         "test_s5_stationary_permission_plan", "test_s5_movement_admission", "test_s5_movement_integration"],
        cwd=Path(__file__).resolve().parent, check=True,
    )
