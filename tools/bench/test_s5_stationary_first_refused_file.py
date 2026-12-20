"""Asset-free tests for metadata-only classification of the first refusal."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import s5_stationary_cleanup_diagnostics as diag


class FirstRefusedFile(unittest.TestCase):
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
        self.install = home / "approved-original"
        self.install.mkdir(mode=0o700)
        self.protected = home / "protected-install-source"
        self.protected.mkdir()
        self.receipt = self.install / ".ard-test-install"
        self.receipt.write_text(f"source={self.protected}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        pin = self.install.stat()
        self.pin = pin.st_dev, pin.st_ino
        self.start = 1_700_000_000_000_000_000
        self.stop = self.start + 60_000_000_000
        self.world = Path("ArcanumModern/world-updates/authored-package")
        self.parent = self.case / "game-upper" / self.world / "2/proto"
        self.leaf = "123456 - First authored.pro"

    def regular(self, path, size=1, stamp=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        tick = self.start if stamp is None else stamp
        os.utime(path, ns=(tick, tick))
        return path

    def cli(self, *, extra=(), result=0, start=None, stop=None):
        flags = [self.name, "--classify-first-refused-file", "--approved-install-root", str(self.install),
                 "--install-identity", f"{self.pin[0]}:{self.pin[1]}",
                 "--protected-source-root", str(self.protected),
                 "--container-start-ns", str(self.start if start is None else start),
                 "--container-stop-ns", str(self.stop if stop is None else stop), *extra]
        with patch.object(diag, "DECK_TEST_ROOT", self.root), patch.object(diag, "private_parent"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(diag.main(flags), result)
        raw = out.getvalue()
        for private in (self.leaf, "authored-package", str(self.case), str(self.install)):
            self.assertNotIn(private, raw)
        return json.loads(raw)

    def test_metadata_only_first_refused_parent_and_other_revision(self):
        adopted = self.regular(self.parent / "000001 - matched.pro")
        self.regular(self.install / self.world / "2/proto" / adopted.name)
        first = self.regular(self.parent / self.leaf, size=1025, stamp=self.stop)
        self.regular(self.install / self.world / "1/proto" / self.leaf)
        self.regular(self.parent / "900007 - later  refusal.pro", size=66_000, stamp=self.stop + 2_000_000_000)
        (self.parent / "link").symlink_to(self.protected)
        self.regular(self.parent / "included-dir" / "only-in-child")
        real_open = os.open

        def check_open(path, flags, *args, **kwargs):
            self.assertTrue(flags & os.O_NOFOLLOW)
            self.assertTrue(flags & os.O_DIRECTORY or path == ".ard-test-install")
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
            return real_open(path, flags, *args, **kwargs)

        before = first.lstat()
        with patch.object(os, "open", side_effect=check_open):
            report = self.cli()
        after = first.lstat()
        self.assertEqual((after.st_mtime_ns, after.st_ctime_ns, after.st_size), (before.st_mtime_ns, before.st_ctime_ns, before.st_size))
        self.assertTrue(report["prototype_name"])
        self.assertEqual(report["spaces"], 3)
        self.assertFalse(any(report[name] for name in ("leading_space", "trailing_space", "double_space")))
        for key in ("parent_named_proto", "parent_below_world_update_revision", "mtime_in_container_window",
                    "owner_matches_copy", "device_matches_copy", "same_file_in_other_install_revision_proto"):
            self.assertIs(report[key], True, key)
        self.assertIs(report["same_relative_entry_in_install"], False)
        self.assertEqual(report["depth"], 7)
        self.assertEqual(report["size_bucket_bytes"], "1025_to_16384")
        counts = report["parent_counts"]
        self.assertEqual((counts["entries"], counts["prototype_names"], counts["names_with_space"]), (5, 3, 3))
        self.assertEqual({key: value for key, value in counts["kinds"].items() if value},
                         {"file": 3, "directory": 1, "symlink": 1})

    def test_other_revision_only_same_package_exact_path_and_nofollow(self):
        self.regular(self.parent / self.leaf)
        outside = self.regular(self.protected / self.leaf)
        (self.install / self.world).mkdir(parents=True)
        (self.install / self.world / "3").symlink_to(self.protected)
        stub = self.install / self.world / "4/proto"
        stub.parent.mkdir()
        stub.symlink_to(self.protected)
        stub = self.install / self.world / "5/proto"
        stub.mkdir(parents=True)
        (stub / self.leaf).symlink_to(outside)
        self.regular(self.install / self.world / "6/objects" / self.leaf)
        self.regular(self.install / self.world.parent / "different-package/1/proto" / self.leaf)
        self.regular(self.install / self.world / "7/proto" / self.leaf.lower())
        same_revision = self.install / self.world / "2/proto"
        same_revision.mkdir(parents=True)
        (same_revision / self.leaf).symlink_to(outside)
        result = self.cli()
        self.assertFalse(result["same_file_in_other_install_revision_proto"])
        self.assertTrue(result["same_relative_entry_in_install"])  # Leaf lstat, not its target.
        self.regular(self.install / self.world / "8/proto" / self.leaf)
        self.assertTrue(self.cli()["same_file_in_other_install_revision_proto"])

    def test_nonstock_shape_space_bucket_and_timestamp(self):
        odd = self.case / "game-upper" / "other" / "  Non-prototype entry "
        self.regular(odd, size=0, stamp=self.start - 2_000_000_000)
        report = self.cli()
        self.assertFalse(any(report[name] for name in ("prototype_name", "parent_named_proto",
                         "parent_below_world_update_revision", "mtime_in_container_window")))
        self.assertTrue(all(report[name] for name in ("leading_space", "trailing_space", "double_space")))
        self.assertEqual(report["depth"], 3)
        self.assertEqual(report["size_bucket_bytes"], "zero")
        self.assertEqual([diag._bucket(n) for n in (1, 1024, 1025, 16384, 16385, 65536, 65537)],
                         ["1_to_1024"] * 2 + ["1025_to_16384"] * 2 + ["16385_to_65536"] * 2 + ["over_65536"])

    def test_refusal_order_never_skips_an_earlier_symlink(self):
        self.regular(self.parent / self.leaf)
        (self.parent / "000000 - earlier.pro").symlink_to(self.protected)
        self.assertEqual(self.cli(result=1), {"ok": False, "errno": errno.EINVAL})
        self.assertTrue((self.parent / self.leaf).is_file())

    def test_bad_receipt_identity_or_window_and_no_target(self):
        self.assertEqual(self.cli(result=1), {"ok": False, "errno": errno.ENOENT})
        self.regular(self.parent / self.leaf)
        self.assertEqual(self.cli(result=1, start=self.stop), {"ok": False, "errno": errno.EINVAL})
        self.assertEqual(self.cli(result=1, stop="not-a-time"), {"ok": False, "errno": errno.EINVAL})
        self.assertEqual(self.cli(result=1, extra=("--install-identity", "0:1")), {"ok": False, "errno": errno.EPERM})
        self.receipt.write_text("invalid receipt\n")
        self.assertEqual(self.cli(result=1), {"ok": False, "errno": errno.EPERM})

    def test_lower_symlink_ancestor_never_matches_target(self):
        self.regular(self.parent / self.leaf)
        self.regular(self.protected / "proto" / self.leaf)
        (self.install / self.world).mkdir(parents=True)
        (self.install / self.world / "2").symlink_to(self.protected)
        self.assertFalse(self.cli()["same_relative_entry_in_install"])

    def test_revision_root_refusal_still_checks_other_revision_proto(self):
        self.regular(self.parent.parent / self.leaf)
        self.regular(self.install / self.world / "1/proto" / self.leaf)
        report = self.cli()
        self.assertFalse(report["parent_below_world_update_revision"])
        self.assertFalse(report["parent_named_proto"])
        self.assertTrue(report["same_file_in_other_install_revision_proto"])
        self.assertEqual(report["depth"], 6)
        self.assertFalse(diag._proto_leaf("123456 - One\nTwo.pro"))

    def test_parent_under_revision_and_mode_scope_independent(self):
        self.regular(self.parent.parent / "layer" / "proto" / self.leaf)
        report = self.cli()
        self.assertTrue(report["parent_below_world_update_revision"])
        self.assertTrue(report["parent_named_proto"])
        self.assertEqual(report["depth"], 8)


if __name__ == "__main__":
    unittest.main()
