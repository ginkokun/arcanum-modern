"""Asset-free source attestation, copied-backup structure and retained-copy CLI checks."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/bench"))

import deck_copy_tree as copies
import deck_check as driver
import deck_guard as guard


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.original = self.root / "source"
        self.copy = self.root / "retained"
        self.install = self.root / "install"
        self.archive = self.root / "candidate.zip"
        self.module = "Arcanum"
        self.slot = "Slot0001"
        self.world = self.copy / "modules/Arcanum/WorldUpdates"
        self.stamp = 1920000000
        self.backup = self.world / f"before-{self.slot}-{self.stamp}-1"
        self.installed = self.install / copies.WORLD / "example.pack/2"
        self.saved_package = self.backup / "example.pack-2"
        self.resource = "objects/map/sample.mob"
        self.slot_names = [self.slot + ext for ext in (".tfaf", ".tfai", " example.gsi", ".bmp")]
        lines = []
        for name in self.slot_names:
            path = self.put(self.original / "modules/Arcanum" / name, name.encode())
            lines.append(copies.sha(path) + "  " + path.relative_to(self.original).as_posix() + "\n")
        receipt = self.put(self.original / "SHA256SUMS", "".join(lines).encode())
        self.approved = copies.sha(receipt)
        shutil.copytree(self.original, self.copy)
        self.put(self.install / copies.WORLD / "bundled.mes", b"{0}{example.pack/2}\n")
        self.put(self.installed / self.resource, b"synthetic object")
        self.manifest = {"format": "renaissance-world-update", "format_version": 1, "package_id": "example.pack",
                         "version": "2", "revision": 2, "module": self.module,
                         "resources": [{"path": self.resource, "sha256": copies.sha(self.installed / self.resource)}],
                         "operations": [{"id": "safe-op", "revision": 2, "kind": "global", "field": "global_var",
                                         "index": 10, "before": [0, 0, 0], "after": [1, 0, 0]}]}
        self.write_package()
        for name in self.slot_names:
            self.put(self.backup / name, (self.original / "modules/Arcanum" / name).read_bytes())
        for name in ("runtime.rwp", self.resource):
            self.put(self.saved_package / name, (self.installed / name).read_bytes())
        self.write_provenance()
        self.write_zip()

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def write_package(self):
        self.put(self.installed / "manifest.json", json.dumps(self.manifest).encode())
        self.put(self.installed / "runtime.rwp", copies.package_compiler().compile_manifest(self.manifest, self.installed))

    def write_provenance(self, operation=True, log=True):
        self.put(self.backup / "README.txt",
                 (f"Renaissance pre-update backup\nModule directory: .\\Modules\\{self.module}\n"
                  f"Loaded slot: {self.slot}\nCreated: {self.stamp}\n" + copies.README_TAIL).encode())
        if log:
            line = (f"{self.stamp}\t{self.slot}\t\t\tbackup\t"
                    f".\\Modules\\{self.module}/Save/WorldUpdates/{self.backup.name}\n")
            if operation:
                line += f"{self.stamp}\t{self.slot}\texample.pack\tsafe-op\tapplied\tDone\n"
            self.put(self.world / "updates.log", line.encode())

    def write_zip(self, extras=None, *, revision=None):
        data = {copies.WORLD + "/bundled.mes": (self.install / copies.WORLD / "bundled.mes").read_bytes()}
        for name in ("runtime.rwp", "manifest.json", self.resource):
            data[f"{copies.WORLD}/example.pack/2/{name}"] = (self.installed / name).read_bytes()
        data.update(extras or {})
        with ZipFile(self.archive, "w") as archive:
            for name, blob in data.items():
                archive.writestr(name, blob)
            manifest = {"sha256": {name: copies.hashlib.sha256(blob).hexdigest() for name, blob in data.items()}}
            if revision is not None:
                manifest.update(revision=revision, working_tree_modified=False, includes_game_data=False)
            archive.writestr("ArcanumModern/manifest.json", json.dumps(manifest))
        self.zip_hash = copies.sha(self.archive)

    def verify(self, start=None, end=None, *, historical=False, zip_hash=None):
        return copies.verify(self.original, self.copy, self.install, self.archive, self.zip_hash if zip_hash is None else zip_hash,
                             self.stamp - 2 if start is None else start, self.stamp + 2 if end is None else end,
                             self.approved, historical=historical)

    def assert_invalid(self, reason):
        result = self.verify()
        self.assertFalse(result["valid"], result)
        self.assertEqual(result["reason"], reason)
        self.assertNotIn("Slot0001", json.dumps(result))
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_exact_slot_package_and_normalized_attempt(self):
        result = self.verify()
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["pinned_copied"], 4)
        self.assertEqual(result["generated_files"], 8)
        self.assertEqual(result["matched_overlay_members"], 4)
        self.assertEqual(result["recorded_operations"], 1)
        prior = self.backup
        self.stamp += 1
        self.backup = self.world / f"before-{self.slot}-{self.stamp}-2"
        prior.rename(self.backup)
        self.write_provenance()
        self.assertEqual(self.verify()["normalized"], result["normalized"])
        self.write_provenance(operation=False)
        self.assertNotEqual(self.verify()["normalized"], result["normalized"])

    def test_backup_requires_sibling_log(self):
        (self.world / "updates.log").unlink()
        self.assert_invalid("worldupdates_backup_log_missing")
        self.assertEqual(self.verify(historical=True)["reason"], "worldupdates_backup_log_missing")

    def test_live_pristine_copy_and_missing_historical_evidence(self):
        shutil.rmtree(self.world)
        self.assertTrue(self.verify()["valid"])
        self.assertFalse(self.verify()["backup"])
        self.assertEqual(self.verify(historical=True)["reason"], "historical_backup_missing")
        self.assertEqual(self.verify(historical=True, zip_hash="0" * 64)["reason"], "unverified_candidate_zip")

    def test_unknown_file_and_empty_directory(self):
        unexpected = self.put(self.saved_package / "objects" / "unknown.mob", b"unapproved")
        self.assert_invalid("unexpected_or_missing_backup_members")
        unexpected.unlink()
        (self.saved_package / "new-empty").mkdir()
        self.assert_invalid("unexpected_copy_directory")

    def test_wrong_package_revision_or_missing_file(self):
        self.saved_package.rename(self.backup / "example.pack-1")
        self.assert_invalid("unexpected_or_missing_backup_members")
        (self.backup / "example.pack-1").rename(self.saved_package)
        (self.saved_package / self.resource).unlink()
        self.assert_invalid("unexpected_or_missing_backup_members")

    def test_fixture_missing_and_changed(self):
        first = self.copy / "modules/Arcanum" / self.slot_names[0]
        first.write_bytes(b"modified")
        self.assert_invalid("copied_slot_missing_or_changed")
        first.unlink()
        self.assert_invalid("copied_slot_missing_or_changed")
        (self.original / "modules/Arcanum" / self.slot_names[0]).unlink()
        self.assert_invalid("unexpected_original_fixture_members")

    def test_changed_backup_originals_or_package_payload(self):
        path = self.backup / self.slot_names[0]
        valid = path.read_bytes()
        path.write_bytes(b"unexpected archive")
        self.assert_invalid("backup_content_digest_mismatch")
        path.write_bytes(valid)
        (self.saved_package / self.resource).write_bytes(b"same extension, different object")
        self.assert_invalid("backup_content_digest_mismatch")

    def test_link_special_and_noncanonical(self):
        target = self.saved_package / self.resource
        data = target.read_bytes()
        target.unlink()
        target.symlink_to(self.installed / self.resource)
        self.assert_invalid("non_regular_or_linked_file")
        target.unlink()
        os.link(self.installed / self.resource, target)
        self.assert_invalid("non_regular_or_linked_file")
        target.unlink()
        os.mkfifo(target)
        self.assert_invalid("non_regular_or_linked_file")
        target.unlink()
        target.write_bytes(data)
        self.world.rename(self.copy / "modules/Arcanum/Save")
        self.assert_invalid("unexpected_copy_file")

    def test_wrong_backup_slot_or_time(self):
        wrong = self.world / f"before-Slot0002-{self.stamp}-1"
        self.backup.rename(wrong)
        self.assert_invalid("wrong_backup_slot_or_name")
        wrong.rename(self.backup)
        report = self.verify(start=self.stamp + 1)
        self.assertEqual(report["reason"], "worldupdates_time_outside_attempt")

    def test_multiple_backups_and_bad_readme(self):
        second = self.world / f"before-{self.slot}-{self.stamp}-2"
        shutil.copytree(self.backup, second)
        self.assert_invalid("expected_one_worldupdates_backup")
        shutil.rmtree(second)
        (self.backup / "README.txt").write_text("wrong owner or template")
        self.assert_invalid("invalid_backup_readme")

    def test_log_cannot_conflict_use_unknowns_or_misaddress(self):
        out = self.world / "updates.log"
        good = out.read_text()
        for orig, replacement, reason in (
                ("\tbackup\t", "\tbackup\tblind/", "worldupdates_backup_log_mismatch"),
                ("\tsafe-op\t", "\tunknown\t", "unknown_or_duplicate_worldupdates_operation"),
                ("\tapplied\t", "\tfailed\t", "worldupdates_failed_or_conflicting_operation"),
                ("\tapplied\t", "\tconflict\t", "worldupdates_failed_or_conflicting_operation"),
                ("\tDone", "\tDone\textra", "invalid_worldupdates_log")):
            out.write_text(good.replace(orig, replacement))
            self.assert_invalid(reason)
        out.write_text(good + good.splitlines()[1] + "\n")
        self.assert_invalid("unknown_or_duplicate_worldupdates_operation")
        out.write_text(good.split("\n", 1)[1])
        self.assert_invalid("unknown_or_duplicate_worldupdates_operation")

    def test_overlay_only_mismatched_traversing_and_unpinned(self):
        for name, reason in ((copies.WORLD + "/untrusted", "overlay_world_member_missing_from_install"),
                             (copies.WORLD + "/bundled.mes", "overlay_install_digest_mismatch"),
                             (copies.WORLD + "/../escape", "unsafe_path")):
            self.write_zip({name: b"bad"})
            self.assert_invalid(reason)
        self.zip_hash = "0" * 64
        self.assert_invalid("unverified_candidate_zip")

    def test_runtime_manifest_disagreement_without_overlay_mismatch(self):
        (self.installed / "runtime.rwp").write_bytes(b"counterfeit")
        self.write_zip()
        self.assert_invalid("install_runtime_manifest_mismatch")

    def test_real_preflight_checks_overlay_and_registered_sources(self):
        protected = self.root / "protected"
        protected.mkdir()
        self.put(self.install / ".ard-test-install",
                 f"source={protected}\ncreated=synthetic\nsource_fingerprint={'0' * 64}\n".encode())
        engine = self.root / "driver"
        revision = "a" * 40
        binary = b"synthetic bench binary, never executed"
        self.put(engine / "build/linux-x64-bench/arcanum-ce", binary)
        self.archive = engine / "dist/bench" / revision / "ArcanumModern-linux-x64.zip"
        self.archive.parent.mkdir(parents=True)
        self.write_zip({"arcanum-modern": binary}, revision=revision)
        lock = self.root / "lock"
        lock.touch()
        store = self.root / "hd-store"
        self.put(store / "some/version/member", b"nonempty synthetic pack")
        invoke = ["--scenario-only", "--preflight-only", "--engine", str(engine), "--sha", revision,
                  "--fixture", str(self.original), "--install", str(self.install), "--protected", str(protected),
                  "--lock", str(lock), "--store", str(store)]
        symbols = "\n".join(f"{i} T {name}" for i, name in enumerate(
            ("bench_scenario_arm", "bench_scenario_event", "bench_scenario_graphics", "scroll_bench_steps",
             "scroll_bench_step"), 1))

        def preflight(label, status):
            out = io.StringIO()
            args = invoke + ["--out", str(self.root / label)]
            # Keep real preflight, fixture/package readers, install check, and planner.
            with patch.object(driver, "checked_sha"), \
                    patch.object(driver, "driver_receipt", return_value=({}, driver.ACTIONS.read_bytes())), \
                    patch.object(driver, "APPROVED_FIXTURE", self.approved), \
                    patch.object(guard, "mount_source", return_value="safe"), \
                    patch.object(driver, "output", return_value=symbols), patch.object(driver, "require_ac"), \
                    patch.object(driver, "connection") as connect, patch.object(driver, "check_containers"), \
                    patch.object(driver, "device_runs") as launch, redirect_stdout(out):
                self.assertEqual(driver.main(args), status, out.getvalue())
                launch.assert_not_called()
                if status:
                    connect.assert_not_called()
            return json.loads(out.getvalue())

        ready = preflight("ready", 0)
        self.assertEqual(ready["outcome"], "preflight_only")
        self.assertEqual(ready["runs"], [])
        self.assertEqual(ready["identity"]["active_worldupdate_packages"], 1)
        self.assertEqual(ready["identity"]["matching_worldupdate_overlay_members"], 4)
        self.assertEqual(ready["identity"]["package_sha256"], self.zip_hash)
        self.assertEqual(ready["identity"]["pack_store_metadata_sha256"], driver.tree_fingerprint(store))
        self.write_zip({"arcanum-modern": binary, copies.WORLD + "/bundled.mes": b"not protected"},
                       revision=revision)
        mismatch = preflight("overlay-mismatch", 1)
        self.assertEqual(mismatch["blocker"], "overlay_install_digest_mismatch")
        self.put(self.installed / "runtime.rwp", b"not canonical runtime")
        self.write_zip({"arcanum-modern": binary}, revision=revision)
        mismatch = preflight("registered-runtime-mismatch", 1)
        self.assertEqual(mismatch["blocker"], "install_runtime_manifest_mismatch")

    def test_standalone_read_only_sanitized(self):
        source = self.root / "protected"
        source.mkdir()
        (self.install / ".ard-test-install").write_text(f"source={source}\ncreated=synthetic\nsource_fingerprint={'0'*64}\n")
        engine = self.root / "driver"
        engine.mkdir()
        lock = self.root / "lock"
        lock.touch()
        invoke = ["--verify-retained-copy", "--engine", str(engine), "--sha", "a" * 40, "--fixture",
                  str(self.original), "--install", str(self.install), "--protected", str(source),
                  "--retained-copy", str(self.copy), "--artifact", str(self.archive), "--artifact-sha256",
                  self.zip_hash, "--started", str(self.stamp - 2), "--finished", str(self.stamp + 2),
                  "--lock", str(lock)]
        before = {p.relative_to(self.root): (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}
        out = io.StringIO()
        with patch.object(driver, "checked_sha"), patch.object(driver, "driver_receipt"), \
                patch.object(driver, "APPROVED_FIXTURE", self.approved), patch.object(guard, "mount_source", return_value="safe"), \
                patch.object(driver, "device_runs") as launch, redirect_stdout(out):
            self.assertEqual(driver.main(invoke), 0)
            launch.assert_not_called()
        result = json.loads(out.getvalue())
        self.assertTrue(result["copy_tree"]["valid"])
        self.assertTrue(result["copy_tree"]["backup"])
        self.assertTrue(result["copy_tree"]["log_present"])
        self.assertFalse(result["launch_allowed"])
        self.assertNotIn(str(self.root), out.getvalue())
        self.assertEqual(before, {p.relative_to(self.root): (p.stat().st_mtime_ns, p.stat().st_size)
                                  for p in self.root.rglob("*")})
        shutil.rmtree(self.world)
        for digest, expected in ((self.zip_hash, "historical_backup_missing"),
                                 ("0" * 64, "unverified_candidate_zip")):
            invoke[invoke.index("--artifact-sha256") + 1] = digest
            out = io.StringIO()
            with patch.object(driver, "checked_sha"), patch.object(driver, "driver_receipt"), \
                    patch.object(driver, "APPROVED_FIXTURE", self.approved), patch.object(guard, "mount_source", return_value="safe"), \
                    patch.object(driver, "device_runs") as launch, redirect_stdout(out):
                self.assertEqual(driver.main(invoke), 1)
                launch.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())["copy_tree"]["reason"], expected)


if __name__ == "__main__":
    unittest.main()
