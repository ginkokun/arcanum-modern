"""Unwired, test-only MRV-796 collector. Semantic records are not a native wire schema."""
from dataclasses import dataclass
from enum import Enum, auto

from s5_movement_admission import FinalizedProbe, MovementAdmission, ProbeReservation, _hex
from s5_movement_wire import WalkObservation, parse_walk_observed
from s5_stationary import NATIVE_DEADLINE_MS, Blocked, Cleanup, Terminal


_WALK_DEADLINE_MS = 60_000
_NS_PER_MS = 1_000_000
_NATIVE_DEADLINE_NS = NATIVE_DEADLINE_MS * _NS_PER_MS
_UINT64_MAX = (1 << 64) - 1


class Step(Enum):
    LOAD = auto()
    STILL = auto()
    SURVEY = auto()
    ORDER = auto()
    PROGRESS = auto()
    ARRIVAL = auto()
    STOP = auto()
    END = auto()


class Stop(Enum):
    DIALOG = auto()
    READY_TERM = auto()
    WALK_TIMEOUT = auto()
    WRONG_ARRIVAL = auto()
    REFUSED_ORDER = auto()
    SURVEY_GUARD = auto()
    INVALID = auto()


@dataclass(frozen=True)
class Event:
    step: Step
    # Floor elapsed ns since native scenario_begin, including load/bootstrap.
    elapsed_ms: int
    data: object = None


@dataclass(frozen=True)
class Survey:
    # Produced only by a future adapter that has checked the whole survey,
    # including windows, purity, camera, candidates and selection. Not JSON.
    verified: bool
    previews: int
    target: tuple | None
    refusal: str | None = None


@dataclass(frozen=True)
class Arrival:
    tile: tuple
    offsets: tuple
    active_goal: bool


@dataclass(frozen=True)
class NativeEnd:
    completed: bool
    reason_end: bool
    keyboard_events: int
    mouse_events: int
    save_invoked: bool


@dataclass(frozen=True)
class ScenarioClock:
    """Trusted native monotonic samples, not log receipt time or process shutdown."""
    scenario_begin_ns: int
    script_end_ns: int


@dataclass(frozen=True)
class OwnedClosure:
    """Independent process/transport closure, never synthesized by a wire parser."""
    reservation: ProbeReservation
    verified_report_sha256: str
    isolated: bool
    complete_stream: bool
    ready_terms_verified: bool
    terminal: Terminal
    cleanup: Cleanup
    scenario_clock: ScenarioClock | None = None


@dataclass(frozen=True)
class Collected:
    outcome: str
    reason: str | Stop | None
    observation: WalkObservation | None = None
    final: FinalizedProbe | None = None


class Invalid(ValueError):
    pass


def _check(ok):
    if not ok:
        raise Invalid()


def _int(value, minimum=0):
    return type(value) is int and value >= minimum


def _tile(value):
    return type(value) is tuple and len(value) == 2 and all(type(part) is int for part in value)


def _closed(closure, reservation):
    if (type(closure) is not OwnedClosure or type(closure.reservation) is not ProbeReservation
            or closure.reservation != reservation
            or not _hex(closure.verified_report_sha256, 64)
            or closure.isolated is not True or closure.complete_stream is not True):
        return False
    terminal, cleanup = closure.terminal, closure.cleanup
    return (type(terminal) is Terminal and _int(terminal.exit_code)
            and terminal.signal is None and terminal.timed_out is False
            and terminal.teardown_observed is True and terminal.trailing_protocol_error is False
            and type(cleanup) is Cleanup and cleanup.backup is None
            and all(value is True for value in (cleanup.copy_same, cleanup.source_same, cleanup.live_same,
                                                cleanup.tree_removed, cleanup.owned_process_removed)))


def _within_native_clock(clock, typed_end_ms):
    if (type(clock) is not ScenarioClock or not _int(clock.scenario_begin_ns, 1)
            or clock.scenario_begin_ns > _UINT64_MAX - _NATIVE_DEADLINE_NS
            or not _int(clock.script_end_ns, clock.scenario_begin_ns)):
        return False
    # Native bench_scenario.inc rejects now >= deadline. The script's deadline
    # is distinct from the host process/teardown budget.
    elapsed_ns = clock.script_end_ns - clock.scenario_begin_ns
    return elapsed_ns < _NATIVE_DEADLINE_NS and elapsed_ns // _NS_PER_MS == typed_end_ms


def _native_end(value):
    return (type(value) is NativeEnd and type(value.completed) is bool and type(value.reason_end) is bool
            and _int(value.keyboard_events) and _int(value.mouse_events)
            and value.keyboard_events == value.mouse_events == 0 and value.save_invoked is False)


