#!/usr/bin/env python3
"""Synthetic checks of the Deck check: parsing, replay comparison and its safety rules.

No game, display, container engine or private file is used; `podman` is a fake.
"""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/bench"))
import deck_check  # noqa: E402
import deck_guard  # noqa: E402
import deck_world_log as log  # noqa: E402

FAKE_PODMAN = r'''#!/usr/bin/env python3
import json, os, sys
path = os.environ["FAKE_PODMAN"]
state = json.load(open(path))
args = sys.argv[1:]
state["calls"].append(args)
command, code, mode = args[0], 0, state["mode"]
containers = state["containers"]
if command == "create":
    name = args[args.index("--name") + 1]
    label = args[args.index("--label") + 1].split("=", 1)[1]
    if any(c["name"] == name for c in containers.values()):
        code = 125
    else:
        ident = "a" * 64
        containers[ident] = {"name": name, "label": label}
        if mode == "create-lost":
            code = 125
        else:
            print(ident)
elif command == "ps":
    want = args[args.index("--filter") + 1].rsplit("=", 1)[1]
    print("\n".join(i for i, c in containers.items() if c["label"] == want))
elif command == "container":
    code = 125 if mode == "exists-error" else 0 if args[-1] in containers else 1
elif command == "inspect":
    print(args[-1], "someone-else" if mode == "foreign" else containers[args[-1]]["label"])
elif command == "rm":
    if mode == "stuck":
        code = 1
    else:
        containers.pop(args[-1], None)
elif command == "start":
    code = state["exit"]
json.dump(state, open(path, "w"))
sys.exit(code)
'''


def line(generation, *values, prefix="reason=0 "):
    counts = " ".join(f"world_{k}={v}" for k, v in zip(log.FIELDS, values))
    return f"VERBOSE: Graphics generation={generation} {prefix}{counts}\n".encode()


def rejected(function, *args):
    try:
        function(*args)
    except (ValueError, deck_check.Blocked):
        return True
    return False


def parsing():
    before = line(1, 5, 5, 0, 0, 0, 0, 0, 0)
    inside = [
        line(1, 7, 6, 1, 0, 0, 0, 0, 0),
        line(1, 999, 999, 0, 0, 0, 0, 0, 0, prefix="summary=1 "),
        b"Graphics generation=2 desired=Classic presented=Classic reason=0 latency_ns=1\n",
        line(3, 1, 0, 0, 0, 0, 0, 1, 0, prefix="desired=HD presented=Classic reason=5 "),
        line(3, 3, 0, 0, 0, 0, 0, 3, 0),
    ]
    after = line(3, 4, 0, 0, 0, 0, 0, 4, 0)
    data = before + b"".join(inside) + after + line(3, 9, 9, 0, 0, 0, 0, 0, 0).rstrip()
    rows = log.parse(data)
    assert len(rows) == 5, "summary, Classic transition and partial lines are excluded"
    counts = log.window(rows, len(before), len(data) - len(data.split(after)[1]) - len(after))
    assert counts == dict(requested=5, shown=1, incomplete=1, rejected=0, output=0, texture=0, pack=3, memory=0)
    assert rejected(log.window, log.parse(line(1, 5, 5, 0, 0, 0, 0, 0, 0) + line(1, 4, 4, 0, 0, 0, 0, 0, 0)), 0, 10**6)
    assert rejected(log.parse, b"Graphics generation=1 reason=0 world_requested=1\n")

    step = {"name": "a", "origin": [0, 0], "zoom": 2, "logical": [1720, 720], "world": counts}
    assert log.mismatches([step], [{**step, "world": {**counts, "requested": 50, "shown": 40}}]) == []
    assert [m["field"] for m in log.mismatches([step], [{**step, "world": {**counts, "memory": 1}}])] == ["reasons"]
    assert [m["field"] for m in log.mismatches([step], [{**step, "zoom": 1.5}])] == ["zoom"]
    assert log.mismatches([step], [])

    spec = deck_check.load_actions(deck_check.BENCH / "deck_check_actions.json")
    assert {a["op"] for a in spec["actions"]} == {"still", "pan"}
    assert sum(deck_check.MOVES[i][0][0] for i in deck_check.camera_path((-100, 0))) == -100
    assert rejected(deck_check.camera_path, (1, 1))


def tree(root):
    """A synthetic workspace with a valid install, fixture and lock."""
    for name in ("engine", "refs", "install", "game", "fixture/modules/m", "evidence"):
        (root / name).mkdir(parents=True)
    (root / "lock").touch()
    save = root / "fixture/modules/m/save"
    save.write_bytes(b"synthetic")
    (root / "fixture/SHA256SUMS").write_text(f"{hashlib.sha256(b'synthetic').hexdigest()}  modules/m/save\n")
    (root / "install/.ard-test-install").write_text(
        f"source={root / 'game'}\ncreated=now\nsource_fingerprint={'0' * 64}\n")


