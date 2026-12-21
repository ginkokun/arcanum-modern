"""Validate authored F1 evidence; this tool does not collect or attest it."""

import hashlib
import json
import re
import sys
from pathlib import Path


FALLBACKS = ("incomplete", "rejected", "output", "texture", "pack", "memory")
DIGESTS = ("package", "fixture", "pack_manifest", "pack_store", "settings_without_f1")
GUARDS = ("window_owned", "focus_continuous", "display_unchanged", "coverage_complete",
          "cleanup_verified")
MAX_BYTES = 65536


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def record(row, fields, label):
    require(type(row) is dict and row.keys() == set(fields), label)


def unsigned(value):
    return type(value) is int and 0 <= value < 2**64


def count_record(row, fields, label):
    record(row, fields, label)
    require(all(unsigned(value) for value in row.values()), label)


def token(value):
    return (type(value) is str
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", value) is not None)


def digest(value, digits):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{%d}" % digits, value) is not None


def geometry(actual, output):
    record(actual, ("output", "window", "logical", "zoom", "origin", "mode", "generation",
                    "menu_generation"), "invalid_geometry_evidence")
    for name in ("window", "logical", "origin"):
        pair = actual[name]
        require(type(pair) is list and len(pair) == 2 and all(type(x) is int for x in pair),
                "invalid_geometry_evidence")
    require(type(actual["zoom"]) is int and type(actual["mode"]) is str
            and unsigned(actual["generation"]) and unsigned(actual["menu_generation"])
            and token(actual["output"]), "invalid_geometry_evidence")
    require(actual["output"] == output and actual["window"] == [3440, 1440]
            and actual["logical"] == [1720, 720] and actual["zoom"] == 2
            and actual["origin"] == [242860, -3487680]
            and actual["mode"] in ("exclusive_fullscreen", "borderless")
            and actual["generation"] > actual["menu_generation"],
            "f1_geometry_mismatch")


def check_launch(row, plan, *, on):
    record(row, ("f1_enabled", "sha", "object", "display_snapshot", "power", "before", "after",
                 "geometry", "guards", "activity", "interval", "stationary", "exit", "copy_diff",
                 "draws", "presents"), "invalid_launch_evidence")
    require(row["f1_enabled"] is on and all(row[x] == plan[x] for x in
            ("sha", "object", "display_snapshot", "power")), "launch_identity_mismatch")
    for endpoint in ("before", "after"):
        record(row[endpoint], DIGESTS, "invalid_digest_evidence")
        require(row[endpoint] == plan["digests"], "digest_mismatch")
    geometry(row["geometry"], plan["output"])
    record(row["guards"], GUARDS, "invalid_guard_evidence")
    require(all(type(row["guards"][key]) is bool for key in GUARDS), "invalid_guard_evidence")
    for key in GUARDS:
        require(row["guards"][key], key + "_not_verified")
    count_record(row["activity"], ("keyboard", "mouse", "controller", "injected", "dialog",
                                   "autosave", "save"), "invalid_activity")
    require(not any(row["activity"].values()), "activity_detected")
    interval = row["interval"]
    record(interval, ("launch", "hold_start", "hold_end", "exit"), "invalid_interval")
    require(all(unsigned(x) for x in interval.values())
            and interval["launch"] <= interval["hold_start"] < interval["hold_end"] <= interval["exit"]
            and interval["hold_end"] - interval["hold_start"] >= plan["hold_ms"], "invalid_interval")
    stationary = row["stationary"]
    record(stationary, ("completed_steps", "movement_events"), "invalid_stationary_evidence")
    require(stationary["completed_steps"] == ["load", "still", "end"]
            and unsigned(stationary["movement_events"]), "invalid_stationary_evidence")
    require(stationary["movement_events"] == 0, "movement_detected")
    record(row["exit"], ("code", "signal", "timeout"), "invalid_exit_evidence")
    exit_info = row["exit"]
    require(type(exit_info["code"]) is int and exit_info["code"] == 0
            and exit_info["signal"] is None and exit_info["timeout"] is False, "abnormal_exit")
    require(row["copy_diff"] in ("unchanged", "verified_worldupdates_backup"), "copy_diff_unapproved")

    draws = row["draws"]
    count_record(draws, ("lookups", "ambient_rejections", "sampled", "tinted_sampled"), "invalid_draws")
    require(draws["ambient_rejections"] + draws["sampled"] <= draws["lookups"]
            and draws["tinted_sampled"] <= draws["sampled"], "contradictory_draws")
    presents = row["presents"]
    record(presents, ("generation", "total", "requested", "shown", "fallbacks", "coverage"),
           "invalid_presents")
    coverage = presents["coverage"]
    count_record(coverage, ("hold_start", "hold_end", "first_serial", "last_serial",
                            "observed", "discontinuities"), "invalid_present_coverage")
    require(coverage["hold_start"] == interval["hold_start"] and coverage["hold_end"] == interval["hold_end"],
            "present_hold_mismatch")
    require(unsigned(presents["generation"]) and presents["generation"] == row["geometry"]["generation"],
            "present_generation_mismatch")
    count_record(presents["fallbacks"], FALLBACKS, "invalid_fallbacks")
    total, requested, shown = (presents[k] for k in ("total", "requested", "shown"))
    require(all(unsigned(n) for n in (total, requested, shown)) and 0 <= shown <= requested <= total
            and total > 0 and requested - shown == sum(presents["fallbacks"].values()),
            "contradictory_presents")
    require(coverage["first_serial"] > 0
            and coverage["last_serial"] - coverage["first_serial"] + 1 == total == coverage["observed"]
            and coverage["discontinuities"] == 0, "present_coverage_partial")
    require(presents["fallbacks"]["memory"] == 0, "gameplay_memory_fallback")
    return draws, presents


def assess(value):
    """Return a result for the supplied evidence, never a device attestation."""
    try:
        record(value, ("schema", "plan", "off", "on"), "invalid_receipt")
        require(value["schema"] == "f1-evidence/1", "unknown_schema")
        plan = value["plan"]
        record(plan, ("sha", "object", "output", "display_snapshot", "power", "hold_ms",
                      "digests"), "invalid_plan")
        require(digest(plan["sha"], 40) and token(plan["object"]) and token(plan["output"])
                and digest(plan["display_snapshot"], 64) and token(plan["power"])
                and unsigned(plan["hold_ms"]) and 0 < plan["hold_ms"] <= 60000,
                "invalid_plan")
        record(plan["digests"], DIGESTS, "invalid_digest_plan")
        require(all(digest(x, 64) for x in plan["digests"].values()), "invalid_digest_plan")

        off, _ = check_launch(value["off"], plan, on=False)
        require(off["sampled"] == 0, "off_sampled")
        if not (off["lookups"] and off["ambient_rejections"]):
            require(value["on"] is None, "on_after_off_not_applicable")
            return "f1_scene_not_applicable", "off_object_not_drawn_or_ambient_rejected"
        require(value["on"] is not None, "missing_on")
        on, presents = check_launch(value["on"], plan, on=True)
        require(value["off"]["interval"]["exit"] <= value["on"]["interval"]["launch"],
                "launch_order_unverified")
        require(value["off"]["geometry"]["mode"] == value["on"]["geometry"]["mode"],
                "cross_launch_display_mode_changed")
        if presents["total"] != presents["shown"]:
            return "FAIL", "on_non_hd_present"
        if not on["sampled"]:
            return "FAIL", "on_object_not_sampled"
        if not on["tinted_sampled"]:
            return "INCONCLUSIVE", "on_object_not_tinted"
        return "PASS", "complete_supplied_evidence"
    except Invalid as exc:
        return "INCONCLUSIVE", str(exc)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_key")
        result[key] = value
    return result


def decode(raw):
    require(len(raw) <= MAX_BYTES, "receipt_too_large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=lambda _: require(False, "non_json_number"))


def main(args):
    if len(args) != 1:
        print("usage: f1_receipt.py SYNTHETIC-EVIDENCE.json", file=sys.stderr)
        return 2
    raw = None
    try:
        with Path(args[0]).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        result, reason = assess(decode(raw))
    except Invalid as exc:
        result, reason = "INCONCLUSIVE", str(exc)
    except (OSError, UnicodeError, ValueError, RecursionError):
        result, reason = "INCONCLUSIVE", "invalid_json_or_unreadable"
    output = {"result": result, "reason": reason, "scope": "supplied_evidence_only"}
    if raw is not None and len(raw) <= MAX_BYTES:
        output["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(output, sort_keys=True))
    return {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 2, "f1_scene_not_applicable": 3}[result]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
