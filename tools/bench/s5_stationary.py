"""Stationary S5 diagnostic state machine. No launcher, input or device transports."""
from dataclasses import dataclass
from enum import IntEnum
import re
from typing import Protocol

PHASE_LIMIT_MS = 60_000
SLICE_LIMIT_MS = 30_000
# Existing native deadline measured from scenario init, NOT a new hold phase.
NATIVE_DEADLINE_MS = 120_000
M4_NORMALIZED_WORLDUPDATES = "5205228b48d617f57b3f75664c097e103582a9795982c82b059c39e171a4fcdd"


class Term(IntEnum):
    DIALOG = 1
    INTERFACE_MODE = 2
    COMBAT = 3
    TURN_BASED = 4
    TUTORIAL = 5
    AUTOSAVE = 6
    COMPANION = 7
    MENU = 8
    WORLD_MAP = 9
    TELEPORT = 10
    RESET_LOAD_SAVE = 11
    FOLLOW_CAMERA = 12
    COMBAT_INPUT = 13
    WORLD_UPDATES = 14
    FOCUS = 15
    TILE = 16
    ORIGIN = 17
    ACTIVE_GOAL = 18
    WRONG_SEED = 19
    WORLD_CHANGED = 20
    INPUT_OR_CLOSE = 21
    WINDOW_MODE = 22
    ACTOR_UNAVAILABLE = 23
    WRONG_MAP = 24
    WRONG_OWNER = 25


class Event(IntEnum):
    READY = 1
    HELD = 2
    TEARDOWN = 3
    VIOLATION = 4


class Result(IntEnum):
    PASS = 0
    PREFLIGHT = 1
    PROTOCOL = 2
    UNSAFE = 3
    TIMEOUT = 4
    SIGNAL = 5
    EXIT = 6
    COPY_CHANGED = 7
    SOURCE_CHANGED = 8
    CLEANUP = 9
    LIVE_SAVE_CHANGED = 10
    DRIVER_ERROR = 11


def valid_fidget_summary(count, first):
    return (type(count) is int and 0 <= count <= 2**32 - 1
            and (first is None if count == 0 else
                 type(first) is int and 0 <= first < NATIVE_DEADLINE_MS))


@dataclass(frozen=True)
class Notice:
    event: Event
    elapsed_ms: int
    term: Term | None = None
    tile: tuple[int, int] | None = None
    origin: tuple[int, int] | None = None
    goal_type: int | None = None
    fidget: bool | None = None


@dataclass(frozen=True)
class Terminal:
    exit_code: int | None
    signal: int | None = None
    timed_out: bool = False
    teardown_observed: bool | None = None
    trailing_protocol_error: bool = False
    fidget_onsets: int | None = None
    first_fidget_elapsed_ms: int | None = None


@dataclass(frozen=True)
class BackupProof:
    pinned_copied: int
    generated_files: int
    active_packages: int
    matched_overlay_members: int
    recorded_operations: int
    normalized: str

    def valid(self):
        return (all(type(v) is int and v >= 0 for v in (
                    self.pinned_copied, self.generated_files, self.active_packages,
                    self.matched_overlay_members, self.recorded_operations))
                and self.pinned_copied == 4 and self.generated_files > 0 and self.active_packages > 0
                and type(self.normalized) is str and re.fullmatch(r"[a-f0-9]{64}", self.normalized) is not None)


@dataclass(frozen=True)
class Cleanup:
    copy_same: bool
    source_same: bool
    live_same: bool
    tree_removed: bool
    owned_process_removed: bool
    backup: BackupProof | None = None


class Blocked(RuntimeError):
    """Fixed numeric safe diagnostic only."""
    def __init__(self, result: Result):
        self.result = result


class ControlBackend(Protocol):
    def preflight(self) -> None:
        """Hold existing exclusive lock; check exact merge/tree/ancestry/package, disk,
        asset manifests, original settings, idle device and one new private directory."""
    def claim(self) -> None:
        """Reserve this approval once under the same lock, durably; never reset."""
    def launch_stationary(self, slices_ms: tuple[int, ...]) -> None:
        """Use fixed native load/guarded hold/normal exit only; never inject input."""
    def notices(self):
        """Yield strict structured native notices in order, until terminal/deadline."""
    def abort_owned(self) -> None:
        """On an unsafe or unverified transition, stop only this owned process if active."""
    def terminal(self) -> Terminal:
        """Return owned process exit, actual fatal signal and deadline independently."""
    def cleanup(self) -> Cleanup:
        """Stop only owned process if needed; verify manifests, remove only owned copy,
        verify removal and release the lock. Never rearm; also safe after partial launch."""
    def release(self) -> None:
        """Release only this backend's preflight lock; safe before any run is reserved."""


