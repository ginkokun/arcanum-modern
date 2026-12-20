from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
import io
import json
from types import SimpleNamespace
import unittest

from s5_stationary import BackupProof, Blocked, M4_NORMALIZED_WORLDUPDATES, Result, Term, native_plan, run
from s5_stationary_backend import OwnedStationary, Snapshot
from s5_stationary_cli import main

POS = dict(tile=[12,13],origin=[-50,60])
NATIVE = {
    "identity":dict(build_sha="a"*40,scenario_sha256=sha256(native_plan(1000)).hexdigest(),
                    driver="x11",mode=[3440,1440,60],window=[3440,1440]),
    "load": dict(elapsed_ms=0, **POS),
    "hold_end": dict(elapsed_ms=1000, **POS),
    "teardown":dict(completed=True,reason="end",fidget_onsets=0,first_fidget_elapsed_ms=None),
    "exit": dict(outcome="route_control_idle",reason="end",keyboard=0,mouse_buttons=0,save_invoked=False),
}
FATAL=b"ARC_CRASH signal=0x0000000b fault=0x0000dead ip=0x00000001 sp=0x00000002 fp=0x00000003\n"


def line(kind, **updates):
    return ("ARC_ROUTE_CONTROL "+json.dumps({**NATIVE.get(kind, {}), "event": kind, **updates})+"\n").encode()


class Transport:
    max_log=64*1024*1024
    max_line=16*1024
    reserved=False

    def __init__(self, chunks=None, last=None, end=(0,False)):
        self.calls=[]
        self.chunks=chunks if chunks is not None else [line(k) for k in NATIVE]
        self.last=last
        self.end=end
        self.reads=0

    @contextmanager
    def locked(self):
        self.calls.append("lock")
        try:
            yield
        finally:
            self.calls.append("release")

    def verify_locked(self, plan):
        self.calls.append("verify")
        return SimpleNamespace(sha="a"*40,mode=(3440,1440,60))

    def manifests(self):
        self.reads+=1
        self.calls.append("manifest")
        return self.last if self.last is not None and self.reads >= 2 else Snapshot("same","same","live")

    def post_manifests(self):
        return self.manifests()

    def classify_owned_copy(self, snapshot):
        self.calls.append("classify")
        return None

    def reverify_locked(self, plan):
        self.calls.append("reverify")

    def prepare_owned(self, plan, deadline):
        self.calls.append("prepare")

    def discard_preparation(self):
        self.calls.append("discard")

    def claim(self, plan_hash):
        self.calls.append("claim")

    def start_verified_owned(self, plan, deadline):
        self.calls.append("start")
        return "only-owned fake"

    def wait_chunks(self, process, deadline):
        while self.chunks:
            yield self.chunks.pop(0)

    def remaining_chunks(self, process):
        yield from self.wait_chunks(process, 120)

    def terminal(self, process, deadline):
        self.calls.append("terminal")
        return self.end

    def stop_owned(self, process):
        self.calls.append(("stop",process))

    def remove_owned_copy(self):
        self.calls.append("remove")
        return True


def execute(fake):
    return run(OwnedStationary(fake,1000,deadline=120,clock=lambda:1),1000)


