#!/usr/bin/env python3
"""S5 no-input receipts and owned cleanup tests. No real display, Podman, or game."""

from contextlib import redirect_stdout
import io
from itertools import product
import json
import os
from pathlib import Path
import shutil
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
ALIGNMENT = fixture.alignment_plan()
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


def events(rejected=False, loaded=(242860, -3487680), prepare_rejected=False):
    data = [identity()]
    start = SCENARIO.start
    o = loaded
    counts = dict.fromkeys(FIELDS, 0)
    for i, step in enumerate(SCENARIO.steps):
        if i == 0:
            data.append(boundary("step_start", i, step.op, o, counts | {"requested": 5, "memory": 5},
                                 generation=1, zoom=1, logical=(3440, 1440)))
        else:
            data.append(boundary("step_start", i, step.op, o, counts))
        if step.op != "end":
            counts = dict(counts)
            failed = rejected or (prepare_rejected and step.name in fixture.PREPARATION)
            counts["requested"] += 8 + int(failed)
            counts["shown"] += 8
            counts["rejected"] += int(failed)
        if step.op == "align":
            o = start
        if step.op == "pan":
            o = tuple(a + b for a, b in zip(start, step.argument, strict=True))
        data.append(boundary("step_end", i, step.op, o, counts))
    data.append(outcome("scenario_exit"))
    return data


