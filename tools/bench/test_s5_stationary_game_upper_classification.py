"""Asset-free immediate upper-layer metadata classification."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_stationary_cleanup_diagnostics as diag


class GameUpperClassification(unittest.TestCase):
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
        pin = self.install.stat()
        self.identity = pin.st_dev, pin.st_ino

    def classify(self, name=None, install=None, identity=None):
        return diag.classify_named_game_upper(
            self.root, self.name if name is None else name,
            str(self.install) if install is None else install,
            self.identity if identity is None else identity)

    def test_exact_immediate_metadata_whiteouts_and_no_raw_names_in_report(self):
        (self.upper / "is-accepted.txt").touch()
        (self.upper / "line-link").symlink_to("/missing")
        (self.upper / "two words").mkdir()
        (self.upper / "two words" / "never read this").touch()
        raw = os.fsdecode(b"opaque-\xff")
        for name in ("Кирилиця", "plus+tilde~", "marked name", "other+device"):
            (self.upper / name).touch()
        os.mkfifo(self.upper / "bad\tcontrol")
        (self.install / "Кирилиця").touch()
        try:
            (self.upper / raw).touch()
            (self.install / raw).touch()
            synthetic_raw = False
        except OSError as error:
            if error.errno != errno.EILSEQ:
                raise
            # APFS refuses non-UTF-8 names; Linux exercises the real inode.
            synthetic_raw = True
        (self.install / "two words").symlink_to("/missing")

        stat_now, open_now, list_now = os.stat, os.open, os.listdir
        seen_upper, seen_install, listed = [], [], []
        upper_inode = self.upper.stat().st_ino
        install_inode = self.identity[1]

        def metadata(name, *args, **kwargs):
            dir_fd = kwargs.get("dir_fd")
            parent = os.fstat(dir_fd).st_ino if dir_fd is not None else None
            if parent == upper_inode:
                self.assertIs(kwargs.get("follow_symlinks"), False)
                seen_upper.append(name)
                if name in ("marked name", "other+device"):
                    minor = 0 if name == "marked name" else 3
                    return SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=os.makedev(0, minor),
                                           st_uid=os.getuid() + bool(minor))
            if parent == install_inode:
                self.assertIs(kwargs.get("follow_symlinks"), False)
                seen_install.append(os.fsencode(name))
            if synthetic_raw and name == raw and parent in (upper_inode, install_inode):
                return SimpleNamespace(st_mode=stat.S_IFREG, st_uid=os.getuid())
            return stat_now(name, *args, **kwargs)

        def open_directory(path, flags, *args, **kwargs):
            self.assertTrue(flags & os.O_DIRECTORY)
            self.assertTrue(flags & os.O_NOFOLLOW)
            return open_now(path, flags, *args, **kwargs)

        def list_upper(fd):
            self.assertEqual(os.fstat(fd).st_ino, upper_inode)
            listed.append(fd)
            listed_names = list_now(fd)
            if synthetic_raw and raw not in listed_names:
                listed_names.append(raw)
            return listed_names

        with patch.object(os, "stat", side_effect=metadata), patch.object(os, "open", side_effect=open_directory), \
                patch.object(os, "listdir", side_effect=list_upper), \
                patch("builtins.open", side_effect=AssertionError("content read")), \
                patch.object(os, "chmod", side_effect=AssertionError("mode write")):
            report = self.classify()
        self.assertEqual(len(listed), 1)
        self.assertEqual(len(seen_upper), len(set(seen_upper)))
        self.assertEqual(len(seen_upper), 9)
        self.assertEqual(set(seen_install), {os.fsencode(name) for name in seen_upper} -
                         {b"is-accepted.txt", b"line-link"})
        self.assertEqual(len(seen_install), 7)
        self.assertEqual((report["entries"], report["accepted"], report["rejected"]), (9, 2, 7))
        accepted, rejected = report["accepted_counts"], report["rejected_counts"]
        self.assertEqual(accepted["kind"], {"file": 1, "directory": 0, "symlink": 1,
                         "character_device_0_0": 0, "other_character_device": 0, "other": 0})
        self.assertEqual(accepted["owner_matches"], {"yes": 2, "no": 0})
        self.assertEqual(rejected["kind"], {"file": 3, "directory": 1, "symlink": 0,
                         "character_device_0_0": 1, "other_character_device": 1, "other": 1})
        self.assertEqual(rejected["owner_matches"], {"yes": 6, "no": 1})
        self.assertEqual(rejected["present_in_install"], {"yes": 3, "no": 4})
        self.assertEqual(rejected["character_class"], {"space": 2, "non_ascii_utf8": 1,
                         "undecodable_bytes": 1, "control": 1, "other_ascii_punctuation": 2})
        self.assertEqual(rejected["ascii_punctuation"], ["+", "~"])
        emitted = json.dumps(report)
        for forbidden in (*seen_upper, str(self.root), str(self.install)):
            self.assertNotIn(forbidden, emitted)

    def test_wrong_name_symlink_parent_upper_and_install_or_wrong_pin(self):
        for name in (str(self.case), "../positive", "wrong/positive", self.name.replace("positive", "negative")):
            with self.subTest(name=name), patch.object(os, "listdir") as listing, self.assertRaises(RuntimeError):
                self.classify(name=name)
            listing.assert_not_called()
        linked_parent = self.root / "S5-mount-fixture-linked"
        linked_parent.symlink_to(self.case.parent, target_is_directory=True)
        linked_install = self.install.with_name("linked-install")
        linked_install.symlink_to(self.install, target_is_directory=True)
        with patch.object(os, "listdir") as listing:
            with self.assertRaises(RuntimeError):
                self.classify(name=f"{linked_parent.name}/positive")
            with self.assertRaises(RuntimeError):
                self.classify(install=str(linked_install))
            with self.assertRaises(RuntimeError):
                self.classify(identity=(self.identity[0], self.identity[1] + 1))
            self.upper.rmdir()
            self.upper.symlink_to(self.install, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                self.classify()
            listing.assert_not_called()

    def test_cli_classification_uses_fixed_root_and_reports_only_counts_or_errno(self):
        args = [self.name, "--classify-game-upper", "--approved-install-root", str(self.install),
                "--install-identity", f"{self.identity[0]}:{self.identity[1]}"]
        (self.upper / "distinctive rejected name").touch()
        with patch.object(diag, "DECK_TEST_ROOT", self.root), patch.object(diag, "private_parent") as checked:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(diag.main(args), 0)
            checked.assert_called_once_with(self.root)
            self.assertEqual(json.loads(out.getvalue())["rejected"], 1)
            self.assertNotIn("distinctive", out.getvalue())
            args[-1] = f"{self.identity[0]}:{self.identity[1] + 1}"
            with contextlib.redirect_stdout(io.StringIO()) as refused:
                self.assertEqual(diag.main(args), 1)
            self.assertEqual(json.loads(refused.getvalue()), {"ok": False, "errno": errno.ESTALE})


if __name__ == "__main__":
    unittest.main()
