"""Authored-only M12 entry point, reservation, and content binding tests."""
from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
import errno
import io
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import DEFAULT, patch

from s5_mount_fixture_cleanup import CleanupFailure, cleanup_owned_fixture
from s5_stationary import Blocked, Result
from s5_stationary_backend import Snapshot
from s5_stationary_boundary import CONTROL_RECEIPT, claim_identity, claim_in_state, prepare_overlay, strict_manifest
from s5_stationary_cli import main
from s5_stationary_provider import (
    ADMISSION, DEPS, FLAGS, DeckStationaryProvider, M12_BASE, PRIVATE_EVIDENCE,
    _recheck_staged_modules, _stage_modules, parse_admission,
)
from s5_stationary_mount_fixture import capture_fixture_identity
import deck_copy_tree as copies
import test_s5_stationary_copy_classification as authored_copy
from test_s5_stationary_backend import Transport, execute
from test_s5_stationary_display import CONNECTION, GOOD, TWO_OUTPUTS, WARNING


class Authored(Transport):
    def __init__(self, path, *, fault=None):
        super().__init__()
        self.path, self.fault = path, fault
        self.safe_facts = {}
        self.prepared_proven = self.preparation_retained = False
        self.transport = SimpleNamespace(child=None, attach_attempted=False, running_confirmed=False)
        self.args = SimpleNamespace(lock=path / "heavy.lock", engine=path / "engine",
                                    install=path / "install", fixture=path / "fixture",
                                    store=path / "store", out=path / "output",
                                    protected=[path / "protected"], sha="a"*40)
        self.disk = SimpleNamespace(guard=SimpleNamespace(mount_source=lambda _: "/dev/sda1"))

    def prior(self):
        return 1000

    @contextmanager
    def locked(self):
        fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.state = fd
            with super().locked():
                yield
        finally:
            os.close(fd)

    def verify_locked(self, plan):
        if (self.path / CONTROL_RECEIPT).exists():
            raise Blocked(Result.PREFLIGHT)
        verified = super().verify_locked(plan)
        self.safe_facts = {"m12": verified.sha}
        return verified

    def prepare_owned(self, plan, deadline):
        super().prepare_owned(plan, deadline)
        if self.fault == "mount":
            raise Blocked(Result.PREFLIGHT)
        self.prepared_proven = True

    def reverify_locked(self, plan):
        super().reverify_locked(plan)
        if self.reserved and self.fault == "binary":
            raise Blocked(Result.PREFLIGHT)

    def claim(self, plan_hash):
        super().claim(plan_hash)
        def marked():
            self.reserved = True
        claim_in_state(self.state, self.args, plan_hash, self.disk, created=marked)
        if self.fault == "reserve":
            raise Blocked(Result.PREFLIGHT)

    def start_verified_owned(self, plan, deadline):
        self.transport.attach_attempted = True
        self.transport.child = super().start_verified_owned(plan, deadline)
        if self.fault == "confirm":
            raise Blocked(Result.PREFLIGHT)
        self.transport.running_confirmed = True
        return self.transport.child