def alignment_events(reason=None, key=0, mouse=0, *, mismatch=True):
    rows = events()[:6 if reason else 7]
    rows[0]["scenario_sha256"] = ALIGNMENT.digest
    if reason:
        terminal = outcome("invalid", reason, key=key, mouse=mouse)
        if reason == "align_wrong_step" and mismatch:
            terminal["align_mismatch"] = {
                "route_step": 28, "direction": 7, "native_branch": "perception_boundary",
                "predicted": [24, 12], "requested": [0, 12], "observed": [0, 12],
                "effective_distance": 8, "horizontal_limit": True, "vertical_limit": False,
            }
        rows.append(terminal)
    else:
        arrived = rows[-1]
        rows.extend([arrived | {"event": event, "index": 3, "step": "end"}
                     for event in ("step_start", "step_end")])
        rows.append(outcome("scenario_exit", key=key, mouse=mouse))
    return rows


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
                         b"load\nstill 3\nalign 244272 -3487068\nstill 10\nstill 4\npan -100 0\nstill 4\npan 0 0\nend\n")
        result = self.accepted(events())
        self.assertEqual(result["menu_generation"], 1)
        self.assertEqual(result["gameplay_generation"], 2)
        self.assertEqual(result["steps"][1]["origin"][0], SCENARIO.start[0] - 100)
        self.assertEqual(result["loaded_origin"], [242860, -3487680])
        self.assertEqual(result["aligned_origin"], list(SCENARIO.start))
        self.assertEqual(list(result["preparation"]), ["observe", "align", "settle"])
        self.assertEqual(len(result["steps"]), 4)
        self.assertEqual(result["load"]["start"]["memory"], 5)
        self.assertTrue(all(step["world"]["memory"] == 0 for step in result["steps"]))
        self.assertEqual(result["steps"][-1]["origin"], list(SCENARIO.start))
        self.assertFalse(fixture.compare(result, self.accepted(events())))
        self.assertTrue(fixture.compare(result, self.accepted(events(rejected=True))))
        self.assertFalse(fixture.compare(result, self.accepted(events(prepare_rejected=True))))
        self.assertEqual(fixture.compare(result, self.accepted(events(loaded=(242861, -3487680)))),
                         [{"action": "*", "field": "loaded_origin"}])

    def test_native_mismatch_is_bounded_and_only_an_invalid_alignment_exit(self):
        mismatch = {"route_step": 28, "direction": 7, "native_branch": "perception_boundary",
                    "predicted": [24, 12], "requested": [0, 12], "observed": [0, 12],
                    "effective_distance": 8, "horizontal_limit": True, "vertical_limit": False}
        invalid = outcome("invalid", "align_wrong_step")
        row = invalid | {"align_mismatch": mismatch}
        record = {"steps": []}
        receipt = fixture.Receipt(SCENARIO, HEAD, record)
        with self.assertRaisesRegex(ValueError, "engine stopped: align_wrong_step"):
            receipt.feed(payload([*events()[:6], row]))
        self.assertEqual(record["engine_exit"], row)
        self.assertEqual(record["steps"], [])
        self.assertEqual(record["engine_exit_observed"], "before_driver_stop")
        with self.assertRaisesRegex(ValueError, "outside active alignment"):
            self.accepted([identity(), row])
        for bad in (outcome("scenario_exit") | {"align_mismatch": mismatch},
                    outcome("invalid", "align_edge_blocked") | {"align_mismatch": mismatch},
                    *[invalid | {"align_mismatch": mismatch | change} for change in (
                        {"route_step": 0}, {"direction": 8}, {"direction": True},
                        {"observed": [2049, 0]}, {"observed": [24, 12]}, {"observed": [0, 0]},
                        {"requested": None}, {"requested": [True, 12]}, {"horizontal_limit": 1},
                        {"effective_distance": -1}, {"native_branch": "unknown"}, {"actor": 1})]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fixture.validate_exit(bad)
        fixture.validate_exit(invalid)  # Historical receipts were emitted without a payload.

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
                (2, {"generation": 1}), (2, {"zoom": 1}),
                (3, {"scrolling": 1}), (4, {"logical": [3440, 1440]}),
                (4, {"memory": 1}), (5, {"shown": 0}),
                (6, {"origin": [244273, -3487068]}), (8, {"requested": 1}), (-1, {"keyboard": True}),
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
    def __init__(self, status=0):
        self.status = status

    def poll(self):
        return self.status

    def wait(self, timeout):
        return self.status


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
        lines = []
        for ext in (".tfaf", ".tfai", ".gsi", ".bmp"):
            sent = module / ("Slot0001" + ext)
            sent.write_text("synthetic: " + ext)
            lines.append(driver.digest(sent) + "  " + sent.relative_to(self.save).as_posix() + "\n")
        manifest = self.save / "SHA256SUMS"
        manifest.write_text("".join(lines))
        patcher = patch.object(driver, "APPROVED_FIXTURE", driver.digest(manifest))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.package = self.path / "bench.zip"
        self.package.write_bytes(b"never executed")
        self.store = self.path / "store"
        self.store.mkdir()
        (self.store / "content").write_bytes(b"synthetic pack content")
        self.args = SimpleNamespace(sha=HEAD, out=self.path, fixture=self.save, install=self.install,
                                    budget_s=5, store=self.store)

    def simulate(self, streams, *, wrong_label=False, rootless="true", info_code=0, uid=1000, euid=1000,
                 bad_copy=False, spec=SCENARIO, engine_code=0, store_changes_at_create=False):
        self.calls, self.created, self.owned, self.attach = [], 0, False, 0
        self.label = ""

        def local(*args, **_):
            self.calls.append(args)
            cmd = args[0]
            text, code = "", 0
            if cmd == "info":
                self.assertEqual(args, ("info", "--format", "{{.Host.Security.Rootless}}"))
                text, code = rootless, info_code
            elif cmd == "create":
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
            if bad_copy:
                (self.path / f"run-{self.attach}" / "modules/Arcanum/unexpected").write_text("extra")
            return FakeAttach(engine_code)

        def connection():
            if store_changes_at_create:
                (self.store / "content").unlink()
            return CONN

        report = {"identity": {"package_sha256": driver.digest(self.package),
                               "pack_store_metadata_sha256": driver.pack_store_fingerprint(self.store)}, "runs": []}
        with patch.object(guard, "run_podman", side_effect=local), patch.object(driver, "attach_podman", side_effect=startup), \
                patch.object(guard.os, "getuid", return_value=uid), patch.object(guard.os, "geteuid", return_value=euid), \
                patch.object(driver, "connection", side_effect=connection), patch.object(driver, "require_ac"):
            try:
                if spec.alignment_evidence:
                    report["outcome"] = "invalid"
                    driver.alignment_run(self.args, report, spec, self.package, CONN)
                else:
                    driver.device_runs(self.args, report, spec, self.package, CONN)
            except guard.Blocked as error:
                report["problem"] = str(error)
        return report

    def test_alignment_script_and_diagnostic_outcomes(self):
        self.assertEqual(ALIGNMENT.content, b"load\nstill 3\nalign 244272 -3487068\nend\n")
        for reason, expected in ((None, "align_reached"), ("align_wrong_step", "align_stopped"),
                                 ("align_edge_blocked", "align_stopped")):
            with self.subTest(reason=reason):
                rows = alignment_events(reason)
                report = self.simulate([payload(rows)], spec=ALIGNMENT, engine_code=int(bool(reason)))
                self.assertEqual(self.created, 1)
                self.assertEqual(report["outcome"], expected)
                run = report["run"]
                self.assertTrue(run["alignment_exit_verified"])
                self.assertEqual(run["engine_exit"], rows[-1])
                self.assertEqual(run["engine_exit_observed"], "before_driver_stop")
                self.assertEqual(run["align_start"], rows[5])
                self.assertEqual(run["loaded_origin"], [242860, -3487680])
                self.assertEqual(run["steps"], [])
                if not reason:
                    self.assertEqual(tuple(run["aligned_origin"]), fixture.REFERENCE)
                (self.path / "candidate.zip").unlink()
                shutil.rmtree(self.path / "run-1")

    def test_alignment_invalid_does_not_retry_or_replace_first_blocker(self):
        late = alignment_events("align_wrong_step")
        late[0]["scenario_sha256"] = BUILD
        for rows, copy_failure, cleanup_failure in (
                (late, False, False),
                (alignment_events("align_wrong_step", mismatch=False), False, False),
                (alignment_events("align_wrong_step", key=1), False, False),
                (alignment_events("align_wrong_step", mouse=1), False, False),
                (alignment_events("unexpected_input_or_close"), False, False),
                (alignment_events("own_window_lost_focus"), False, False),
                (alignment_events("time_limit"), False, False),
                (alignment_events(), True, False),
                (alignment_events("align_wrong_step"), True, True)):
            with self.subTest(rows=rows[-1], copy_failure=copy_failure, cleanup_failure=cleanup_failure):
                report = self.simulate([payload(rows)], spec=ALIGNMENT, bad_copy=copy_failure,
                                       wrong_label=cleanup_failure, engine_code=int(rows[-1]["outcome"] == "invalid"))
                self.assertEqual(self.created, 1)
                self.assertEqual(report["outcome"], "invalid")
                run = report["run"]
                self.assertEqual(run["steps"], [])
                self.assertEqual(report["blocker"], run["problem"])
                self.assertEqual(run["copy_tree"]["valid"], not copy_failure)
                if copy_failure and cleanup_failure:
                    self.assertEqual(run["problem"], "engine stopped: align_wrong_step")
                    self.assertEqual([x["layer"] for x in run["failures"]], ["alignment", "cleanup", "copy_tree"])
                else:
                    self.assertNotIn("align_mismatch", run.get("engine_exit", {}))
                (self.path / "candidate.zip").unlink()
                shutil.rmtree(self.path / "run-1")

    def test_alignment_stop_must_be_a_known_reason_during_active_alignment(self):
        complete = alignment_events()
        for boundary, reason, error in (
                (6, "align_unknown", "unknown native alignment stop reason"),
                (7, "align_camera_drift", "alignment stop outside active alignment"),
                (8, "align_edge_blocked", "alignment stop outside active alignment"),
                (9, "align_edge_blocked", "alignment stop outside active alignment")):
            with self.subTest(boundary=boundary, reason=reason):
                receipt = fixture.Receipt(ALIGNMENT, HEAD, {"steps": []})
                with self.assertRaisesRegex(ValueError, error):
                    receipt.feed(payload([*complete[:boundary], outcome("invalid", reason)]))
                self.assertNotIn("alignment_stop", receipt.record)
        valid = fixture.Receipt(ALIGNMENT, HEAD, {"steps": []})
        valid.feed(payload(alignment_events("align_edge_blocked")))
        valid.finish(1)
        self.assertEqual(valid.record["alignment_stop"], "align_edge_blocked")

    def test_alignment_receipt_invalid_attach_or_input_and_separate_s5_runner(self):
        rows = alignment_events("align_wrong_step")
        receipt = fixture.Receipt(ALIGNMENT, HEAD, {"steps": []})
        receipt.feed(payload(rows))
        with self.assertRaisesRegex(ValueError, "no verified alignment stop exit"):
            receipt.finish(0)
        for option in ({"key": 1}, {"mouse": 1}):
            receipt = fixture.Receipt(ALIGNMENT, HEAD, {"steps": []})
            with self.assertRaisesRegex(ValueError, "unexpected input in alignment diagnostic"):
                receipt.feed(payload(alignment_events(**option)))
        with self.assertRaisesRegex(guard.Blocked, "not an S5 run"):
            driver.device_runs(self.args, {}, ALIGNMENT, self.package, CONN)

    def test_exact_two_owned_repetitions(self):
        report = self.simulate([payload(events()), payload(events())])
        self.assertEqual(self.created, 2)
        self.assertEqual([call[0] for call in self.calls].count("info"), 2)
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
        self.assertTrue(report["runs"][0]["copy_tree"]["valid"])
        self.assertEqual(report["blocker"], report["runs"][0]["problem"])

    def test_late_exit_without_verified_identity_or_alignment_strips_mismatch(self):
        mismatch = {"route_step": 28, "direction": 7, "native_branch": "perception_boundary",
                    "predicted": [24, 12], "requested": [0, 12], "observed": [0, 12],
                    "effective_distance": 8, "horizontal_limit": True, "vertical_limit": False}
        terminal = outcome("invalid", "align_wrong_step", key=2, mouse=1)
        rows = [identity() | {"build_sha": "b" * 40}, terminal | {"align_mismatch": mismatch}]
        report = self.simulate([payload(rows)])
        self.assertEqual(self.created, 1)
        run = report["runs"][0]
        self.assertEqual(run["engine_exit"], terminal)
        self.assertEqual(run["engine_exit_observed"], "after_driver_stop_request")
        self.assertEqual(run["align_mismatch_provenance"], "not_retained_unverified_late_exit")
        self.assertTrue(run["own_stop_before_terminal_read"])
        self.assertEqual(run["cleanup"], "verified")
        self.assertIn("mismatch", run["problem"])
        self.assertFalse(run["scenario_exit_verified"])
        self.assertNotIn("termination_class", run)

    def test_primary_failures_and_stop_attribution(self):
        for camera_error, tree_error, cleanup_error in product((False, True), repeat=3):
            if not (camera_error or tree_error or cleanup_error):
                continue  # Two valid repetitions are tested separately.
            with self.subTest(camera_error=camera_error, tree_error=tree_error, cleanup_error=cleanup_error):
                rows = events()
                if camera_error:
                    rows[6]["origin"] = [244273, -3487068]
                    rows[-1] = outcome("invalid", "unexpected_input_or_close")
                report = self.simulate([payload(rows)], bad_copy=tree_error, wrong_label=cleanup_error)
                self.assertEqual(self.created, 1)
                run = report["runs"][0]
                self.assertEqual(run["copy_tree"]["valid"], not tree_error)
                self.assertEqual(run["cleanup"], "failed" if cleanup_error else "verified")
                first = ("alignment did not reach the calibrated reference" if camera_error else
                         run["cleanup_problem"] if cleanup_error else "unexpected_copy_file")
                self.assertEqual(report["blocker"], first)
                self.assertEqual(run["termination_class"] if camera_error else None,
                                 "unattributed_after_driver_stop_request" if camera_error else None)
                if camera_error:
                    self.assertTrue(run["own_stop_before_terminal_read"])
                self.assertEqual([x["layer"] for x in run["failures"]],
                                 (["scenario"] if camera_error else []) + (["cleanup"] if cleanup_error else [])
                                 + (["copy_tree"] if tree_error else []))
                (self.path / "candidate.zip").unlink()
                shutil.rmtree(self.path / "run-1")

    def test_interruption_observation_is_not_external_input_attribution(self):
        for keys, label in ((0, "unattributed_before_driver_stop_zero_counted_keys_and_buttons"),
                            (1, "engine_counted_keyboard_or_mouse_button_before_driver_stop")):
            rows = events()[:3] + [outcome("invalid", "unexpected_input_or_close", key=keys)]
            report = self.simulate([payload(rows)])
            run = report["runs"][0]
            self.assertEqual(run["termination_class"], label)
            self.assertFalse(run["own_stop_before_terminal_read"])
            self.assertTrue(run["copy_tree"]["valid"])
            (self.path / "candidate.zip").unlink()
            shutil.rmtree(self.path / "run-1")

    def test_wrong_owner_not_touched_and_no_second_launch(self):
        report = self.simulate([payload(events())], wrong_label=True)
        self.assertEqual(self.created, 1)
        self.assertEqual(report["runs"][0]["cleanup"], "failed")
        self.assertTrue(all(call[0] not in ("stop", "rm") for call in self.calls))

    def test_rootless_is_mandatory_before_create(self):
        for opts, calls in (({"uid": 0, "euid": 0}, []), ({"euid": 0}, []),
                            ({"rootless": "false"}, ["info"]), ({"rootless": ""}, ["info"]),
                            ({"rootless": "true", "info_code": 1}, ["info"])):
            with self.subTest(opts=opts):
                report = self.simulate([], **opts)
                self.assertEqual([c[0] for c in self.calls], calls)
                self.assertEqual(self.created, 0)
                self.assertEqual(len(report["runs"]), 1)
                self.assertFalse(report["runs"][0]["container_created"])
                self.assertEqual(report["runs"][0]["cleanup"], "not needed")
                (self.path / "candidate.zip").unlink()
                shutil.rmtree(self.path / "run-1")

    def test_mutated_store_before_owned_create_blocks_s5_and_alignment(self):
        for spec in (SCENARIO, ALIGNMENT):
            with self.subTest(alignment=spec.alignment_evidence):
                report = self.simulate([], spec=spec, store_changes_at_create=True)
                self.assertEqual(self.created, 0)
                self.assertIn("pack store missing or changed since preflight", report["blocker"])
                self.assertFalse(report["pack_store_unchanged"])
                (self.path / "candidate.zip").unlink()
                shutil.rmtree(self.path / "run-1")
                (self.store / "content").write_bytes(b"synthetic pack content")

    def test_preflight_requires_rootless_before_ps_or_image(self):
        with patch.object(guard.os, "getuid", return_value=1000), patch.object(guard.os, "geteuid", return_value=1000):
            with patch.object(guard, "run_podman", return_value=SimpleNamespace(returncode=0, stdout="false")) as local:
                with self.assertRaisesRegex(guard.Blocked, "rootless"):
                    guard.check_containers(driver.IMAGE)
                local.assert_called_once_with("info", "--format", "{{.Host.Security.Rootless}}", timeout=30)

    def test_early_terminal_with_late_attach_eof_is_invalid(self):
        log = self.path / "late.private.log"
        log.write_bytes(payload(events()))
        child = SimpleNamespace(poll=iter([None, 0]).__next__)
        receipt = fixture.Receipt(SCENARIO, HEAD, {"steps": []})
        with patch.object(driver.time, "sleep"), patch.object(driver.time, "monotonic", side_effect=[.99, .99, 1.01]), \
                patch.object(receipt, "finish", wraps=receipt.finish) as finish:
            with self.assertRaisesRegex(guard.Blocked, "time budget"):
                driver.await_engine(child, log, receipt, 1)
        self.assertTrue(receipt.ended)
        finish.assert_not_called()

    def test_driver_checkout_and_exact_action_bytes(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.path), *args], stderr=subprocess.DEVNULL).decode().strip()

        git("init")
        sources = {name: self.path / name for name in driver.SOURCE_FILES}
        entry = self.path / driver.ARD_PATH
        for name, location in (sources | {driver.ARD_PATH: entry}).items():
            location.parent.mkdir(parents=True, exist_ok=True)
            location.write_text(name + "\n")
        git("add", "tools")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "synthetic receipts")
        sha = git("rev-parse", "HEAD")
        action = sources[driver.ACTION_PATH]
        with patch.object(driver, "BENCH", self.path / "tools/bench"), patch.object(driver, "SOURCE_FILES", sources):
            identities, plan = driver.driver_receipt(self.path, sha, entry)
            self.assertEqual(set(identities), set(sources) | {driver.ARD_PATH})
            self.assertEqual(identities[driver.ACTION_PATH], driver.digest(action))
            self.assertEqual(plan, action.read_bytes())
            with self.assertRaisesRegex(guard.Blocked, "exact pinned engine checkout"):
                driver.driver_receipt(self.path, sha, self.path / "other/ard")
            action.write_text("changed outside the reviewed action plan")
            with self.assertRaisesRegex(guard.Blocked, driver.ACTION_PATH):
                driver.driver_receipt(self.path, sha, entry)
            git("checkout", "--", driver.ACTION_PATH)
            entry.write_text("changed arcanum launcher")
            with self.assertRaisesRegex(guard.Blocked, driver.ARD_PATH):
                driver.driver_receipt(self.path, sha, entry)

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
        inputs = {"engine": self.path, "fixture": self.save, "install": self.install, "store": self.store}
        identity = {"pack_store_metadata_sha256": driver.pack_store_fingerprint(self.store)}
        with patch.object(driver, "check_paths", return_value=(out, inputs, lock)), \
                patch.object(driver, "preflight", return_value=(SCENARIO, self.package, CONN, identity)), \
                patch.object(driver, "device_runs") as execute, redirect_stdout(buffer):
            self.assertEqual(driver.main(args), 0)
        execute.assert_not_called()
        report = json.loads(buffer.getvalue())
        self.assertEqual(report, json.loads((out / "report.json").read_text()))
        self.assertEqual(report["outcome"], "preflight_only")
        self.assertEqual([report[k] for k in ("frame_time", "pack_lookups", "sampled_draws")], ["N/A"] * 3)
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
        with patch.object(driver, "output", return_value="1 T bench_scenario_arm\n2 T bench_scenario_event\n3 T bench_scenario_graphics\n4 T scroll_bench_steps\n5 T scroll_bench_step"):
            self.assertEqual(driver.verify_zip(self.package, binary, HEAD), driver.digest(binary))
        with ZipFile(self.package, "a") as archive:
            link = ZipInfo("modern-ui/escape")
            link.create_system = 3
            link.external_attr = 0o120777 << 16
            archive.writestr(link, "../fixture")
        with self.assertRaises(guard.Blocked):
            driver.verify_zip(self.package, binary, HEAD)


