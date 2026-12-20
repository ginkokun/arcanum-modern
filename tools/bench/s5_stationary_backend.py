"""Owned stationary transport lifecycle. This module has no physical launch entry point."""
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import time

from s5_stationary import BackupProof, Blocked, Cleanup, Event, Notice, Result, Term, Terminal, native_plan
from s5_stationary_wire import NativeProtocol, pairs

FATAL = re.compile(rb"ARC_CRASH signal=0x([0-9a-f]{8,16}) fault=0x[0-9a-f]{8,16} "
                   rb"ip=0x[0-9a-f]{8,16} sp=0x[0-9a-f]{8,16} fp=0x[0-9a-f]{8,16}")
FOREIGN_PREFIXES = (b"ARC_ROUTE_PROBE ", b"ARC_SCENARIO ", b"ARC_FIXTURE ")


class Observation:
    def __init__(self, protocol, *, max_log, max_line):
        self.protocol = protocol
        self.max_log, self.max_line = max_log, max_line
        self.tail = b""
        self.pending = deque()
        self.total = 0
        self.signal = None
        self.fatal_invalid = False
        self.teardown_seen = False

    def feed(self, chunk):
        self.total += len(chunk)
        if self.total > self.max_log:
            raise Blocked(Result.PROTOCOL)
        *lines, self.tail = (self.tail + chunk).split(b"\n")
        if len(self.tail) > self.max_line:
            raise Blocked(Result.PROTOCOL)
        # Examine crash breadcrumbs in the entire bounded chunk before yielding
        # a first stop. The caller deliberately stops consuming events on a
        # violation; a same-chunk fatal/teardown still remains an observed fact.
        for line in lines:
            if len(line) > self.max_line:
                continue
            if line.startswith(b"ARC_CRASH "):
                match = FATAL.fullmatch(line)
                if match and self.signal is None and 1 <= int(match[1], 16) <= 64:
                    self.signal = int(match[1], 16)
                else:
                    self.fatal_invalid = True
            if line.startswith(b"ARC_ROUTE_CONTROL "):
                try:
                    row = json.loads(line[len(b"ARC_ROUTE_CONTROL "):], object_pairs_hook=pairs)
                except (ValueError, Blocked):
                    continue
                if (type(row) is dict and set(row) == {"event","reason","completed"}
                        and row["event"] == "teardown" and type(row["completed"]) is bool
                        and isinstance(row["reason"], str) and row["reason"]):
                    self.teardown_seen = True
        self.pending.extend(lines)
        while self.pending:
            line = self.pending.popleft()
            if len(line) > self.max_line or line.startswith(FOREIGN_PREFIXES):
                raise Blocked(Result.PROTOCOL)
            if line.startswith(b"ARC_CRASH "):
                if self.fatal_invalid:
                    raise Blocked(Result.PROTOCOL)
                continue
            if line.startswith(b"ARC_ROUTE_CONTROL "):
                try:
                    record = self.protocol.accept(line.decode("ascii"))
                except UnicodeDecodeError:
                    raise Blocked(Result.PROTOCOL) from None
                if record is not None:
                    yield record

    def finish(self):
        if self.tail.startswith((b"ARC_ROUTE_CONTROL ", b"ARC_CRASH ", *FOREIGN_PREFIXES)):
            raise Blocked(Result.PROTOCOL)


@dataclass(frozen=True)
class Snapshot:
    source: object
    copy: object
    live: object


