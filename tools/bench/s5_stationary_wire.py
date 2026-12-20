"""Strict adapter for authored ARC_ROUTE_CONTROL JSON records. Never starts a process."""
import json
import math
import re
from dataclasses import dataclass
from hashlib import sha256

from s5_stationary import Blocked, Event, NATIVE_DEADLINE_MS, Notice, Result, Term, native_plan, valid_fidget_summary

PREFIX = "ARC_ROUTE_CONTROL "
REASONS = {
    "route_probe_" + name: term for name, term in (
        ("dialog", Term.DIALOG), ("interface_mode", Term.INTERFACE_MODE),
        ("combat", Term.COMBAT), ("turn_based", Term.TURN_BASED),
        ("tutorial", Term.TUTORIAL), ("autosave", Term.AUTOSAVE),
        ("autosave_requested", Term.AUTOSAVE), ("companion", Term.COMPANION),
        ("menu", Term.MENU), ("world_map", Term.WORLD_MAP), ("teleport", Term.TELEPORT),
        ("reset", Term.RESET_LOAD_SAVE), ("load", Term.RESET_LOAD_SAVE), ("save", Term.RESET_LOAD_SAVE),
        ("follow_camera", Term.FOLLOW_CAMERA), ("combat_input", Term.COMBAT_INPUT),
        ("world_updates", Term.WORLD_UPDATES), ("scrolling", Term.ORIGIN),
        ("actor_unavailable", Term.ACTOR_UNAVAILABLE), ("wrong_map", Term.WRONG_MAP),
        ("wrong_owner", Term.WRONG_OWNER),
    )
}
REASONS.update(own_window_lost_focus=Term.FOCUS, route_control_tile_changed=Term.TILE,
               route_control_origin_changed=Term.ORIGIN, route_control_active_goal=Term.ACTIVE_GOAL,
               route_control_wrong_seed=Term.WRONG_SEED, route_control_world_changed=Term.WORLD_CHANGED,
               unexpected_input_or_close=Term.INPUT_OR_CLOSE, window_mode_changed=Term.WINDOW_MODE,
               invalid_gameplay_generation_zoom_or_hd=Term.WORLD_CHANGED,
               gameplay_generation_zoom_or_hd_changed=Term.WORLD_CHANGED)
def require(value):
    if not value:
        raise Blocked(Result.PROTOCOL)

def coords(value):
    require(type(value) is list and len(value) == 2 and all(type(v) is int for v in value))
    return tuple(value)

def pairs(values):
    out = {}
    for k, v in values:
        require(k not in out)
        out[k] = v
    return out


def valid_teardown(row):
    return (type(row) is dict and set(row) == {
                "event", "reason", "completed", "fidget_onsets", "first_fidget_elapsed_ms"}
            and row["event"] == "teardown" and type(row["completed"]) is bool
            and type(row["reason"]) is str and bool(row["reason"])
            and valid_fidget_summary(row["fidget_onsets"], row["first_fidget_elapsed_ms"]))


@dataclass(frozen=True)
class ActiveGoal:
    goal_type: int
    fidget: bool
    elapsed_ms: int


