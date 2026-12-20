"""Asset-free historical driver tests; mutations stay in each authored fixture."""
import contextlib
from contextlib import contextmanager
import ctypes
from datetime import datetime, timezone
import errno
import hashlib
import io
import json
import os
import stat
import shutil
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import s5_mount_fixture_cleanup as cleanup
import s5_stationary_history as history

REAL_STATX = history.statx_birth_ns



class StationaryHistory(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        self.root = home / "cases"
        self.root.mkdir()
        self.state_root = home / "state"
        self.state_root.mkdir(mode=0o700)
        self.state = os.open(self.state_root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.state)
        self.install = home / "install"
        self.install.mkdir()
        self.protected = home / "protected"
        self.protected.mkdir()
        (self.install / ".ard-test-install").write_text(
            f"source={self.protected}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        self.original = home / "original"
        self.original.mkdir()
        sha_sums = "".join(f"{'0' * 64}  modules/Authored/00000001{ext}\n"
                           for ext in (".gsi", ".tfaf", ".tfai", ".bmp")).encode()
        (self.original / "SHA256SUMS").write_bytes(sha_sums)
        approved = patch.object(history.guard, "APPROVED_FIXTURE", hashlib.sha256(sha_sums).hexdigest())
        approved.start()
        self.addCleanup(approved.stop)
        self.paths = tuple(self.root / f"S5-mount-fixture-{tag}copy00" / "positive" for tag in ("m4", "m7"))
        self.rows, self.lives, self.records = [], [], []
        self.birth = {}
        self.work_descriptors = {}
        for attempt, path in zip(history.SOURCES, self.paths):
            path.parent.mkdir(mode=0o700)
            path.mkdir(mode=0o700)
            (path / "modules/Authored").mkdir(parents=True)
            blob = b"authored only"
            (path / "modules/Authored/canary").write_bytes(blob)
            (path / "game-work/work").mkdir(parents=True)
            current = path / "game-upper/modules/Authored/Save/Current"
            current.mkdir(parents=True)
            (current / "a space").write_bytes(blob)
            group = len(self.rows)
            created = (path.parent.stat().st_ctime_ns // history.NS + 2 + group * 2) * history.NS + 100_000_000
            begin = path.parent.stat().st_ctime_ns // history.NS - 1
            event_times = [created + step * 1_000_000 for step in range(7)]
            work = path / "game-work/work"
            for target, stamp in ((path, created - 2_000_000), (path / "game-upper", created - 1_000_000),
                                  (work, created + 500_000)):
                self.birth[tuple(self.pin(target))] = stamp
            descriptor = os.open(work, os.O_RDONLY | os.O_DIRECTORY)
            self.work_descriptors[tuple(self.pin(work))] = descriptor
            self.addCleanup(os.close, descriptor)
            work.chmod(0)
            life = {"version": 1, "attempt": attempt, "case": str(path),
                    "source_merge": history.SOURCES[attempt], "container_id": str(group + 1) * 64,
                    "label_token": str(group + 1) * 32, "container_name": f"authored-{group}",
                    "image": history.deck.IMAGE, "events_ns": event_times, "query_begin_epoch": begin,
                    "query_end_epoch": created // history.NS + 2, "fixture_root": str(self.original),
                    "install_root": str(self.install), "install_identity": self.pin(self.install),
                    "protected_roots": [str(self.protected)]}
            payload = {"size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            world = "Authored/WorldUpdates"
            backup = f"{world}/before-00000001-{created // history.NS}-1"
            (path / "modules" / backup).mkdir(parents=True)
            files = ("Authored/canary", world + "/updates.log", backup + "/README.txt")
            directories = ("Authored", world, backup)
            for leaf in files[1:]:
                (path / "modules" / leaf).write_bytes(blob)
            if attempt == "M4":
                manifest = {"case": str(path), "source_merge": history.SOURCES[attempt], "entries": [
                    {"kind": "directory", "path": "modules/" + leaf} for leaf in directories] + [
                    {"kind": "file", "path": "modules/" + leaf, **payload} for leaf in files]}
            else:
                manifest = {"m7": history.SOURCES[attempt], "started": created // history.NS,
                            "finished": created // history.NS, "directories": list(directories),
                            "files": [{"path": leaf, **payload} for leaf in files]}
            private = self.state_root / f"private-{group}"
            if attempt == "M7":
                private = self.state_root / ".s5-stationary-m7-private/copy-manifest.json"
                private.parent.mkdir(mode=0o700)
            receipt = self.state_root / f"lifecycle-{group}"
            private_sha = self.write(private, manifest)
            lifecycle_sha = self.write(receipt, life)
            self.records.extend((private, receipt))
            self.lives.append(life)
            row = {"attempt": attempt, "case": str(path), "generation_identity": self.pin(path.parent),
                   "case_identity": self.pin(path), "visible_entries": 15, "visible_depth": 6,
                   "space_entries": 1, "current_space_files": 1,
                   "private_manifest": str(private), "private_manifest_identity": self.pin(private),
                   "private_manifest_sha256": private_sha,
                   "lifecycle_receipt": str(receipt), "lifecycle_receipt_identity": self.pin(receipt),
                   "lifecycle_receipt_sha256": lifecycle_sha}
            self.rows.append(row)
        approved = patch.object(history, "M4_MANIFEST", self.rows[0]["private_manifest_sha256"])
        approved.start()
        self.addCleanup(approved.stop)
        clock = patch.object(history.time, "time", return_value=self.lives[1]["query_end_epoch"] + 1)
        clock.start()
        self.addCleanup(clock.stop)
        self.witness = self.state_root / "witness"
        self.save_witness()
        self.event_index = 0
        self.exists = 1
        self.labelled = ""
        self.image_containers = ""
        self.invalid_event = None
        # Authored inode/clock adapter. Production uses a real Linux statx
        # and a real O_PATH descriptor, neither available on the test Mac.
        statx = patch.object(history, "statx_birth_ns",
                             side_effect=lambda fd, expected: self.birth[(expected.st_dev, expected.st_ino)])
        statx.start()
        self.addCleanup(statx.stop)
        limits = patch.object(history, "SURVEY_COUNTS", (15, 6, 1, 1))
        limits.start()
        self.addCleanup(limits.stop)
        flag = patch.object(os, "O_PATH", getattr(os, "O_PATH", 0x200000), create=True)
        flag.start()
        self.addCleanup(flag.stop)
        original_directory = history._directory

        @contextmanager
        def authored_work(parent, name, relative, *, expected=None, flags=None):
            if flags is not None:
                self.assertEqual(name, "work")
                yield self.work_descriptors[(expected.st_dev, expected.st_ino)]
            else:
                with original_directory(parent, name, relative, expected=expected) as child:
                    yield child

        descriptors = patch.object(history, "_directory", side_effect=authored_work)
        descriptors.start()
        self.addCleanup(descriptors.stop)

        def authored_recovery(case_fd, snapshot, *, allow_kernel_whiteout=False, record_work_event=None):
            entry = snapshot["game-work/work"]
            descriptor = self.work_descriptors[(entry.st_dev, entry.st_ino)]
            self.assertEqual(os.fstat(descriptor).st_mode & 0o777, 0)
            identity = {"device": entry.st_dev, "inode": entry.st_ino}
            if record_work_event:
                record_work_event("work_before_chmod", identity)
            os.fchmod(descriptor, 0o700)
            if record_work_event:
                record_work_event("chmod_applied", {"applied": True})
                record_work_event("work_after_chmod", identity)
            return os.fstat(descriptor), len(os.listdir(descriptor))

        recovery = patch.object(cleanup, "_reopen_work", side_effect=authored_recovery)
        recovery.start()
        self.addCleanup(recovery.stop)

    def write(self, file, value):
        raw = json.dumps(value).encode("ascii")
        if file.exists():
            file.chmod(0o600)
        file.write_bytes(raw)
        file.chmod(0o600 if file.name == "copy-manifest.json" else 0o400)
        return hashlib.sha256(raw).hexdigest()

    def save_witness(self):
        self.write(self.witness, {"m10": history.M10, "cases": self.rows})

    def pin(self, path):
        st = path.lstat()
        return [st.st_dev, st.st_ino]

    def podman(self, *args, timeout):
        self.assertGreater(timeout, 0)
        if args[:2] == ("container", "exists"):
            return SimpleNamespace(returncode=self.exists, stdout="")
        if args[0] == "ps":
            return SimpleNamespace(returncode=0, stdout=self.image_containers if args[-1].startswith("ancestor=")
                                   else self.labelled)
        self.assertEqual(args[0], "events")
        end = args[args.index("--until") + 1]
        life, = [item for item in self.lives
                 if datetime.fromtimestamp(item["query_end_epoch"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") == end]
        self.event_index += 1
        events = []
        for status, ns in zip(history.EVENTS, life["events_ns"]):
            events.append(json.dumps(dict(Type="container", Status=status, timeNano=ns, Image=life["image"],
                                          ID=life["container_id"], Name=life["container_name"],
                                          Attributes={history.guard.LABEL: life["label_token"]})))
        if self.invalid_event == "order" or self.invalid_event == "after_preflight" and self.event_index > 2:
            events.reverse()
        elif self.invalid_event == "extra":
            events += events
        elif self.invalid_event == "remove":
            events.pop()
        elif self.invalid_event in ("image", "id", "token"):
            row = json.loads(events[2])
            if self.invalid_event == "token":
                row["Attributes"][history.guard.LABEL] = "0" * 32
            else:
                row["Image" if self.invalid_event == "image" else "ID"] = "0" * 64
            events[2] = json.dumps(row)
        return SimpleNamespace(returncode=0, stdout="\n".join(events))

    def run_pair(self, **kw):
        history.cleanup_pair(self.root, self.paths, str(self.witness), self.state, podman=self.podman, **kw)

    def rejected(self):
        with self.assertRaises((history.Blocked, cleanup.CleanupFailure)):
            self.run_pair(execute=True)
        self.assertTrue(all(path.is_dir() for path in self.paths))
        self.assertFalse((self.state_root / history.REPORT).exists())

    def cli(self, *, execute=False, continuation=False, leftovers=False):
        actual = self.paths
        args = ["--m4-case", str(actual[0]), "--m7-case", str(actual[1]), "--witness", str(self.witness),
                "--sha", "f" * 40, "--reviewed-tree", "1" * 40]
        if execute:
            args.append("--execute")
        if continuation:
            args.append("--continue-m4")
        if leftovers:
            args.append("--resume-leftovers")

        @contextmanager
        def lock(_deck, opts):
            self.assertTrue(str(opts.lock).endswith("/Games/Arcanum-dev/state/heavy.lock"))
            yield self.state

        with patch.object(history, "bound_checkout") as bound, patch.object(history, "locked_state", lock), \
                patch.object(history.fixture, "DECK_TEST_ROOT", self.root), \
                patch.object(history.fixture, "private_parent") as root, \
                patch.object(history.guard, "require_rootless") as rootless, \
                patch.object(history.guard, "run_podman", side_effect=self.podman), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = history.main(args)
        bound.assert_called_once_with("f" * 40, "1" * 40)
        root.assert_called_once_with(self.root)
        rootless.assert_called_once_with(timeout=5)
        text = out.getvalue()
        self.assertNotIn(str(actual[0]), text)
        self.assertNotIn("authored-0", text)
        self.assertNotIn("1" * 64, text)
        self.assertNotIn("1" * 32, text)
        return code, json.loads(text)

    def stage_continuation(self, *, alter=None, correct_chronology=True, mock_whiteout=True):
        m4 = self.paths[0]
        work = m4 / "game-work/work"
        work_pin = tuple(self.pin(work))
        descriptor = self.work_descriptors[work_pin]
        os.fchmod(descriptor, 0o700)
        leaf = work / "#a"
        leaf.write_bytes(b"synthetic stand-in, not a device")
        # Child creation changes work mtime, unlike chmod. Put the authored
        # fixture's work mtime back in its original container window.
        born = self.birth[work_pin]
        os.utime(work, ns=(born, born))
        original_lstat = cleanup._lstat
        leaf_inode = leaf.lstat().st_ino

        def whiteout_lstat(fd, name, relative):
            info = original_lstat(fd, name, relative)
            if info.st_ino != leaf_inode:
                return info
            values = {key: getattr(info, key) for key in dir(info) if key.startswith("st_")}
            return SimpleNamespace(**(values | {"st_mode": stat.S_IFCHR, "st_rdev": os.makedev(0, 0)}))

        if mock_whiteout:
            whiteout = patch.object(cleanup, "_lstat", side_effect=whiteout_lstat)
            whiteout.start()
            self.addCleanup(whiteout.stop)
        created = self.lives[0]["events_ns"][0]
        self.birth[tuple(self.pin(m4))] = created - history.NS
        self.birth[tuple(self.pin(m4 / "game-upper"))] = created - 446165490

        report = self.state_root / history.REPORT
        fd = os.open(report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            self.birth[tuple(self.pin(report))] = report.lstat().st_ctime_ns
            if correct_chronology:
                time.sleep(0.002)
                os.fchmod(descriptor, 0o700)
                time.sleep(0.002)
            rows = [{"record": "historical_cleanup_selected", "count": 2},
                    {"record": "historical_case_cleanup", "attempt": "M4", "removed": False,
                     "errno": 22, "scope": "game-work", "visible_entries": 635, "visible_depth": 8,
                     "space_entries": 3, "space_current": 2, "space_install_exact": 1,
                     "work_entries": None, "upper_to_create_ns": 446165490}]
            if alter:
                alter(rows)
            for row in rows:
                history.record(fd, row)
        finally:
            os.close(fd)
        return report, leaf

    def test_continuation_rejects_generic_old_scope_without_exact_stop_row(self):
        stop, whiteout = self.stage_continuation(alter=lambda rows: rows[1].update(errno=5))
        code, result = self.legacy_continuation_execution()
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertTrue(stop.is_file() and whiteout.is_file())
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())

    def test_continuation_rejects_work_ctime_outside_old_report_window(self):
        stop, whiteout = self.stage_continuation(correct_chronology=False)
        code, result = self.legacy_continuation_execution()
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertTrue(stop.is_file() and whiteout.is_file())
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())

    def test_continuation_keeps_m7_mode_zero_guard(self):
        stop, whiteout = self.stage_continuation()
        (self.paths[1] / "game-work/work").chmod(0o700)
        code, result = self.legacy_continuation_execution()
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertTrue(stop.is_file() and whiteout.is_file())
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())

    def test_continuation_preflight_requires_exact_one_whiteout(self):
        stop, whiteout = self.stage_continuation()
        code, result = self.cli(continuation=True)
        self.assertEqual((code, result["ok"], result["removed_all"]), (0, True, False))
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())
        self.assertTrue(stop.is_file() and whiteout.is_file())
        (whiteout.parent / "#b").write_bytes(b"synthetic extra")
        code, result = self.legacy_continuation_execution()
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())

    def test_continuation_success_preserves_old_stop_and_only_repairs_m7(self):
        stop, whiteout = self.stage_continuation()
        initial = stop.read_bytes()
        before = stop.lstat()
        code, result = self.legacy_continuation_execution()
        self.assertEqual((code, result["ok"], result["removed_all"]), (0, True, True))
        self.assertFalse(whiteout.exists())
        self.assertTrue(all(not path.parent.exists() for path in self.paths))
        self.assertEqual(history.claim_identity(stop.lstat()), history.claim_identity(before))
        self.assertEqual(stop.read_bytes(), initial)
        records = [json.loads(row) for row in (self.state_root / history.CONTINUATION_REPORT).read_text().splitlines()]
        self.assertEqual(len(records[0]["accepted_substitute_evidence"]), 6)
        self.assertTrue(all(records[0]["accepted_substitute_evidence"].values()))
        self.assertEqual([(r["attempt"], r["event"]) for r in records if r["record"] == "historical_work_event"],
                         [("M7", "work_before_chmod"), ("M7", "chmod_applied"), ("M7", "work_after_chmod")])
        self.assertEqual(self.legacy_continuation_execution()[0], 1)

    def legacy_continuation_execution(self):
        cases = []
        try:
            self.run_pair(execute=True, outcomes=cases, continuation=True)
        except (history.Blocked, history.guard.Blocked, cleanup.CleanupFailure, OSError, ValueError):
            return 1, {"ok": False, "removed_all": False, "cases": cases}
        return 0, {"ok": True, "removed_all": True, "cases": cases}

    def legacy_execution(self):
        # The superseded #118 algorithm remains an authored internal test
        # fixture, not a mutable mode of the combined M11 entry point.
        cases = []
        try:
            self.run_pair(execute=True, outcomes=cases)
        except (history.Blocked, history.guard.Blocked, cleanup.CleanupFailure, OSError, ValueError):
            return 1, {"ok": False, "mode": "execute", "removed_all": False, "cases": cases}
        return 0, {"ok": True, "mode": "execute", "removed_all": True, "cases": cases}

    def test_cli_execute_without_continuation_has_no_side_effects(self):
        args = ["--m4-case", str(self.paths[0]), "--m7-case", str(self.paths[1]),
                "--witness", str(self.witness), "--sha", "f" * 40, "--reviewed-tree", "1" * 40, "--execute"]
        before = [history.claim_identity(path.lstat()) for path in self.paths]
        with contextlib.ExitStack() as stack:
            forbidden = [stack.enter_context(patch.object(owner, method)) for owner, method in (
                (history, "explicit_paths"), (history, "bound_checkout"), (history.deck, "alignment_home"),
                (history, "locked_state"), (history.guard, "require_rootless"),
                (history.fixture, "private_parent"), (history, "cleanup_pair"))]
            text = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(history.main(args), 1)
        for method in forbidden:
            method.assert_not_called()
        self.assertEqual(json.loads(text.getvalue()), {
            "ok": False, "mode": "execute", "removed_all": False, "cases": [],
            "errno": errno.EINVAL, "reason": "explicit_continuation_required"})
        self.assertEqual([history.claim_identity(path.lstat()) for path in self.paths], before)
        self.assertFalse((self.state_root / history.REPORT).exists())
        self.assertFalse((self.state_root / history.CONTINUATION_REPORT).exists())

    def stage_residual(self, *, ledger=True, extra_m7=True):
        # The old work leaf is removed below. A fake stat keyed to its
        # inode would misclassify unrelated entries if the inode is reused.
        self.stage_continuation(mock_whiteout=False)
        m4, m7 = self.paths
        shutil.rmtree(m4 / "game-upper")
        shutil.rmtree(m4 / "game-work")
        byte_plan = b"authored scenario plan"
        for attempt, path, life in zip(history.SOURCES, self.paths, self.lives):
            scenario = path / "scenario.txt"
            scenario.write_bytes(byte_plan)
            before_create = life["events_ns"][0] - 1
            os.utime(scenario, ns=(before_create, before_create))
            if ledger:
                marker = self.state_root / history.SCENARIO_LEDGERS[attempt]
                marker.write_text(f"{history.SOURCES[attempt]} {hashlib.sha256(byte_plan).hexdigest()}\n")
                marker.chmod(0o600)
                tick = life["events_ns"][2]
                os.utime(marker, ns=(tick, tick))
        if extra_m7:
            (m7 / "engine.private.log").write_text("authored private log, never open")
        source = self.original / "modules/Authored"
        source.mkdir(parents=True)
        for directory in (source, source.parent, m4 / "modules/Authored", m4 / "modules"):
            directory.chmod(0o500)
            self.addCleanup(lambda d=directory: d.chmod(0o700) if d.exists() else None)
        stop = self.state_root / history.CONTINUATION_REPORT
        stop.write_bytes(b"synthetic immutable old M11 bytes")
        stop.chmod(0o600)
        # Exact byte validation is separately exercised by read_m11_stop.
        sealed = patch.object(history, "read_m11_stop", return_value=history.claim_identity(stop.lstat()))
        sealed.start()
        self.addCleanup(sealed.stop)
        members = patch.object(history, "M4_MANIFEST_MEMBERS", 6)
        members.start()
        self.addCleanup(members.stop)
        return stop

    def test_m11_immutable_stop_requires_both_exact_original_rows(self):
        stop = self.state_root / history.CONTINUATION_REPORT
        selected = {"record": "historical_cleanup_selected", "count": 2, "accepted_substitute_evidence": {
            "exact_118_stopped_refusal": True, "generation_and_case_identity_unchanged": True,
            "m7_work_still_mode_0000": True, "owned_mode_0700_work_and_only_approved_whiteout": True,
            "work_birth_in_create_init_window": True, "work_ctime_after_preflight_before_stop": True,
        }}
        failed = {"attempt": "M4", "errno": 13, "record": "historical_case_cleanup", "removed": False,
                  "scope": "modules", "space_current": 2, "space_entries": 3, "space_install_exact": 1,
                  "upper_to_create_ns": 446165490, "visible_depth": 8, "visible_entries": 635, "work_entries": None}
        canonical = "".join(json.dumps(row, sort_keys=True) + "\n" for row in (selected, failed)).encode("ascii")
        stop.write_bytes(canonical)
        stop.chmod(0o600)
        self.assertEqual(history.read_m11_stop(self.state), history.claim_identity(stop.lstat()))
        stop.write_bytes(canonical + b"{}\n")
        with self.assertRaises(history.Blocked):
            history.read_m11_stop(self.state)
        stop.write_bytes(canonical.replace(b'"errno": 13', b'"errno": 22'))
        with self.assertRaises(history.Blocked):
            history.read_m11_stop(self.state)

    def test_leftovers_readonly_holds_m7_and_only_checks_original_m4(self):
        original_lstat = cleanup._lstat
        self.stage_residual()
        self.assertIs(cleanup._lstat, original_lstat)
        with patch.object(history, "verify_deferred_m7") as cannot_check:
            code, result = self.cli(leftovers=True)
        cannot_check.assert_not_called()
        self.assertEqual((code, result["ok"], result["removed_all"]), (0, True, False))
        self.assertEqual(self.event_index, 1)
        self.assertTrue(all(path.is_dir() for path in self.paths))
        self.assertFalse((self.state_root / history.LEFTOVERS_REPORT).exists())

    def test_leftovers_rejects_malformed_or_corrupt_present_original_plan_ledger(self):
        self.stage_residual()
        ledger = self.state_root / history.SCENARIO_LEDGERS["M4"]
        original_tick = ledger.lstat().st_mtime_ns
        ledger.write_text(f"{history.SOURCES['M4']} {'0' * 64}\n")
        os.utime(ledger, ns=(original_tick, original_tick))
        code, result = self.cli(execute=True, leftovers=True)
        self.assertEqual((code, result["ok"]), (1, False))
        self.assertFalse((self.state_root / history.LEFTOVERS_REPORT).exists())

    def test_leftovers_absent_original_ledger_uses_only_bound_time(self):
        self.stage_residual(ledger=False)
        raw_open = os.open

        def no_scenario_payload(path, *args, **kwargs):
            self.assertNotEqual(path, "scenario.txt")
            return raw_open(path, *args, **kwargs)

        with patch.object(os, "open", side_effect=no_scenario_payload):
            self.assertEqual(self.cli(leftovers=True)[0], 0)
        scenario = self.paths[0] / "scenario.txt"
        late = self.lives[0]["events_ns"][0] + history.NS
        os.utime(scenario, ns=(late, late))
        self.assertEqual(self.cli(leftovers=True)[0], 1)

    def test_staged_log_denies_invalid_metadata_before_open(self):
        case = self.paths[1]
        log = case / "engine.private.log"
        log.touch(mode=0o600)
        phase = self.lives[1]["events_ns"]
        lifecycle = phase[0], phase[4]
        fd = os.open(case, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        owner = os.fstat(fd)
        expired = phase[4] + history.NS + 1
        future = (expired, expired)
        good = (phase[0], phase[0])
        alternate = case / "another"
        for variant in ("mode", "linked", "large", "late_mtime", "symlink", "not_same_device", "not_owner"):
            with self.subTest(variant=variant):
                if log.is_symlink():
                    log.unlink()
                if alternate.exists():
                    alternate.unlink()
                log.touch(mode=0o600)
                log.chmod(0o600)
                with log.open("wb") as stream:
                    stream.truncate(cleanup._ENGINE_LOG_LIMIT + 1 if variant == "large" else 0)
                os.utime(log, ns=future if variant == "late_mtime" else good)
                if variant == "mode":
                    log.chmod(0o644)
                if variant == "linked":
                    os.link(log, alternate)
                if variant == "symlink":
                    log.unlink()
                    log.symlink_to(case / "modules")
                if variant in ("not_same_device", "not_owner"):
                    facts = SimpleNamespace(st_dev=owner.st_dev + (variant == "not_same_device"),
                                            st_uid=owner.st_uid + (variant == "not_owner"))
                else:
                    facts = owner
                with patch.object(os, "open") as opened, self.assertRaises(cleanup.CleanupFailure):
                    cleanup.validate_staged_engine_log(fd, facts, lifecycle)
                opened.assert_not_called()

    def test_staged_log_birth_must_exist_and_be_inside_exact_case_window(self):
        case = self.paths[1]
        log = case / "engine.private.log"
        log.touch(mode=0o600)
        phase = self.lives[1]["events_ns"]
        lifecycle = phase[0], phase[4]
        real_open = os.open
        fd = real_open(case, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        owner = os.fstat(fd)

        def metadata_only(name, flags, **kwargs):
            self.assertEqual((name, flags, kwargs), ("engine.private.log", os.O_PATH | os.O_NOFOLLOW, {"dir_fd": fd}))
            return real_open(name, getattr(os, "O_EVTONLY", os.O_PATH) | os.O_NOFOLLOW, **kwargs)

        for birth in (phase[0] - 3_000_000, phase[0] + 1, cleanup.CleanupFailure(1, ".")):
            with self.subTest(birth=birth), patch.object(os, "open", side_effect=metadata_only):
                with self.assertRaises(cleanup.CleanupFailure):
                    cleanup.validate_staged_engine_log(fd, owner, lifecycle, birth=Mock(side_effect=[phase[0] - 2_000_000, birth]))

    def test_m7_extra_is_deferred_and_refused_after_clean_m4_without_opening_log(self):
        self.exercise_m7_staged_log(admitted=False)

    def test_m7_staged_log_is_removed_with_private_plan_after_clean_m4(self):
        self.exercise_m7_staged_log(admitted=True)

    def exercise_m7_staged_log(self, *, admitted):
        stop = self.stage_residual()
        m4, m7 = self.paths
        original = stop.read_bytes()
        before_work = history.claim_identity((m7 / "game-work/work").lstat())
        staged_log = m7 / "engine.private.log"
        staged_log.chmod(0o600)
        stamp = self.lives[1]["events_ns"][0] - 1
        self.birth[tuple(self.pin(staged_log))] = stamp
        os.utime(staged_log, ns=(stamp, stamp))
        if not admitted:
            (m7 / "unapproved-sibling").touch()
        else:
            for directory in (m7 / "modules/Authored", m7 / "modules"):
                directory.chmod(0o500)
            self.rows[0]["visible_entries"] = self.rows[1]["visible_entries"] = 17
            self.save_witness()
        m7_before = history.claim_identity(m7.lstat())
        raw_open = os.open

        log_opens = []
        def no_log(path, flags, *args, **kwargs):
            if path == "engine.private.log":
                self.assertTrue(admitted)
                self.assertEqual(flags, os.O_PATH | os.O_NOFOLLOW)
                log_opens.append(flags)
                # O_EVTONLY models a metadata-only descriptor on Mac.
                flags = getattr(os, "O_EVTONLY", os.O_PATH) | os.O_NOFOLLOW
            return raw_open(path, flags, *args, **kwargs)

        def authored_repair(parent, name, relative, entry, source, recorder):
            self.assertTrue(source())
            with history._directory(parent, name, relative, expected=entry) as opened:
                pinned = os.fstat(opened)
                self.assertEqual(pinned.st_mode & 0o777, 0o500)
                metadata = {"device": pinned.st_dev, "inode": pinned.st_ino, "class": "fixture_copy_0500"}
                recorder("directory_before_chmod", {**metadata, "mode": 0o500})
                os.fchmod(opened, 0o700)
                recorder("directory_chmod_applied", {"class": "fixture_copy_0500", "applied": True})
                recorder("directory_after_chmod", {**metadata, "mode": 0o700})
                return os.fstat(opened)

        with patch.object(os, "open", side_effect=no_log), \
                patch.object(cleanup, "statx_birth_ns", side_effect=history.statx_birth_ns), \
                patch.object(history, "SURVEY_COUNTS", (17, 6, 1, 1) if admitted else (15, 6, 1, 1)), \
                patch.object(cleanup, "_repair_fixture_directory", side_effect=authored_repair) as repair, \
                patch.object(cleanup, "_reopen_work", wraps=cleanup._reopen_work) as work_repair:
            code, result = self.cli(execute=True, leftovers=True)
        self.assertFalse(m4.exists())
        self.assertEqual(stop.read_bytes(), original)
        self.assertEqual(result["cases"][0]["visible_entries"], history.M4_MANIFEST_MEMBERS + 2)
        sealed = (self.state_root / history.LEFTOVERS_REPORT).read_text().splitlines()
        self.assertEqual(json.loads(sealed[-1]), result["cases"][1])
        self.assertEqual(self.cli(execute=True, leftovers=True)[0], 1)
        if admitted:
            self.assertEqual((code, result["ok"], result["removed_all"]), (0, True, True))
            self.assertEqual(result["cases"][1]["visible_entries"], 17)
            self.assertFalse(m7.exists())
            self.assertEqual((len(log_opens), work_repair.call_count, repair.call_count), (2, 1, 4))
            entries = [json.loads(row) for row in sealed]
            log, = [row for row in entries if row.get("event") == "engine_log_validated"]
            self.assertEqual(log, {"record": "historical_permission_event", "attempt": "M7",
                                   "event": "engine_log_validated", "class": "engine_private_log",
                                   "size": len(b"authored private log, never open")})
            self.assertLess(entries.index(log), next(i for i, row in enumerate(entries)
                                                    if row["record"] == "historical_work_event"))
            self.assertNotIn("engine_private_log", json.dumps(result))
            return
        self.assertEqual((code, result["ok"], result["removed_all"]), (1, False, False))
        self.assertEqual([(row["attempt"], row["removed"]) for row in result["cases"]],
                         [("M4", True), ("M7", False)])
        self.assertEqual(result["cases"][1]["scope"], "unapproved_case_entry")
        self.assertIsNone(result["cases"][1]["visible_entries"])
        for field in ("visible_depth", "space_entries", "space_current", "space_install_exact"):
            self.assertNotIn(field, result["cases"][1])
        self.assertEqual(repair.call_count, 2)
        work_repair.assert_not_called()
        self.assertFalse(m4.exists())
        self.assertEqual(history.claim_identity(m7.lstat()), m7_before)
        self.assertEqual(history.claim_identity((m7 / "game-work/work").lstat()), before_work)
        self.assertEqual(self.event_index, 2)  # No M7 journal query after refusing the entry.

    def test_leftovers_refuses_added_m4_member_before_reservation(self):
        self.stage_residual()
        (self.paths[0] / "unexpected").write_text("authored extra")
        self.assertEqual(self.cli(execute=True, leftovers=True)[0], 1)
        self.assertFalse((self.state_root / history.LEFTOVERS_REPORT).exists())

    def test_cli_default_preflight_and_legacy_internal_execution(self):
        code, result = self.cli()
        self.assertEqual((code, result["ok"], result["mode"], result["removed_all"], result["cases"]),
                         (0, True, "preflight", False, []))
        self.assertTrue(all(path.is_dir() for path in self.paths))
        self.assertFalse((self.state_root / history.REPORT).exists())
        code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["mode"], result["removed_all"]), (0, True, "execute", True))
        self.assertTrue(all(not path.parent.exists() for path in self.paths))
        self.assertEqual([(case["attempt"], case["space_install_exact"], case["space_current"])
                          for case in result["cases"]], [("M4", 0, 1), ("M7", 0, 1)])
        self.assertEqual(self.event_index, 6)

    def test_legacy_internal_refusal_and_journal_recheck_after_prevalidation(self):
        self.exists = 0
        code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["cases"]), (1, False, []))
        self.assertFalse((self.state_root / history.REPORT).exists())
        self.exists = 1
        self.event_index = 0
        self.invalid_event = "after_preflight"
        code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["removed_all"]), (1, False, False))
        self.assertEqual([(case["attempt"], case["removed"]) for case in result["cases"]], [("M4", False)])
        self.assertTrue(all(path.is_dir() for path in self.paths))
        self.assertTrue((self.state_root / history.REPORT).exists())

    def test_clean_m4_then_m7_keep_all_receipts(self):
        self.run_pair(execute=False)
        self.assertTrue(all(path.is_dir() for path in self.paths))
        self.assertFalse((self.state_root / history.REPORT).exists())
        self.run_pair(execute=True)
        self.assertTrue(all(not path.parent.exists() for path in self.paths))
        self.assertTrue(all(path.is_file() for path in (*self.records, self.witness)))
        report = [json.loads(line) for line in (self.state_root / history.REPORT).read_text().splitlines()]
        self.assertEqual([(r["attempt"], r["removed"], r["space_entries"]) for r in report[1:]],
                         [("M4", True, 1), ("M7", True, 1)])

    def test_space_rule_split_cannot_be_substituted_in_witness(self):
        self.rows[1]["current_space_files"] = 0
        self.save_witness()
        self.rejected()

    def test_strict_name_added_at_last_absence_refused_before_repair_or_unlink(self):
        m4, m7 = self.paths
        injected = m4 / "unwitnessed.txt"
        before_m7 = history.claim_identity(m7.lstat())
        podman = self.podman

        def inject(*args, **kwargs):
            result = podman(*args, **kwargs)
            if args[0] == "ps" and args[-1].endswith(self.lives[0]["label_token"]) and self.event_index >= 3:
                injected.write_text("authored unexpected entry")
            return result

        with patch.object(self, "podman", side_effect=inject), \
                patch.object(cleanup, "_reopen_work") as heal, patch.object(cleanup, "_remove") as remove:
            code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["removed_all"]), (1, False, False))
        self.assertEqual([(case["attempt"], case["errno"]) for case in result["cases"]], [("M4", errno.ESTALE)])
        heal.assert_not_called()
        remove.assert_not_called()
        self.assertTrue(injected.is_file())
        self.assertEqual((m4 / "game-work/work").lstat().st_mode & 0o777, 0)
        self.assertEqual(history.claim_identity(m7.lstat()), before_m7)

    def test_active_container_label_and_sdk_container_refused(self):
        self.exists = 0
        self.rejected()
        self.exists = 1
        self.event_index = 0
        self.labelled = "still exists"
        self.rejected()
        self.labelled = ""
        self.image_containers = "occupying sdk"
        self.rejected()

    def test_case_identity_mismatch_and_extra_file_prevalidated_for_both(self):
        self.rows[1]["case_identity"][1] += 1
        self.save_witness()
        self.rejected()
        self.rows[1]["case_identity"] = self.pin(self.paths[1])
        self.save_witness()
        self.event_index = 0
        (self.paths[1] / "extra").write_text("extra")
        self.rejected()

    def test_new_same_size_manifest_leaf_and_invalid_journal_order_refused(self):
        path = self.paths[1] / "modules/Authored/canary"
        renamed = path.with_name("same")
        path.rename(renamed)
        self.rejected()
        renamed.rename(path)
        self.invalid_event = "order"
        self.rejected()

    def test_events_require_one_complete_exact_identity_group(self):
        for fault in ("extra", "remove", "image", "id", "token"):
            with self.subTest(fault=fault):
                self.event_index = 0
                self.invalid_event = fault
                self.rejected()

    def test_upper_late_or_more_than_thirty_seconds_and_work_outside_window(self):
        path = self.paths[0]
        upper, work = tuple(self.pin(path / "game-upper")), tuple(self.pin(path / "game-work/work"))
        case = tuple(self.pin(path))
        created, initialized = self.lives[0]["events_ns"][:2]
        for stamp in (created + 1_000_000, created - 31 * history.NS):
            self.birth[case] = min(self.birth[case], stamp)
            self.birth[upper] = stamp
            self.rejected()
        self.birth[upper] = created - 1_000_000
        for stamp in (created - 1_000_000, initialized + 1_000_000):
            self.birth[work] = stamp
            self.rejected()

    def test_work_not_still_mode_zero_refused_before_any_mutation(self):
        work = self.paths[1] / "game-work/work"
        work.chmod(0o700)
        self.rejected()
        self.assertEqual((self.paths[0] / "game-work/work").lstat().st_mode & 0o777, 0)
        self.assertEqual(work.lstat().st_mode & 0o777, 0o700)

    def test_missing_birth_time_and_late_visible_mtime_refused(self):
        with patch.object(history, "statx_birth_ns", side_effect=history.TimingFailure(0)):
            self.rejected()
        died = self.lives[0]["events_ns"][4]
        stamp = died + history.NS + 1_000_000
        os.utime(self.paths[0] / "modules/Authored/canary", ns=(stamp, stamp))
        self.rejected()

    def test_statx_exact_inode_and_btime_mask_no_fallback(self):
        target = self.paths[0].lstat()

        class FakeStatx:
            missing = False
            foreign = False

            def __call__(caller, fd, path, flags, mask, pointer):
                self.assertEqual((fd, path, flags), (17, b"", 0x1100))
                row = ctypes.cast(pointer, ctypes.POINTER(cleanup._Statx)).contents
                row.mask = mask & ~0x800 if caller.missing else mask
                row.ino = target.st_ino + int(caller.foreign)
                row.uid, row.mode = target.st_uid, target.st_mode
                row.dev_major, row.dev_minor = os.major(target.st_dev), os.minor(target.st_dev)
                row.btime.seconds, row.btime.nano = 77, 123
                return 0

        fn = FakeStatx()
        with patch.object(history.sys, "platform", "linux"), patch.object(
                cleanup.ctypes, "CDLL", return_value=SimpleNamespace(statx=fn)):
            self.assertEqual(REAL_STATX(17, target), 77 * history.NS + 123)
            fn.missing = True
            with self.assertRaises(cleanup.CleanupFailure):
                REAL_STATX(17, target)
            fn.missing, fn.foreign = False, True
            with self.assertRaises(cleanup.CleanupFailure):
                REAL_STATX(17, target)

    def test_mode_zero_work_inode_mtime_is_visible_and_checked(self):
        work = self.paths[0] / "game-work/work"
        died = self.lives[0]["events_ns"][4]
        stamp = died + 2 * history.NS
        os.utime(work, ns=(stamp, stamp))
        self.rejected()
        self.assertEqual(work.lstat().st_mode & 0o777, 0)

    def test_backup_epoch_outside_start_to_died_refused(self):
        for delta in (-10, 10):
            with self.subTest(delta=delta):
                file = self.records[2]
                source = json.loads(file.read_text())
                valid = self.lives[1]["events_ns"][2] // history.NS
                text = json.dumps(source).replace(f"before-00000001-{valid}-1", f"before-00000001-{valid + delta}-1")
                self.rows[1]["private_manifest_sha256"] = self.write(file, json.loads(text))
                self.save_witness()
                self.event_index = 0
                self.rejected()
                self.write(file, source)
    def test_immutable_receipts_or_path_mismatch_refused(self):
        self.rows[0]["private_manifest_sha256"] = "0" * 64
        self.save_witness()
        self.rejected()
        with self.assertRaises(history.Blocked):
            history.explicit_paths(self.root, (str(self.paths[0]), str(self.paths[0])))

    def test_same_inode_same_size_file_changed_during_work_repair_is_not_removed(self):
        m4, m7 = self.paths
        leaf = m4 / "modules/Authored/canary"
        original, m7_before = leaf.lstat(), history.claim_identity(m7.lstat())
        heal = cleanup._reopen_work

        def change_during_heal(fd, snapshot):
            result = heal(fd, snapshot)
            after_ns = original.st_mtime_ns + history.NS
            os.utime(leaf, ns=(original.st_atime_ns, after_ns))
            return result

        with patch.object(cleanup, "_reopen_work", side_effect=change_during_heal), \
                patch.object(cleanup, "_remove") as remove:
            code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["removed_all"]), (1, False, False))
        self.assertEqual([(case["attempt"], case["errno"], case["scope"]) for case in result["cases"]],
                         [("M4", errno.ESTALE, "modules")])
        remove.assert_not_called()
        after = leaf.lstat()
        self.assertEqual((after.st_ino, after.st_size), (original.st_ino, original.st_size))
        self.assertNotEqual(after.st_mtime_ns, original.st_mtime_ns)
        self.assertEqual((m4 / "game-work/work").lstat().st_mode & 0o777, 0o700)
        self.assertEqual(history.claim_identity(m7.lstat()), m7_before)

    def test_historical_leaf_rechecked_after_space_lookup_before_unlink(self):
        leaf = self.paths[0] / "game-upper/modules/Authored/Save/Current/a space"
        original, m7_before = leaf.lstat(), history.claim_identity(self.paths[1].lstat())
        remove = cleanup._remove
        prove_space = cleanup._allowed_space

        def modify_leaf(install, module, relative, entry):
            answer = prove_space(install, module, relative, entry)
            stamp = original.st_mtime_ns + history.NS
            os.utime(leaf, ns=(original.st_atime_ns, stamp))
            return answer

        def remove_with_change(*args, **kwargs):
            with patch.object(cleanup, "_allowed_space", side_effect=modify_leaf):
                return remove(*args, **kwargs)

        with patch.object(cleanup, "_remove", side_effect=remove_with_change):
            code, result = self.legacy_execution()
        self.assertEqual((code, result["ok"], result["removed_all"]), (1, False, False))
        self.assertEqual([(case["attempt"], case["errno"], case["scope"]) for case in result["cases"]],
                         [("M4", errno.ESTALE, "game-upper")])
        self.assertTrue(leaf.is_file())
        self.assertNotEqual(leaf.lstat().st_mtime_ns, original.st_mtime_ns)
        self.assertEqual(history.claim_identity(self.paths[1].lstat()), m7_before)

    def test_m4_work_failure_after_one_scoped_mode_change_never_touches_m7(self):
        work = self.paths[0] / "game-work/work"
        work.chmod(0)
        outside = self.protected / "unrelated"
        outside.write_text("protected")
        protected_before = outside.lstat()
        m7_before = self.paths[1].lstat()

        # Mac has no O_PATH. Simulate the single authorized owned-inode mode
        # change, then fail before the live cleanup can delete any old entries.
        def work_failure(fd, snapshot):
            self.assertEqual(snapshot["game-work/work"].st_ino, work.lstat().st_ino)
            work.chmod(0o700)
            raise cleanup.CleanupFailure(errno.EIO, "game-work/work")

        with patch.object(cleanup, "_reopen_work", side_effect=work_failure):
            with self.assertRaises(cleanup.CleanupFailure):
                self.run_pair(execute=True)
        self.assertTrue(self.paths[0].is_dir())
        self.assertEqual(history.claim_identity(outside.lstat()), history.claim_identity(protected_before))
        self.assertEqual(history.claim_identity(self.paths[1].lstat()), history.claim_identity(m7_before))
        text = (self.state_root / history.REPORT).read_text()
        self.assertIn('"scope": "game-work"', text)
        self.assertNotIn("M7", text)
        self.assertNotIn(str(work), text)
        with self.assertRaises(FileExistsError):
            self.run_pair(execute=True)


if __name__ == "__main__":
    unittest.main()