class OwnedStationary:
    """Services must enforce real provenance, owner, idle and actual mount proof.

    Dependency injection permits authored lifecycle proof without executing
    Podman, game code, device tools or writing player paths. The actual command
    must not construct this backend without a validated local service provider.
    """
    def __init__(self, services, prior_elapsed_ms, *, deadline, clock=time.monotonic):
        self.io, self.prior, self.deadline, self.clock = services, prior_elapsed_ms, deadline, clock
        self.plan = native_plan(prior_elapsed_ms)
        self.stack = ExitStack()
        self.process = None
        self.owned_gone = False
        self.timed_out = False
        self.status = None
        self.observation = None
        self.baseline = None
        self.post = None
        self.abort_requested = False
        self.native_teardown_observed = False
        self.trailing_protocol_error = False
        self.preparation_started = False
        self.expected_position = None
        self.reserved = False

    def _time(self):
        if self.clock() >= self.deadline:
            self.timed_out = True
            raise TimeoutError

    def preflight(self):
        self._time()
        self.stack.enter_context(self.io.locked())
        self.preparation_started = True
        verified = self.io.verify_locked(self.plan)
        self.baseline = self.io.manifests()
        if (type(self.baseline) is not Snapshot or self.baseline.source != self.baseline.copy
                or self.baseline.source is None or self.baseline.live is None):
            raise Blocked(Result.PREFLIGHT)
        self.observation = Observation(NativeProtocol(verified.sha, self.prior, verified.mode),
                                       max_log=self.io.max_log, max_line=self.io.max_line)
        if hasattr(verified, "tile") and hasattr(verified, "origin"):
            self.expected_position = (verified.tile, verified.origin)
        self.io.prepare_owned(self.plan, self.deadline)

    def claim(self):
        self._time()
        self.io.reverify_locked(self.plan)
        try:
            self.io.claim(sha256(self.plan).hexdigest())
            self.reserved = True
        except BaseException:
            self.reserved = self.io.reserved
            raise

    def launch_stationary(self, slices_ms):
        if self.plan != ("load\n"+"".join(f"still {n//1000}\n" for n in slices_ms)+"end\n").encode("ascii"):
            raise Blocked(Result.PROTOCOL)
        self._time()
        # Last byte and settings verification before the one launch.
        self.io.reverify_locked(self.plan)
        try:
            self.process = self.io.start_verified_owned(self.plan, self.deadline)
        except BaseException:
            self.process = getattr(self.io, "attached_child", None)
            raise

    def notices(self):
        try:
            for chunk in self.io.wait_chunks(self.process, self.deadline):
                self._time()
                for notice in self.observation.feed(chunk):
                    if (self.expected_position is not None and notice.event is Event.READY
                            and (notice.tile, notice.origin) != self.expected_position):
                        yield Notice(Event.VIOLATION, notice.elapsed_ms,
                                     Term.TILE if notice.tile != self.expected_position[0] else Term.ORIGIN)
                        return
                    yield notice
            self.observation.finish()
        except TimeoutError:
            self.timed_out = True
            raise

    def abort_owned(self):
        if not self.owned_gone:
            self.abort_requested = True
            self.io.stop_owned(self.process)
            self.owned_gone = True

    def terminal(self):
        try:
            if self.process is not None:
                self.status, timed_out = self.io.terminal(self.process, self.deadline)
                self.timed_out = self.timed_out or timed_out
                if self.abort_requested:
                    # Preserve a crash receipt that was present in the owned log
                    # even if a previous violation caused polling to stop early.
                    def consume(chunk):
                        try:
                            for _ in self.observation.feed(chunk):
                                pass
                        except Blocked:
                            self.trailing_protocol_error = True

                    consume(b"")
                    try:
                        for chunk in self.io.remaining_chunks(self.process):
                            consume(chunk)
                    except (Blocked, OSError):
                        # A bounded source (or file reading) failure must not
                        # erase process status and already captured log facts.
                        self.trailing_protocol_error = True
                    try:
                        self.observation.finish()
                    except Blocked:
                        self.trailing_protocol_error = True
        finally:
            self.native_teardown_observed = bool(self.observation and self.observation.teardown_seen)
        return Terminal(self.status, self.observation.signal if self.observation else None,
                        self.timed_out, self.native_teardown_observed, self.trailing_protocol_error)

    def cleanup(self):
        try:
            if not self.owned_gone:
                self.io.stop_owned(self.process)
                self.owned_gone = True
            self.post = self.io.post_manifests()
            if type(self.post) is not Snapshot or self.baseline is None:
                raise Blocked(Result.CLEANUP)
            valid_copy = self.post.copy == self.baseline.copy
            valid_source = self.post.source == self.baseline.source
            valid_live = self.post.live == self.baseline.live
            backup = None
            if not valid_copy and valid_source and valid_live:
                try:
                    proof = self.io.classify_owned_copy(self.post)
                    if type(proof) is BackupProof and proof.valid():
                        backup = proof
                except (Exception, KeyboardInterrupt):
                    # An unverifiable copy remains local. Never substitute a
                    # positive result or remove it after a classification failure.
                    pass
                latest = self.io.post_manifests()
                if type(latest) is not Snapshot:
                    raise Blocked(Result.CLEANUP)
                valid_source = latest.source == self.baseline.source
                valid_live = latest.live == self.baseline.live
                if latest != self.post:
                    backup = None
            removed = False
            if valid_copy or backup is not None:
                try:
                    removed = self.io.remove_owned_copy()
                except (Exception, KeyboardInterrupt):
                    pass
            return Cleanup(valid_copy, valid_source, valid_live, removed, self.owned_gone, backup)
        finally:
            self.release()

    def release(self):
        try:
            if self.preparation_started and not self.reserved:
                self.io.discard_preparation()
        finally:
            self.stack.close()
