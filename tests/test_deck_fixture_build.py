#!/usr/bin/env python3
"""Exercise the actual ard candidate CLI and native receipt contract on synthetic files."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/bench"))
import deck_copy_tree as copies
import deck_fixture_build as build

HEAD = "a" * 40
OLD_SLOT = "Slot0001"
MODULE = "Arcanum"
CONN = (":0", "/tmp/.X11-unix/X0", "/tmp/unused-Xauthority", (1, 2, 3))
NEW_METADATA = {"map": 345, "story": 9, "game_time": [600, 1500], "tile": build.TARGET}
OLD_METADATA = {"map": 345, "story": 9, "game_time": [600, 1000], "tile": build.SEED}


def gsi(state):
    x, y = state["tile"]
    return (struct.pack("<II7sI3s", 25, 7, b"Arcanum", 3, b"NPC")
            + struct.pack("<iIIiiQii", state["map"], *state["game_time"], 1, 2,
                          x | (y << 32), state["story"], 0))


def create_original(work):
    folder = work / "fixture/modules" / MODULE
    folder.mkdir(parents=True)
    (folder / f"{OLD_SLOT}Synthetic.gsi").write_bytes(gsi(OLD_METADATA))
    for ext in (".bmp", ".tfai", ".tfaf"):
        (folder / (OLD_SLOT + ext)).write_bytes(("native mock " + ext).encode())
    manifest = b"".join((build.deck.digest(path) + f"  modules/{MODULE}/{path.name}\n").encode()
                        for path in sorted(folder.iterdir()))
    (work / "fixture/SHA256SUMS").write_bytes(manifest)
    return hashlib.sha256(manifest).hexdigest()


def identity(sha):
    return {"event": "identity", "build_sha": sha, "scenario_sha256": hashlib.sha256(build.PLAN).hexdigest(),
            "driver": "x11", "mode": [3440, 1440, 59.94], "window": [3440, 1440]}


def state(i):
    obj = {"event": build.EVENTS[i], "path_length": 33 if i == 1 else 0,
           "alive": True, "map": 345, "game_mode": 0, "story": 9, "followers": 2,
           "origin": build.OLD_ORIGIN if i < 2 else [244220, -3487080],
           "game_time": [600, [1100, 1200, 1300, 1400, 1500][i]],
           "tile": build.SEED if i < 2 else build.TARGET,
           "goal_active": False, "dialog": False, "tutorial": False, "combat": False,
           "turn_based": False, "companion_selected": False, "autosave_busy": False,
           "logical": [1720, 720], "zoom": 2}
    return obj


def terminal(kind="fixture_built", reason="end", *, key=0, save=True):
    return {"event": "exit", "outcome": kind, "reason": reason, "keyboard": key, "mouse_buttons": 0,
            "save_invoked": save, "save_success": save}


def emit(stream, *rows):
    for row in rows:
        stream.write(build.PREFIX + json.dumps(row).encode() + b"\n")


def synthetic_ard_child(argv):
    """Double the physical outside world only. Keep real CLI, receipt, files and cleanup sequencing."""
    tool = Path(build.__file__).resolve()
    assert argv[:5] == ["-I", "-B", "-X", "pycache_prefix=/dev/null", str(tool)]
    root = Path(os.environ["SYNTHETIC_ARD_ROOT"]).resolve()
    digest = build.deck.digest(root / "fixture/SHA256SUMS")
    package = root / "synthetic.zip"
    verb = os.environ.get("TEST_NATIVE_OUTCOME", "")
    plan_sha = hashlib.sha256(build.PLAN).hexdigest()
    opts = {}

    def preflight(args, spec, extras):
        assert args.ard_entry == tool.parents[1] / "deck/ard" and args.install == root / "test/install"
        assert spec.content == build.PLAN and spec.digest == plan_sha and not spec.alignment_evidence
        assert extras == {"tools/bench/deck_fixture_build.py": tool}
        opts["sha"] = args.sha
        return spec, package, CONN, {"package_sha256": build.deck.digest(package), "scenario_sha256": plan_sha,
                                     "pack_store_metadata_sha256": build.deck.pack_store_fingerprint(args.store)}

    def snapshot(*args):
        if verb == "prelaunch-failure":
            (root / "store/content").unlink()
            raise build.guard.Blocked("synthetic snapshot failure")
        return original_snapshot(*args)

    original_snapshot = build.deck.snapshot_candidate
    original_manifest = build.manifest_image
    original_inputs = build.deck.verify_inputs

    def manifest(*args):
        observed = original_manifest(*args)
        if verb == "store-missing-during-install-scan":
            (root / "store/content").unlink()
            (root / "store").rmdir()
        elif verb == "store-empty-during-install-scan":
            (root / "store/content").unlink()
        elif verb == "store-changed-during-install-scan":
            (root / "store/content").write_bytes(b"other pack content")
        return observed

    def connection():
        if verb == "store-changed-before-create":
            (root / "store/content").write_bytes(b"other pack content")
        return CONN

    def inputs(*args):
        if verb == "late-verification-exception":
            raise RuntimeError("later unexpected verification exception")
        return original_inputs(*args)

    class Container:
        attempted = False

        def create(self, options, deadline):
            self.attempted = True
            assert "--network=none" in options and "--pull=never" in options
            assert f"{root / 'store'}:/store:ro" in options
            assert "ARC_HD_STORE=/store" in options
            assert any(value.endswith(":/run/s5-fixture-gate:ro") for value in options)
            assert "ARC_BENCH_FIXTURE_BUILD=1" in options and "ARC_BENCH_FIXTURE_SEED_MAP=345" in options
            with (root / "launch-count").open("a") as out:
                out.write("synthetic\n")
            return "a" * 64

        def cleanup(self):
            if self.attempted:
                with (root / "cleanup-count").open("a") as out:
                    out.write("synthetic owned cleanup\n")

    class Child:
        stage = 0

        def __init__(self, log):
            self.log = log

        def poll(self):
            if self.stage == 0:
                rows = [identity(opts["sha"]), state(0), state(1)]
                if verb == "stop":
                    rows += [terminal("fixture_stopped", "fixture_wrong_arrival", save=False)]
                else:
                    rows += [state(2), state(3)]
                emit(self.log, *rows)
                self.log.flush()
                if verb in ("store-dirty", "after-ready-dirty-store"):
                    (root / "store/content").unlink()
                if verb == "dirty":
                    (Path(self.log.name).parent / "modules" / MODULE / "unknown.bin").write_bytes(b"dirty")
                self.stage += 1
                return None
            if verb == "stop":
                return 1
            if self.stage == 1:
                attempt = Path(self.log.name).parent
                assert len((attempt / "gate/ready").read_bytes()) == 64
                dest = attempt / "modules" / MODULE
                if verb in ("after-ready", "after-ready-dirty", "after-ready-dirty-store"):
                    if verb in ("after-ready-dirty", "after-ready-dirty-store"):
                        (dest / "unknown.bin").write_bytes(b"unexpected after gate")
                    emit(self.log, terminal("fixture_stopped", "fixture_arrival_drift", save=False))
                    self.log.flush()
                    self.stage += 1
                    return 1
                (dest / "WorldUpdates").mkdir()
                suffix = f"{int(time.time())}\t{OLD_SLOT}\t\t\tsave-published\t{build.SLOT}\n"
                (dest / "WorldUpdates/updates.log").write_text(suffix)
                for ext, filename in build.FILES.items():
                    if verb == "partial" and ext == ".bmp":
                        continue
                    data = gsi(NEW_METADATA) if ext == ".gsi" else b"native mock bytes"
                    (dest / filename).write_bytes(data)
                emit(self.log, state(4), terminal(key=int(verb in ("input", "late-verification-exception"))))
                self.log.flush()
                self.stage += 1
            return 0

        def wait(self, timeout):
            assert timeout in (5, 30)
            return 1 if verb in ("stop", "after-ready", "after-ready-dirty", "after-ready-dirty-store") else 0

    with (patch.object(build.deck, "preflight", side_effect=preflight),
          patch.object(build.deck, "output", side_effect=lambda *a, **k: f"{a[-1]} {'b' * 40} {'c' * 40}"),
          patch.object(build.guard, "mount_source", return_value="safe-local"),
          patch.object(build.deck, "alignment_home", return_value=root),
          patch.object(build, "OLD", digest), patch.object(build, "EXPECTED_OLD", digest),
          patch.object(build.deck, "APPROVED_FIXTURE", digest),
          patch.object(build.guard, "OwnedContainer", Container),
          patch.object(build.guard, "attach_podman", side_effect=lambda ident, log: Child(log)),
          patch.object(build.deck, "snapshot_candidate", side_effect=snapshot),
          patch.object(build, "manifest_image", side_effect=manifest),
          patch.object(build.deck, "verify_inputs", side_effect=inputs),
          patch.object(build.deck, "require_ac"), patch.object(build.deck, "connection", side_effect=connection)):
        return build.main(argv[5:])


class Receipts(unittest.TestCase):
    def test_native_sequence_and_cross_mode_refusal(self):
        calls = []
        log = {}
        evidence = build.Receipt(HEAD, log, OLD_METADATA, lambda: calls.append("gate"))
        for row in [identity(HEAD), *(state(i) for i in range(5)), terminal()]:
            evidence.feed(build.PREFIX + json.dumps(row).encode() + b"\n")
        evidence.finish(0)
        self.assertEqual(calls, ["gate"])
        self.assertEqual(log["states"][-1]["tile"], build.TARGET)
        with self.assertRaisesRegex(build.guard.Blocked, "ordinary"):
            build.Receipt(HEAD, {}, OLD_METADATA, lambda: None).feed(b'ARC_SCENARIO {"event":"identity"}\n')
        invalid = build.Receipt(HEAD, {}, OLD_METADATA, lambda: None)
        invalid.event(identity(HEAD))
        with self.assertRaisesRegex(build.guard.Blocked, "unverified no-save"):
            invalid.event(terminal("fixture_stopped", "fixture_wrong_arrival", save=False))

    def test_wrong_seed_or_unsafe_state_refuses_before_permit(self):
        for changed in ({"map": 12}, {"tile": [0, 0]}, {"dialog": True}, {"logical": [1720, 719]}, {"zoom": 1}):
            with self.subTest(changed=changed):
                evidence = build.Receipt(HEAD, {}, OLD_METADATA, self.fail)
                evidence.event(identity(HEAD))
                with self.assertRaises(build.guard.Blocked):
                    evidence.event(state(0) | changed)

    def test_exact_native_log_suffix_and_no_extra_world_writes(self):
        old = {f"{MODULE}/{OLD_SLOT}.bmp": "old"}
        log = f"{MODULE}/WorldUpdates/updates.log"
        native = {f"{MODULE}/{name}": "1" for name in build.FILES.values()}
        prefix = b"verified existing WorldUpdates log\n"
        files = old | native | {log: "log"}
        before = build.Snapshot(frozenset({MODULE}), old, b"manifest", prefix)
        exact = f"100\t{OLD_SLOT}\t\t\tsave-published\t{build.SLOT}\n".encode()

        def after(logtext, inventory=files, manifest=b"manifest"):
            return build.Snapshot(frozenset(copies.parents(inventory)), inventory, manifest, logtext)

        result = build.prove_post_save(before, after(prefix + exact), MODULE, OLD_SLOT, 99, 101)
        self.assertEqual(len(result), 4)
        bad = [after(exact), after(prefix + exact * 2), after(prefix + exact.replace(b"100", b"200")),
               after(prefix + exact.replace(build.SLOT.encode(), b"Slot1000")),
               after(prefix + exact.replace(b"save-published", b"applied")),
               after(prefix + exact, files | {f"{MODULE}/unexpected": "x"}),
               after(prefix + exact, files | {f"{MODULE}/{OLD_SLOT}.bmp": "changed"}),
               after(prefix + exact, {k: v for k, v in files.items() if not k.endswith(".gsi")}),
               after(prefix + exact, manifest=b"changed")]
        for case in bad:
            with self.assertRaises(build.guard.Blocked):
                build.prove_post_save(before, case, MODULE, OLD_SLOT, 99, 101)


class Ard(unittest.TestCase):
    def runner(self, work, *, first_attempt=True):
        for name in ("test/install", "Games/Arcanum-dev/state", "bin", "protected", "backups", "engine",
                     "other-lock", "store"):
            (work / name).mkdir(parents=True)
        markers = work / "Games/Arcanum-dev/state"
        (markers / "heavy.lock").touch()
        if first_attempt:
            (markers / build.FIRST_ATTEMPT).write_text(
                f"{build.FIRST_ATTEMPT_BUILD} {build.FIRST_ATTEMPT_PLAN_SHA256}\n")
        (work / "store/content").write_bytes(b"synthetic pack member")
        (work / "other-lock/heavy.lock").touch()
        (work / "synthetic.zip").write_bytes(b"synthetic only")
        (work / "test/install/.ard-test-install").touch()
        create_original(work)
        py = work / "bin/python3"
        py.write_text(f"#!{sys.executable}\nimport runpy, sys\n"
                      f"run = runpy.run_path({str(Path(__file__).resolve())!r})\n"
                      "raise SystemExit(run['synthetic_ard_child'](sys.argv[1:]))\n")
        py.chmod(0o700)
        env = dict(os.environ, PATH=str(py.parent) + os.pathsep + os.environ["PATH"], PYTHONDONTWRITEBYTECODE="1",
                   ARD_ROOT=str(work), ARD_STATE=str(markers), ARD_CONFIG=str(work / "absent-config"),
                   ARD_TEST_ROOT=str(work / "test"), ARD_GAME=str(work / "protected"),
                   ARD_PROTECTED=str(work / "unmounted"), ARD_BACKUPS=str(work / "backups"),
                   SYNTHETIC_ARD_ROOT=str(work))

        def call(name, code, *flags, sha=HEAD, outcome="", state=markers, store="store"):
            args = [ROOT / "tools/deck/ard", "s5-fixture-build", "--engine", work / "engine", "--sha", sha,
                    "--fixture", work / "fixture", "--out", work / name, *flags]
            if store is not None:
                args += ["--store", work / store]
            done = subprocess.run(args, env=dict(env, TEST_NATIVE_OUTCOME=outcome, ARD_STATE=str(state)),
                                  text=True, capture_output=True, timeout=15)
            self.assertEqual(done.returncode, code, done.stderr + done.stdout)
            return None if code == 2 else json.loads(done.stdout)

        return call

    def test_ard_preflight_one_build_launch_and_cross_revision_replay_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            call = self.runner(work)
            call("runs", 2, "--runs", "2")
            call("scenario", 2, "--scenario-only")
            call("align", 2, "--align-evidence-only")
            self.assertEqual(call("dry", 11, "--preflight-only")["outcome"], "preflight_only")
            self.assertFalse((work / "launch-count").exists())
            markers = work / "Games/Arcanum-dev/state"
            first = (markers / build.FIRST_ATTEMPT).read_bytes()
            info = (markers / build.FIRST_ATTEMPT).stat()
            self.assertFalse((markers / build.SECOND_ATTEMPT).exists())
            built = call("build", 8)
            self.assertEqual(built["attempt_number"], 2)
            self.assertEqual(hashlib.sha256(build.PLAN).hexdigest(),
                             "1aa9f237b84f3849fa3535a4b24b717b84cf8653df52b317a467a4549e6ba320")
            self.assertEqual((markers / build.SECOND_ATTEMPT).read_text(),
                             f"{HEAD} {build.FIRST_ATTEMPT_PLAN_SHA256}\n")
            self.assertEqual((markers / build.FIRST_ATTEMPT).read_bytes(), first)
            after = (markers / build.FIRST_ATTEMPT).stat()
            self.assertEqual((after.st_ino, after.st_mtime_ns), (info.st_ino, info.st_mtime_ns))
            self.assertTrue(built["pack_store_unchanged"])
            self.assertEqual(built["outcome"], "fixture_built")
            digest = built["attempt"]["candidate"]["manifest_sha256"]
            self.assertNotEqual(digest, built["identity"]["scenario_sha256"])
            self.assertFalse(built["attempt"]["candidate"]["approved_fixture"])
            self.assertTrue(built["install_bytes_unchanged"])
            self.assertEqual(len(copies.fixture(work / "build/candidate", digest)[1]), 4)
            self.assertEqual(json.loads((work / "build/fixture-build-report.json").read_text()), built)
            self.assertFalse((work / "build/report.json").exists())
            self.assertFalse((work / "build/alignment-report.json").exists())
            self.assertIn("already attempted", call("replay", 10, sha="c" * 40)["blocker"])
            self.assertIn("canonical ard heavy.lock", call("alternate-state", 10, state=work / "other-lock")["blocker"])
            self.assertEqual((work / "launch-count").read_text(), "synthetic\n")

    def test_store_required_for_launch_and_dry_run_without_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            call = self.runner(work)
            (work / "empty/subdir").mkdir(parents=True)
            (work / "empty/subdir/placeholder").touch()
            (work / "regular-file").touch()
            for store in (None, "missing", "empty", "regular-file"):
                for flags in ((), ("--preflight-only",)):
                    with self.subTest(store=store, flags=flags):
                        out = "blocked-store"
                        self.assertIn("--store", call(out, 10, *flags, store=store)["blocker"])
                        self.assertFalse((work / out).exists())
                        self.assertFalse((work / "launch-count").exists())
                        self.assertFalse((work / "Games/Arcanum-dev/state" / build.SECOND_ATTEMPT).exists())

    def test_first_ledger_must_bind_the_observed_original_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            call = self.runner(work, first_attempt=False)
            markers = work / "Games/Arcanum-dev/state"
            first = markers / build.FIRST_ATTEMPT
            self.assertIn("attempt 1 ledger", call("missing-first", 10)["blocker"])
            first.write_text(f"{build.FIRST_ATTEMPT_BUILD} {'0' * 64}\n")
            self.assertIn("attempt 1 ledger", call("wrong-plan", 10, "--preflight-only")["blocker"])
            first.unlink()
            first.symlink_to(work / "store/content")
            self.assertIn("attempt 1 ledger", call("linked-first", 10)["blocker"])
            self.assertFalse((work / "launch-count").exists())
            self.assertFalse((markers / build.SECOND_ATTEMPT).exists())
            self.assertFalse(any((work / x).exists() for x in ("missing-first", "wrong-plan", "linked-first")))

    def test_mutated_store_invalidates_result_even_when_native_stopped_first(self):
        for verb in ("store-dirty", "after-ready-dirty-store"):
            with self.subTest(verb=verb), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                receipt = self.runner(work)("build", 10, outcome=verb)
                self.assertFalse(receipt["pack_store_unchanged"])
                self.assertFalse((work / "build/candidate").exists())
                self.assertEqual(receipt["attempt"]["failures"][-1],
                                 {"layer": "source_integrity", "reason": "pack store changed"})
                if verb == "after-ready-dirty-store":
                    self.assertIn("unchanged", receipt["blocker"])
                    self.assertNotEqual(receipt["blocker"], "pack store changed")
                else:
                    self.assertEqual(receipt["blocker"], "pack store changed")

    def test_invalid_author_setup_retains_primary_and_reports_store_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            receipt = self.runner(work)("build", 10, outcome="prelaunch-failure")
            self.assertEqual(receipt["blocker"], "synthetic snapshot failure")
            self.assertIsNone(receipt["attempt"])
            self.assertFalse(receipt["pack_store_unchanged"])
            self.assertFalse((work / "launch-count").exists())
            self.assertTrue((work / "Games/Arcanum-dev/state" / build.SECOND_ATTEMPT).exists())

    def test_store_loss_during_full_install_scan_does_not_create_output_or_ledger(self):
        for verb in ("store-missing-during-install-scan", "store-empty-during-install-scan",
                     "store-changed-during-install-scan"):
            for flags in ((), ("--preflight-only",)):
                with self.subTest(verb=verb, flags=flags), tempfile.TemporaryDirectory() as tmp:
                    work = Path(tmp)
                    receipt = self.runner(work)("blocked-before-reservation", 10, *flags, outcome=verb)
                    self.assertIn("pack store missing or changed since preflight", receipt["blocker"])
                    self.assertFalse((work / "blocked-before-reservation").exists())
                    self.assertFalse((work / "launch-count").exists())
                    self.assertFalse((work / "Games/Arcanum-dev/state" / build.SECOND_ATTEMPT).exists())

    def test_store_change_after_reservation_stops_before_owned_create(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            receipt = self.runner(work)("build", 10, outcome="store-changed-before-create")
            self.assertEqual(receipt["blocker"], "pack store missing or changed since preflight")
            self.assertFalse(receipt["pack_store_unchanged"])
            self.assertFalse((work / "launch-count").exists())
            self.assertTrue((work / "Games/Arcanum-dev/state" / build.SECOND_ATTEMPT).exists())

    def test_later_exception_does_not_replace_first_record_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            receipt = self.runner(work)("build", 10, outcome="late-verification-exception")
            first = receipt["attempt"]["failures"][0]["reason"]
            self.assertNotEqual(first, "RuntimeError")
            self.assertIn("input", first)
            self.assertEqual(receipt["blocker"], first)
            self.assertTrue(receipt["pack_store_unchanged"])
            self.assertFalse((work / "build/candidate").exists())

    def test_ard_stops_without_a_save_and_fails_closed_on_dirty_or_partial_results(self):
        for outcome, code in (("stop", 9), ("after-ready", 9), ("dirty", 10),
                              ("after-ready-dirty", 10), ("partial", 10), ("input", 10)):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                receipt = self.runner(work)("build", code, outcome=outcome)
                self.assertEqual(receipt["outcome"], "fixture_stopped" if code == 9 else "invalid")
                self.assertFalse((work / "build/candidate").exists())
                self.assertTrue(receipt["pack_store_unchanged"])
                self.assertEqual((work / "cleanup-count").read_text(), "synthetic owned cleanup\n")
                if outcome in ("stop", "dirty"):
                    self.assertFalse((work / "build/attempt/gate/ready").exists())
                if outcome == "after-ready":
                    self.assertTrue((work / "build/attempt/gate/ready").exists())
                    self.assertTrue(receipt["attempt"]["no_save_copy"]["matches_pre_save_snapshot"])
                    self.assertEqual(receipt["stop_reason"], "fixture_arrival_drift")
                if outcome == "after-ready-dirty":
                    self.assertIn("unchanged", receipt["blocker"])


if __name__ == "__main__":
    unittest.main()
