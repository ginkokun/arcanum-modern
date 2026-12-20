"""Asset-free positive/negative check of the tracked S5 mount verifier only."""

import argparse
from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace

import deck_check as deck
import deck_guard as guard
from s5_mount_fixture_cleanup import (
    CleanupFailure, RemovalReceipt, capture_fixture_identity, cleanup_owned_fixture,
    remove_empty_generation,
)
from s5_stationary import Blocked, Result
from s5_stationary_boundary import (
    approved_build, checked_container_options, locked_state, prepare_overlay, strict_manifest,
)
from s5_stationary_mountinfo import OverlayUpperMismatch, mount_rows
from s5_stationary_podman import RootlessOwnedTransport, process_snapshot, require, verify_owned_mounts


ANCESTRY = "44801fdd849ded61e2218967c615694ed2580260"
DECK_TEST_ROOT = Path("/run/media/deck/ST1000LM035-1RK1/Arcanum-dev-test")
CANARY = b"stationary-mount-fixture\n"
PROBE = r"""set -eu
test "$(cat /game/authored-lower.txt)" = authored-lower
set -- /tmp/.[!.]* /tmp/..?* /tmp/*
count=0
for f do
    if [ -e "$f" ] || [ -L "$f" ]; then count=$((count + 1)); fi
done
printf 'tmp_entries=%s\n' "$count"
printf 'stationary-mount-fixture\n' > /game/authored-canary.txt
sleep 3
"""


FAILURES = (Blocked, guard.Blocked, OSError, ValueError, subprocess.SubprocessError,
            CleanupFailure, KeyboardInterrupt)


@dataclass
class FixtureState:
    status: str = "not_run"
    tmp_entries: int | None = None
    removal: RemovalReceipt | None = None
    stop_error: int | None = None
    generation_identity: tuple[int, int] | None = None
    case_identity: tuple[int, int] | None = None


def error_number(error):
    value = getattr(error, "errno", None)
    return value if type(value) is int and value > 0 else errno.EIO


def private_parent(parent):
    require(parent == DECK_TEST_ROOT and parent.is_absolute()
            and parent.resolve(strict=True) == parent
            and not guard.UNSAFE.search(str(parent)))
    info = parent.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and info.st_mode & 0o022 == 0)
    # Pin the mounted volume, not an arbitrary owned directory, bind subpath,
    # system drive, or the bare mountpoint left behind by a detached disk.
    require(re.fullmatch(r"/dev/sd[a-z]+[1-9][0-9]*", guard.mount_source(parent)))
    target_type = deck.output("findmnt", "-rn", "-o", "TARGET,FSTYPE",
                              "--target", str(parent)).split()
    require(target_type == [str(DECK_TEST_ROOT.parent), "ext4"])


def directory_identity(fd):
    entry = os.fstat(fd)
    require(stat.S_ISDIR(entry.st_mode) and entry.st_uid == os.getuid()
            and entry.st_mode & 0o077 == 0)
    return entry.st_dev, entry.st_ino


def check_staged_case(run, state):
    observed = capture_fixture_identity(DECK_TEST_ROOT, run.parent, run)
    if observed != (state.generation_identity, state.case_identity):
        raise CleanupFailure(errno.ESTALE, ".")


def run_staged_cases(run, cases):
    # Pin the new generation and mkdir/open each case through that descriptor.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with deck.copies.directory_fd(DECK_TEST_ROOT) as base_fd:
        generation_fd = os.open(run.name, flags, dir_fd=base_fd)
        try:
            generation_identity = directory_identity(generation_fd)
            for name, state in cases.items():
                state.status = "failed"
                state.generation_identity = generation_identity
                os.mkdir(name, mode=0o700, dir_fd=generation_fd)
                case_fd = os.open(name, flags, dir_fd=generation_fd)
                try:
                    state.case_identity = directory_identity(case_fd)
                    require(state.case_identity[0] == generation_identity[0])
                    fixture_case(run / name, wrong=name == "negative", state=state)
                finally:
                    os.close(case_fd)
        finally:
            os.close(generation_fd)


def fixture_inputs(run):
    for name in ("lower", "modules", "store"):
        (run / name).mkdir(mode=0o700)
    upper, _ = prepare_overlay(run)
    (run / "lower/authored-lower.txt").write_bytes(b"authored-lower\n")
    for name in ("candidate.zip", "scenario.txt", "display-placeholder", "authority-placeholder"):
        (run / name).write_bytes(b"authored dummy; not game data\n")
    return upper


