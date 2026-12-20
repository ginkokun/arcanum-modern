"""Asset-free named-case survey and live private failure records."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_mount_fixture_cleanup as cleanup
import s5_stationary_cleanup_diagnostics as diag
from s5_stationary import Result
from s5_stationary_backend import Snapshot
import test_s5_stationary_provider as provider_tests


class Inspection(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.generation = self.root / "S5-mount-fixture-authored"
        self.generation.mkdir(mode=0o700)
        self.case = self.generation / "positive"
        self.case.mkdir(mode=0o700)
        self.name = f"{self.generation.name}/positive"

    def check(self, number, relative, kind, owner):
        report = diag.inspect_named_case(self.root, self.name)
        self.assertFalse(report["ok"], report)
        self.assertFalse(report["counts_complete"], report)
        failure = report["refusal"]
        self.assertEqual((failure["errno"], failure["relative_path"], failure["kind"], failure["owner_matches"]),
                         (number, relative, kind, owner))
        self.assertNotIn(str(self.root), json.dumps(report))
        return report

    def test_clean_counts_hidden_work_and_no_content_or_mutation(self):
        (self.case / "game-upper").mkdir()
        (self.case / "game-upper/ignored.txt").write_bytes(b"do not read")
        (self.case / "game-work").mkdir()
        (self.case / "game-work/work").mkdir()
        (self.case / "elsewhere-link").symlink_to("/private/nonexistent")
        with patch("builtins.open", side_effect=AssertionError("file content read")), \
                patch("os.chmod", side_effect=AssertionError("mode change")), \
                patch("os.unlink", side_effect=AssertionError("unlink")):
            report = diag.inspect_named_case(self.root, self.name)
        self.assertTrue(report["ok"] and report["counts_complete"], report)
        self.assertEqual((report["entries"], report["depth"], report["per_top_level"]),
                         (5, 2, {"elsewhere-link": 1, "game-upper": 2, "game-work": 2}))
        hidden = self.case / "game-work/work"
        hidden.chmod(0)
        try:
            report = diag.inspect_named_case(self.root, self.name)
            self.assertTrue(report["ok"] and report["hidden_work"])
            self.assertFalse(report["counts_complete"])
            self.assertEqual(hidden.stat().st_mode & 0o777, 0)
        finally:
            hidden.chmod(0o700)

    def test_wrong_name_and_symlinked_parent_or_case(self):
        for name in (self.name + "/..", "wrong/positive", str(self.case), self.generation.name + "/negative"):
            with self.subTest(name=name):
                report = diag.inspect_named_case(self.root, name)
                self.assertEqual(report["refusal"]["errno"], errno.EINVAL)
                self.assertEqual(report["entries"], 0)
                self.assertNotIn(name, json.dumps(report))
        parent_link = self.root / "S5-mount-fixture-symlink"
        parent_link.symlink_to(self.generation, target_is_directory=True)
        for root, name in ((self.root, parent_link.name + "/positive"), (parent_link, self.name)):
            report = diag.inspect_named_case(root, name)
            self.assertFalse(report["ok"], report)
            self.assertEqual(report["entries"], 0)
        self.case.rename(self.generation / "real-case")
        self.case.symlink_to(self.generation / "real-case", target_is_directory=True)
        report = diag.inspect_named_case(self.root, self.name)
        self.assertFalse(report["ok"])
        self.assertEqual(report["entries"], 0)

    def test_foreign_owner_and_cross_device(self):
        name = "foreign.txt"
        (self.case / name).touch()
        original = cleanup._lstat
        for field in ("st_uid", "st_dev"):
            def seen(fd, path, rel):
                info = original(fd, path, rel)
                if path == name:
                    return SimpleNamespace(st_mode=info.st_mode,
                        st_uid=info.st_uid + (field == "st_uid"), st_dev=info.st_dev + (field == "st_dev"))
                return info
            with self.subTest(field=field), patch.object(cleanup, "_lstat", side_effect=seen), \
                    patch.object(diag, "_lstat", side_effect=seen):
                self.check(errno.EPERM if field == "st_uid" else errno.EXDEV,
                           name, "file", field != "st_uid")

    def test_special_file_and_mode_000(self):
        fifo = self.case / "authored-fifo"
        os.mkfifo(fifo)
        self.check(errno.EINVAL, fifo.name, "fifo", True)
        fifo.unlink()
        work = self.case / "game-work"
        work.touch()
        self.check(errno.ENOTDIR, work.name, "file", True)
        work.unlink()
        other = self.case / "authored-mode-zero"
        other.mkdir(mode=0)
        try:
            self.check(errno.EACCES, other.name, "directory", True)
        finally:
            other.chmod(0o700)

    def test_component_entry_and_depth_limits(self):
        bad = self.case / "authored bad name"
        bad.touch()
        self.check(errno.EINVAL, ".", "directory", True)
        bad.unlink()
        for index in range(4097):
            (self.case / f"authored-{index:04}").touch()
        limited = self.check(errno.EOVERFLOW, "authored-4096", "file", True)
        self.assertEqual((limited["entries"], limited["depth"]), (4097, 1))
        for path in self.case.iterdir():
            path.unlink()
        deepest = self.case.joinpath(*(["more"] * 33))
        deepest.mkdir(parents=True)
        report = self.check(errno.EOVERFLOW, deepest.relative_to(self.case).as_posix(), "directory", True)
        self.assertEqual((report["entries"], report["depth"], report["per_top_level"]),
                         (33, 33, {"more": 33}))

    def test_cli_without_deck_uses_fixed_root_and_returns_only_private_record(self):
        with patch.object(diag, "DECK_TEST_ROOT", self.root), \
                patch.object(diag, "private_parent") as checked, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(diag.main([self.name]), 0)
        checked.assert_called_once_with(self.root)
        self.assertTrue(json.loads(out.getvalue())["ok"])
        self.assertNotIn(str(self.root), out.getvalue())


class LivePrivateDiagnostics(unittest.TestCase):
    def setUp(self):
        fixture = provider_tests.ProviderCopyTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        self.p = fixture.p
        self.p.reserved = True
        install = self.p.args.install
        original_install = install.parent / "authored-protected-install"
        original_install.mkdir()
        (install / ".ard-test-install").write_text(
            f"source={original_install}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        self.p.args.protected = [original_install]
        info = install.lstat()
        self.p.install_identity = info.st_dev, info.st_ino
        self.fifo = self.p.case / "authored-fifo"
        os.mkfifo(self.fifo)

    def test_verified_backup_is_retained_and_result_stays_nine_with_private_reason(self):
        p = self.p
        snapshot = p.post_manifests()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        fake = provider_tests.Authored(Path(scratch.name).resolve())
        fake.manifests = lambda: Snapshot(snapshot.source, snapshot.source, snapshot.live)
        fake.post_manifests = p.post_manifests
        fake.classify_owned_copy = p.classify_owned_copy
        fake.remove_owned_copy = p.remove_owned_copy
        with patch("s5_stationary_provider.cleanup_owned_fixture", wraps=cleanup.cleanup_owned_fixture) as attempt:
            report = provider_tests.execute(fake)
        self.assertEqual((report["result"], report["copy_outcome"], report["copy_removed"]),
                         (Result.CLEANUP, "verified_worldupdates_backup", False))
        attempt.assert_called_once()
        self.assertNotIn(self.fifo.name, json.dumps(report))
        self.assertTrue(self.fifo.exists())
        directory = self.fixture.state / provider_tests.PRIVATE_EVIDENCE
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertTrue((directory / "copy-manifest.json").exists())
        record = directory / "cleanup-failure.json"
        self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(record.read_bytes()), {
            "exception": "CleanupFailure", "errno": errno.EINVAL, "relative_path": self.fifo.name,
            "kind": "fifo", "owner_matches": True, "work_entries": None, "space_entries": 0,
        })

    def test_diagnostic_write_refusal_does_not_replace_error_or_retry(self):
        p = self.p
        outside = self.fixture.state / "authored-outside"
        outside.mkdir()
        (self.fixture.state / provider_tests.PRIVATE_EVIDENCE).symlink_to(outside, target_is_directory=True)
        with patch("s5_stationary_provider.cleanup_owned_fixture", wraps=cleanup.cleanup_owned_fixture) as attempt, \
                self.assertRaises(cleanup.CleanupFailure) as failure:
            p.remove_owned_copy()
        self.assertEqual((failure.exception.errno, failure.exception.relative_path),
                         (errno.EINVAL, self.fifo.name))
        attempt.assert_called_once()
        self.assertTrue(self.fifo.exists())
        self.assertFalse(list(outside.iterdir()))

    def test_generic_and_untrusted_exception_fields_never_emit_absolute_path(self):
        authored = "/private/absolute-file"
        for error in (OSError(errno.EIO, "raw user content", authored),
                      cleanup.CleanupFailure(errno.EINVAL, authored, 4)):
            record = diag.failure_record(error)
            self.assertEqual(record["errno"], error.errno)
            self.assertIsNone(record["relative_path"])
            self.assertNotIn(authored, json.dumps(record))
            self.assertNotIn("raw user content", json.dumps(record))


if __name__ == "__main__":
    unittest.main()
