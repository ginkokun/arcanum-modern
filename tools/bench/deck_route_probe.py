#!/usr/bin/env python3
"""One no-save S5 route observation on an owned Deck copy; not S5 or acceptance."""
import argparse
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import signal
import stat
import subprocess as sp
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

import deck_check as deck
import deck_copy_tree as copies
import deck_fixture_build as author
import deck_guard as guard
import deck_scenario as scenario

PLAN = b"load\nstill 3\nprobe\nend\n"
TILES = ([90228, 84144], [90228, 84141], [90227, 84145], [90228, 84145])
PREFIX = b"ARC_ROUTE_PROBE "
LEDGER = ".s5-route-probe-attempt-1"
SECOND_BUILD = "cfff18f2e2740e89def4940ef7dc6d22abbd4662"
EXIT = {"route_probe_arrived": 12, "route_probe_stopped": 13, "invalid": 14, "preflight_only": 15}
NEED = guard.need


class Receipt:
    def __init__(self, sha, record, seed):
        self.sha, self.record, self.seed = sha, record, seed
        self.tail, self.total = b"", 0
        self.ended = False
        self.record["previews"] = []

    def feed(self, chunk):
        self.total += len(chunk)
        NEED(self.total <= scenario.MAX_LOG, "route probe engine log exceeded size limit")
        *lines, self.tail = (self.tail + chunk).split(b"\n")
        NEED(len(self.tail) <= scenario.MAX_LINE, "unterminated route probe line")
        for line in lines:
            NEED(not line.startswith((author.PREFIX, scenario.PREFIX)), "foreign scenario receipt")
            if line.startswith(PREFIX):
                NEED(len(line) <= scenario.MAX_LINE and not self.ended, "invalid extra route probe receipt")
                self.event(scenario.decode(line[len(PREFIX):]))

    def event(self, row):
        event = row.get("event")
        if event == "identity":
            scenario.keys(row, ("event", "build_sha", "scenario_sha256", "driver", "mode", "window"))
            mode = row["mode"]
            NEED("engine_identity" not in self.record and row["build_sha"] == self.sha
                 and row["scenario_sha256"] == hashlib.sha256(PLAN).hexdigest(), "route probe identity mismatch")
            NEED(row["window"] == [3440, 1440] and row["driver"] == "x11"
                 and type(mode) is list and len(mode) == 3 and mode[:2] == [3440, 1440]
                 and type(mode[2]) in (int, float) and 1 <= mode[2] <= 1000, "route probe display mismatch")
            self.record["engine_identity"] = row
        elif event == "exit":
            self.exit(row)
        else:
            NEED("engine_identity" in self.record, "route probe has no identity")
            if event in ("load", "result"):
                self.sample(row, event)
            elif event == "preview":
                self.preview(row)
            elif event == "order":
                self.order(row)
            else:
                raise guard.Blocked("unknown route probe event")

    def sample(self, row, event):
        scenario.keys(row, ("event", "tile", "offsets", "origin", "map", "game_mode", "story", "game_time",
                            "followers", "logical", "zoom", "alive", "combat", "turn_based", "dialog", "tutorial",
                            "autosave_busy", "companion_selected", "goal_active", "elapsed_ms", "result", "trace"))
        NEED(event not in self.record and scenario.size(row["tile"], 0, 2**31 - 1)
             and scenario.size(row["offsets"], -2**31, 2**31 - 1)
             and scenario.size(row["origin"], -2**31, 2**31 - 1)
             and scenario.bounded(row["map"], 1, 2**31 - 1) and scenario.bounded(row["story"], 0, 2**31 - 1)
             and row["map"] == self.seed["map"] and row["story"] == self.seed["story"]
             and type(row["game_mode"]) is int and row["game_mode"] == 0 and row["logical"] == [1720, 720]
             and type(row["zoom"]) in (int, float) and row["zoom"] == 2
             and scenario.bounded(row["followers"], 0, 128)
             and scenario.size(row["game_time"], 0, 2**32 - 1) and row["game_time"][1] < 86_400_000
             and row["alive"] is True and type(row["goal_active"]) is bool
             and all(row[name] is False for name in ("combat", "turn_based", "dialog", "tutorial", "autosave_busy",
                                                     "companion_selected"))
             and scenario.bounded(row["elapsed_ms"], 0, deck.BUDGET * 1000), "unsafe route probe state")
        if event == "load":
            NEED(row["tile"] == author.SEED and row["origin"] == author.OLD_ORIGIN and row["offsets"] == [0, 0]
                 and not row["goal_active"] and row["result"] == "observed" and row["elapsed_ms"] == 0
                 and row["trace"] is None and self.seed["game_time"] <= row["game_time"], "wrong route probe seed")
        else:
            NEED("order" in self.record, "route result has no order")
            author.check_trace(row["trace"])
            load, order = self.record["load"], self.record["order"]
            NEED(load["followers"] == row["followers"] and load["game_time"] <= row["game_time"], "route probe world drift")
            exact = row["tile"] == order["tile"] and row["offsets"] == [0, 0] and not row["goal_active"]
            timely = row["elapsed_ms"] < 60000
            valid = {"refused": not order["accepted"] and row["elapsed_ms"] == 0 and not row["goal_active"]
                                and row["tile"] == author.SEED and row["offsets"] == [0, 0]
                                and row["origin"] == load["origin"],
                     "arrived": order["accepted"] and exact and timely,
                     "timeout": order["accepted"] and not timely,
                     "wrong_arrival": order["accepted"] and not exact and timely and not row["goal_active"]}
            NEED(type(row["result"]) is str and valid.get(row["result"], False), "unverified route arrival or stop")
        self.record[event] = row

    def preview(self, row):
        scenario.keys(row, ("event", "tile", "blocking", "occupied", "found", "returned_steps", "trace"))
        rows = self.record["previews"]
        i = len(rows)
        NEED("load" in self.record and "order" not in self.record and i < len(TILES) and row["tile"] == TILES[i]
             and scenario.size(row["tile"], 0, 2**31 - 1)
             and all(type(row[k]) is bool for k in ("blocking", "occupied", "found"))
             and scenario.bounded(row["returned_steps"], int(row["found"]), 8 if row["found"] else 0),
             "invalid route probe preview order or result")
        author.check_trace(row["trace"])
        rows.append(row)

    def order(self, row):
        scenario.keys(row, ("event", "tile", "accepted"))
        rows = self.record["previews"]
        first = next((x for x in rows if x["found"]), None)
        NEED(len(rows) == len(TILES) and "order" not in self.record and first is not None
             and row["tile"] == first["tile"] and scenario.size(row["tile"], 0, 2**31 - 1)
             and type(row["accepted"]) is bool, "route order is not the first successful preview")
        self.record["order"] = row

    def exit(self, row):
        scenario.keys(row, ("event", "outcome", "reason", "keyboard", "mouse_buttons", "save_invoked"))
        self.ended = True
        self.record["native_exit"] = row
        NEED(type(row["keyboard"]) is int and type(row["mouse_buttons"]) is int
             and row["keyboard"] == row["mouse_buttons"] == 0 and row["save_invoked"] is False,
             "input or save invocation in route probe")
        if row["outcome"] == "invalid":
            reason = row["reason"]
            NEED(type(reason) is str and re.fullmatch(r"[a-z_]{1,63}", reason) is not None,
                 "native route probe returned an invalid stop reason")
            raise guard.Blocked(f"native route probe invalid: {reason}")
        NEED("engine_identity" in self.record and len(self.record["previews"]) == len(TILES),
             "incomplete safe route probe")
        result = self.record.get("result", {}).get("result")
        reasons = {"refused": "route_probe_order_refused", "timeout": "route_probe_arrival_timeout",
                   "wrong_arrival": "route_probe_wrong_arrival"}
        if row["outcome"] == "route_probe_arrived":
            NEED(result == "arrived" and row["reason"] == "end", "unverified route probe arrival")
        elif row["outcome"] == "route_probe_stopped":
            if row["reason"] == "route_probe_no_preview":
                NEED("order" not in self.record and not any(p["found"] for p in self.record["previews"]),
                     "route stop contradicts successful preview")
            else:
                NEED(row["reason"] == reasons.get(result), "unverified route probe stop")
        else:
            raise guard.Blocked("native route probe was invalid")

    def finish(self, status):
        row = self.record.get("native_exit", {})
        NEED(self.ended and not (self.tail.startswith(PREFIX) or self.tail and PREFIX.startswith(self.tail))
             and status == {"route_probe_arrived": 0, "route_probe_stopped": 1}.get(row.get("outcome")),
             "incomplete live native route probe")
        self.record["native_exit_verified"] = True


