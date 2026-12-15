#!/usr/bin/env python3
"""Turn the engine's cumulative world-reason log lines into per-action counts."""

import re

FIELDS = ("requested", "shown", "incomplete", "rejected", "output", "texture", "pack", "memory")
_GENERATION = re.compile(r"Graphics generation=(\d+) (.*)")
_COUNT = re.compile(r"\bworld_([a-z]+)=(\d+)")
_BEGINNING = re.compile(rb"(?m)^(?:INFO: )?\[Beginning Game\]\r?\n")


def reconcile(counts):
    """The engine records exactly one outcome per request."""
    if counts["requested"] != sum(counts[k] for k in FIELDS[1:]):
        raise ValueError("World outcomes do not add up to the requested count.")
    return counts


def parse(log):
    """Return (byte offset, generation, counts) for each per-present line."""
    rows, offset = [], 0
    for raw in log.splitlines(keepends=True):
        match = _GENERATION.search(raw.decode("utf-8", "replace").rstrip("\r\n"))
        # An unterminated line may still be growing. Summary lines repeat totals.
        if match and raw.endswith(b"\n") and "summary=1" not in match.group(2).split():
            counts = {k: int(v) for k, v in _COUNT.findall(match.group(2))}
            if counts:  # Classic transition lines carry no world counters.
                if set(counts) != set(FIELDS):
                    raise ValueError("Unknown world counter set; update the parser.")
                rows.append((offset, int(match.group(1)), reconcile(counts)))
        offset += len(raw)
    return rows


def window(rows, start, end):
    """Sum per-generation counter deltas for lines that begin in [start, end)."""
    before, total = {}, dict.fromkeys(FIELDS, 0)
    for offset, generation, counts in rows:
        if offset >= end:
            break
        previous = before.get(generation, dict.fromkeys(FIELDS, 0))
        delta = {k: counts[k] - previous[k] for k in FIELDS}
        if min(delta.values()) < 0:
            raise ValueError(f"World counters went backwards in generation {generation}.")
        if offset >= start:
            for key in FIELDS:
                total[key] += delta[key]
        before[generation] = counts
    return reconcile(total)


def gameplay(log, menu_generation):
    """Keep only one newly observed generation, with actual presents after load."""
    starts = list(_BEGINNING.finditer(log))
    if not starts:
        return None
    if len(starts) != 1:
        raise ValueError("ambiguous loaded-game marker")
    start = starts[0].end()
    rows = parse(log)
    newer = [(offset, gen, counts) for offset, gen, counts in rows
             if offset >= start and gen > menu_generation]
    if not newer:
        return None
    generation = newer[0][1]
    if any(gen != generation for _, gen, _ in newer):
        raise ValueError("more than one graphics generation after load")
    for raw in log[newer[0][0]:].splitlines(keepends=True):
        if not raw.endswith(b"\n"):
            continue
        match = _GENERATION.search(raw.decode("utf-8", "replace").rstrip("\r\n"))
        if match and "summary=1" not in match.group(2).split() and int(match.group(1)) != generation:
            raise ValueError("graphics generation changed after the first gameplay present")
    # Post-load deltas exclude the menu and any presentation during save load.
    # Also retain the cumulative first gameplay generation, so even an early
    # memory fallback in that generation blocks the diagnostic.
    counts = newer[-1][2]
    post_load = window([row for row in rows if row[1] == generation], start, len(log))
    return {"generation": generation, "world": counts, "post_load": post_load}


def signature(step):
    """What must repeat. Present totals depend on timing and are not compared."""
    return {
        "origin": step["origin"],
        "zoom": step["zoom"],
        "logical": step["logical"],
        "reasons": sorted(k for k, v in step["world"].items() if v and k != "requested"),
    }


def mismatches(first, second):
    if [s["name"] for s in first] != [s["name"] for s in second]:
        return [{"action": "*", "field": "action list"}]
    out = []
    for a, b in zip(first, second):
        x, y = signature(a), signature(b)
        out += [{"action": a["name"], "field": k, "first": x[k], "second": y[k]}
                for k in x if x[k] != y[k]]
    return out
