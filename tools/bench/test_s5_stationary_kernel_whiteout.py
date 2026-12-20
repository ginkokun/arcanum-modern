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
