#!/usr/bin/env python3
"""Synthetic checks of the Deck check: parsing, replay comparison and its safety rules.

No game, display, container engine or private file is used; `podman` is a fake.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/bench"))
import deck_observer  # noqa: E402
import deck_check  # noqa: E402
import deck_guard  # noqa: E402
import deck_world_log as log  # noqa: E402

# whole_runs replaces these attributes.
deck_check_session, deck_check_output = deck_check.Session, deck_check.output

FAKE_PODMAN = r'''#!/usr/bin/env python3
import fcntl, json, os, sys
# Real Podman reports its own errors as 125. A crash must not exit 1, which
# `container exists` reads as "no such container".
def crashed(*error):
    sys.__excepthook__(*error)
    os._exit(125)
sys.excepthook = crashed
path = os.environ["FAKE_PODMAN"]
# The attach client runs beside cleanup: one call at a time reads and rewrites the state.
lock = open(path + ".lock", "w")
fcntl.flock(lock, fcntl.LOCK_EX)
state = json.load(open(path))
args = sys.argv[1:]
if args.pop(0) != "--remote=false" or any(k in os.environ for k in
        ("CONTAINER_HOST", "CONTAINER_CONNECTION", "CONTAINER_SSHKEY")):
    sys.exit(99)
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
elif command == "ps" and "--filter" not in args:
    print("\n".join(containers))
elif command == "image":
    pass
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

    podman.reset()
    box = deck_guard.OwnedContainer()
    box.create(["--name", "mine"])
    podman.path.write_text("")
    assert rejected(box.cleanup), "a failing podman is not read as an absent container"


class FakeSession:
    scenario = ""

    def __init__(self, run, references, engine, deadline):
        self.log = run / "game.private.log"
        self.welcome = {"outcome": "not_observed"}

    def load_save(self):
        if FakeSession.scenario == "no-load":
            raise deck_check.Blocked("timed out waiting for the main menu")

    def check_world_entry(self, record):
        record["world_entry"] = {"outcome": "hd_observed"}
        if FakeSession.scenario == "world-blocker":
            record["world_entry"]["outcome"] = "memory_fallback"
            raise deck_check.Blocked("diagnostic world gate: memory_fallback")

    def log_bytes(self):
        return self.log.read_bytes()

    def actions(self, spec, steps):
        total = 0
        for action in spec["actions"]:
            offset = self.log.stat().st_size
            if not (FakeSession.scenario == "empty" and action["name"] == "pan-east"):
                total += 1
                with self.log.open("ab") as stream:
                    seen = total - 1 if FakeSession.scenario == "unreconciled" else total
                    if FakeSession.scenario == "differs" and "run-2" in str(self.log):
                        stream.write(line(1, total, total - 1, 0, 0, 0, 0, 0, 1))
                    else:
                        stream.write(line(1, total, seen, 0, 0, 0, 0, 0, 0))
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

    def check(out, scenario="", mode="", exit=0, extra=()):
        FakeSession.scenario = scenario
        podman.reset(mode, exit)
        argv = ["--engine", root / "engine", "--sha", "0" * 40, "--fixture", root / "fixture",
                "--references", root / "refs", "--install", root / "install", "--lock", root / "lock",
                "--protected", root / "game", "--out", out, *extra]
        with contextlib.redirect_stdout(io.StringIO()):
            status = deck_check.main([str(a) for a in argv])
        path = Path(out) / "report.json"
        return status, json.loads(path.read_text()) if path.is_file() else None

    status, report = check(root / "evidence/good")
    assert all("SDL_EVENT_LOGGING=1" in call and "SDL_LOGGING=app=verbose,*=info" in call
               for call in podman.state()["calls"] if call[0] == "create")
    assert status == 0 and report["success"] and report["repeat_mismatches"] == [], report
    assert report["outcome"] == "matched_repeat" and report["observation_valid"]
    assert [r["cleanup"] for r in report["runs"]] == ["verified", "verified"]

    old = (root / "evidence/good/report.json").read_bytes()
    status, _ = check(root / "evidence/good")
    assert status == 1 and (root / "evidence/good/report.json").read_bytes() == old, "never overwritten"
    assert not podman.state()["calls"]

    for out in (root / "game/out", root / "install/out"):
        status, report = check(out)
        assert status == 1 and report is None and not out.exists(), "nothing written"

    for name, scenario, extra, expected, code in (
            ("differs", "differs", (), "valid_observation_mismatch", 3),
            ("one", "", ("--runs", "1"), "incomplete_one_run", 4)):
        status, report = check(root / f"evidence/{name}", scenario, extra=extra)
        assert (status, report["outcome"], report["success"]) == (code, expected, False), report
        assert report["observation_valid"] and "valid" not in report
    status, report = check(root / "evidence/preflight", extra=("--preflight-only",))
    assert (status, report["outcome"], report["observation_valid"], report["success"]) == (0, "preflight_only", False, False)
    status, report = check(root / "evidence/stop-before-actions", "world-blocker", extra=("--runs", "1"))
    assert status == 1 and report["outcome"] == "invalid"
    assert report["runs"][0]["world_entry"]["outcome"] == "memory_fallback"
    assert not report["runs"][0]["steps"] and report["runs"][0]["cleanup"] == "verified"
    status, report = check(root / "evidence/replay-unchanged", "world-blocker")
    assert status == 0 and report["outcome"] == "matched_repeat"
    assert all("world_entry" not in run for run in report["runs"])

    cases = (("unreconciled", "", 0, "do not add up"), ("empty", "", 0, "empty world window in pan-east"), ("no-quit", "", 0, "did not quit"),
             ("", "", 3, "status 3"), ("", "stuck", 0, "still present"), ("", "foreign", 0, "not verified"),
             ("no-load", "", 0, "main menu"), ("interrupt", "", 0, "KeyboardInterrupt"),
             ("no-load", "stuck", 0, "main menu"))
    for number, (scenario, mode, exit, expected) in enumerate(cases):
        status, report = check(root / f"evidence/bad-{number}", scenario, mode, exit)
        assert status == 1 and report["outcome"] == "invalid", (scenario, mode)
        assert not report["observation_valid"] and not report["success"]
        assert len(report["runs"]) == 1 and report["repeat_mismatches"] is None
        assert any(expected in p for p in report["problems"]), report["problems"]
        if scenario not in ("no-load", "unreconciled"):
            assert report["runs"][0]["steps"], "what was seen is kept"
        if mode:
            seen = (scenario, mode, report["runs"][0])
            assert report["runs"][0]["cleanup"] == "failed" and report["runs"][0]["container_id"] == "a" * 64, seen
            assert list(podman.state()["containers"]) == ["a" * 64], seen
            assert mode == "stuck" or not podman.touched(), seen


FAKE_XDOTOOL = r'''#!/bin/sh
echo "$1" >> "$FAKE_XDOTOOL.calls"
case "$1" in
    getactivewindow) echo 7 ;;
    getwindowgeometry) cat "$FAKE_XDOTOOL" ;;
esac
'''


def welcome_preflight(root):
    """The real preflight symbol gate on controlled nm output; no private binary."""
    ping = "00001000 B tig_ping_timestamp"
    others = [f"00002000 B {name}" for name in deck_check.SYMBOLS if name != "tig_ping_timestamp"]
    for count in (0, 1, 2):
        with patch.object(deck_check, "output", return_value="\n".join(others + [ping] * count)) as nm:
            if count == 1:
                assert deck_check.symbol_table("bench")["tig_ping_timestamp"] == 0x1000
            else:
                assert rejected(deck_check.symbol_table, "bench")
            nm.assert_called_once_with("nm", "bench", timeout=30)
    assert deck_observer.thread_sample(root) == {"thread_state": None, "syscall": None}
    (root / "stat").write_text("1 (name with ) parens) S 321 0")
    (root / "syscall").write_text("202 0x1234 0x5678")
    assert deck_observer.thread_sample(root) == {"thread_state": "S", "syscall": 202}


def welcome_receipts(root):
    """Exercise the real send, parser, timeout/continue decision and private log boundary."""
    focus = (b"SDL EVENT: SDL_EVENT_WINDOW_FOCUS_GAINED (timestamp=10 windowid=14 "
             b"event=SDL_EVENT_WINDOW_FOCUS_GAINED data1=0 data2=0)\n")
    shown = focus.replace(b"FOCUS_GAINED", b"SHOWN").replace(b"=10", b"=8")
    initial = shown + focus
    exposed = focus.replace(b"FOCUS_GAINED", b"EXPOSED").replace(b"=10", b"=130")
    key = (b"SDL EVENT: SDL_EVENT_KEY_DOWN (timestamp=110 windowid=14 which=0 state=pressed "
           b"repeat=false scancode=41 keycode=27 mod=0x0)\n")
    ms = 1_000_000
    up = key.replace(b"KEY_DOWN", b"KEY_UP").replace(b"pressed", b"released").replace(b"=110", b"=118")
    progress = line(1, 200, 0, 0, 0, 0, 0, 0, 200)

    def simulate(after, invite, *, before=initial, xfocus=7, tick_start=1000, lose_focus=False,
                 logging=1, end=1200, final_start=1000, sent=True, delayed_tail=b"",
                 pre=(73, 92), post=(125, 141, 185), clock=1100, expect=None, render=True,
                 deadline=1210, returned=1120, late_capture=False, command_ok=True):
        session = deck_check_session(root, root, root, float("inf"))
        session.window = "7"

        def timed(data):
            return re.sub(rb"timestamp=(\d+)", lambda m: b"timestamp=%d" % (int(m[1]) * ms), data)

        session.log.write_bytes(timed(before))
        session.wait_deadline_raw_ns = deadline * ms
        state = {"menu": 2, "invite": 1, "tick_start": tick_start * ms if tick_start else None,
                 "event_logging": logging}
        history = root / "state.jsonl"
        with history.open("w") as stream:
            for t, ping in zip((1075, 1095), pre):
                state.update(raw_ns=t * ms, ping=ping)
                print(json.dumps(state), file=stream)
        session.state = lambda: state
        now = [1098]

        def capture(*, deadline_raw_ns):
            assert deadline_raw_ns == deadline * ms
            if late_capture and now[0] > returned:
                now[0] = deadline + 1
            return state["invite"] if render else 1

        def sent_escape(*_args, **_kwargs):
            now[0] = returned

        session.screen = capture
        session.ready = lambda: None

        def wait(what, seconds, ready, *, raw_clock):
            assert (what, seconds, raw_clock) == ("the main menu", 25, True)
            assert not ready()
            now[0] = clock
            assert not ready()  # Second observation, two seconds later.
            with session.log.open("ab") as stream:
                stream.write(timed(after))
            if lose_focus:
                raise deck_check.Blocked("the test window lost focus")
            with history.open("a") as stream:
                for t, ping in zip((1130, 1150, end), post):
                    state.update(invite=invite, raw_ns=t * ms, ping=ping, tick_start=final_start * ms)
                    print(json.dumps(state), file=stream)
            now[0] = end + 1
            if now[0] < deadline and ready():
                return
            if delayed_tail:
                with session.log.open("ab") as stream:
                    stream.write(delayed_tail)
                if now[0] < deadline and ready():
                    return
            now[0] = max(now[0], deadline)
            raise deck_check.WaitTimeout("timed out waiting for the main menu")

        session.wait = wait
        with patch.object(deck_check, "pixels", side_effect=[1, 0]), \
                patch.object(deck_check, "difference", side_effect=lambda a, b, _: [0 if a == b else 99]), \
                patch.object(time, "monotonic", side_effect=[10, 12]), \
                patch.object(time, "clock_gettime_ns", side_effect=lambda _: now[0] * ms), \
                patch.object(subprocess, "check_output", side_effect=["7\n", f"{xfocus}\n"]) as x, \
                patch.object(subprocess, "run", side_effect=sent_escape) as send:
            try:
                session.await_welcome()
                passed = True
            except RuntimeError:
                passed = False
            assert [c.args[0] for c in x.call_args_list] == [
                ["xdotool", "getactivewindow"], ["xdotool", "getwindowfocus", "-f"]]
            if not sent:
                send.assert_not_called()
            else:
                send.assert_called_once_with(["xdotool", "key", "Escape"], check=True,
                                             timeout=min(2, (deadline - clock) / 1000))
                assert session.welcome["send_raw_ns"] == clock * ms
                assert session.welcome["return_raw_ns"] == returned * ms
                assert session.welcome["command_ok"] == command_ok
        assert session.welcome["active"] == 7 and session.welcome["input_focus"] == xfocus
        assert passed == (session.welcome["outcome"] == "received_dismissed")
        assert "SDL EVENT" not in json.dumps(session.welcome)
        for name, value in (expect or {}).items():
            assert session.welcome[name] == value, session.welcome
        return session.welcome["outcome"]

    assert simulate(key, 0, expect={"invite_cleared_raw_ns": 1130 * ms}) == "received_dismissed"
    assert simulate(key.replace(b"=110", b"=135"), 0) == "inconclusive"  # hit after clearance
    assert simulate(b"prefix: " + key, 1) == "inconclusive"
    assert simulate(key, 0, render=False) == "inconclusive"
    assert simulate(key + up, 1, expect={"escape_sdl_ns": 110 * ms, "key_up_sdl_ns": 118 * ms,
                                        "ping_before_send_ms": 92, "ping_first_after_return_ms": 125,
                                        "pings_after_return": 3, "ping_last_ms": 185,
                                        "ping_gap_max_ms": 44, "alive_at_end": True}) == "received_not_dismissed"
    # Both samples follow the event, not necessarily the xdotool return.
    assert simulate(key, 1, post=(112, 115, 115)) == "received_not_dismissed"
    assert simulate(key, 1, post=(110, 110, 110), expect={"alive_at_end": False}) == "loop_not_alive"
    assert simulate(b"", 1, post=(120, 120, 185)) == "loop_not_alive"  # strict > R
    assert simulate(b"", 1, post=(99, 99, 99)) == "loop_not_alive"
    assert simulate(b"", 1, end=1650, deadline=1660, post=(125, 150, 150)) == "inconclusive"  # observer gap
    assert simulate(key, 1, end=1640, deadline=1650,
                    post=(125, 140, 140), expect={"alive_at_end": False}) == "loop_not_alive"
    assert simulate(b"", 1, post=(125, 124, 185)) == "inconclusive"
    assert simulate(key, 0, post=(125, 151, 185)) == "inconclusive"
    assert simulate(key, 0, post=(125, None, 185)) == "inconclusive"
    assert simulate(key, 0, post=(125, 124, 185)) == "inconclusive"
    for pre in ((73, 73), (73, None), (73, 96), (73, 72)):
        assert simulate(b"", 1, pre=pre, sent=False) == "inconclusive"
    assert simulate(b"", 1, tick_start=400, sent=False) == "inconclusive"
    assert simulate(b"", 1, clock=1575, deadline=1650, sent=False) == "inconclusive"
    assert simulate(key + exposed, 1) == "received_not_dismissed"
    assert simulate(exposed, 1) == "no_confirmed_receipt"
    assert simulate(key + b"SDL EVENT: SDL_EVENT_WINDOW_FOC", 0) == "inconclusive"
    assert simulate(key[:-1], 0, delayed_tail=b"\n") == "received_dismissed"
    assert simulate(exposed + b"SDL EVENT: SDL_EVENT_KEY_D", 1) == "inconclusive"
    assert simulate(exposed + b"SDL EVENT: SDL_EVENT_KEY_D\n", 1) == "inconclusive"
    assert simulate(progress + key.replace(b"=110", b"=90"), 1) == "inconclusive"
    assert simulate(key + exposed.replace(b"=130", b"=119"), 1) == "received_not_dismissed"
    assert simulate(key + exposed.replace(b"=130", b"=119"), 1, post=(None,) * 3) == "inconclusive"
    assert simulate(exposed, 1, before=initial + key.replace(b"=110", b"=90")) == "no_confirmed_receipt"
    for other in (key.replace(b"=110", b"=90"), key.replace(b"false", b"true"),
                  key.replace(b"41", b"42"), key.replace(b"keycode=27", b"keycode=28"),
                  key.replace(b"KEY_DOWN", b"KEY_UP").replace(b"pressed", b"released")):
        assert simulate(other + exposed, 1) == "inconclusive"
    assert simulate(key + exposed.replace(b"windowid=14", b"windowid=99"), 1) == "inconclusive"
    assert simulate(exposed + key.replace(b"windowid=14", b"windowid=99"), 1) == "inconclusive"
    assert simulate(key, 0, xfocus=8, sent=False) == "inconclusive"
    assert simulate(exposed, 1, logging=0, sent=False) == "inconclusive"
    assert simulate(key, 0, tick_start=None, sent=False) == "inconclusive"
    assert simulate(key, 0, lose_focus=True) == "inconclusive"
    assert simulate(exposed, 0) == "inconclusive"  # Clearing alone is not receipt.
    assert simulate(key, 0, end=1105) == "inconclusive"
    assert simulate(key, 0, final_start=999) == "inconclusive"
    assert simulate(key, 0, before=b"no SDL logging\n", sent=False) == "inconclusive"
    assert simulate(key, 0, before=shown + focus.replace(b"GAINED", b"LOST"), sent=False) == "inconclusive"
    assert simulate(key, 0, before=initial + shown.replace(b"windowid=14", b"windowid=15"), sent=False) == "inconclusive"
    assert simulate(key, 0, before=initial + b"SDL EVENT: SDL_EVENT_KEY_D", sent=False) == "inconclusive"
    assert simulate(b"", 1) == "no_confirmed_receipt"
    assert simulate(b"", 1, post=(None,) * 3) == "inconclusive"
    for broken in (key[:-1], key + key, key.replace(b"=110", b"=bad") + exposed,
                   key.replace(b"=110", b"=201"), focus.replace(b"GAINED", b"LOST") + key):
        assert simulate(broken, 1) == "inconclusive"

    # Neither a late command, capture, or SDL timestamp can qualify.
    assert simulate(key, 0, returned=1210, command_ok=False) == "inconclusive"
    assert simulate(key, 0, late_capture=True) == "inconclusive"
    assert simulate(key.replace(b"=110", b"=156"), 1, deadline=1155) == "inconclusive"
    # The only extra live ping and apparent invite clearance arrived after the deadline.
    assert simulate(b"", 1, deadline=1155, post=(125, 125, 185),
                    expect={"alive_at_end": False, "pings_after_return": 1}) == "loop_not_alive"
    assert simulate(key, 0, deadline=1125) == "inconclusive"


def gameplay_entry(root):
    """The actual pre-input gate, on synthetic observer and complete log lines only."""
    menu = line(1, 200, 0, 0, 0, 0, 0, 0, 200)
    before_load_hd = line(2, 1, 1, 0, 0, 0, 0, 0, 0)
    marker = b"INFO: [Beginning Game]\n"
    hd = line(2, 2, 2, 0, 0, 0, 0, 0, 0)
    pack = line(2, 1, 0, 0, 0, 0, 0, 1, 0)
    memory = line(2, 1, 0, 0, 0, 0, 0, 0, 1)

    def observed(payload, zoom=2.0, logical=(1720, 720), menu_active=0,
                 expected="hd_observed"):
        session = deck_check_session(root, root, root, float("inf"))
        session.menu_generation = 1
        session.wait_deadline_raw_ns = 100
        session.log_bytes = lambda: menu + payload
        observed_at = iter((1, 4))
        session.state = lambda: {"menu_active": menu_active, "logical": list(logical),
                                 "world_zoom": zoom, "raw_ns": next(observed_at)}

        def wait(what, seconds, ready, *, raw_clock):
            assert (what, seconds, raw_clock) == ("diagnostic world evidence", 3, True)
            if not ready() and not ready():
                raise deck_check.WaitTimeout()

        session.wait = wait
        record = {}
        n = iter((2, 3, 5, 6))
        with patch.object(time, "clock_gettime_ns", side_effect=lambda _: next(n)):
            assert rejected(session.check_world_entry, record) == (expected != "hd_observed")
        gate = record["world_entry"]
        assert gate["outcome"] == expected, gate
        return gate

    gate = observed(before_load_hd + marker + hd)
    assert gate["generation"] == 2 and gate["post_load"]["shown"] == 1 and gate["world"]["memory"] == 0
    observed(marker + memory, expected="memory_fallback")
    observed(memory + marker + line(2, 2, 1, 0, 0, 0, 0, 0, 1), expected="memory_fallback")
    observed(marker + hd, zoom=1, logical=(3440, 1440), expected="zoom_mismatch")
    observed(marker + hd, menu_active=1, expected="no_gameplay_generation")
    observed(marker + hd[:-1], expected="no_gameplay_generation")
    observed(marker + line(1, 201, 1, 0, 0, 0, 0, 0, 200), expected="no_gameplay_generation")
    observed(marker + line(2, 400, 400, 0, 0, 0, 0, 0, 0, prefix="summary=1 "),
             expected="no_gameplay_generation")
    observed(hd + marker, expected="no_gameplay_generation")
    observed(marker + hd + line(3, 5, 5, 0, 0, 0, 0, 0, 0), expected="invalid_telemetry")
    observed(marker + hd + b"Graphics generation=3 desired=Classic presented=Classic reason=0\n",
             expected="invalid_telemetry")
    observed(marker + pack, expected="no_hd_present")



def window_and_capture(root):
    """No capture or input unless the window is exact; a dying capture is only an error."""
    (root / "bin/xdotool").write_text(FAKE_XDOTOOL)
    (root / "bin/xdotool").chmod(0o755)
    geometry = root / "geometry"
    os.environ["FAKE_XDOTOOL"] = str(geometry)
    calls = root / "geometry.calls"
    marker = root / "captured"
    child = root / "capture.py"
    child.write_text(f"import os, pathlib\npathlib.Path({str(marker)!r}).touch()\nos.abort()\n")
    session = deck_check.Session(root, root, root, float("inf"))
    session.window = "7"
    real, deck_check.CAPTURE = deck_check.CAPTURE, child
    for text in ("WIDTH=1720\nHEIGHT=720\n", "WIDTH=3440\nHEIGHT=1439\n", "WIDTH=3440\n", ""):
        geometry.write_text(text)
        calls.write_text("")
        for action in (session.screen, lambda: session.click(1, 1), session.center_pointer, session.quit):
            assert rejected(action), text
        assert not marker.exists()
        assert set(calls.read_text().split()) == {"getactivewindow", "getwindowgeometry"}, "no input was sent"
    geometry.write_text("WIDTH=3440\nHEIGHT=1440\n")
    (root / "screen.private.png").write_bytes(b"stale")
    assert rejected(session.screen) and marker.exists()
    assert not (root / "screen.private.png").exists()
    deck_check.CAPTURE = real


def capture_failure_cleans_up(root, podman):
    """The real capture path fails inside a whole run; the container is still removed."""
    class Failing(FakeSession):
        def load_save(self):
            session = deck_check_session(self.log.parent, root, root, float("inf"))
            session.window = "7"
            session.screen()

    (root / "geometry").write_text("WIDTH=3440\nHEIGHT=1440\n")
    deck_check.Session, real = Failing, deck_check.CAPTURE
    deck_check.output = lambda *c, **k: "" if c[0] == "xprop" else deck_check_output(*c, **k)
    deck_check.CAPTURE = root / "capture.py"
    podman.reset()
    record = {"steps": [], "normal_quit": False, "exit_code": None, "cleanup": "not needed",
              "container_id": None, "problems": []}
    args = argparse.Namespace(out=root / "evidence/capture", fixture=root / "fixture", references=root / "refs",
                              install=root / "install", store=None, runs=1)
    args.out.mkdir()
    spec = deck_check.load_actions(deck_check.BENCH / "deck_check_actions.json")
    deck_check.launch(args, 1, spec, root / "package", {}, root / "engine", float("inf"), record)
    deck_check.CAPTURE = real
    assert "window capture failed" in record["problems"] and record["cleanup"] == "verified", record
    assert not podman.state()["containers"]


def zoom_samples(root):
    """Every recorded sample counts, including the ones inside a pan that were never polled."""
    def sample(zoom=2.0, logical=(1720, 720)):
        return {"ns": time.monotonic_ns(), "origin": [0, 0], "world_zoom": zoom, "logical": list(logical)}

    class Panning(deck_check_session):
        def __init__(self, run, inside):
            super().__init__(run, run, run, float("inf"))
            self.inside = inside

        def record(self, *samples):
            with (self.run / "state.jsonl").open("a") as stream:
                stream.writelines(json.dumps(s) + "\n" for s in samples)

        def focus(self):
            pass

        ready = center_pointer = focus

        def live(self):
            current = sample()
            self.record(current)
            return current

        def pan(self, target):
            if target != (0, 0):
                self.record(sample(), *self.inside, sample())

    spec = {"start_origin": [0, 0], "settle_s": 0, "actions": [{"name": "pan-east", "op": "pan", "to": [-100, 0]}]}
    cases = (([], None), ([sample(1.0, (3440, 1440))], "zoom changed"), ([sample(1.5)], "does not match"),
             ([sample(float("nan"))], "no usable zoom"), ([sample(2.0, (0, 720))], "no usable zoom"),
             ([{"ns": 0}], "no usable zoom"))
    for number, (inside, expected) in enumerate(cases):
        run = root / f"zoom-{number}"
        run.mkdir()
        session, steps = Panning(run, inside), []
        session.record(sample())
        if expected is None:
            session.actions(spec, steps)
            assert steps[0]["zoom_samples"] >= 4
            continue
        try:
            session.actions(spec, steps)
        except deck_check.Blocked as error:
            assert expected in str(error) and "during pan-east" in str(error), error
        else:
            raise AssertionError(expected)
        assert not steps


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
        os.environ.update(CONTAINER_HOST="ssh://synthetic.invalid", CONTAINER_CONNECTION="synthetic",
                          CONTAINER_SSHKEY="synthetic")
        podman.reset()
        deck_guard.check_containers("image")
        podman.reset(containers={"b" * 64: {"name": "taken", "label": "other"}})
        assert rejected(deck_guard.check_containers, "image")
        zoom_samples(root)
        welcome_preflight(root)
        welcome_receipts(root)
        gameplay_entry(root)
        window_and_capture(root)
        whole_runs(root, podman)
        capture_failure_cleans_up(root, podman)
        ard_pins(root)
    print("Deck check synthetic tests passed.")


if __name__ == "__main__":
    main()