def collect(admission, reservation, records, closure):
    """Consume one sealed transcript with independent closed-process evidence, not a live input loop.

    Only walk_observed has an agreed raw format. All other events below are
    local test doubles for the future native adapter, not new accepted strings.
    There is no ordering, save, cleanup or fixture operation in the collector.
    """
    observation = None
    try:
        _check(type(admission) is MovementAdmission and type(records) is tuple)
        admission._verify_probe(reservation)
        phase, last, phase_start = "load", -1, 0
        target, tile, order_ms, refusal, stop, end = None, None, None, None, None, None

        for record in records:
            _check(phase != "closed")
            if type(record) is bytes:
                # A complete observation cannot precede the end of the walk.
                _check(order_ms is not None and phase in ("settle", "end", "stopped")
                       and observation is None)
                observation = parse_walk_observed(record)
                continue

            _check(type(record) is Event and type(record.step) is Step and _int(record.elapsed_ms)
                   and last <= record.elapsed_ms < NATIVE_DEADLINE_MS)
            last, step, data = record.elapsed_ms, record.step, record.data
            if step is Step.LOAD and phase == "load":
                _check(_tile(data))
                phase, phase_start, tile = "before_survey", last, data
            elif step is Step.STILL and phase in ("before_survey", "settle"):
                _check(type(data) is int and data == 3 and last - phase_start >= 3000)
                phase = "survey" if phase == "before_survey" else "end"
            elif step is Step.SURVEY and phase == "survey":
                _check(type(data) is Survey and data.verified is True and _int(data.previews) and data.previews <= 512)
                if data.refusal is None:
                    _check(_tile(data.target) and data.target != tile and data.previews > 0)
                    target, phase = data.target, "order"
                else:
                    _check(type(data.refusal) is str and data.target is None and data.refusal in (
                        "route_survey_no_candidate", "route_survey_hero_concealed"))
                    _check(data.refusal != "route_survey_hero_concealed" or data.previews == 0)
                    refusal, phase, phase_start = data.refusal, "settle", last
            elif step is Step.ORDER and phase == "order":
                _check(type(data) is tuple and len(data) == 2 and _tile(data[0]) and data[0] == target
                       and type(data[1]) is bool)
                if data[1]:
                    phase, order_ms = "walk", last
                else:
                    phase, stop = "stopped", Stop.REFUSED_ORDER
            elif step is Step.PROGRESS and phase == "walk":
                # The native tick can observe progress before evaluating an
                # elapsed timeout. Only timely arrival can grant outcome A.
                _check(_tile(data) and data != tile)
                tile = data
            elif step is Step.ARRIVAL and phase == "walk":
                _check(type(data) is Arrival and _tile(data.tile) and _tile(data.offsets)
                       and type(data.active_goal) is bool)
                # The native walk times out at equality; rounded event timestamps
                # alone cannot prove arrival below an apparent 60s boundary.
                if last - order_ms >= _WALK_DEADLINE_MS:
                    phase, stop = "stopped", Stop.WALK_TIMEOUT
                elif data.tile != target or tile != target or data.offsets != (0, 0) or data.active_goal:
                    phase, stop = "stopped", Stop.WRONG_ARRIVAL
                else:
                    phase, phase_start = "settle", last
            elif step is Step.STOP:
                _check(type(data) is Stop and phase not in ("load", "stopped"))
                _check(data is not Stop.REFUSED_ORDER
                       and (data is not Stop.SURVEY_GUARD or phase == "survey")
                       and (data not in (Stop.DIALOG, Stop.WALK_TIMEOUT, Stop.WRONG_ARRIVAL) or phase == "walk"))
                if data is Stop.WALK_TIMEOUT:
                    _check(last - order_ms >= _WALK_DEADLINE_MS)
                stop, phase = data, "stopped"
            elif step is Step.END and phase in ("end", "stopped"):
                _check(_native_end(data))
                _check(data.completed == data.reason_end == (phase == "end"))
                end, phase = data, "closed"
            else:
                raise Invalid()

        _check(phase == "closed" and _closed(closure, reservation))
        if stop is not None:
            code = ("B" if stop is Stop.DIALOG else "D" if stop is Stop.READY_TERM else
                    "E" if stop in (Stop.WALK_TIMEOUT, Stop.WRONG_ARRIVAL, Stop.REFUSED_ORDER) else "F")
            return Collected(code, stop, observation)
        _check(closure.terminal.exit_code == 0 and closure.ready_terms_verified is True
               and _within_native_clock(closure.scenario_clock, last))
        if refusal is not None:
            return Collected("C", refusal)
        _check(order_ms is not None)
        final = FinalizedProbe(reservation, "A", closure.verified_report_sha256, True, True,
                               closure.terminal, closure.cleanup, end.keyboard_events,
                               end.mouse_events, end.save_invoked, observation, scenario_elapsed_ms=last)
        return Collected("A", None, observation, final)
    except (Invalid, Blocked):
        return Collected("F", Stop.INVALID, observation)
