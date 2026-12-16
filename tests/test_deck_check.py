#!/usr/bin/env python3
"""S5 no-input receipts and owned cleanup tests. No real display, Podman, or game."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/bench"))

import deck_check as driver
import deck_guard as guard
import deck_scenario as fixture
from deck_world_log import FIELDS

HEAD = "a" * 40
SCENARIO = fixture.plan(driver.ACTIONS.read_bytes())
BUILD = SCENARIO.digest
CONN = (":1", Path("/tmp/.X11-unix/X1"), Path("/fixture/auth"), (1, 2, 3, 4))
CONTAINER = "1" * 64


def outcome(state, reason="end", key=0, mouse=0):
    return {"event": "exit", "outcome": state, "reason": reason, "keyboard": key,
            "mouse_buttons": mouse, "player_quit": False}


def identity(refresh=59.97):
    return {"event": "identity", "build_sha": HEAD, "scenario_sha256": BUILD,
            "driver": "x11", "mode": [3440, 1440, refresh], "window": [3440, 1440]}


def boundary(kind, index, step, origin, counts, generation=2, zoom=2, logical=(1720, 720)):
    return {"event": kind, "index": index, "step": step, "origin": list(origin), "generation": generation,
            "zoom": zoom, "logical": list(logical), "scrolling": 0} | counts


def events(rejected=False):
    data = [identity()]
    start = SCENARIO.start
    o = start
    counts = dict.fromkeys(FIELDS, 0)
    for i, step in enumerate(SCENARIO.steps):
        if i == 0:
            data.append(boundary("step_start", i, step.op, o, counts | {"requested": 5, "memory": 5},
                                 generation=1, zoom=1, logical=(3440, 1440)))
        else:
            data.append(boundary("step_start", i, step.op, o, counts))
        if step.op != "end":
            counts = dict(counts)
            counts["requested"] += 8 + int(rejected)
            counts["shown"] += 8
            counts["rejected"] += int(rejected)
        if step.op == "pan":
            o = tuple(a + b for a, b in zip(start, step.argument, strict=True))
        data.append(boundary("step_end", i, step.op, o, counts))
    data.append(outcome("scenario_exit"))
    return data


def payload(rows):
    return b"startup text\n" + b"".join(fixture.PREFIX + json.dumps(row).encode() + b"\n" for row in rows)


class Evidence(unittest.TestCase):
    def accepted(self, rows, status=0):
        record = {"steps": []}
        receipt = fixture.Receipt(SCENARIO, HEAD, record)
        data = payload(rows)
        for offset in range(0, len(data), 23):
            receipt.feed(data[offset:offset + 23])
        receipt.finish(status)
        return record

    def test_action_file_and_complete_match(self):
        self.assertEqual(SCENARIO.content,
                         b"load\nstill 10\nstill 4\npan -100 0\nstill 4\npan 0 0\nend\n")
        result = self.accepted(events())
        self.assertEqual(result["menu_generation"], 1)
        self.assertEqual(result["gameplay_generation"], 2)
        self.assertEqual(result["steps"][2]["origin"][0], SCENARIO.start[0] - 100)
        self.assertEqual(result["load"]["start"]["memory"], 5)
        self.assertTrue(all(step["world"]["memory"] == 0 for step in result["steps"]))
        self.assertEqual(result["steps"][-1]["origin"], list(SCENARIO.start))
        self.assertFalse(fixture.compare(result, self.accepted(events())))
        self.assertTrue(fixture.compare(result, self.accepted(events(rejected=True))))

    def test_invalid_plan_does_not_render_partial_script(self):
        spec = json.loads(driver.ACTIONS.read_bytes())
        for change in ({"version": True}, {"extra": 0}, {"settle_s": 31}, {"fixture_manifest_sha256": "0"*64},
                       {"start_origin": [False, 1]}, {"actions": []},
                       {"actions": [{"name": "still", "op": "still", "seconds": "1\nend"}]},
                       {"actions": [{"name": "pan", "op": "pan", "to": [201, 0]}]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                fixture.plan(json.dumps(spec | change).encode())
        with self.assertRaises(ValueError):
            fixture.plan(b'{"version":2,"version":1}')

    def test_stop_first_bad_record(self):
        for index, change in (
                (0, {"build_sha": "b"*40}), (0, {"scenario_sha256": "b"*64}),
                (0, {"driver": "wayland"}), (0, {"mode": [3440, 1440, 0]}),
                (2, {"generation": 1}), (2, {"origin": [1, 1]}), (2, {"zoom": 1}),
                (3, {"scrolling": 1}), (4, {"logical": [3440, 1440]}),
                (4, {"memory": 1}), (5, {"shown": 0}),
                (6, {"origin": [1, 2]}), (8, {"requested": 1}), (-1, {"keyboard": True}),
                (-1, {"mouse_buttons": 1}), (-1, {"player_quit": True})):
            rows = events()
            rows[index] |= change
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                self.accepted(rows)
        for rows in (events()[:-1], [*events(), identity()], [identity(), *events()],
                     [outcome("invalid", "own_window_lost_focus")], events()[:3] + events()[4:]):
            with self.assertRaises(ValueError):
                self.accepted(rows)
        with self.assertRaises(ValueError):
            self.accepted(events(), 1)
        receipt = fixture.Receipt(SCENARIO, HEAD, {"steps": []})
        receipt.feed(payload(events())[:-1])
        with self.assertRaises(ValueError):
            receipt.finish(0)


class FakeAttach:
    def poll(self):
        return 0

    def wait(self, timeout):
        return 0


class OwnedRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.install = self.path / "install"
        self.install.mkdir()
        (self.install / "test-receipt").write_bytes(b"synthetic isolated install")
        self.save = self.path / "fixture"
        module = self.save / "modules" / "Arcanum"
        module.mkdir(parents=True)
        sent = module / "save.txt"
        sent.write_bytes(b"no game assets")
        manifest = self.save / "SHA256SUMS"
        manifest.write_text(driver.digest(sent) + "  modules/Arcanum/save.txt\n")
        patcher = patch.object(driver, "APPROVED_FIXTURE", driver.digest(manifest))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.package = self.path / "bench.zip"
        self.package.write_bytes(b"never executed")
        self.args = SimpleNamespace(sha=HEAD, out=self.path, fixture=self.save, install=self.install,
                                    budget_s=5, store=None)

    def simulate(self, streams, *, wrong_label=False):
        self.calls, self.created, self.owned, self.attach = [], 0, False, 0
        self.label = ""

        def local(*args, **_):
            self.calls.append(args)
            cmd = args[0]
            text, code = "", 0
            if cmd == "create":
                self.created += 1
                self.label = args[2].split("=", 1)[1]
                self.owned = True
                self.assertEqual(args[2].split("=", 1)[0], guard.LABEL)
                self.assertIn("--network=none", args)
                self.assertIn("--pull=never", args)
                self.assertIn("SDL_EVENT_LOGGING=0", args)
                self.assertNotIn("ARC_BENCH_X11_ESCAPE=1", args)
                self.assertIn(f"ARC_BENCH_SCENARIO={driver.SCENARIO_PATH}", args)
                self.assertTrue(args[-1].endswith("exec /game/arcanum-modern --renaissance-launcher"))
                self.assertNotIn("xdotool", args[-1])
                text = CONTAINER
            elif cmd == "container":
                self.assertEqual(args, ("container", "exists", CONTAINER))
                code = int(not self.owned)
            elif cmd == "inspect":
                self.assertEqual(args[-1], CONTAINER)
                text = f"{CONTAINER} {'not-ours' if wrong_label else self.label}"
            elif cmd == "rm":
                self.assertEqual(args, ("rm", "--force", CONTAINER))
                self.owned = False
            elif cmd == "stop":
                self.assertEqual(args, ("stop", "--time", "3", CONTAINER))
            else:
                self.fail(f"unexpected fake Podman call {args}")
            return SimpleNamespace(returncode=code, stdout=text)

        def startup(ident, log):
            self.assertEqual(ident, CONTAINER)
            log.write(streams[self.attach])
            log.flush()
            self.attach += 1
            return FakeAttach()

        report = {"identity": {"package_sha256": driver.digest(self.package)}, "runs": []}
        with patch.object(guard, "run_podman", side_effect=local), patch.object(driver, "attach_podman", side_effect=startup), \
                patch.object(driver, "connection", return_value=CONN), patch.object(driver, "require_ac"):
            try:
                driver.device_runs(self.args, report, SCENARIO, self.package, CONN)
            except guard.Blocked as error:
                report["problem"] = str(error)
        return report

    def test_exact_two_owned_repetitions(self):
        report = self.simulate([payload(events()), payload(events())])
        self.assertEqual(self.created, 2)
        self.assertTrue(report["success"])
        for run in report["runs"]:
            self.assertTrue(run["scenario_exit_verified"])
            self.assertFalse(run["player_quit"])
            self.assertEqual(run["cleanup"], "verified")

    def test_two_valid_different(self):
        report = self.simulate([payload(events()), payload(events(rejected=True))])
        self.assertEqual(self.created, 2)
        self.assertEqual(report["outcome"], "valid_observation_mismatch")
        self.assertTrue(report["observation_valid"])
        self.assertFalse(report["success"])

    def test_first_invalid_does_not_retry(self):
        data = events()
        data[0]["build_sha"] = "b" * 40
        report = self.simulate([payload(data)])
        self.assertEqual(self.created, 1)
        self.assertIn("mismatch", report["runs"][0]["problem"])
        self.assertEqual(report["runs"][0]["cleanup"], "verified")
        self.assertFalse(report["runs"][0]["scenario_exit_verified"])

    def test_wrong_owner_not_touched_and_no_second_launch(self):
        report = self.simulate([payload(events())], wrong_label=True)
        self.assertEqual(self.created, 1)
        self.assertEqual(report["runs"][0]["cleanup"], "failed")
        self.assertTrue(all(call[0] not in ("stop", "rm") for call in self.calls))

    def test_running_child_bad_identity_stops_immediately(self):
        rows = events()
        rows[0]["scenario_sha256"] = "b" * 64
        log = self.path / "running.private.log"
        log.write_bytes(payload(rows))
        child = SimpleNamespace(poll=lambda: None)
        receipt = fixture.Receipt(SCENARIO, HEAD, {"steps": []})
        with patch.object(driver.time, "sleep") as sleep, patch.object(driver.time, "monotonic", return_value=0):
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                driver.await_engine(child, log, receipt, 1)
        sleep.assert_not_called()
        receipt = fixture.Receipt(SCENARIO, HEAD, {"steps": []})
        with patch.object(driver.time, "sleep") as sleep, patch.object(driver.time, "monotonic", return_value=2):
            with self.assertRaisesRegex(guard.Blocked, "time budget"):
                driver.await_engine(child, log, receipt, 1)
        sleep.assert_not_called()

    def test_cli_preflight_does_not_launch(self):
        out = self.path / "report"
        args = ["--scenario-only", "--preflight-only", "--engine", str(self.path), "--sha", HEAD,
                "--fixture", str(self.save), "--install", str(self.install), "--out", str(out),
                "--lock", str(self.path / "lock")]
        lock = self.path / "lock"
        lock.touch()
        buffer = io.StringIO()
        inputs = {"engine": self.path, "fixture": self.save, "install": self.install}
        with patch.object(driver, "check_paths", return_value=(out, inputs, lock)), \
                patch.object(driver, "preflight", return_value=(SCENARIO, self.package, CONN, {})), \
                patch.object(driver, "device_runs") as execute, redirect_stdout(buffer):
            self.assertEqual(driver.main(args), 0)
        execute.assert_not_called()
        report = json.loads(buffer.getvalue())
        self.assertEqual(report, json.loads((out / "report.json").read_text()))
        self.assertEqual(report["outcome"], "preflight_only")
        self.assertFalse(report["success"])
        self.assertFalse(report["observation_valid"])

    def test_package_snapshot_validation(self):
        binary = self.path / "binary"
        binary.write_bytes(b"not executable")
        manifest = json.dumps({"revision": HEAD, "working_tree_modified": False, "includes_game_data": False,
                               "sha256": {"arcanum-modern": driver.digest(binary)}})
        with ZipFile(self.package, "w") as archive:
            archive.write(binary, "arcanum-modern")
            archive.writestr("ArcanumModern/manifest.json", manifest)
        with patch.object(driver, "output", return_value="1 T bench_scenario_arm\n2 T bench_scenario_event\n3 T bench_scenario_graphics"):
            self.assertEqual(driver.verify_zip(self.package, binary, HEAD), driver.digest(binary))
        with ZipFile(self.package, "a") as archive:
            link = ZipInfo("modern-ui/escape")
            link.create_system = 3
            link.external_attr = 0o120777 << 16
            archive.writestr(link, "../fixture")
        with self.assertRaises(guard.Blocked):
            driver.verify_zip(self.package, binary, HEAD)


if __name__ == "__main__":
    unittest.main()
