"""Asset-free checks for the historical read-only Current-name survey."""

import contextlib
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import s5_stationary_cleanup_diagnostics as diag


class ApprovedCurrentSurvey(unittest.TestCase):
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
        self.current = self.upper / "modules/AuthoredModule/Save/Current"
        self.install = home / "approved-original"
        self.install.mkdir(mode=0o700)
        self.protected = home / "protected-install-source"
        self.protected.mkdir()
        self.receipt = self.install / ".ard-test-install"
        self.receipt.write_text(f"source={self.protected}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        pin = self.install.stat()
        self.pin = pin.st_dev, pin.st_ino
        self.fixture = home / "approved-original-fixture"
        self.fixture.mkdir(mode=0o700)
        self.manifest = self.fixture / "SHA256SUMS"
        self.expected_manifest = "".join(
            f"{'0' * 64}  modules/AuthoredModule/00000001{extension}\n"
            for extension in (".tfaf", ".tfai", ".gsi", ".bmp")).encode()
        # Deliberately do not create any of the listed game-save payloads.
        self.manifest.write_bytes(self.expected_manifest)

    def put(self, path, *, directory=False):
        if directory:
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic only")
        return path

    def cli(self, *, mode="--survey-approved-current", fixture=None, expected=0, pinned=None):
        flags = [self.name, mode, "--approved-install-root", str(self.install),
                 "--install-identity", f"{self.pin[0]}:{self.pin[1]}",
                 "--protected-source-root", str(self.protected)]
        if mode == "--survey-approved-current":
            flags += ["--approved-fixture-root", str(self.fixture if fixture is None else fixture)]
        digest = hashlib.sha256(self.expected_manifest if pinned is None else pinned).hexdigest()
        with patch.object(diag.guard, "APPROVED_FIXTURE", digest), \
                patch.object(diag, "DECK_TEST_ROOT", self.root), patch.object(diag, "private_parent"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(diag.main(flags), expected)
        raw = out.getvalue()
        for private in (str(self.case), str(self.install), str(self.fixture), "AuthoredModule", "Map Room", "Secret save"):
            self.assertNotIn(private, raw)
        return json.loads(raw)

    def test_exact_current_anchored_file_and_old_install_rule(self):
        self.put(self.current / "Secret save.dat")
        self.put(self.current / "MapRoom" / "LowerRoom", directory=True)
        self.put(self.current / "MapRoom" / "LowerRoom" / "ordinary.dat")
        self.put(self.upper / "before" / "stock space")
        self.put(self.install / "before" / "stock space")
        actual_open = os.open

        def verify_open(path, flags, *args, **kwargs):
            self.assertTrue(flags & os.O_NOFOLLOW)
            self.assertTrue(flags & os.O_DIRECTORY or path in (".ard-test-install", "SHA256SUMS"))
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
            return actual_open(path, flags, *args, **kwargs)

        with patch.object(os, "open", side_effect=verify_open):
            result = self.cli()
        self.assertTrue(result["counts_complete"])
        self.assertEqual((result["space_entries"], result["current_space_files"]), (2, 1))
        self.assertTrue(result["current_rule_active"])
        self.assertTrue((self.current / "MapRoom/LowerRoom/ordinary.dat").exists())

    def test_old_survey_still_refuses_current_only_space(self):
        self.put(self.current / "Secret save.dat")
        result = self.cli(mode="--survey-approved-spaces", expected=1)
        self.assertEqual(result["refusal"]["errno"], errno.EINVAL)
        self.assertNotIn("current_rule_active", result)

    def test_save_outside_current_other_module_wrong_case_and_bad_anchor(self):
        for relative in (
            "modules/AuthoredModule/Save/Secret save.dat",
            "modules/AuthoredModule/Save/Current-extra/Secret save.dat",
            "modules/Other/Save/Current/Secret save.dat",
            "modules/AuthoredModule/Save/current/Secret save.dat",
            "modules/AuthoredModule/save/Current/Secret save.dat",
            "Modules/AuthoredModule/Save/Current/Secret save.dat",
            "other/modules/AuthoredModule/Save/Current/Secret save.dat",
        ):
            with self.subTest(relative=relative):
                path = self.put(self.upper / relative)
                result = self.cli(expected=1)
                self.assertEqual(result["refusal"]["errno"], errno.EINVAL)
                self.assertEqual(result["current_space_files"], 0)
                path.unlink()
                while path.parent != self.upper:
                    path = path.parent
                    path.rmdir()

    def test_name_outside_space_class_and_spaced_symlink_refused(self):
        for name in ("bad\t name", "bad ~ name", "Пробний файл", " link spare"):
            with self.subTest(name=name):
                path = self.current / name
                if name == " link spare":
                    self.put(path.parent, directory=True)
                    path.symlink_to(self.protected)
                else:
                    self.put(path)
                result = self.cli(expected=1)
                self.assertEqual(result["refusal"]["errno"], errno.EINVAL)
                self.assertEqual(result["current_space_files"], 0)
                path.unlink()

    def test_spaced_directory_current_refused_with_fixed_metadata(self):
        leaf = self.put(self.current / "Map Room", directory=True)
        report = self.cli(expected=1)
        self.assertEqual(report["refusal"], {
            "errno": errno.EINVAL, "scope": "game-upper", "kind": "directory", "owner_matches": True,
        })
        self.assertEqual(report["current_space_files"], 0)
        self.assertTrue(leaf.is_dir())

    def test_deep_spaces_refused_even_with_install_match(self):
        relative = Path("modules/AuthoredModule/Save/Current/MapRoom/Secret save link")
        leaf = self.put(self.upper / relative)
        report = self.cli(expected=1)
        self.assertEqual(report["refusal"]["errno"], errno.EINVAL)
        self.assertEqual(report["current_space_files"], 0)
        self.assertTrue(leaf.is_file())
        self.put(self.install / relative)
        report = self.cli(expected=1)
        self.assertEqual(report["refusal"]["errno"], errno.EINVAL)
        self.assertEqual((report["space_entries"], report["current_space_files"]), (0, 0))

    def test_symlink_current_anchor_is_never_followed(self):
        self.put(self.current.parent, directory=True)
        self.put(self.protected / "Secret save.dat")
        self.current.symlink_to(self.protected)
        report = self.cli()
        self.assertEqual(report["current_space_files"], 0)
        self.assertTrue(self.current.is_symlink())

    def test_missing_forged_and_pinned_but_invalid_manifest(self):
        self.put(self.current / "Secret save.dat")
        self.manifest.unlink()
        self.assertFalse(self.cli(expected=1)["current_rule_active"])
        changed = self.expected_manifest.replace(b"AuthoredModule", b"Other")
        self.manifest.write_bytes(changed)
        self.assertFalse(self.cli(expected=1)["current_rule_active"])
        invalid = changed[:-40]
        self.manifest.write_bytes(invalid)
        self.assertFalse(self.cli(expected=1, pinned=invalid)["current_rule_active"])

    def test_manifest_symlink_and_case_inside_fixture_root_refused(self):
        self.put(self.current / "Secret save.dat")
        alternative = self.fixture / "copy"
        self.manifest.rename(alternative)
        self.manifest.symlink_to(alternative)
        self.assertFalse(self.cli(expected=1)["current_rule_active"])
        self.assertFalse(self.cli(fixture=self.case, expected=1)["current_rule_active"])

    def test_bad_lower_receipt_does_not_activate_current_rule(self):
        self.put(self.current / "Secret save.dat")
        self.receipt.unlink()
        result = self.cli(expected=1)
        self.assertFalse(result["current_rule_active"])
        self.assertFalse(result["space_rule_active"])


if __name__ == "__main__":
    unittest.main()
