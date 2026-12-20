import errno
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from s5_mount_fixture_cleanup import CleanupFailure, RemovalReceipt, cleanup_owned_fixture


class FixtureCleanupTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        self.parent = home / "S5-mount-fixture-authored"
        self.run = self.parent / "positive"
        self.work = self.run / "game-work" / "work"
        self.parent.mkdir(mode=0o700)
        self.run.mkdir(mode=0o700)
        self.work.mkdir(mode=0o700, parents=True)
        self.sentinel = home / "untouched"
        self.sentinel.write_text("external sentinel")
        self.removal = RemovalReceipt("a" * 64, "b" * 32, True, True)
        self.projections = {}
        self.real_stat, self.real_fstat = os.stat, os.fstat
        self.chmod_calls = []
        self.saved_work = self.work.lstat()

    def _mode(self, path, mode=0, **extra):
        st = path.lstat()
        self.projections[(st.st_dev, st.st_ino)] = {
            "st_mode": stat.S_IFMT(st.st_mode) | mode, **extra,
        }

    def _view(self, actual):
        changes = self.projections.get((actual.st_dev, actual.st_ino))
        if not changes:
            return actual
        return SimpleNamespace(**({
            name: getattr(actual, name) for name in ("st_dev", "st_ino", "st_uid", "st_mode")
        } | changes))

    def _execute(self, *, chmod_error=None, remove_error=None, swap_after_chmod=False,
                 removal=None):
        real_open, real_unlink = os.open, os.unlink
        # The real on-disk fixture stays readable: only stat mode is mocked.
        # On non-Linux, emulate O_PATH with a real directory fd without
        # passing the synthetic flag to os.open. Production still requires it.
        native_path_flag = getattr(os, "O_PATH", None)
        path_flag = native_path_flag if native_path_flag is not None else (1 << 29)
        if swap_after_chmod:
            (self.work.parent / "replacement").mkdir(mode=0o700)

        def chmod(path, bits):
            self.chmod_calls.append((path, bits))
            self.assertRegex(path, r"^/proc/self/fd/[0-9]+$")
            pinned = self.real_fstat(int(path.rsplit("/", 1)[1]))
            self.assertEqual((pinned.st_dev, pinned.st_ino),
                             (self.saved_work.st_dev, self.saved_work.st_ino))
            self.assertEqual(bits, 0o700)
            if chmod_error is not None:
                raise chmod_error
            self._mode(self.work, bits)

        def open_path(path, flags, *args, **kwargs):
            if (swap_after_chmod and self.chmod_calls and path == "work"
                    and not flags & path_flag):
                path = "replacement"
            if native_path_flag is None:
                flags &= ~path_flag
            return real_open(path, flags, *args, **kwargs)

        def unlink(name, *args, **kwargs):
            if remove_error is not None and name == "cannot-remove":
                raise remove_error
            return real_unlink(name, *args, **kwargs)

        def stat_path(path, *args, **kwargs):
            if (native_path_flag is None and isinstance(path, str)
                    and path.startswith("/proc/self/fd/")):
                return self._view(self.real_fstat(int(path.rsplit("/", 1)[1])))
            return self._view(self.real_stat(path, *args, **kwargs))

        with (patch("s5_mount_fixture_cleanup.os.stat", side_effect=stat_path),
              patch("s5_mount_fixture_cleanup.os.fstat",
                    side_effect=lambda *a, **k: self._view(self.real_fstat(*a, **k))),
              patch("s5_mount_fixture_cleanup.os.O_PATH", path_flag, create=True),
              patch("s5_mount_fixture_cleanup.os.chmod", side_effect=chmod),
              patch("s5_mount_fixture_cleanup.os.open", side_effect=open_path),
              patch("s5_mount_fixture_cleanup.os.unlink", side_effect=unlink)):
            return cleanup_owned_fixture(self.parent, self.run,
                                         removal=removal or self.removal)

    def test_exact_zero_mode_dir_recovers_and_empty_count_is_observed(self):
        self._mode(self.work)
        self.assertEqual(self._execute(), 0)
        self.assertEqual(len(self.chmod_calls), 1)
        self.assertFalse(self.run.exists())
        self.assertTrue(self.parent.is_dir())

    def test_absence_or_unchanged_mode_has_no_work_count(self):
        for exists in (True, False):
            with self.subTest(exists=exists):
                if not self.run.exists():
                    self.run.mkdir(mode=0o700)
                    self.work.parent.mkdir(mode=0o700)
                if exists and not self.work.exists():
                    self.work.mkdir(mode=0o700)
                if not exists and self.work.exists():
                    self.work.rmdir()
                self.assertIsNone(self._execute())
                self.assertEqual(self.chmod_calls, [])
                self.assertFalse(self.run.exists())

    def test_contained_symlink_is_unlinked_never_followed(self):
        self._mode(self.work)
        (self.work / "only-link").symlink_to(self.sentinel)
        self.assertEqual(self._execute(), 1)
        self.assertEqual(self.sentinel.read_text(), "external sentinel")
        self.assertFalse(self.run.exists())

    def test_unrelated_zero_mode_refuses_before_chmod_or_removal(self):
        self._mode(self.work)
        alien = self.run / "unrelated"
        alien.mkdir()
        self._mode(alien)
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute()
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path),
                         (errno.EACCES, "unrelated"))
        self.assertEqual(self.chmod_calls, [])
        self.assertTrue(self.work.is_dir() and alien.is_dir())

    def test_hidden_unrelated_zero_mode_refuses_before_removal(self):
        self._mode(self.work)
        hidden = self.work / "hidden"
        hidden.mkdir()
        self._mode(hidden)
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute()
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path,
                          outcome.exception.work_entries),
                         (errno.EACCES, "game-work/work/hidden", 1))
        self.assertEqual(len(self.chmod_calls), 1)
        self.assertTrue(hidden.is_dir())

    def test_work_symlink_refused_not_unlinked(self):
        self.work.rmdir()
        self.work.symlink_to(self.sentinel)
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute()
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path),
                         (errno.ENOTDIR, "game-work/work"))
        self.assertEqual(self.chmod_calls, [])
        self.assertTrue(self.work.is_symlink() and self.sentinel.is_file())

    def test_foreign_uid_or_device_refused_before_chmod(self):
        cases = (({"st_uid": self.saved_work.st_uid + 1}, errno.EPERM),
                 ({"st_dev": self.saved_work.st_dev + 1}, errno.EXDEV))
        for attributes, code in cases:
            with self.subTest(attributes=attributes):
                self._mode(self.work, **attributes)
                with self.assertRaises(CleanupFailure) as outcome:
                    self._execute()
                self.assertEqual((outcome.exception.errno, outcome.exception.relative_path),
                                 (code, "game-work/work"))
                self.assertEqual(self.chmod_calls, [])
                self.assertTrue(self.work.is_dir())

    def test_unverified_removal_does_not_open_or_chmod(self):
        invalid = (
            RemovalReceipt("a" * 64, "b" * 32, True, False),
            RemovalReceipt("a" * 64, "b" * 32, False, True),
            RemovalReceipt("a" * 12, "b" * 32, True, True),
            RemovalReceipt("a" * 64, "b" * 12, True, True),
        )
        with patch("s5_mount_fixture_cleanup._absolute_directory",
                   side_effect=AssertionError("touched filesystem before verified removal")):
            for receipt in invalid:
                with self.subTest(receipt=receipt), self.assertRaises(CleanupFailure):
                    self._execute(removal=receipt)
        self.assertEqual(self.chmod_calls, [])
        self.assertTrue(self.work.is_dir())

    def test_chmod_failure_preserves_first_errno_and_relative_path(self):
        self._mode(self.work)
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute(chmod_error=OSError(errno.EACCES, "unreported detail"))
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path,
                          outcome.exception.work_entries), (errno.EACCES, "game-work/work", None))
        self.assertEqual(len(self.chmod_calls), 1)
        self.assertTrue(self.work.is_dir())

    def test_reopen_inode_must_still_match_before_removal(self):
        self._mode(self.work)
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute(swap_after_chmod=True)
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path),
                         (errno.ESTALE, "game-work/work"))
        self.assertEqual(len(self.chmod_calls), 1)
        self.assertTrue(self.work.is_dir())

    def test_remove_failure_reports_original_errno_with_count(self):
        self._mode(self.work)
        child = self.work / "cannot-remove"
        child.write_text("authored")
        with self.assertRaises(CleanupFailure) as outcome:
            self._execute(remove_error=OSError(errno.EIO, "unreported detail"))
        self.assertEqual((outcome.exception.errno, outcome.exception.relative_path,
                          outcome.exception.work_entries),
                         (errno.EIO, "game-work/work/cannot-remove", 1))
        self.assertEqual(len(self.chmod_calls), 1)
        self.assertTrue(child.is_file())


if __name__ == "__main__":
    unittest.main()