def path_rules(root):
    inputs = {name: root / name for name in ("engine", "fixture", "install")}
    protected = [str(root / "game")]

    def check(out, inputs=inputs, lock=root / "lock", protected=protected):
        return deck_guard.check_paths(out, inputs, lock, protected)

    good = root / "evidence/new"
    assert check(good)[0] == good and not good.exists()
    (root / "link").symlink_to(root / "evidence")
    (root / "dangling").symlink_to(root / "nowhere")
    for out in (root / "evidence", root / "dangling", root / "link/new", root / "missing/new",
                root / "game/new", root / "install/new", root / "fixture/new", root / "engine/new",
                root / "evidence/a:b"):
        assert rejected(check, out), out
    assert rejected(check, good, {**inputs, "engine": root / "game"}), "protected input"
    assert rejected(check, good, {**inputs, "engine": root}), "input around a protected path"
    assert rejected(check, good, {**inputs, "engine": root / "install"}), "install shared"
    assert rejected(check, good, inputs, root / "no-lock")
    assert rejected(check, good, inputs, root / "install/.ard-test-install")
    assert rejected(check, good, inputs, root / "lock", [])
    assert rejected(check, good, inputs, root / "lock", ["/"])


def receipts(root):
    install, fixture = root / "install", root / "fixture"
    protected = [root / "game"]
    deck_guard.check_install_receipt(install, protected)
    deck_guard.check_fixture_receipt(fixture)
    assert rejected(deck_guard.check_install_receipt, install, [root / "engine"]), "unexpected source"
    marker = install / ".ard-test-install"
    good = marker.read_text()
    marker.write_text("source=/x\n")
    assert rejected(deck_guard.check_install_receipt, install, protected)
    marker.unlink()
    assert rejected(deck_guard.check_install_receipt, install, protected)
    marker.write_text(good)

    extra = fixture / "modules/extra"
    extra.touch()
    assert rejected(deck_guard.check_fixture_receipt, fixture), "unlisted file"
    extra.unlink()
    extra.symlink_to(root / "lock")
    assert rejected(deck_guard.check_fixture_receipt, fixture), "link"
    extra.unlink()
    manifest = fixture / "SHA256SUMS"
    good = manifest.read_text()
    for bad in ("", "nonsense\n", good.replace("modules/", "modules/../")):
        manifest.write_text(bad)
        assert rejected(deck_guard.check_fixture_receipt, fixture), bad
    manifest.write_text(good)


class Podman:
    def __init__(self, root):
        (root / "bin").mkdir()
        (root / "bin/podman").write_text(FAKE_PODMAN)
        (root / "bin/podman").chmod(0o755)
        self.path = root / "podman.json"
        os.environ["PATH"] = f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"
        os.environ["FAKE_PODMAN"] = str(self.path)
        self.reset()

    def reset(self, mode="", exit=0, containers=None):
        self.path.write_text(json.dumps({"mode": mode, "exit": exit, "containers": containers or {}, "calls": []}))

    def state(self):
        return json.loads(self.path.read_text())

    def touched(self):
        return [c for c in self.state()["calls"] if c[0] in ("stop", "rm")]


def ownership(podman):
    other = {"b" * 64: {"name": "taken", "label": "other"}}
    podman.reset(containers=other)
    box = deck_guard.OwnedContainer()
    assert rejected(box.create, ["--name", "taken"])
    box.cleanup()
    assert podman.state()["containers"] == other and not podman.touched(), "a name collision is left alone"

    for mode in ("", "create-lost"):
        podman.reset(mode, containers=other)
        box = deck_guard.OwnedContainer()
        assert rejected(box.create, ["--name", "mine"]) == bool(mode)
        box.cleanup()
        assert podman.state()["containers"] == other
        assert podman.touched() == [["stop", "--time", "3", "a" * 64], ["rm", "--force", "a" * 64]]

    for mode in ("foreign", "stuck", "exists-error"):
        podman.reset(mode)
        box = deck_guard.OwnedContainer()
        box.create(["--name", "mine"])
        assert rejected(box.cleanup), mode
        assert bool(podman.touched()) == (mode == "stuck"), mode


class FakeSession:
    scenario = ""

    def __init__(self, run, references, engine, deadline):
        self.log = run / "game.private.log"

    def load_save(self):
        if FakeSession.scenario == "no-load":
            raise deck_check.Blocked("timed out waiting for the main menu")

    def log_bytes(self):
        return self.log.read_bytes()

    def actions(self, spec, steps):
        total = 0
        for action in spec["actions"]:
            offset = self.log.stat().st_size
            if not (FakeSession.scenario == "empty" and action["name"] == "pan-east"):
                total += 1
                with self.log.open("ab") as stream:
                    stream.write(line(1, total, total, 0, 0, 0, 0, 0, 0))
            steps.append({"name": action["name"], "op": action["op"], "origin": [0, 0], "logical": [1720, 720],
                          "zoom": {"engine_world_zoom": 2.0, "output_per_logical_x": 2.0,
                                   "output_per_logical_y": 2.0},
                          "log": [offset, self.log.stat().st_size]})
            if FakeSession.scenario == "interrupt":
                raise KeyboardInterrupt

    def quit(self):
        return FakeSession.scenario != "no-quit"


