"""Evaluate private PLAN-001 evidence offline. Only stdout is shareable."""
import json
import re
import sys
from pathlib import Path
from statistics import median

import compare as bench

CHECKS = """preflight storage backup deploy smoke review rollback
compiled_out runtime_off no_pack bad_pack hd_to_classic base_rgb final_rgb
picks events_ap_timing normalized_saves single_present painter_order recovery
static_seam actor_action toggle_latency inputs adapters uninstall
ac_kde matched_settings stable_aa instrumented soak_30m memory_swap no_crash
owner_detail owner_motion owner_controls""".split()
HASHES = "binary fixtures pack sdk deployment observations soak install_before install_after protected_before protected_after".split()
REASONS = "hd incomplete rejected output texture pack".split()
PRIMARY = "1720x720"
ENTRIES = ["cold"] + [f"warm-{i}" for i in range(1, 6)]
CELLS = [(size, scene, entry) for size in bench.PLAN["logical"] for scene in bench.PLAN["scenes"]
         for entry in (ENTRIES if scene == "transition" else ["short"])]
INVALID = (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError, RecursionError)
TEMPLATE = dict.fromkeys(CHECKS + HASHES + ["commit", "output", "fixed_hz"])


def pacing(samples, misses):
    if None in samples:
        return "gap"
    pairs = list(zip(samples[::2], samples[1::2]))
    noise = max(abs(a-b) for a, b in pairs[:5])
    limit = 1 if misses else median(a for a, b in pairs[5:]) * .05
    changes = [b-a for a, b in pairs[5:]]
    delta = median(changes)
    if delta > max(noise, limit) and sum(x > 0 for x in changes) >= 4:
        return "fail"
    if noise >= limit or delta >= limit:
        return "gap"


def unique(items):
    bench.require(len(items) == len(dict(items)), "duplicate key")
    return dict(items)


def load(path):
    data = json.loads(path.read_bytes(), object_pairs_hook=unique)
    bench.require(type(data) is dict, "expected object")
    return data


def qualify(root):
    gaps, failures, report = [], [], {}
    try:
        proof = load(root/"proof.json")
        report["proof"] = bench.digest(root/"proof.json")
    except INVALID:
        proof = {}
        gaps.append("proof.json")
    for key in CHECKS:
        if proof.get(key) is not True:
            (failures if proof.get(key) is False else gaps).append(key)
    for key in HASHES + ["commit"]:
        value = proof.get(key)
        if isinstance(value, str) and re.fullmatch("[0-9a-f]{40}" if key == "commit" else "[0-9a-f]{64}", value):
            report[key] = value
        else:
            gaps.append(key)
    for key in ("install", "protected"):
        if key+"_before" in report and key+"_after" in report and report[key+"_before"] != report[key+"_after"]:
            failures.append(key)
    hz = proof.get("fixed_hz")
    for key, valid in (("output", proof.get("output") == "3440x1440"),
                       ("fixed_hz", type(hz) in (float, int) and 59.9 <= hz <= 60)):
        if valid:
            report[key] = proof[key]
        else:
            gaps.append(key)

    table, cold, visible = {}, {}, {"actor": {}, "static": {}}
    ends, seen = {}, set()
    for size, scene, entry in CELLS:
        name = f"{size}/{scene}/{entry}"
        folder = root/name
        try:
            path = folder/"route.json"
            route = load(path)
            bench.require(isinstance(route["expected"], dict) and bench.calibration(path) == route, "route")
            bench.require((route["logical"], route["scene"], route["entry"], route["fixed_hz"]) ==
                          (size, scene, entry, hz), "route")
            rows = [bench.run(folder/str(i), path, route, 2) for i in range(20)]
            anchors = [r[1] for r in rows]
            # Slots are chronological. Reorder BA pairs only after checking independence.
            bench.require(anchors == sorted(set(anchors)) and len({r[0] for r in rows}) == 1
                          and rows[0][0][0] == report["binary"], "replicates")
            bench.require(all(len({r[k] for r in rows}) == 20 for k in (2, 3)), "duplicate capture")
            if entry.startswith("warm"):
                bench.require(cold[size] == [r[1:3] for r in rows], "transition process")
            else:
                bench.require(seen.isdisjoint(anchors), "reused process")
                seen.update(anchors)
                if entry == "cold":
                    cold[size] = [r[1:3] for r in rows]
            metrics = ["p95_ms", "p99_ms", "miss_pct"]
            if scene == "transition":
                metrics.extend(("observer_input_to_interactive_ms", "all_paths_longest_gap_ms"))
                windows = [load(folder/str(i)/"markers.json")["observations"] for i in range(20)]
                bench.require(all(w[0][1] > ends.get(a, 0) for w, a in zip(windows, anchors)), "overlap")
                ends.update((a, w[-1][1]) for w, a in zip(windows, anchors))
            order = [i ^ ((i % 10 // 2) % 2) for i in range(20)]
            for metric in metrics:
                result = pacing([rows[s][-1][metric] for s in order], metric == "miss_pct")
                if result:
                    (failures if result == "fail" else gaps).append(name+"/"+metric)
            data = []
            for i, slot in enumerate(order):
                _, _, trace, markers, stats = rows[slot]
                candidate = i >= 10 and i % 2 == 1
                mode = ("HD" if size == PRIMARY else "control") if candidate else "Classic"
                w, h = map(int, size.split("x"))
                payload = stats["bytes_per_flip"]
                bench.require(scene == "transition" or stats["seconds"] >= bench.MIN_MAIN_SECONDS, "incomplete coverage")
                if mode != "HD":
                    bench.require(payload == w*h*4, "unexpected physical control")
                else:
                    bench.require(w*h*4 <= payload <= w*h*16, "invalid HD payload")
                    counts = load(folder/str(slot)/"visible.json")
                    for kind in ("static", "actor"):
                        v = counts[kind]
                        bench.require(type(v) is dict and v.keys() == set(REASONS) and
                                      all(type(n) is int and n >= 0 for n in v.values()), "counts")
                        total = sum(v.values())
                        physical = (payload/(w*h*4)-1)*stats["n"]/3
                        bench.require(abs(round(physical)-physical) < 1e-6 and v["hd"] <= round(physical)
                                      and total-v["hd"] <= stats["n"]-round(physical),
                                      "visibility exceeds uploads")
                        if total:
                            visible[kind].setdefault(name, set()).add(slot)
                            if 2*v["hd"] <= total:
                                failures.append(f"{name}/{slot}/{kind}")
                    stats["visible"] = {k: counts[k] for k in ("static", "actor")}
                data.append(dict(slot=slot, mode=mode, trace=trace, markers=markers, **stats))
            table[name] = dict(route=bench.digest(path), runs=data)
        except INVALID:
            gaps.append(name)
    gaps.extend(k for k, cells in visible.items() if not any(len(slots) == 5 for slots in cells.values()))
    verdict = "fail" if failures else "inconclusive" if gaps else "pass"
    return dict(verdict=verdict, failures=failures, gaps=gaps, evidence=report, cells=table)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: slice_accept.py --template | PRIVATE_DIRECTORY")
    result = TEMPLATE if sys.argv[1] == "--template" else qualify(Path(sys.argv[1]))
    print(json.dumps(result, allow_nan=False, indent=2 if result is TEMPLATE else None))
    sys.exit(0 if result is TEMPLATE else ["pass", "fail", "inconclusive"].index(result["verdict"]))