def hold_slices(prior_elapsed_ms: int | None) -> tuple[int, ...]:
    """Unknown elapsed uses the existing 60 s cap; no shortening or widening."""
    n = PHASE_LIMIT_MS if prior_elapsed_ms is None else prior_elapsed_ms
    if type(n) is not int or not 1 <= n <= PHASE_LIMIT_MS:
        raise Blocked(Result.PREFLIGHT)
    n = ((n + 999) // 1_000) * 1_000
    return (n,) if n <= SLICE_LIMIT_MS else (SLICE_LIMIT_MS, n - SLICE_LIMIT_MS)


def native_plan(prior_elapsed_ms: int | None) -> bytes:
    return ("load\n" + "".join(f"still {n // 1000}\n" for n in hold_slices(prior_elapsed_ms))
            + "end\n").encode("ascii")


def _coords(p):
    return type(p) is tuple and len(p) == 2 and all(type(x) is int for x in p)


def run(backend: ControlBackend, prior_elapsed_ms: int | None) -> dict:
    """One bounded attempt; report first stop without hiding exit or cleanup facts."""
    r = dict(result=int(Result.PREFLIGHT), first_stop=None, first_term=None,
             goal_type=None, fidget=None, stop_elapsed_ms=None, reserved=False,
             fidget_onsets=None, first_fidget_elapsed_ms=None,
             requested_ms=None, elapsed_ms=None, teardown=False, native_teardown_observed=None,
             exit_code=None, signal=None, trailing_protocol_error=False,
             timed_out=False, copy_same=None, copy_outcome=None, copy_backup=None,
             source_same=None, live_same=None,
             copy_removed=None, owned_process_removed=None)
    def failed(code, term=None):
        if r["first_stop"] is None:
            r["first_stop"] = int(code)
            r["first_term"] = int(term) if term is not None else None
        r["result"] = int(code)

    ready = held = False
    last = -1
    attempted = False
    try:
        slices = hold_slices(prior_elapsed_ms)
        requested = sum(slices)
        r["requested_ms"] = requested
        backend.preflight()
        backend.claim()
        r["reserved"] = True
        attempted = True
        backend.launch_stationary(slices)
        r["result"] = int(Result.PASS)
        for notice in backend.notices():
            if (not isinstance(notice, Notice) or type(notice.event) is not Event
                    or type(notice.elapsed_ms) is not int or not 0 <= notice.elapsed_ms < NATIVE_DEADLINE_MS
                    or notice.elapsed_ms < last or r["teardown"]):
                failed(Result.PROTOCOL)
                break
            last = notice.elapsed_ms
            if notice.event == Event.VIOLATION:
                if type(notice.term) is not Term:
                    failed(Result.PROTOCOL)
                elif notice.term is Term.ACTIVE_GOAL:
                    if (not ready or held or type(notice.goal_type) is not int
                            or not -1 <= notice.goal_type <= 2**31 - 1 or type(notice.fidget) is not bool):
                        failed(Result.PROTOCOL)
                    else:
                        r.update(goal_type=notice.goal_type, fidget=notice.fidget, stop_elapsed_ms=last)
                        failed(Result.UNSAFE, notice.term)
                elif notice.goal_type is not None or notice.fidget is not None:
                    failed(Result.PROTOCOL)
                else:
                    failed(Result.UNSAFE, notice.term)
                break
            if notice.term is not None or notice.goal_type is not None or notice.fidget is not None:
                failed(Result.PROTOCOL)
                break
            if not _coords(notice.tile) or not _coords(notice.origin):
                failed(Result.PROTOCOL)
                break
            if notice.event == Event.READY and not ready and last == 0:
                ready = True
                tile, origin = notice.tile, notice.origin
                continue
            if not ready:
                failed(Result.PROTOCOL)
                break
            if notice.tile != tile or notice.origin != origin:
                failed(Result.UNSAFE, Term.TILE if notice.tile != tile else Term.ORIGIN)
                break
            if notice.event == Event.HELD and not held and last >= requested:
                held = True
                r["elapsed_ms"] = last
            elif notice.event == Event.TEARDOWN and held:
                r["teardown"] = True
            else:
                failed(Result.PROTOCOL)
                break
    except Blocked as e:
        failed(e.result)
    except TimeoutError:
        failed(Result.TIMEOUT)
    except (Exception, KeyboardInterrupt):
        failed(Result.DRIVER_ERROR)
    finally:
        if not attempted and getattr(backend, "reserved", False) is True:
            r["reserved"] = attempted = True
        if attempted:
            if r["first_stop"] is not None:
                try:
                    backend.abort_owned()
                except (Exception, KeyboardInterrupt):
                    failed(Result.CLEANUP)
            try:
                state = backend.terminal()
                if (not isinstance(state, Terminal) or type(state.timed_out) is not bool
                        or type(state.trailing_protocol_error) is not bool
                        or state.teardown_observed is not None and type(state.teardown_observed) is not bool
                        or state.exit_code is not None and type(state.exit_code) is not int
                        or state.signal is not None and (type(state.signal) is not int or state.signal <= 0)
                        or (state.fidget_onsets is not None or state.first_fidget_elapsed_ms is not None)
                        and not valid_fidget_summary(state.fidget_onsets, state.first_fidget_elapsed_ms)):
                    raise Blocked(Result.PROTOCOL)
                r.update(exit_code=state.exit_code, signal=state.signal, timed_out=state.timed_out,
                         native_teardown_observed=state.teardown_observed,
                         trailing_protocol_error=state.trailing_protocol_error, fidget_onsets=state.fidget_onsets,
                         first_fidget_elapsed_ms=state.first_fidget_elapsed_ms)
                if state.trailing_protocol_error and r["first_stop"] is None:
                    failed(Result.PROTOCOL)
                if state.signal is not None:
                    failed(Result.SIGNAL)
                elif state.timed_out:
                    failed(Result.TIMEOUT)
                elif state.exit_code != 0 and (state.exit_code is not None or r["first_stop"] is None):
                    failed(Result.EXIT)
                elif not r["teardown"] and r["first_stop"] is None:
                    failed(Result.PROTOCOL)
            except Blocked as e:
                failed(e.result)
            except (Exception, KeyboardInterrupt):
                failed(Result.DRIVER_ERROR)
            try:
                c = backend.cleanup()
                if (type(c) is not Cleanup or any(type(v) is not bool for v in (
                        c.copy_same, c.source_same, c.live_same, c.tree_removed, c.owned_process_removed))
                        or c.backup is not None and (type(c.backup) is not BackupProof
                        or not c.backup.valid() or c.copy_same)):
                    raise Blocked(Result.CLEANUP)
                outcome = ("unchanged" if c.copy_same else
                           "verified_worldupdates_backup" if c.backup is not None else "changed")
                if c.backup is not None:
                    r["copy_backup"] = dict(vars(c.backup),
                                             matches_m4=c.backup.normalized == M4_NORMALIZED_WORLDUPDATES)
                r.update(copy_same=c.copy_same, copy_outcome=outcome, source_same=c.source_same,
                         live_same=c.live_same, copy_removed=c.tree_removed,
                         owned_process_removed=c.owned_process_removed)
                acceptable_copy = c.copy_same or c.backup is not None
                # Intentionally quarantining an unverified copy is not a removal failure.
                cleaned = c.owned_process_removed and (c.tree_removed or not acceptable_copy)
                for ok, code in ((acceptable_copy, Result.COPY_CHANGED), (c.source_same, Result.SOURCE_CHANGED),
                                 (c.live_same, Result.LIVE_SAVE_CHANGED), (cleaned, Result.CLEANUP)):
                    if not ok:
                        failed(code)
            except (Exception, KeyboardInterrupt):
                failed(Result.CLEANUP)
        else:
            try:
                backend.release()
            except (Exception, KeyboardInterrupt):
                failed(Result.CLEANUP)
    return r
