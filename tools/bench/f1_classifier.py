"""Offline no-census F1-a classifier for C7 and the 24 Dec 2026 verdicts.

CLI: python3 -B tools/bench/f1_classifier.py EVIDENCE.json
Output: one JSON object with row, result, reason, next, history and supplied
identity/evidence digests. Exit 0 automated PASS, 1 FAIL, 2 all other outcomes.
Evidence schema 1: {schema, plan, launches}; the authored plan()/launch() helpers
in test_f1_classifier.py give the exact field shape. The plan pins the merged
engine/classifier and admission record, exact scenario, output, power, five
content digests and S5 manifest. Every launch embeds the unchanged native stdout
and separate stderr (null if not retained), exit code, independently observed
flags/guard claims and before/after digests. environment_sha256_without_ambient_and_stats
covers all other environment keys; the two excluded flags are checked explicitly
(only mode changes on a valid pair, missing capture is a remediable T1 defect).
Owner view is null until recorded, then visible/not_visible (OFF) or
visible_tinted/not_accepted (ON). Do not synthesize missing markers or claim
cleanup/admission from the output. The producer retains raw files and both
attempts; a new object after the one legal re-pick gets its initial launch,
not a fresh per-mode retry budget. This is offline evidence interpretation only.

Reads supplied evidence only. Never starts a process, verifies a real install,
reserves a slot, or grants permission to launch. F1-c attests the admission
record and the hashes/observations supplied here; this is not that attestation.
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path

FALLBACKS = ("incomplete", "rejected", "output", "texture", "pack", "memory")
COUNTERS = ("presents", "requested", "shown", *FALLBACKS, "palette", "sampled", "tinted")
DIGESTS = ("package", "fixture", "pack_manifest", "pack_store", "settings_without_f1")
ENTRY = set("""f1_requires_separate_stationary_entry f1_requires_load_still_end
invalid_scenario_file scenario_requires_only_launcher_flag input_payload_logging_not_allowed
f1_ambient_setting_invalid f1_bench_trace_required invalid_display_mode
isolated_fixture_marker_required wrong_save_copy""".split())
DISTURBANCE = set("""own_window_lost_focus unexpected_input_or_close window_mode_changed
f1_autosave_requested f1_unexpected_dialog time_limit f1_hold_clock_unavailable
still_camera_moved main_loop_exit engine_exited_early""".split())
EARLY = {"invalid_gameplay_generation_zoom_or_hd", "gameplay_generation_zoom_or_hd_changed"}
REASONS = {2: "incomplete", 3: "rejected", 4: "output", 5: "texture", 8: "pack", 9: "memory"}
LIMIT = 8192
MAX_LOG = 8 * 1024 * 1024
MAX_INPUT = 96 * 1024 * 1024  # up to two modes, one retry, one re-pick
ENV = ("ARC_BENCH", "ARC_BENCH_F1", "ARC_BENCH_SCENARIO", "ARC_HD_STATIC", "ARC_HD_ACTOR",
       "ARC_HD_AMBIENT", "ARC_HD_AMBIENT_STATS", "ARC_BENCH_X11_ESCAPE", "SDL_EVENT_LOGGING")
BOUNDARY = ("event", "step", "index", "generation", "origin", "zoom", "logical", "scrolling",
            "requested", "shown", *FALLBACKS)
ORDER = ("identity", "step_start:load", "confirmed_load", "step_end:load", "step_start:still",
         "hold_start", "hold_end", "step_end:still", "step_start:end", "step_end:end", "exit")


class Invalid(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Invalid(reason)


def record(value, fields, reason):
    require(type(value) is dict and value.keys() == set(fields), reason)


def unsigned(n):
    return type(n) is int and 0 <= n < 2**64


def digest(s, length=64):
    return type(s) is str and re.fullmatch(r"[0-9a-f]{%d}" % length, s) is not None


def token(s):
    return type(s) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", s) is not None


def distinct(pairs):
    row = {}
    for key, value in pairs:
        require(key not in row, "duplicate_json_key")
        row[key] = value
    return row


def parse_json(text):
    def reject(_):
        raise Invalid("nonfinite_json")
    return json.loads(text, object_pairs_hook=distinct, parse_constant=reject)


def log_lines(text):
    require(type(text) is str and len(text.encode("utf-8")) <= MAX_LOG, "missing_or_oversize_log")
    return text.splitlines(keepends=True)


def reject_partial_tail(lines, prefixes, reason):
    # A cut final record may not contain the full marker name yet. Only
    # reject an unterminated tail which is itself an exact nonempty prefix
    # of one of this stream's native markers; ordinary unrelated lines are
    # still ignored by the normal marker filter.
    if lines:
        tail = lines[-1]
        require(not (tail and not tail.endswith("\n") and any(prefix.startswith(tail) for prefix in prefixes)), reason)


def wire(stdout):
    """Only the two owned native marker streams, in actual emission order."""
    snapshots, scenario, sequence = {}, {}, []
    lines = log_lines(stdout)
    reject_partial_tail(lines, ("ARC_F1_SNAPSHOT ", "ARC_SCENARIO "), "truncated_or_malformed_marker")
    for raw in lines:
        if not raw.startswith(("ARC_F1_SNAPSHOT", "ARC_SCENARIO")):
            continue
        prefix, sep, payload = raw.partition(" ")
        require(sep and raw.endswith("\n") and prefix in {"ARC_F1_SNAPSHOT", "ARC_SCENARIO"},
                "truncated_or_malformed_marker")
        row = parse_json(payload)
        require(type(row) is dict and type(row.get("event")) is str, "bad_marker")
        event = row["event"]
        if prefix == "ARC_F1_SNAPSHOT":
            record(row, ("event", "scene", *COUNTERS), "bad_snapshot_fields")
            require(event in {"confirmed_load", "hold_start", "hold_end"} and event not in snapshots,
                    "duplicate_or_unknown_snapshot")
            require(all(unsigned(row[k]) for k in ("scene", *COUNTERS)) and row["scene"] > 0,
                    "bad_snapshot_counter")
            snapshots[event] = row
            key = event
        else:
            if event == "identity":
                record(row, ("event", "build_sha", "scenario_sha256", "driver", "mode", "window"), "bad_identity")
                key = event
            elif event == "exit":
                record(row, ("event", "outcome", "reason", "keyboard", "mouse_buttons", "player_quit"), "bad_exit")
                require(type(row["reason"]) is str and row["outcome"] in {"scenario_exit", "invalid"}
                        and unsigned(row["keyboard"]) and unsigned(row["mouse_buttons"])
                        and row["player_quit"] is False, "bad_exit")
                key = event
            else:
                record(row, BOUNDARY, "bad_boundary")
                require(event in {"step_start", "step_end"} and row["step"] in {"load", "still", "end"}
                        and type(row["index"]) is int and row["index"] == ("load", "still", "end").index(row["step"])
                        and unsigned(row["generation"]) and all(unsigned(row[k]) for k in ("requested", "shown", *FALLBACKS)),
                        "bad_boundary")
                key = event + ":" + row["step"]
            require(key not in scenario, "duplicate_scenario_marker")
            scenario[key] = row
        require(not sequence or ORDER.index(key) > ORDER.index(sequence[-1]), "out_of_order_marker")
        sequence.append(key)
    require(not snapshots or "confirmed_load" in snapshots, "missing_confirmed_load")
    require("hold_end" not in snapshots or "hold_start" in snapshots, "missing_hold_start")
    return snapshots, scenario, sequence


def delta(begin, end, *, hold):
    # Same integer inequalities and subtractive fallback accounting as
    # bench_f1_delta_valid; loading→hold_start may have zero presents.
    require(begin["scene"] == end["scene"], "scene_changed")
    d = {k: end[k] - begin[k] for k in COUNTERS}
    require(all(v >= 0 for v in d.values()), "counter_regressed")
    require(not hold or 0 < d["presents"] < LIMIT, "hold_present_limit")
    require(d["requested"] <= d["presents"] and d["shown"] <= d["requested"]
            and d["tinted"] <= d["sampled"] and sum(d[k] for k in FALLBACKS) == d["requested"] - d["shown"],
            "counter_inconsistency")
    return d


def snapshot_deltas(snapshots):
    load = snapshots.get("confirmed_load")
    if load:
        require(not any(load[k] for k in COUNTERS[1:]), "pregame_counter_leak")
    start = snapshots.get("hold_start")
    if start:
        delta(load, start, hold=False)
    if "hold_end" in snapshots:
        return delta(start, snapshots["hold_end"], hold=True)
    return None


def ambient(stderr, retained, enabled):
    """Parse supporting *per-present* diagnostics, not the snapshot interval.

    Other stderr lines are ordinary engine output. Suspected ambient marker
    fragments, duplicate keys, invalid serials and invalid output fail closed.
    """
    require(enabled == "1" and retained is True, "ambient_capture_missing")
    rows = []
    fields = ("event", "serial", "requested", "hd", "reason", "attempts", "rejected", "sampled", "tinted", "peak_backing_bytes")
    rejection = ("flags", "override", "palette", "missing", "geometry", "target", "clipped", "masked")
    lines = log_lines(stderr)
    reject_partial_tail(lines, ('{"event":"ambient_world"', '{"event":"ambient_invalid"'), "ambient_truncated")
    for raw in lines:
        if "ambient_world" not in raw and "ambient_invalid" not in raw and not raw.startswith('{"event":"ambient'):
            continue
        require(raw.endswith("\n"), "ambient_truncated")
        row = parse_json(raw)
        require(type(row) is dict and row.get("event") == "ambient_world", "ambient_invalid")
        record(row, fields, "ambient_bad_fields")
        record(row["rejected"], rejection, "ambient_bad_rejection_fields")
        require(all(unsigned(row[k]) for k in fields if k not in {"event", "rejected"})
                and all(unsigned(v) for v in row["rejected"].values()), "ambient_bad_counter")
        require(row["serial"] == len(rows) + 1 and len(rows) < LIMIT, "ambient_serial_or_limit")
        require((row["requested"], row["hd"], row["reason"]) in
                {(0, 0, 0), (1, 1, 1)} | {(1, 0, reason) for reason in REASONS}, "ambient_reason_inconsistent")
        require(row["tinted"] <= row["sampled"] and row["attempts"] == row["sampled"] + sum(row["rejected"].values()),
                "ambient_draw_inconsistent")
        rows.append(row)
    require(rows, "ambient_output_missing")
    return rows


def result(row, status, reason, action, **extra):
    return dict(row=row, result=status, reason=reason, next=action, **extra)


def retry(row, status, reason, attempt, *, repeat="harness_defect", action="retry_same_mode"):
    return result(row, status, reason, action if attempt == 1 else "architect",
                  **({} if attempt == 1 else {"repeat": repeat}))


def check_plan(plan):
    record(plan, ("engine_sha", "classifier_sha", "admission_sha256", "scenario", "digests", "environment_sha256_without_ambient_and_stats",
                  "display_sha256", "output", "power", "window_mode", "s5_sha256"), "bad_plan")
    require(digest(plan["engine_sha"], 40) and digest(plan["classifier_sha"], 40)
            and all(digest(plan[k]) for k in ("admission_sha256", "environment_sha256_without_ambient_and_stats", "display_sha256", "s5_sha256")),
            "bad_plan_identity")
    require(type(plan["scenario"]) is str and re.fullmatch(r"load\nstill ([1-9]|10)\nend\n", plan["scenario"]) is not None,
            "bad_stationary_scenario")
    require(token(plan["output"]) and token(plan["power"]) and plan["window_mode"] in {"exclusive_fullscreen", "borderless"},
            "bad_plan_display")
    record(plan["digests"], DIGESTS, "bad_plan_digests")
    require(all(digest(v) for v in plan["digests"].values()), "bad_plan_digests")


def evidence(launch, plan, *, complete):
    """Compare supplied identities, isolation and change claims, not live files."""
    record(launch["environment"], ENV, "bad_environment_fields")
    env = launch["environment"]
    require(env["ARC_BENCH"] == env["ARC_BENCH_F1"] == "1" and env["ARC_BENCH_SCENARIO"] == "/run/bench-scenario"
            and env["ARC_BENCH_X11_ESCAPE"] is None and env["SDL_EVENT_LOGGING"] in (None, "0")
            and all(env[k] in (None, "0", "1") for k in ("ARC_HD_STATIC", "ARC_HD_ACTOR")), "bad_environment")
    require(env["ARC_HD_AMBIENT"] in ((None, "0") if launch["mode"] == "OFF" else ("1",)), "wrong_mode")
    for name in ("engine_sha", "admission_sha256", "environment_sha256_without_ambient_and_stats", "display_sha256", "output", "power", "window_mode"):
        require(launch[name] == plan[name], "identity_mismatch:" + name)
    require(launch["before"] == launch["after"] == plan["digests"], "digest_mismatch")
    require(launch["s5_before"] == launch["s5_after"] == plan["s5_sha256"], "s5_digest_mismatch")
    record(launch["guards"], ("isolated", "stationary", "focus", "display_unchanged", "no_other_input", "no_census", "copy_verified"), "bad_guards")
    require(all(type(v) is bool for v in launch["guards"].values())
            and all(launch["guards"][k] for k in ("isolated", "no_census", "copy_verified"))
            and (not complete or all(launch["guards"].values())), "guard_not_verified")
    require(token(launch["object"]) and unsigned(launch["group_count"]) and launch["group_count"] > 0,
            "bad_object_or_groups")


def native_refresh(scenario, plan):
    if "identity" in scenario:
        i = scenario["identity"]
        require(i["build_sha"] == plan["engine_sha"] and i["scenario_sha256"] == hashlib.sha256(plan["scenario"].encode()).hexdigest()
                and i["driver"] == "x11" and i["window"] == [3440, 1440]
                and type(i["mode"]) is list and len(i["mode"]) == 3 and i["mode"][:2] == [3440, 1440]
                and type(i["mode"][2]) in (int, float) and math.isfinite(i["mode"][2]) and i["mode"][2] > 0, "native_identity_mismatch")
        return i["mode"][2]
    return None


def check_native(scenario, sequence, plan, *, mode, complete, successful, expected_refresh):
    refresh = native_refresh(scenario, plan)
    require(expected_refresh is None or refresh is None or refresh == expected_refresh, "native_refresh_changed")
    if not complete:
        if "confirmed_load" in sequence:
            require(sequence[:-1] == list(ORDER[:len(sequence)-1]), "incomplete_native_early_steps")
        return
    require(sequence[:7] == list(ORDER[:7]), "incomplete_native_boundaries")
    if successful:
        require(sequence == list(ORDER), "incomplete_native_success_steps")
    else:
        # Complete no-HD failure can happen directly after hold_end; a later
        # disturbed exit may have a longer prefix, but never a gap.
        require(sequence[:-1] == list(ORDER[:len(sequence)-1]), "incomplete_native_failure_steps")
    generation = scenario["step_end:load"]["generation"]
    if mode == "ON":
        require(generation != scenario["step_start:load"]["generation"], "menu_generation_used")
    previous = None
    for key in sequence[3:]:
        if key.startswith("step_"):
            j = scenario[key]
            require(j["generation"] == generation and j["logical"] == [1720, 720] and j["origin"] == [242860, -3487680]
                    and j["zoom"] == 2 and type(j["scrolling"]) is int and j["scrolling"] == 0, "native_view_changed")
            if mode == "ON":
                # scenario_world_ok uses the native generation counters, not
                # the separate F1 snapshot counters. Every emitted gameplay
                # boundary on a successful ON (and the prefix of a failed ON)
                # has passed this check. Do not equate the two counter sets.
                require(j["shown"] > 0 and j["memory"] == 0
                        and j["requested"] == j["shown"] + sum(j[k] for k in FALLBACKS), "native_on_world_invalid")
                require(previous is None or all(j[k] >= previous[k] for k in ("requested", "shown", *FALLBACKS)),
                        "native_on_counter_regressed")
                previous = j
    if mode == "ON" and successful:
        before, after = scenario["step_start:still"], scenario["step_end:still"]
        require(all(after[k] > before[k] for k in ("requested", "shown")), "native_on_no_hold_growth")


def classify_launch(launch, plan, attempt, expected_refresh=None):
    mode, code = launch["mode"], launch["exit_code"]
    require(mode in ("OFF", "ON") and type(code) is int, "bad_launch_mode_or_exit_code")
    if code in (86, 87):
        return result("A", "FAIL", "palette_guard", "code", exit_code=code)
    try:
        snaps, sc, seq = wire(launch["stdout"])
        term = sc.get("exit")
        if not term or code not in (0, 1):
            return retry("C", "INVALID", "truncated_no_exit" if not term else "abnormal_process_exit", attempt)
        reason = term["reason"]
        success = code == 0 and term["outcome"] == "scenario_exit" and reason == "end"
        require(success or (code == 1 and term["outcome"] == "invalid" and reason != "end"), "exit_code_or_outcome_conflict")
        complete = "hold_end" in snaps
        if code == 1 and reason in ENTRY and "confirmed_load" not in snaps:
            return retry("B", "NOT_ADMITTED", reason, attempt, action="fix_then_retry_same_mode", repeat="setup_defect")
        if not complete and reason in DISTURBANCE:
            return retry("D", "INVALID", reason, attempt, action="fix_then_retry_same_mode", repeat="setup_defect")
        if complete and code != 0 and reason != "no_hd_present_in_step":
            return retry("D", "INVALID", "disturbed_complete_hold:" + reason, attempt, action="fix_then_retry_same_mode", repeat="setup_defect")
        require(term["keyboard"] == term["mouse_buttons"] == 0, "unexpected_input")
        evidence(launch, plan, complete=complete)
        d = snapshot_deltas(snaps)
        check_native(sc, seq, plan, mode=mode, complete=complete, successful=success, expected_refresh=expected_refresh)
        try:
            rows = ambient(launch["stderr"], launch["stderr_retained"], launch["environment"]["ARC_HD_AMBIENT_STATS"])
            ambient_problem = None
        except (Invalid, ValueError, UnicodeError, RecursionError, OverflowError, TypeError) as exc:
            rows, ambient_problem = [], str(exc)
        if code == 1 and reason in EARLY and not complete:
            require("confirmed_load" in snaps, "early_without_confirmed_load")
            require((reason == "invalid_gameplay_generation_zoom_or_hd" and "step_end:load" not in sc)
                    or (reason == "gameplay_generation_zoom_or_hd_changed" and "step_end:load" in sc),
                    "contradictory_early_boundary")
            if ambient_problem:
                return retry("T1", "INCONCLUSIVE", ambient_problem, attempt)
            requested = [r for r in rows if r["requested"]]
            reasons = {r["reason"] for r in requested}
            if 9 in reasons:
                return result("T2", "FAIL", "memory", "code")
            if mode == "ON" and reason == "gameplay_generation_zoom_or_hd_changed" and 1 not in reasons:
                return retry("E", "INVALID", "contradictory_changed_without_hd", attempt)
            if not requested:
                return retry("T5", "INCONCLUSIVE", "no_requested_present", attempt)
            if 1 not in reasons:
                require(reasons <= {2, 3, 4, 5, 8}, "early_reason_conflict")
                row = "T3" if reasons & {3, 4, 5, 8} else "T4"
                if mode == "OFF":
                    return retry(row, "INVALID", "off_scene_or_setup", attempt, action="fix_then_retry_same_mode", repeat="setup_defect")
                if row == "T3":
                    return result(row, "FAIL", "hd_not_admitted_with_tint", "code", reasons=sorted(reasons))
                return retry(row, "INCONCLUSIVE", "hd_not_ready", attempt)
            return retry("T6", "INVALID" if mode == "OFF" else "INCONCLUSIVE", "scene_or_setup", attempt,
                         repeat="setup_defect", action="fix_then_retry_same_mode" if mode == "OFF" else "retry_same_mode")
        if code == 1 and reason == "f1_hold_coverage_invalid" and not complete:
            require("hold_start" in snaps, "coverage_failure_without_hold_start")
            return retry("F", "INVALID", reason, attempt)
        if not complete:
            return retry("C", "INVALID", "missing_complete_hold", attempt)
        assert d is not None
        # Complete-hold snapshot evidence is authoritative. A broken supporting
        # log cannot erase rows 4–6, but cannot support O7/row7/8 either.
        def finish(row, status, why, action, **extra):
            return result(row, status, why, action, counters=d, ambient_problem=ambient_problem, **extra)
        # The stream spans pregame, so do not equate its totals with the
        # hold interval. It must cover the cumulative post-load counters known
        # at hold_end; the same eligible draw branches increment diagnostic
        # and F1 palette/sample/tint. Present totals may include non-TIG menu
        # presents, so only bound the hold presents (not cumulative presents).
        end = snaps["hold_end"]
        if ambient_problem is None and not (len(rows) >= d["presents"] and sum(r["requested"] for r in rows) >= end["requested"]
                and sum(r["hd"] for r in rows) >= end["shown"]
                and all(sum(r["reason"] == n for r in rows) >= end[k] for n, k in REASONS.items())
                and sum(r["rejected"]["palette"] for r in rows) >= end["palette"]
                and all(sum(r[k] for r in rows) >= end[k] for k in ("sampled", "tinted"))):
            ambient_problem = "ambient_snapshot_conflict"
        def support():
            require(ambient_problem is None, "ambient_capture_unusable:" + str(ambient_problem))
        if d["presents"] > d["requested"]:
            return retry("O1" if mode == "OFF" else "ON_SETUP", "INVALID", "unrequested_present", attempt,
                         action="fix_then_retry_same_mode" if mode == "OFF" else "retry_pair", repeat="setup_defect")
        if mode == "OFF":
            if d["memory"]:
                return finish("O2", "INVALID", "memory_in_off", "stop_setup")
            if any(d[k] for k in ("rejected", "output", "texture", "pack")) or (d["incomplete"] and attempt == 2):
                return finish("O4", "INVALID", "off_fallback", "stop_setup")
            if d["incomplete"]:
                return retry("O3", "INVALID", "off_incomplete", attempt, action="settle_then_retry_same_mode")
            if not success:
                return finish("G", "INVALID", "off_nonzero_complete", "stop_setup")
            require(d["tinted"] == 0, "off_tinted_counter")
            if not d["palette"]:
                return finish("O5", "SCENE_NOT_APPLICABLE", "off_no_palette_refusal", "architect")
            support()
            if d["sampled"] and launch["group_count"] == 1:
                return finish("O6", "RE_PICK", "off_identity_sample_one_group", "repick")
            return finish("O7", "OFF_SUITABLE", "off_scene_suitable", "owner_off_look")
        if d["memory"]:
            return finish("4", "FAIL", "memory", "code")
        if d["shown"] != d["requested"]:
            return finish("5", "FAIL", "non_hd_present", "code")
        if d["palette"]:
            return finish("6", "FAIL", "palette_refusal_with_tint", "code")
        if not success:
            return finish("G", "FAIL", "complete_no_hd_present_in_step", "code")
        if not d["sampled"]:
            # The pair driver supplies the owner's affirmative OFF visibility.
            return finish("7", "FAIL", "visible_off_object_not_sampled", "code")
        support()
        if not d["tinted"]:
            return finish("7", "RE_PICK", "zero_tinted_samples", "repick")
        return finish("8", "PASS", "automated_pass", "owner_on_look")
    except (Invalid, ValueError, UnicodeError, RecursionError, OverflowError, TypeError) as exc:
        return retry("INVALID_EVIDENCE", "INVALID", str(exc), attempt, action="fix_then_retry_same_mode")


LAUNCH_FIELDS = ("mode", "exit_code", "stdout", "stderr", "stderr_retained", "environment", "engine_sha", "admission_sha256",
                 "environment_sha256_without_ambient_and_stats", "display_sha256", "output", "power", "window_mode", "before", "after",
                 "s5_before", "s5_after", "guards", "object", "group_count", "owner_view")


def classify(data):
    """A chronological sequence; no ON/retry/re-pick without its predecessor.

    Each launch contains its unedited stdout/own stderr, not invented terminal
    snapshots. An OFF owner response is required before ON; an ON response is
    separate from automated PASS. Same-scene re-pick changes only object alias;
    pack group count, refresh and retry budgets stay pinned. No execution here.
    """
    history = []
    try:
        record(data, ("schema", "plan", "launches"), "bad_envelope")
        require(type(data["schema"]) is int and data["schema"] == 1, "bad_schema")
        plan = data["plan"]
        check_plan(plan)
        launches = data["launches"]
        require(type(launches) is list and len(launches) <= 8, "bad_launch_count")
        expected, object_identity, previous_env = "OFF", None, None
        pack_group_count = None
        counts = {"OFF": 0, "ON": 0}  # per-object launches
        retried = {"OFF": False, "ON": False}  # global retry budget, survives re-pick
        expected_refresh = None
        repicked, repick_from = False, None
        verdict = result("ENTRY", "AWAITING_OFF", "classifier_only", "off_entry_record")
        for launch in launches:
            record(launch, LAUNCH_FIELDS, "bad_launch_fields")
            mode = launch["mode"]
            require(mode == expected and mode in counts, "launch_not_permitted_by_previous_result")
            require(launch["owner_view"] in (("visible", "not_visible", None) if mode == "OFF" else ("visible_tinted", "not_accepted", None)),
                    "bad_owner_view")
            identity = (launch["object"], launch["group_count"])
            if pack_group_count is None:
                pack_group_count = launch["group_count"]
            else:
                require(launch["group_count"] == pack_group_count, "pack_group_count_changed")
            if object_identity is None:
                require(repick_from is None or identity[0] != repick_from, "repick_same_object")
                object_identity = identity
            else:
                require(identity == object_identity, "object_changed_without_repick")
            if counts[mode]:
                require(not retried[mode] and counts[mode] == 1, "retry_limit")
                retried[mode] = True
            counts[mode] += 1
            # Mode and diagnostic capture are the only admitted differences;
            # the other environment digest excludes ambient mode/capture,
            # which are checked explicitly instead.
            env = launch["environment"]
            require(type(env) is dict, "bad_environment")
            normalized = {k: v for k, v in env.items() if k != "ARC_HD_AMBIENT"}
            if previous_env is not None:
                # Explicit capture correction allowed after T1; all other
                # common flags remain fixed. Full environment hash is pinned.
                require({k:v for k,v in normalized.items() if k != "ARC_HD_AMBIENT_STATS"} ==
                        {k:v for k,v in previous_env.items() if k != "ARC_HD_AMBIENT_STATS"}, "pair_environment_changed")
            previous_env = normalized
            # Keep the first valid native identity even if that attempt later
            # ends early. A repaired/re-picked run must still use that refresh.
            try:
                _, scenario, _ = wire(launch["stdout"])
                observed_refresh = native_refresh(scenario, plan)
            except (Invalid, ValueError, UnicodeError, RecursionError, OverflowError, TypeError):
                observed_refresh = None
            verdict = classify_launch(launch, plan, counts[mode], expected_refresh)
            if observed_refresh is not None:
                verdict["observed_refresh_hz"] = observed_refresh
                if expected_refresh is None:
                    expected_refresh = observed_refresh
            verdict["mode"] = mode
            verdict["attempt"] = counts[mode]
            if verdict["result"] == "OFF_SUITABLE":
                if launch["owner_view"] == "visible":
                    verdict["next"] = "on_entry_record"
                elif launch["owner_view"] == "not_visible":
                    verdict.update(result="RE_PICK", reason="owner_off_not_visible", next="repick")
            if verdict["result"] == "PASS":
                verdict["owner_acceptance"] = ("accepted" if launch["owner_view"] == "visible_tinted" else
                                               "not_accepted" if launch["owner_view"] == "not_accepted" else "pending")
                verdict["next"] = {"accepted": "ingest_and_cleanup", "not_accepted": "owner_review",
                                   "pending": "owner_on_look"}[verdict["owner_acceptance"]]
            next_action = verdict["next"]
            expected = None
            if next_action in {"retry_same_mode", "fix_then_retry_same_mode", "settle_then_retry_same_mode"}:
                if retried[mode]:
                    verdict.update(next="architect", repeat="retry_limit")
                else:
                    expected = mode
            elif next_action in {"on_entry_record", "retry_pair"}:
                expected = "ON" if next_action == "on_entry_record" else "OFF"
                # A pair repeat spends an additional launch of BOTH modes.
                needed = ("OFF", "ON") if next_action == "retry_pair" else (expected,)
                if any(counts[m] and retried[m] for m in needed):
                    verdict.update(next="architect", repeat="retry_limit")
                    expected = None
            elif next_action == "repick":
                if repicked:
                    verdict.update(result="INCONCLUSIVE", next="architect", repeat="repick_limit")
                else:
                    repicked, repick_from, object_identity = True, identity[0], None
                    counts = {"OFF": 0, "ON": 0}
                    expected = "OFF"
            history.append(verdict.copy())
        return dict(verdict, history=history, repick_used=repicked, retry_used=retried, scope="offline_supplied_evidence_not_admission",
                    **{k: plan[k] for k in ("engine_sha", "classifier_sha", "admission_sha256")})
    except (Invalid, ValueError, UnicodeError, RecursionError, OverflowError, TypeError) as exc:
        return dict(result("INVALID_EVIDENCE", "INVALID", str(exc), "architect"), history=history,
                    prior_definitive_failure=any(v["result"] == "FAIL" for v in history),
                    scope="offline_supplied_evidence_not_admission")


def main(argv):
    try:
        require(len(argv) == 1, "usage: f1_classifier.py EVIDENCE.json")
        with Path(argv[0]).open("rb") as f:
            raw = f.read(MAX_INPUT + 1)
        require(len(raw) <= MAX_INPUT, "evidence_too_large")
        out = classify(parse_json(raw.decode("utf-8")))
        out["evidence_sha256"] = hashlib.sha256(raw).hexdigest()
    except (OSError, Invalid, ValueError, UnicodeError, RecursionError, OverflowError, TypeError) as exc:
        out = dict(result("INVALID_EVIDENCE", "INVALID", str(exc), "architect"), scope="offline_supplied_evidence_not_admission")
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return {"PASS": 0, "FAIL": 1}.get(out["result"], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