class Backend(unittest.TestCase):
    def test_exact_lifecycle_split_wire(self):
        data=b"".join(line(k) for k in NATIVE)
        fake=Transport(chunks=[data[:70],data[70:195],data[195:]])
        self.assertEqual(execute(fake)["result"], Result.PASS)
        self.assertEqual(fake.calls,["lock","verify","manifest","prepare","reverify","claim","reverify","start",
                         "terminal",("stop","only-owned fake"),"manifest","remove","release"])

    def test_first_violation_then_native_fatal_keeps_both_without_addresses(self):
        fake=Transport(chunks=[line("identity"),line("load"),
            line("dialog_started",script=2,pc_tile=[1,2],npc_tile=[3,4],elapsed_ms=400)
            + line("teardown", completed=False, reason="route_probe_dialog")
            + FATAL],end=(139,False))
        r=execute(fake)
        self.assertEqual((r["first_term"],r["signal"],r["exit_code"]),(Term.DIALOG,11,139))
        self.assertNotIn("dead",json.dumps(r))
        self.assertTrue(r["native_teardown_observed"])
        self.assertEqual(fake.calls.count(("stop","only-owned fake")),1)

    def test_real_early_and_late_dialog_split_wire_keeps_process_facts(self):
        for late in (False, True):
            with self.subTest(late=late):
                rows = [line("identity"), line("load")]
                if late:
                    rows.extend((line("hold_end"), line("teardown")))
                rows.append(line("dialog_started", script=2, pc_tile=[1, 2],
                                 npc_tile=[3, 4], elapsed_ms=1100 if late else 400))
                if not late:
                    rows.append(line("teardown", completed=False, reason="route_probe_dialog"))
                rows.append(line("exit", outcome="invalid", reason="route_probe_dialog"))
                r = execute(Transport(chunks=rows,end=(1,False)))
                self.assertEqual((r["first_stop"],r["first_term"],r["exit_code"]),
                                 (Result.UNSAFE,Term.DIALOG,1))
                self.assertTrue(r["native_teardown_observed"])
                self.assertFalse(r["teardown"])
                self.assertFalse(r["trailing_protocol_error"])

    def test_bad_tail_after_violation_keeps_fatal_and_process_facts(self):
        rows = [line("identity"), line("load"),
                line("dialog_started", script=2, pc_tile=[1, 2], npc_tile=[3, 4], elapsed_ms=400),
                b"ARC_ROUTE_CONTROL invalid\n",
                line("teardown", completed=False, reason="route_probe_dialog"),
                FATAL]
        r = execute(Transport(chunks=rows,end=(139,False)))
        self.assertEqual((r["first_term"],r["signal"],r["exit_code"]),(Term.DIALOG,11,139))
        self.assertTrue(r["native_teardown_observed"])
        self.assertTrue(r["trailing_protocol_error"])

    def test_trailing_iterator_failure_keeps_observed_facts(self):
        for on_create in (False, True):
            with self.subTest(on_create=on_create):
                class BoundedTrailing(Transport):
                    def remaining_chunks(self, process):
                        def at_limit():
                            yield b""
                            raise Blocked(Result.PROTOCOL)
                        if on_create:
                            raise Blocked(Result.PROTOCOL)
                        return at_limit()
                rows = [line("identity"), line("load"),
                        line("dialog_started", script=2, pc_tile=[1, 2],
                             npc_tile=[3, 4], elapsed_ms=400) +
                        line("teardown", completed=False, reason="route_probe_dialog") + FATAL]
                r = execute(BoundedTrailing(chunks=rows,end=(139,False)))
                self.assertEqual((r["first_stop"],r["first_term"],r["exit_code"],r["signal"]),
                                 (Result.UNSAFE,Term.DIALOG,139,11))
                self.assertTrue(r["native_teardown_observed"])
                self.assertTrue(r["trailing_protocol_error"])

    def test_fatal_after_clean_teardown_not_pass(self):
        fake=Transport(chunks=[line(k) for k in NATIVE if k!="exit"]+[FATAL],end=(139,False))
        self.assertEqual(execute(fake)["result"],Result.SIGNAL)

    def test_foreign_movement_record_prevents_success(self):
        fake=Transport(chunks=[line("identity"),b"ARC_ROUTE_PROBE {}\n"])
        self.assertEqual(execute(fake)["first_stop"],Result.PROTOCOL)
        self.assertIn(("stop","only-owned fake"),fake.calls)

    def test_changed_copy_quarantined(self):
        fake=Transport(last=Snapshot("same","changed","live"))
        r=execute(fake)
        self.assertFalse(r["copy_same"])
        self.assertFalse(r["copy_removed"])
        self.assertEqual((r["copy_outcome"], r["result"]), ("changed", Result.COPY_CHANGED))
        self.assertNotIn("remove", fake.calls)

    def test_teardown_fidget_metrics_flow_to_final_report(self):
        rows = [line(k) if k != "teardown" else line(k, fidget_onsets=2, first_fidget_elapsed_ms=333)
                for k in NATIVE]
        r = execute(Transport(chunks=rows))
        self.assertEqual((r["result"], r["fidget_onsets"], r["first_fidget_elapsed_ms"]),
                         (Result.PASS, 2, 333))
        rows = [line("identity"), line("load"),
                line("active_goal", goal_type=3, fidget=True, elapsed_ms=432),
                line("teardown", completed=False, reason="route_control_active_goal",
                     fidget_onsets=1, first_fidget_elapsed_ms=300),
                line("exit", outcome="invalid", reason="route_control_active_goal")]
        r = execute(Transport(chunks=rows, end=(1, False)))
        self.assertEqual((r["first_term"], r["goal_type"], r["fidget"], r["stop_elapsed_ms"],
                          r["fidget_onsets"], r["first_fidget_elapsed_ms"]),
                         (Term.ACTIVE_GOAL, 3, True, 432, 1, 300))

    def test_goal_type_bool_and_elapsed_reach_final_report(self):
        for kind, fidget in ((2, True), (3, False)):
            with self.subTest(kind=kind):
                fake = Transport(chunks=[line("identity"), line("load"),
                    line("active_goal", goal_type=kind, fidget=fidget, elapsed_ms=432),
                    line("teardown", completed=False, reason="route_control_active_goal"),
                    line("exit", outcome="invalid", reason="route_control_active_goal")], end=(1, False))
                r = execute(fake)
                self.assertEqual((r["first_stop"], r["first_term"], r["goal_type"], r["fidget"],
                                  r["stop_elapsed_ms"], r["elapsed_ms"]),
                                 (Result.UNSAFE, Term.ACTIVE_GOAL, kind, fidget, 432, None))
                self.assertTrue(r["native_teardown_observed"])
                self.assertFalse(r["trailing_protocol_error"])

    def test_missing_or_invalid_goal_diagnostic_is_protocol_failure(self):
        for record in (b"", line("active_goal", goal_type=True, fidget=True, elapsed_ms=321)):
            fake = Transport(chunks=[line("identity"), line("load"), record,
                line("teardown", completed=False, reason="route_control_active_goal"),
                line("exit", outcome="invalid", reason="route_control_active_goal")], end=(1, False))
            r = execute(fake)
            self.assertEqual((r["first_stop"], r["first_term"], r["goal_type"], r["stop_elapsed_ms"]),
                             (Result.PROTOCOL, None, None, None))

    def test_verified_backup_is_not_equal_and_matching_m4_is_not_a_gate(self):
        for normalized in (M4_NORMALIZED_WORLDUPDATES, "1" * 64):
            fake = Transport(last=Snapshot("same", "backup", "live"))
            def classify(_):
                fake.calls.append("classify")
                return BackupProof(4, 9, 2, 4, 0, normalized)
            fake.classify_owned_copy = classify
            r = execute(fake)
            self.assertEqual((r["result"], r["copy_outcome"]), (Result.PASS, "verified_worldupdates_backup"))
            self.assertFalse(r["copy_same"])
            self.assertTrue(r["copy_removed"])
            self.assertEqual(r["copy_backup"]["normalized"], normalized)
            self.assertEqual(r["copy_backup"]["matches_m4"], normalized == M4_NORMALIZED_WORLDUPDATES)
            self.assertLess(fake.calls.index(("stop", "only-owned fake")), fake.calls.index("classify"))
            self.assertLess(fake.calls.index("classify"), fake.calls.index("remove"))

    def test_classifier_error_and_protected_changes_do_not_remove_changed_copy(self):
        fake = Transport(last=Snapshot("same", "changed", "live"))
        def unavailable(_):
            raise OSError("private path")
        fake.classify_owned_copy = unavailable
        r = execute(fake)
        self.assertEqual((r["result"], r["copy_outcome"]), (Result.COPY_CHANGED, "changed"))
        self.assertNotIn("private path", json.dumps(r))
        self.assertNotIn("remove", fake.calls)
        for last, result in [(Snapshot("same", "changed", "written"), Result.LIVE_SAVE_CHANGED),
                             (Snapshot("written", "changed", "live"), Result.SOURCE_CHANGED)]:
            fake = Transport(last=last)
            r = execute(fake)
            self.assertEqual(r["result"], result)
            self.assertNotIn("classify", fake.calls)
            self.assertNotIn("remove", fake.calls)

    def test_native_end_without_final_record_fails(self):
        fake=Transport(chunks=[line(k) for k in NATIVE if k!="exit"])
        self.assertEqual(execute(fake)["first_stop"],Result.PROTOCOL)

    def test_cli_has_no_executable_provider(self):
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["--launch"]),1)
        self.assertFalse(json.loads(out.getvalue())["launch"])


if __name__=="__main__":
    unittest.main()
