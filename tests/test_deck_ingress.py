"""Exercise the blocked device entry point, observer ABI and evidence forks; no display."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/bench"))
import deck_check
import deck_ingress as ingress
import deck_observer as observer

MS = 1_000_000
PREFIX = b"".join(
    (f"SDL EVENT: SDL_EVENT_WINDOW_{name} "
     f"(timestamp={ticks * MS} windowid=14 event=SDL_EVENT_WINDOW_{name} data1=0 data2=0)\n").encode()
    for name, ticks in (("SHOWN", 50), ("FOCUS_GAINED", 60)))
DOWN = (f"SDL EVENT: SDL_EVENT_KEY_DOWN (timestamp={110 * MS} windowid=14 "
        "which=1 state=pressed repeat=false scancode=41 keycode=27 mod=0x0)\n").encode()


def probe(**changes):
    return dict({key: 0 for key in ingress.FIELDS}, window=7, escape_code=9) | changes


def sample(now, ping, x11, invite=1):
    return dict(raw_ns=now * MS, tick_start=1000 * MS, event_logging=1,
                ping=ping, menu=2, invite=invite, x11=x11, x_active=7, x_focus=7)


class Diagnostic(unittest.TestCase):
    def setUp(self):
        self.before = [sample(1075, 73, probe()), sample(1095, 92, probe())]
        self.hit = probe(count=1, last_ns=108 * MS, last_window=7, last_code=9, last_sent=1, last_serial=1)
        self.x = dict(owned=7, target=7, active=7, focus=7, raw_ns=1100 * MS)

    def simulate(self, kind, log, after, *, lost=False, dismissed=False, stalled=False):
        receipt = {}
        baseline = ingress.prepare(receipt, PREFIX, self.before, **self.x)
        receipt.update(command_ok=True, send_raw_ns=self.x["raw_ns"], return_raw_ns=1120 * MS)
        times = (1130, 1150, 1195)
        pings = (125, 141, 185) if not stalled else (99,) * 3
        rows = self.before + [sample(now, ping, p, int(not dismissed))
                              for now, ping, p in zip(times, pings, after, strict=True)]
        if lost:
            rows[-1]["x_focus"] = 8
        with patch("time.clock_gettime_ns", return_value=(1201 if dismissed else 1210) * MS):
            ingress.observe(receipt, PREFIX + log, baseline, rows, deadline_raw_ns=1210 * MS,
                            rendered_raw_ns=1200 * MS if dismissed else None)
        self.assertEqual(receipt["outcome"], kind, receipt)
        return receipt

    def test_receipt_forks(self):
        empty, hit = [probe()] * 3, [self.hit] * 3
        self.simulate("addressed_not_observed", b"", empty)
        self.simulate("ingress_no_confirmed_enqueue", b"", hit)
        self.simulate("enqueued_not_dismissed", DOWN, hit)
        self.simulate("dismissed", DOWN, hit, dismissed=True)
        self.simulate("loop_not_alive", DOWN, hit, stalled=True)
        self.simulate("inconclusive", DOWN, hit, stalled=True, dismissed=True)
        self.simulate("inconclusive", DOWN, empty)
        self.simulate("inconclusive", DOWN, hit, lost=True)
        self.simulate("inconclusive", DOWN, hit[:2] + [None])
        self.simulate("inconclusive", DOWN, hit[:2] + [self.hit | {"window": 8}])
        self.simulate("inconclusive", DOWN, hit[:2] + [self.hit | {"other_count": 1}])
        self.simulate("inconclusive", DOWN, hit[:2] + [self.hit | {"count": 2}])
        self.simulate("inconclusive", DOWN, hit[:2] + [probe()])
        self.simulate("inconclusive", DOWN, [self.hit | {"last_ns": 111 * MS}] * 3)
        self.simulate("inconclusive", DOWN, [self.hit | {"last_sent": 0}] * 3)

    def test_late_ingress_does_not_borrow_earlier_heartbeat(self):
        for ticks, later in ((176, 1), (185, 0)):
            receipt = self.simulate("inconclusive", b"", [probe(), probe(), self.hit | {"last_ns": ticks * MS}])
            self.assertTrue(receipt["ingress"])
            self.assertTrue(receipt["legacy_alive_at_end"])  # Legacy heartbeat: after return, not after ingress.
            self.assertEqual(receipt["pings_after_ingress"], later)
            self.assertIn("without SDL KEY_DOWN or two later distinct menu pings", receipt["reason"])

    def test_pre_send_gate(self):
        for changes in (dict(owned=None), dict(target=9), dict(active=8), dict(focus=8), dict(raw_ns=1600 * MS)):
            with self.assertRaises(ValueError):
                ingress.prepare({}, PREFIX, self.before, **(self.x | changes))
        for bad in (probe(window=8), probe(count=1), probe(other_count=1), probe(escape_code=0), None):
            with self.assertRaises(ValueError):
                ingress.prepare({}, PREFIX, [self.before[0], self.before[1] | {"x11": bad}], **self.x)

    def test_coherent_samples_and_symbol_table(self):
        self.assertEqual(observer.PROBE_FIELDS, ingress.FIELDS)
        self.assertEqual(observer.read_probe(None, {}), {})
        symbols = dict(zip(ingress.SYMBOLS, range(256, 336, 8), strict=True))
        self.assertEqual(observer.read_probe(lambda _, k: (symbols[k],), symbols),
                         {"x11": dict(zip(ingress.FIELDS, symbols.values(), strict=True))})
        with self.assertRaises(ValueError):
            observer.read_probe(None, {ingress.SYMBOLS[0]: 256})
        responses = iter(range(20))
        self.assertEqual(observer.read_probe(lambda *_: (next(responses),), symbols), {"x11": None})
        nm = "\n".join(f"{offset:x} 8 B {key}" for key, offset in symbols.items())
        with patch("subprocess.check_output", return_value=nm):
            self.assertEqual(ingress.symbol_table("fixture"), symbols)
        for bad in (nm.split("\n", 1)[1], nm + "\n" + nm,
                    nm.replace("100 8 B", "100 4 B"), nm.replace("108 8 B", "100 8 B")):
            with patch("subprocess.check_output", return_value=bad), self.assertRaises(ValueError):
                ingress.symbol_table("fixture")

    def test_opt_in_device_launch_stops_before_touching_display(self):
        args = ["--engine", ".", "--sha", "unused", "--fixture", ".", "--references", ".",
                "--install", ".", "--lock", "unused", "--out", "unused", "--welcome-probe-only"]
        output = io.StringIO()
        with patch("subprocess.run") as run, patch("subprocess.check_output") as check, redirect_stdout(output):
            self.assertEqual(deck_check.main(args), 1)
        run.assert_not_called()
        check.assert_not_called()
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt["outcome"], "blocked")
        self.assertEqual(receipt["cleanup"], "not needed")
        for field in ("success", "normal_quit", "game_started", "input_sent", "launch_allowed"):
            self.assertIs(receipt[field], False)


    def test_static_preflight_disables_index_refresh_and_fsmonitor(self):
        args = ["--engine", ".", "--sha", "fixture", "--fixture", ".", "--references", ".",
                "--install", ".", "--lock", "unused", "--out", "unused",
                "--welcome-probe-only", "--preflight-only"]
        output = io.StringIO()
        cwd = str(Path.cwd().resolve())
        with (patch.object(deck_check, "output", side_effect=["fixture", ""]) as git,
              patch.object(ingress, "symbol_table", return_value={"bench_x11_window": 256}) as symbols,
              patch.object(deck_check, "digest", return_value="not-an-artifact-receipt"),
              redirect_stdout(output)):
            self.assertEqual(deck_check.main(args), 1)
        self.assertEqual([call.args for call in git.call_args_list], [
            ("git", "-C", cwd, "rev-parse", "HEAD"),
            ("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", cwd,
             "status", "--porcelain", "--untracked-files=no")])
        symbols.assert_called_once_with(Path(cwd) / "build/linux-x64-bench/arcanum-ce")
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt["symbol_status"], "present")
        self.assertIs(receipt["launch_allowed"], False)


if __name__ == "__main__":
    unittest.main()
