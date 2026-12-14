#!/usr/bin/env python3
"""Synthetic checks of the Deck check's parsing and replay comparison."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/bench"))
import deck_check  # noqa: E402
import deck_world_log as log  # noqa: E402


def line(generation, *values, prefix="reason=0 "):
    counts = " ".join(f"world_{k}={v}" for k, v in zip(log.FIELDS, values))
    return f"VERBOSE: Graphics generation={generation} {prefix}{counts}\n".encode()


def rejected(function, *args):
    try:
        function(*args)
    except (ValueError, deck_check.Blocked):
        return True
    return False


before = line(1, 5, 5, 0, 0, 0, 0, 0, 0)
inside = [
    line(1, 7, 6, 1, 0, 0, 0, 0, 0),
    line(1, 999, 999, 0, 0, 0, 0, 0, 0, prefix="summary=1 "),
    b"Graphics generation=2 desired=Classic presented=Classic reason=0 latency_ns=1\n",
    line(3, 1, 0, 0, 0, 0, 0, 1, 0, prefix="desired=HD presented=Classic reason=5 "),
    line(3, 3, 0, 0, 0, 0, 0, 3, 0),
]
after = line(3, 4, 0, 0, 0, 0, 0, 4, 0)
data = before + b"".join(inside) + after + line(3, 9, 9, 0, 0, 0, 0, 0, 0).rstrip()
rows = log.parse(data)
assert len(rows) == 5, "summary, Classic transition and partial lines are excluded"
counts = log.window(rows, len(before), len(data) - len(data.split(after)[1]) - len(after))
assert counts == dict(requested=5, shown=1, incomplete=1, rejected=0, output=0, texture=0, pack=3, memory=0)
assert rejected(log.window, log.parse(line(1, 5, 5, 0, 0, 0, 0, 0, 0) + line(1, 4, 4, 0, 0, 0, 0, 0, 0)), 0, 10**6)
assert rejected(log.parse, b"Graphics generation=1 reason=0 world_requested=1\n")

step = {"name": "a", "origin": [0, 0], "zoom": 2, "logical": [1720, 720], "world": counts}
assert log.mismatches([step], [{**step, "world": {**counts, "requested": 50, "shown": 40}}]) == []
assert [m["field"] for m in log.mismatches([step], [{**step, "world": {**counts, "memory": 1}}])] == ["reasons"]
assert [m["field"] for m in log.mismatches([step], [{**step, "zoom": 1.5}])] == ["zoom"]
assert log.mismatches([step], [])

spec = deck_check.load_actions(deck_check.BENCH / "deck_check_actions.json")
assert {a["op"] for a in spec["actions"]} == {"still", "pan"}
assert sum(deck_check.MOVES[i][0][0] for i in deck_check.camera_path((-100, 0))) == -100
assert rejected(deck_check.camera_path, (1, 1))
print("Deck check synthetic tests passed.")
