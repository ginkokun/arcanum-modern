"""Asset-free provider and transcript doubles; no container or game is started."""
import copy
import errno
import fcntl
import json
import os
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import deck_check
from s5_movement_admission import FIXTURE_RECEIPT, M13, PROBE_RECEIPT, fixture_admissible
from s5_movement_collect import Arrival, Event, NativeEnd, OwnedClosure, ScenarioClock, Step, Stop, Survey, collect
from s5_movement_provider_proof import (COPY_DIRECTORY, LOG_DIRECTORY, LOG_SELECTORS, M13_TREE, ReviewPins,
                                        reserved_in_owned_state, verify_m13_report, verify_stock_log_mapping)
from s5_stationary import M4_NORMALIZED_WORLDUPDATES, PHASE_LIMIT_MS, Blocked, Cleanup, Result, Terminal, native_plan
from s5_stationary_boundary import CONTROL_RECEIPT, claim_identity
from test_s5_movement_admission import observed, packet

SCENARIO_BEGIN_NS = 432_109_876_543
START = (2, 3)
END_TILE = (4, 3)
CLEAN = Cleanup(True, True, True, True, True)
OBSERVER_END = NativeEnd(True, True, 0, 0, False)
OBSERVER_STOP = NativeEnd(False, False, 0, 0, False)
REPORT = dict(identity=dict(m12=M13, tree=M13_TREE, bench=True, hd=True),
              result=0, exit_code=0, first_stop=None, first_term=None, signal=None,
              launch=True, attach_attempted=True, reserved=True, local_provider_verified=True,
              teardown=True, native_teardown_observed=True, source_same=True, live_same=True,
              copy_removed=True, owned_process_removed=True, timed_out=False, trailing_protocol_error=False,
              requested_ms=PHASE_LIMIT_MS, elapsed_ms=PHASE_LIMIT_MS,
              fidget_onsets=1, first_fidget_elapsed_ms=3100,
              copy_same=True, copy_outcome="unchanged", copy_backup=None)


def report_bytes(**changes):
    return json.dumps(REPORT | changes, sort_keys=True).encode("ascii") + b"\n"


def review_pins(raw):
    return ReviewPins(sha256(raw).hexdigest(), sha256(native_plan(None)).hexdigest(),
                      "a" * 40, sha256(b"authored movement plan, no native binding").hexdigest())


def initial():
    return (Event(Step.LOAD, 0, START), Event(Step.STILL, 3005, 3))


def moving():
    return initial() + (Event(Step.SURVEY, 3006, Survey(True, 2, END_TILE)),
                        Event(Step.ORDER, 3007, (END_TILE, True)))


def arrived():
    return moving() + (Event(Step.PROGRESS, 3040, (3, 3)),
                       Event(Step.PROGRESS, 3090, END_TILE),
                       Event(Step.ARRIVAL, 3091, Arrival(END_TILE, (0, 0), False)))


def completed(obs=None):
    return arrived() + ((obs,) if obs is not None else ()) + (
           Event(Step.STILL, 6091, 3), Event(Step.END, 6092, OBSERVER_END))


def no_order(reason, previews=0):
    return initial() + (Event(Step.SURVEY, 3006, Survey(True, previews, None, reason)),
                        Event(Step.STILL, 6006, 3), Event(Step.END, 6007, OBSERVER_END))


class ProviderFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.state = self.root / "Games/Arcanum-dev/state"
        self.state.mkdir(mode=0o700, parents=True)
        self.lock = self.state / "heavy.lock"
        self.lock.touch(mode=0o600)
        self.control = self.state / CONTROL_RECEIPT
        self.probe = self.state / PROBE_RECEIPT
        self.raw = report_bytes()
        self.pins = review_pins(self.raw)
        self.control.write_text(f"{M13} {self.pins.m13_plan_sha256}\n")
        self.control.chmod(0o600)
        self.control_pin = claim_identity(self.control.lstat())
        self.patch = patch.object(deck_check, "alignment_home", return_value=self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def authority(self, fd):
        st = os.fstat(fd)
        local = self.state.stat()
        self.assertEqual((st.st_dev, st.st_ino), (local.st_dev, local.st_ino))
        # Confirm the existing canonical lock is held, not a caller-owned substitute.
        with self.lock.open("rb") as second, self.assertRaises(BlockingIOError):
            fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return self.pins  # selected separately from the captured report

    def reserved(self, *, raw=None, authority=None, lock=None):
        return reserved_in_owned_state(deck_check, SimpleNamespace(lock=lock or self.lock),
                                       m13_report=self.raw if raw is None else raw,
                                       read_review_pins=self.authority if authority is None else authority)

    def refuse(self, **args):
        with self.assertRaises(Blocked) as blocked, self.reserved(**args):
            self.fail("unverified admission returned a reservation")
        self.assertIs(blocked.exception.result, Result.PREFLIGHT)

class M13AndLockTests(ProviderFixture):
    def test_exact_pins_and_canonical_lock_before_reservation(self):
        self.refuse(raw=self.raw + b"\n")  # Still valid JSON/clean, but not the independently pinned bytes.
        self.refuse(raw=report_bytes(approved_report_sha256=sha256(self.raw).hexdigest()))
        self.refuse(authority=lambda _: dict(vars(self.pins)))  # Never take pins from a report/dict.
        self.assertFalse(self.probe.exists())
        with self.reserved() as (provider, ticket):
            self.assertTrue(self.probe.exists())
            self.refuse()
            provider._verify_probe(ticket)
        # Borrowed state is no longer available once the canonical lock exits.
        with self.assertRaises(Blocked):
            provider._verify_probe(ticket)
        self.refuse()
        self.assertEqual(claim_identity(self.control.lstat()), self.control_pin)

    def test_clean_report_and_spent_marker_are_both_required(self):
        for changes in (dict(exit_code=1), dict(result=False), dict(result=1), dict(first_stop=2),
                        dict(native_teardown_observed=False), dict(local_provider_verified=False),
                        dict(source_same=False), dict(live_same=False), dict(copy_removed=False),
                        dict(elapsed_ms=None), dict(requested_ms=59000), dict(trailing_protocol_error=True),
                        dict(identity=REPORT["identity"] | dict(m12="e" * 40))):
            with self.subTest(changes=changes):
                raw = report_bytes(**changes)
                self.refuse(raw=raw, authority=lambda _: review_pins(raw))
                self.assertFalse(self.probe.exists())
        self.control.unlink()  # The missing marker is only in this test's disposable root.
        self.refuse()
        self.assertFalse(self.probe.exists())

    def test_only_verified_stationary_backup_is_an_allowed_nonidentical_copy(self):
        backup = dict(pinned_copied=4, generated_files=2, active_packages=1, matched_overlay_members=1,
                      recorded_operations=0, normalized=M4_NORMALIZED_WORLDUPDATES, matches_m4=True)
        good = report_bytes(copy_same=False, copy_outcome="verified_worldupdates_backup", copy_backup=backup)
        verify_m13_report(good, review_pins(good))
        for field in ("copy_backup", "copy_outcome"):
            raw = report_bytes(**(dict(copy_same=False, copy_outcome="verified_worldupdates_backup",
                                       copy_backup=backup) | {field: "asserted"}))
            self.refuse(raw=raw, authority=lambda _: review_pins(raw))
        self.assertFalse(self.probe.exists())

    def test_pins_cannot_change_after_reservation_without_spending_it(self):
        reads = iter((self.pins, replace(self.pins, m13_report_sha256="b" * 64)))
        self.refuse(authority=lambda _: next(reads))
        self.assertTrue(self.probe.exists())
        self.refuse()
        self.assertEqual(claim_identity(self.control.lstat()), self.control_pin)

    def test_recheck_refuses_receipt_replaced_after_review_pins_are_read(self):
        def changed(fd):
            pins = self.authority(fd)
            if self.probe.exists():
                # Change only a throwaway test receipt, not the existing M13 marker.
                original = self.probe.read_bytes()
                self.probe.rename(self.state / "authored-receipt-original")
                self.probe.write_bytes(original)
                self.probe.chmod(0o600)
            return pins

        self.refuse(authority=changed)
        self.assertTrue(self.probe.exists())
        self.refuse()
        self.assertEqual(claim_identity(self.control.lstat()), self.control_pin)

    def test_wrong_directory_or_wrong_lock_does_not_spend(self):
        other = self.root / "heavy.lock"
        other.touch()
        with self.assertRaises((Blocked, deck_check.Blocked)), self.reserved(lock=other):
            self.fail("alternate state reached")
        self.assertFalse(self.probe.exists())


class CollectorTests(ProviderFixture):
    @staticmethod
    def closure(ticket, *, end_ms=6092, **changes):
        return OwnedClosure(**(dict(reservation=ticket, verified_report_sha256="b" * 64,
                                    isolated=True, complete_stream=True, ready_terms_verified=True,
                                    terminal=Terminal(0, teardown_observed=True), cleanup=CLEAN,
                                    scenario_clock=ScenarioClock(SCENARIO_BEGIN_NS,
                                                                 SCENARIO_BEGIN_NS + end_ms * 1_000_000))
                               | changes))

    def test_a_needs_a_full_route_and_two_distinct_proofs(self):
        with self.reserved() as (provider, ticket):
            outcome = collect(provider, ticket, completed(packet(observed())), self.closure(ticket))
            self.assertEqual(outcome.outcome, "A")
            self.assertTrue(fixture_admissible(outcome.final))
            self.assertFalse((self.state / FIXTURE_RECEIPT).exists())  # no action by the collector
            proof = self.closure(ticket)
            for different in (None, {"outcome": "A", "teardown": True},
                              replace(proof, complete_stream=False),
                              replace(proof, ready_terms_verified=False),
                              replace(proof, isolated=False), replace(proof, terminal=Terminal(0)),
                              replace(proof, terminal=Terminal(None, teardown_observed=True)),
                              replace(proof, terminal=Terminal(1, teardown_observed=True)),
                              replace(proof, terminal=Terminal(0, signal=11, teardown_observed=True)),
                              replace(proof, terminal=Terminal(0, timed_out=True, teardown_observed=True)),
                              replace(proof, terminal=Terminal(0, teardown_observed=True,
                                                               trailing_protocol_error=True)),
                              replace(proof, cleanup=replace(CLEAN, source_same=False)),
                              replace(proof, cleanup=replace(CLEAN, live_same=False)),
                              replace(proof, cleanup=replace(CLEAN, copy_same=False)),
                              replace(proof, cleanup=replace(CLEAN, tree_removed=False)),
                              replace(proof, cleanup=replace(CLEAN, owned_process_removed=False)),
                              replace(proof, reservation=replace(ticket, receipt_sha256="d" * 64))):
                row = collect(provider, ticket, completed(packet(observed())), different)
                self.assertEqual(row.outcome, "F")
                self.assertIsNone(row.final)
        self.assertTrue(self.probe.exists())
        self.refuse()

    def test_absence_and_explicit_incomplete_observation_never_mean_zero(self):
        with self.reserved() as (provider, ticket):
            for obs in (None, packet(observed(walk_observation_complete=False))):
                outcome = collect(provider, ticket, completed(obs), self.closure(ticket))
                self.assertEqual(outcome.outcome, "A")  # §5 is independent of §12's counts.
                self.assertFalse(fixture_admissible(outcome.final))
                self.assertFalse(getattr(outcome.observation, "complete", False))
                if obs is None:
                    self.assertIsNone(outcome.observation)
                self.assertFalse((self.state / FIXTURE_RECEIPT).exists())

    def test_incomplete_audit_is_retained_even_if_independent_closure_fails(self):
        with self.reserved() as (provider, ticket):
            obs = packet(observed(walk_observation_complete=False, sector_walk_delta=[7, 0, 0]))
            proof = self.closure(ticket, terminal=Terminal(0, signal=11, teardown_observed=True))
            outcome = collect(provider, ticket, completed(obs), proof)
            self.assertEqual(outcome.outcome, "F")
            self.assertIsNone(outcome.final)
            self.assertIs(outcome.observation.complete, False)
            self.assertEqual(outcome.observation.sector_walk_delta, (7, 0, 0))

    def test_explicit_nonzero_portal_or_critter_observed_but_never_fixture(self):
        with self.reserved() as (provider, ticket):
            for column in (0, 1):
                row = observed()
                row["script_counts"][35][column] = 1
                outcome = collect(provider, ticket, completed(packet(row)), self.closure(ticket))
                self.assertEqual(outcome.outcome, "A")
                self.assertTrue(outcome.observation.complete)
                self.assertEqual(outcome.observation.script_counts[35][column], 1)
                self.assertFalse(fixture_admissible(outcome.final))

    def test_no_candidate_or_concealed_c_requires_no_order_and_a_normal_end(self):
        with self.reserved() as (provider, ticket):
            for reason, previews in (("route_survey_no_candidate", 3), ("route_survey_hero_concealed", 0)):
                events = no_order(reason, previews)
                outcome = collect(provider, ticket, events, self.closure(ticket, end_ms=events[-1].elapsed_ms))
                self.assertEqual((outcome.outcome, outcome.reason), ("C", reason))
                self.assertIsNone(outcome.observation)
                self.assertIsNone(outcome.final)
                for bad in (events[:-1], events[:-2] + events[-1:],
                            events[:3] + (Event(Step.ORDER, 3007, (END_TILE, True)),) + events[3:],
                            events[:3] + (packet(observed()),) + events[3:]):
                    proof = self.closure(ticket, end_ms=events[-1].elapsed_ms)
                    self.assertEqual(collect(provider, ticket, bad, proof).outcome, "F")
            self.assertEqual(collect(provider, ticket, no_order("route_survey_hero_concealed", 1),
                                     self.closure(ticket, end_ms=6007)).outcome, "F")
        self.refuse()

    def test_native_walk_deadline_is_exclusive_before_a_fixture_can_be_admitted(self):
        order_ms = moving()[-1].elapsed_ms
        with self.reserved() as (provider, ticket):
            for duration, expected in ((59999, "A"), (60000, "F"), (60001, "F")):
                with self.subTest(walk_ms=duration):
                    end_of_walk = order_ms + duration
                    route = moving() + (Event(Step.PROGRESS, order_ms + 4000, (3, 3)),
                                        Event(Step.PROGRESS, order_ms + 59998, END_TILE),
                                        Event(Step.ARRIVAL, end_of_walk, Arrival(END_TILE, (0, 0), False)),
                                        packet(observed()),
                                        Event(Step.STILL, end_of_walk + 3000, 3),
                                        Event(Step.END, end_of_walk + 3001, OBSERVER_END))
                    proof = self.closure(ticket, end_ms=route[-1].elapsed_ms)
                    row = collect(provider, ticket, route, proof)
                    self.assertEqual(row.outcome, expected)
                    self.assertEqual(fixture_admissible(row.final), expected == "A")

    def test_native_overall_clock_uses_exclusive_end_and_requires_final_c_hold(self):
        cases = (("A", completed(packet(observed()))),
                 ("C", no_order("route_survey_no_candidate", 3)),
                 ("C", no_order("route_survey_hero_concealed")))
        with self.reserved() as (provider, ticket):
            for expected, events in cases:
                for ms, fraction_ns in ((119999, 999999), (120000, 0), (130000, 0)):
                    with self.subTest(expected=expected, elapsed_ms=ms):
                        proof = self.closure(ticket, scenario_clock=ScenarioClock(
                            SCENARIO_BEGIN_NS, SCENARIO_BEGIN_NS + ms * 1_000_000 + fraction_ns))
                        late_events = events[:-2] + (replace(events[-2], elapsed_ms=ms - 1),
                                                     replace(events[-1], elapsed_ms=ms))
                        row = collect(provider, ticket, late_events, proof)
                        self.assertEqual(row.outcome, expected if ms < 120000 else "F")
                        self.assertEqual(fixture_admissible(row.final), expected == "A" and ms < 120000)
                        if row.final is not None:
                            self.assertEqual(row.final.scenario_elapsed_ms, 119999)
                if expected == "C":
                    # Near-deadline clean proof cannot replace the last full hold.
                    late = tuple(replace(event, elapsed_ms=event.elapsed_ms + 90000) for event in events)
                    early_hold = late[:-2] + (replace(late[-2], elapsed_ms=late[-2].elapsed_ms - 1), late[-1])
                    proof = self.closure(ticket, end_ms=late[-1].elapsed_ms)
                    self.assertEqual(collect(provider, ticket, late, proof).outcome, "C")
                    self.assertEqual(collect(provider, ticket, early_hold, proof).outcome, "F")

    def test_host_exit_does_not_prove_native_clock_or_rebase_to_load(self):
        cases = (completed(packet(observed())), no_order("route_survey_hero_concealed"))
        with self.reserved() as (provider, ticket):
            for events in cases:
                ms = events[-1].elapsed_ms
                valid = ScenarioClock(SCENARIO_BEGIN_NS, SCENARIO_BEGIN_NS + ms * 1_000_000)
                bad_clocks = (
                    None, {"scenario_begin_ns": valid.scenario_begin_ns, "script_end_ns": valid.script_end_ns},
                    replace(valid, scenario_begin_ns=0), replace(valid, scenario_begin_ns=True),
                    replace(valid, script_end_ns=valid.scenario_begin_ns - 1),
                    replace(valid, script_end_ns=float(valid.script_end_ns)),
                    replace(valid, script_end_ns=valid.script_end_ns + 1_000_000),  # typed END disagrees
                    # An apparent small age since LOAD cannot hide a late native END.
                    replace(valid, script_end_ns=valid.script_end_ns + 120_000_000_000),
                )
                for clock in bad_clocks:
                    with self.subTest(clock=clock, expected=ms):
                        proof = self.closure(ticket, scenario_clock=clock)
                        row = collect(provider, ticket, events, proof)
                        self.assertEqual(row.outcome, "F")
                        self.assertFalse(fixture_admissible(row.final))
                delayed_load = tuple(replace(event, elapsed_ms=event.elapsed_ms + 40000)
                                     if type(event) is Event else event for event in events)
                proof = self.closure(ticket, end_ms=ms + 40000)
                self.assertEqual(collect(provider, ticket, delayed_load, proof).outcome,
                                 "A" if ms == 6092 else "C")

    def test_borrowed_provider_stays_closed_after_same_fd_and_inode_are_reopened(self):
        seen = []

        def authority(fd):
            seen.append((fd, os.fstat(fd)))
            return self.authority(fd)

        # The allocation is owned by this single-threaded test only. On
        # exceptions the provider must still revoke its handle before unlock.
        with self.assertRaisesRegex(RuntimeError, "authored context abort"):
            with self.reserved(authority=authority) as (provider, ticket):
                valid = self.closure(ticket)
                events = completed(packet(observed()))
                final = collect(provider, ticket, events, valid).final
                self.assertTrue(fixture_admissible(final))
                raise RuntimeError("authored context abort")
        self.assertEqual(len(seen), 2)
        borrowed, before = seen[-1]
        with self.assertRaises(OSError) as closed:
            os.fstat(borrowed)
        self.assertEqual(closed.exception.errno, errno.EBADF)
        fd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY)
        try:
            if fd != borrowed:
                os.dup2(fd, borrowed, inheritable=False)
            try:
                reopened = os.fstat(borrowed)
                self.assertEqual((reopened.st_dev, reopened.st_ino), (before.st_dev, before.st_ino))
                self.assertEqual(collect(provider, ticket, events, valid).outcome, "F")
                with self.assertRaises(Blocked) as blocked:
                    provider.reserve_fixture(ticket, final)
                self.assertIs(blocked.exception.result, Result.PREFLIGHT)
                self.assertFalse((self.state / FIXTURE_RECEIPT).exists())
                self.assertTrue(self.probe.is_file())  # lifetime revocation never clears a spent slot
            finally:
                if fd != borrowed:
                    os.close(borrowed)
        finally:
            os.close(fd)

    def test_b_d_e_and_survey_stop_have_no_final_a(self):
        with self.reserved() as (provider, ticket):
            cases = (
                ("B", moving(), Stop.DIALOG, 3200),
                ("D", moving(), Stop.READY_TERM, 3200),
                ("E", moving(), Stop.WALK_TIMEOUT, 63007),
                ("E", moving(), Stop.WRONG_ARRIVAL, 3200),
                ("F", initial(), Stop.SURVEY_GUARD, 3006),  # route_survey_not_read_only
            )
            for code, prefix, reason, ms in cases:
                events = prefix + (Event(Step.STOP, ms, reason), Event(Step.END, ms + 1, OBSERVER_STOP))
                outcome = collect(provider, ticket, events, self.closure(ticket))
                self.assertEqual((outcome.outcome, outcome.reason), (code, reason))
                self.assertIsNone(outcome.final)
            refused = moving()[:-1] + (Event(Step.ORDER, 3007, (END_TILE, False)),
                                       Event(Step.END, 3008, OBSERVER_STOP))
            self.assertEqual(collect(provider, ticket, refused, self.closure(ticket)).outcome, "E")
        self.refuse()

    def test_deadline_progress_before_explicit_native_timeout_remains_e(self):
        order_ms = moving()[-1].elapsed_ms
        with self.reserved() as (provider, ticket):
            for elapsed in (60000, 60001, 61000):
                with self.subTest(walk_ms=elapsed):
                    late = order_ms + elapsed
                    events = moving() + (Event(Step.PROGRESS, late, END_TILE),
                                         Event(Step.STOP, late, Stop.WALK_TIMEOUT),
                                         Event(Step.END, late + 1, OBSERVER_STOP))
                    proof = self.closure(ticket, end_ms=events[-1].elapsed_ms)
                    result = collect(provider, ticket, events, proof)
                    self.assertEqual((result.outcome, result.reason), ("E", Stop.WALK_TIMEOUT))
                    self.assertFalse(fixture_admissible(result.final))
                    # An apparent in-time arrival after a later observation
                    # has a backwards clock; a late arrival itself is also not A.
                    for arrival in (order_ms + 59999, late):
                        false_a = events[:-2] + (
                            Event(Step.ARRIVAL, arrival, Arrival(END_TILE, (0, 0), False)),
                            packet(observed()), Event(Step.STILL, late + 3000, 3),
                            Event(Step.END, late + 3001, OBSERVER_END))
                        own = self.closure(ticket, end_ms=false_a[-1].elapsed_ms)
                        row = collect(provider, ticket, false_a, own)
                        self.assertEqual(row.outcome, "F")
                        self.assertFalse(fixture_admissible(row.final))

    def test_unknown_sequence_timing_or_bad_wire_fails_closed(self):
        valid = completed()
        zero = packet(observed())
        with self.reserved() as (provider, ticket):
            invalid = (
                valid[1:], valid[:-1], valid[:-2] + valid[-1:],
                valid[:1] + (Event(Step.STILL, 2999, 3),) + valid[2:],
                valid[:1] + (Event(Step.STILL, 3005, 2),) + valid[2:],
                valid[:2] + (replace(valid[2], data=Survey(False, 2, END_TILE)),) + valid[3:],
                valid[:3] + (Event(Step.ORDER, 3007, (START, True)),) + valid[4:],
                valid[:4] + (valid[3],) + valid[4:],
                valid[:4] + (zero,) + valid[4:],  # Cannot prove eventual zero mid-walk.
                valid[:-2] + (zero, zero) + valid[-2:],
                valid[:-2] + (packet(dict(event="exit", outcome="A", clean=True)),) + valid[-2:],
                valid[:-2] + (zero[:-1],) + valid[-2:],
                valid[:-1] + (replace(valid[-1], data=replace(OBSERVER_END, mouse_events=1)),),
                valid[:-1] + (replace(valid[-1], data=replace(OBSERVER_END, save_invoked=True)),),
                valid + (zero,),
                valid + (valid[-1],),
            )
            for i, events in enumerate(invalid):
                with self.subTest(case=i):
                    outcome = collect(provider, ticket, events, self.closure(ticket))
                    self.assertEqual(outcome.outcome, "F")
                    self.assertIsNone(outcome.final)
            self.assertIsNone(collect(provider, ticket, list(valid), self.closure(ticket)).final)
        self.refuse()

    def test_wrong_arrival_fields_cannot_produce_a(self):
        with self.reserved() as (provider, ticket):
            for arrival in (Arrival(START, (0, 0), False), Arrival(END_TILE, (0, 1), False),
                            Arrival(END_TILE, (0, 0), True)):
                events = arrived()[:-1] + (Event(Step.ARRIVAL, 3091, arrival),
                                          Event(Step.END, 3092, OBSERVER_STOP))
                row = collect(provider, ticket, events, self.closure(ticket))
                self.assertEqual((row.outcome, row.reason), ("E", Stop.WRONG_ARRIVAL))
                self.assertIsNone(row.final)


