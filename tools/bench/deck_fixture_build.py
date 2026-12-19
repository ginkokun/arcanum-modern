#!/usr/bin/env python3
"""Build a single disposable S5 fixture candidate. This is not S5 or acceptance."""
import argparse
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import stat
import struct
import subprocess as sp
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

import deck_check as deck
import deck_copy_tree as copies
import deck_guard as guard
import deck_scenario as scenario

SLOT = "Slot0096"
NAME = "S5Fixture"
FILES = {".bmp": SLOT + ".bmp", ".tfaf": SLOT + ".tfaf", ".tfai": SLOT + ".tfai",
         ".gsi": SLOT + NAME + ".gsi"}
OLD = guard.APPROVED_FIXTURE
EXPECTED_OLD = "5644c3a1afe4f092f05dd1c4036e839162f360f365ecf0fbf7701d375297b768"
PLAN = b"load\nstill 3\nwalk 90228 84144\nstill 3\nsave\nend\n"
FIRST_ATTEMPT_BUILD = "8f58818d8e8cd42019cf45ae4665760f7def87db"
FIRST_ATTEMPT_PLAN_SHA256 = "1aa9f237b84f3849fa3535a4b24b717b84cf8653df52b317a467a4549e6ba320"
FIRST_ATTEMPT = ".s5-fixture-option-a-attempt-1"
SECOND_ATTEMPT = ".s5-fixture-option-a-attempt-2"
TARGET = [90228, 84144]
SEED = [90226, 84176]
OLD_ORIGIN = [242860, -3487680]
BUDGET = 600
PREFIX = b"ARC_FIXTURE "
EXIT = {"fixture_built": 8, "fixture_stopped": 9, "invalid": 10, "preflight_only": 11}
EVENTS = ("load", "walk_order", "walk_arrived", "save_ready", "save_result")
STOP_PHASES = {
    "fixture_wrong_seed_state": (0,),
    "fixture_start_drift": (1,),
    "fixture_path_not_found": (1,),
    "fixture_order_refused": (1,),
    "fixture_arrival_timeout": (2,),
    "fixture_wrong_arrival": (2,),
    "fixture_arrival_drift": (3, 4),
    "fixture_unsafe_game_state": (0, 1, 2, 3, 4),
}
NEED = guard.need
PATH_STOP = {"fixture_path_not_found", "fixture_order_refused", "fixture_arrival_timeout", "fixture_wrong_arrival"}
TRACE_REASONS = {"not_run", "preview_precheck", "direct_or_blocked", "range", "npc_quota", "allocation",
                 "unreachable", "time_budget", "capacity", "found"}


def check_trace(row):
    scenario.keys(row, ("reason", "unclamped_steps", "expanded", "grid", "elapsed_ms"))
    NEED(type(row["reason"]) is str and row["reason"] in TRACE_REASONS
         and (row["unclamped_steps"] is None or scenario.bounded(row["unclamped_steps"], 1, 200))
         and scenario.bounded(row["expanded"], 0, 1000000)
         and scenario.size(row["grid"], 0, 201) and scenario.bounded(row["elapsed_ms"], 0, 600000),
         "malformed native path trace")


def fixture_build_reviewed_for_launch():
    # Both historical reservations are spent. A later reviewed PR must bind
    # its specific probe decision, selected target, timeout and new ledger.
    return False


def manifest_image(root, deadline):
    """Locally hash the exact read-only install, without reporting local names."""
    fingerprint = hashlib.sha256()
    count = total = 0
    for path in sorted(root.rglob("*")):
        NEED(time.monotonic() < deadline, "install verification deadline exceeded")
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        copies.parts(name)
        count += 1
        NEED(count <= 100_000, "install inventory is too large")
        if stat.S_ISDIR(info.st_mode):
            kind, sha = b"D", b""
        else:
            NEED(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "non-regular or linked install input")
            total += info.st_size
            NEED(total <= 64 * 1024**3, "install is too large to attest")
            kind = b"F"

            def consume(stream):
                digest = hashlib.sha256()
                while data := stream.read(1024 * 1024):
                    NEED(time.monotonic() < deadline, "install verification deadline exceeded")
                    digest.update(data)
                return digest.hexdigest().encode("ascii")

            sha = copies.bounded_file(path, info.st_size, consume)
        fingerprint.update(kind + os.fsencode(name) + b"\0" + str(info.st_mode).encode("ascii") + b"\0" + sha + b"\n")
    return fingerprint.hexdigest()


