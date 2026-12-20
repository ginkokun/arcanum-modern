"""Asset-free tests for the narrowly admitted approved-install copy-up shape."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import s5_mount_fixture_cleanup as cleanup
import s5_stationary_cleanup_diagnostics as diag


class SpaceCleanup(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home = Path(scratch.name).resolve()
        self.root = home / "pinned-test-root"
        self.root.mkdir()
        self.name = "S5-mount-fixture-authored/positive"
        self.case = self.root / self.name
        self.case.parent.mkdir(mode=0o700)
        self.case.mkdir(mode=0o700)
        self.upper = self.case / "game-upper"
        self.upper.mkdir(mode=0o700)
        self.install = home / "approved-original"
        self.install.mkdir(mode=0o700)
        self.protected = home / "protected-install-source"
        self.protected.mkdir()
        self.receipt = self.install / ".ard-test-install"
        self.receipt.write_text(f"source={self.protected}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        pin = self.install.stat()
        self.pin = pin.st_dev, pin.st_ino
        self.removal = cleanup.RemovalReceipt("a" * 64, "b" * 32, True, True,
                                               *cleanup.capture_fixture_identity(self.root, self.case.parent, self.case))

    def put(self, root, leaf, kind="file"):
        path = root / leaf
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind == "file":
            path.write_bytes(b"synthetic only")
        elif kind == "directory":
            path.mkdir()
        else:
            path.symlink_to(self.protected / "unopened-target")
        return path

    def inspect(self):
        return diag.inspect_named_case(self.root, self.name, approved_install=self.install,
                                       protected=[self.protected], install_identity=self.pin)

    def cli(self):
        with patch.object(diag, "DECK_TEST_ROOT", self.root), patch.object(diag, "private_parent"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = diag.main([self.name, "--survey-approved-spaces", "--approved-install-root", str(self.install),
                             "--install-identity", f"{self.pin[0]}:{self.pin[1]}",
                             "--protected-source-root", str(self.protected)])
        return code, json.loads(out.getvalue())

    def call_cleanup(self, record_space_count=lambda n: None):
        return cleanup.cleanup_owned_fixture(self.case.parent, self.case, removal=self.removal,
                                             approved_install=self.install, protected=[self.protected],
                                             install_identity=self.pin, record_space_count=record_space_count)

    def live_current_cleanup(self):
        return cleanup.cleanup_owned_fixture(
            self.case.parent, self.case, removal=self.removal, approved_install=self.install,
            protected=[self.protected], install_identity=self.pin, record_space_count=lambda n: None,
            verified_current_module="AuthoredModule",
        )

    def test_live_direct_current_space_and_existing_copy_up(self):
        self.put(self.upper, "modules/AuthoredModule/Save/Current/Session Map.dat")
        self.put(self.upper, "read me.txt")
        marker = self.put(self.install, "read me.txt")
        self.live_current_cleanup()
        self.assertFalse(self.case.exists())
        self.assertTrue(marker.exists())

    def test_live_deeper_current_refusal_never_mutates_even_with_exact_lower(self):
        path = "modules/AuthoredModule/Save/Current/MapRoom/Session Map.dat"
        upper = self.put(self.upper, path)
        self.put(self.install, path)
        with self.assertRaises(cleanup.CleanupFailure) as refused:
            self.live_current_cleanup()
        self.assertEqual(refused.exception.errno, errno.EINVAL)
        self.assertTrue(upper.is_file())

    def test_live_current_requires_verified_install_before_mutation(self):
        upper = self.put(self.upper, "modules/AuthoredModule/Save/Current/Session Map.dat")
        self.receipt.unlink()
        with self.assertRaises(cleanup.CleanupFailure):
            self.live_current_cleanup()
        self.assertTrue(upper.is_file())

    def refuse(self, expected=errno.EINVAL, *, allowance=True):
        report = self.inspect()
        self.assertFalse(report["ok"], report)
        self.assertEqual(report["space_rule_active"], allowance)
        self.assertEqual(report["refusal"]["errno"], expected)
        with self.assertRaises(cleanup.CleanupFailure) as refused:
            self.call_cleanup()
        self.assertEqual(refused.exception.errno, expected)
        self.assertTrue(self.case.exists())

    def test_exact_nested_match_admits_regular_file_without_reading_contents(self):
        copy = self.put(self.upper, "nested/local file")
        original = self.put(self.install, "nested/local file")
        copy.write_bytes(b"different contents are expected")
        actual_open = os.open

        def metadata_and_receipt_only(path, flags, *args, **kwargs):
            if not flags & os.O_DIRECTORY:
                self.assertEqual(path, ".ard-test-install")
                self.assertTrue(flags & os.O_NOFOLLOW)
            return actual_open(path, flags, *args, **kwargs)

        def observed(count):
            self.assertTrue(copy.exists())
            self.assertEqual(count, 1)
            observations.append(count)

        observations = []
        with patch.object(os, "open", side_effect=metadata_and_receipt_only):
            code, report = self.cli()
            self.assertEqual(code, 0)
            self.assertEqual((report["entries"], report["depth"], report["space_entries"], report["work_state"]),
                             (3, 3, 1, "absent"))
            self.assertTrue(copy.exists())
            self.assertNotIn("local file", json.dumps(report))
            self.call_cleanup(observed)
        self.assertEqual(observations, [1])
        self.assertFalse(self.case.exists())
        self.assertTrue(original.is_file())
        self.assertEqual(original.read_bytes(), b"synthetic only")

    def test_missing_or_differently_located_match_and_case_mismatch(self):
        copy = self.put(self.upper, "nest/Local file.txt")
        self.refuse()
        elsewhere = self.put(self.install, "another/Local file.txt")
        self.refuse()
        elsewhere.unlink()
        self.put(self.install, "nest/local file.txt")
        self.refuse()
        self.assertTrue(copy.exists())

    def test_parent_case_mismatch_and_symlink_are_not_matches(self):
        copy = self.put(self.upper, "Original/paired file.txt")
        target = self.put(self.install, "original/paired file.txt")
        self.refuse()
        target.parent.rename(self.install / "elsewhere")
        (self.install / "Original").symlink_to(self.install / "elsewhere", target_is_directory=True)
        self.refuse()
        self.assertTrue(copy.exists())

    def test_tab_cyrillic_punctuation_and_double_space_vs_single(self):
        for name in ("bad\tname", "Кирилиця file", "a ~ file", "a  file"):
            with self.subTest(name=name):
                copy = self.put(self.upper, name)
                original = self.put(self.install, name.replace("  ", " "))
                self.refuse()
                self.assertTrue(copy.exists())
                copy.unlink()
                original.unlink()

    def test_install_entry_kind_and_upper_entry_kind_must_both_be_regular(self):
        upper = self.put(self.upper, "ordinary pair")
        for kind in ("directory", "symlink"):
            original = self.put(self.install, "ordinary pair", kind)
            self.refuse()
            original.rmdir() if kind == "directory" else original.unlink()
        self.put(self.install, "ordinary pair")
        upper.unlink()
        for kind in ("directory", "symlink"):
            upper = self.put(self.upper, "ordinary pair", kind)
            self.refuse()
            upper.rmdir() if kind == "directory" else upper.unlink()

    def test_spaces_outside_upper_and_mode_zero_remain_disallowed(self):
        copy = self.put(self.case, "outside file")
        self.put(self.install, "outside file")
        self.refuse()
        copy.unlink()
        copy = self.put(self.upper, "inside file")
        self.put(self.install, "inside file")
        copy.chmod(0)
        try:
            self.refuse(errno.EACCES)
        finally:
            copy.chmod(0o600)

    def test_missing_invalid_or_symlink_receipt_no_allowance(self):
        self.put(self.upper, "ordinary pair")
        self.put(self.install, "ordinary pair")
        receipt = self.receipt.read_bytes()
        outside = self.protected / "authored-marker"
        outside.write_bytes(receipt)
        self.receipt.unlink()
        self.refuse(allowance=False)
        self.receipt.write_text("source=unapproved")
        self.refuse(allowance=False)
        self.receipt.unlink()
        self.receipt.symlink_to(outside)
        self.refuse(allowance=False)
        self.assertEqual(outside.read_bytes(), receipt)

    def test_wrong_root_pin_or_symlinked_install_root_gives_no_allowance(self):
        self.put(self.upper, "ordinary pair")
        self.put(self.install, "ordinary pair")
        self.pin = self.pin[0], self.pin[1] + 1
        self.refuse(allowance=False)
        self.pin = self.pin[0], self.pin[1] - 1
        renamed = self.install.with_name("renamed-original")
        self.install.rename(renamed)
        self.install.symlink_to(renamed, target_is_directory=True)
        self.refuse(allowance=False)

    def test_full_survey_reports_next_refusal_and_counts_without_names(self):
        upper = self.put(self.upper, "A distinctive paired path")
        self.put(self.install, upper.name)
        fifo = self.upper / "Z-distinctive-fifo"
        os.mkfifo(fifo)
        code, report = self.cli()
        self.assertEqual(code, 1)
        self.assertEqual((report["entries"], report["space_entries"], report["counts_complete"]), (3, 1, False))
        self.assertEqual(report["refusal"], {"errno": errno.EINVAL, "kind": "fifo",
                                             "owner_matches": True, "scope": "game-upper"})
        self.assertNotIn("distinctive", json.dumps(report))
        self.assertTrue(upper.exists() and fifo.exists())
        with self.assertRaises(cleanup.CleanupFailure) as refused:
            self.call_cleanup()
        self.assertEqual(refused.exception.space_entries, 1)
        self.assertTrue(upper.exists())
        fifo.unlink()
        work = self.case / "game-work/work"
        work.mkdir(parents=True)
        work.chmod(0)
        try:
            code, report = self.cli()
            self.assertEqual(code, 0)
            self.assertEqual((report["space_entries"], report["counts_complete"], report["work_state"]),
                             (1, False, "mode_zero"))
            self.assertEqual(work.stat().st_mode & 0o777, 0)
        finally:
            work.chmod(0o700)

    def test_live_private_count_failure_prevents_removal(self):
        upper = self.put(self.upper, "ordinary pair")
        self.put(self.install, "ordinary pair")
        def unavailable(count):
            self.assertEqual(count, 1)
            raise OSError("private report unavailable")
        with self.assertRaises(OSError):
            self.call_cleanup(unavailable)
        self.assertTrue(upper.exists())


if __name__ == "__main__":
    unittest.main()
