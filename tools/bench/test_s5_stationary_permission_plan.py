"""Asset-free checks for the shared plan-before-mutation cleanup."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import s5_mount_fixture_cleanup as cleanup


class PermissionPlan(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home = Path(scratch.name).resolve()
        root = home / "cases"
        root.mkdir()
        self.generation = root / "S5-mount-fixture-authored"
        self.generation.mkdir(mode=0o700)
        self.case = self.generation / "positive"
        self.case.mkdir(mode=0o700)
        self.source = home / "original/modules"
        self.source.mkdir(mode=0o700, parents=True)
        self.source_fd = os.open(self.source, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.source_fd)
        self.pin = cleanup._pair(self.source.lstat())
        self.receipt = cleanup.RemovalReceipt("a" * 64, "b" * 32, True, True,
                                               *cleanup.capture_fixture_identity(root, self.generation, self.case))
        self.events = []
        self.changed_inodes = []
        self.real_directory = cleanup._directory
        self.real_call = cleanup._call
        self.real_chmod = os.chmod
        self.real_unlink = os.unlink

    def protected_dir(self, relative, mode=0o500, *, source=True, source_mode=0o500):
        parts = relative.split("/")
        dest = self.case / relative
        dest.mkdir(parents=True)
        (dest / "canary").write_text("authored canary")
        dest.chmod(mode)
        self.addCleanup(lambda: dest.chmod(0o700) if dest.exists() else None)
        if source:
            orig = self.source.joinpath(*parts[1:])
            orig.mkdir(parents=True)
            orig.chmod(source_mode)
            self.addCleanup(lambda: orig.chmod(0o700) if orig.exists() else None)
        return dest

    def execute(self, *, fd=None, use_proof=True, callback=None):
        params = dict(record_permission_event=callback or (lambda event, row: self.events.append((event, row))))
        if use_proof:
            params.update(approved_fixture_modules_fd=self.source_fd if fd is None else fd,
                          approved_fixture_modules_identity=self.pin)
        return cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt, **params)

    @contextmanager
    def authored_proc(self):
        # Real descriptor anchoring, simulated kernel-provided /proc link.
        # Mac has no O_PATH. Do not chmod arbitrary paths in the fixture.
        @contextmanager
        def directory(parent, name, relative, *, expected=None, flags=None):
            with self.real_directory(parent, name, relative, expected=expected) as child:
                yield child

        def call(relative, function, *args, **kwargs):
            if args and isinstance(args[0], str) and args[0].startswith("/proc/self/fd/"):
                fd = int(args[0].rsplit("/", 1)[1])
                if function is os.stat:
                    return os.fstat(fd)
                if function is os.chmod:
                    before = os.fstat(fd)
                    self.assertEqual(before.st_mode & 0o777, 0o500)
                    self.assertEqual(args[1], 0o700)
                    self.changed_inodes.append(cleanup._pair(before))
                    return os.fchmod(fd, args[1])
                self.fail("unexpected /proc operation")
            return self.real_call(relative, function, *args, **kwargs)

        with patch.object(os, "O_PATH", getattr(os, "O_PATH", 0x200000), create=True), \
                patch.object(cleanup, "_directory", side_effect=directory), \
                patch.object(cleanup, "_call", side_effect=call):
            yield

    def no_mutation(self, **params):
        with patch.object(cleanup, "_reopen_work") as work, patch.object(os, "unlink") as unlink, \
                patch.object(os, "rmdir") as rmdir, patch.object(os, "chmod") as chmod:
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                self.execute(**params)
        for obj in (work, unlink, rmdir, chmod):
            obj.assert_not_called()
        return failure.exception

    def test_plans_all_three_repairs_before_first_unlink_and_repairs_each_once(self):
        paths = [self.protected_dir(f"modules/authored/dir{n}") for n in range(3)]
        expected = [cleanup._pair(path.lstat()) for path in paths]
        source_modes = [(self.source / "authored" / f"dir{n}").lstat().st_mode for n in range(3)]

        def observe_unlink(name, *, dir_fd):
            directory = os.fstat(dir_fd)
            self.events.append(("unlink", cleanup._pair(directory)))
            self.assertEqual(directory.st_mode & 0o777, 0o700)
            return self.real_unlink(name, dir_fd=dir_fd)

        with self.authored_proc(), patch.object(os, "unlink", side_effect=observe_unlink):
            self.assertIsNone(self.execute())
        self.assertEqual(self.events[0], ("permission_plan", {"work_0000": 0, "fixture_copy_0500": 3}))
        self.assertEqual([event for event, _ in self.events[1:]], [
            "directory_before_chmod", "directory_chmod_applied", "directory_after_chmod", "unlink"] * 3)
        self.assertEqual(self.changed_inodes, expected)
        self.assertFalse(self.case.exists())
        self.assertEqual([(self.source / "authored" / f"dir{n}").lstat().st_mode for n in range(3)], source_modes)

    def test_nested_repairs_follow_direct_child_removal_bottom_up(self):
        nested = self.protected_dir("modules/authored/a_nested")
        empty = self.protected_dir("modules/authored/b_empty", mode=0o700)
        (empty / "canary").unlink()
        empty.chmod(0o500)
        file = nested / "second"
        nested.chmod(0o700)
        file.write_text("authored second file")
        nested.chmod(0o500)
        module = nested.parent
        modules = module.parent
        for directory in (module, modules, self.source / "authored", self.source):
            directory.chmod(0o500)
            self.addCleanup(lambda d=directory: d.chmod(0o700) if d.exists() else None)
        nested_id, empty_id, module_id, modules_id = [
            cleanup._pair(path.lstat()) for path in (nested, empty, module, modules)]
        original_dirs = (self.source, self.source / "authored",
                         self.source / "authored/a_nested", self.source / "authored/b_empty")
        original_metadata = [cleanup._entry_signature(path.lstat()) for path in original_dirs]
        real_rmdir = os.rmdir

        def observe_unlink(name, *, dir_fd):
            directory = os.fstat(dir_fd)
            self.events.append(("unlink", cleanup._pair(directory)))
            self.assertEqual(directory.st_mode & 0o777, 0o700)
            self.assertEqual(module.lstat().st_mode & 0o777, 0o500)
            self.assertEqual(modules.lstat().st_mode & 0o777, 0o500)
            return self.real_unlink(name, dir_fd=dir_fd)

        def observe_rmdir(name, *, dir_fd=None):
            directory = os.fstat(dir_fd)
            self.assertEqual(directory.st_mode & 0o777, 0o700)
            child = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            self.events.append(("rmdir", cleanup._pair(child)))
            if name in {"a_nested", "b_empty"}:
                self.assertEqual(modules.lstat().st_mode & 0o777, 0o500)
            if name == "b_empty":
                self.assertEqual(child.st_mode & 0o777, 0o500)
            return real_rmdir(name, dir_fd=dir_fd)

        def events_for_grant(pair):
            device, inode = pair
            return [
                ("directory_before_chmod", {"class": "fixture_copy_0500", "device": device,
                                            "inode": inode, "mode": 0o500}),
                ("directory_chmod_applied", {"class": "fixture_copy_0500", "applied": True}),
                ("directory_after_chmod", {"class": "fixture_copy_0500", "device": device,
                                           "inode": inode, "mode": 0o700}),
            ]

        with self.authored_proc(), patch.object(os, "unlink", side_effect=observe_unlink), \
                patch.object(os, "rmdir", side_effect=observe_rmdir):
            self.assertIsNone(self.execute())
        self.assertEqual(self.events, [
            ("permission_plan", {"work_0000": 0, "fixture_copy_0500": 4}),
            *events_for_grant(nested_id), ("unlink", nested_id), ("unlink", nested_id),
            *events_for_grant(module_id), ("rmdir", nested_id), ("rmdir", empty_id),
            *events_for_grant(modules_id), ("rmdir", module_id), ("rmdir", modules_id),
            ("rmdir", self.receipt.case_identity),
        ])
        self.assertEqual(self.changed_inodes, [nested_id, module_id, modules_id])
        self.assertFalse(self.case.exists())
        self.assertEqual([cleanup._entry_signature(path.lstat()) for path in original_dirs], original_metadata)

    def test_direct_child_rechecked_after_permission_audit(self):
        target = self.protected_dir("modules/authored/target")
        canary = target / "canary"

        def change_before_removal(event, data):
            self.events.append((event, data))
            if event == "directory_after_chmod":
                self.real_chmod(canary, 0o400)

        with self.authored_proc(), patch.object(os, "unlink") as unlink, patch.object(os, "rmdir") as rmdir:
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                self.execute(callback=change_before_removal)
        self.assertEqual(failure.exception.errno, errno.ESTALE)
        unlink.assert_not_called()
        rmdir.assert_not_called()
        self.assertEqual(self.changed_inodes, [cleanup._pair(target.lstat())])
        self.assertTrue(canary.is_file())

    def test_later_unknown_directory_is_refused_before_any_mutation_or_plan_output(self):
        work = self.case / "game-work/work"
        work.mkdir(parents=True)
        work.chmod(0)
        self.addCleanup(lambda: work.chmod(0o700) if work.exists() else None)
        self.protected_dir("modules/authored/a")
        bad = self.protected_dir("modules/authored/z", mode=0o550, source=False)
        with self.authored_proc():
            failure = self.no_mutation()
        self.assertEqual(failure.errno, errno.EACCES)
        self.assertEqual(bad.lstat().st_mode & 0o777, 0o550)
        self.assertEqual(work.lstat().st_mode & 0o777, 0)
        self.assertEqual(self.events, [])

    def test_mode_0500_outside_modules_denied_even_with_original_fd(self):
        self.protected_dir("game-upper/readonly", source=False)
        with self.authored_proc():
            self.assertEqual(self.no_mutation().errno, errno.EACCES)

    def test_exact_proof_ignores_unrelated_source_siblings_with_spaces(self):
        self.protected_dir("modules/authored/target")
        unrelated = self.source / "authored/unrelated space"
        unrelated.write_text("authored unrelated original; never read by proof")
        (self.source / "other module").mkdir()
        with self.authored_proc():
            self.assertIsNone(self.execute())
        self.assertFalse(self.case.exists())
        self.assertTrue(unrelated.is_file())
        self.assertEqual(len(self.changed_inodes), 1)

    def test_missing_proof_nonmatching_mode_and_source_symlink_refused(self):
        self.protected_dir("modules/authored/target", source_mode=0o700)
        original = self.source / "authored/target"
        with self.authored_proc():
            self.assertEqual(self.no_mutation(use_proof=False).errno, errno.EACCES)
            self.assertEqual(self.no_mutation().errno, errno.EPERM)
            moved = original.with_name("elsewhere")
            original.rename(moved)
            original.symlink_to(moved, target_is_directory=True)
            self.assertEqual(self.no_mutation().errno, errno.EPERM)
            original.unlink()

    def test_proof_cannot_be_the_copy_itself(self):
        self.protected_dir("modules/authored/target", source=False)
        with self.authored_proc():
            directory = self.case / "modules"
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            self.pin = cleanup._pair(directory.lstat())
            try:
                self.assertEqual(self.no_mutation(fd=fd).errno, errno.EPERM)
            finally:
                os.close(fd)

    def test_hidden_unwitnessed_permission_failure_stops_after_only_one_work_repair(self):
        work = self.case / "game-work/work"
        work.mkdir(parents=True)
        bad = self.protected_dir("game-work/work/readonly", source=False)
        work.chmod(0)
        self.addCleanup(lambda: work.chmod(0o700) if work.exists() else None)
        outside = self.protected_dir("modules/authored/approved")
        healed = []

        def recover(case_fd, snapshot):
            self.assertEqual(cleanup._pair(snapshot["game-work/work"]), cleanup._pair(work.lstat()))
            work.chmod(0o700)
            healed.append(work)
            return work.lstat(), 1

        with self.authored_proc(), patch.object(cleanup, "_reopen_work", side_effect=recover), \
                patch.object(cleanup, "_remove") as remove:
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                self.execute()
        remove.assert_not_called()
        self.assertEqual(failure.exception.errno, errno.EACCES)
        self.assertEqual(healed, [work])
        self.assertTrue(bad.is_dir())
        self.assertEqual(outside.lstat().st_mode & 0o777, 0o500)
        self.assertEqual(self.changed_inodes, [])

    def test_live_without_external_snapshot_rechecks_visible_metadata_after_work_repair(self):
        work = self.case / "game-work/work"
        work.mkdir(parents=True)
        work.chmod(0)
        self.addCleanup(lambda: work.chmod(0o700) if work.exists() else None)
        leaf = self.case / "ordinary"
        leaf.write_text("authored canary")
        original = leaf.lstat()

        def recover(case_fd, snapshot):
            self.assertEqual(cleanup._pair(snapshot["game-work/work"]), cleanup._pair(work.lstat()))
            work.chmod(0o700)
            os.utime(leaf, ns=(original.st_atime_ns, original.st_mtime_ns + 1_000_000_000))
            return work.lstat(), 0

        with patch.object(cleanup, "_reopen_work", side_effect=recover), \
                patch.object(cleanup, "_remove") as remove, patch.object(os, "unlink") as unlink:
            with self.assertRaises(cleanup.CleanupFailure) as failure:
                cleanup.cleanup_owned_fixture(self.generation, self.case, removal=self.receipt)
        self.assertEqual(failure.exception.errno, errno.ESTALE)
        remove.assert_not_called()
        unlink.assert_not_called()
        self.assertTrue(leaf.is_file())

    def test_unrelated_root_changes_during_plan_recording_are_rejected(self):
        dest = self.protected_dir("modules/authored/target")
        original = self.source / "authored/target"

        def change_before_action(event, data):
            self.events.append((event, data))
            if event == "permission_plan":
                self.real_chmod(original, 0o700)

        with self.authored_proc(), patch.object(os, "unlink") as unlink:
            with self.assertRaises(cleanup.CleanupFailure):
                self.execute(callback=change_before_action)
        unlink.assert_not_called()
        self.assertEqual(dest.lstat().st_mode & 0o777, 0o500)
        self.assertEqual(self.changed_inodes, [])


if __name__ == "__main__":
    unittest.main()
