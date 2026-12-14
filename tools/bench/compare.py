"""Manual checkpoint driver and same-build A/A comparison (no game input injection)."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
import time

MANIFEST = Path(__file__).with_name("actions.json")
PLAN = json.loads(MANIFEST.read_bytes())
NS = 1_000_000_000
MIN_MAIN_SECONDS = 57  # Non-transition coverage gate shared with slice_accept.


class CaptureRejected(ValueError):
    """Only protocol diagnostics (no input paths or observed states)."""


def require(ok, reason):
    if not ok:
        raise CaptureRejected(reason)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1 << 16), b""):
            h.update(part)
    return h.hexdigest()


def cues(scene):
    count, period, steps = PLAN["scenes"][scene]
    out = [(f"{i+1}:{label}", (None if sec is None else i*period+sec))
           for i in range(count) for sec, label in steps]
    if scene not in ("transition", "dialogue"):
        out.append(("end", count*period))
    return out


def calibration(path):
    route = json.loads(path.read_bytes())
    scene = route["scene"]
    require(route["logical"] in PLAN["logical"] and scene in PLAN["scenes"], "unknown cell")
    allowed = ["cold"] + [f"warm-{n}" for n in range(1, 6)] if scene == "transition" else ["short"]
    require(route["entry"] in allowed and re.fullmatch("[a-f0-9]{64}", route["settings_sha256"]),
            "missing entry type or private configuration hash")
    hz = route["fixed_hz"]
    require(hz is None or (type(hz) in (int, float) and 1 <= hz <= 1000), "unverified refresh: use null")
    expected = route["expected"]
    require(isinstance(expected, dict) and set(expected) == {c for c, _ in cues(scene)} and
            all(isinstance(v, str) and v.strip() for v in expected.values()), "uncalibrated checkpoint(s)")
    require(type(route["tolerance_ms"]) is int and 0 < route["tolerance_ms"] <= 2000, "invalid timing tolerance")
    return route


def record(route_path, binary, settings, out):
    route = calibration(route_path)
    require(digest(settings) == route["settings_sha256"], "settings differ from calibration")
    print("Manual observer: real applied state at each cue; blank means invalid. Times are observer acknowledgments.")
    observed = []
    with out.open("x") as f:
        for cue, t in cues(route["scene"]):
            if observed and t is not None:
                time.sleep(max(0, (observed[0][1] + t*NS - time.monotonic_ns()) / NS))
            if route["scene"] == "transition" and cue == "1:end":
                time.sleep(max(0, (observed[-1][1]+10*NS-time.monotonic_ns())/NS))
            state = input(f"{cue} (at {t}s): " if t is not None else f"{cue} (on actual event): ")
            observed.append([cue, time.monotonic_ns(), state])
        json.dump(dict(mode="manual", route=digest(route_path), binary=digest(binary),
                       settings=digest(settings), manifest=digest(MANIFEST), observations=observed), f)


def checkpoints(route, receipt, offset):
    script = cues(route["scene"])
    obs = receipt["observations"]
    require(len(obs) == len(script), "missed/extra checkpoint")
    first = obs[0][1]
    values = {}
    for (cue, t), (actual, stamp, state) in zip(script, obs):
        require(actual == cue and state == route["expected"][cue] and type(stamp) is int and stamp > 0,
                "wrong checkpoint state or order")
        require(not values or stamp + offset > last, "nonmonotonic checkpoints")
        if t is not None:
            require(abs(stamp-first-t*NS) <= route["tolerance_ms"]*1_000_000, "missed action time")
        last = values[cue] = stamp + offset
    if route["scene"] == "transition":
        require(last-values["1:interactive"] >= 10*NS, "short post-transition window")
    return values


def quantile(sorted_values, percent):
    return sorted_values[(len(sorted_values)*percent+99)//100-1]


def metrics(d, hz):
    ordered = sorted(d)
    total = sum(d)
    result = {f"p{q}_ms": quantile(ordered, q)/1e6 for q in (50, 95, 99)}
    result.update(n=len(d), seconds=total/NS, fps=len(d)*NS/total, max_ms=ordered[-1]/1e6,
                  missed_slots=None, miss_pct=None, late_pct=None)
    if hz and sum(t*hz < NS/2 for t in d)*10 < len(d):
        k = [max(1, math.floor(t*hz/NS+0.5)) for t in d]
        misses = sum(k)-len(k)
        result.update(missed_slots=misses, miss_pct=100*misses/sum(k),
                      late_pct=100*sum(t*hz >= 1.5*NS for t in d)/len(d))
    return result


def route_upload(row, logical):
    """Match one successful TIG return to a single 1× or 2× XRGB8888 base."""
    w, h = map(int, logical.split("x"))
    width, height = int(row["width"]), int(row["height"])
    hd = (width, height) == (2*w, 2*h)
    require(hd or (width, height) == (w, h), "unexpected TIG base size")
    # hd_target pads to cache lines; SDL's 1× XRGB8888 surface is tightly packed.
    # bench_upload sums active bytes, not pitch. Multiple uploads (e.g. texture
    # then Classic recovery) lack per-upload metadata: do not certify them.
    pitch = ((4*width + 63) & ~63) if hd else 4*width
    require(int(row["pitch"]) == pitch and int(row["format"]) == 0x16161804,
            "unexpected TIG pitch or pixel format")
    require(int(row["upload_errors"]) == 0 and
            int(row["attempt_bytes"]) == int(row["upload_bytes"]) == width*height*4,
            "missing, failed or ambiguous TIG upload")
    return int(row["ns"]), hd


def run(folder, route_path, route, selected, *, require_main=False, diagnostic=False):
    trace, receipt_path = folder/"trace.csv", folder/"markers.json"
    r = json.loads(receipt_path.read_bytes())
    require(r["mode"] == "manual" and r["route"] == digest(route_path) and
            r["settings"] == route["settings_sha256"] and r["manifest"] == digest(MANIFEST) and re.fullmatch("[a-f0-9]{64}", r["binary"]), "receipt identity")
    require(trace.stat().st_size <= 64*1024**2, "trace exceeds recorder cap")
    with trace.open(encoding="ascii", newline="") as f:
        header = f.readline(2048)
        require(header.startswith("# v=2 "), "not a v2 trace")
        h = dict(kv.split("=", 1) for kv in header[2:].split())
        require(h.get("diagnostic") in (("route","route4") if diagnostic else (None,)), "wrong diagnostic build")
        observed = [] if h.get("diagnostic") == "route4" else None
        require(h["valid"] == "1" and all(int(h[k]) == 0 for k in
                ("drops", "failed_presents", "failed_uploads", "io_error")), "invalid/saturated trace")
        require(h["config"] == route["logical"] and h["clock"] == "SDL_GetTicksNS" and
                int(h["sync_mono"]) > 0, "wrong geometry or missing clock bridge")
        marks = checkpoints(route, r, int(h["sync_sdl"])-int(h["sync_mono"]))
        start, end = min(marks.values()), max(marks.values())
        col = f.readline().rstrip().split(",")
        if observed is not None:
            require(len(set(col)) == len(col), "duplicate route4 trace fields")
        ix = {k: col.index(k) for k in ("ns", "loop_id", "present_id", "path", "success", "upload_bytes")}
        stages = {k+"_ns": col.index(k+"_ns") for k in
                  "other ui services sim autosave camera iso main_display late world window scroll move upload final present".split()}
        intervals, walls = [], {k: [] for k in stages}
        observed_scroll = left = right = False
        publications = 0
        previous = stream = prior_lid = first = last = None
        payload = longest = edge = serial = loop = 0
        for line in iter(f.readline, "# end\n"):
            require(line, "unsealed trace")
            row = line.rstrip("\n").split(",")
            require(len(row) == len(col), "torn row")
            ns, lid, pid, path, ok = (int(row[ix[k]]) for k in ("ns","loop_id","present_id","path","success"))
            require(last is None or ns >= last, "reversed trace clock")
            if first is None:
                first = ns
            last = ns
            if path == 0:
                require(lid == loop+1 and pid == 0 and ok == -1, "invalid loop sequence")
                loop = lid
                continue
            require(pid == serial+1 and path in range(1,6) and ok == 1 and lid in (0, loop), "invalid present")
            serial = pid
            left |= ns <= start
            right |= ns >= end
            if start <= ns <= end:
                publications += path in (1, 2)
                if observed is not None and path in (1, 2):
                    observed.append(route_upload(dict(zip(col, row)), route["logical"]))
                observed_scroll |= lid > 0 and int(row[stages["scroll_ns"]]) > 0
            if previous is not None and ns > start and previous < end:
                overlap = min(ns, end)-max(previous, start)
                longest = max(longest, overlap)
                if previous < start or ns > end:
                    edge = max(edge, overlap)
                elif stream == path == selected:
                    amount = int(row[ix["upload_bytes"]])
                    require(amount >= 0, "negative payload")
                    parts = {k:int(row[i]) for k,i in stages.items()}
                    require(min(parts.values()) >= 0 and sum(parts.values()) <= overlap, "impossible exclusive work")
                    # Preflight requires both main returns in gameplay; a loop may
                    # advance between them. Still validate every row as in A/A.
                    if not require_main or (path == 2 and prior_lid and lid):
                        intervals.append(overlap)
                        payload += amount
                        for k, duration in parts.items():
                            walls[k].append(duration)
            previous, stream, prior_lid = ns, path, lid
        require(not f.read(1) and first is not None and start-first >= PLAN["settle_s"]*NS and
                end <= last, "missing warmup, measurement boundary, or bad footer")
    require(left and right, "no successful returns bracketing window")
    require(edge <= NS/20, f"censored boundary stall: {edge/1e6:.3f} ms inside window; rerun")
    require(route["scene"] != "pan" or observed_scroll, "pan has no observed in-loop scroll work")
    require(sum(intervals) > 0, "no measurable in-loop main interval" if require_main
            else "no measurable same-path interval")
    data = metrics(intervals, route["fixed_hz"])
    if diagnostic:
        data["publications"] = publications
        if observed is not None:
            data["route_returns"] = observed
    data.update(upload_MB_s=payload/data["seconds"]/1e6, bytes_per_flip=payload/len(intervals),
                all_paths_longest_gap_ms=longest/1e6, longest_clipped_edge_ms=edge/1e6,
                selected_unmeasured_ms=(end-start-sum(intervals))/1e6)
    if route["scene"] == "transition":
        data["observer_input_to_interactive_ms"] = (marks["1:interactive"]-marks["1:accepted"])/1e6
    for k, values in walls.items():
        values.sort()
        data.update({k[:-3]+f"_p{q}_ms": quantile(values,q)/1e6 for q in (95,99)})
    return (r["binary"], h["build"], h["flags"]), int(h["sync_mono"]), digest(trace), digest(receipt_path), data


def preflight(route_path, folder):
    """Check one sealed main-path capture; independence and noise require all pairs."""
    stage = "route"
    try:
        route = calibration(route_path)
        stage = "capture"
        identity, _, trace, markers, stats = run(folder, route_path, route, 2, require_main=True)
        require(route["scene"] == "transition" or stats["seconds"] >= MIN_MAIN_SECONDS,
                "incomplete main coverage")
        return dict(valid=True, scope="single main window", scene=route["scene"],
                    logical=route["logical"], entry=route["entry"], binary_sha256=identity[0],
                    trace_sha256=trace, markers_sha256=markers, route_sha256=digest(route_path),
                    intervals=stats["n"], seconds=stats["seconds"])
    except CaptureRejected as error:
        reason = str(error)
    except OSError:
        reason = "missing or unreadable file"
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, RecursionError):
        # Native parser errors may include private filenames, column text or input values.
        reason = "malformed data"
    return dict(valid=False, stage=stage, reason=reason)


def compare(route_path, folders, selected):
    route = calibration(route_path)
    require(len(folders) == 2*PLAN["pairs"] and selected in (1,2), "need five ordered pairs and TIG/main path")
    rows = [run(folder, route_path, route, selected) for folder in folders]
    require(len({x[0] for x in rows}) == 1 and all(len({row[k] for row in rows}) == len(rows) for k in (1,2,3)), "not independent matched same-build replicates")
    table = [{"pair": i//2+1, "side": "AB"[i%2], "trace_sha256": tr, "markers_sha256": rc, **data}
             for i, (_,_,tr,rc,data) in enumerate(rows)]
    summary = {}
    for name in rows[0][-1]:
        a, b = [[r[name] for r in table[s::2]] for s in (0,1)]
        if None in a+b:
            summary[name] = None
        else:
            summary[name] = {"A_median_range": [statistics.median(a),min(a),max(a)],
                             "B_median_range": [statistics.median(b),min(b),max(b)],
                             "max_abs_paired_noise": max(abs(x-y) for x,y in zip(a,b))}
    return dict(scene=route["scene"], logical=route["logical"], entry=route["entry"], path=selected,
                method="manual A/A; return cadence only", binary_sha256=rows[0][0][0],
                route_sha256=digest(route_path), manifest_sha256=digest(MANIFEST),
                system_telemetry=None, runs=table, summary=summary)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("cues").add_argument("scene", choices=PLAN["scenes"])
    rec = sub.add_parser("record")
    for name in ("route","binary","settings","markers"):
        rec.add_argument(name, type=Path)
    check = sub.add_parser("preflight", help="check one main-path window before collecting more")
    check.add_argument("route", type=Path)
    check.add_argument("folder", type=Path, metavar="RUN")
    aa = sub.add_parser("aa")
    aa.add_argument("route", type=Path)
    aa.add_argument("folders", type=Path, nargs=10, metavar="RUN")
    aa.add_argument("--path", type=int, choices=(1,2), default=2)
    args = ap.parse_args()
    try:
        if args.command == "preflight":
            report = preflight(args.route, args.folder)
            print(json.dumps(report, allow_nan=False))
            sys.exit(0 if report["valid"] else 1)
        if args.command == "aa":
            print(json.dumps(compare(args.route, args.folders, args.path), indent=2, allow_nan=False))
        elif args.command == "record":
            record(args.route, args.binary, args.settings, args.markers)
        else:
            for cue, sec in cues(args.scene):
                print(cue, "state-gated" if sec is None else f"{sec}s")
    except (ValueError, KeyError, OSError, TypeError, EOFError, IndexError, StopIteration) as error:
        sys.exit(f"Capture rejected: {error}")
