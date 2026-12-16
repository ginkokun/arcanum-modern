#!/usr/bin/env python3
"""S5: exactly two planned, no-input runs of the native bench scenario."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import stat
import subprocess as sp
import sys
import time
from zipfile import BadZipFile, ZipFile

BENCH = Path(__file__).absolute().parent
# The ard entry point starts Python in isolated mode; only these checkout
# modules should be imported from the project.
if __name__ == "__main__":
    sys.path.insert(0, str(BENCH))

import deck_copy_tree as copies
import deck_guard as guard
import deck_scenario as scenario
import deck_world_log as world
from deck_guard import (APPROVED_FIXTURE, Blocked, OwnedContainer, UNSAFE, attach_podman, check_containers,
                        check_fixture_receipt, check_install_receipt, check_paths, need)

ACTIONS = BENCH / "deck_check_actions.json"
ACTION_PATH = "tools/bench/deck_check_actions.json"
ARD_PATH = "tools/deck/ard"
SOURCE_FILES = {
    "tools/bench/deck_check.py": Path(__file__).absolute(),
    "tools/bench/deck_copy_tree.py": Path(copies.__file__).absolute(),
    "tools/world-updates/package.py": copies.PACKAGE_TOOL,
    "tools/bench/deck_guard.py": Path(guard.__file__).absolute(),
    "tools/bench/deck_scenario.py": Path(scenario.__file__).absolute(),
    "tools/bench/deck_world_log.py": Path(world.__file__).absolute(),
    ACTION_PATH: ACTIONS,
}
IMAGE = "localhost/arcanum-deck-route-sdk:b5826da"
EXIT = {"matched_repeat": 0, "preflight_only": 0, "invalid": 1, "valid_observation_mismatch": 3}
ALIGNMENT_EXIT = {"align_reached": 4, "align_stopped": 5, "invalid": 6, "preflight_only": 7}
RUNS = 2
BUDGET = 600
MARKER = "modern-ui/tutorial/dismissed-v1"
SCENARIO_PATH = "/run/bench-scenario"
START = """unzip -oq /run/candidate.zip -d /game
test ! -L modern-ui
test ! -L modern-ui/tutorial
mkdir -p modern-ui/tutorial
for path in modern-ui/graphics.ini modern-ui/settings.ini modern-ui/save-directory.txt modern-ui/tutorial/dismissed-v1; do
    test ! -L "$path"
    test ! -e "$path" || test -f "$path"
