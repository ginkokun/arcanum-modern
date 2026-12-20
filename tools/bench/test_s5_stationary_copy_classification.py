"""Asset-free checks of the standalone retained-copy classification."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

import deck_copy_tree as copies


class StationaryCopy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.original = root / "approved-original"
        self.retained = root / "quarantined" / "modules"
        self.install = root / "install"
        self.archive = root / "package.zip"
        self.stamp = 1920000000
        self.slot = "Slot0001"
        self.world = self.retained / "Arcanum/WorldUpdates"
        self.backup = self.world / f"before-{self.slot}-{self.stamp}-1"
        self.saved_package = self.backup / "example.pack-2"
        rows = []
        for suffix in (".bmp", ".tfai", ".tfaf", " authored.gsi"):
            name = self.slot + suffix
            data = suffix.encode()
            rel = f"modules/Arcanum/{name}"
            self.put(self.original / rel, data)
            self.put(self.retained / "Arcanum" / name, data)
            self.put(self.backup / name, data)
            rows.append(f"{hashlib.sha256(data).hexdigest()}  {rel}\n")
        receipt = self.put(self.original / "SHA256SUMS", "".join(rows).encode())
        self.approved = copies.sha(receipt)
        self.backup_readme = self.put(
            self.backup / "README.txt",
            ("Renaissance pre-update backup\nModule directory: ./Modules/Arcanum\n"
             f"Loaded slot: {self.slot}\nCreated: {self.stamp}\n" + copies.README_TAIL).encode())
        self.log = self.put(self.world / "updates.log",
                            (f"{self.stamp}\t{self.slot}\t\t\tbackup\t"
                             f"./Modules/Arcanum/Save/WorldUpdates/{self.backup.name}\n").encode())
        manifest = {"format": "renaissance-world-update", "format_version": 1,
                    "package_id": "example.pack", "version": "2", "revision": 2, "module": "Arcanum",
                    "resources": [],
                    "operations": [{"id": "safe-op", "revision": 2, "kind": "global",
                                    "field": "global_var", "index": 10,
                                    "before": [0, 0, 0], "after": [1, 0, 0]}]}
        package = self.install / copies.WORLD / "example.pack/2"
        self.put(package / "manifest.json", json.dumps(manifest).encode())
        runtime = copies.package_compiler().compile_manifest(manifest, package)
        self.put(package / "runtime.rwp", runtime)
        self.put(self.saved_package / "runtime.rwp", runtime)
        self.put(self.install / copies.WORLD / "bundled.mes", b"{0}{example.pack/2}\n")
        members = [self.install / copies.WORLD / "bundled.mes", package / "manifest.json", package / "runtime.rwp"]
        with ZipFile(self.archive, "w") as archive:
            hashes = {}
            for file in members:
                name = file.relative_to(self.install).as_posix()
                archive.write(file, name)
                hashes[name] = copies.sha(file)
            archive.writestr("ArcanumModern/manifest.json", json.dumps({"sha256": hashes}))
        self.candidate_sha = copies.sha(self.archive)

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def classify(self, *, candidate_sha=None, approved=None, started=None, finished=None):
        return copies.classify_stationary_copy(
            self.original, self.retained, self.install, self.archive,
            self.candidate_sha if candidate_sha is None else candidate_sha,
            self.stamp - 1 if started is None else started, self.stamp + 1 if finished is None else finished,
            self.approved if approved is None else approved)

    def reject(self, reason, **kwargs):
        result = self.classify(**kwargs)
        self.assertFalse(result["valid"], result)
        self.assertEqual(result["reason"], reason)
        self.assertNotIn(self.slot, json.dumps(result))
        self.assertNotIn(str(self.retained), json.dumps(result))

    def test_backup_only_matches_legacy_proof_without_creating_manifest(self):
        manifest = self.retained.parent / "SHA256SUMS"
        before = {path: copies.sha(self.retained / path) for path in copies.tree(self.retained)[0]}
        result = self.classify()
        self.assertTrue(result["valid"], result)
        self.assertTrue(result["original_verified"])
        self.assertTrue(result["backup"])
        self.assertEqual(result["pinned_copied"], 4)
        self.assertEqual(result["generated_files"], 7)
        self.assertEqual(result["active_packages"], 1)
        self.assertEqual(result["recorded_operations"], 0)
        self.assertEqual(result["matched_overlay_members"], 3)
        self.assertFalse(manifest.exists())
        self.assertEqual({path: copies.sha(self.retained / path) for path in copies.tree(self.retained)[0]},
                         before)
        # Only the test writes this manufactured comparison input. The original
        # entry point still insists on the root manifest; the classifier does not.
        args = (self.original, self.retained.parent, self.install, self.archive, self.candidate_sha,
                self.stamp - 1, self.stamp + 1, self.approved)
        self.assertEqual(copies.verify(*args)["reason"], "required_file_missing")
        manifest.write_bytes((self.original / "SHA256SUMS").read_bytes())
        self.assertEqual(copies.verify(*args), result)
        manifest.write_bytes(b"not trusted metadata")
        self.assertEqual(copies.verify(*args)["reason"], "copied_manifest_changed")
        self.assertEqual(self.classify(), result)
        self.assertEqual(manifest.read_bytes(), b"not trusted metadata")

    def test_missing_readme_and_extra_member(self):
        payload = self.backup_readme.read_bytes()
        self.backup_readme.unlink()
        self.reject("unexpected_or_missing_backup_members")
        self.backup_readme.write_bytes(payload)
        self.put(self.backup / "unapproved", b"unapproved")
        self.reject("unexpected_or_missing_backup_members")

    def test_wrong_slot_or_attempt_time(self):
        self.reject("worldupdates_time_outside_attempt", started=self.stamp + 1)
        renamed = self.backup.with_name(f"before-Slot0002-{self.stamp}-1")
        self.backup.rename(renamed)
        self.reject("wrong_backup_slot_or_name")
        renamed.rename(self.backup)
        self.log.write_text(self.log.read_text().replace(str(self.stamp), str(self.stamp + 2), 1))
        self.reject("worldupdates_time_outside_attempt")

    def test_failed_or_conflicting_operation(self):
        backup_line = self.log.read_text()
        for outcome in ("failed", "conflict"):
            with self.subTest(outcome=outcome):
                self.log.write_text(backup_line + f"{self.stamp}\t{self.slot}\texample.pack\tsafe-op\t{outcome}\tDetail\n")
                self.reject("worldupdates_failed_or_conflicting_operation")

    def test_original_and_candidate_pins_and_active_pack_are_not_optional(self):
        self.reject("unapproved_fixture_manifest", approved="0" * 64)
        self.reject("unverified_candidate_zip", candidate_sha="0" * 64)
        earlier = self.saved_package.with_name("example.pack-1")
        self.saved_package.rename(earlier)
        self.reject("unexpected_or_missing_backup_members")
        earlier.rename(self.saved_package)
        (self.saved_package / "runtime.rwp").write_bytes(b"wrong runtime")
        self.reject("backup_content_digest_mismatch")

    def test_original_slot_and_retained_copy_are_rehashed(self):
        relative = f"modules/Arcanum/{self.slot}.tfai"
        original_file = self.original / relative
        valid = original_file.read_bytes()
        original_file.write_bytes(b"different original")
        self.reject("original_fixture_digest_mismatch")
        original_file.write_bytes(valid)
        retained_file = self.retained / "Arcanum" / original_file.name
        retained_file.write_bytes(b"different copied slot")
        self.reject("copied_slot_missing_or_changed")
        retained_file.unlink()
        retained_file.symlink_to(original_file)
        self.reject("non_regular_or_linked_file")


if __name__ == "__main__":
    unittest.main()