class NativeProtocol:
    """Track records in order; expose lifecycle and fatal/process separately.

    Keep an observed teardown even if no valid terminal record follows it. A native
    failure is fixed numeric data to the final report; never forward raw log text.
    """
    def __init__(self, build_sha, prior_elapsed_ms, expected_mode):
        require(type(build_sha) is str and re.fullmatch(r"[a-f0-9]{40}", build_sha))
        require(type(expected_mode) is tuple and len(expected_mode) == 3 and
                expected_mode[:2] == (3440, 1440) and type(expected_mode[2]) in (int, float)
                and math.isfinite(expected_mode[2]) and expected_mode[2] > 0)
        self.sha = build_sha
        self.mode = list(expected_mode)
        self.scenario_sha = sha256(native_plan(prior_elapsed_ms)).hexdigest()
        self.identity = self.loaded = self.held = self.teardown = self.exit = False
        self.last = None
        self.dialog = False
        self.active_goal = None
        self.fidget_summary = (None, None)

    def _violation(self, term):
        elapsed_ms = self.last.elapsed_ms if self.last else 0
        if term is Term.ACTIVE_GOAL:
            require(self.active_goal is not None)
            return Notice(Event.VIOLATION, self.active_goal.elapsed_ms, term=term,
                          goal_type=self.active_goal.goal_type, fidget=self.active_goal.fidget)
        return Notice(Event.VIOLATION, elapsed_ms, term=term)

    def accept(self, line):
        if not line.startswith(PREFIX):
            return None
        require(not self.exit and len(line) <= 4096)
        try:
            d = json.loads(line[len(PREFIX):], object_pairs_hook=pairs)
        except (ValueError, TypeError):
            raise Blocked(Result.PROTOCOL) from None
        require(type(d) is dict)
        event = d.get("event")
        if event == "identity":
            require(not self.identity and d == {"event": event, "build_sha": self.sha,
                    "scenario_sha256": self.scenario_sha, "driver": "x11",
                    "mode": self.mode, "window": self.mode[:2]})
            require(all(type(x) is int for x in d["window"]) and
                    all(type(x) is int for x in d["mode"][:2]) and type(d["mode"][2]) in (int, float))
            self.identity = True
            return None
        require(self.identity)
        if event in ("load", "hold_end"):
            require(set(d) == {"event", "tile", "origin", "elapsed_ms"}
                    and not self.teardown and self.active_goal is None)
            require(type(d["elapsed_ms"]) is int and (not self.loaded if event == "load" else
                    self.loaded and not self.held))
            kind = Event.READY if event == "load" else Event.HELD
            self.loaded = True
            self.held = event == "hold_end"
            self.last = Notice(kind, d["elapsed_ms"], tile=coords(d["tile"]), origin=coords(d["origin"]))
            return self.last
        if event == "active_goal":
            require(self.loaded and not self.held and not self.teardown and self.active_goal is None
                    and set(d) == {"event", "goal_type", "fidget", "elapsed_ms"}
                    and type(d["goal_type"]) is int and -1 <= d["goal_type"] <= 2**31 - 1
                    and type(d["fidget"]) is bool and type(d["elapsed_ms"]) is int
                    and 0 <= self.last.elapsed_ms <= d["elapsed_ms"] < NATIVE_DEADLINE_MS)
            self.active_goal = ActiveGoal(d["goal_type"], d["fidget"], d["elapsed_ms"])
            return None
        if event == "dialog_started":
            require(not self.dialog and (not self.teardown or self.clean_teardown)
                    and set(d) == {"event", "script", "pc_tile", "npc_tile", "elapsed_ms"}
                    and type(d["script"]) is int and type(d["elapsed_ms"]) is int)
            coords(d["pc_tile"])
            coords(d["npc_tile"])
            self.dialog = True
            return Notice(Event.VIOLATION, d["elapsed_ms"], term=Term.DIALOG)
        if event == "teardown":
            require(not self.teardown and valid_teardown(d))
            count, first = d["fidget_onsets"], d["first_fidget_elapsed_ms"]
            require(not count or self.loaded)
            if first is not None:
                if self.held:
                    require(first <= self.last.elapsed_ms)
                if self.active_goal is not None:
                    require(first <= self.active_goal.elapsed_ms)
            self.fidget_summary = count, first
            self.teardown = True
            self.clean_teardown = d["completed"] and d["reason"] == "end"
            if not self.clean_teardown:
                term = REASONS.get(d["reason"])
                if term is not None:
                    return self._violation(term)
                raise Blocked(Result.TIMEOUT if d["reason"] == "time_limit" else Result.UNSAFE)
            require(self.held)
            return None
        if event == "exit":
            require(self.teardown and set(d) == {
                    "event", "outcome", "reason", "keyboard", "mouse_buttons", "save_invoked"}
                    and type(d["reason"]) is str and d["reason"]
                    and all(type(d[k]) is int and d[k] >= 0 for k in ("keyboard", "mouse_buttons"))
                    and d["save_invoked"] is False)
            if d["outcome"] == "invalid":
                require(d["reason"] != "end")
                self.exit = True
                term = REASONS.get(d["reason"])
                if term is not None:
                    return self._violation(term)
                raise Blocked(Result.TIMEOUT if d["reason"] == "time_limit" else Result.UNSAFE)
            require(self.clean_teardown and not self.dialog and d["outcome"] == "route_control_idle"
                    and d["reason"] == "end" and d["keyboard"] == d["mouse_buttons"] == 0)
            self.exit = True
            return Notice(Event.TEARDOWN, self.last.elapsed_ms, tile=self.last.tile, origin=self.last.origin)
        raise Blocked(Result.PROTOCOL)
