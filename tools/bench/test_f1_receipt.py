import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import f1_receipt as receipt


def evidence():
    plan = {
        "sha": "a" * 40, "object": "authored-scenery", "output": "authored-external",
        "power": "AC", "display_snapshot": "b" * 64, "hold_ms": 60000,
        "digests": {key: str(i + 1) * 64 for i, key in enumerate(receipt.DIGESTS)},
    }
    off = {k: plan[k] for k in ("sha", "object", "display_snapshot", "power")}
    off.update({
        "f1_enabled": False, "before": plan["digests"].copy(), "after": plan["digests"].copy(),
        "geometry": {"output": plan["output"], "window": [3440, 1440], "logical": [1720, 720],
                     "zoom": 2, "origin": [242860, -3487680], "mode": "exclusive_fullscreen",
                     "generation": 2, "menu_generation": 1},
        "guards": dict.fromkeys(receipt.GUARDS, True),
        "activity": dict.fromkeys(("keyboard", "mouse", "controller", "injected",
                                   "dialog", "autosave", "save"), 0),
        "interval": {"launch": 1, "hold_start": 1000, "hold_end": 61002, "exit": 61005},
        "stationary": {"completed_steps": ["load", "still", "end"], "movement_events": 0},
        "exit": {"code": 0, "signal": None, "timeout": False},
        "copy_diff": "verified_worldupdates_backup",
        "draws": {"lookups": 8, "ambient_rejections": 8, "sampled": 0, "tinted_sampled": 0},
        "presents": {"generation": 2, "total": 1800, "requested": 1800, "shown": 1800,
                     "fallbacks": dict.fromkeys(receipt.FALLBACKS, 0),
                     "coverage": {"hold_start": 1000, "hold_end": 61002, "first_serial": 11,
                                  "last_serial": 1810, "observed": 1800, "discontinuities": 0}},
    })
    on = copy.deepcopy(off)
    on["interval"] = {key: stamp + 62000 for key, stamp in off["interval"].items()}
    for key in ("hold_start", "hold_end"):
        on["presents"]["coverage"][key] = on["interval"][key]
    on["f1_enabled"] = True
    on["draws"].update(ambient_rejections=0, sampled=8, tinted_sampled=8)
    return {"schema": "f1-evidence/1", "plan": plan, "off": off, "on": on}