done
printf '%s\n' Mode=1 Width=1720 Height=720 Logos=0 Intro=0 > modern-ui/graphics.ini
printf '%s\n' SkipMapGeneration=1 graphics.mode=hd FollowCamera=0 > modern-ui/settings.ini
printf '%s' /private/modules > modern-ui/save-directory.txt
: > modern-ui/tutorial/dismissed-v1
exec /game/arcanum-modern --renaissance-launcher"""


def output(*args, timeout=10):
    return sp.check_output(args, text=True, timeout=timeout, stderr=sp.DEVNULL).strip()


def describe(error):
    return str(error) if isinstance(error, (Blocked, ValueError)) else type(error).__name__


def stream_digest(stream):
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def digest(path):
    with Path(path).open("rb") as stream:
        return stream_digest(stream)


def tree_fingerprint(root, *, require_content=False):
    """Do not read game assets: compare directory metadata, including link entries."""
    rows = []
    has_content = False
    for path in sorted(Path(root).rglob("*")):
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode), "a test input contains links or special files")
        has_content |= stat.S_ISREG(info.st_mode) and info.st_size > 0
        rows.append(f"{path.relative_to(root)}\0{info.st_mode}\0{info.st_size}\0{info.st_mtime_ns}")
    need(not require_content or has_content, "--store has no nonempty regular file")
    return hashlib.sha256("\n".join(rows).encode("utf-8", "surrogateescape")).hexdigest()


def pack_store_fingerprint(root):
    need(root is not None, "--store is required for HD Deck runs")
    need(root.is_dir() and not root.is_symlink(), "--store is not a directory")
    return tree_fingerprint(root, require_content=True)


def require_same_pack_store(root, expected):
    try:
        actual = pack_store_fingerprint(root)
    except (OSError, ValueError, Blocked) as error:
        raise Blocked("pack store missing or changed since preflight") from error
    need(actual == expected, "pack store missing or changed since preflight")


def checked_sha(engine, sha):
    need(re.fullmatch(r"[a-f0-9]{40}", sha), "--sha needs a complete Git SHA")
    need(output("git", "-C", str(engine), "rev-parse", "HEAD") == sha, "wrong engine checkout")
    need(not output("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(engine),
                    "status", "--porcelain", "--untracked-files=no"), "engine checkout has local changes")


def driver_receipt(engine, sha, ard_entry, extras=None):
    """Bind the driver, launched entry point, helpers, and action bytes to the engine SHA."""
    need(BENCH == engine / "tools/bench" and ard_entry is not None
         and ard_entry.absolute() == engine / ARD_PATH, "run ard from the exact pinned engine checkout")
    files = SOURCE_FILES | {ARD_PATH: ard_entry.absolute()} | (extras or {})
    hashes, actions = {}, None
    for name, path in files.items():
        need(path == engine / name and path.resolve(strict=True) == path and path.is_file(),
             "driver source is not the tracked checkout path: " + name)
        expected = sp.check_output(["git", "--no-replace-objects", "-C", str(engine),
                                    "cat-file", "blob", f"{sha}:{name}"], stderr=sp.DEVNULL, timeout=10)
        need(len(expected) <= 1024 * 1024 and path.stat().st_size == len(expected)
             and path.read_bytes() == expected, "driver source differs from pinned SHA: " + name)
        hashes[name] = hashlib.sha256(expected).hexdigest()
        if name == ACTION_PATH:
            actions = expected
    return hashes, actions


def connection():
    """Only reuse the invoking local session's SDL connection inputs."""
    display = os.environ.get("DISPLAY", "")
    match = re.fullmatch(r":([0-9]{1,5})(?:\.0)?", display)
    need(match, "expected the invoking local X11 display; no other display will be searched")
    sock = Path("/tmp/.X11-unix") / ("X" + match[1])
    raw = os.environ.get("XAUTHORITY", "")
    need(raw and Path(raw).is_absolute(), "invoking session has no absolute XAUTHORITY")
    auth = Path(raw).resolve(strict=True)
    identity = auth.stat()
    endpoint = sock.lstat()
    need(stat.S_ISREG(identity.st_mode) and identity.st_uid == os.getuid()
         and not (identity.st_mode & 0o077) and not UNSAFE.search(str(auth)),
         "expected a private, same-owner X authorization file")
    need(stat.S_ISSOCK(endpoint.st_mode), "invoking X11 endpoint is not a local socket")
    return display, sock, auth, (endpoint.st_dev, endpoint.st_ino, identity.st_dev, identity.st_ino,
                                 identity.st_mtime_ns, identity.st_size)


