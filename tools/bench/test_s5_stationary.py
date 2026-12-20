import unittest
from s5_stationary import (
    Blocked, Cleanup, Event, Notice, Result, Term, Terminal, hold_slices, native_plan, run,
)

TILE, ORIGIN = (23, 24), (-27, 8)
READY = Notice(Event.READY, 0, tile=TILE, origin=ORIGIN)


def at(event, ms, tile=TILE, origin=ORIGIN):
    return Notice(event, ms, tile=tile, origin=origin)


class Stub:
    """Authored numeric events; no game, files, subprocess, orders or input."""
    def __init__(self, trace=None, end=Terminal(0), after=Cleanup(True, True, True, True, True)):
        self.calls = []
        self.spent = False
        self.trace = trace
        self.end = end
        self.after = after

    def preflight(self):
        self.calls.append("preflight")

    def claim(self):
        self.calls.append("claim")
        if self.spent:
            raise Blocked(Result.PREFLIGHT)
        self.spent = True

    def launch_stationary(self, slices_ms):
        self.calls.append(("stationary", slices_ms))
        if self.trace is None:
            ms = sum(slices_ms)
            self.trace = [READY, at(Event.HELD, ms), at(Event.TEARDOWN, ms)]

    def notices(self):
        yield from self.trace

    def abort_owned(self):
        self.calls.append("abort_owned")

    def terminal(self):
        self.calls.append("terminal")
        return self.end

    def cleanup(self):
        self.calls.append("cleanup")
        return self.after

    def release(self):
        self.calls.append("release")


class Stationary(unittest.TestCase):
    def test_fixed_native_grammar(self):
        self.assertEqual(native_plan(None), b"load\nstill 30\nstill 30\nend\n")
        self.assertEqual(native_plan(30217), b"load\nstill 30\nstill 1\nend\n")
        self.assertEqual(native_plan(1), b"load\nstill 1\nend\n")
        for val in (0, -1, 60001, True, 2.5):
            with self.assertRaises(Blocked):
                hold_slices(val)

    def test_ready_hold_normal_exit_and_one_shot(self):
        a = Stub()
        result = run(a, None)
        self.assertEqual(result["result"], Result.PASS)
        self.assertEqual(result["elapsed_ms"], 60000)
        self.assertTrue(result["teardown"])
        self.assertEqual(a.calls, ["preflight", "claim", ("stationary", (30000, 30000)), "terminal", "cleanup"])
        self.assertEqual(run(a, None)["result"], Result.PREFLIGHT)
        self.assertEqual(a.calls[-3:], ["preflight", "claim", "release"])
        self.assertEqual(a.calls.count(("stationary", (30000, 30000))), 1)

    def test_first_native_frame_after_60_seconds_is_not_a_longer_plan(self):
        a = Stub([READY, at(Event.HELD, 60016), at(Event.TEARDOWN, 60016)])
        result = run(a, None)
        self.assertEqual((result["result"],result["requested_ms"],result["elapsed_ms"]),
                         (Result.PASS,60000,60016))

    def test_each_gate_before_or_during_hold(self):
        for term in Term:
            with self.subTest(term=term):
                for prefix in ([], [READY]):
                    details = dict(goal_type=2, fidget=True) if term is Term.ACTIVE_GOAL else {}
                    a = Stub(prefix + [Notice(Event.VIOLATION, 100, term, **details), at(Event.HELD, 1000)])
                    r = run(a, 1000)
                    invalid = term is Term.ACTIVE_GOAL and not prefix
                    self.assertEqual(r["first_stop"], Result.PROTOCOL if invalid else Result.UNSAFE)
                    self.assertEqual(r["first_term"], None if invalid else term)
                    self.assertFalse(r["teardown"])
                    self.assertEqual(a.calls[-3:], ["abort_owned", "terminal", "cleanup"])

    def test_first_stop_and_cleanup_independent_of_fatal(self):
        a = Stub([READY, Notice(Event.VIOLATION, 130, Term.DIALOG)],
                 Terminal(139, 11), Cleanup(True, True, True, False, True))
        r = run(a, 1000)
        self.assertEqual((r["first_stop"], r["first_term"], r["signal"], r["exit_code"]),
                         (Result.UNSAFE, Term.DIALOG, 11, 139))
        self.assertFalse(r["copy_removed"])
        self.assertEqual(r["result"], Result.CLEANUP)

    def test_protocol_rejects_bad_sequences(self):
        traces = [
            [at(Event.HELD, 1000)],
            [READY, at(Event.HELD, 999), at(Event.TEARDOWN, 1000)],
            [READY, at(Event.TEARDOWN, 1000)],
            [READY, at(Event.HELD, 1000)],
            [READY, at(Event.HELD, 1000), at(Event.TEARDOWN, 900)],
            [READY, at(Event.HELD, 1000), at(Event.TEARDOWN, 1000), at(Event.TEARDOWN, 1000)],
            [READY, at(Event.HELD, 120000)],
            [READY, Notice(Event.TEARDOWN, 1000, tile=True, origin=ORIGIN)],
        ]
        for trace in traces:
            with self.subTest(trace=trace):
                self.assertEqual(run(Stub(trace), 1000)["first_stop"], Result.PROTOCOL)

    def test_tile_and_origin_do_not_use_moves(self):
        for term, notice in ((Term.TILE, at(Event.HELD, 1000, (25, 30))),
                             (Term.ORIGIN, at(Event.TEARDOWN, 1100, origin=(0, 0)))):
            a = Stub([READY, at(Event.HELD, 1000), notice] if term == Term.ORIGIN else [READY, notice])
            self.assertEqual(run(a, 1000)["first_term"], term)

    def test_source_copy_live_and_timeout_are_distinct(self):
        for post, first in ((Cleanup(False, True, True, True, True), Result.COPY_CHANGED),
                            (Cleanup(True, False, True, True, True), Result.SOURCE_CHANGED),
                            (Cleanup(True, True, False, True, True), Result.LIVE_SAVE_CHANGED),
                            (Cleanup(True, True, True, True, False), Result.CLEANUP)):
            self.assertEqual(run(Stub(after=post), 1000)["first_stop"], first)
        self.assertTrue(run(Stub([], end=Terminal(None, timed_out=True)), 1000)["timed_out"])


if __name__ == "__main__":
    unittest.main()