def fixture_options(run, *, wrong):
    """Reuse the reviewed mount list but replace the command before any create."""
    install = run / "lower"
    args = SimpleNamespace(install=install, store=run / "store")
    snapshot, socket, xauth = (run / name for name in
                               ("candidate.zip", "display-placeholder", "authority-placeholder"))
    argv = checked_container_options(deck, args, run, snapshot, (":0", socket, xauth, None), 1)
    require(argv[-4:] == [deck.IMAGE, "bash", "-euc", deck.START])
    argv[-3:] = ["/bin/sh", "-ec", PROBE]
    if wrong:
        (run / "wrong-upper").mkdir(mode=0o700)
        upper = f"upperdir={run/'game-upper'}"
        matches = [i for i, spec in enumerate(argv) if spec.startswith(f"{install}:/game:O,")
                   and upper in spec.split(",")]
        require(len(matches) == 1)
        argv[matches[0]] = argv[matches[0]].replace(upper, f"upperdir={run/'wrong-upper'}")

    def verify(doc, ident, token):
        verify_owned_mounts(doc, ident=ident, token=token, label=guard.LABEL, args=args,
                             run=run, snapshot=snapshot, scenario_path=deck.SCENARIO_PATH,
                             socket=socket, xauth=xauth)

    return argv, verify