def reservation(args, state, store_sha, *, reserve=False):
    NEED(state is not None, "canonical probe state is required")
    protected = [Path(p).resolve() for p in args.protected]
    markers = (author.FIRST_ATTEMPT, author.SECOND_ATTEMPT, LEDGER)
    NEED(not any(guard.overlaps(args.lock.with_name(marker), path) for marker in markers
                 for path in (args.engine, args.install, args.fixture, args.store, args.out, *protected))
         and not guard.mount_source(args.lock.parent).startswith("/dev/mmcblk"), "unsafe route probe ledger location")
    for marker, device_build in ((author.FIRST_ATTEMPT, author.FIRST_ATTEMPT_BUILD),
                                 (author.SECOND_ATTEMPT, SECOND_BUILD)):
        expected = f"{device_build} {author.FIRST_ATTEMPT_PLAN_SHA256}\n".encode("ascii")
        try:
            fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=state)
        except OSError as error:
            raise guard.Blocked("both historical fixture ledgers are required") from error
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            NEED(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                 and not st.st_mode & 0o022 and st.st_size == len(expected)
                 and stream.read(len(expected) + 1) == expected, "historic fixture ledger does not match its receipt")
    try:
        os.stat(LEDGER, dir_fd=state, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise guard.Blocked("route probe already attempted")
    if reserve:
        deck.require_same_pack_store(args.store, store_sha)
        fd = os.open(LEDGER, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=state)
        with os.fdopen(fd, "wb") as stream:
            stream.write(f"{args.sha} {hashlib.sha256(PLAN).hexdigest()}\n".encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(state)


def observe(args, report, package, conn, initial_install, seed, deadline):
    run = args.out / "attempt"
    record = report["attempt"] = {"failures": [], "cleanup": "not_needed", "native_exit_verified": False}
    owned, child, staged, has_copy = guard.OwnedContainer(), None, None, False
    started = time.time_ns() // 10**9
    receipt = Receipt(args.sha, record, seed)
    try:
        run.mkdir(mode=0o700)
        shutil.copytree(args.fixture / "modules", run / "modules", symlinks=True)
        shutil.copyfile(args.fixture / "SHA256SUMS", run / "SHA256SUMS")
        has_copy = True
        copies.fixture(run, author.EXPECTED_OLD)
        (run / "scenario.txt").write_bytes(PLAN)
        staged, package_sha, _ = deck.snapshot_candidate(args, report, package)
        opts = deck.container_options(args, 1, run, staged, conn)
        opts[opts.index("--name") + 1] = f"mrv796-route-probe-{os.getpid()}"
        edge = opts.index("--workdir")
        opts[edge:edge] = ["--env", "ARC_BENCH_ROUTE_PROBE=1", "--env", f'ARC_BENCH_FIXTURE_SEED_MAP={seed["map"]}']
        private_log = run / "engine.private.log"
        with private_log.open("xb") as stream:
            deck.require_ac()
            NEED(deck.connection() == conn, "route probe display connection changed")
            deck.require_same_pack_store(args.store, report["identity"]["pack_store_metadata_sha256"])
            ident = owned.create(opts, deadline)
            NEED(time.monotonic() < deadline, "route probe time budget exceeded")
            record["container_created"] = True
            child = guard.attach_podman(ident, stream)
            deck.await_engine(child, private_log, receipt, deadline)
    except BaseException as error:
        deck.blocker(record, "native_route_probe", deck.describe(error))
    finally:
        ended = time.time_ns() // 10**9
        with deck.finish_cleanup():
            try:
                owned.cleanup()
                if owned.attempted:
                    record["cleanup"] = "verified"
            except Exception:
                record["cleanup"] = "failed"
                deck.blocker(record, "cleanup", "owned probe container cleanup was not verified")
            if child is not None:
                try:
                    record["process_exit"] = child.wait(timeout=30)
                except (OSError, sp.SubprocessError):
                    record["cleanup"] = "failed"
                    deck.blocker(record, "cleanup", "owned probe attach client did not exit")
                    try:
                        child.kill()
                        child.wait(timeout=5)
                    except (OSError, sp.SubprocessError):
                        pass
    if has_copy and staged:
        record["copy_tree"] = copies.verify(args.fixture, run, args.install, staged, package_sha,
                                            started, ended, author.EXPECTED_OLD)
        if not record["copy_tree"]["valid"]:
            deck.blocker(record, "copy_tree", record["copy_tree"]["reason"])
        elif record["cleanup"] == "verified":
            try:
                shutil.rmtree(run / "modules")
                record["copy_discarded"] = True
            except OSError:
                deck.blocker(record, "cleanup", "owned probe copy was not discarded")
    deck.verify_inputs(args, report, report["identity"]["install_metadata_sha256"], record)
    try:
        NEED(author.manifest_image(args.install, deadline) == initial_install, "isolated test install bytes changed")
        report["install_bytes_unchanged"] = True
    except (OSError, ValueError, guard.Blocked) as error:
        report["install_bytes_unchanged"] = False
        deck.blocker(record, "source_integrity", deck.describe(error))
    if (record["failures"] or not record["native_exit_verified"] or not record.get("copy_discarded")
            or record["cleanup"] != "verified"):
        report["blocker"] = record.get("problem") or "route probe owned execution was not verified"
    else:
        report["outcome"] = record["native_exit"]["outcome"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("engine", "fixture", "install", "lock", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--ard-entry", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--protected", action="append", default=[])
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    os.umask(0o077)
    report = {"scope": "one native route observation; no save and not S5",
              "identity": None, "outcome": "invalid", "blocker": None, "attempt": None}
    created = False
    previous = {name: signal.signal(name, deck.stop_signal) for name in (signal.SIGTERM, signal.SIGHUP)}
    try:
        deadline = time.monotonic() + deck.BUDGET
        NEED(author.OLD == author.EXPECTED_OLD, "route probe requires the unchanged seed manifest pin")
        inputs = {key: getattr(args, key) for key in ("engine", "fixture", "install", "store")}
        args.out, inputs, args.lock = guard.check_paths(args.out, inputs | {"tool": deck.BENCH.parents[1]},
                                                        args.lock, args.protected)
        for key in ("engine", "fixture", "install", "store"):
            setattr(args, key, inputs.get(key))
        NEED(all(not guard.mount_source(p).startswith("/dev/mmcblk")
                 for p in (args.fixture, args.install, args.out.parent)), "route probe uses SD/MMC")
        with deck.canonical_run_lock(args) as (lock, state):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise guard.Blocked("another heavy job holds the lock") from error
            spec = scenario.Plan((), (), PLAN)
            _, package, conn, report["identity"] = deck.preflight(
                args, spec=spec, extras={"tools/bench/deck_route_probe.py": Path(__file__).absolute(),
                                         "tools/bench/deck_fixture_build.py": Path(author.__file__).absolute()})
            tree = deck.output("git", "-C", str(args.engine), "rev-list", "--parents", "-n", "1", args.sha).split()
            NEED(len(tree) == 3 and tree[0] == args.sha, "route probe requires an exact reviewed merge build")
            _, _, module, _, names = copies.fixture(args.fixture, author.EXPECTED_OLD)
            NEED(module.casefold() == "arcanum", "wrong route probe seed module")
            filename, = (name for name in names if name.endswith(".gsi"))
            seed = author.metadata(args.fixture / "modules" / module / filename)
            NEED(seed["tile"] == author.SEED, "route probe seed tile differs from the calibrated load")
            initial_install = author.manifest_image(args.install, deadline)
            report["identity"]["install_sha256"] = initial_install
            report["identity"]["install_metadata_sha256"] = deck.tree_fingerprint(args.install)
            store_sha = report["identity"]["pack_store_metadata_sha256"]
            reservation(args, state, store_sha)
            deck.require_same_pack_store(args.store, store_sha)
            NEED(time.monotonic() < deadline, "route probe preflight time budget exceeded")
            args.out.mkdir(mode=0o700)
            created = True
            if args.preflight_only:
                report["outcome"] = "preflight_only"
            else:
                reservation(args, state, store_sha, reserve=True)
                observe(args, report, package, conn, initial_install, seed, deadline)
    except BaseException as error:
        record = report["attempt"] or {}
        report["blocker"] = record.get("problem") or report["blocker"] or deck.describe(error)
    finally:
        for name, old in previous.items():
            signal.signal(name, old)
    if created:
        try:
            with (args.out / "route-probe-report.json").open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(report, indent=2) + "\n")
        except OSError:
            report.update(outcome="invalid", blocker=report["blocker"] or "route probe report could not be written")
    print(json.dumps(report))
    return EXIT[report["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