def whole_runs(root, podman):
    spec = deck_check.load_actions(deck_check.BENCH / "deck_check_actions.json")
    identity = {"engine_sha": "0" * 40, "display": {"width": 3440, "height": 1440, "hz": 60.0}}
    deck_check.preflight = lambda args: (spec, identity, root / "package", {}, root / "engine")
    deck_check.Session = FakeSession
    deck_check.display_mode = lambda: identity["display"]
    deck_check.output = lambda *command, **kwargs: ""
    deck_guard.mount_source = lambda path: "/dev/sda1"
    os.environ["XAUTHORITY"] = str(root / "lock")

    def check(out, scenario="", mode="", exit=0):
        FakeSession.scenario = scenario
        podman.reset(mode, exit)
        argv = ["--engine", root / "engine", "--sha", "0" * 40, "--fixture", root / "fixture",
                "--references", root / "refs", "--install", root / "install", "--lock", root / "lock",
                "--protected", root / "game", "--out", out]
        with contextlib.redirect_stdout(io.StringIO()):
            status = deck_check.main([str(a) for a in argv])
        path = Path(out) / "report.json"
        return status, json.loads(path.read_text()) if path.is_file() else None

    status, report = check(root / "evidence/good")
    assert status == 0 and report["valid"] and report["repeat_mismatches"] == [], report
    assert [r["cleanup"] for r in report["runs"]] == ["verified", "verified"]

    old = (root / "evidence/good/report.json").read_bytes()
    status, _ = check(root / "evidence/good")
    assert status == 1 and (root / "evidence/good/report.json").read_bytes() == old, "never overwritten"
    assert not podman.state()["calls"]

    for out in (root / "game/out", root / "install/out"):
        status, report = check(out)
        assert status == 1 and report is None and not out.exists(), "nothing written"

    cases = (("empty", "", 0, "empty world window in pan-east"), ("no-quit", "", 0, "did not quit"),
             ("", "", 3, "status 3"), ("", "stuck", 0, "still present"), ("", "foreign", 0, "not verified"),
             ("no-load", "", 0, "main menu"), ("interrupt", "", 0, "KeyboardInterrupt"),
             ("no-load", "stuck", 0, "main menu"))
    for number, (scenario, mode, exit, expected) in enumerate(cases):
        status, report = check(root / f"evidence/bad-{number}", scenario, mode, exit)
        assert status == 1 and report and not report["valid"], (scenario, mode)
        assert len(report["runs"]) == 1 and report["repeat_mismatches"] is None
        assert any(expected in p for p in report["problems"]), report["problems"]
        if scenario != "no-load":
            assert report["runs"][0]["steps"], "what was seen is kept"
        if mode:
            assert report["runs"][0]["cleanup"] == "failed" and report["runs"][0]["container_id"] == "a" * 64


def ard_pins(root):
    """The wrapper's paths win over the caller's and the protected list is added."""
    (root / "bin/python3").write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    (root / "bin/python3").chmod(0o755)
    (root / "testroot/install").mkdir(parents=True)
    (root / "testroot/install/.ard-test-install").touch()
    (root / "env").write_text(f"ARD_GAME={root}/game\nARD_TEST_ROOT={root}/testroot\n"
                              f"ARD_PROTECTED={root}/p1:{root}/p2\nARD_ROOT={root}\n")
    done = subprocess.run(["bash", str(ROOT / "tools/deck/ard"), "deck-check", "--install", "/elsewhere"],
                          env={**os.environ, "ARD_CONFIG": str(root / "env")},
                          stdout=subprocess.PIPE, text=True, check=True)
    args = done.stdout.split("\n")
    assert args[2:4] == ["--install", "/elsewhere"]
    assert args[4:8] == ["--lock", f"{root}/state/heavy.lock", "--install", f"{root}/testroot/install"]
    assert args[8:-1] == [v for p in ("game", "backups", "p1", "p2") for v in ("--protected", f"{root}/{p}")]


def main():
    parsing()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        tree(root)
        real_mount_source, deck_guard.mount_source = deck_guard.mount_source, lambda path: "/dev/mmcblk0p1"
        assert rejected(deck_guard.check_paths, root / "evidence/x", {}, root / "lock", [root / "game"])
        deck_guard.mount_source = lambda path: "/dev/sda1"
        path_rules(root)
        deck_guard.mount_source = real_mount_source
        receipts(root)
        podman = Podman(root)
        ownership(podman)
        whole_runs(root, podman)
        ard_pins(root)
    print("Deck check synthetic tests passed.")


if __name__ == "__main__":
    main()