def verify_zip(package, binary, sha):
    expected = digest(binary)
    with ZipFile(package) as archive:
        seen = set()
        entries = archive.infolist()
        need(len(entries) <= 12000 and sum(m.file_size for m in entries) <= 2 * 1024**3, "bench ZIP exceeds size limits")
        for member in entries:
            name = member.filename.rstrip("/")
            parts = name.split("/")
            perms = (member.external_attr >> 16) & 0xFFFF
            need(member.orig_filename == member.filename and name and not any(p in ("", ".", "..") for p in parts) and "\\" not in name
                 and name not in seen and not stat.S_ISLNK(perms) and not UNSAFE.search(name)
                 and (parts[0] == "ArcanumModern" or name in
                      ("arcanum-modern", "renaissance-launcher", "Play Arcanum Renaissance.sh")
                      or parts[0] == "modern-ui"), "unsafe or unexpected package member")
            seen.add(name)
        manifest = "ArcanumModern/manifest.json"
        need(manifest in seen and "arcanum-modern" in seen and archive.getinfo(manifest).file_size <= 2 * 1024**2,
             "bench ZIP is missing required engine metadata")
        meta = scenario.decode(archive.read(manifest))
        need(meta.get("revision") == sha and meta.get("working_tree_modified") is False
             and meta.get("includes_game_data") is False, "bench ZIP provenance mismatch")
        inventory = meta.get("sha256")
        need(type(inventory) is dict and inventory.keys() == seen - {manifest},
             "bench ZIP differs from its manifest")
        for path, want in inventory.items():
            with archive.open(path) as stream:
                actual = stream_digest(stream)
            need(actual == want, "bench ZIP member digest mismatch")
        packaged = inventory["arcanum-modern"]
    need(packaged == expected, "packaged engine differs from the bench build")
    names = {line.split()[-1] for line in output("nm", "--defined-only", str(binary), timeout=30).splitlines()
             if len(line.split()) >= 3}
    need({"bench_scenario_arm", "bench_scenario_event", "bench_scenario_graphics", "scroll_bench_steps",
          "scroll_bench_step"} <= names, "bench executable does not expose the native alignment scenario")
    return expected


def fixture_valid(root):
    manifest = root / "SHA256SUMS"
    need(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size <= 1024 * 1024
         and digest(manifest) == APPROVED_FIXTURE, "unapproved save fixture manifest")
    check_fixture_receipt(root)
    need(sp.run(["sha256sum", "--quiet", "-c", str(manifest)], cwd=root, stdout=sp.DEVNULL,
                stderr=sp.DEVNULL, timeout=30).returncode == 0, "save fixture digest mismatch")


def require_ac():
    need(Path("/sys/class/power_supply/ACAD/online").read_text().strip() == "1", "not on AC power")


def preflight(args, *, spec=None, extras=None):
    pack_store = pack_store_fingerprint(args.store)
    checked_sha(args.engine, args.sha)
    driver_args = (args.engine, args.sha, args.ard_entry)
    driver_hashes, actions = driver_receipt(*driver_args, extras=extras) if extras else driver_receipt(*driver_args)
    check_install_receipt(args.install, args.protected)
    tree_fingerprint(args.install)  # Reject links before overlay extraction.
    fixture_valid(args.fixture)
    _, _, module, _, _ = copies.fixture(args.fixture, APPROVED_FIXTURE)
    if spec is None:
        spec = scenario.alignment_plan() if args.align_evidence_only else scenario.plan(actions)
    package = args.engine / "dist/bench" / args.sha / "ArcanumModern-linux-x64.zip"
    binary = args.engine / "build/linux-x64-bench/arcanum-ce"
    need(package.is_file() and binary.is_file() and not package.is_symlink() and not binary.is_symlink(),
         "exact build and package are required")
    package_hash = digest(package)
    engine_hash = verify_zip(package, binary, args.sha)
    need(package_hash == digest(package), "bench package changed during verification")
    overlays = copies.check_overlay(args.install, package, package_hash)
    _, _, active = copies.approved_sources(args.install, module)
    require_ac()
    conn = connection()
    check_containers(IMAGE)
    return spec, package, conn, {"engine_sha": args.sha, "engine_binary_sha256": engine_hash,
                                  "package_sha256": package_hash, "scenario_sha256": spec.digest,
                                  "driver_sources_sha256": driver_hashes, "podman_rootless": True,
                                  "fixture_manifest_sha256": APPROVED_FIXTURE, "fixture_marker": MARKER,
                                  "active_worldupdate_packages": active, "matching_worldupdate_overlay_members": overlays,
                                  "pack_store_metadata_sha256": pack_store}


