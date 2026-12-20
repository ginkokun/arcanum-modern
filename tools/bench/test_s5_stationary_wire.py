import json
import unittest
from s5_stationary import Blocked, Event, Result, Term
from s5_stationary_wire import NativeProtocol, PREFIX


class Wire(unittest.TestCase):
    def setUp(self):
        self.p = NativeProtocol("a"*40, None, (3440, 1440, 60.0))
        self.base = dict(event="identity", build_sha="a"*40, scenario_sha256=self.p.scenario_sha,
                         driver="x11", mode=[3440,1440,60.0], window=[3440,1440])

    def send(self, **d):
        return self.p.accept(PREFIX+json.dumps(d))

    def test_exact_identity_quiet_and_exit(self):
        self.assertIsNone(self.p.accept("ignored private unrelated unstructured text"))
        self.send(**self.base)
        self.assertEqual(self.send(event="load", tile=[1, 2], origin=[-3, 4], elapsed_ms=0).event,Event.READY)
        self.assertEqual(self.send(event="hold_end",tile=[1,2],origin=[-3,4],elapsed_ms=60000).event,Event.HELD)
        self.send(event="teardown",reason="end",completed=True)
        self.assertEqual(self.send(event="exit",outcome="route_control_idle",reason="end",
                                   keyboard=0,mouse_buttons=0,save_invoked=False).event,Event.TEARDOWN)
        with self.assertRaises(Blocked):
            self.send(**self.base)

    def test_first_native_violation_and_unknown_fail_closed(self):
        self.send(**self.base)
        self.assertEqual(self.send(event="teardown",reason="own_window_lost_focus",completed=False).term,Term.FOCUS)
        self.setUp()
        self.send(**self.base)
        with self.assertRaises(Blocked) as e:
            self.send(event="teardown",reason="unrecognized_fault",completed=False)
        self.assertEqual(e.exception.result,Result.UNSAFE)
        self.assertTrue(self.p.teardown)

    def test_identity_rejects_mismatch_and_duplicate(self):
        for k,v in (("build_sha","b"*40),("driver","wayland"),("window",[3440,1450]),
                    ("mode",[3440,1440,59.9]),("scenario_sha256","z"*64)):
            with self.subTest(k=k):
                with self.assertRaises(Blocked):
                    self.send(**{**self.base,k:v})
        with self.assertRaises(Blocked):
            self.p.accept(PREFIX+'{"event":"identity","event":"load"}')

    def test_dialog_is_numeric_and_stops_before_ready(self):
        self.send(**self.base)
        self.assertEqual(self.send(event="dialog_started",script=76,pc_tile=[1,2],
                                   npc_tile=[3,4],elapsed_ms=15).term,Term.DIALOG)
        with self.assertRaises(Blocked):
            self.send(event="dialog_started",script="dialog content",pc_tile=[1,2],
                      npc_tile=[3,4],elapsed_ms=15)

    def _loaded(self):
        self.send(**self.base)
        self.send(event="load", tile=[1, 2], origin=[3, 4], elapsed_ms=0)

    def test_active_goal_is_observation_only(self):
        self._loaded()
        self.assertIsNone(self.send(event="active_goal", goal_type=2, fidget=True, elapsed_ms=4000))
        self.assertEqual(self.p.active_goal.goal_type, 2)
        self.assertIs(self.p.active_goal.fidget, True)
        stop = self.send(event="teardown", reason="route_control_active_goal", completed=False)
        self.assertEqual((stop.event, stop.term, stop.elapsed_ms), (Event.VIOLATION, Term.ACTIVE_GOAL, 4000))
        stop = self.send(event="exit", outcome="invalid", reason="route_control_active_goal",
                         keyboard=0, mouse_buttons=0, save_invoked=False)
        self.assertEqual((stop.event, stop.term, stop.elapsed_ms), (Event.VIOLATION, Term.ACTIVE_GOAL, 4000))

    def test_active_goal_diagnostic_is_typed_bounded_and_unique(self):
        record = dict(event="active_goal", goal_type=3, fidget=False, elapsed_ms=2250)
        self.send(**self.base)
        with self.assertRaises(Blocked):
            self.send(**record)
        self.send(event="load", tile=[1, 2], origin=[3, 4], elapsed_ms=0)
        for extra in (dict(goal_type=True), dict(goal_type=-2), dict(goal_type=2**31),
                      dict(fidget=1), dict(elapsed_ms=False), dict(elapsed_ms=-1),
                      dict(elapsed_ms=10**10), dict(unknown=0)):
            with self.subTest(extra=extra), self.assertRaises(Blocked):
                self.send(**(record | extra))
        self.assertIsNone(self.send(**record))
        with self.assertRaises(Blocked):
            self.send(**record)
        with self.assertRaises(Blocked):
            self.send(event="hold_end", tile=[1, 2], origin=[3, 4], elapsed_ms=60000)
        stop = self.send(event="teardown", reason="route_control_active_goal", completed=False)
        self.assertFalse(self.p.active_goal.fidget)
        self.assertIs(stop.term, Term.ACTIVE_GOAL)

    def test_diagnostic_never_overrides_another_stop(self):
        self._loaded()
        self.send(event="active_goal", goal_type=-1, fidget=False, elapsed_ms=15)
        stop = self.send(event="teardown", reason="own_window_lost_focus", completed=False)
        self.assertEqual((stop.term, stop.elapsed_ms), (Term.FOCUS, 0))

    def test_missing_diagnostic_cannot_make_active_goal_pass(self):
        self._loaded()
        with self.assertRaises(Blocked) as error:
            self.send(event="teardown", reason="route_control_active_goal", completed=False)
        self.assertEqual(error.exception.result, Result.PROTOCOL)
        with self.assertRaises(Blocked) as error:
            self.send(event="exit", outcome="invalid", reason="route_control_active_goal",
                      keyboard=0, mouse_buttons=0, save_invoked=False)
        self.assertEqual(error.exception.result, Result.PROTOCOL)

    def test_shutdown_input_not_silent(self):
        self.send(**self.base)
        self.send(event="load",tile=[1,2],origin=[3,4],elapsed_ms=0)
        self.send(event="hold_end",tile=[1,2],origin=[3,4],elapsed_ms=60000)
        self.send(event="teardown",reason="end",completed=True)
        with self.assertRaises(Blocked):
            self.send(event="exit",outcome="route_control_idle",reason="end",
                      keyboard=1,mouse_buttons=0,save_invoked=False)
        self.assertTrue(self.p.teardown)


if __name__ == "__main__":
    unittest.main()