def synthetic_ard_child(args):
    """The actual ard shell command invokes the real Python CLI with local test doubles."""
    tool = Path(driver.__file__).resolve()
    assert args[:5] == ["-I", "-B", "-X", "pycache_prefix=/dev/null", str(tool)]
    work = Path(os.environ["SYNTHETIC_ARD_ROOT"]).resolve()
    package = work / "synthetic.zip"
    tested_exit = os.environ.get("SYNTHETIC_ARD_EXIT", "")
    rows = alignment_events(tested_exit or None)

    def preflight(opts):
        assert opts.ard_entry == tool.parents[1] / "deck/ard"
        store_sha = driver.pack_store_fingerprint(opts.store)
        assert opts.lock == work / "Games/Arcanum-dev/state/heavy.lock"
        chosen = ALIGNMENT if opts.align_evidence_only else SCENARIO
        return chosen, package, CONN, {"package_sha256": driver.digest(package), "scenario_sha256": chosen.digest,
                                       "pack_store_metadata_sha256": store_sha}

    def launch(opts, number, plan, pkg, conn, record, deadline, package_sha, store_sha):
        assert number == 1 and plan == ALIGNMENT and opts.install == work / "test/install"
        assert package_sha == driver.digest(pkg) and conn == CONN
        assert store_sha == driver.pack_store_fingerprint(opts.store)
        with (work / "synthetic-launches").open("a") as log:
            log.write("synthetic\n")
        evidence = fixture.Receipt(plan, opts.sha, record)
        rows[0]["build_sha"] = opts.sha
        evidence.feed(payload(rows))
        evidence.finish(int(bool(tested_exit)))
        if tested_exit:
            driver.blocker(record, "alignment", "engine stopped: " + tested_exit)
        record.update(alignment_exit_verified=True, cleanup="verified", copy_tree={"valid": True})

    with patch.object(driver, "preflight", side_effect=preflight), patch.object(driver, "launch", side_effect=launch), \
            patch.object(driver, "verify_inputs"), patch.object(guard, "mount_source", return_value="safe"), \
            patch.object(driver, "alignment_home", return_value=work):
        return driver.main(args[5:])