def container_options(args, number, run, package, conn):
    display, sock, auth, _ = conn
    opts = ["--name", f"mrv796-s5-{os.getpid()}-{number}", "--init", "--pull=never", "--network=none",
            "--cpus", "6", "--memory", "8g", "--hostname", os.uname().nodename]
    env = [f"DISPLAY={display}", "XAUTHORITY=/run/host-xauth", "SDL_VIDEO_DRIVER=x11",
           "SDL_AUDIO_DRIVER=dummy", "SDL_RENDER_DRIVER=software", "SDL_EVENT_LOGGING=0",
           "SDL_LOGGING=app=verbose,*=info", "LD_LIBRARY_PATH=/game/ArcanumModern/lib",
           f"ARC_BENCH_SCENARIO={SCENARIO_PATH}"]
    mounts = [f"{sock}:{sock}:ro", f"{auth}:/run/host-xauth:ro", f"{args.install}:/game:O",
              f"{run / 'modules'}:/private/modules:rw", f"{package}:/run/candidate.zip:ro",
              f"{run / 'scenario.txt'}:{SCENARIO_PATH}:ro"]
    mounts.append(f"{args.store}:/store:ro")
    env += ["ARC_HD_STORE=/store", "ARC_HD_STATIC=1", "ARC_HD_ACTOR=1"]
    for entry in env:
        opts += ["--env", entry]
    for entry in mounts:
        opts += ["--volume", entry]
    return [*opts, "--workdir", "/game", IMAGE, "bash", "-euc", START]


def stop_signal(signum, _):
    raise Blocked(f"interrupted by signal {signum}")


@contextmanager
def finish_cleanup():
    names = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = [signal.signal(name, signal.SIG_IGN) for name in names]
    try:
        yield
    finally:
        for name, old in zip(names, previous, strict=True):
            signal.signal(name, old)


def await_engine(child, log_path, evidence, deadline):
    with log_path.open("rb") as log:
        while True:
            status = child.poll()
            while data := log.read(65536):
                need(time.monotonic() < deadline, "scenario time budget exceeded")
                evidence.feed(data)
            if status is not None:
                need(time.monotonic() < deadline, "scenario time budget exceeded")
                evidence.finish(status)
                return
            need(time.monotonic() < deadline, "scenario time budget exceeded")
            time.sleep(0.05)


def blocker(record, layer, message):
    record.setdefault("failures", []).append({"layer": layer, "reason": message})
    if record.get("problem") is None:
        record["problem"] = message


def late_exit(path):
    """Observe only a well-formed terminal row; never replay invalid actions."""
    if not path.is_file() or path.stat().st_size > scenario.MAX_LOG:
        return None
    found = None
    with path.open("rb") as stream:
        while line := stream.readline(scenario.MAX_LINE + 1):
            if not line.endswith(b"\n") or len(line) > scenario.MAX_LINE:
                return None
            if line.startswith(scenario.PREFIX):
                try:
                    row = scenario.decode(line[len(scenario.PREFIX):])
                    if row.get("event") == "exit":
                        scenario.validate_exit(row)
                        if found is not None:
                            return None
                        found = row
                except ValueError:
                    return None
    return found


def observe_exit(record, private_log):
    if "engine_exit" not in record and record.get("own_stop_requested"):
        if (row := late_exit(private_log)) is not None:
            # This scan cannot attest identity or a still-active alignment. Keep
            # terminal status and counters, not the unverified route diagnostic.
            if row.pop("align_mismatch", None) is not None:
                record["align_mismatch_provenance"] = "not_retained_unverified_late_exit"
            record["engine_exit"] = row
            record["engine_exit_observed"] = "after_driver_stop_request"
    row = record.get("engine_exit")
    if row and row["reason"] == "unexpected_input_or_close":
        if record["engine_exit_observed"] == "after_driver_stop_request":
            record["termination_class"] = "unattributed_after_driver_stop_request"
        elif row["keyboard"] or row["mouse_buttons"]:
            record["termination_class"] = "engine_counted_keyboard_or_mouse_button_before_driver_stop"
        else:
            record["termination_class"] = "unattributed_before_driver_stop_zero_counted_keys_and_buttons"


