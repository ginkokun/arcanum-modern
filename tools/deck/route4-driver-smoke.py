#!/usr/bin/env python3
"""Exercise the fixed disposable-layer boundary with empty synthetic inputs."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

IMAGE = "localhost/arcanum-deck-sdk:2"
SCOPE = "MRV-736/346/route4/1:east/one-classic-hd-pair"
ENGINE = "dc1f001bc14dad13ca4c3f8ab1a8e4cab89dcdc5"
GUEST = """
import json, os, socket
from pathlib import Path

mode = os.environ["MODE"]
assert mode in ("classic", "hd")
assert set(Path("/sys/class/net").iterdir()) == {Path("/sys/class/net/lo")}
for family, address in [(socket.AF_INET, ("192.0.2.1", 443)),
                        (socket.AF_INET6, ("2001:db8::1", 443))]:
    try:
        with socket.socket(family) as sock:
            sock.settimeout(1)
            sock.connect(address)
    except OSError:
        pass
    else:
        raise AssertionError("external connectivity")
assert set(Path("/fixture").iterdir()) == {Path("/fixture/empty")}
assert Path("/fixture/empty").read_bytes() == b""
for denied in ("/fixture/new", "/route4-root-write", "/tmp/write-test", "/dev/shm/write-test"):
    try:
        Path(denied).touch(exist_ok=False)
    except OSError:
        pass
    else:
        raise AssertionError("write outside assigned paths")
assert not list(Path("/scratch").iterdir())
assert not list(Path("/report").iterdir())
assert not any(k.startswith("ARC_") for k in os.environ)
store = Path("/scratch/store")
if mode == "hd":
    store.mkdir()
    (store / "active").write_text("synthetic-corners")
assert store.exists() == (mode == "hd")
Path("/scratch/working-save").touch()
Path("/report/result.json").write_text(json.dumps({
    "mode": mode, "temporary_corners": store.exists(), "network_interfaces": ["lo"]
}))
"""


class Blocked(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def expected_step(mode):
    hd = mode == "hd"
    env = {"ARC_HD_STATIC": str(int(hd)), "ARC_HD_ACTOR": "0", "ARC_BENCH": "1",
           "ARC_BENCH_FILE": "{output}/trace.csv", "ARC_HD_ROUTE_FILE": "{output}/route.csv"}
    if hd:
        env["ARC_HD_STORE"] = "{temporary_store}"
    return dict(cwd="{disposable_install}", argv=["./arcanum-modern"], graphics_mode=mode,
                clear_inherited_arc=True, env=env, fresh_layer=True)


def validate(plan):
    require(isinstance(plan, dict) and set(plan) == {
        "status", "scope", "engine", "receipt_sha256", "binary_sha256", "steps",
        "requires", "launch_authorized", "isolation_verified",
    }, "unexpected plan fields")
    require(plan["status"] == "plan_only" and plan["scope"] == SCOPE and plan["engine"] == ENGINE
            and plan["launch_authorized"] is False and plan["isolation_verified"] is False,
            "unexpected plan identity")
    require(all(isinstance(plan[key], str) and re.fullmatch("[0-9a-f]{64}", plan[key])
                for key in ("receipt_sha256", "binary_sha256")), "invalid plan digest")
    steps = plan["steps"]
    require(isinstance(steps, list) and len(steps) == 2, "expected exactly two operations")
    for step, mode in zip(steps, ("classic", "hd")):
        require(step == expected_step(mode) and step["fresh_layer"] is True
                and step["clear_inherited_arc"] is True, "unknown operation, command or path")
    require(plan["requires"] == ["independent_local_driver_and_isolation_check",
            "explicit_owner_approval", "verify_private_pins_and_fresh_layers",
            "discard_and_verify_after_each"], "unexpected plan requirements")


def podman(*args):
    return subprocess.run(["podman", *map(str, args)], check=True, capture_output=True,
                          text=True, timeout=30).stdout.strip()


def exercise(mode, scope, fixture, image):
    report = scope / mode
    report.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix=f"layer-{mode}-", dir=scope) as tmp:
        scratch = Path(tmp)
        mounts = {"/fixture": (fixture, False), "/scratch": (scratch, True), "/report": (report, True)}
        options = [f"--volume={host}:{guest}:{'rw' if writable else 'ro'}"
                   for guest, (host, writable) in mounts.items()]
        name = f"route4-smoke-{scratch.name}"
        try:
            cid = podman("create", "--name", name, "--pull=never", "--network=none", "--read-only",
                         "--read-only-tmpfs=false", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                         "--http-proxy=false", "--unsetenv-all",
                         "--no-hosts", "--workdir=/scratch", "--env=HOME=/scratch",
                         f"--env=MODE={mode}", *options, "--entrypoint=/usr/bin/python3",
                         image, "-IB", "-c", GUEST)
            metadata, = json.loads(podman("inspect", cid))
            host = metadata["HostConfig"]
            require(host["NetworkMode"] == "none" and host["ReadonlyRootfs"], "unexpected isolation")
            actual = {m["Destination"]: (Path(m["Source"]), m["RW"]) for m in metadata["Mounts"]}
            require(actual == mounts and len(actual) == len(metadata["Mounts"]), "unexpected host mount")
            podman("start", "--attach", cid)
            require((report / "result.json").is_file(), "fixture did not finish")
        finally:
            if subprocess.run(["podman", "container", "exists", name], check=False).returncode == 0:
                podman("rm", "--force", name)
            require(subprocess.run(["podman", "container", "exists", name], check=False).returncode == 1,
                    "layer cleanup could not be verified")


def decode(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON field")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", type=Path, help="dedicated owner-only synthetic experiment directory")
    args = parser.parse_args()
    os.umask(0o077)
    cwd = args.scope
    require(cwd.is_absolute() and cwd == cwd.resolve(strict=True) and cwd.is_dir()
            and cwd.stat().st_uid == os.getuid() and stat.S_IMODE(cwd.stat().st_mode) == 0o700
            and not any(ch in str(cwd) for ch in ":,\n"), "unsafe private test scope")
    marker = cwd / ".route4-synthetic-only"
    require(marker.is_file() and not marker.is_symlink() and marker.stat().st_size == 0,
            "unmarked synthetic workspace")
    # Stdin is data only. Neither commands nor mount options are taken from the plan.
    plan = json.loads(sys.stdin.buffer.read(8193), object_pairs_hook=decode)
    validate(plan)
    require(podman("info", "--format", "{{.Host.Security.Rootless}}") == "true", "rootless SDK required")
    image = podman("image", "inspect", "--format", "{{.Id}}", IMAGE)
    require(re.fullmatch(r"(sha256:)?[0-9a-f]{64}", image), "unexpected SDK image digest")
    receipt = cwd / ("used-" + plan["receipt_sha256"])
    try:
        receipt.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise Blocked("pair already attempted") from exc
    fixture = receipt / "fixture"
    fixture.mkdir(mode=0o700)
    (fixture / "empty").touch(exist_ok=False)
    try:
        for mode in ("classic", "hd"):
            exercise(mode, receipt, fixture, image)
    finally:
        shutil.rmtree(fixture)
    print(json.dumps({"result": "synthetic_pair_pass", "operations": ["classic", "hd"],
                      "game_launched": False, "disposable_layers_removed": True}))


if __name__ == "__main__":
    try:
        main()
    except (Blocked, OSError, ValueError, subprocess.SubprocessError) as exc:
        message = str(exc) if isinstance(exc, Blocked) else type(exc).__name__
        print(json.dumps({"result": "blocked", "reason": message}))
        sys.exit(1)