class EvidenceTest(unittest.TestCase):
    def assert_mutation(self, path, value, result, reason):
        data = evidence()
        parent = data
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        self.assertEqual(receipt.assess(data), (result, reason))

    def test_pass(self):
        self.assertEqual(receipt.assess(evidence()), ("PASS", "complete_supplied_evidence"))

    def test_no_object_off_stops(self):
        data = evidence()
        data["off"]["draws"].update(lookups=0, ambient_rejections=0)
        self.assertEqual(receipt.assess(data), ("INCONCLUSIVE", "on_after_off_not_applicable"))
        data["on"] = None
        self.assertEqual(receipt.assess(data)[0], "f1_scene_not_applicable")

    def test_off_invalid(self):
        self.assert_mutation(("off", "draws"),
                             dict(lookups=2, ambient_rejections=1, sampled=1, tinted_sampled=0),
                             "INCONCLUSIVE", "off_sampled")

    def test_no_sample_is_fail_but_missing_tint_is_inconclusive(self):
        self.assert_mutation(("on", "draws"),
                             dict(lookups=8, ambient_rejections=0, sampled=0, tinted_sampled=0),
                             "FAIL", "on_object_not_sampled")
        self.assert_mutation(("on", "draws", "tinted_sampled"), 0, "INCONCLUSIVE", "on_object_not_tinted")

    def test_on_fallback_and_unrequested(self):
        data = evidence()
        presents = data["on"]["presents"]
        presents["total"] += 1
        presents["coverage"]["observed"] += 1
        presents["coverage"]["last_serial"] += 1
        self.assertEqual(receipt.assess(data), ("FAIL", "on_non_hd_present"))
        for reason in receipt.FALLBACKS:
            with self.subTest(reason=reason):
                data = evidence()
                presents = data["on"]["presents"]
                presents["shown"] -= 1
                presents["fallbacks"][reason] = 1
                expected = "INCONCLUSIVE" if reason == "memory" else "FAIL"
                self.assertEqual(receipt.assess(data)[0], expected)

    def test_geometry_and_menu(self):
        for key, bad in dict(output="internal", window=[3440, 1439], logical=[3440, 1440],
                             zoom=1, origin=[242860, 0], mode="decorated_window", generation=1).items():
            with self.subTest(key=key):
                self.assert_mutation(("off", "geometry", key), bad, "INCONCLUSIVE", "f1_geometry_mismatch")

    def test_borderless_is_valid(self):
        self.assert_mutation(("on", "geometry", "mode"), "borderless", "INCONCLUSIVE",
                             "cross_launch_display_mode_changed")
        data = evidence()
        for launch in ("off", "on"):
            data[launch]["geometry"]["mode"] = "borderless"
        self.assertEqual(receipt.assess(data), ("PASS", "complete_supplied_evidence"))

    def test_stationary_proof(self):
        self.assert_mutation(("off", "stationary", "movement_events"), 1,
                             "INCONCLUSIVE", "movement_detected")
        self.assert_mutation(("on", "stationary", "movement_events"), False,
                             "INCONCLUSIVE", "invalid_stationary_evidence")
        self.assert_mutation(("on", "stationary", "completed_steps"), ["load", "pan", "end"],
                             "INCONCLUSIVE", "invalid_stationary_evidence")
        data = evidence()
        del data["on"]["stationary"]
        self.assertEqual(receipt.assess(data), ("INCONCLUSIVE", "invalid_launch_evidence"))

    def test_present_coverage(self):
        for boundary, value in (("hold_start", 1001), ("hold_end", 61001)):
            self.assert_mutation(("off", "presents", "coverage", boundary), value,
                                 "INCONCLUSIVE", "present_hold_mismatch")
        for field, value in (("first_serial", 0), ("last_serial", 1809), ("observed", 1799),
                             ("discontinuities", 1)):
            self.assert_mutation(("off", "presents", "coverage", field), value,
                                 "INCONCLUSIVE", "present_coverage_partial")
        for value in (None, {}, {"missing": 0}):
            self.assert_mutation(("on", "presents", "coverage"), value,
                                 "INCONCLUSIVE", "invalid_present_coverage")
        # A report showing no sampling must not become FAIL if coverage is unverified.
        data = evidence()
        data["on"]["draws"].update(sampled=0, tinted_sampled=0)
        data["on"]["presents"]["coverage"]["discontinuities"] = 1
        self.assertEqual(receipt.assess(data), ("INCONCLUSIVE", "present_coverage_partial"))

    def test_guards(self):
        for key in receipt.GUARDS:
            self.assert_mutation(("off", "guards", key), False, "INCONCLUSIVE", key + "_not_verified")
        for key in evidence()["off"]["activity"]:
            self.assert_mutation(("off", "activity", key), 1, "INCONCLUSIVE", "activity_detected")

    def test_integrity(self):
        for field in receipt.DIGESTS:
            self.assert_mutation(("on", "after", field), "f" * 64, "INCONCLUSIVE", "digest_mismatch")
        self.assert_mutation(("off", "copy_diff"), "other", "INCONCLUSIVE", "copy_diff_unapproved")
        self.assert_mutation(("on", "power"), "battery", "INCONCLUSIVE", "launch_identity_mismatch")
        self.assert_mutation(("on", "object"), "other", "INCONCLUSIVE", "launch_identity_mismatch")

    def test_order_and_teardown(self):
        self.assert_mutation(("on", "interval", "launch"), 100, "INCONCLUSIVE", "launch_order_unverified")
        self.assert_mutation(("off", "interval", "hold_end"), 5000, "INCONCLUSIVE", "invalid_interval")
        self.assert_mutation(("on", "exit", "signal"), 9, "INCONCLUSIVE", "abnormal_exit")
        self.assert_mutation(("on",), None, "INCONCLUSIVE", "missing_on")

    def test_contradictory_evidence(self):
        self.assert_mutation(("on", "draws", "sampled"), 99, "INCONCLUSIVE", "contradictory_draws")
        self.assert_mutation(("off", "presents", "requested"), 0, "INCONCLUSIVE", "contradictory_presents")
        self.assert_mutation(("on", "presents", "generation"), 1, "INCONCLUSIVE", "present_generation_mismatch")
        self.assert_mutation(("off", "presents", "fallbacks", "memory"), False,
                             "INCONCLUSIVE", "invalid_fallbacks")

    def test_invalid_json_cannot_be_pass(self):
        for raw in (b'{"x":1,"x":2}', b'{"a":NaN}', b"x" * (receipt.MAX_BYTES + 1)):
            with self.assertRaises(receipt.Invalid):
                receipt.decode(raw)

    def test_cli_with_synthetic_data_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            path.write_text(json.dumps(evidence()), encoding="utf-8")
            run = subprocess.run([sys.executable, "-B", receipt.__file__, str(path)],
                                 capture_output=True, check=True, text=True)
            data = json.loads(run.stdout)
            self.assertEqual(data["result"], "PASS")
            self.assertEqual(data["scope"], "supplied_evidence_only")
            self.assertEqual(len(data["receipt_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
