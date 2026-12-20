"""Authored-only history proof tests; they never start Podman or delete a fixture."""
from copy import deepcopy
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_mount_fixture_history as history
from s5_stationary import Blocked

ROOT = history.fixture.DECK_TEST_ROOT / "S5-mount-fixture-abc12_34"
EVIDENCE = (
    ((10, 21), 120 * history.NS + 100, 120 * history.NS + 300),
    ((10, 22), 124 * history.NS + 100, 124 * history.NS + 300),
)
END = 130


def authored_events():
    result = []
    for i, sequence in enumerate(history.LIFECYCLES):
        t = EVIDENCE[i][1]
        for j, phase in enumerate(sequence):
            result.append({
                "Type": "container", "Image": history.deck.IMAGE, "Name": f"case-{i}",
                "Status": phase, "ID": ("a" if i == 0 else "b") * 64,
                "Attributes": {history.guard.LABEL: ("c" if i == 0 else "d") * 32},
                "timeNano": t + (200 if j == 0 else 1000 + j),
            })
    return result


def event_runner(events):
    return lambda *args, **kw: SimpleNamespace(
        returncode=0, stdout="\n".join(json.dumps(e) for e in events))


class HistoricalCleanupProof(unittest.TestCase):
    def test_explicit_canonical_pair(self):
        positive, negative = str(ROOT / "positive"), str(ROOT / "negative")
        self.assertEqual(history.explicit_pair(positive, negative), ROOT)
        for a, b in ((negative, positive), (positive + "/", negative),
                     (positive.replace("/positive", "//positive"), negative),
                     (positive.replace("/positive", "/a/../positive"), negative),
                     (str(ROOT / "x" / "positive"), str(ROOT / "x" / "negative"))):
            with self.subTest(a=a, b=b), self.assertRaises(Blocked):
                history.explicit_pair(a, b)

    def test_verified_owned_pair(self):
        self.assertEqual(history.owned_events(EVIDENCE, END, event_runner(authored_events())),
                         [("a" * 64, "c" * 32), ("b" * 64, "d" * 32)])

    def test_weak_or_inconsistent_history_refuses(self):
        clean = authored_events()
        for index, key, value in ((0, "Type", "pod"), (0, "Image", "unexpected"),
                                  (1, "Name", "other"), (2, "ID", "a" * 12),
                                  (3, "Attributes", {}),
                                  (4, "Status", "start"),
                                  (1, "timeNano", 120 * history.NS + 250),
                                  (7, "timeNano", 124 * history.NS + 50)):
            rows = deepcopy(clean)
            rows[index][key] = value
            with self.subTest(key=key, index=index), self.assertRaises(Blocked):
                history.owned_events(EVIDENCE, END, event_runner(rows))
        for rows in (clean[:-1], clean + [clean[0]], clean[:8] + [clean[3]] + clean[8:]):
            with self.assertRaises(Blocked):
                history.owned_events(EVIDENCE, END, event_runner(rows))

    def test_wide_or_unfinished_event_window_refuses_before_read(self):
        for end in (124, 180):
            with self.assertRaises(Blocked):
                history.owned_events(EVIDENCE, end, lambda *a, **k: self.fail("read attempted"))

    def test_proof_checks_both_cases_before_any_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            parent = root / ROOT.name
            parent.mkdir(mode=0o700)
            for name in history.CASE_NAMES:
                (parent / name).mkdir(mode=0o700)
            with (patch.object(history.fixture, "DECK_TEST_ROOT", root),
                  patch.object(history.fixture, "private_parent"),
                  patch.object(history, "case_evidence", side_effect=EVIDENCE),
                  patch.object(history, "remove_absent", side_effect=Blocked(history.fixture.Result.PREFLIGHT))):
                with self.assertRaises(Blocked):
                    history.remove_prior(
                        parent, END, podman=event_runner(authored_events()),
                        cleanup=lambda *a, **k: self.fail("cleanup attempted"),
                        make_receipt=lambda **k: self.fail("unverified receipt"),
                        remove_generation=lambda *a, **k: self.fail("unexpected removal"))
            self.assertEqual({q.name for q in parent.iterdir()}, set(history.CASE_NAMES))

    def test_historical_receipts_pin_verified_inodes_and_remove_generation(self):
        for swap in (False, True):
            with self.subTest(swap=swap), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                parent = root / ROOT.name
                parent.mkdir(mode=0o700)
                case_ids = {}
                for name in history.CASE_NAMES:
                    case = parent / name
                    case.mkdir(mode=0o700)
                    case_ids[name] = history.identity(case.lstat())
                evidence = {name: (case_ids[name], *timestamps[1:])
                            for name, timestamps in zip(history.CASE_NAMES, EVIDENCE)}
                generation_id = history.identity(parent.lstat())
                calls = []
                absences = []

                def check_absence(groups, _):
                    absences.append(groups)
                    if swap and len(absences) == 2:
                        (parent / "positive").rename(root / "retained-original")
                        (parent / "positive").mkdir(mode=0o700)

                def scenario_cleanup(p, case, *, removal):
                    self.assertFalse(swap, "cleanup attempted on substituted inode")
                    self.assertEqual(p, parent)
                    self.assertEqual(removal.case_identity, case_ids[case.name])
                    self.assertEqual(removal.generation_identity, generation_id)
                    calls.append(case.name)

                def generation_cleanup(test_root, p, *, generation_identity):
                    self.assertFalse(swap, "generation removal attempted")
                    self.assertEqual((test_root, p, generation_identity),
                                     (root, parent, generation_id))
                    calls.append("generation")

                with (patch.object(history.fixture, "DECK_TEST_ROOT", root),
                      patch.object(history.fixture, "private_parent"),
                      patch.object(history, "case_evidence", side_effect=lambda _, name, __: evidence[name]),
                      patch.object(history, "owned_events", return_value=(("a" * 64, "c" * 32),
                                                                           ("b" * 64, "d" * 32))),
                      patch.object(history, "remove_absent", side_effect=check_absence),
                      patch.object(history, "emit")):
                    def invoke():
                        history.remove_prior(parent, END, podman=None, cleanup=scenario_cleanup,
                                             make_receipt=SimpleNamespace,
                                             remove_generation=generation_cleanup)
                    if swap:
                        with self.assertRaises(Blocked):
                            invoke()
                        self.assertEqual(calls, [])
                    else:
                        invoke()
                        self.assertEqual(calls, ["positive", "negative", "generation"])

    def test_matching_history_does_not_replace_live_absence(self):
        group = [("a" * 64, "c" * 32)]
        for exists, labels in ((0, ""), (125, ""), (1, "a" * 64)):
            def unsafe(*args, **kw):
                return SimpleNamespace(returncode=exists if args[0] == "container" else 0,
                                       stdout=labels)
            with self.assertRaises(Blocked):
                history.remove_absent(group, unsafe)
        with patch.object(history, "require", wraps=history.require) as assertions:
            def safe(*args, **kw):
                return SimpleNamespace(returncode=int(args[0] == "container"), stdout="")
            history.remove_absent(group, safe)
            self.assertEqual(assertions.call_count, 2)


if __name__ == "__main__":
    unittest.main()
