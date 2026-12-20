"""Asset-free historical driver tests; mutations stay in each authored fixture."""
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_mount_fixture_cleanup as cleanup
import s5_stationary_history as history

REAL_CREATION_NS = history.creation_ns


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
        for attempt, path in zip(history.SOURCES, self.paths):
            path.parent.mkdir(mode=0o700)
            path.mkdir(mode=0o700)
            (path / "modules/Authored").mkdir(parents=True)
            blob = b"authored only"
            (path / "modules/Authored/canary").write_bytes(blob)
            (path / "game-work/work").mkdir(parents=True)
            (path / "lower").mkdir()
            current = path / "game-upper/modules/Authored/Save/Current"
            current.mkdir(parents=True)
            (current / "a space").write_bytes(blob)
            group = len(self.rows)
            created = path.parent.stat().st_ctime_ns + group * 2 * history.NS
            begin = path.parent.stat().st_ctime_ns // history.NS - 1
            event_times = [created + step * 1_000_000 for step in range(7)]
            os.utime(path / "lower", ns=(created - 1_000_000, created - 1_000_000))
            os.utime(path / "game-work/work", ns=(created + 500_000, created + 500_000))
            life = {"version": 1, "attempt": attempt, "case": str(path),
                    "source_merge": history.SOURCES[attempt], "container_id": str(group + 1) * 64,
                    "label_token": str(group + 1) * 32, "container_name": f"authored-{group}",
                    "image": history.deck.IMAGE, "events_ns": event_times, "query_begin_epoch": begin,
                    "query_end_epoch": created // history.NS + 2, "fixture_root": str(self.original),
                    "install_root": str(self.install), "install_identity": self.pin(self.install),
                    "protected_roots": [str(self.protected)]}
            payload = {"size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            if attempt == "M4":
                manifest = {"case": str(path), "source_merge": history.SOURCES[attempt], "entries": [
                    {"kind": "directory", "path": "modules/Authored"},
                    {"kind": "file", "path": "modules/Authored/canary", **payload}]}
            else:
                manifest = {"m7": history.SOURCES[attempt], "started": created // history.NS,
                            "finished": created // history.NS, "directories": ["Authored"],
                            "files": [{"path": "Authored/canary", **payload}]}
            private = self.state_root / f"private-{group}"
            receipt = self.state_root / f"lifecycle-{group}"
            private_sha = self.write(private, manifest)
            lifecycle_sha = self.write(receipt, life)
            self.records.extend((private, receipt))
            self.lives.append(life)
            row = {"attempt": attempt, "case": str(path), "generation_identity": self.pin(path.parent),
                   "case_identity": self.pin(path), "visible_entries": 12, "visible_depth": 6,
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
        # The authored timestamps represent the expected birth times only in
        # this fixture. The installed driver never substitutes mtime.
        stamps = patch.object(history, "creation_ns", side_effect=lambda stat: stat.st_mtime_ns)
        stamps.start()
        self.addCleanup(stamps.stop)

    def write(self, file, value):
        raw = json.dumps(value).encode("ascii")
        if file.exists():
            file.chmod(0o600)
        file.write_bytes(raw)
        file.chmod(0o400)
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
        life = self.lives[self.event_index % 2]
        self.event_index += 1
        events = []
        for status, ns in zip(history.EVENTS, life["events_ns"]):
            events.append(json.dumps(dict(Type="container", Status=status, timeNano=ns, Image=life["image"],
                                          ID=life["container_id"], Name=life["container_name"],
                                          Attributes={history.guard.LABEL: life["label_token"]})))
        if self.invalid_event == "order":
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

    def test_missing_lower_work_out_of_window_and_old_lower_are_refused(self):
        path = self.paths[0]
        lower, work = path / "lower", path / "game-work/work"
        created, initialized = self.lives[0]["events_ns"][:2]
        lower.rmdir()
        self.rejected()
        lower.mkdir()
        os.utime(lower, ns=(created - history.NS, created - history.NS))
        for stamp in (created - 1_000_000, initialized + 1_000_000):
            os.utime(work, ns=(stamp, stamp))
            self.rejected()
        os.utime(work, ns=(created + 500_000, created + 500_000))
        os.utime(lower, ns=(created - 4 * history.NS, created - 4 * history.NS))
        self.rejected()

    def test_birth_time_unavailable_does_not_substitute_mtime(self):
        with self.assertRaises(history.Blocked):
            REAL_CREATION_NS(SimpleNamespace(st_mtime_ns=1, st_ctime_ns=2))
        self.assertEqual(REAL_CREATION_NS(SimpleNamespace(st_birthtime_ns=7)), 7)

    def test_immutable_receipts_or_path_mismatch_refused(self):
        self.rows[0]["private_manifest_sha256"] = "0" * 64
        self.save_witness()
        self.rejected()
        with self.assertRaises(history.Blocked):
            history.explicit_paths(self.root, (str(self.paths[0]), str(self.paths[0])))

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