def metadata(path):
    """Only native Linux v25 GSI map, time, tile and story. No text is retained."""
    raw = copies.blob(path, 1024)
    if len(raw) < 4:
        raise guard.Blocked("truncated native slot metadata")
    version, = struct.unpack_from("<I", raw)
    NEED(version == 25, "unknown native slot metadata version")
    cursor = 4
    for bound in (255, 23):  # module and character name, both omitted from receipt
        NEED(cursor + 4 <= len(raw), "truncated native slot metadata")
        width, = struct.unpack_from("<I", raw, cursor)
        cursor += 4
        NEED(0 < width <= bound and cursor + width <= len(raw), "invalid native slot metadata text length")
        if bound == 255:
            NEED(raw[cursor:cursor + width].lower() == b"arcanum", "wrong native slot module")
        cursor += width
    record = struct.Struct("<iIIiiQii")
    NEED(cursor + record.size <= len(raw), "truncated native slot metadata fields")
    map_id, days, millis, _, _, tile, story, description_len = record.unpack_from(raw, cursor)
    NEED(map_id > 0 and millis < 86_400_000 and 0 <= description_len < 256
         and cursor + record.size + description_len == len(raw), "invalid native slot metadata fields")
    return {"map": map_id, "story": story, "tile": [tile & 0xFFFFFFFF, tile >> 32], "game_time": [days, millis]}


@dataclass(frozen=True)
class Snapshot:
    folders: frozenset
    files: dict
    manifest: bytes
    log: bytes | None


def copied_snapshot(root, module):
    files, folders = copies.tree(root / "modules")
    name = f"{module}/WorldUpdates/updates.log"
    return Snapshot(frozenset(folders),
                    {path: copies.sha(root / "modules" / path, copies.MAX_SAVE) for path in files},
                    copies.blob(root / "SHA256SUMS", 1024 * 1024),
                    copies.blob(root / "modules" / name, 1024 * 1024) if name in files else None)


def prove_post_save(before, after, module, old_slot, not_before, not_after):
    """Build only: admit four new files and one exact append to the existing log."""
    want = {f"{module}/{name}" for name in FILES.values()}
    log_path = f"{module}/WorldUpdates/updates.log"
    NEED(before.manifest == after.manifest and not want & before.files.keys(), "fixture original manifest or slot changed")
    NEED(after.files.keys() == before.files.keys() | want | {log_path}, "unexpected, missing, or partial slot files")
    NEED(after.folders == copies.parents(after.files), "unexpected fixture directory")
    NEED(all(after.files.get(p) == sha for p, sha in before.files.items() if p != log_path),
         "fixture seed or existing backup contents changed")
    prefix = before.log or b""
    NEED(after.log is not None and after.log.startswith(prefix), "fixture prior WorldUpdates log changed")
    suffix = after.log[len(prefix):]
    want_suffix = b"\t" + old_slot.encode("ascii") + b"\t\t\tsave-published\t" + SLOT.encode("ascii") + b"\n"
    timestamp, sep, _ = suffix.partition(b"\t")
    NEED(sep and re.fullmatch(rb"[1-9][0-9]{0,11}", timestamp) is not None
         and not_before <= int(timestamp) <= not_after
         and suffix == timestamp + want_suffix, "unverified native save publication record")
    return {ext: after.files[f"{module}/{name}"] for ext, name in FILES.items()}


def install_mounts(args, run, package, conn, token, seed):
    options = deck.container_options(args, 1, run, package, conn)
    options[options.index("--name") + 1] = f"mrv796-fixture-{os.getpid()}"
    edge = options.index("--workdir")
    options[edge:edge] = [
        "--env", "ARC_BENCH_FIXTURE_BUILD=1", "--env", f"ARC_BENCH_FIXTURE_TOKEN={token}",
        "--env", f'ARC_BENCH_FIXTURE_SEED_MAP={seed["map"]}',
        "--volume", f"{run / 'gate'}:/run/s5-fixture-gate:ro",
    ]
    return options