class ProviderTests(unittest.TestCase):
    def setup_path(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def cli(self, provider, argv=None):
        out = io.StringIO()
        with patch("s5_stationary_provider.DeckStationaryProvider", return_value=provider), redirect_stdout(out):
            rc = main(argv or ["--launch"])
        row = json.loads(out.getvalue())
        self.assertEqual(rc, row["result"])
        return row

    def test_authored_mount_failure_does_not_spend(self):
        path = self.setup_path()
        p = Authored(path, fault="mount")
        row = self.cli(p)
        self.assertFalse(row["reserved"] or row["launch"] or (path / CONTROL_RECEIPT).exists())
        self.assertIn("discard", p.calls)
        self.assertNotIn("claim", p.calls)

    def test_post_reservation_failure_sticky_and_second_run_refused(self):
        for fault in ("binary", "reserve"):
            with self.subTest(fault=fault):
                path = self.setup_path()
                p = Authored(path, fault=fault)
                row = self.cli(p)
                self.assertEqual(row["first_stop"], Result.PREFLIGHT)
                self.assertTrue(row["reserved"] and (path / CONTROL_RECEIPT).is_file())
                self.assertFalse(row["launch"])
                self.assertNotIn("start", p.calls)
                second = self.cli(Authored(path))
                self.assertFalse(second["launch"] or second["reserved"])
                self.assertEqual(second["first_stop"], Result.PREFLIGHT)

    def test_fdopen_and_fsync_failure_after_exclusive_create_are_spent(self):
        for which in ("fdopen", "fsync"):
            with self.subTest(which=which):
                path = self.setup_path()
                real = getattr(os, which)

                def fail(*args, **kwargs):
                    if (path / CONTROL_RECEIPT).is_file():
                        raise OSError("authored disk failure")
                    return real(*args, **kwargs)

                p = Authored(path)
                with patch("s5_stationary_boundary.os." + which, side_effect=fail):
                    row = self.cli(p)
                self.assertTrue(row["reserved"] and (path / CONTROL_RECEIPT).is_file())
                self.assertFalse(row["launch"] or row["attach_attempted"])
                self.assertFalse(self.cli(Authored(path))["reserved"])

    def test_unconfirmed_attach_is_unknown_not_a_proven_launch(self):
        out = self.cli(Authored(self.setup_path(), fault="confirm"))
        self.assertTrue(out["reserved"] and out["attach_attempted"])
        self.assertIsNone(out["launch"])

    def test_authored_success_prepares_before_claim_and_attaches_only_once(self):
        path = self.setup_path()
        p = Authored(path)
        row = self.cli(p)
        self.assertTrue(row["launch"] and row["reserved"])
        self.assertEqual(row["result"], Result.PASS)
        self.assertLess(p.calls.index("prepare"), p.calls.index("claim"))
        self.assertLess(p.calls.index("claim"), p.calls.index("start"))
        self.assertEqual(p.calls.count("start"), 1)

    def test_launch_cannot_override_private_elapsed_or_omit_admission(self):
        p = Authored(self.setup_path())
        self.assertFalse(self.cli(p, ["--launch", "--prior-elapsed-ms", "1"])["launch"])
        self.assertFalse(p.calls)
        p.prior = lambda: (_ for _ in ()).throw(FileNotFoundError())
        row = self.cli(p)
        self.assertFalse(row["local_provider_verified"] or row["launch"] or row["reserved"])

    def test_actual_path_guard_accepts_only_existing_parent_in_each_phase(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path / "engine")
        for name in ("engine", "fixture", "install", "store", "protected", "test-root"):
            (path / name).mkdir()
        lock = path / "heavy.lock"
        lock.touch()
        out = path / "test-root" / ".s5-preflight-uncreated"
        p.args = SimpleNamespace(engine=path / "engine", fixture=path / "fixture",
                                 install=path / "install", store=path / "store",
                                 protected=[path / "protected"], lock=lock, out=out)
        with patch("s5_stationary_provider.guard.mount_source", return_value="/dev/sda1"):
            self.assertEqual(p._validate_generation_paths(staged=False)[0], out)
            with self.assertRaises(RuntimeError):
                p._validate_generation_paths(staged=True)
            out.mkdir()
            self.assertEqual(p._validate_generation_paths(staged=True)[0], out / ".uncreated")
            with self.assertRaises(RuntimeError):
                p._validate_generation_paths(staged=False)

    def test_final_check_rehashes_real_authored_binary_and_zip_bytes(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        values = {name: name.encode() for name in ("package", "binary", "cache", "compiler")}
        for field in values:
            (path / field).write_bytes(values[field])
        p.package, p.binary, p.cache = (path / name for name in ("package", "binary", "cache"))
        p.compiler_pin = path / "compiler", sha256(values["compiler"]).hexdigest()
        p.approval = {"m12": "a"*40, **{key+"_sha256": sha256(values[field]).hexdigest()
                      for key, field in (("zip","package"),("binary","binary"),("cache","cache"))}}
        with patch("s5_stationary_provider.deck.checked_sha"):
            p._build(full=False)
            for name in ("binary", "package"):
                with self.subTest(name=name):
                    (path / name).write_bytes(b"changed")
                    with self.assertRaises(Blocked):
                        p._build(full=False)
                    (path / name).write_bytes(values[name])

    def test_m12_full_cache_check_disallows_any_local_dependency_override(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        p.package, p.binary, p.cache = (path / name for name in ("package", "binary", "CMakeCache.txt"))
        p.package.write_bytes(b"synthetic package")
        p.binary.write_bytes(b"synthetic binary")
        compiler = path / "CMakeFiles" / "1" / "CMakeCCompiler.cmake"
        compiler.parent.mkdir(parents=True)
        compiler.write_text('set(CMAKE_C_COMPILER_ID "GNU")\nset(CMAKE_C_COMPILER_VERSION "11.4.0")\n')
        p.approval = self.admission()
        p.approval["zip_sha256"] = sha256(p.package.read_bytes()).hexdigest()
        p.approval["binary_sha256"] = sha256(p.binary.read_bytes()).hexdigest()
        base = "".join(f"{key}:STRING={value}\n" for key, value in FLAGS.items())
        def cache(extra):
            p.cache.write_text(base + extra)
            p.approval["cache_sha256"] = sha256(p.cache.read_bytes()).hexdigest()
        with patch("s5_stationary_provider.deck.checked_sha"), \
                patch("s5_stationary_provider.deck.verify_zip", return_value=p.approval["binary_sha256"]) as zip_check:
            cache("")
            p._build(full=True)
            zip_check.assert_called_once_with(p.package, p.binary, p.approval["m12"])
            for name in DEPS:
                with self.subTest(name=name), self.assertRaises(Blocked):
                    cache(f"FETCHCONTENT_SOURCE_DIR_{name}:PATH=/tmp/authored-override\n")
                    p._build(full=True)

    def test_fresh_staging_only_normalizes_new_modules_directories(self):
        path = self.setup_path()
        case = path / "case"
        case.mkdir(mode=0o700)
        source = path / "fixture/modules"
        nested = source / "Arcanum/Slot0001"
        nested.mkdir(parents=True)
        for directory in (source, nested.parent, nested):
            directory.chmod(0o500)
        file_rows = {nested / "slot.gsi": (0o400, b"authored save"),
                     nested / "slot.sav": (0o440, b"authored member")}
        # Create data before fixing the source directory to owner-read/search.
        nested.chmod(0o700)
        for file, (mode, content) in file_rows.items():
            file.write_bytes(content)
            file.chmod(mode)
        nested.chmod(0o500)
        store = path / "store"
        store.mkdir()
        tracked = store / "approved"
        tracked.write_bytes(b"untouched store bytes")
        tracked.chmod(0o400)
        store.chmod(0o500)
        peer = case / "peer"
        peer.mkdir(mode=0o500)

        original = strict_manifest(copies, source)
        filesystem_chmod = os.fchmod
        changed = []

        def observed_chmod(fd, mode):
            entry = os.fstat(fd)
            self.assertTrue(stat.S_ISDIR(entry.st_mode))
            changed.append((entry.st_dev, entry.st_ino, mode))
            filesystem_chmod(fd, mode)

        case_stat = case.lstat()
        with patch("s5_stationary_provider.os.fchmod", side_effect=observed_chmod):
            pinned = _stage_modules(source, case, (case_stat.st_dev, case_stat.st_ino), original)
        staged = case / "modules"
        expected = set()
        for directory in (source, nested.parent, nested):
            original_dir = directory.lstat()
            copied_dir = (staged / directory.relative_to(source)).lstat()
            self.assertEqual(stat.S_IMODE(original_dir.st_mode), 0o500)
            self.assertEqual(stat.S_IMODE(copied_dir.st_mode), 0o700)
            self.assertEqual(copied_dir.st_uid, os.getuid())
            expected.add((copied_dir.st_dev, copied_dir.st_ino, 0o700))
        self.assertEqual(set(changed), expected)
        self.assertEqual(len(changed), len(expected))
        self.assertEqual(strict_manifest(copies, source), original)
        self.assertEqual(strict_manifest(copies, staged), original)
        for file, (mode, content) in file_rows.items():
            copied = staged / file.relative_to(source)
            self.assertEqual((stat.S_IMODE(file.lstat().st_mode), file.read_bytes()), (mode, content))
            self.assertEqual((stat.S_IMODE(copied.lstat().st_mode), copied.read_bytes()), (mode, content))
        self.assertEqual(stat.S_IMODE(store.lstat().st_mode), 0o500)
        self.assertEqual(stat.S_IMODE(peer.lstat().st_mode), 0o500)
        self.assertEqual((stat.S_IMODE(tracked.lstat().st_mode), tracked.read_bytes()),
                         (0o400, b"untouched store bytes"))

        with patch("s5_stationary_provider.os.fchmod") as changing:
            identity = (case_stat.st_dev, case_stat.st_ino)
            _recheck_staged_modules(case, identity, original, pinned)
            for changed_path, mode in ((staged, 0o500), (staged / "Arcanum", 0o500),
                                       (staged / "Arcanum/Slot0001/slot.gsi", 0o600)):
                with self.subTest(mode=mode):
                    prior = stat.S_IMODE(changed_path.lstat().st_mode)
                    changed_path.chmod(mode)
                    self.assertEqual(strict_manifest(copies, staged), original)
                    with self.assertRaises(Blocked):
                        _recheck_staged_modules(case, identity, original, pinned)
                    changed_path.chmod(prior)
            changing.assert_not_called()

    def test_staging_refuses_substituted_case_copy_symlink_and_file_mode_drift(self):
        path = self.setup_path()
        source = path / "fixture/modules"
        source.mkdir(parents=True)
        (source / "file").write_bytes(b"authored")
        (source / "file").chmod(0o400)
        original = strict_manifest(copies, source)
        store = path / "store"
        store.mkdir(mode=0o700)
        case = path / "case"
        case.mkdir(mode=0o700)
        entry = case.lstat()
        pin = (entry.st_dev, entry.st_ino)
        with patch("s5_stationary_provider.shutil.copytree") as copying, \
                patch("s5_stationary_provider.os.fchmod") as changing:
            with self.assertRaises(Blocked):
                _stage_modules(source, case, (entry.st_dev, entry.st_ino + 1), original)
        copying.assert_not_called()
        changing.assert_not_called()
        copied = case / "modules"

        with patch("s5_stationary_provider.shutil.copytree",
                   side_effect=lambda *a, **k: copied.symlink_to(store)), \
                patch("s5_stationary_provider.os.fchmod") as changing:
            with self.assertRaises((Blocked, copies.CopyError, OSError)):
                _stage_modules(source, case, pin, original)
        changing.assert_not_called()
        self.assertTrue(copied.is_symlink())
        copied.unlink()

        real_copy = shutil.copytree

        def copy_with_drift(*args, **kwargs):
            real_copy(*args, **kwargs)
            (copied / "file").chmod(0o600)

        with patch("s5_stationary_provider.shutil.copytree", side_effect=copy_with_drift), \
                patch("s5_stationary_provider.os.fchmod") as changing:
            with self.assertRaises(Blocked):
                _stage_modules(source, case, pin, original)
        changing.assert_not_called()
        self.assertEqual(stat.S_IMODE((source / "file").lstat().st_mode), 0o400)
        self.assertEqual(list(store.iterdir()), [])

    def test_exact_merge_required_and_driver_binds_classifier_and_compiler(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        p.approval = self.admission()
        actual, reviewed, tree = (p.approval[key] for key in ("m12", "reviewed_head", "tree"))
        self.assertEqual(M12_BASE, "f34cb5fca428e286877afdfe62f65c544ec6b06e")
        rows = {
            ("rev-list", "--parents", "-n", "1", actual): f"{actual} {M12_BASE} {reviewed}",
            ("rev-parse", actual + "^{tree}"): tree,
            ("rev-parse", actual + "^1"): M12_BASE,
            ("rev-parse", actual + "^2"): reviewed,
            ("rev-parse", reviewed + "^{tree}"): tree,
            ("diff", "--name-only", M12_BASE, actual): "tools/bench/s5_stationary_provider.py\ntools/bench/s5_stationary_display.py",
        }
        def git(*args):
            key = args[4:]
            if key[:2] == ("merge-base", "--is-ancestor"):
                return ""
            return rows[key]
        with patch("s5_stationary_provider.deck.output", side_effect=git), \
                patch("s5_stationary_provider.deck.checked_sha") as checked, \
                patch("s5_stationary_provider.deck.driver_receipt") as bound:
            p._verify_revision()
            checked.assert_called_once_with(path, actual)
            self.assertEqual(bound.call_args.args[1], actual)
            self.assertIn("tools/bench/deck_copy_tree.py", bound.call_args.args[3])
            self.assertIn("tools/world-updates/package.py", bound.call_args.args[3])
            self.assertIn("tools/bench/s5_stationary_display.py", bound.call_args.args[3])
            bad_rows = [(("rev-parse", actual + "^1"), "ff836de0b817cddb3260fcd64b94faaf12b8ac41"),
                        (("rev-parse", actual + "^1"), "404797dccc0f55385c8be9a4359add3f9516929b"),
                        (("rev-parse", actual + "^1"), "4574909d64be0a5d4db964b5837a6662ddad60e6"),
                        (("rev-parse", actual + "^2"), "9" * 40),
                        (("rev-parse", reviewed + "^{tree}"), "9" * 40),
                        (("rev-parse", actual + "^{tree}"), "9" * 40),
                        (("diff", "--name-only", M12_BASE, actual), "source/src/main.c")]
            for key, wrong in bad_rows:
                old = rows[key]
                rows[key] = wrong
                with self.subTest(key=key), self.assertRaises(Blocked):
                    p._verify_revision()
                rows[key] = old

    def test_m12_ledger_never_rearms_or_touches_m4_or_m7_markers(self):
        path = self.setup_path()
        old = path / ".s5-stationary-after-92.once"
        old.write_bytes(b"old spent receipt")
        previous = path / ".s5-stationary-m7.once"
        previous.write_bytes(b"spent M7 receipt")
        row = self.cli(Authored(path))
        self.assertTrue(row["reserved"])
        self.assertNotEqual(path / CONTROL_RECEIPT, old)
        self.assertEqual(old.read_bytes(), b"old spent receipt")
        self.assertEqual(previous.read_bytes(), b"spent M7 receipt")
        self.assertFalse(self.cli(Authored(path))["reserved"])

    def test_m8_marker_of_any_kind_blocks_m12_without_touching_it(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        p.state = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, p.state)
        self.assertEqual(CONTROL_RECEIPT, ".s5-stationary-m8.once")
        previous = path / ".s5-stationary-m8.once"
        p._unspent()
        for kind in ("empty", "malformed", "m10-spent", "m11-spent", "dangling"):
            with self.subTest(kind=kind):
                if kind == "dangling":
                    previous.symlink_to(path / "nonexistent")
                else:
                    content = {
                        "empty": b"",
                        "malformed": b"garbage",
                        "m10-spent": b"0bd16fb26576594193addbfab027bb6f6fb2f4af " + b"a"*64 + b"\n",
                        "m11-spent": b"ff836de0b817cddb3260fcd64b94faaf12b8ac41 " + b"a"*64 + b"\n",
                    }
                    previous.write_bytes(content[kind])
                before = previous.lstat()
                with self.assertRaises(Blocked) as failure:
                    p._unspent()
                self.assertEqual(failure.exception.result, Result.PREFLIGHT)
                self.assertEqual(previous.lstat(), before)
                previous.unlink()

    def test_wrong_preflight_display_refuses_before_staging_or_reservation(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        p.approval = self.admission()
        p.approval.update({key: str(path) for key in ("fixture", "install", "store", "live")})
        p.approval["protected"] = [str(path)]
        p.approval["refresh"] = 59.94
        p.state = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, p.state)
        p.raw = b"receipt"
        with patch.object(p, "_receipt", return_value=p.raw), patch.object(p, "_verify_revision"), \
                patch.object(p, "_validate_generation_paths"), patch("s5_stationary_provider.private_parent"), \
                patch("s5_stationary_provider.shutil.disk_usage", return_value=SimpleNamespace(free=6 * 1024**3)), \
                patch("s5_stationary_provider.deck.connection", return_value=CONNECTION), \
                patch("s5_stationary_display.subprocess.run", return_value=SimpleNamespace(
                    returncode=0, stderr=b"", stdout=TWO_OUTPUTS)) as query, \
                patch("s5_stationary_provider.tempfile.mkdtemp") as staging:
            with self.assertRaises(Blocked) as failure:
                p.verify_locked(b"load")
        self.assertEqual(failure.exception.result, Result.PREFLIGHT)
        query.assert_called_once()
        staging.assert_not_called()
        self.assertFalse(p.reserved or (path / CONTROL_RECEIPT).exists())

    def test_preflight_refuses_copy_changed_after_stage_before_accepting_snapshot(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        fixture = path / "fixture"
        source = fixture / "modules"
        source.mkdir(parents=True)
        (source / "file").write_bytes(b"approved")
        (path / "install").mkdir()
        (path / "store").mkdir()
        live = path / "live"
        live.mkdir()
        (live / "save").write_bytes(b"authored live")
        test_root = path / "device-scratch"
        test_root.mkdir(mode=0o700)
        p.approval = self.admission()
        p.approval.update({key: str(path / key) for key in ("fixture", "install", "store", "live")})
        p.approval["protected"] = [str(live)]
        p.state = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, p.state)
        self.addCleanup(p._close_logs)
        p.raw = b"receipt"
        p.compiler_pin = path / "synthetic-compiler", "a" * 64

        def paths(*, staged):
            return None, {key: getattr(p.args, key) for key in ("fixture", "install", "store")}, p.lock

        def changed_copy(case):
            prepare_overlay(case)
            (case / "modules/file").write_bytes(b"changed after staging")

        with patch.object(p, "_receipt", return_value=p.raw), \
                patch.object(p, "_validate_generation_paths", side_effect=paths), \
                patch.multiple(p, _verify_revision=DEFAULT, _verify_display=DEFAULT, _idle=DEFAULT,
                               _image=DEFAULT, _build=DEFAULT, _store=DEFAULT), \
                patch.multiple("s5_stationary_provider.deck", require_ac=DEFAULT, fixture_valid=DEFAULT,
                               check_install_receipt=DEFAULT, tree_fingerprint=DEFAULT), \
                patch.multiple("s5_stationary_provider.deck.copies", check_overlay=DEFAULT,
                               approved_sources=DEFAULT), \
                patch("s5_stationary_provider.deck.copies.fixture", return_value=(None, None, "A", None, None)), \
                patch("s5_stationary_provider.deck.connection", return_value=CONNECTION), \
                patch("s5_stationary_provider.DECK_TEST_ROOT", test_root), \
                patch("s5_stationary_provider.private_parent"), \
                patch("s5_stationary_provider.shutil.disk_usage", return_value=SimpleNamespace(free=6 * 1024**3)), \
                patch("s5_stationary_provider.prepare_overlay", side_effect=changed_copy):
            with self.assertRaises(Blocked) as failure:
                p.verify_locked(b"load")
        self.assertEqual(failure.exception.result, Result.PREFLIGHT)
        self.assertEqual(p.first.source, strict_manifest(copies, source))
        self.assertEqual(p.first.live, strict_manifest(copies, live))
        self.assertNotEqual(p.first.copy, p.first.source)
        log = (p.case / "engine.private.log").lstat()
        self.assertEqual(p.engine_log_identity, (log.st_dev, log.st_ino))
        self.assertFalse(p.safe_facts or p.reserved or (path / CONTROL_RECEIPT).exists())

    def test_display_rechecked_after_reservation_and_before_attach(self):
        for fault in ("wrong_display", "changed_shared_marker", None):
            with self.subTest(fault=fault):
                path = self.setup_path()
                p = DeckStationaryProvider(path, clock=lambda: 1, wall_clock=lambda: 4 * 10**9)
                p.approval = self.admission()
                p.approval["refresh"] = 59.94
                p.state = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
                self.addCleanup(os.close, p.state)
                p.writer = object()
                p.conn = CONNECTION
                p.reserved = True
                marker = path / CONTROL_RECEIPT
                content = f"{p.approval['m12']} {sha256(b'load').hexdigest()}\n"
                marker.write_text(content)
                marker.chmod(0o600)
                p.reservation_identity = claim_identity(marker.lstat())
                if fault == "changed_shared_marker":
                    marker.write_text("changed receipt")
                transport = p.transport
                transport.prepared = ("a" * 64, 42, 17)
                calls = []
                child = object()
                def mount_check(_):
                    calls.append("mount")
                def query(*args, **kw):
                    calls.append("query")
                    return SimpleNamespace(returncode=0, stderr=b"",
                                           stdout=TWO_OUTPUTS if fault == "wrong_display" else GOOD)
                def attach(*args):
                    calls.append("attach")
                    return child
                with patch.object(transport, "reverify_prepared", side_effect=mount_check), \
                        patch.object(transport, "read_process", return_value=(17, None, None)), \
                        patch.object(transport, "_inspect", return_value=({}, {"Status": "running", "Running": True}, 42)), \
                        patch.object(transport.guard, "attach_podman", side_effect=attach), \
                        patch.object(transport, "stop") as stop, \
                        patch("s5_stationary_provider.deck.connection", return_value=CONNECTION), \
                        patch("s5_stationary_display.subprocess.run", side_effect=query):
                    if fault:
                        with self.assertRaises(Blocked):
                            p.start_verified_owned(b"load", deadline=100)
                        self.assertEqual(calls, ["mount", "query"] if fault == "wrong_display" else ["mount"])
                        self.assertFalse(transport.attach_attempted)
                        self.assertIsNone(p.started)
                        stop.assert_called_once()
                    else:
                        self.assertIs(p.start_verified_owned(b"load", deadline=100), child)
                        self.assertEqual(calls, ["mount", "query", "attach"])
                        self.assertEqual(p.started, 4)
                        stop.assert_not_called()
                self.assertEqual(marker.read_text(), "changed receipt" if fault == "changed_shared_marker" else content)
                # The older M8 provider's own exact one-shot path is now spent
                # even if display verification/attach did not start the game.
                self.assertTrue((path / ".s5-stationary-m8.once").is_file())

    def test_xwayland_warning_reaches_identity_from_accepted_checks_only(self):
        for stderrs, expected in (
            ((b"", b""), False), ((WARNING, b""), True), ((b"", WARNING), True),
            ((WARNING + b"unexpected\n",), None),
        ):
            with self.subTest(stderrs=stderrs):
                p = DeckStationaryProvider(self.setup_path())
                p.conn = CONNECTION
                p.approval = {"refresh": 59.94}

                def checks(*_):
                    try:
                        for _ in stderrs:
                            p._verify_display()
                    except Blocked as failure:
                        return {"result": int(failure.result)}
                    return {"result": 0}

                replies = [SimpleNamespace(returncode=0, stderr=stderr, stdout=GOOD) for stderr in stderrs]
                with patch.object(p, "prior", return_value=1000), \
                        patch("s5_stationary_cli.run", side_effect=checks), \
                        patch("s5_stationary_provider.deck.connection", return_value=CONNECTION), \
                        patch("s5_stationary_display.subprocess.run", side_effect=replies) as query:
                    row = self.cli(p)
                self.assertEqual(query.call_count, len(stderrs))
                self.assertIs(row["launch"], False)
                if expected is None:
                    self.assertEqual(row["result"], Result.PREFLIGHT)
                    self.assertIsNone(row["identity"])
                    self.assertNotIn("xwayland_warning", p.safe_facts)
                else:
                    self.assertEqual(row["result"], 0)
                    self.assertEqual(row["identity"], {"xwayland_warning": expected})
                    self.assertIs(row["identity"]["xwayland_warning"], expected)

    def test_changed_session_refuses_without_trying_another_display(self):
        p = DeckStationaryProvider(self.setup_path())
        p.approval = self.admission()
        p.conn = CONNECTION
        p.approval["refresh"] = 59.94
        different = (":2", *CONNECTION[1:])
        reply = SimpleNamespace(returncode=0, stderr=b"", stdout=GOOD)
        for paths, calls in (([different], 0), ([CONNECTION, different], 1)):
            with self.subTest(paths=paths), \
                    patch("s5_stationary_provider.deck.connection", side_effect=paths), \
                    patch("s5_stationary_display.subprocess.run", return_value=reply) as query:
                with self.assertRaises(Blocked):
                    p._verify_display()
                self.assertEqual(query.call_count, calls)
                self.assertNotIn("xwayland_warning", p.safe_facts)

    @staticmethod
    def admission():
        return dict(m12="a"*40, reviewed_head="b"*40, tree="c"*40,
                    checks={key: 1 for key in ("linux","hd-sanitizers","changed-format")},
                    review="review-id", review_model="Astra 6.2 High",
                    fixture="/fixture", install="/install", store="/store", live="/live",
                    protected=["/live"], prior_elapsed_ms=1000, seed_map=1,
                    tile=[12,13], origin=[-50,60], refresh=60,
                    image_id="sha256:"+"d"*64, compiler="GNU 11.4.0", cache_sha256="e"*64,
                    zip_sha256="f"*64, binary_sha256="0"*64, store_sha256="1"*64, pack_manifest_sha256="2"*64,
                    local_dependencies={}, default_cache_absent=True,
                    no_game=dict(sha="a"*40, positive=True, negative=True, cleanup=True, tmp_entries=0))

    def test_admission_strict_and_fixture_exact_m12(self):
        original = self.admission()
        self.assertEqual(parse_admission(json.dumps(original).encode()), original)
        historical = {key: value for key, value in original.items() if key != "m12"}
        for key in ("m4", "m7", "m8", "m9", "m10", "m11"):
            with self.subTest(key=key), self.assertRaises(Blocked):
                parse_admission(json.dumps(historical | {key: original["m12"]}).encode())
        variants = [dict(unexpected=True), dict(review_model="other"), dict(checks={}),
                    dict(default_cache_absent=False), dict(default_cache_absent=1),
                    dict(local_dependencies={"SDL3": {"path": "/tmp/authored", "sha": "1"*40}}),
                    dict(local_dependencies=[]),
                    dict(no_game={**original["no_game"], "sha": "2"*40}),
                    dict(no_game={**original["no_game"], "cleanup": False}),
                    dict(no_game={**original["no_game"], "negative": False}),
                    dict(no_game={**original["no_game"], "positive": False})]
        for update in variants:
            with self.subTest(update=update), self.assertRaises(Blocked):
                parse_admission(json.dumps(original | update).encode())
        with self.assertRaises(Blocked):
            parse_admission(b'{"m12":"a","m12":"b"}')


    def test_prior_reads_only_the_new_admission_and_preserves_old_private_evidence(self):
        path = self.setup_path()
        p = DeckStationaryProvider(path)
        original = self.admission()
        historical = {key: value for key, value in original.items() if key != "m12"}
        previous_files = {}
        for era in ("m9", "m10", "m11"):
            previous = path / f".s5-stationary-{era}-approval.json"
            previous.write_text(json.dumps(historical | {era: original["m12"]}))
            previous.chmod(0o400)
            retained = path / f".s5-stationary-{era}-private" / "copy-manifest.json"
            retained.parent.mkdir(mode=0o700)
            retained.write_bytes(f"{era} historical evidence".encode("ascii"))
            previous_files[previous] = previous.read_bytes()
            previous_files[retained] = retained.read_bytes()
        before = previous_files[path / ".s5-stationary-m11-approval.json"]

        @contextmanager
        def authored_state():
            p.state = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                yield
            finally:
                os.close(p.state)

        self.assertEqual(ADMISSION, ".s5-stationary-m12-approval.json")
        self.assertEqual(PRIVATE_EVIDENCE, ".s5-stationary-m12-private")
        with patch.object(p, "locked", authored_state):
            with self.assertRaises(FileNotFoundError):
                p.prior()
            receipt = path / ADMISSION
            receipt.write_bytes(before)
            receipt.chmod(0o400)
            with self.assertRaises(Blocked):
                p.prior()
            receipt.chmod(0o600)
            receipt.write_text(json.dumps(original))
            receipt.chmod(0o400)
            self.assertEqual(p.prior(), original["prior_elapsed_ms"])

        for previous, contents in previous_files.items():
            self.assertEqual(previous.read_bytes(), contents)
        self.assertFalse((path / CONTROL_RECEIPT).exists())
        self.assertFalse((path / PRIVATE_EVIDENCE).exists())


class ProviderCopyTests(unittest.TestCase):
    def setUp(self):
        fixture = authored_copy.StationaryCopy()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        # This authored control exercises the existing reviewed removal path.
        # Its accepted component alphabet does not include spaces.
        src = fixture.original / "modules/Arcanum"
        for root in (src, fixture.retained / "Arcanum", fixture.backup):
            (root / "Slot0001 authored.gsi").rename(root / "Slot0001-authored.gsi")
        receipt = fixture.original / "SHA256SUMS"
        receipt.write_bytes(receipt.read_bytes().replace(b"Slot0001 authored.gsi", b"Slot0001-authored.gsi"))
        self.source = fixture
        root = fixture.original.parent
        self.test_root = root / "test-root"
        self.test_root.mkdir(mode=0o700)
        state = root / "state"
        state.mkdir(mode=0o700)
        self.state = state
        approved = authored_copy.copies.sha(receipt)
        p = DeckStationaryProvider(root)
        p.state = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, p.state)
        p.generation = self.test_root / "S5-mount-fixture-sample"
        p.generation.mkdir(mode=0o700)
        p.case = p.generation / "positive"
        p.case.mkdir(mode=0o700)
        fixture.retained.rename(p.case / "modules")
        prepare_overlay(p.case)
        (p.case / "scenario.txt").write_bytes(b"load\nstill 3\nend\n")
        self.log = p.case / "engine.private.log"
        self.log.write_bytes(b"local only authored output")
        self.log.chmod(0o600)
        log = self.log.lstat()
        p.engine_log_identity = log.st_dev, log.st_ino
        p.ids = capture_fixture_identity(self.test_root, p.generation, p.case)
        p.args = SimpleNamespace(fixture=fixture.original, install=fixture.install)
        p.live = root / "real-save-control"
        shutil.copytree(fixture.original / "modules", p.live)
        p.package = fixture.archive
        p.approval = {"m12": "a" * 40, "zip_sha256": fixture.candidate_sha}
        p.started, p.finished = fixture.stamp - 1, fixture.stamp + 1
        p.verified_container = ("1" * 64, "2" * 32)
        p.transport = SimpleNamespace(owned=SimpleNamespace(id="1" * 64, token="2" * 32),
                                      attach_attempted=True, running_confirmed=True,
                                      cleanup_attempted=True, cleanup_failed=False)
        self.p = p
        self.ns = 10**9
        self.create = 2 * self.ns + 123456789
        self.died = self.create + 4 * self.ns
        p.engine_log_query_begin = self.ns + 1
        p.wall_clock = lambda: self.create + 8 * self.ns + 1
        os.utime(self.log, ns=(self.create, self.died))
        self.events = self.lifecycle("create", "init", "start", "attach", "died", "cleanup", "remove")
        self.journal_stderr = ""
        journal = patch("s5_stationary_provider.guard.run_podman", side_effect=self.podman_journal)
        self.journal = journal.start()
        self.addCleanup(journal.stop)
        for fake in (patch.object(os, "O_PATH", getattr(os, "O_PATH", os.O_NONBLOCK), create=True),
                     patch("s5_mount_fixture_cleanup.statx_birth_ns", side_effect=self.birth)):
            fake.start()
            self.addCleanup(fake.stop)
        for scope, value in (("DECK_TEST_ROOT", self.test_root), ("guard.APPROVED_FIXTURE", approved),
                             ("recheck_container_absence", lambda _: None)):
            fake = patch("s5_stationary_provider." + scope, value)
            fake.start()
            self.addCleanup(fake.stop)

    def lifecycle(self, *statuses):
        from s5_stationary_provider import deck, guard
        return [{"ID": self.p.transport.owned.id, "Image": deck.IMAGE, "Name": "authored",
                 "Type": "container", "Status": status, "Attributes": {guard.LABEL: self.p.transport.owned.token},
                 "timeNano": ({"create": self.create, "init": self.create + self.ns,
                               "start": self.create + 2 * self.ns, "attach": self.create + 3 * self.ns,
                               "died": self.died, "cleanup": self.died + self.ns,
                               "remove": self.died + 2 * self.ns}[status])} for status in statuses]

    def birth(self, fd, expected):
        self.assertEqual((os.fstat(fd).st_dev, os.fstat(fd).st_ino), (expected.st_dev, expected.st_ino))
        self.assertIn(expected.st_ino, (self.p.engine_log_identity[1], self.p.ids[1][1]))
        return self.create - (1 if stat.S_ISREG(expected.st_mode) else 2)

    def podman_journal(self, *args, timeout):
        from s5_stationary_provider import guard
        self.assertEqual(args, ("events", "--since", "1970-01-01T00:00:01.000000001Z",
                                "--until", "1970-01-01T00:00:10.123456790Z", "--stream=false",
                                "--filter", "type=container", "--filter", f"container={self.p.transport.owned.id}",
                                "--filter", f"label={guard.LABEL}={self.p.transport.owned.token}", "--format", "json"))
        self.assertEqual(timeout, 8)
        return SimpleNamespace(returncode=0, stderr=self.journal_stderr,
                               stdout="".join(json.dumps(row) + "\n" for row in self.events))

    def reserve_cleanup(self):
        p = self.p
        install = p.args.install
        install_id = install.lstat()
        p.args.protected = [p.live]
        (install / ".ard-test-install").write_text(
            f"source={p.live}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        p.install_identity = install_id.st_dev, install_id.st_ino
        p.reserved = True
        return p

    def test_real_classifier_and_owned_cleanup_keep_private_manifest(self):
        p = self.p
        snapshot = p.post_manifests()
        self.assertIsNotNone(snapshot.copy)
        proof = p.classify_owned_copy(snapshot)
        self.assertIsNotNone(proof)
        self.assertEqual(proof.recorded_operations, 0)
        evidence = self.state / PRIVATE_EVIDENCE / "copy-manifest.json"
        self.assertEqual(evidence.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(evidence.stat().st_mode & 0o777, 0o600)
        row = json.loads(evidence.read_bytes())
        self.assertEqual(row["m12"], p.approval["m12"])
        self.assertFalse(row.keys() & {"m9", "m10", "m11"})
        self.assertEqual({f["path"]: (f["size"], f["sha256"]) for f in row["files"]}, snapshot.copy[0])
        self.assertTrue(p.remove_owned_copy())
        self.assertFalse(p.generation.exists())
        self.assertEqual(json.loads(evidence.read_bytes()), row)

    def test_live_cleanup_records_matched_spaces_privately(self):
        p = self.p
        install = p.args.install
        original_install = install.parent / "authored-protected-install"
        original_install.mkdir()
        (install / ".ard-test-install").write_text(
            f"source={original_install}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        p.args.protected = [original_install]
        lower = install / "authored spaced file"
        lower.write_bytes(b"authored lower")
        upper_root = p.case / "game-upper"
        (upper_root / lower.name).write_bytes(b"authored upper")
        current = upper_root / "modules/Arcanum/Save/Current"
        current.mkdir(parents=True)
        (current / "authored scratch file").write_bytes(b"authored upper scratch")
        st = install.lstat()
        p.install_identity = st.st_dev, st.st_ino
        p.reserved = True
        open_real = os.open
        log_opens = []

        def observe_open(path, flags, *args, **kwargs):
            if path == self.log.name:
                self.assertEqual(flags, os.O_PATH | os.O_NOFOLLOW)
                self.assertIsNotNone(kwargs.get("dir_fd"))
                log_opens.append(path)
            return open_real(path, flags, *args, **kwargs)

        with patch("s5_stationary_provider.cleanup_owned_fixture", wraps=cleanup_owned_fixture) as cleanup, \
                patch.object(os, "open", side_effect=observe_open):
            self.assertTrue(p.remove_owned_copy())
        self.assertEqual(log_opens, [self.log.name])
        options = cleanup.call_args.kwargs
        self.assertIs(options["allow_kernel_whiteout"], True)
        self.assertEqual(options["record_permission_event"], p._record_permission_event)
        self.assertEqual(options["engine_log_lifecycle"], (self.create, self.died))
        self.assertEqual(options["engine_log_identity"], p.engine_log_identity)
        self.journal.assert_called_once()
        self.assertNotIn("approved_fixture_modules_fd", options)
        self.assertNotIn("approved_fixture_modules_identity", options)
        plan = self.state / PRIVATE_EVIDENCE / "cleanup-permission-plan.json"
        self.assertEqual(json.loads(plan.read_bytes()), {"work_0000": 0, "fixture_copy_0500": 0})
        self.assertEqual(plan.stat().st_mode & 0o777, 0o600)
        log = self.state / PRIVATE_EVIDENCE / "cleanup-engine-log.json"
        self.assertEqual(json.loads(log.read_bytes()), {"class": "engine_private_log", "size": 26})
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        count = self.state / PRIVATE_EVIDENCE / "cleanup-spaces.json"
        self.assertEqual(json.loads(count.read_bytes()), {"space_entries": 2})
        self.assertEqual(count.stat().st_mode & 0o777, 0o600)
        self.assertFalse(p.generation.exists())
        self.assertEqual(lower.read_bytes(), b"authored lower")

    def test_live_cleanup_durably_keeps_separate_work_events_after_failure(self):
        p = self.p
        install = p.args.install
        install_id = install.lstat()
        p.args.protected = [p.live]
        p.install_identity = install_id.st_dev, install_id.st_ino
        p.reserved = True
        work = p.case / "game-work/work"
        work.mkdir(parents=True)
        pinned = work.lstat()
        identity = {"device": pinned.st_dev, "inode": pinned.st_ino}

        def stopped_cleanup(*args, record_work_event, record_permission_event, **kwargs):
            record_permission_event("permission_plan", {"work_0000": 1, "fixture_copy_0500": 0})
            record_work_event("work_before_chmod", identity)
            record_work_event("chmod_applied", {"applied": True})
            record_work_event("work_after_chmod", identity)
            raise CleanupFailure(errno.EINVAL, "game-work/work")

        with patch("s5_stationary_provider.cleanup_owned_fixture", side_effect=stopped_cleanup):
            with self.assertRaises(CleanupFailure):
                p.remove_owned_copy()
        private = self.state / PRIVATE_EVIDENCE
        for filename, contents in (
            ("cleanup-permission-plan.json", {"work_0000": 1, "fixture_copy_0500": 0}),
            ("cleanup-work-before-chmod.json", identity),
            ("cleanup-chmod-applied.json", {"applied": True}),
            ("cleanup-work-after-chmod.json", identity),
        ):
            record = private / filename
            self.assertEqual(json.loads(record.read_bytes()), contents)
            self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        self.assertTrue((private / "cleanup-failure.json").is_file())
        self.assertTrue(p.case.is_dir())

    def test_live_cleanup_stops_before_chmod_or_unlink_if_plan_cannot_be_recorded(self):
        p = self.p
        install = p.args.install
        original_install = install.parent / "authored-plan-protected"
        original_install.mkdir()
        (install / ".ard-test-install").write_text(
            f"source={original_install}\ncreated=authored\nsource_fingerprint={'0' * 64}\n")
        p.args.protected = [original_install]
        installed = install.lstat()
        p.install_identity = installed.st_dev, installed.st_ino
        p.reserved = True
        work = p.case / "game-work/work"
        work.mkdir(parents=True)
        work.chmod(0)
        retained = p.case / "game-upper/retained"
        retained.write_bytes(b"untouched authored file")
        real_write = p._write_private_attempt_record

        def write(filename, data):
            if filename == "cleanup-permission-plan.json":
                self.assertEqual(data, {"work_0000": 1, "fixture_copy_0500": 0})
                raise OSError(errno.ENOSPC, "authored audit write failure")
            real_write(filename, data)

        try:
            with patch.object(p, "_write_private_attempt_record", side_effect=write), \
                    patch("s5_mount_fixture_cleanup._reopen_work") as repair, \
                    patch("s5_mount_fixture_cleanup._remove") as remove:
                with self.assertRaises(OSError) as exc:
                    p.remove_owned_copy()
            self.assertEqual(exc.exception.errno, errno.ENOSPC)
            repair.assert_not_called()
            remove.assert_not_called()
            self.assertEqual(stat.S_IMODE(work.lstat().st_mode), 0)
            self.assertEqual(retained.read_bytes(), b"untouched authored file")
            private = self.state / PRIVATE_EVIDENCE
            self.assertEqual({name.name for name in private.iterdir()}, {"cleanup-failure.json"})
        finally:
            work.chmod(0o700)  # Test fixture teardown only.

    def test_permission_plan_rejects_noncount_fields_and_unreserved_writes(self):
        p = self.p
        valid = {"work_0000": 0, "fixture_copy_0500": 0}
        with self.assertRaises(Blocked):
            p._record_permission_event("permission_plan", valid)
        p.reserved = True
        for event, row in (
            ("directory_chmod_applied", valid), ("permission_plan", valid | {"path": "/ignored"}),
            ("permission_plan", valid | {"work_0000": True}),
            ("permission_plan", valid | {"fixture_copy_0500": 1}),
        ):
            with self.subTest(event=event, row=row), self.assertRaises(Blocked):
                p._record_permission_event(event, row)
        for row in ({"class": "engine_private_log", "size": -1},
                    {"class": "engine_private_log", "size": True},
                    {"class": "engine_private_log", "size": p.max_log + 1},
                    {"class": "engine_private_log", "size": 0, "contents": "not metadata"},
                    {"class": "different", "size": 0}):
            with self.subTest(row=row), self.assertRaises(Blocked):
                p._record_permission_event("engine_log_validated", row)
        self.assertFalse((self.state / PRIVATE_EVIDENCE).exists())

    def test_unreserved_preparation_cleanup_has_no_live_audit_callbacks(self):
        p = self.p
        with patch("s5_stationary_provider.cleanup_owned_fixture", wraps=cleanup_owned_fixture) as cleanup:
            self.assertTrue(p.remove_owned_copy())
        self.assertEqual(set(cleanup.call_args.kwargs), {"removal"})
        self.journal.assert_not_called()
        self.assertFalse((self.state / PRIVATE_EVIDENCE).exists())

    def test_reserved_cleanup_refuses_without_verified_install_identity(self):
        p = self.p
        p.reserved = True
        self.assertIsNone(p.install_identity)
        with patch("s5_stationary_provider.cleanup_owned_fixture") as cleanup:
            with self.assertRaises(Blocked):
                p.remove_owned_copy()
            cleanup.assert_not_called()
        self.assertTrue(p.case.is_dir())
        evidence = self.state / PRIVATE_EVIDENCE / "cleanup-failure.json"
        self.assertTrue(evidence.is_file())

    def test_reserved_unattached_cleanup_demands_real_died_record(self):
        p = self.reserve_cleanup()
        p.transport.attach_attempted = False
        p.transport.running_confirmed = False
        self.events = self.lifecycle("create", "init", "died", "cleanup", "remove")
        self.assertTrue(p.remove_owned_copy())
        self.journal.assert_called_once()
        self.assertFalse(self.log.exists())

    def test_missing_ambiguous_or_unowned_lifecycle_never_calls_cleanup(self):
        p = self.reserve_cleanup()
        authored = self.events.copy()
        from s5_stationary_provider import guard
        refused = (
            authored[:4] + authored[5:],
            authored + [authored[-1]],
            authored[:2] + [authored[3], authored[2]] + authored[4:],
            authored[:4] + [authored[4] | {"ID": "3" * 64}] + authored[5:],
            authored[:4] + [authored[4] | {"Attributes": {guard.LABEL: "3" * 32}}] + authored[5:],
            authored[:4] + [authored[4] | {"Image": "not the SDK"}] + authored[5:],
            authored[:4] + [authored[4] | {"Name": "different"}] + authored[5:],
            authored[:4] + [authored[4] | {"timeNano": True}] + authored[5:],
            authored[:4] + [authored[4] | {"timeNano": p.wall_clock() + self.ns}] + authored[5:],
        )
        with patch("s5_stationary_provider.cleanup_owned_fixture") as cleanup, \
                patch.object(p, "_write_private_attempt_record") as record:
            for index, rows in enumerate(refused):
                with self.subTest(index=index):
                    self.events = rows
                    with self.assertRaises(CleanupFailure) as failure:
                        p.remove_owned_copy()
                    self.assertEqual(failure.exception.errno, errno.EINVAL)
                    self.assertEqual(failure.exception.relative_path, "engine_private_log")
            cleanup.assert_not_called()
            self.assertEqual(record.call_count, len(refused))
            self.assertTrue(all(call.args[0] == "cleanup-failure.json" for call in record.call_args_list))
        self.assertTrue(self.log.is_file())

    def test_no_journal_or_window_does_not_substitute_wrapper_times(self):
        p = self.reserve_cleanup()
        self.assertIsNotNone(p.started)
        self.assertIsNotNone(p.finished)
        with patch("s5_stationary_provider.cleanup_owned_fixture") as cleanup, \
                patch.object(p, "_write_private_attempt_record"):
            original = p.engine_log_query_begin
            p.engine_log_query_begin = None
            with self.assertRaises(CleanupFailure) as failure:
                p.remove_owned_copy()
            self.assertEqual(failure.exception.errno, errno.EINVAL)
            self.journal.assert_not_called()
            p.engine_log_query_begin = original
            self.journal.side_effect = subprocess.TimeoutExpired(["authored journal"], 8)
            with self.assertRaises(CleanupFailure) as failure:
                p.remove_owned_copy()
            self.assertEqual(failure.exception.errno, errno.EIO)
            self.journal.side_effect = self.podman_journal
            self.journal_stderr = "authored event read error despite complete JSON lines and return code zero"
            with self.assertRaises(CleanupFailure) as failure:
                p.remove_owned_copy()
            self.assertEqual(failure.exception.errno, errno.EINVAL)
            cleanup.assert_not_called()
            self.assertEqual(self.journal.call_count, 2)
        self.assertTrue(self.log.is_file())

    def test_live_cleanup_requires_staged_inode_even_with_exact_journal(self):
        p = self.reserve_cleanup()
        original = self.log.with_name("old-engine-log")
        self.log.rename(original)
        self.log.write_bytes(b"authored replacement")
        self.log.chmod(0o600)
        original.unlink()
        with patch("s5_mount_fixture_cleanup._reopen_work") as repair, \
                patch("s5_mount_fixture_cleanup._remove") as remove:
            with self.assertRaises(CleanupFailure) as failure:
                p.remove_owned_copy()
        self.journal.assert_called_once()
        self.assertEqual(failure.exception.errno, errno.ESTALE)
        repair.assert_not_called()
        remove.assert_not_called()
        self.assertTrue(self.log.is_file())
        self.assertFalse((self.state / PRIVATE_EVIDENCE / "cleanup-engine-log.json").exists())

    def test_log_audit_failure_preserves_case_before_any_mutation(self):
        p = self.reserve_cleanup()
        work = p.case / "game-work/work"
        work.mkdir(mode=0o700)
        work.chmod(0)
        self.addCleanup(work.chmod, 0o700)
        writer = p._write_private_attempt_record

        def write(filename, data):
            if filename == "cleanup-engine-log.json":
                raise OSError(errno.ENOSPC, "authored log audit write failure")
            writer(filename, data)

        with patch.object(p, "_write_private_attempt_record", side_effect=write), \
                patch("s5_mount_fixture_cleanup._reopen_work") as repair, \
                patch("s5_mount_fixture_cleanup._remove") as remove:
            with self.assertRaises(OSError) as failure:
                p.remove_owned_copy()
        self.assertEqual(failure.exception.errno, errno.ENOSPC)
        repair.assert_not_called()
        remove.assert_not_called()
        self.assertTrue(self.log.is_file())
        self.assertEqual(stat.S_IMODE(work.lstat().st_mode), 0)
        self.assertTrue((self.state / PRIVATE_EVIDENCE / "cleanup-permission-plan.json").is_file())
        self.assertFalse((self.state / PRIVATE_EVIDENCE / "cleanup-engine-log.json").exists())

    def test_added_outsider_wrong_package_time_failed_conflict_keep_evidence(self):
        p = self.p
        world = p.case / "modules/Arcanum/WorldUpdates"
        log = world / "updates.log"
        backup = log.read_bytes()
        bad = world / "bad"
        sha = p.approval["zip_sha256"]
        start = p.started
        for fault in ("outside", "sha", "time", "failed", "conflict"):
            with self.subTest(fault=fault):
                if fault == "outside":
                    bad.write_bytes(b"authored")
                elif fault == "sha":
                    p.approval["zip_sha256"] = "0" * 64
                elif fault == "time":
                    p.started = self.source.stamp + 1
                else:
                    log.write_bytes(backup + (f"{self.source.stamp}\tSlot0001\texample.pack\tsafe-op"
                                              f"\t{fault}\tDetail\n").encode())
                self.assertIsNone(p.classify_owned_copy(p.post_manifests()))
                self.assertTrue(p.case.is_dir())
                self.assertFalse((self.state / PRIVATE_EVIDENCE).exists())
                log.write_bytes(backup)
                bad.unlink(missing_ok=True)
                p.approval["zip_sha256"] = sha
                p.started = start

    def test_retained_outside_worldupdates_or_wrong_backup_member_digest_reports_copy_changed(self):
        p = self.p
        case_modules = p.case / "modules/Arcanum"
        outsiders = case_modules / "unapproved-outside-worldupdates"
        backup_member = next((case_modules / "WorldUpdates").glob("before-*/example.pack-2/runtime.rwp"))
        wanted = backup_member.read_bytes()
        for fault, reason in (("outside", "unexpected_copy_file"),
                              ("member_digest", "backup_content_digest_mismatch")):
            with self.subTest(fault=fault):
                if fault == "outside":
                    outsiders.write_bytes(b"not an approved WorldUpdates derivative")
                else:
                    backup_member.write_bytes(b"wrong member bytes; package and admission pins unchanged")
                scratch = TemporaryDirectory()
                self.addCleanup(scratch.cleanup)
                fake = Authored(Path(scratch.name).resolve())
                source = p.post_manifests()
                self.assertIsNotNone(source.source)
                self.assertIsNotNone(source.live)
                fake.manifests = lambda: Snapshot(source.source, source.source, source.live)
                fake.post_manifests = p.post_manifests
                fake.classify_owned_copy = p.classify_owned_copy
                row = execute(fake)
                self.assertEqual((row["result"], row["copy_outcome"]),
                                 (Result.COPY_CHANGED, "changed"))
                self.assertFalse(row["copy_same"] or row["copy_removed"])
                self.assertIsNone(row["copy_backup"])
                self.assertNotIn("remove", fake.calls)
                self.assertTrue(p.case.exists())
                self.assertFalse((self.state / PRIVATE_EVIDENCE).exists())
                refusal = p.case / "copy-classification.private.json"
                self.assertEqual(json.loads(refusal.read_bytes()), {"reason": reason})
                self.assertNotIn(reason, json.dumps(row))
                refusal.unlink()
                outsiders.unlink(missing_ok=True)
                backup_member.write_bytes(wanted)

    def test_existing_directory_or_symlink_never_used_for_evidence(self):
        p = self.p
        blocked = self.state / PRIVATE_EVIDENCE
        target = self.state / "other-private"
        target.mkdir()
        for link in (False, True):
            with self.subTest(link=link):
                if link:
                    blocked.symlink_to(target, target_is_directory=True)
                else:
                    blocked.mkdir()
                self.assertIsNone(p.classify_owned_copy(p.post_manifests()))
                self.assertTrue(p.case.exists())
                self.assertFalse(list(target.iterdir()))
                blocked.unlink() if link else blocked.rmdir()

    def test_evidence_fsync_or_missing_owned_receipt_cannot_admit_cleanup(self):
        p = self.p
        p.transport.cleanup_attempted = False
        self.assertIsNone(p.classify_owned_copy(p.post_manifests()))
        self.assertFalse((self.state / PRIVATE_EVIDENCE).exists())
        self.assertTrue(p.case.is_dir())
        p.transport.cleanup_attempted = True
        with patch("s5_stationary_provider.os.fsync", side_effect=OSError("test")):
            self.assertIsNone(p.classify_owned_copy(p.post_manifests()))
        self.assertTrue(p.case.is_dir())


if __name__ == "__main__":
    unittest.main()
