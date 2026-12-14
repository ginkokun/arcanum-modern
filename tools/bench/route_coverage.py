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
SHADOWS = ('none', 'source_only', 'ambient')
# Order is the private route2/3 wire contract (HdRouteDrop).
DROPS = ("not_visited", "other_type", "target", "palette_override", "color_blend",
         "other_blend", "flags", "palette_missing", "palette_changed", "surface",
         "scaled", "shape", "cache", "clipped", "sequence", "timing", "owner_missing",
         "path", "badart", "blit_failed")


def score_batch(data, summary):
    loaded, reason, hd, detail, *totals = data
    # video.c only assigns HD_RESET/HD_HELD when no successful return is logged.
    require(reason not in (6, 7), "failed presentation reason on successful return")
    require(len(totals)==6 and hd in (0,1) and hd==(reason==1) and detail in (0,1)
            and detail <= hd <= loaded, "inconsistent HD publication")
    for f in range(2):
        draws, sampled, lit = totals[3*f:3*f+3]
        require(0 <= lit <= sampled <= draws < 1048576, "invalid sprite totals")
        if summary is not None:
            family = summary.setdefault(FAMILIES[f], Counter())
            family["candidates"] += draws
            family["sampled"] += sampled
            family["tinted"] += lit
    if summary is not None:
        frame = summary.setdefault("batches",Counter())
        samples = totals[1]+totals[4]
        tinted = totals[2]+totals[5]
        frame["hd_surface"] += hd
        frame["hd_surface_with_detail"] += detail
        frame["detail_with_samples"] += int(detail and samples>0)
        frame["detail_with_tinted_samples"] += int(detail and tinted>0)
        frame["classic_after_samples"] += int(not hd and samples>0)
        frame["classic_fallback"] += int(not hd and reason!=0)
    return loaded, reason


def inventory(path, sync, start, end, *, aggregate=None, returns=None, check_all_returns=False):
    require(path.stat().st_size <= 96*1024**2, "oversize diagnostic")
    keys, counts, frames = [], {}, Counter()
    previous = 0
    with path.open(encoding="ascii", newline="") as stream:
        header = stream.readline(128)
        legacy = header == "route1,%d,%d\n" % sync
        integrated = aggregate is not None
        project = header == ("route4,%d,%d\n" if integrated else "route3,%d,%d\n") % sync
        require(not integrated or (project and returns is not None), "require matching aggregate observer")
        pos = 0
        require(legacy or project or header == "route2,%d,%d\n" % sync, "wrong process or diagnostic version")
        drops = None if legacy else {k: Counter() for k in FAMILIES}
        shadow = None
        if project:
            shadow = {f: {k: Counter() for k in SHADOWS[1:]} for f in FAMILIES[:2]}
            shadow["batches"] = Counter()
        batch = set()
        for serial in range(1, 1048576):
            row = stream.readline(512)
            require(row.endswith("\n"), "missing seal: check source stability, caps and storage")
            if row == f"end,{serial}\n":
                require(not batch and not stream.read(1), "orphan rejections or data after seal")
                break
            kind, *data = row.rstrip("\n").split(",")
            require(not integrated or kind in ("drop","present"), "unexpected aggregate row")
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
                family, why, n, mode = data if project else [*data, 0]
                require(not legacy and 0 <= family < len(FAMILIES) and 0 <= mode < len(SHADOWS)
                        and 0 < n < 1048576 and (family, why, mode) not in batch, "invalid rejection counter")
                if mode:
                    require(family < 2 and (9 <= why <= 18 or why == len(DROPS))
                            and not (family == 0 and why == DROPS.index("owner_missing")), "invalid shadow gate")
                else:
                    require(0 <= why < len(DROPS), "invalid rejection reason")
                batch.add((family, why, mode))
                if start <= t <= end:
                    drops[FAMILIES[family]]["palette_changed" if mode else DROPS[why]] += n
                    if mode:
                        gate = "shape_pass" if why == len(DROPS) else DROPS[why]
                        shadow[FAMILIES[family]][SHADOWS[mode]][gate] += n
                continue
            if kind == "present":
                # Co-occurrence in a publication batch, not proof of final visibility or fallback.
                if project and start <= t <= end and any(w == len(DROPS) and m == 2 for _, w, m in batch):
                    shadow["batches"]["ambient_shape_pass"] += 1
                    if any(f < 2 and (w != len(DROPS) or m != 2) for f, w, m in batch):
                        shadow["batches"]["also_other_target_rejections"] += 1
                    if any(f == 2 for f, _, _ in batch):
                        shadow["batches"]["also_other_types"] += 1
                batch.clear()
                if integrated:
                    inside = start <= t <= end
                    loaded, reason = score_batch(data, aggregate if inside else None)
                    if inside or check_all_returns:
                        require(pos < len(returns) and (t, reason == 1) == returns[pos],
                                "publication timestamp or base differs from trace")
                        pos += 1
                else:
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
    if integrated:
        require(pos == len(returns),"publication count differs from trace")
    require(len({k[0] for k in keys}) == len(keys), "ambiguous source keys")
    return counts, frames, drops, shadow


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
    combined = meta["diagnostic"] == "route4"
    aggregate = {} if combined else None
    counts, frames, drops, shadow = inventory(folder/"route.csv", sync, min(marks.values()), max(marks.values()),
                                             aggregate=aggregate, returns=stats.get("route_returns"))
    require(sum(frames[r] for r in REASONS) == stats["publications"] > 0, "incomplete publication coverage")
    result = dict(scope="pan diagnostic only", binary_sha256=identity[0], trace_sha256=trace,
                  route_sha256=compare.digest(route_path), publications=frames,
                  what_if=shadow, valid=bool(counts), capture_valid=True, source_witness="missing: independent SHA256@ORIGIN required")
    for family in FAMILIES:
        group = {k:v for k,v in counts.items() if k[0] == family}
        result[family] = dict(groups=len({k[:3] for k in group}), frame_keys=len(group),
                              draws=sum(v["draws"] for v in group.values()),
                              sampled_draws=sum(v["sampled_draws"] for v in group.values()))
        result[family]["rejections"] = None if drops is None else drops[family]
        result[family]["attempts"] = None if drops is None else result[family]["draws"] + sum(drops[family].values())
    if shadow is not None:
        for family in FAMILIES[:2]:
            classified = sum(sum(c.values()) for c in shadow[family].values())
            shadow[family]["unclassified"] = drops[family]["palette_changed"] - classified
    if combined:
        require(not private, "route4 has no resource keys")
        result["scope"] = "aggregate pan diagnostic, not final pixel or timing evidence"
        result["aggregate"] = aggregate
        for family in FAMILIES:
            candidates = aggregate.get(family,{}).get("candidates",0)
            result[family] = dict(rejections=drops[family], attempts=candidates + sum(drops[family].values()))
        # No keys, no assembly permission. An HD mode bit, a sampled draw and
        # a nonuniform base in isolation cannot establish a tinted batch.
        result["valid"] = aggregate["batches"]["detail_with_tinted_samples"] > 0
        if not result["valid"]:
            result["reason"] = "no published HD detail with same-batch tinted samples"
        return result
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
