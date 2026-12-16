#!/usr/bin/env python3
"""S5: exactly two planned, no-input runs of the native bench scenario."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess as sp
import sys
import time
from zipfile import ZipFile

BENCH = Path(__file__).absolute().parent
# The ard entry point starts Python in isolated mode; only these checkout
# modules should be imported from the project.
if __name__ == "__main__":
    sys.path.insert(0, str(BENCH))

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
    "tools/bench/deck_guard.py": Path(guard.__file__).absolute(),
    "tools/bench/deck_scenario.py": Path(scenario.__file__).absolute(),
    "tools/bench/deck_world_log.py": Path(world.__file__).absolute(),
    ACTION_PATH: ACTIONS,
}
IMAGE = "localhost/arcanum-deck-route-sdk:b5826da"
EXIT = {"matched_repeat": 0, "preflight_only": 0, "invalid": 1, "valid_observation_mismatch": 3}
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


def tree_fingerprint(root):
    """Do not read game assets: compare directory metadata, including link entries."""
    rows = []
    for path in sorted(Path(root).rglob("*")):
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode), "a test input contains links or special files")
        rows.append(f"{path.relative_to(root)}\0{info.st_mode}\0{info.st_size}\0{info.st_mtime_ns}")
    return hashlib.sha256("\n".join(rows).encode("utf-8", "surrogateescape")).hexdigest()


def checked_sha(engine, sha):
    need(re.fullmatch(r"[a-f0-9]{40}", sha), "--sha needs a complete Git SHA")
    need(output("git", "-C", str(engine), "rev-parse", "HEAD") == sha, "wrong engine checkout")
    need(not output("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(engine),
                    "status", "--porcelain", "--untracked-files=no"), "engine checkout has local changes")


def driver_receipt(engine, sha, ard_entry):
    """Bind the driver, launched entry point, helpers, and action bytes to the engine SHA."""
    need(BENCH == engine / "tools/bench" and ard_entry is not None
         and ard_entry.absolute() == engine / ARD_PATH, "run ard from the exact pinned engine checkout")
    files = SOURCE_FILES | {ARD_PATH: ard_entry.absolute()}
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
    need({"bench_scenario_arm", "bench_scenario_event", "bench_scenario_graphics"} <= names,
         "bench executable does not expose the native scenario")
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


def preflight(args):
    checked_sha(args.engine, args.sha)
    driver_hashes, actions = driver_receipt(args.engine, args.sha, args.ard_entry)
    check_install_receipt(args.install, args.protected)
    tree_fingerprint(args.install)  # Reject links before overlay extraction.
    fixture_valid(args.fixture)
    spec = scenario.plan(actions)
    package = args.engine / "dist/bench" / args.sha / "ArcanumModern-linux-x64.zip"
    binary = args.engine / "build/linux-x64-bench/arcanum-ce"
    need(package.is_file() and binary.is_file() and not package.is_symlink() and not binary.is_symlink(),
         "exact build and package are required")
    package_hash = digest(package)
    engine_hash = verify_zip(package, binary, args.sha)
    need(package_hash == digest(package), "bench package changed during verification")
    require_ac()
    conn = connection()
    check_containers(IMAGE)
    if args.store:
        need(args.store.is_dir(), "pack store not found")
    return spec, package, conn, {"engine_sha": args.sha, "engine_binary_sha256": engine_hash,
                                  "package_sha256": package_hash, "scenario_sha256": spec.digest,
                                  "driver_sources_sha256": driver_hashes, "podman_rootless": True,
                                  "fixture_manifest_sha256": APPROVED_FIXTURE, "fixture_marker": MARKER,
                                  "pack_store_metadata_sha256": tree_fingerprint(args.store) if args.store else None}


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
    if args.store:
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


def launch(args, number, spec, package, conn, record, deadline):
    run = args.out / f"run-{number}"
    run.mkdir(mode=0o700)
    shutil.copytree(args.fixture / "modules", run / "modules", symlinks=True)
    shutil.copyfile(args.fixture / "SHA256SUMS", run / "SHA256SUMS")
    fixture_valid(run)
    (run / "scenario.txt").write_bytes(spec.content)
    owned, child = OwnedContainer(), None
    private_log = run / "engine.private.log"
    evidence = scenario.Receipt(spec, args.sha, record)
    with private_log.open("xb") as log:
        try:
            need(time.monotonic() < deadline, "no remaining scenario time budget")
            require_ac()
            need(connection() == conn, "invoking display connection changed")
            ident = owned.create(container_options(args, number, run, package, conn), deadline)
            record["container_created"] = True
            need(time.monotonic() < deadline, "creation used the remaining scenario time budget")
            child = attach_podman(ident, log)
            await_engine(child, private_log, evidence, deadline)
            record["scenario_exit_verified"] = True
        except BaseException as error:
            record["problem"] = describe(error)
        finally:
            with finish_cleanup():
                try:
                    owned.cleanup()
                    if owned.attempted:
                        record["cleanup"] = "verified"
                except Exception as error:
                    record["cleanup"] = "failed"
                    record["cleanup_problem"] = describe(error)
                if child:
                    try:
                        record["process_exit"] = child.wait(timeout=30)
                    except sp.TimeoutExpired:
                        child.kill()  # The local Podman attach client, never another container.
                        child.wait(timeout=5)
                        record["cleanup_problem"] = "own attach client did not exit"
    fixture_valid(run)
    need(not record["problem"] and record["cleanup"] == "verified"
         and not record.get("cleanup_problem") and record["scenario_exit_verified"], "stop at first invalid run")


def device_runs(args, report, spec, package, conn):
    deadline = time.monotonic() + args.budget_s
    snapshot = args.out / "candidate.zip"
    with package.open("rb") as source, snapshot.open("xb") as target:
        shutil.copyfileobj(source, target)
    need(digest(snapshot) == report["identity"]["package_sha256"], "bench package changed before snapshot")
    original_install = tree_fingerprint(args.install)
    try:
        for number in range(1, RUNS + 1):
            need(digest(snapshot) == report["identity"]["package_sha256"], "private bench snapshot changed")
            need(time.monotonic() < deadline, "scenario time budget exceeded")
            record = {"steps": [], "problem": None, "cleanup": "not needed", "container_created": False,
                      "scenario_exit_verified": False, "player_quit": False}
            report["runs"].append(record)
            launch(args, number, spec, snapshot, conn, record, deadline)
            need(tree_fingerprint(args.install) == original_install, "test install changed")
            fixture_valid(args.fixture)
            if args.store:
                need(tree_fingerprint(args.store) == report["identity"]["pack_store_metadata_sha256"], "pack store changed")
    finally:
        report["install_unchanged"] = tree_fingerprint(args.install) == original_install
        report["original_fixture_verified"] = False
        fixture_valid(args.fixture)
        report["original_fixture_verified"] = True
    need(time.monotonic() < deadline, "scenario time budget exceeded")
    different = scenario.compare(*report["runs"])
    report["repeat_mismatches"] = different
    report["observation_valid"] = True
    report["outcome"] = "valid_observation_mismatch" if different else "matched_repeat"
    report["success"] = not different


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
    mode.add_argument("--welcome-probe-only", action="store_true", help="blocked; optional static ABI check")
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--ard-entry", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--protected", action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs", type=int, choices=(RUNS,), default=RUNS)
    parser.add_argument("--budget-s", type=int, default=BUDGET)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    if args.welcome_probe_only:
        return welcome_refusal(args)
    os.umask(0o077)
    report = {"scope": "in-engine scenario, no input", "identity": None, "runs": [],
              "repeat_mismatches": None, "blocker": None, "outcome": "invalid",
              "observation_valid": False, "success": False, "frame_time": "N/A",
              "pack_lookups": "N/A", "sampled_draws": "N/A",
              "asset_telemetry_note": "native S5 reports presents and their fallback reasons, not pack lookups or draw sampling"}
    created = False
    previous = {name: signal.signal(name, stop_signal) for name in (signal.SIGTERM, signal.SIGHUP)}
    try:
        need(0 < args.budget_s <= BUDGET, "invalid budget")
        inputs = {name: getattr(args, name) for name in ("engine", "fixture", "install", "store")}
        args.out, inputs, args.lock = check_paths(args.out, inputs | {"tool": BENCH.parents[1]}, args.lock, args.protected)
        for key in ("engine", "fixture", "install", "store"):
            setattr(args, key, inputs.get(key))
        with args.lock.open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise Blocked("another heavy job holds the lock") from error
            spec, package, conn, report["identity"] = preflight(args)
            args.out.mkdir(mode=0o700)
            created = True
            if args.preflight_only:
                report["outcome"] = "preflight_only"
            else:
                device_runs(args, report, spec, package, conn)
    except BaseException as error:
        report["blocker"] = describe(error)
    finally:
        for name, old in previous.items():
            signal.signal(name, old)
    if created:
        try:
            with (args.out / "report.json").open("x", encoding="utf-8") as evidence:
                evidence.write(json.dumps(report, indent=2) + "\n")
        except OSError:
            report.update(outcome="invalid", success=False, blocker="could not write report")
    print(json.dumps(report))
    return EXIT[report["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
