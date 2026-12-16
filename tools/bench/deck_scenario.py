"""Translate the approved JSON plan and validate the native S5 receipt stream."""

from dataclasses import dataclass
import hashlib
import json
import re

from deck_guard import APPROVED_FIXTURE
from deck_world_log import FIELDS, mismatches, reconcile

PREFIX = b"ARC_SCENARIO "
WINDOW = (3440, 1440)
LOGICAL = (1720, 720)
REFERENCE = (244272, -3487068)
PREPARATION = frozenset(("observe", "align", "settle"))
# Native bench_scenario_align.inc and its wrapper in bench_scenario.inc.
ALIGNMENT_STOPS = frozenset(("align_camera_drift", "align_distance_limit", "align_edge_blocked",
                             "align_invalid_origin", "align_no_exact_route", "align_no_progress", "align_overshoot",
                             "align_route_allocation_failed", "align_scroll_unavailable", "align_time_limit",
                             "align_wrong_reference", "align_wrong_step"))
MAX_LOG = 64 * 1024 * 1024
MAX_LINE = 16 * 1024
NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def object_pairs(pairs):
    value = {}
    for key, field in pairs:
        require(key not in value, "duplicate JSON key")
        value[key] = field
    return value


def decode(raw):
    data = json.loads(raw, object_pairs_hook=object_pairs,
                      parse_constant=lambda _: require(False, "non-finite JSON value"))
    require(type(data) is dict, "expected a JSON object")
    return data


def keys(obj, named):
    require(type(obj) is dict and obj.keys() == set(named), "unexpected receipt or plan fields")


