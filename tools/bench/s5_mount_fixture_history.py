"""Remove the two explicitly named leftovers of the M2 asset-free fixture."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from errno import EINVAL
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
from types import SimpleNamespace

import deck_check as deck
import deck_guard as guard
import s5_stationary_mount_fixture as fixture
from s5_stationary import Blocked
from s5_stationary_boundary import approved_build, locked_state
from s5_stationary_podman import require

M2 = "44801fdd849ded61e2218967c615694ed2580260"
NS = 10**9
CASE_NAMES = ("positive", "negative")
LIFECYCLES = (
    ("create", "init", "start", "attach", "died", "cleanup", "remove"),
    ("create", "init", "died", "cleanup", "remove"),
)
STAGED = {"lower", "modules", "store", "game-upper", "game-work", "fixture.log",
          "candidate.zip", "scenario.txt", "display-placeholder", "authority-placeholder"}


def emit(**record):
    print(json.dumps(record), flush=True)


def explicit_pair(positive, negative):
    a, b = Path(positive), Path(negative)
    require(a.parent == b.parent and a.parent.parent == fixture.DECK_TEST_ROOT
            and (a.name, b.name) == CASE_NAMES and positive == str(a) and negative == str(b)
            and re.fullmatch(r"S5-mount-fixture-[a-z0-9_]{8}", a.parent.name))
    return a.parent


def metadata(fd, name, device, *, directory, mode=None):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    require(info.st_uid == os.getuid() and info.st_dev == device
            and (stat.S_ISDIR(info.st_mode) if directory else
                 stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            and (mode is None or stat.S_IMODE(info.st_mode) == mode))
    return info


def identity(info):
    return info.st_dev, info.st_ino


@contextmanager
def directory(parent, name, device, mode=0o700):
    before = metadata(parent, name, device, directory=True, mode=mode)
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        require(identity(os.fstat(fd)) == identity(before))
        yield fd
    finally:
        os.close(fd)


def case_evidence(parent, name, device):
    with directory(parent, name, device) as case:
        names = set(os.listdir(case))
        if name == "positive":
            require(names == {"lower", "game-work"})
        else:
            require(names == STAGED | {"wrong-upper"})
            require(metadata(case, "fixture.log", device, directory=False).st_size == 0)
            for upper in ("game-upper", "wrong-upper"):
                with directory(case, upper, device) as fd:
                    require("authored-canary.txt" not in os.listdir(fd))
        with directory(case, "lower", device) as fd:
            require(os.listdir(fd) == ["authored-lower.txt"])
            lower = metadata(fd, "authored-lower.txt", device, directory=False)
            require(lower.st_size == len(b"authored-lower\n"))
            marker = os.open("authored-lower.txt", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                require(identity(os.fstat(marker)) == identity(lower)
                        and os.read(marker, 32) == b"authored-lower\n")
            finally:
                os.close(marker)
        with directory(case, "game-work", device) as fd:
            require(os.listdir(fd) == ["work"])
            work = metadata(fd, "work", device, directory=True, mode=0)
        return (identity(os.fstat(case)), lower.st_mtime_ns, work.st_mtime_ns)


def stamp(sec):
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def owned_events(evidence, end, podman):
    p, n = evidence
    begin = p[1] // NS
    require(type(end) is int and n[2] // NS < end <= begin + 30 and end <= time.time())
    response = podman("events", "--since", stamp(begin), "--until", stamp(end),
                      "--stream=false", "--filter", "type=container", "--filter",
                      f"label={guard.LABEL}", "--format", "json", timeout=8)
    require(response.returncode == 0 and len(response.stdout) <= 32 * 1024)
    rows = [json.loads(row) for row in response.stdout.splitlines()]
    require(len(rows) == sum(map(len, LIFECYCLES)))
    groups = []
    offset = 0
    last = -1
    for (_, lower, work), expected in zip(evidence, LIFECYCLES):
        group = rows[offset:offset + len(expected)]
        offset += len(group)
        ident = group[0].get("ID") if type(group[0]) is dict else None
        attrs = group[0].get("Attributes") if ident is not None else None
        token = attrs.get(guard.LABEL) if type(attrs) is dict else None
        name = group[0].get("Name") if ident is not None else None
        require(type(ident) is str and re.fullmatch("[0-9a-f]{64}", ident)
                and type(token) is str and re.fullmatch("[0-9a-f]{32}", token)
                and type(name) is str and bool(name))
        require(last < lower)
        for expected_status, event in zip(expected, group):
            require(type(event) is dict and event.get("Type") == "container"
                    and event.get("Image") == deck.IMAGE and event.get("ID") == ident
                    and event.get("Name") == name and event.get("Status") == expected_status
                    and type(event.get("Attributes")) is dict
                    and event["Attributes"].get(guard.LABEL) == token)
            event_ns = event.get("timeNano")
            require(type(event_ns) is int and last < event_ns < end * NS)
            last = event_ns
        created, initialized = group[0]["timeNano"], group[1]["timeNano"]
        require(lower <= created <= work <= initialized
                and initialized - lower <= 3 * NS)
        groups.append((ident, token))
    require(groups[0][0] != groups[1][0] and groups[0][1] != groups[1][1])
    return groups


def remove_absent(groups, podman):
    for ident, token in groups:
        require(podman("container", "exists", ident, timeout=5).returncode == 1)
        result = podman("ps", "--all", "--no-trunc", "--quiet", "--filter",
                        f"label={guard.LABEL}={token}", timeout=5)
        require(result.returncode == 0 and not result.stdout.strip())


def bound_checkout(sha, tree):
    entry = Path(__file__).absolute()
    engine = entry.parents[2]
    approved_build(deck, engine, sha, sha, tree, tree, ancestry=M2)
    require(deck.output("git", "--no-replace-objects", "-C", str(engine),
                        "rev-parse", sha + "^1") == M2)
    fixture.bound_checkout(sha, tree)
    names = (entry.name, "s5_mount_fixture_cleanup.py")
    deck.driver_receipt(engine, sha, engine / deck.ARD_PATH,
                        {f"tools/bench/{name}": entry.parent / name for name in names})


def remove_prior(parent, end, *, podman, cleanup, make_receipt, remove_generation):
    fixture.private_parent(fixture.DECK_TEST_ROOT)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root = os.open(fixture.DECK_TEST_ROOT, flags)
    try:
        device = os.fstat(root).st_dev
        with directory(root, parent.name, device) as run:
            generation_id = identity(os.fstat(run))
            require(set(os.listdir(run)) == set(CASE_NAMES))
            evidence = [case_evidence(run, name, device) for name in CASE_NAMES]
            groups = owned_events(evidence, end, podman)
            remove_absent(groups, podman)
            require(identity(parent.lstat()) == generation_id
                    and evidence == [case_evidence(run, name, device) for name in CASE_NAMES])
            for name, expected, (ident, token) in zip(CASE_NAMES, evidence, groups):
                remove_absent([(ident, token)], podman)
                require(identity(parent.lstat()) == generation_id
                        and case_evidence(run, name, device) == expected
                        and identity(os.stat(name, dir_fd=run, follow_symlinks=False)) == expected[0])
                count = cleanup(parent, parent / name, removal=make_receipt(
                    container_id=ident, label_token=token, ownership_verified=True,
                    absent_after_removal=True, generation_identity=generation_id,
                    case_identity=expected[0]))
                emit(record="historical_case_cleanup", case=name, work_entries=count, result=0)
            remove_generation(fixture.DECK_TEST_ROOT, parent, generation_identity=generation_id)
    finally:
        os.close(root)


def main(argv=None):
    from s5_mount_fixture_cleanup import (
        cleanup_owned_fixture, CleanupFailure, RemovalReceipt, remove_empty_generation,
    )

    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--positive", required=True)
    cli.add_argument("--negative", required=True)
    cli.add_argument("--event-end-epoch", required=True, type=int)
    cli.add_argument("--sha", required=True)
    cli.add_argument("--reviewed-tree", required=True)
    args = cli.parse_args(argv)
    try:
        parent = explicit_pair(args.positive, args.negative)
        bound_checkout(args.sha, args.reviewed_tree)
        lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        with locked_state(deck, SimpleNamespace(lock=lock)):
            guard.require_rootless(timeout=5)
            guard.check_containers(deck.IMAGE)
            remove_prior(parent, args.event_end_epoch, podman=guard.run_podman,
                         cleanup=cleanup_owned_fixture, make_receipt=RemovalReceipt,
                         remove_generation=remove_empty_generation)
    except CleanupFailure as e:
        emit(record="historical_cleanup", cleanup="failed", errno=e.errno,
             relative_path=e.relative_path, result=1)
        return 1
    except (Blocked, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as e:
        emit(record="historical_cleanup", cleanup="failed", errno=getattr(e, "errno", None) or EINVAL,
             relative_path=".", result=1)
        return 1
    emit(record="historical_cleanup", cleanup="done", errno=None, relative_path=None, result=0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