class ArdAlignment(unittest.TestCase):
    def test_ard_entry_exit_codes_exclusive_mode_and_consumed_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            for name in ("test/install", "Games/Arcanum-dev/state", "bin", "protected", "backups", "engine",
                         "fixture", "other-lock", "store", "empty-store"):
                (work / name).mkdir(parents=True)
            markers = work / "Games/Arcanum-dev/state"
            (markers / "heavy.lock").touch()
            (work / "other-lock/heavy.lock").touch()
            (work / "synthetic.zip").write_bytes(b"synthetic only")
            (work / "store/content").write_bytes(b"synthetic pack content")
            (work / "test/install/.ard-test-install").touch()
            python3 = work / "bin/python3"
            python3.write_text(f"#!{sys.executable}\nimport runpy, sys\n"
                               f"run = runpy.run_path({str(Path(__file__).resolve())!r})\n"
                               "raise SystemExit(run['synthetic_ard_child'](sys.argv[1:]))\n")
            python3.chmod(0o700)
            test_ard = Path(driver.__file__).resolve().parents[1] / "deck/ard"
            launch_count = work / "synthetic-launches"
            env = dict(os.environ, PATH=str(python3.parent) + os.pathsep + os.environ["PATH"],
                       PYTHONDONTWRITEBYTECODE="1", ARD_ROOT=str(work), ARD_STATE=str(markers),
                       ARD_CONFIG=str(work / "absent-config"), ARD_TEST_ROOT=str(work / "test"),
                       ARD_GAME=str(work / "protected"), ARD_PROTECTED=str(work / "unmounted"),
                       ARD_BACKUPS=str(work / "backups"),
                       SYNTHETIC_ARD_ROOT=str(work))

            def invoke(name, code, *flags, sha=HEAD, reason="", state=markers, store="store",
                       mode="--align-evidence-only"):
                args = [test_ard, "deck-check", mode, "--engine", work / "engine", "--sha", sha,
                        "--fixture", work / "fixture", "--out", work / name, *flags]
                if store is not None:
                    args += ["--store", work / store]
                done = subprocess.run(args,
                                      env=dict(env, SYNTHETIC_ARD_EXIT=reason, ARD_STATE=str(state)),
                                      text=True, capture_output=True, timeout=10)
                self.assertEqual(done.returncode, code, done.stderr + done.stdout)
                if code == 2:
                    return done
                return json.loads(done.stdout)

            invoke("bad-runs", 2, "--runs", "2")
            invoke("bad-mix", 2, "--scenario-only")
            for mode, code in (("--scenario-only", 1), ("--align-evidence-only", 6)):
                for store in (None, "missing-store", "empty-store"):
                    for flags in ((), ("--preflight-only",)):
                        with self.subTest(mode=mode, store=store, flags=flags):
                            rejected = invoke("bad-store", code, *flags, mode=mode, store=store)
                            self.assertIn("--store", rejected["blocker"])
                            self.assertFalse((work / "bad-store").exists())
            self.assertFalse(launch_count.exists())
            self.assertEqual(list(markers.glob(".s5-align-attempt-*")), [])
            dry = invoke("dry", 7, "--preflight-only")
            self.assertEqual(dry["outcome"], "preflight_only")
            self.assertIsNone(dry["run"])
            self.assertFalse(launch_count.exists())
            self.assertEqual(list(markers.glob(".s5-align-attempt-*")), [])
            stopped = invoke("stopped", 5, reason="align_wrong_step")
            self.assertEqual(stopped["outcome"], "align_stopped")
            self.assertEqual(stopped["steps"], [])
            self.assertEqual(stopped["run"]["engine_exit"], alignment_events("align_wrong_step")[-1])
            self.assertEqual(stopped, json.loads((work / "stopped/alignment-report.json").read_text()))
            self.assertFalse((work / "stopped/report.json").exists())
            self.assertEqual(launch_count.read_text().splitlines(), ["synthetic"])
            self.assertEqual((markers / f".s5-align-attempt-{HEAD}").read_text(), HEAD + "\n")
            blocked = invoke("attempt-2", 6)
            self.assertEqual(blocked["outcome"], "invalid")
            self.assertIn("already attempted", blocked["blocker"])
            self.assertEqual(launch_count.read_text().splitlines(), ["synthetic"])
            caller_lock = invoke("alternate-cli-lock", 6, "--lock", work / "other-lock/heavy.lock")
            self.assertIn("already attempted", caller_lock["blocker"])  # ard's pinned argument wins.
            alternate_state = invoke("alternate-state", 6, state=work / "other-lock")
            self.assertIn("canonical ard heavy.lock", alternate_state["blocker"])
            self.assertEqual(launch_count.read_text().splitlines(), ["synthetic"])
            reached = invoke("reached-next-sha", 4, sha="b" * 40)
            self.assertEqual(reached["outcome"], "align_reached")
            self.assertEqual(reached["steps"], [])
            self.assertEqual(launch_count.read_text().splitlines(), ["synthetic", "synthetic"])

    def test_direct_cli_rejects_noncanonical_state_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ("Games/Arcanum-dev/state", "alternate", "protected", "engine", "fixture", "install"):
                (root / name).mkdir(parents=True)
            state = root / "Games/Arcanum-dev/state"
            (state / "heavy.lock").touch()
            alternate = root / "alternate/heavy.lock"
            alternate.touch()
            opts = ["--align-evidence-only", "--engine", str(root / "engine"), "--sha", HEAD,
                    "--fixture", str(root / "fixture"), "--install", str(root / "install"),
                    "--protected", str(root / "protected"), "--out", str(root / "not-created")]

            def refused(lock):
                out = io.StringIO()
                with patch.object(driver, "alignment_home", return_value=root), \
                        patch.object(guard, "mount_source", return_value="safe"), \
                        patch.object(driver, "preflight") as preflight, redirect_stdout(out):
                    self.assertEqual(driver.main(opts + ["--lock", str(lock)]), 6)
                    preflight.assert_not_called()
                self.assertEqual(json.loads(out.getvalue())["outcome"], "invalid")
                self.assertFalse((root / "not-created").exists())
                return json.loads(out.getvalue())["blocker"]

            self.assertIn("canonical ard heavy.lock", refused(alternate))
            state.chmod(0o777)
            self.assertIn("writable canonical", refused(state / "heavy.lock"))
            state.chmod(0o755)
            state.rename(root / "preserved")
            state.symlink_to(alternate.parent, target_is_directory=True)
            self.assertIn("canonical ard heavy.lock", refused(state / "heavy.lock"))
            with patch.dict(os.environ, {"HOME": str(root / "alternate"), "ARD_STATE": str(root / "alternate")}), \
                    patch.object(driver.pwd, "getpwuid", return_value=SimpleNamespace(pw_dir=str(root))):
                self.assertEqual(driver.alignment_home(), root)



if __name__ == "__main__":
    unittest.main()
