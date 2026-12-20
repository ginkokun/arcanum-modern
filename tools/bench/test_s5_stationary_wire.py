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