def bounded(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def size(coords, lo, hi):
    return type(coords) is list and len(coords) == 2 and all(bounded(x, lo, hi) for x in coords)


@dataclass(frozen=True)
class Step:
    name: str
    op: str
    argument: int | tuple | None = None


@dataclass(frozen=True)
class Plan:
    start: tuple
    steps: tuple
    content: bytes
    alignment_evidence: bool = False

    @property
    def digest(self):
        return hashlib.sha256(self.content).hexdigest()


def plan(raw):
    require(len(raw) <= 16 * 1024, "action plan too large")
    spec = decode(raw)
    keys(spec, ("version", "fixture_manifest_sha256", "start_origin", "settle_s", "actions"))
    require(type(spec["version"]) is int and spec["version"] == 1, "unsupported action plan")
    require(spec["fixture_manifest_sha256"] == APPROVED_FIXTURE, "unapproved save fixture")
    require(size(spec["start_origin"], -2**31, 2**31 - 1)
            and tuple(spec["start_origin"]) == REFERENCE, "invalid calibrated reference")
    require(bounded(spec["settle_s"], 10, 10), "invalid settled scene duration")
    actions = spec["actions"]
    require(type(actions) is list and len(actions) == 4, "invalid scenario action count")
    steps = [Step("load", "load"), Step("observe", "still", 3),
             Step("align", "align", REFERENCE), Step("settle", "still", 10)]
    seen = set(PREPARATION) | {"load", "end"}
    for action in actions:
        require(type(action) is dict, "invalid action")
        name, op = action.get("name"), action.get("op")
        require(isinstance(name, str) and NAME.fullmatch(name) and name not in seen, "invalid or repeated action name")
        seen.add(name)
        if op == "still":
            keys(action, ("name", "op", "seconds"))
            require(bounded(action["seconds"], 1, 30), "invalid still duration")
            steps.append(Step(name, op, action["seconds"]))
        else:
            keys(action, ("name", "op", "to"))
            require(op == "pan" and size(action["to"], -200, 200), "invalid bounded pan")
            steps.append(Step(name, op, tuple(action["to"])))
    require(any(step.op == "still" for step in steps[4:]), "plan needs a still action after settling")
    require(sum(s.argument for s in steps if s.op == "still") <= 60, "too much still time")
    steps.append(Step("end", "end"))
    lines = []
    for step in steps:
        if step.op in ("align", "pan"):
            lines.append(f"{step.op} {step.argument[0]} {step.argument[1]}")
        elif step.op == "still":
            lines.append(f"still {step.argument}")
        else:
            lines.append(step.op)
    return Plan(tuple(spec["start_origin"]), tuple(steps), ("\n".join(lines) + "\n").encode("ascii"))


def alignment_plan():
    x, y = REFERENCE
    steps = (Step("load", "load"), Step("observe", "still", 3),
             Step("align", "align", REFERENCE), Step("end", "end"))
    return Plan(REFERENCE, steps, f"load\nstill 3\nalign {x} {y}\nend\n".encode("ascii"),
                alignment_evidence=True)


class Receipt:
    """Validate each record while it arrives. Retain only bounded typed fields."""

    def __init__(self, scenario, sha, record):
        self.plan, self.sha, self.record = scenario, sha, record
        self.index, self.before, self.previous = 0, None, None
        self.menu, self.generation, self.identity, self.ended = None, None, None, False
        self.tail = b""
        self.total = 0

    def feed(self, chunk):
        self.total += len(chunk)
        require(self.total <= MAX_LOG, "engine log exceeded size limit")
        *lines, self.tail = (self.tail + chunk).split(b"\n")
        require(len(self.tail) <= MAX_LINE, "unterminated engine log line is too large")
        for line in lines:
            if line.startswith(PREFIX):
                require(len(line) <= MAX_LINE, "oversize scenario receipt")
                self.event(decode(line[len(PREFIX):]))

    def event(self, row):
        require(not self.ended, "receipt after terminal scenario exit")
        kind = row.get("event")
        if kind == "identity":
            self.read_identity(row)
        elif kind in ("step_start", "step_end"):
            self.boundary(row)
        elif kind == "exit":
            self.read_exit(row)
        else:
            raise ValueError("unknown scenario record")

    def read_identity(self, row):
        keys(row, ("event", "build_sha", "scenario_sha256", "driver", "mode", "window"))
        require(self.identity is None, "duplicate scenario identity")
        require(row["build_sha"] == self.sha and row["scenario_sha256"] == self.plan.digest,
                "build SHA or scenario digest mismatch")
        mode = row["mode"]
        require(row["driver"] == "x11" and size(row["window"], 1, 16384) and tuple(row["window"]) == WINDOW
                and type(mode) is list and len(mode) == 3 and size(mode[:2], 1, 16384) and tuple(mode[:2]) == WINDOW
                and type(mode[2]) in (int, float) and 1 <= mode[2] <= 1000, "unexpected device display")
        self.identity = self.record["engine_identity"] = row

    def boundary(self, row):
        keys(row, ("event", "step", "index", "generation", "origin", "zoom", "logical", "scrolling", *FIELDS))
        require(self.identity is not None and self.index < len(self.plan.steps), "unexpected step boundary")
        step = self.plan.steps[self.index]
        start = row["event"] == "step_start"
        require(type(row["index"]) is int and row["index"] == self.index and row["step"] == step.op
                and start == (self.before is None), "wrong or repeated step boundary")
        require(bounded(row["generation"], 0, 2**64 - 1)
                and size(row["origin"], -2**31, 2**31 - 1)
                and size(row["logical"], 1, 16384)
                and type(row["zoom"]) in (int, float) and 0 < row["zoom"] <= 8
                and bounded(row["scrolling"], 0, 1)
                and all(bounded(row[k], 0, 2**64 - 1) for k in FIELDS), "invalid boundary values")
        reconcile(row)
        if self.index == 0 and start:
            self.menu = self.record["menu_generation"] = row["generation"]
        else:
            require(tuple(row["logical"]) == LOGICAL and row["zoom"] == 2
                    and all(abs(a / b / row["zoom"] - 1) <= 0.005
                            for a, b in zip(self.identity["window"], row["logical"], strict=True)),
                    "wrong gameplay zoom or geometry")
            require(row["shown"] > 0 and row["memory"] == 0, "gameplay has no HD present or has memory fallback")
            if self.generation is None:
                require(row["generation"] > self.menu, "gameplay did not start a fresh generation")
                self.generation = self.record["gameplay_generation"] = row["generation"]
            require(row["generation"] == self.generation, "gameplay generation changed")
        if start:
            if self.previous is not None:
                require(row["origin"] == self.previous["origin"]
                        and all(row[k] >= self.previous[k] for k in FIELDS), "camera drift or counters went backwards between steps")
            if step.op in ("still", "align"):
                require(row["scrolling"] == 0, "still or alignment starts scrolling")
            if self.plan.alignment_evidence and step.op == "align":
                self.record["align_start"] = row
            self.before = row
            return
        before = self.before
        stopped = tuple(row["origin"])
        if step.op == "load":
            self.record["load"] = {"start": before, "end": row}
            self.record["loaded_origin"] = row["origin"]
        else:
            if step.op == "align":
                require(stopped == self.plan.start and row["scrolling"] == 0, "alignment did not reach the calibrated reference")
                require(all(abs(a - b) <= 2048 for a, b in zip(before["origin"], stopped, strict=True)),
                        "alignment exceeded camera displacement limit")
                self.record["aligned_origin"] = row["origin"]
            elif step.op == "pan":
                expected = tuple(a + b for a, b in zip(self.plan.start, step.argument, strict=True))
                require(stopped == expected and row["scrolling"] == 0, "pan target or stopped state did not match")
            else:
                require(row["origin"] == before["origin"] and row["scrolling"] == 0, "camera or scroll state changed")
            delta = reconcile({k: row[k] - before[k] for k in FIELDS})
            require(min(delta.values()) >= 0, "scenario counters went backwards")
            if step.op == "end":
                require(delta["requested"] == 0, "unexpected present inside scenario end")
            else:
                if step.op != "align":
                    require(delta["requested"] > 0 and delta["shown"] > 0 and delta["memory"] == 0,
                            "step has no HD present or a memory fallback")
                if step.name in PREPARATION:
                    self.record.setdefault("preparation", {})[step.name] = {"start": before, "end": row}
                else:
                    self.record["steps"].append({"name": step.name, "op": step.op,
                                                 "origin": row["origin"], "zoom": row["zoom"],
                                                 "logical": row["logical"], "world": delta})
        self.before = None
        self.previous = row
        self.index += 1

    def read_exit(self, row):
        validate_exit(row)
        aligning = self.before is not None and self.before["step"] == "align"
        if "align_mismatch" in row:
            require(aligning, "alignment mismatch outside active alignment")
        self.ended = True
        clean_input = row["keyboard"] == 0 and row["mouse_buttons"] == 0
        if self.plan.alignment_evidence and not clean_input and "align_mismatch" in row:
            row = {k: v for k, v in row.items() if k != "align_mismatch"}
            self.record["align_mismatch_provenance"] = "not_retained_nonzero_input"
        self.record["engine_exit"] = row
        self.record["engine_exit_observed"] = "before_driver_stop"
        if self.plan.alignment_evidence:
            require(clean_input, "unexpected input in alignment diagnostic")
            if row["outcome"] == "invalid" and row["reason"].startswith("align_"):
                require(aligning, "alignment stop outside active alignment")
                require(row["reason"] in ALIGNMENT_STOPS, "unknown native alignment stop reason")
                require(row["reason"] != "align_wrong_step" or "align_mismatch" in row,
                        "alignment mismatch evidence missing")
                self.record["alignment_stop"] = row["reason"]
                return
        require(row["outcome"] == "scenario_exit" and row["reason"] == "end", "engine stopped: " + row["reason"])
        require(clean_input and self.index == len(self.plan.steps)
                and self.before is None, "unexpected input or incomplete scenario at exit")

    def finish(self, exit_code):
        require(not (self.tail.startswith(PREFIX) or self.tail and PREFIX.startswith(self.tail)), "partial final receipt")
        if self.plan.alignment_evidence and "alignment_stop" in self.record:
            require(exit_code == 1 and self.ended, "no verified alignment stop exit")
        else:
            require(exit_code == 0 and self.ended and self.index == len(self.plan.steps),
                    "no verified clean scenario exit")


def validate_exit(row):
    base = ("event", "outcome", "reason", "keyboard", "mouse_buttons", "player_quit")
    keys(row, (*base, "align_mismatch") if "align_mismatch" in row else base)
    require(row["event"] == "exit" and row["outcome"] in ("scenario_exit", "invalid")
            and bounded(row["keyboard"], 0, 2**64 - 1) and bounded(row["mouse_buttons"], 0, 2**64 - 1)
            and row["player_quit"] is False and type(row["reason"]) is str
            and len(row["reason"]) <= 64 and re.fullmatch(r"[a-z_]+", row["reason"]),
            "invalid scenario exit record")

    if "align_mismatch" in row:
        require(row["outcome"] == "invalid" and row["reason"] == "align_wrong_step",
                "unexpected alignment mismatch payload")
        mismatch = row["align_mismatch"]
        keys(mismatch, ("route_step", "direction", "native_branch", "predicted", "observed", "requested",
                        "effective_distance", "horizontal_limit", "vertical_limit"))
        branch = mismatch["native_branch"]
        require(bounded(mismatch["route_step"], 1, 2049**2) and bounded(mismatch["direction"], 0, 7)
                and isinstance(branch, str) and branch in ("none", "unlimited", "inside_perception", "toward_anchor",
                                                           "perception_boundary", "perception_blocked")
                and bounded(mismatch["effective_distance"], 0, 2**31 - 1)
                and all(type(mismatch[k]) is bool for k in ("horizontal_limit", "vertical_limit"))
                and all(size(mismatch[k], -2048, 2048) and mismatch[k] != [0, 0] for k in ("predicted", "observed"))
                and mismatch["predicted"] != mismatch["observed"],
                "invalid alignment mismatch values")
        require(mismatch["requested"] is None if branch in ("none", "perception_blocked")
                else size(mismatch["requested"], -2048, 2048) and mismatch["requested"] != [0, 0],
                "invalid native scroll request")


def compare(first, second):
    result = mismatches(first["steps"], second["steps"])
    if first["loaded_origin"] != second["loaded_origin"]:
        result.append({"action": "*", "field": "loaded_origin"})
    if first.get("copy_tree", {}).get("normalized") != second.get("copy_tree", {}).get("normalized"):
        result.append({"action": "*", "field": "copy_tree"})
    for field in ("driver", "mode", "window"):
        if first["engine_identity"][field] != second["engine_identity"][field]:
            result.append({"action": "*", "field": field})
    return result