class PathLoggerTests(unittest.TestCase):
    @staticmethod
    def inspect(case, selector=LOG_SELECTORS[0]):
        return {"Config": {"Env": ["AUTHOR_TEST=1", selector + "=1"]}, "Mounts": [
            {"Destination": COPY_DIRECTORY, "Type": "bind", "Source": str(case / "modules"), "RW": True},
            {"Destination": LOG_DIRECTORY, "Type": "bind", "Source": str(case / "diagnostics"), "RW": True},
        ]}

    def test_current_and_rotated_log_mapping_stays_inside_owned_scratch(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            case, live = root / "authored-run", root / "authored-live"
            for item in (case / "modules", case / "diagnostics", live):
                item.mkdir(parents=True)
            for selector in LOG_SELECTORS:
                inspect = self.inspect(case, selector)
                before = set(root.rglob("*"))
                mapping = verify_stock_log_mapping(inspect, str(case), str(live), bench_linux_verified=True)
                self.assertEqual(set(root.rglob("*")), before)  # pure, no file reads required
                for container, owned in zip(mapping.container_paths, mapping.owned_paths, strict=True):
                    self.assertEqual(str(container.parent), LOG_DIRECTORY)
                    self.assertEqual(Path(owned).parent, case / "diagnostics")
                    self.assertFalse(container.is_relative_to(COPY_DIRECTORY))
                    Path(owned).write_bytes(b"authored placeholder, no engine data")
                self.assertEqual({name.name for name in (case / "diagnostics").iterdir()},
                                 {"pathfinding.log", "pathfinding.previous.log"})
                self.assertEqual(list((case / "modules").iterdir()), [])
                self.assertEqual(list(live.iterdir()), [])

    def test_rejects_missing_flag_duplicate_unsafe_or_shadowed_mapping(self):
        case, live = Path("/authored/probe"), Path("/authored/existing-saves")
        valid = self.inspect(case)
        changes = (
            lambda doc: doc["Config"]["Env"].clear(),
            lambda doc: doc["Config"]["Env"].append(LOG_SELECTORS[1] + "=1"),
            lambda doc: doc["Config"]["Env"].append(LOG_SELECTORS[0] + "=0"),
            lambda doc: doc["Config"]["Env"].__setitem__(1, LOG_SELECTORS[0] + "=1 "),
            lambda doc: doc["Mounts"].pop(),
            lambda doc: doc["Mounts"].append(dict(doc["Mounts"][1])),
            lambda doc: doc["Mounts"][1].update(Source=str(case / "modules")),
            lambda doc: doc["Mounts"][1].update(Source=str(live)),
            lambda doc: doc["Mounts"][1].update(RW=False),
            lambda doc: doc["Mounts"][1].update(Type="tmpfs"),
            lambda doc: doc["Mounts"].append(dict(Destination="/private")),
            lambda doc: doc["Mounts"].append(dict(Destination=LOG_DIRECTORY + "/pathfinding.previous.log")),
            lambda doc: doc["Mounts"][1].update(Destination=LOG_DIRECTORY + "/../modules"),
        )
        for i, change in enumerate(changes):
            with self.subTest(case=i):
                mutated = copy.deepcopy(valid)
                change(mutated)
                with self.assertRaises(Blocked):
                    verify_stock_log_mapping(mutated, str(case), str(live), bench_linux_verified=True)
        for args in ((str(case), str(live), False), (str(case), str(case / "real"), True)):
            with self.assertRaises(Blocked):
                verify_stock_log_mapping(valid, args[0], args[1], bench_linux_verified=args[2])
