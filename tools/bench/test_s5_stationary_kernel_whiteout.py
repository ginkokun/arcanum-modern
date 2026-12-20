"""Asset-free tests of the exact opt-in kernel work whiteout rule."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_mount_fixture_cleanup as cleanup
import s5_stationary_cleanup_diagnostics as diag


class KernelWhiteout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.root = home / "fixture-root"
        self.root.mkdir()
        self.generation = self.root / "S5-mount-fixture-authored"
        self.generation.mkdir(mode=0o700)
        self.case = self.generation / "positive"
        self.case.mkdir(mode=0o700)
        self.work = self.case / "game-work/work"
        self.work.mkdir(mode=0o700, parents=True)
        self.receipt = cleanup.RemovalReceipt("a" * 64, "b" * 32, True, True,
                                               *cleanup.capture_fixture_identity(self.root,
                                                                                 self.generation, self.case))
        self.raw_lstat = cleanup._lstat
        self.raw_open = os.open
        self.pretend = {}

    def add(self, name="#1a", parent=None, *, fake=True, **overrides):
        leaf = (self.work if parent is None else parent) / name
        leaf.write_bytes(b"synthetic stand-in, not a device")
        if fake:
            self.pretend[leaf.lstat().st_ino] = dict(
                st_mode=stat.S_IFCHR, st_rdev=os.makedev(0, 0), **overrides)
        return leaf

    def fake_lstat(self, parent, name, relative):
        entry = self.raw_lstat(parent, name, relative)
        if entry.st_ino not in self.pretend:
            return entry
        values = {key: getattr(entry, key) for key in dir(entry) if key.startswith("st_")}
        values.update(self.pretend[entry.st_ino])
        return SimpleNamespace(**values)

    @contextmanager
    def standins(self):
        def do_not_open_leaf(name, flags, *args, **kwargs):
            self.assertFalse(str(name).startswith("#"))
            return self.raw_open(name, flags, *args, **kwargs)

        with patch.object(cleanup, "_lstat", side_effect=self.fake_lstat), \
                patch.object(os, "open", side_effect=do_not_open_leaf):
            yield

    def remove_case(self, *, allow=True):
        return cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt,
                                             allow_kernel_whiteout=allow)

    def rejected(self):
        with patch.object(os, "unlink") as unlink, patch.object(os, "chmod") as chmod:
            with self.assertRaises(cleanup.CleanupFailure):
                self.remove_case()
        unlink.assert_not_called()
        chmod.assert_not_called()
        self.assertTrue(self.work.is_dir())

    def visible_snapshot(self):
        fd = os.open(self.case, os.O_RDONLY | os.O_DIRECTORY)
        try:
            found = cleanup._survey(fd, self.case.stat().st_dev, os.getuid(),
                                    special_hidden=False, allow_kernel_whiteout=True)
            return cleanup.survey_signature(found)
        finally:
            os.close(fd)

    @contextmanager
    def authored_repair(self, *, post_stat_failure=False):
        # Exercise the actual _reopen_work code on a normal directory even
        # on hosts without Linux O_PATH/ProcFS. Never create a device.
        fd = os.open(self.work, os.O_RDONLY | os.O_DIRECTORY)
        os.chmod(self.work, 0)
        operations = []
        raw_dir, raw_call = cleanup._directory, cleanup._call
        special = "game-work/work"
        proc_fd = f"/proc/self/fd/{fd}"

        @contextmanager
        def directory(parent, name, relative, *, expected=None, flags=None):
            if relative == special and flags is not None:
                self.assertEqual(os.fstat(fd).st_ino, expected.st_ino)
                yield fd
            else:
                with raw_dir(parent, name, relative, expected=expected, flags=flags) as opened:
                    yield opened

        def call(relative, function, *args, **kwargs):
            if function is os.stat and args == (proc_fd,):
                return os.fstat(fd)
            if function is os.chmod and args == (proc_fd, 0o700):
                operations.append(("chmod", 0o700))
                os.fchmod(fd, 0o700)
                return None
            if (post_stat_failure and any(key == "chmod" for key, _ in operations) and function is os.fstat
                    and args == (fd,) and relative == special):
                raise cleanup.CleanupFailure(errno.EIO, special)
            return raw_call(relative, function, *args, **kwargs)

        try:
            with patch.object(os, "O_PATH", 0x200000, create=True), \
                    patch.object(cleanup, "_directory", side_effect=directory), \
                    patch.object(cleanup, "_call", side_effect=call):
                yield operations
        finally:
            os.close(fd)
            if self.work.is_dir() and stat.S_IMODE(self.work.lstat().st_mode) == 0:
                os.chmod(self.work, 0o700)  # Test fixture teardown only.

    def test_continuation_pins_exact_0700_work_and_deletes_without_chmod(self):
        self.add()
        original = self.work.lstat()
        with self.standins(), patch.object(os, "chmod") as chmod, \
                patch.object(cleanup, "_reopen_work") as repair:
            signature = self.visible_snapshot()
            records = []
            result = cleanup.cleanup_owned_fixture(
                self.generation, self.case, removal=self.receipt,
                verified_visible_snapshot=signature,
                verified_work_continuation=(original.st_dev, original.st_ino),
                allow_kernel_whiteout=True, record_work_event=lambda *event: records.append(event))
        self.assertIsNone(result)
        self.assertFalse(self.case.exists())
        self.assertEqual(records, [])
        chmod.assert_not_called()
        repair.assert_not_called()

    def test_continuation_refuses_unsafe_or_unproved_inputs_before_unlink_or_chmod(self):
        leaf = self.add()
        original = self.work.lstat()
        identity = (original.st_dev, original.st_ino)
        with self.standins():
            signature = self.visible_snapshot()
            for variant in ("no_snapshot", "changed_full_snapshot", "not_opted_in",
                            "bad_identity", "wrong_inode", "mode_0750", "mode_0000",
                            "two_whiteouts", "empty_work"):
                with self.subTest(variant=variant):
                    flags = dict(verified_visible_snapshot=signature, verified_work_continuation=identity,
                                 allow_kernel_whiteout=True)
                    extra = None
                    if variant == "no_snapshot":
                        flags["verified_visible_snapshot"] = None
                    elif variant == "changed_full_snapshot":
                        flags["verified_visible_snapshot"] = signature | {"old-sibling": (1, 2)}
                    elif variant == "not_opted_in":
                        flags["allow_kernel_whiteout"] = False
                    elif variant == "bad_identity":
                        flags["verified_work_continuation"] = (True, original.st_ino)
                    elif variant == "wrong_inode":
                        flags["verified_work_continuation"] = (original.st_dev, original.st_ino + 1)
                    elif variant == "mode_0750":
                        self.work.chmod(0o750)
                        flags["verified_visible_snapshot"] = self.visible_snapshot()
                    elif variant == "mode_0000":
                        self.work.chmod(0)
                    elif variant == "two_whiteouts":
                        extra = self.add("#2")
                    elif variant == "empty_work":
                        leaf.unlink()
                        flags["verified_visible_snapshot"] = self.visible_snapshot()
                    try:
                        with patch.object(os, "unlink") as unlink, patch.object(os, "chmod") as chmod, \
                                patch.object(cleanup, "_reopen_work") as repair:
                            with self.assertRaises(cleanup.CleanupFailure):
                                cleanup.cleanup_owned_fixture(
                                    self.generation, self.case, removal=self.receipt, **flags)
                        unlink.assert_not_called()
                        chmod.assert_not_called()
                        repair.assert_not_called()
                        self.assertTrue(self.work.is_dir())
                    finally:
                        if variant.startswith("mode_"):
                            self.work.chmod(0o700)
                        if extra is not None:
                            extra.unlink()

    def test_continuation_rechecks_full_manifest_again_before_deleting(self):
        leaf = self.add()
        sibling = self.case / "other"
        sibling.write_bytes(b"keep")
        original = self.work.lstat()

        def metadata_changed(_):
            os.utime(self.work, ns=(original.st_atime_ns, original.st_mtime_ns + 2_000_000_000))

        with self.standins(), patch.object(os, "unlink") as unlink, patch.object(os, "chmod") as chmod:
            signature = self.visible_snapshot()
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                cleanup.cleanup_owned_fixture(
                    self.generation, self.case, removal=self.receipt,
                    verified_visible_snapshot=signature,
                    verified_work_continuation=(original.st_dev, original.st_ino),
                    allow_kernel_whiteout=True, record_space_count=metadata_changed)
        self.assertEqual(failure.exception.errno, errno.ESTALE)
        unlink.assert_not_called()
        chmod.assert_not_called()
        self.assertTrue(leaf.is_file() and sibling.is_file())

    def test_work_audit_survives_refusal_after_chmod_and_never_uses_raw_names(self):
        leaf = self.add("#0bad")
        self.pretend[leaf.lstat().st_ino]["st_rdev"] = os.makedev(0, 1)
        original = self.work.lstat()
        expected = {"device": original.st_dev, "inode": original.st_ino}
        with self.standins(), self.authored_repair() as operations:
            with self.assertRaises(cleanup.WorkEntryFailure) as failure:
                cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt,
                                              allow_kernel_whiteout=True,
                                              record_work_event=lambda *event: operations.append(event))
        self.assertEqual(failure.exception.errno, errno.EINVAL)
        self.assertEqual(failure.exception.work_entries, 1)
        self.assertEqual(operations, [("work_before_chmod", expected), ("chmod", 0o700),
                                      ("chmod_applied", {"applied": True}),
                                      ("work_after_chmod", expected)])
        self.assertTrue(leaf.is_file())
        self.assertEqual(stat.S_IMODE(self.work.lstat().st_mode), 0o700)
        self.assertNotIn(leaf.name, json.dumps(operations))

    def test_applied_record_precedes_post_chmod_stat_failure(self):
        leaf = self.add()
        original = self.work.lstat()
        expected = {"device": original.st_dev, "inode": original.st_ino}
        with self.standins(), self.authored_repair(post_stat_failure=True) as operations:
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt,
                                              allow_kernel_whiteout=True,
                                              record_work_event=lambda *event: operations.append(event))
        self.assertEqual(failure.exception.errno, errno.EIO)
        self.assertEqual(operations, [("work_before_chmod", expected), ("chmod", 0o700),
                                      ("chmod_applied", {"applied": True})])
        self.assertTrue(leaf.is_file())

    def test_audit_record_error_stops_before_chmod(self):
        leaf = self.add()

        def unavailable(name, _):
            self.assertEqual(name, "work_before_chmod")
            raise OSError(errno.ENOSPC, "synthetic recording failure")

        with self.standins(), self.authored_repair() as operations:
            with self.assertRaises(OSError):
                cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt,
                                              allow_kernel_whiteout=True, record_work_event=unavailable)
            self.assertEqual(stat.S_IMODE(self.work.lstat().st_mode), 0)
        self.assertEqual(operations, [])
        self.assertTrue(leaf.is_file())

    def test_exact_whiteout_unlinked_under_work_descriptor_then_work_removed(self):
        leaf = self.add("#0123abcd")
        work_id = self.work.lstat().st_ino
        raw_unlink, raw_rmdir = os.unlink, os.rmdir
        operations = []

        def observe_unlink(name, *, dir_fd):
            self.assertEqual(os.fstat(dir_fd).st_ino, work_id)
            operations.append(("unlink", name))
            return raw_unlink(name, dir_fd=dir_fd)

        def observe_rmdir(name, *, dir_fd):
            operations.append(("rmdir", name))
            return raw_rmdir(name, dir_fd=dir_fd)

        with self.standins(), patch.object(os, "unlink", side_effect=observe_unlink), \
                patch.object(os, "rmdir", side_effect=observe_rmdir), patch.object(os, "chmod") as chmod:
            self.assertIsNone(self.remove_case())
        self.assertEqual(operations[:2], [("unlink", leaf.name), ("rmdir", "work")])
        self.assertFalse(self.case.exists())
        chmod.assert_not_called()

    def test_empty_work_remains_valid_and_legacy_does_not_admit_whiteout(self):
        self.assertIsNone(self.remove_case())
        self.assertFalse(self.case.exists())

    def test_no_opt_in_still_refuses_exact_name_and_kind(self):
        self.add()
        with self.standins(), self.assertRaises(cleanup.CleanupFailure):
            self.remove_case(allow=False)
        self.assertTrue(self.work.is_dir())

    def test_wrong_name_type_device_mode_links_owner_and_sibling(self):
        variants = [
            ("#AB", {}), ("#123456789", {}), ("#", {}), ("#١", {}),
            ("#ab", {"st_rdev": os.makedev(0, 1)}),
            ("#ab", {"st_mode": stat.S_IFCHR | 0o644}),
            ("#ab", {"st_mode": stat.S_IFCHR | stat.S_ISUID}),
            ("#ab", {"st_nlink": 2}), ("#ab", {"st_uid": os.getuid() + 1}),
            ("#ab", {"st_dev": self.work.lstat().st_dev + 1}),
            ("#ab", {"st_mode": stat.S_IFREG}), ("#ab", {"st_mode": stat.S_IFDIR}),
            ("#ab", {"st_mode": stat.S_IFLNK}),
        ]
        for name, metadata in variants:
            with self.subTest(name=name, metadata=metadata):
                leaf = self.add(name)
                self.pretend[leaf.lstat().st_ino].update(metadata)
                with self.standins():
                    self.rejected()
                self.pretend.clear()
                leaf.unlink()
        self.add("#1")
        self.add("#2")
        with self.standins():
            self.rejected()

    def test_ordinary_or_nested_work_member_and_whiteout_outside_are_refused(self):
        regular = self.add("plain", fake=False)
        with self.standins():
            self.rejected()
        regular.unlink()
        nested = self.work / "directory"
        nested.mkdir()
        leaf = self.add(parent=nested)
        with self.standins():
            self.rejected()
        leaf.unlink()
        nested.rmdir()
        self.add("#a", parent=self.case)
        with self.standins():
            self.rejected()

    def test_wrong_work_descriptor_is_refused_before_list_or_stat(self):
        expected = self.work.lstat()
        fd = os.open(self.case, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with patch.object(os, "listdir") as ls, patch.object(cleanup, "_lstat") as probe:
                with self.assertRaises(cleanup.CleanupFailure) as error:
                    cleanup._work_names(fd, expected)
                self.assertEqual(error.exception.errno, errno.ESTALE)
                with self.assertRaises(cleanup.CleanupFailure):
                    cleanup._whiteout_entry(fd, "#1", expected)
            ls.assert_not_called()
            probe.assert_not_called()
        finally:
            os.close(fd)

    def test_whiteout_metadata_is_rechecked_before_unlink(self):
        leaf = self.add()
        original = cleanup._remove

        def changed_before_removal(*args, **kwargs):
            self.pretend[leaf.lstat().st_ino]["st_rdev"] = os.makedev(0, 1)
            return original(*args, **kwargs)

        with self.standins(), patch.object(cleanup, "_remove", side_effect=changed_before_removal):
            self.rejected()
        self.assertTrue(leaf.is_file())

    def test_failed_after_repair_preserves_known_count_and_fixed_safe_metadata(self):
        for names, metadata, want_kind in (
            (("#a", "#b"), {}, None),
            (("#BAD",), {}, None),
            (("#a",), {"st_rdev": os.makedev(0, 1)}, "character_device"),
            (("#a",), {"st_mode": stat.S_IFREG}, "file"),
        ):
            with self.subTest(names=names, metadata=metadata):
                leaves = [self.add(name) for name in names]
                if metadata:
                    self.pretend[leaves[0].lstat().st_ino].update(metadata)
                self.work.chmod(0)

                def authored_work(case_fd, snapshot, *, allow_kernel_whiteout):
                    self.assertTrue(allow_kernel_whiteout)
                    self.work.chmod(0o700)
                    healed = self.work.lstat()
                    with cleanup._directory(case_fd, "game-work", "game-work") as parent:
                        with cleanup._directory(parent, "work", "game-work/work", expected=healed) as work:
                            return healed, len(cleanup._work_names(work, healed))

                with self.standins(), patch.object(cleanup, "_reopen_work", side_effect=authored_work), \
                        patch.object(os, "unlink") as unlink:
                    with self.assertRaises(cleanup.CleanupFailure) as error:
                        self.remove_case()
                unlink.assert_not_called()
                self.assertEqual(error.exception.work_entries, len(names))
                self.assertEqual(error.exception.relative_path, "game-work/work")
                fd = os.open(self.case, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    record = diag.failure_record(error.exception, fd, self.case.lstat().st_dev)
                finally:
                    os.close(fd)
                self.assertEqual((record["work_entries"], record["relative_path"], record["kind"]),
                                 (len(names), "game-work/work", want_kind))
                self.assertIs(record["owner_matches"], True if want_kind else None)
                for leaf in leaves:
                    self.assertTrue(leaf.is_file())
                    self.assertNotIn(leaf.name, json.dumps(record))
                    leaf.unlink()
                self.pretend.clear()

    def test_mode_zero_work_whiteout_below_repair_only(self):
        self.add()
        self.work.chmod(0)
        repair = []

        def authored_work(case_fd, snapshot, *, allow_kernel_whiteout):
            assert allow_kernel_whiteout
            self.assertEqual(snapshot["game-work/work"].st_ino, self.work.lstat().st_ino)
            self.assertEqual(stat.S_IMODE(self.work.lstat().st_mode), 0)
            self.work.chmod(0o700)
            repair.append(self.work.lstat().st_ino)
            return self.work.lstat(), 1

        with self.standins(), patch.object(cleanup, "_reopen_work", side_effect=authored_work):
            self.assertEqual(self.remove_case(), 1)
        self.assertEqual(len(repair), 1)
        self.assertFalse(self.case.exists())


if __name__ == "__main__":
    unittest.main()