def fixture_case(run, *, wrong, transport_factory=RootlessOwnedTransport,
                 snapshot=process_snapshot, state):
    state.status = "failed"
    check_staged_case(run, state)
    upper = fixture_inputs(run)
    argv, verify = fixture_options(run, wrong=wrong)
    verified_identity = None

    def remember_verified(doc, ident, token):
        nonlocal verified_identity
        verify(doc, ident, token)
        verified_identity = ident, token

    lower = strict_manifest(deck.copies, run / "lower")
    attached = False
    observed_upper = None

    def attach(ident, log):
        nonlocal attached
        attached = True
        require(not wrong)  # Negative case cannot start even on a verifier regression.
        return guard.attach_podman(ident, log)

    def read_process(pid, *, with_mounts):
        nonlocal observed_upper
        observed = snapshot(pid, with_mounts=with_mounts)
        if with_mounts:
            rows = [r for r in mount_rows(observed[1]) if r.target == "/game"]
            if len(rows) == 1:
                observed_upper = rows[0].superblock.get("upperdir")
        return observed

    services = SimpleNamespace(LABEL=guard.LABEL, OwnedContainer=guard.OwnedContainer,
                               run_podman=guard.run_podman, attach_podman=attach)
    transport = transport_factory(services, read_process=read_process)
    try:
        # Fixed authored script only. This timeout does not change any game limits.
        deadline = time.monotonic() + 30
        log_path = run / "fixture.log"
        fd = os.open(log_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            try:
                child = transport.launch(argv, log=stream, deadline=deadline, verify=remember_verified,
                                         install=run / "lower", run=run)
            except Blocked as error:
                require(wrong and type(error) is OverlayUpperMismatch and not attached
                        and observed_upper == str(run / "wrong-upper"))
            else:
                require(not wrong and attached and observed_upper == str(upper))
                remaining = deadline - time.monotonic()
                require(remaining > 0 and child.wait(timeout=remaining) == 0)

        # Observe the completed harmless command or the positive refusal
        # while the original verification facts are still available.
        log = deck.copies.blob(log_path, 256)
        if not wrong:
            match = re.fullmatch(rb"tmp_entries=([0-9]{1,6})\n", log)
            require(match is not None)
            state.tmp_entries = int(match[1])
        require(strict_manifest(deck.copies, run / "lower") == lower)
        if wrong:
            require(not log and not (run / "wrong-upper/authored-canary.txt").exists()
                    and not (upper / "authored-canary.txt").exists())
        else:
            require(deck.copies.blob(upper / "authored-canary.txt", len(CANARY)) == CANARY)
        state.status = "pass"
        return state.tmp_entries
    finally:
        # Keep the existing container stop/removal safety order. Only storage
        # backing-file removal is performed after the flushed scenario record.
        try:
            transport.stop()
            if verified_identity is not None:
                ident, token = verified_identity
                require((transport.owned.id, transport.owned.token) == verified_identity)
                check_staged_case(run, state)
                state.removal = RemovalReceipt(ident, token, True, True,
                                               state.generation_identity, state.case_identity)
        except FAILURES as error:
            state.stop_error = error_number(error)
            raise


def bound_checkout(sha, reviewed_tree):
    entry = Path(__file__).absolute()
    engine = entry.parents[2]
    approved_build(deck, engine, sha, sha, reviewed_tree, reviewed_tree, ancestry=ANCESTRY)
    names = ("s5_stationary_mount_fixture.py", "s5_stationary.py", "s5_stationary_boundary.py",
             "s5_stationary_mountinfo.py", "s5_stationary_podman.py",
             "s5_mount_fixture_cleanup.py")
    deck.driver_receipt(engine, sha, engine / deck.ARD_PATH,
                        {f"tools/bench/{name}": entry.parent / name for name in names})


def scenarios(sha, cases):
    sha = sha if re.fullmatch(r"[a-f0-9]{40}", sha) else None
    print(json.dumps({"record": "scenarios", "sha": sha, "game": False,
                      "positive": cases["positive"].status, "negative": cases["negative"].status,
                      "tmp_direct_entries": cases["positive"].tmp_entries}), flush=True)


def recheck_container_absence(receipt):
    ident, token = receipt.container_id, receipt.label_token
    if not (re.fullmatch(r"[a-f0-9]{64}", ident) and re.fullmatch(r"[a-f0-9]{32}", token)):
        raise CleanupFailure(errno.EPERM, ".")
    exists = guard.run_podman("container", "exists", ident, timeout=5)
    if exists.returncode != 1:
        raise CleanupFailure(errno.EBUSY if exists.returncode == 0 else errno.EIO, ".")
    found = guard.run_podman("ps", "--all", "--no-trunc", "--quiet",
                             "--filter", f"label={guard.LABEL}={token}", timeout=5)
    if found.returncode != 0 or type(found.stdout) is not str:
        raise CleanupFailure(errno.EIO, ".")
    if found.stdout.strip():
        raise CleanupFailure(errno.EBUSY, ".")


def backing_cleanup(run, cases, work_entries):
    if run is None:
        return None, None
    for name, state in cases.items():
        if state.stop_error is not None:
            return state.stop_error, name
        if state.removal is None:
            # Unknown or unverified ownership never authorizes touching backing files.
            return errno.EPERM, name
    generation_identity = cases["positive"].generation_identity
    for name, state in cases.items():
        if state.generation_identity != generation_identity:
            return errno.ESTALE, name
        try:
            # No backing mutation at all unless both previous containers are gone.
            recheck_container_absence(state.removal)
        except FAILURES as error:
            return error_number(error), name
    for name, state in cases.items():
        try:
            recheck_container_absence(state.removal)
            work_entries[name] = cleanup_owned_fixture(run, run / name, removal=state.removal)
        except CleanupFailure as error:
            work_entries[name] = error.work_entries
            tail = error.relative_path
            return error_number(error), name if tail == "." else f"{name}/{tail}"
        except FAILURES as error:
            return error_number(error), name
    try:
        # Same staged device/inode and still empty, with an anchored parent fd.
        remove_empty_generation(DECK_TEST_ROOT, run, generation_identity=generation_identity)
    except FAILURES as error:
        return error_number(error), "."
    return None, None


def complete(run, cases, cleanup_error, relative_path, work_entries):
    passed = cleanup_error is None and all(state.status == "pass" for state in cases.values())
    print(json.dumps({"record": "cleanup", "status": "done" if cleanup_error is None else "failed",
                      "errno": cleanup_error, "relative_path": relative_path,
                      "work_entries": work_entries, "result": int(not passed),
                      "private_fixture_retained": run is not None and os.path.lexists(run)}),
          flush=True)
    return int(not passed)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--scratch-parent", required=True)
    cli.add_argument("--sha", required=True)
    cli.add_argument("--reviewed-tree", required=True)
    args = cli.parse_args(argv)
    run = None
    cases = {name: FixtureState() for name in ("positive", "negative")}
    work_entries = {name: None for name in cases}
    scenarios_emitted = False
    cleanup_error = relative_path = None
    try:
        # Check the literal before Path normalizes any path alias.
        require(args.scratch_parent == str(DECK_TEST_ROOT))
        bound_checkout(args.sha, args.reviewed_tree)
        lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        with locked_state(deck, SimpleNamespace(lock=lock)):
            try:
                private_parent(DECK_TEST_ROOT)
                guard.check_containers(deck.IMAGE)
                private_parent(DECK_TEST_ROOT)
                run = Path(tempfile.mkdtemp(prefix="S5-mount-fixture-", dir=DECK_TEST_ROOT))
                run_staged_cases(run, cases)
            except FAILURES:
                # The other scenario is explicitly reported not_run; do not
                # continue after an uncertain observation or container stop.
                pass
            scenarios(args.sha, cases)  # Must flush before any backing removal.
            scenarios_emitted = True
            cleanup_error, relative_path = backing_cleanup(run, cases, work_entries)
    except FAILURES as error:
        if not scenarios_emitted:
            scenarios(args.sha, cases)
        if run is not None:
            cleanup_error, relative_path = error_number(error), "."
    return complete(run, cases, cleanup_error, relative_path, work_entries)


if __name__ == "__main__":
    raise SystemExit(main())