def launch(args, number, spec, package, conn, record, deadline, package_sha, store_sha):
    run = args.out / f"run-{number}"
    owned, child = OwnedContainer(), None
    private_log = run / "engine.private.log"
    evidence = scenario.Receipt(spec, args.sha, record)
    started = time.time_ns() // 10**9
    try:
        run.mkdir(mode=0o700)
        shutil.copytree(args.fixture / "modules", run / "modules", symlinks=True)
        shutil.copyfile(args.fixture / "SHA256SUMS", run / "SHA256SUMS")
        fixture_valid(run)
        copies.fixture(run, APPROVED_FIXTURE)
        (run / "scenario.txt").write_bytes(spec.content)
        with private_log.open("xb") as log:
            need(time.monotonic() < deadline, "no remaining scenario time budget")
            require_ac()
            need(connection() == conn, "invoking display connection changed")
            options = container_options(args, number, run, package, conn)
            require_same_pack_store(args.store, store_sha)
            ident = owned.create(options, deadline)
            record["container_created"] = True
            need(time.monotonic() < deadline, "creation used the remaining scenario time budget")
            child = attach_podman(ident, log)
            await_engine(child, private_log, evidence, deadline)
            verified = "alignment_exit_verified" if spec.alignment_evidence else "scenario_exit_verified"
        record[verified] = True
    except BaseException as error:
        if spec.alignment_evidence and "alignment_stop" in record:
            blocker(record, "alignment", "engine stopped: " + record["alignment_stop"])
        blocker(record, "scenario", describe(error))
    else:
        if spec.alignment_evidence and "alignment_stop" in record:
            blocker(record, "alignment", "engine stopped: " + record["alignment_stop"])
    finally:
        with finish_cleanup():
            if owned.attempted and not any(record.get(k) for k in ("scenario_exit_verified", "alignment_exit_verified")):
                record["own_stop_requested"] = True
                record["own_stop_before_terminal_read"] = "engine_exit" not in record
            try:
                owned.cleanup()
                if owned.attempted:
                    record["cleanup"] = "verified"
            except Exception as error:
                record["cleanup"] = "failed"
                record["cleanup_problem"] = describe(error)
                blocker(record, "cleanup", record["cleanup_problem"])
            if child:
                try:
                    record["process_exit"] = child.wait(timeout=30)
                except Exception:
                    record["cleanup_problem"] = "own attach client did not exit"
                    blocker(record, "cleanup", record["cleanup_problem"])
                    try:
                        child.kill()  # The local Podman attach client, never another container.
                        child.wait(timeout=5)
                    except (OSError, sp.SubprocessError):
                        record["cleanup"] = "failed"
    finished = time.time_ns() // 10**9
    record["attempt_interval"] = {"start_epoch_s": started, "end_epoch_s": finished}
    try:
        observe_exit(record, private_log)
    except OSError:
        record["terminal_observation_unavailable"] = True
    # Keep copy evidence even when execution or cleanup already failed. A
    # matching inventory cannot turn a still-running container into a valid run.
    record["copy_tree"] = copies.verify(args.fixture, run, args.install, package, package_sha,
                                        started, finished, APPROVED_FIXTURE)
    if not record["copy_tree"]["valid"]:
        blocker(record, "copy_tree", record["copy_tree"]["reason"])


def verify_inputs(args, report, original_install, record):
    checks = [
        ("install_unchanged", lambda: tree_fingerprint(args.install) == original_install, "test install changed"),
        ("original_fixture_verified", lambda: copies.fixture(args.fixture, APPROVED_FIXTURE) is not None,
         "original fixture changed"),
    ]
    for name, check, reason in checks:
        try:
            ok = check()
        except (OSError, ValueError, Blocked):
            ok = False
        report[name] = ok
        if not ok:
            blocker(record, "source_integrity", reason)
    verify_pack_store(args, report, record)


def verify_pack_store(args, report, record):
    try:
        require_same_pack_store(args.store, report["identity"]["pack_store_metadata_sha256"])
        unchanged = True
    except (OSError, ValueError, Blocked):
        unchanged = False
    report["pack_store_unchanged"] = unchanged
    if not unchanged:
        blocker(record, "source_integrity", "pack store changed")


