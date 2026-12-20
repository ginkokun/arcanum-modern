"""Unwired one-shot MRV-796 §12 admission seam, exercised only by synthetic tests.

The future provider must supply the already-open canonical state directory
under the existing heavy lock and plan pins obtained from reviewed admission,
not from any receipt being verified. No process, CLI, result writer or reset.
"""
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from threading import RLock

from s5_movement_wire import WalkObservation
from s5_stationary import NATIVE_DEADLINE_MS, Blocked, Cleanup, Result, Terminal
from s5_stationary_boundary import CONTROL_RECEIPT, claim_identity

M13 = "515ef022a34db4a329e48c50a86be0fe0bbd22ed"
PROBE_RECEIPT = ".s5-movement-probe-receipt"
FIXTURE_RECEIPT = ".s5-movement-fixture-receipt"


def _require(ok):
    if not ok:
        raise Blocked(Result.PREFLIGHT)


def _hex(value, length):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{%d}" % length, value) is not None


def _directory(state):
    try:
        st = os.fstat(state)
        _require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o022 == 0)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None
    return st.st_dev, st.st_ino, st.st_uid, st.st_mode


@dataclass(frozen=True)
class ProbeReservation:
    directory: tuple
    control: tuple
    probe: tuple
    receipt_sha256: str


@dataclass(frozen=True)
class FinalizedProbe:
    """Internal handoff from a future verified terminal/result collector; never decoded from wire.

    A collector must bind its completed evidence to this reservation and verify
    §5's survey, chosen tile, arrival, progress, ready terms and clock independently.
    A raw observation cannot declare a result A or attest to a clean teardown.
    """
    reservation: ProbeReservation
    outcome: str
    verified_report_sha256: str
    route_and_survey_verified: bool
    native_clean_end: bool
    terminal: Terminal
    cleanup: Cleanup
    keyboard_events: int
    mouse_events: int
    save_invoked: bool
    observation: WalkObservation | None
    scenario_elapsed_ms: int | None = None


def fixture_admissible(final):
    """Future, test-only policy. An absent, partial or non-clean final can never admit a fixture."""
    if (type(final) is not FinalizedProbe or type(final.reservation) is not ProbeReservation
            or type(final.outcome) is not str or final.outcome != "A"
            or not _hex(final.verified_report_sha256, 64)
            or final.route_and_survey_verified is not True or final.native_clean_end is not True
            or not all(type(count) is int and count == 0 for count in (final.keyboard_events, final.mouse_events))
            or final.save_invoked is not False
            or type(final.scenario_elapsed_ms) is not int
            or not 0 <= final.scenario_elapsed_ms < NATIVE_DEADLINE_MS):
        return False
    terminal, cleanup = final.terminal, final.cleanup
    return (type(terminal) is Terminal and type(terminal.exit_code) is int and terminal.exit_code == 0
            and terminal.signal is None and terminal.timed_out is False
            and terminal.teardown_observed is True and terminal.trailing_protocol_error is False
            and type(cleanup) is Cleanup and cleanup.backup is None
            and all(value is True for value in (cleanup.copy_same, cleanup.source_same, cleanup.live_same,
                                                cleanup.tree_removed, cleanup.owned_process_removed))
            and type(final.observation) is WalkObservation and final.observation.fixture_safe())


class MovementAdmission:
    """Borrow one state fd; names never depend on the plan or candidate revision."""

    def __init__(self, state, *, m13_plan_sha256, probe_build_sha, probe_plan_sha256):
        _require(type(state) is int and state >= 0)
        _require(_hex(m13_plan_sha256, 64) and _hex(probe_build_sha, 40) and _hex(probe_plan_sha256, 64))
        self._state = state
        self._lifetime = RLock()
        self.directory = _directory(state)
        self._control = f"{M13} {m13_plan_sha256}\n".encode("ascii")
        control_digest = sha256(self._control).hexdigest()
        self._probe = f"probe-v1 {probe_build_sha} {probe_plan_sha256} {control_digest}\n".encode("ascii")

    def _invalidate(self):
        # Never close the borrowed descriptor ourselves; the lock owner does so.
        # Wait for any in-flight use to finish before that owner releases it.
        with self._lifetime:
            self._state = None

    @contextmanager
    def _live_state(self):
        with self._lifetime:
            state = self._state
            _require(state is not None and _directory(state) == self.directory)
            yield state

    def _read(self, name, content, expected=None):
        with self._live_state() as state:
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=state)
                try:
                    st = os.fstat(fd)
                    identity = claim_identity(st)
                    _require(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o600
                             and st.st_dev == self.directory[0] and st.st_uid == self.directory[2]
                             and st.st_nlink == 1 and st.st_size == len(content)
                             and (expected is None or identity == expected))
                    with os.fdopen(fd, "rb", closefd=False) as stream:
                        _require(stream.read(len(content) + 1) == content)
                    _require(claim_identity(os.fstat(fd)) == identity)
                    _require(claim_identity(os.stat(name, dir_fd=state, follow_symlinks=False)) == identity)
                finally:
                    os.close(fd)
            except OSError:
                raise Blocked(Result.PREFLIGHT) from None
            return identity

    def _claim(self, name, content):
        with self._live_state() as state:
            fd = None
            try:
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=state)
                # O_EXCL already spent the slot. There is deliberately no removal,
                # even if the write, fsync, identity check or a future launch fails.
                with os.fdopen(fd, "wb", closefd=False) as stream:
                    _require(stream.write(content) == len(content))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.fsync(state)
                return self._read(name, content, claim_identity(os.fstat(fd)))
            except OSError:
                raise Blocked(Result.PREFLIGHT) from None
            finally:
                if fd is not None:
                    os.close(fd)

    def reserve_probe(self):
        # This is the already-spent M13 receipt, never an unspent approval.
        control = self._read(CONTROL_RECEIPT, self._control)
        probe = self._claim(PROBE_RECEIPT, self._probe)
        self._read(CONTROL_RECEIPT, self._control, control)
        return ProbeReservation(self.directory, control, probe, sha256(self._probe).hexdigest())

    def _verify_probe(self, reservation):
        _require(type(reservation) is ProbeReservation and reservation.directory == self.directory
                 and all(type(pin) is tuple and len(pin) == 8 and all(type(value) is int for value in pin)
                         for pin in (reservation.control, reservation.probe))
                 and reservation.receipt_sha256 == sha256(self._probe).hexdigest())
        self._read(CONTROL_RECEIPT, self._control, reservation.control)
        self._read(PROBE_RECEIPT, self._probe, reservation.probe)

    def reserve_fixture(self, reservation, final):
        """Unwired future slot: requires the exact durable probe and its finalized proof."""
        self._verify_probe(reservation)
        _require(fixture_admissible(final) and final.reservation == reservation)
        content = f"fixture-v1 {reservation.receipt_sha256} {final.verified_report_sha256}\n".encode("ascii")
        identity = self._claim(FIXTURE_RECEIPT, content)
        self._verify_probe(reservation)
        return identity
