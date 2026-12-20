"""Asset-free MRV-796 §12 proof and filesystem doubles. No game entry point."""
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from s5_movement_admission import FIXTURE_RECEIPT, M13, PROBE_RECEIPT, FinalizedProbe, MovementAdmission, fixture_admissible
from s5_movement_wire import ATTACHMENTS, MAX_COUNTER, PREFIX, parse_walk_observed
from s5_stationary import NATIVE_DEADLINE_MS, Blocked, Cleanup, Result, Terminal
from s5_stationary_boundary import CONTROL_RECEIPT, claim_identity

CONTROL_PLAN = sha256(b"authored M13 plan pin").hexdigest()
M13_CONTENT = f"{M13} {CONTROL_PLAN}\n".encode("ascii")
PROBE_PINS = dict(m13_plan_sha256=CONTROL_PLAN, probe_build_sha="b" * 40,
                  probe_plan_sha256=sha256(b"authored movement plan pin").hexdigest())


@contextmanager
def owned_fd(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


def observed(**changes):
    record = dict(event="walk_observed", script_counts=[[0, 0, 0] for _ in range(ATTACHMENTS)],
                  sector_walk_delta=[0, 0, 0], walk_observation_complete=True)
    record.update(changes)
    return record


def packet(record):
    return PREFIX + json.dumps(record, separators=(",", ":")).encode("ascii") + b"\n"


def observation(**changes):
    return parse_walk_observed(packet(observed(**changes)))


class WalkWireTests(unittest.TestCase):
    def invalid(self, line):
        with self.assertRaises(Blocked) as blocked:
            parse_walk_observed(line)
        self.assertIs(blocked.exception.result, Result.PROTOCOL)

    def test_strict_shape_and_integer_bounds(self):
        for bad in (-1, MAX_COUNTER + 1, True, 0.0, "0", None):
            with self.subTest(bad=bad):
                row = observed()
                row["script_counts"][18][1] = bad
                self.invalid(packet(row))
                self.invalid(packet(observed(sector_walk_delta=[0, bad, 0])))
        for field in ("script_counts", "sector_walk_delta", "walk_observation_complete"):
            row = observed()
            del row[field]
            self.invalid(packet(row))
        self.invalid(packet(observed(script_counts=[[0] * 3] * (ATTACHMENTS - 1))))
        row = observed()
        row["script_counts"][0].append(0)
        self.invalid(packet(row))
        self.invalid(packet(observed(sector_walk_delta=[0, 0])))
        self.invalid(packet(observed(walk_observation_complete=1)))
        self.invalid(packet(observed(outcome="A")))
        self.invalid(packet(observed(event="teardown")))

    def test_requires_exactly_one_observed_packet_not_a_terminal_event(self):
        good = packet(observed())
        for line in (None, good.decode(), good[:-1], good[:-1] + b"\r\n", good + good,
                     good.replace(PREFIX, b"ARC_ROUTE_CONTROL ", 1), good[:-2] + b'} ' * 4096,
                     good.replace(b'"event":', b'"event":"walk_observed","event":', 1),
                     good.replace(b'"event":', b'"\xff":0,"event":', 1),
                     PREFIX + b"[" * 1500 + b"\n"):
            with self.subTest(prefix=repr(line)[:75]):
                self.invalid(line)

    def test_counts_are_passive_and_only_explicit_complete_zero_allows_fixture(self):
        self.assertTrue(observation().fixture_safe())
        self.assertFalse(observation(walk_observation_complete=False).fixture_safe())
        counts = observed()["script_counts"]
        counts[-1][2] = MAX_COUNTER
        self.assertTrue(observation(script_counts=counts, sector_walk_delta=[1, 2, 3]).fixture_safe())
        for column in (0, 1):
            counts[-1][column] = 1
            self.assertFalse(observation(script_counts=counts).fixture_safe())
            counts[-1][column] = 0


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.state = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.state)
        self.control = self.root / CONTROL_RECEIPT
        self.probe = self.root / PROBE_RECEIPT
        self.fixture = self.root / FIXTURE_RECEIPT

    def authored_control(self, content=M13_CONTENT):
        self.control.write_bytes(content)
        self.control.chmod(0o600)
        return claim_identity(self.control.lstat())

    def provider(self, **overrides):
        return MovementAdmission(self.state, **(PROBE_PINS | overrides))

    def refused(self, action):
        with self.assertRaises(Blocked) as blocked:
            action()
        self.assertIs(blocked.exception.result, Result.PREFLIGHT)

    def final(self, reservation, **changes):
        values = dict(reservation=reservation, outcome="A", verified_report_sha256="c" * 64,
                      route_and_survey_verified=True, native_clean_end=True,
                      terminal=Terminal(0, teardown_observed=True),
                      cleanup=Cleanup(True, True, True, True, True), keyboard_events=0, mouse_events=0,
                      save_invoked=False, observation=observation(), scenario_elapsed_ms=6000)
        return FinalizedProbe(**(values | changes))

    def test_requires_exact_spent_m13_with_independent_plan_pin(self):
        self.refused(self.provider().reserve_probe)
        self.assertFalse(self.probe.exists())
        for content in (b"", M13_CONTENT + b"\n", M13_CONTENT.replace(b"515ef022", b"deadbeef"),
                        f"{M13} {'d' * 64}\n".encode()):
            with self.subTest(content=content[:12]):
                marker = self.authored_control(content)
                self.refused(self.provider().reserve_probe)
                self.assertEqual(self.control.read_bytes(), content)
                self.assertEqual(claim_identity(self.control.lstat()), marker)
                self.assertFalse(self.probe.exists())
        marker = self.authored_control()
        self.refused(self.provider(m13_plan_sha256="d" * 64).reserve_probe)
        self.assertEqual(claim_identity(self.control.lstat()), marker)
        self.assertFalse(self.probe.exists())

    def test_read_only_control_rejects_link_fifo_directory_or_weak_mode(self):
        target = self.root / "authored"
        target.write_bytes(M13_CONTENT)
        target.chmod(0o600)
        self.control.symlink_to(target)
        self.refused(self.provider().reserve_probe)
        self.control.unlink()
        os.link(target, self.control)
        self.refused(self.provider().reserve_probe)
        self.control.unlink()
        os.mkfifo(self.control, 0o600)
        self.refused(self.provider().reserve_probe)
        self.control.unlink()
        self.control.mkdir()
        self.refused(self.provider().reserve_probe)
        self.control.rmdir()
        self.authored_control()
        self.control.chmod(0o640)
        self.refused(self.provider().reserve_probe)
        self.assertEqual(target.read_bytes(), M13_CONTENT)
        self.assertEqual(self.control.read_bytes(), M13_CONTENT)
        self.assertFalse(self.probe.exists())

    def test_global_probe_slot_not_keyed_by_build_or_plan(self):
        control_id = self.authored_control()
        first = self.provider().reserve_probe()
        original = self.probe.read_bytes()
        self.assertEqual(first.receipt_sha256, sha256(original).hexdigest())
        self.assertIn(sha256(M13_CONTENT).hexdigest().encode(), original)
        self.refused(self.provider().reserve_probe)
        self.refused(self.provider(probe_build_sha="e" * 40, probe_plan_sha256="f" * 64).reserve_probe)
        self.assertEqual(self.probe.read_bytes(), original)
        self.assertEqual(self.control.read_bytes(), M13_CONTENT)
        self.assertEqual(claim_identity(self.control.lstat()), control_id)

    def test_competing_probe_claims_refuse_one_even_without_a_test_lock(self):
        self.authored_control()
        barrier = threading.Barrier(2)

        def candidate():
            provider = self.provider()
            claim = provider._claim

            def raced(name, data):
                barrier.wait(timeout=5)  # Both checks passed before exclusive create.
                return claim(name, data)

            with patch.object(provider, "_claim", side_effect=raced):
                try:
                    return provider.reserve_probe()
                except Blocked as exc:
                    self.assertIs(exc.result, Result.PREFLIGHT)
                    return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: candidate(), range(2)))
        self.assertEqual(sum(value is not None for value in outcomes), 1)
        self.assertTrue(self.probe.is_file())
        self.assertFalse(self.fixture.exists())

    def test_any_preexisting_probe_entry_is_spent_and_never_touched(self):
        self.authored_control()
        target = self.root / "authored-extra"
        target.write_bytes(b"keep")
        for kind in ("empty", "damaged", "directory", "symlink"):
            with self.subTest(kind=kind):
                if kind == "directory":
                    self.probe.mkdir()
                elif kind == "symlink":
                    self.probe.symlink_to(target)
                else:
                    self.probe.write_bytes(b"" if kind == "empty" else b"damaged")
                pin = claim_identity(self.probe.lstat())
                self.refused(self.provider().reserve_probe)
                self.assertEqual(claim_identity(self.probe.lstat()), pin)
                if kind == "directory":
                    self.probe.rmdir()  # Test resets its authored case, not an admission API.
                else:
                    self.probe.unlink()
        self.assertEqual(target.read_bytes(), b"keep")

    def test_failed_or_unfinalized_probe_remains_spent(self):
        marker = self.authored_control()
        old_fdopen = os.fdopen

        def failed_write(fd, mode, **kwargs):
            if mode == "wb":
                raise OSError("authored crash after exclusive create")
            return old_fdopen(fd, mode, **kwargs)

        with patch("s5_movement_admission.os.fdopen", side_effect=failed_write):
            self.refused(self.provider().reserve_probe)
        self.assertEqual(self.probe.read_bytes(), b"")
        self.refused(self.provider().reserve_probe)
        self.assertEqual(claim_identity(self.control.lstat()), marker)
        self.assertFalse(self.fixture.exists())

    def test_crash_without_finalized_proof_does_not_admit_a_fixture_or_retry(self):
        self.authored_control()
        provider = self.provider()
        receipt = provider.reserve_probe()
        self.refused(lambda: provider.reserve_fixture(receipt, None))
        self.refused(lambda: provider.reserve_fixture(receipt, {"outcome": "A", "clean": True}))
        self.refused(provider.reserve_probe)
        self.assertEqual(sha256(self.probe.read_bytes()).hexdigest(), receipt.receipt_sha256)
        self.assertFalse(self.fixture.exists())

    def test_guard_does_not_return_a_ticket_until_both_fsyncs(self):
        self.authored_control()
        calls = []
        sync = os.fsync

        def fail_directory(fd):
            calls.append(fd == self.state)
            if fd == self.state:
                raise OSError("authored crash before directory fsync")
            sync(fd)

        with patch("s5_movement_admission.os.fsync", side_effect=fail_directory):
            self.refused(self.provider().reserve_probe)
        self.assertEqual(calls, [False, True])
        self.assertTrue(self.probe.is_file())
        self.refused(self.provider().reserve_probe)

    def test_changed_m13_after_create_refuses_and_leaves_probe_spent(self):
        self.authored_control()
        sync = os.fsync

        def replace_before_return(fd):
            sync(fd)
            if fd == self.state:
                # A hostile replacement in the authored state, not a provider operation.
                self.control.rename(self.root / "retained-control")
                self.authored_control()

        with patch("s5_movement_admission.os.fsync", side_effect=replace_before_return):
            self.refused(self.provider().reserve_probe)
        self.assertTrue(self.probe.is_file())
        self.assertEqual(self.control.read_bytes(), M13_CONTENT)
        self.refused(self.provider().reserve_probe)

    def test_survey_not_read_only_before_order_spends_probe_and_cannot_admit_fixture(self):
        self.authored_control()
        provider = self.provider()
        receipt = provider.reserve_probe()
        # The §13 stop is before any move. It never gives a real finalized A.
        self.refused(lambda: provider.reserve_fixture(receipt, None))
        wrongly_labeled = self.final(receipt, route_and_survey_verified=False)
        self.refused(lambda: provider.reserve_fixture(receipt, wrongly_labeled))
        self.assertFalse(self.fixture.exists())
        self.refused(provider.reserve_probe)

    def test_receipt_replacement_or_tampering_refused_even_at_same_bytes(self):
        for name in (PROBE_RECEIPT, CONTROL_RECEIPT):
            for mode in ("bytes", "same-bytes-new-inode", "mode", "missing"):
                with self.subTest(name=name, mode=mode), tempfile.TemporaryDirectory(dir=self.root) as work:
                    directory = Path(work)
                    with owned_fd(directory) as fd:
                        old = directory / CONTROL_RECEIPT
                        old.write_bytes(M13_CONTENT)
                        old.chmod(0o600)
                        provider = MovementAdmission(fd, **PROBE_PINS)
                        receipt = provider.reserve_probe()
                        final = self.final(receipt)
                        target = directory / name
                        original = target.read_bytes()
                        if mode == "bytes":
                            target.write_bytes(b"tampered")
                        elif mode == "same-bytes-new-inode":
                            target.rename(directory / "authored-retained")
                            target.write_bytes(original)
                            target.chmod(0o600)
                        elif mode == "mode":
                            target.chmod(0o640)
                        else:
                            target.unlink()
                        self.refused(lambda: provider.reserve_fixture(receipt, final))
                        self.assertFalse((directory / FIXTURE_RECEIPT).exists())

    def test_fixture_refuses_non_a_unverified_or_unclean_even_with_zero_counts(self):
        self.authored_control()
        provider = self.provider()
        receipt = provider.reserve_probe()
        for changes in (dict(outcome="B"), dict(route_and_survey_verified=False), dict(native_clean_end=False),
                        dict(verified_report_sha256="not-a-pin"), dict(terminal=Terminal(0)),
                        dict(terminal=Terminal(0, signal=11, teardown_observed=True)),
                        dict(terminal=Terminal(0, timed_out=True, teardown_observed=True)),
                        dict(terminal=Terminal(False, teardown_observed=True)),
                        dict(cleanup=Cleanup(True, True, False, True, True)),
                        dict(cleanup=Cleanup(False, True, True, True, True)),
                        dict(cleanup=Cleanup(True, True, True, False, True)),
                        dict(cleanup=Cleanup(True, True, True, True, False)),
                        dict(keyboard_events=1), dict(mouse_events=False), dict(save_invoked=True),
                        *(dict(scenario_elapsed_ms=ms) for ms in (None, True, 6000.0, -1, NATIVE_DEADLINE_MS)),
                        dict(observation=None), dict(observation=observation(walk_observation_complete=False)),
                        dict(observation=replace(observation(), script_counts=((0, 0, 0),)))):
            with self.subTest(changes=changes):
                final = self.final(receipt, **changes)
                self.assertFalse(fixture_admissible(final))
                self.refused(lambda: provider.reserve_fixture(receipt, final))
                self.assertFalse(self.fixture.exists())
        for column in (0, 1):
            counts = observed()["script_counts"]
            counts[1][column] = 1
            final = self.final(receipt, observation=observation(script_counts=counts))
            self.refused(lambda: provider.reserve_fixture(receipt, final))
            self.assertFalse(self.fixture.exists())

    def test_fixture_requires_bound_proof_and_has_its_own_one_shot_slot(self):
        control_id = self.authored_control()
        provider = self.provider()
        receipt = provider.reserve_probe()
        unbound = replace(receipt, probe=None)
        self.refused(lambda: provider.reserve_fixture(unbound, self.final(unbound)))
        self.refused(lambda: provider.reserve_fixture(receipt, self.final(unbound)))
        counts = observed()["script_counts"]
        counts[0][2] = 3  # 'other' and sector counts are recorded, not judged by the fixture gate.
        final = self.final(receipt, observation=observation(script_counts=counts, sector_walk_delta=[1, 2, 3]))
        self.assertTrue(fixture_admissible(final))
        self.assertFalse(self.fixture.exists())
        identity = provider.reserve_fixture(receipt, final)
        self.assertEqual(claim_identity(self.fixture.lstat()), identity)
        self.assertEqual(claim_identity(self.control.lstat()), control_id)
        self.assertEqual(claim_identity(self.probe.lstat()), receipt.probe)
        self.refused(lambda: provider.reserve_fixture(receipt, final))
        self.refused(provider.reserve_probe)

    def test_fixture_fsync_failure_keeps_its_slot_spent(self):
        self.authored_control()
        provider = self.provider()
        receipt = provider.reserve_probe()
        final = self.final(receipt)
        with patch("s5_movement_admission.os.fsync", side_effect=OSError("authored fsync failure")):
            self.refused(lambda: provider.reserve_fixture(receipt, final))
        self.assertTrue(self.fixture.is_file())
        self.refused(lambda: provider.reserve_fixture(receipt, final))
        self.refused(provider.reserve_probe)