def snapshot_candidate(args, report, package):
    snapshot = args.out / "candidate.zip"
    with package.open("rb") as source, snapshot.open("xb") as target:
        shutil.copyfileobj(source, target)
    package_sha = report["identity"]["package_sha256"]
    need(digest(snapshot) == package_sha, "bench package changed before snapshot")
    return snapshot, package_sha, tree_fingerprint(args.install)


def device_runs(args, report, spec, package, conn):
    need(not spec.alignment_evidence, "alignment evidence is not an S5 run")
    deadline = time.monotonic() + args.budget_s
    snapshot, package_sha, original_install = snapshot_candidate(args, report, package)
    for number in range(1, RUNS + 1):
        need(digest(snapshot) == package_sha, "private bench snapshot changed")
        need(time.monotonic() < deadline, "scenario time budget exceeded")
        record = {"steps": [], "problem": None, "cleanup": "not needed", "container_created": False,
                  "scenario_exit_verified": False, "player_quit": False}
        report["runs"].append(record)
        launch(args, number, spec, snapshot, conn, record, deadline, package_sha,
               report["identity"]["pack_store_metadata_sha256"])
        verify_inputs(args, report, original_install, record)
        if record["problem"] is not None or not record["scenario_exit_verified"] or record["cleanup"] != "verified":
            report["blocker"] = record["problem"] or "stop at first invalid run"
            return
    need(time.monotonic() < deadline, "scenario time budget exceeded")
    different = scenario.compare(*report["runs"])
    report["repeat_mismatches"] = different
    report["observation_valid"] = True
    report["outcome"] = "valid_observation_mismatch" if different else "matched_repeat"
    report["success"] = not different


def alignment_home():
    # The OS account, never HOME or an ard environment/config override.
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


@contextmanager
def run_lock(args):
    if not args.align_evidence_only:
        with args.lock.open("rb") as lock:
            yield lock, None
        return
    with canonical_run_lock(args) as opened:
        yield opened


@contextmanager
def canonical_run_lock(args):
    home = alignment_home()
    components = ("Games", "Arcanum-dev", "state")
    canonical = home.joinpath(*components, "heavy.lock")
    need(home.is_absolute() and home.resolve() == home and args.lock == canonical,
         "alignment diagnostic requires the canonical ard heavy.lock")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    state = os.open(home, flags)
    try:
        for folder in ("", *components):
            if folder:
                subdir = os.open(folder, flags, dir_fd=state)
                os.close(state)
                state = subdir
            meta = os.fstat(state)
            need(meta.st_uid == os.getuid() and meta.st_mode & 0o022 == 0,
                 "unowned or writable canonical alignment state")
        lock = os.open(canonical.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=state)
        with os.fdopen(lock, "rb") as stream:
            info = os.fstat(stream.fileno())
            need(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                 and info.st_nlink == 1 and info.st_mode & 0o022 == 0,
                 "invalid canonical alignment lock")
            yield stream, state
    finally:
        os.close(state)