class Receipt:
    """This stream cannot create a normal scenario receipt or accept one."""

    def __init__(self, sha, record, seed, permit):
        self.sha, self.record, self.seed, self.permit = sha, record, seed, permit
        self.identity, self.ended = None, False
        self.tail, self.total = b"", 0
        self.events = []
        self.reason = None

    def feed(self, chunk):
        self.total += len(chunk)
        NEED(self.total <= scenario.MAX_LOG, "fixture engine log exceeded size limit")
        *lines, self.tail = (self.tail + chunk).split(b"\n")
        NEED(len(self.tail) <= scenario.MAX_LINE, "unterminated fixture engine line")
        for line in lines:
            NEED(not line.startswith((scenario.PREFIX, b"ARC_ROUTE_PROBE ")),
                 "ordinary or route probe output is not fixture evidence")
            if line.startswith(PREFIX):
                NEED(len(line) <= scenario.MAX_LINE and not self.ended, "invalid extra fixture receipt")
                self.event(scenario.decode(line[len(PREFIX):]))

    def event(self, row):
        event = row.get("event")
        if event == "identity":
            self.read_identity(row)
        elif event == "exit":
            self.read_exit(row)
        elif event == "path_failure":
            scenario.keys(row, ("event", "tile", "offsets", "preview", "last_trace"))
            NEED(self.identity is not None and len(self.events) in (1, 2)
                 and "path_failure" not in self.record and scenario.size(row["tile"], 0, 2**31 - 1)
                 and scenario.size(row["offsets"], -2**31, 2**31 - 1), "unverified fixture path failure")
            check_trace(row["preview"])
            check_trace(row["last_trace"])
            self.record["path_failure"] = row
        else:
            NEED("path_failure" not in self.record, "native states after path failure")
            self.read_state(row)

    def read_identity(self, row):
        scenario.keys(row, ("event", "build_sha", "scenario_sha256", "driver", "mode", "window"))
        mode = row["mode"]
        NEED(self.identity is None and row["build_sha"] == self.sha
             and row["scenario_sha256"] == hashlib.sha256(PLAN).hexdigest(),
             "fixture build or plan identity mismatch")
        NEED(row["driver"] == "x11" and row["window"] == [3440, 1440] and type(mode) is list and len(mode) == 3
             and mode[:2] == [3440, 1440] and type(mode[2]) in (int, float) and 1 <= mode[2] <= 1000,
             "wrong fixture display")
        self.identity = self.record["engine_identity"] = row

    def read_state(self, row):
        scenario.keys(row, ("event", "tile", "origin", "map", "game_mode", "story", "game_time", "followers",
                            "alive", "combat", "turn_based", "dialog", "tutorial", "autosave_busy",
                            "companion_selected", "goal_active", "path_length", "logical", "zoom"))
        i = len(self.events)
        NEED(self.identity is not None and i < len(EVENTS) and row["event"] == EVENTS[i],
             "unexpected fixture state sequence")
        NEED(scenario.bounded(row["map"], 1, 2**31 - 1) and scenario.bounded(row["story"], 0, 2**31 - 1)
             and type(row["game_mode"]) is int and row["game_mode"] == 0
             and row["logical"] == [1720, 720] and type(row["zoom"]) in (int, float) and row["zoom"] == 2
             and scenario.bounded(row["followers"], 0, 128)
             and scenario.size(row["tile"], 0, 2**31 - 1)
             and scenario.size(row["origin"], -2**31, 2**31 - 1)
             and scenario.size(row["game_time"], 0, 2**32 - 1) and row["game_time"][1] < 86_400_000,
             "invalid fixture state fields")
        NEED(row["alive"] is True and all(row[name] is False for name in ("combat", "turn_based",
             "dialog", "tutorial", "autosave_busy", "companion_selected", "goal_active")), "unsafe fixture state")
        NEED(row["map"] == self.seed["map"] and row["story"] == self.seed["story"]
             and row["tile"] == (SEED if i < 2 else TARGET)
             and (i >= 2 or row["origin"] == OLD_ORIGIN), "fixture PC, seed or map differs")
        NEED(scenario.bounded(row["path_length"], 1, 8) if i == 1 else
             scenario.bounded(row["path_length"], 0, 0), "invalid fixture path count")
        previous = self.events[-1] if self.events else self.seed
        NEED(previous["game_time"] <= row["game_time"]
             and (not self.events or previous["followers"] == row["followers"])
             and (i < 3 or previous["origin"] == row["origin"]), "fixture world or arrival drift")
        self.events.append(row)
        self.record["states"] = self.events
        if row["event"] == "save_ready":
            self.permit()

    def read_exit(self, row):
        scenario.keys(row, ("event", "outcome", "reason", "keyboard", "mouse_buttons", "save_invoked", "save_success"))
        self.ended = True
        NEED(scenario.bounded(row["keyboard"], 0, 2**64 - 1) and scenario.bounded(row["mouse_buttons"], 0, 2**64 - 1)
             and type(row["save_invoked"]) is bool and type(row["save_success"]) is bool
             and isinstance(row["reason"], str) and re.fullmatch(r"[a-z_]{1,63}", row["reason"]),
             "invalid fixture terminal record")
        self.record["native_exit"] = row
        NEED(row["keyboard"] == row["mouse_buttons"] == 0, "input observed in fixture build")
        NEED((row["reason"] in PATH_STOP) == ("path_failure" in self.record), "fixture path failure trace missing or unexpected")
        if row["reason"] in PATH_STOP:
            last = self.record["path_failure"]
            if row["reason"] in ("fixture_path_not_found", "fixture_order_refused"):
                NEED(last["tile"] == SEED and last["offsets"] == [0, 0], "fixture stop drift before accepted order")
            elif row["reason"] == "fixture_wrong_arrival":
                NEED(last["tile"] != TARGET or last["offsets"] != [0, 0], "fixture wrong arrival contradicts its stop tile")
        if row["outcome"] == "fixture_built":
            NEED(self.identity is not None and len(self.events) == len(EVENTS)
                 and row["reason"] == "end" and row["save_success"] and row["save_invoked"], "unverified fixture save")
        elif row["outcome"] == "fixture_stopped":
            NEED(self.identity is not None and len(self.events) in STOP_PHASES.get(row["reason"], ())
                 and not row["save_success"] and not row["save_invoked"], "unverified no-save fixture stop")
        else:
            self.reason = row["reason"]
            raise guard.Blocked("native fixture refused: " + self.reason)

    def finish(self, status):
        row = self.record.get("native_exit")
        NEED(self.ended and row is not None and not (self.tail.startswith(PREFIX)
             or self.tail and PREFIX.startswith(self.tail)), "fixture native terminal record incomplete")
        WANT = {"fixture_built": 0, "fixture_stopped": 1}
        NEED(status == WANT.get(row["outcome"]), "fixture native exit code does not match")
        self.record["native_exit_verified"] = True


