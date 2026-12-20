"""Asset-free positive/negative check of the tracked S5 mount verifier only."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace

import deck_check as deck
import deck_guard as guard
from s5_stationary import Blocked, Result
from s5_stationary_boundary import (
    approved_build, checked_container_options, locked_state, prepare_overlay, strict_manifest,
)
from s5_stationary_mountinfo import OverlayUpperMismatch, mount_rows
from s5_stationary_podman import RootlessOwnedTransport, process_snapshot, require, verify_owned_mounts


ANCESTRY = "1c23abe170a1936137de151ba1fc99518ea766e3"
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
                 snapshot=process_snapshot):
    upper = fixture_inputs(run)
    argv, verify = fixture_options(run, wrong=wrong)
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
                child = transport.launch(argv, log=stream, deadline=deadline, verify=verify,
                                         install=run / "lower", run=run)
            except Blocked as error:
                require(wrong and type(error) is OverlayUpperMismatch and not attached
                        and observed_upper == str(run / "wrong-upper"))
            else:
                require(not wrong and attached and observed_upper == str(upper))
                remaining = deadline - time.monotonic()
                require(remaining > 0 and child.wait(timeout=remaining) == 0)
    finally:
        transport.stop()

    require(strict_manifest(deck.copies, run / "lower") == lower)
    log = deck.copies.blob(log_path, 256)
    if wrong:
        require(not log and not (run / "wrong-upper/authored-canary.txt").exists()
                and not (upper / "authored-canary.txt").exists())
        return None
    require(deck.copies.blob(upper / "authored-canary.txt", len(CANARY)) == CANARY)
    match = re.fullmatch(rb"tmp_entries=([0-9]{1,6})\n", log)
    require(match is not None)
    return int(match[1])


def bound_checkout(sha, reviewed_tree):
    entry = Path(__file__).absolute()
    engine = entry.parents[2]
    approved_build(deck, engine, sha, sha, reviewed_tree, reviewed_tree, ancestry=ANCESTRY)
    names = ("s5_stationary_mount_fixture.py", "s5_stationary.py", "s5_stationary_boundary.py",
             "s5_stationary_mountinfo.py", "s5_stationary_podman.py")
    deck.driver_receipt(engine, sha, engine / deck.ARD_PATH,
                        {f"tools/bench/{name}": entry.parent / name for name in names})


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--scratch-parent", required=True)
    cli.add_argument("--sha", required=True)
    cli.add_argument("--reviewed-tree", required=True)
    args = cli.parse_args(argv)
    run = None
    try:
        # Check the literal before Path normalizes any path alias.
        require(args.scratch_parent == str(DECK_TEST_ROOT))
        bound_checkout(args.sha, args.reviewed_tree)
        lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        with locked_state(deck, SimpleNamespace(lock=lock)):
            private_parent(DECK_TEST_ROOT)
            guard.check_containers(deck.IMAGE)
            private_parent(DECK_TEST_ROOT)
            run = Path(tempfile.mkdtemp(prefix="S5-mount-fixture-", dir=DECK_TEST_ROOT))
            for name in ("positive", "negative"):
                (run / name).mkdir(mode=0o700)
            tmp_entries = fixture_case(run / "positive", wrong=False)
            fixture_case(run / "negative", wrong=True)
            shutil.rmtree(run)
            require(not os.path.lexists(run))
    except (Blocked, guard.Blocked, OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt):
        # Keep a failed private fixture for Deck-local diagnosis rather than
        # deleting container backing after an unverified cleanup.
        print(json.dumps({"result": 1, "game": False,
                          "private_fixture_retained": run is not None and os.path.lexists(run)}))
        return 1
    print(json.dumps({"result": 0, "sha": args.sha, "game": False,
                      "positive": True, "wrong_upper_refused_before_attach": True,
                      "tmp_direct_entries": tmp_entries, "cleanup": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
