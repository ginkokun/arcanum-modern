import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from s5_stationary import Blocked, Result
from s5_stationary_mountinfo import OverlayUpperMismatch, verify_mountinfo


def escape(path):
    return str(path).replace("\\", r"\134").replace(" ", r"\040")


class MountinfoTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name).resolve() / "with space"
        self.run.mkdir()
        (self.run / "game-upper").mkdir()
        (self.run / "game-work").mkdir()
        (self.run / "modules").mkdir()
        self.install = self.run.parent / "install with space"
        self.install.mkdir()
        self.runtime = {"/proc": ("proc", "proc", "/"), "/dev/zero": ("devtmpfs", "dev", "/zero")}
        self.rows = [
            "19 11 0:42 / / ro,relatime - overlay overlay rw",
            ("20 19 0:43 / /game rw,relatime - overlay overlay "
             f"rw,lowerdir={escape(self.install)},upperdir={escape(self.run/'game-upper')},"
             f"workdir={escape(self.run/'game-work')}"),
            "21 19 8:1 /scratch/modules /private/modules rw,relatime - ext4 /dev/sda1 rw",
            "22 19 0:45 / /tmp rw,nosuid,nodev,noexec,relatime - tmpfs tmpfs rw,size=16384k",
            "23 19 0:46 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw",
            "24 19 0:47 /zero /dev/zero rw,nosuid - devtmpfs dev rw",
            "25 19 8:1 /scratch/store /store ro,relatime - ext4 /dev/sda1 rw",
        ]

    def check(self, table=None, **options):
        own = (self.run / "modules").lstat()
        options.setdefault("modules_identity", (own.st_dev, own.st_ino))
        verify_mountinfo("\n".join(self.rows) if table is None else table,
                         run=self.run, install=self.install,
                         runtime_writable=self.runtime, **options)

    def refused(self, table=None, **options):
        with self.assertRaises(Blocked) as blocked:
            self.check(table, **options)
        self.assertEqual(blocked.exception.args, (Result.PREFLIGHT,))

    def test_correct_table_and_escaped_spaces(self):
        self.check()

    def test_overlay_paths_are_exact_options(self):
        valid = self.rows[1]
        for key in ("lowerdir", "upperdir", "workdir"):
            for value in ("", f"{key}=/elsewhere"):
                with self.subTest(key=key, value=value):
                    parts = valid.split(",")
                    self.rows[1] = ",".join(value if entry.startswith(key+"=") else entry
                                            for entry in parts
                                            if value or not entry.startswith(key+"="))
                    self.refused()

    def test_overlay_cannot_stack_additional_lower_directories(self):
        valid = self.rows[1]
        lower = f"lowerdir={escape(self.install)}"
        for option in (lower+":/second", lower+r"\072/second",
                       lower+",lowerdir=/second", lower+",lowerdir+=/second",
                       lower+",datadir+=/second"):
            with self.subTest(option=option):
                self.rows[1] = valid.replace(lower, option)
                self.refused()

    def test_install_path_cannot_be_a_symlink(self):
        real = self.install
        self.install = real.parent / "alias"
        self.install.symlink_to(real, target_is_directory=True)
        self.rows[1] = self.rows[1].replace(escape(real), escape(self.install))
        self.refused()

    def test_overlay_exposes_root_not_subtree(self):
        self.rows[1] = self.rows[1].replace("0:43 / /game", "0:43 /subdir /game")
        self.refused()

    def test_wrong_upper_reason_requires_every_other_kernel_check(self):
        self.rows[1] = self.rows[1].replace(escape(self.run / "game-upper"),
                                           escape(self.run / "wrong-upper"))
        with self.assertRaises(OverlayUpperMismatch) as wrong:
            self.check()
        self.assertEqual(wrong.exception.result, Result.PREFLIGHT)
        self.assertEqual(wrong.exception.args, (Result.PREFLIGHT,))
        self.rows[-1] = self.rows[-1].replace("ro,relatime", "rw,relatime")
        with self.assertRaises(Blocked) as unrelated:
            self.check()
        self.assertIs(type(unrelated.exception), Blocked)

    def test_duplicate_game_mount(self):
        self.rows.append(self.rows[1].replace("20 ", "26 ", 1))
        self.refused()

    def test_extra_writable_bind(self):
        self.rows[-1] = self.rows[-1].replace("ro,relatime", "rw,relatime")
        self.refused()

    def test_runtime_identity_must_match(self):
        self.rows[-2] = self.rows[-2].replace("devtmpfs dev", "devtmpfs other")
        self.refused()

    def test_runtime_root_must_match(self):
        self.rows[-2] = self.rows[-2].replace("/zero /dev/zero", "/different /dev/zero")
        self.refused()

    def test_modules_mount_identity_must_match(self):
        own = (self.run / "modules").lstat()
        self.refused(modules_identity=(own.st_dev + 1, own.st_ino))
        self.refused(modules_identity=(own.st_dev, own.st_ino + 1))

    def test_modules_root_cannot_be_a_symlink(self):
        other = self.run.parent / "other-modules"
        other.mkdir()
        (self.run / "modules").rmdir()
        (self.run / "modules").symlink_to(other, target_is_directory=True)
        same = other.stat()
        self.refused(modules_identity=(same.st_dev, same.st_ino))

    def test_userspace_overlay(self):
        self.rows[1] = self.rows[1].replace("- overlay overlay", "- fuse-overlayfs overlay")
        self.refused()

    def test_root_must_be_readonly(self):
        self.rows[0] = self.rows[0].replace("ro,relatime", "rw,relatime")
        self.refused()

    def test_owned_directory_not_symlink(self):
        replacement = self.run.parent / "elsewhere"
        replacement.mkdir()
        (self.run / "game-upper").rmdir()
        (self.run / "game-upper").symlink_to(replacement, target_is_directory=True)
        self.refused()

    def test_owned_directory_owner_must_match(self):
        self.refused(uid=os.getuid()+1)

    def test_tmpfs_protection_and_size(self):
        original = self.rows[3]
        for old, new in ((",noexec", ""), (",nosuid", ""), (",nodev", ""),
                         ("16384k", "32768k"), ("tmpfs tmpfs", "tmpfs unknown")):
            with self.subTest(old=old):
                self.rows[3] = original.replace(old, new)
                self.refused()

    def test_tmpfs_requires_kernel_filesystem_type(self):
        self.rows[3] = self.rows[3].replace("- tmpfs tmpfs ", "- ramfs tmpfs ")
        self.refused()

    def test_tmpfs_requires_reported_kernel_size(self):
        self.rows[3] = self.rows[3].replace(",size=16384k", "")
        self.refused()

    def test_tmpfs_exact_size_units(self):
        normal = self.rows[3]
        for size in ("16777216", "16384k", "16384K", "16m", "16M"):
            with self.subTest(size=size):
                self.rows[3] = normal.replace("16384k", size)
                self.check()
        for size in ("16777215", "16777217", "16385k", "32m", "16.0m", "16mb", ""):
            with self.subTest(size=size):
                self.rows[3] = normal.replace("16384k", size)
                self.refused()

    def test_tmpfs_kernel_option_allowlist_and_propagation(self):
        normal = self.rows[3]
        for option in ("exec", "suid", "dev", "rprivate", "tmpcopyup", "unlisted"):
            with self.subTest(vfs=option):
                self.rows[3] = normal.replace("relatime - ", f"relatime,{option} - ")
                self.refused()
        for option in ("shared:1", "master:2", "propagate_from:3", "unbindable", "unlisted"):
            with self.subTest(propagation=option):
                self.rows[3] = normal.replace("relatime - ", f"relatime {option} - ")
                self.refused()
        for allowed in ("uid=1000", "gid=1000", "inode64", "huge=advise",
                        "uid=1000,gid=1000,inode64,huge=advise"):
            with self.subTest(observed=allowed):
                self.rows[3] = normal + f",{allowed}"
                self.check()
        for option in ("size=16384k", "exec", "tmpcopyup", "unlisted=1", "uid=0", "gid=0",
                       "inode64=1", "huge=always"):
            with self.subTest(superblock=option):
                self.rows[3] = normal + f",{option}"
                self.refused()
        self.rows[3] = normal
        self.rows.append(normal.replace("22 ", "26 ", 1))
        self.refused()

    def test_missing_or_malformed_table_and_option(self):
        for table in ("", "19 11 0:42 / / ro", "\n".join(self.rows)+"\n ",
                      "\n".join(self.rows).replace("16384k", r"\junk"),
                      "\n".join(self.rows).replace("16384k", "16384k,size=16384k")):
            with self.subTest(table=table):
                self.refused(table)


if __name__ == "__main__":
    unittest.main()
