"""Authored-only M4 entry point, reservation, and content binding tests."""
from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from s5_stationary import Blocked, Result
from s5_stationary_boundary import CONTROL_RECEIPT, claim_in_state
from s5_stationary_cli import main
from s5_stationary_provider import DeckStationaryProvider, parse_admission
from test_s5_stationary_backend import Transport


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
        self.safe_facts = {"m4": verified.sha}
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
        p.approval = {"m4": "a"*40, **{key+"_sha256": sha256(values[field]).hexdigest()
                      for key, field in (("zip","package"),("binary","binary"),("cache","cache"))}}
        with patch("s5_stationary_provider.deck.checked_sha"):
            p._build(full=False)
            for name in ("binary", "package"):
                with self.subTest(name=name):
                    (path / name).write_bytes(b"changed")
                    with self.assertRaises(Blocked):
                        p._build(full=False)
                    (path / name).write_bytes(values[name])

    @staticmethod
    def admission():
        return dict(m4="a"*40, reviewed_head="b"*40, tree="c"*40,
                    checks={key: 1 for key in ("linux","hd-sanitizers","changed-format")},
                    review="review-id", review_model="Astra 6.2 High",
                    fixture="/fixture", install="/install", store="/store", live="/live",
                    protected=["/live"], prior_elapsed_ms=1000, seed_map=1,
                    tile=[12,13], origin=[-50,60], refresh=60,
                    image_id="sha256:"+"d"*64, compiler="GNU 11.4.0", cache_sha256="e"*64,
                    zip_sha256="f"*64, binary_sha256="0"*64, store_sha256="1"*64, pack_manifest_sha256="2"*64,
                    local_dependencies={}, default_cache_absent=True,
                    no_game=dict(sha="a"*40, positive=True, negative=True, cleanup=True, tmp_entries=0))

    def test_admission_strict_and_fixture_exact_m4(self):
        original = self.admission()
        self.assertEqual(parse_admission(json.dumps(original).encode()), original)
        variants = [dict(unexpected=True), dict(review_model="other"), dict(checks={}),
                    dict(default_cache_absent=False),
                    dict(no_game={**original["no_game"], "sha": "2"*40}),
                    dict(no_game={**original["no_game"], "cleanup": False})]
        for update in variants:
            with self.subTest(update=update), self.assertRaises(Blocked):
                parse_admission(json.dumps(original | update).encode())
        with self.assertRaises(Blocked):
            parse_admission(b'{"m4":"a","m4":"b"}')


if __name__ == "__main__":
    unittest.main()