def alignment_attempt_slot(args, state, store_sha, *, reserve=False):
    """Call under the canonical heavy lock; a reserved attempt is never reused."""
    need(state is not None and re.fullmatch(r"[a-f0-9]{40}", args.sha), "alignment reservation needs full build SHA")
    marker = args.lock.with_name(f".s5-align-attempt-{args.sha}")
    protected = [Path(p).resolve() for p in args.protected]
    inputs = [p for p in (args.engine, args.install, args.fixture, args.store, args.out) if p is not None]
    need(not any(guard.overlaps(marker, p) for p in protected + inputs), "unsafe alignment reservation location")
    need(not guard.mount_source(marker.parent).startswith("/dev/mmcblk"), "alignment state is on SD/MMC")
    try:
        os.stat(marker.name, dir_fd=state, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise Blocked("alignment diagnostic already attempted for this build")
    if reserve:
        require_same_pack_store(args.store, store_sha)
        fd = os.open(marker.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=state)
        with os.fdopen(fd, "wb") as stream:
            stream.write((args.sha + "\n").encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(state)


def alignment_run(args, report, spec, package, conn):
    need(spec.alignment_evidence, "S5 plan cannot be used for alignment evidence")
    deadline = time.monotonic() + args.budget_s
    snapshot, package_sha, original_install = snapshot_candidate(args, report, package)
    need(time.monotonic() < deadline, "scenario time budget exceeded")
    record = {"steps": [], "problem": None, "cleanup": "not needed", "container_created": False,
              "alignment_exit_verified": False, "player_quit": False}
    report["run"] = record
    launch(args, 1, spec, snapshot, conn, record, deadline, package_sha,
           report["identity"]["pack_store_metadata_sha256"])
    verify_inputs(args, report, original_install, record)
    stopped = "alignment_stop" in record
    only_alignment = [item["layer"] for item in record.get("failures", [])] == (["alignment"] if stopped else [])
    if (record["alignment_exit_verified"] and record["cleanup"] == "verified" and record["copy_tree"]["valid"]
            and not record["steps"] and only_alignment
            and (stopped or tuple(record.get("aligned_origin", ())) == spec.start)):
        report["outcome"] = "align_stopped" if stopped else "align_reached"
    else:
        report["blocker"] = record["problem"] or "alignment diagnostic did not complete with verified cleanup"


def retained_copy(args):
    result = {"mode": "verify_retained_copy", "launch_allowed": False, "success": False}
    try:
        need(not args.preflight_only and args.out is None and all(x is not None for x in
             (args.retained_copy, args.artifact, args.artifact_sha256, args.started, args.finished)),
             "standalone verifier requires retained copy, verified archive and attempt interval only")
        selected = {k: getattr(args, k).absolute() for k in ("engine", "fixture", "install", "retained_copy", "artifact", "lock")}
        need(all(p.resolve(strict=True) == p for p in selected.values()), "linked retained-copy input path")
        protected = [Path(p).resolve(strict=True) for p in args.protected]
        roots = {k: selected[k] for k in ("install", "fixture", "retained_copy")}
        for name, p in selected.items():
            need(protected and not any(guard.overlaps(p, root) for root in protected),
                 "verifier input overlaps protected source")
            need(all(name == k or not guard.overlaps(p, root) for k, root in roots.items()),
                 "retained-copy inputs must be independently located")
        lock = selected["lock"]
        need(stat.S_ISREG(lock.lstat().st_mode) and lock.lstat().st_nlink == 1, "invalid verifier lock")
        with lock.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            engine = selected["engine"]
            checked_sha(engine, args.sha)
            driver_receipt(engine, args.sha, args.ard_entry)
            check_install_receipt(selected["install"], protected)
            for path in roots.values():
                need(not guard.mount_source(path).startswith("/dev/mmcblk"), "verifier input is on SD/MMC")
            result["copy_tree"] = copies.verify(selected["fixture"], selected["retained_copy"],
                                               selected["install"], selected["artifact"], args.artifact_sha256,
                                               args.started, args.finished, APPROVED_FIXTURE, historical=True)
            result["success"] = result["copy_tree"]["valid"]
    except (OSError, ValueError, Blocked, BadZipFile, sp.SubprocessError) as error:
        result["blocker"] = describe(error)
    print(json.dumps(result))
    return 0 if result["success"] else 1


def welcome_refusal(args):
    # Kept as a separate read-only diagnostic; it must not start S5 or send.
    result = {"outcome": "blocked", "mode": "welcome_probe_only",
              "reason": "no independently owned device display", "input_sent": False,
              "game_started": False, "launch_allowed": False, "cleanup": "not needed",
              "normal_quit": False, "success": False}
    if args.preflight_only:
        from deck_ingress import symbol_table
        try:
            engine = args.engine.resolve(strict=True)
            checked_sha(engine, args.sha)
            binary = engine / "build/linux-x64-bench/arcanum-ce"
            symbols = symbol_table(binary)
            result.update(engine_sha=args.sha, engine_binary_sha256=digest(binary),
                          probe_symbols=sorted(symbols), symbol_status="present")
        except (Blocked, OSError, ValueError, sp.SubprocessError) as error:
            result.update(symbol_status="blocked", symbol_error=describe(error))
    print(json.dumps(result))
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scenario-only", action="store_true", help="native scenario; never send input")
    mode.add_argument("--align-evidence-only", action="store_true", help="one native alignment diagnostic, no measurements")
    mode.add_argument("--verify-retained-copy", action="store_true", help="read-only check of retained S5 copy")
    mode.add_argument("--welcome-probe-only", action="store_true", help="blocked; optional static ABI check")
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--ard-entry", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--protected", action="append", default=[])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--retained-copy", type=Path)
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--artifact-sha256")
    parser.add_argument("--started", type=int, help="independently observed attempt start, Unix seconds")
    parser.add_argument("--finished", type=int, help="independently observed attempt end, Unix seconds")
    parser.add_argument("--runs", type=int, choices=(RUNS,))
    parser.add_argument("--budget-s", type=int, default=BUDGET)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    if args.align_evidence_only and args.runs is not None:
        parser.error("--align-evidence-only does not take --runs")
    if args.welcome_probe_only:
        return welcome_refusal(args)
    if args.verify_retained_copy:
        return retained_copy(args)
    if args.out is None or any(x is not None for x in (args.retained_copy, args.artifact, args.artifact_sha256,
                                                       args.started, args.finished)):
        parser.error("scenario mode requires --out and no retained-copy inputs")
    os.umask(0o077)
    report = {"scope": "in-engine scenario, no input", "identity": None, "runs": [],
              "repeat_mismatches": None, "blocker": None, "outcome": "invalid",
              "observation_valid": False, "success": False, "frame_time": "N/A",
              "pack_lookups": "N/A", "sampled_draws": "N/A",
              "asset_telemetry_note": "native S5 reports presents and their fallback reasons, not pack lookups or draw sampling"}
    if args.align_evidence_only:
        report = {"scope": "native alignment evidence only; not S5", "identity": None,
                  "steps": [], "run": None, "blocker": None, "outcome": "invalid"}
    created = False
    previous = {name: signal.signal(name, stop_signal) for name in (signal.SIGTERM, signal.SIGHUP)}
    try:
        need(0 < args.budget_s <= BUDGET, "invalid budget")
        inputs = {name: getattr(args, name) for name in ("engine", "fixture", "install", "store")}
        args.out, inputs, args.lock = check_paths(args.out, inputs | {"tool": BENCH.parents[1]}, args.lock, args.protected)
        for key in ("engine", "fixture", "install", "store"):
            setattr(args, key, inputs.get(key))
        with run_lock(args) as (lock, state):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise Blocked("another heavy job holds the lock") from error
            spec, package, conn, report["identity"] = preflight(args)
            store_sha = report["identity"]["pack_store_metadata_sha256"]
            if args.align_evidence_only:
                alignment_attempt_slot(args, state, store_sha)
            require_same_pack_store(args.store, store_sha)
            args.out.mkdir(mode=0o700)
            created = True
            if args.preflight_only:
                report["outcome"] = "preflight_only"
            elif args.align_evidence_only:
                # After validated arguments and preflight, before any launch
                # preparation, and still holding the same heavy lock.
                alignment_attempt_slot(args, state, store_sha, reserve=True)
                alignment_run(args, report, spec, package, conn)
            else:
                device_runs(args, report, spec, package, conn)
    except BaseException as error:
        if report["blocker"] is None:
            report["blocker"] = describe(error)
    finally:
        for name, old in previous.items():
            signal.signal(name, old)
    if created:
        try:
            file = "alignment-report.json" if args.align_evidence_only else "report.json"
            with (args.out / file).open("x", encoding="utf-8") as evidence:
                evidence.write(json.dumps(report, indent=2) + "\n")
        except OSError:
            report.update(outcome="invalid", report_write_problem="could not write report")
            if not args.align_evidence_only:
                report["success"] = False
            if report["blocker"] is None:
                report["blocker"] = report["report_write_problem"]
    print(json.dumps(report))
    return (ALIGNMENT_EXIT if args.align_evidence_only else EXIT)[report["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
