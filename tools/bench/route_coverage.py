"""Summarize one private pan diagnostic. Not benchmark or visibility evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import compare
from compare import require

REASONS = ("classic", "hd", "incomplete", "rejected", "output", "texture", "reset", "held", "pack")


FAMILIES = ("static", "actor", "other")
# Order is the private route2 wire contract (HdRouteDrop).
DROPS = ("not_visited", "other_type", "target", "palette_override", "color_blend",
         "other_blend", "flags", "palette_missing", "palette_changed", "surface",
         "scaled", "shape", "cache", "clipped", "sequence", "timing", "owner_missing",
         "path", "badart", "blit_failed")


def inventory(path, sync, start, end):
    require(path.stat().st_size <= 96*1024**2, "oversize diagnostic")
    keys, counts, frames = [], {}, Counter()
    previous = 0
    with path.open(encoding="ascii", newline="") as stream:
        header = stream.readline(128)
        legacy = header == "route1,%d,%d\n" % sync
        require(legacy or header == "route2,%d,%d\n" % sync, "wrong process or diagnostic version")
        drops = None if legacy else {k: Counter() for k in FAMILIES}
        batch = set()
        for serial in range(1, 1048576):
            row = stream.readline(512)
            require(row.endswith("\n"), "missing seal: check source stability, caps and storage")
            if row == f"end,{serial}\n":
                require(not batch and not stream.read(1), "orphan rejections or data after seal")
                break
            kind, *data = row.rstrip("\n").split(",")
            require(not batch or kind in ("drop", "present"), "unpublished rejection batch")
            if kind == "key":
                i, name, rot, n = data
                require(int(i) == len(keys) < 2048 and int(rot) in (1, 8) and 1 <= int(n) <= 4096
                        and re.fullmatch(r"art/(?:[a-z0-9_-]+/)*[a-z0-9_.-]+\.art", name)
                        and name != "art/badart.art", "invalid source key")
                keys.append((name, int(rot), int(n)))
                continue
            t, *data = map(int, data)
            require(previous <= t, "reversed diagnostic clock")
            require(not batch or t == previous, "rejections outside publication")
            previous = t
            if kind == "drop":
                family, why, n = data
                require(not legacy and 0 <= family < len(FAMILIES) and 0 <= why < len(DROPS)
                        and 0 < n < 1048576 and (family, why) not in batch, "invalid rejection counter")
                batch.add((family, why))
                if start <= t <= end:
                    drops[FAMILIES[family]][DROPS[why]] += n
                continue
            if kind == "present":
                batch.clear()
                loaded, reason = data
                require(loaded in (0,1) and 0 <= reason < len(REASONS), "invalid publication")
                if start <= t <= end:
                    frames[REASONS[reason]] += 1
                    frames["pack_loaded"] += loaded
                continue
            require(kind == "draw", "unknown record")
            i, actor, p, d, f, w, h, sample = data
            require(0 <= i < len(keys), "unknown key")
            name, rot, n = keys[i]
            require(actor in (0,1) and (actor or n == 1) and sample in (0,1) and 0 <= p < 4
                    and 0 <= d < rot and 0 <= f < n and 1 <= w <= 8192 and 1 <= h <= 8192,
                    "invalid draw")
            if start <= t <= end:
                key = ("actor" if actor else "static", name, p, d, f)
                entry = counts.setdefault(key, dict(rotations=rot, frames_per_rotation=n, logical_size=[w,h],
                                                    draws=0, sampled_draws=0))
                require(entry["logical_size"] == [w,h], "geometry changed")
                entry["draws"] += 1
                entry["sampled_draws"] += sample
        else:
            raise compare.CaptureRejected("diagnostic overflow")
    require(len({k[0] for k in keys}) == len(keys), "ambiguous source keys")
    return counts, frames, drops


def summarize(route_path, folder, binary, private):
    route = compare.calibration(route_path)
    require(route["scene"] == "pan", "use the calibrated pan route")
    identity, _, trace, _, stats = compare.run(folder, route_path, route, 2, require_main=True, diagnostic=True)
    require(compare.digest(binary) == identity[0], "binary differs from observer receipt")
    require(stats["seconds"] >= compare.MIN_MAIN_SECONDS, "incomplete route")
    with (folder/"trace.csv").open() as f:
        meta = dict(item.split("=", 1) for item in f.readline()[2:].split())
    sync = int(meta["sync_sdl"]), int(meta["sync_mono"])
    marks = compare.checkpoints(route, json.loads((folder/"markers.json").read_bytes()), sync[0]-sync[1])
    counts, frames, drops = inventory(folder/"route.csv", sync, min(marks.values()), max(marks.values()))
    require(sum(frames[r] for r in REASONS) == stats["publications"] > 0, "incomplete publication coverage")
    result = dict(scope="pan diagnostic only", binary_sha256=identity[0], trace_sha256=trace,
                  route_sha256=compare.digest(route_path), publications=frames,
                  valid=bool(counts), capture_valid=True, source_witness="missing: independent SHA256@ORIGIN required")
    for family in FAMILIES:
        group = {k:v for k,v in counts.items() if k[0] == family}
        result[family] = dict(groups=len({k[:3] for k in group}), frame_keys=len(group),
                              draws=sum(v["draws"] for v in group.values()),
                              sampled_draws=sum(v["sampled_draws"] for v in group.values()))
        result[family]["rejections"] = None if drops is None else drops[family]
        result[family]["attempts"] = None if drops is None else result[family]["draws"] + sum(drops[family].values())
    if not counts:
        if drops is None:
            result["reason"] = "no eligible draws; legacy route1 did not record rejection reasons"
        elif not any(drops.values()):
            result["reason"] = "no sorted world dispatches observed"
        else:
            result["reason"] = "no eligible draws; inspect per-family rejections"
    if private:
        result["local_only"] = [dict(kind=k, art_path=name, palette=p, rotation=d, frame=f, **v)
                                for (k,name,p,d,f),v in sorted(counts.items())]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--private-keys", action="store_true", help="local only: never share this output")
    args = parser.parse_args()
    try:
        report = summarize(args.route, args.run, args.binary, args.private_keys)
    except compare.CaptureRejected as error:
        report = dict(valid=False, reason=str(error))
    except (OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError, RecursionError):
        report = dict(valid=False, reason="missing or malformed report, trace, binary or markers")
    report.setdefault("capture_valid", False)
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["valid"] else 1)