def attempt_slot(args, state, store_sha, *, reserve=False):
    """Attempt 2 only, with the original same-route reservation still in place."""
    NEED(state is not None, "canonical fixture state is required")
    plan_digest = hashlib.sha256(PLAN).hexdigest()
    NEED(plan_digest == FIRST_ATTEMPT_PLAN_SHA256, "fixture route differs from attempt 1")
    protected = [Path(p).resolve() for p in args.protected]
    inputs = [args.engine, args.install, args.fixture, args.out, args.store, *protected]
    NEED(not any(guard.overlaps(args.lock.with_name(name), p)
                 for name in (FIRST_ATTEMPT, SECOND_ATTEMPT) for p in inputs)
         and not guard.mount_source(args.lock.parent).startswith("/dev/mmcblk"), "unsafe fixture attempt ledger")

    expected = f"{FIRST_ATTEMPT_BUILD} {plan_digest}\n".encode("ascii")
    try:
        fd = os.open(FIRST_ATTEMPT, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=state)
    except OSError as error:
        raise guard.Blocked("verified fixture attempt 1 ledger is required") from error
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        NEED(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
             and info.st_nlink == 1 and not info.st_mode & 0o022 and info.st_size == len(expected)
             and stream.read(len(expected) + 1) == expected, "fixture attempt 1 ledger does not match")

    name = SECOND_ATTEMPT
    try:
        os.stat(name, dir_fd=state, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise guard.Blocked("fixture path already attempted")
    if reserve:
        deck.require_same_pack_store(args.store, store_sha)
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=state)
        with os.fdopen(fd, "wb") as stream:
            stream.write(f"{args.sha} {plan_digest}\n".encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(state)


def publish_candidate(run, args, module, expected_hashes, record):
    stage = args.out / "candidate.incomplete"
    stage.mkdir(mode=0o700)
    destination = stage / "modules" / module
    destination.mkdir(parents=True, mode=0o700)
    lines = []
    for ext, name in sorted(FILES.items()):
        source = run / "modules" / module / name
        NEED(source.stat().st_size > 0, "empty native slot file")
        target = destination / name
        with target.open("xb") as out:
            copies.bounded_file(source, copies.MAX_SAVE, lambda stream: shutil.copyfileobj(stream, out))
        NEED(copies.sha(target, copies.MAX_SAVE) == expected_hashes[ext], "native slot snapshot changed")
        lines.append(f"{expected_hashes[ext]}  modules/{module}/{name}\n")
    manifest = "".join(sorted(lines, key=lambda line: line.split("  ", 1)[1])).encode("ascii")
    (stage / "SHA256SUMS").write_bytes(manifest)
    digest = hashlib.sha256(manifest).hexdigest()
    copies.fixture(stage, digest)
    stage.rename(args.out / "candidate")
    record["candidate"] = {"manifest_sha256": digest, "slot_sha256_by_extension": expected_hashes, "slot_files": 4,
                           "approved_fixture": False}


def author(args, package, conn, report, deadline, initial_install, seed, module, slot):
    run = args.out / "attempt"
    run.mkdir(mode=0o700)
    (run / "gate").mkdir(mode=0o700)
    shutil.copytree(args.fixture / "modules", run / "modules", symlinks=True)
    shutil.copyfile(args.fixture / "SHA256SUMS", run / "SHA256SUMS")
    copies.fixture(run, OLD)
    spec = (run / "scenario.txt")
    spec.write_bytes(PLAN)
    package, package_hash, install_metadata = deck.snapshot_candidate(args, report, package)
    token = secrets.token_hex(32)
    owned, child = guard.OwnedContainer(), None
    record = report["attempt"] = {"failures": [], "cleanup": "not_needed", "native_exit_verified": False}
    started = time.time_ns() // 10**9
    launch_tick = time.monotonic()
    stage = {}

    def permit():
        NEED(time.monotonic() < deadline and not stage, "fixture save gate exceeded or repeated")
        prior = copied_snapshot(run, module)
        proof = copies.verify(args.fixture, run, args.install, package, package_hash,
                              started, time.time_ns() // 10**9, OLD)
        record["before_save_copy"] = proof
        NEED(proof["valid"] and prior == copied_snapshot(run, module), "original fixture copy or WorldUpdates is dirty")
        NEED(not any(f"{module}/{name}" in prior.files for name in FILES.values()), "fixture slot already exists")
        NEED(time.monotonic() < deadline, "fixture save gate exceeded")
        stage["snapshot"] = prior
        stage["start"] = time.time_ns() // 10**9
        stage["tick"] = time.monotonic()
        record["save_gate_epoch_s"] = stage["start"]
        gate = run / "gate"
        with (gate / "writing").open("xb") as file:
            file.write(token.encode("ascii"))
            file.flush()
            os.fsync(file.fileno())
        (gate / "writing").rename(gate / "ready")

    receipt = Receipt(args.sha, record, seed, permit)
    try:
        log_path = run / "engine.private.log"
        with log_path.open("xb") as log:
            deck.require_ac()
            NEED(deck.connection() == conn, "fixture display connection changed")
            options = install_mounts(args, run, package, conn, token, seed)
            deck.require_same_pack_store(args.store, report["identity"]["pack_store_metadata_sha256"])
            ident = owned.create(options, deadline)
            record["container_created"] = True
            NEED(time.monotonic() < deadline, "fixture container creation exceeded deadline")
            child = guard.attach_podman(ident, log)
            deck.await_engine(child, log_path, receipt, deadline)
    except BaseException as error:
        deck.blocker(record, "native_fixture", deck.describe(error))
    finally:
        native_finished = time.time_ns() // 10**9
        native_tick = time.monotonic()
        with deck.finish_cleanup():
            try:
                owned.cleanup()
                if owned.attempted:
                    record["cleanup"] = "verified"
            except Exception:
                deck.blocker(record, "cleanup", "owned fixture cleanup could not be verified")
                record["cleanup"] = "failed"
            if child is not None:
                try:
                    record["process_exit"] = child.wait(timeout=30)
                except (OSError, sp.SubprocessError):
                    deck.blocker(record, "cleanup", "owned fixture attach client did not exit")
                    try:
                        child.kill()
                        child.wait(timeout=5)
                    except (OSError, sp.SubprocessError):
                        record["cleanup"] = "failed"
    record["attempt_interval"] = {"start_epoch_s": started, "end_epoch_s": native_finished,
                                  "duration_monotonic_ms": int((native_tick - launch_tick) * 1000)}
    try:
        NEED(0 <= native_finished - started <= BUDGET and launch_tick <= native_tick < deadline,
             "fixture attempt clock or deadline mismatch")
        NEED(abs((native_finished - started) - (native_tick - launch_tick)) <= 2, "fixture wall clock changed")
        native = record.get("native_exit", {})
        # A host permit does not prove that the engine invoked the save.
        # Only the complete live terminal with matching process status changes
        # the allowed copied-tree shape.
        saved = record["native_exit_verified"] and native["outcome"] == "fixture_built" and native["save_invoked"]
        if saved:
            NEED(stage, "fixture save has no verified pre-save snapshot")
            post = copied_snapshot(run, module)
            NEED(stage["tick"] <= native_tick and stage["start"] <= native_finished
                 and abs((native_finished - stage["start"]) - (native_tick - stage["tick"])) <= 2,
                 "fixture publication clock mismatch")
            slot_hashes = prove_post_save(stage["snapshot"], post, module, slot, stage["start"], native_finished)
            gsi = metadata(run / "modules" / module / FILES[".gsi"])
            save = receipt.events[-1] if len(receipt.events) == len(EVENTS) else {}
            NEED(gsi == {name: save.get(name) for name in gsi}, "published native metadata differs from save receipt")
            record["after_save_copy"] = {"valid": True, "files_added": 4, "existing_save_and_backup_unchanged": True,
                                         "exact_save_published_suffix": True}
        else:
            record["no_save_copy"] = copies.verify(args.fixture, run, args.install, package, package_hash,
                                                   started, native_finished, OLD)
            NEED(record["no_save_copy"]["valid"], "fixture failed without an unchanged native slot copy")
            if stage:
                NEED(stage["snapshot"] == copied_snapshot(run, module), "fixture copy changed after a no-save permit")
                record["no_save_copy"]["matches_pre_save_snapshot"] = True
    except (OSError, ValueError, guard.Blocked) as error:
        deck.blocker(record, "copy_tree", deck.describe(error))
    deck.verify_inputs(args, report, install_metadata, record)
    try:
        NEED(deck.digest(package) == package_hash and manifest_image(args.install, deadline) == initial_install,
             "read-only fixture source bytes changed")
        report["install_bytes_unchanged"] = True
    except (OSError, ValueError, guard.Blocked) as error:
        report["install_bytes_unchanged"] = False
        deck.blocker(record, "source_integrity", deck.describe(error))
    if (record["failures"] or not record["native_exit_verified"] or record["cleanup"] != "verified"):
        report["blocker"] = record.get("problem") or "fixture native exit or cleanup was not verified"
        return
    outcome = record["native_exit"]["outcome"]
    if outcome == "fixture_built":
        NEED(stage and record.get("after_save_copy", {}).get("valid"), "fixture native output is not verified")
        publish_candidate(run, args, module, slot_hashes, record)
    else:
        NEED(record.get("no_save_copy", {}).get("valid") and (not stage or
             record["no_save_copy"].get("matches_pre_save_snapshot")), "no-save fixture stop is not verified")
        report["stop_reason"] = record["native_exit"]["reason"]
    report["outcome"] = outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("engine", "fixture", "install", "lock", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--ard-entry", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--protected", action="append", default=[])
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    os.umask(0o077)
    report = {"scope": "disposable S5 fixture candidate build only; not S5", "identity": None,
              "attempt_number": 2, "attempt": None, "outcome": "invalid", "blocker": None,
              "planned_path_orders": [TARGET]}
    created = False
    previous = {name: signal.signal(name, deck.stop_signal) for name in (signal.SIGTERM, signal.SIGHUP)}
    try:
        deadline = time.monotonic() + BUDGET
        NEED(args.preflight_only or fixture_build_reviewed_for_launch(),
             "fixture builder launch is frozen pending separately reviewed probe evidence")
        NEED(OLD == EXPECTED_OLD, "fixture authoring requires the unchanged seed manifest pin")
        inputs = {name: getattr(args, name) for name in ("engine", "fixture", "install", "store")}
        args.out, inputs, args.lock = guard.check_paths(args.out, inputs | {"tool": deck.BENCH.parents[1]},
                                                       args.lock, args.protected)
        for key in ("engine", "fixture", "install", "store"):
            setattr(args, key, inputs.get(key))
        NEED(all(not guard.mount_source(p).startswith("/dev/mmcblk")
                 for p in (args.fixture, args.install, args.out.parent)), "fixture inputs or output are on SD/MMC")
        args.align_evidence_only = False
        with deck.canonical_run_lock(args) as (lock, state):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise guard.Blocked("another heavy job holds the lock") from error
            spec = scenario.Plan((), (), PLAN)
            _, package, conn, report["identity"] = deck.preflight(
                args, spec=spec, extras={"tools/bench/deck_fixture_build.py": Path(__file__).absolute()})
            run_info = deck.output("git", "-C", str(args.engine), "rev-list", "--parents", "-n", "1", args.sha).split()
            NEED(len(run_info) == 3 and run_info[0] == args.sha, "fixture authoring requires an exact reviewed merge build")
            _, _, module, slot, names = copies.fixture(args.fixture, OLD)
            NEED(module.casefold() == "arcanum" and slot.casefold() != SLOT.casefold(), "wrong fixture seed module or slot")
            seed_file, = (name for name in names if name.endswith(".gsi"))
            seed = metadata(args.fixture / "modules" / module / seed_file)
            NEED(seed["tile"] == SEED, "native fixture seed metadata differs from the calibrated load")
            initial_install = manifest_image(args.install, deadline)
            report["identity"]["install_sha256"] = initial_install
            store_sha = report["identity"]["pack_store_metadata_sha256"]
            attempt_slot(args, state, store_sha)
            deck.require_same_pack_store(args.store, store_sha)
            args.out.mkdir(mode=0o700)
            created = True
            if args.preflight_only:
                report["outcome"] = "preflight_only"
            else:
                attempt_slot(args, state, store_sha, reserve=True)
                try:
                    author(args, package, conn, report, deadline, initial_install, seed, module, slot)
                except BaseException as error:
                    record = report["attempt"] or {}
                    report["blocker"] = record.get("problem") or report["blocker"] or deck.describe(error)
                finally:
                    if "pack_store_unchanged" not in report:
                        record = report["attempt"] if report["attempt"] is not None else {}
                        deck.verify_pack_store(args, report, record)
                        report["blocker"] = report["blocker"] or record.get("problem")
    except BaseException as error:
        if report["blocker"] is None:
            report["blocker"] = deck.describe(error)
    finally:
        for name, old in previous.items():
            signal.signal(name, old)
    if created:
        try:
            with (args.out / "fixture-build-report.json").open("x", encoding="utf-8") as file:
                file.write(json.dumps(report, indent=2) + "\n")
        except OSError:
            report.update(outcome="invalid", blocker=report["blocker"] or "fixture report could not be written")
    print(json.dumps(report))
    return EXIT[report["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
