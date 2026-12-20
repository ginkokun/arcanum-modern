"""One ordered historical cleanup of the two witnessed M4/M7 stationary copies."""
import argparse
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
from types import SimpleNamespace

import deck_check as deck
import deck_copy_tree as copies
import deck_guard as guard
import s5_stationary_mount_fixture as fixture
from s5_mount_fixture_cleanup import (
    CleanupFailure, RemovalReceipt, SurveyEvidence, _absolute_directory, _case,
    _directory, _generation, _lstat, _space_install, _survey, cleanup_owned_fixture,
    remove_empty_generation,
)
from s5_stationary import Blocked
from s5_stationary_boundary import approved_build, claim_identity, locked_state
from s5_stationary_podman import require

M10 = "0bd16fb26576594193addbfab027bb6f6fb2f4af"
M4_MANIFEST = "98e52b812c2d83d81f0d2108ec06c6d1b697d1b83a507d960dbe149693a87c87"
SOURCES = {"M4": "9711cb12e3fed6cd1c2594cb5f3b73523ce722ce",
           "M7": "92a34d4d2b8d2eb696e23f4ea9dbda628fa88ab7"}
NS = 10**9
LIMIT = 1024**2
REPORT = ".s5-stationary-m4-m7-cleanup.jsonl"
EVENTS = ("create", "init", "start", "attach", "died", "cleanup", "remove")


def explicit_paths(root, names):
    paths = []
    for value in names:
        path = canonical(value)
        require(path.name == "positive" and path.parent.parent == root
                and re.fullmatch(r"S5-mount-fixture-[a-z0-9_]{8}", path.parent.name))
        paths.append(path)
    require(len(paths) == 2 and paths[0] != paths[1])
    return tuple(paths)


def canonical(value):
    require(type(value) is str and "\0" not in value)
    path = Path(value)
    require(path.anchor == "/" and path != Path("/") and str(path) == value and ".." not in path.parts)
    return path


def pin(value):
    require(type(value) is list and len(value) == 2
            and all(type(part) is int and part >= 0 for part in value) and value[1] > 0)
    return tuple(value)


def identity(st):
    return st.st_dev, st.st_ino


def fields(obj, keys):
    require(type(obj) is dict and obj.keys() == set(keys.split()))
    return obj


def number(value, lower, upper):
    require(type(value) is int and lower <= value <= upper)
    return value


def fullhex(value, size):
    require(type(value) is str and re.fullmatch(f"[a-f0-9]{{{size}}}", value))
    return value


def private_record(path, modes, *, expected=None, digest=None):
    """Read bounded single-link private JSON and recheck descriptor and entry."""
    with _absolute_directory(path.parent) as parent:
        directory = os.fstat(parent)
        require(directory.st_uid == os.getuid() and directory.st_mode & 0o022 == 0)
        before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                and stat.S_IMODE(before.st_mode) in modes and before.st_uid == os.getuid()
                and before.st_dev == directory.st_dev and 0 < before.st_size <= LIMIT
                and (expected is None or identity(before) == expected))
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            require(claim_identity(os.fstat(stream.fileno())) == claim_identity(before))
            raw = stream.read(LIMIT + 1)
            require(len(raw) == before.st_size and claim_identity(os.fstat(stream.fileno())) == claim_identity(before))
        require(claim_identity(os.stat(path.name, dir_fd=parent, follow_symlinks=False)) == claim_identity(before))
    require(digest is None or hashlib.sha256(raw).hexdigest() == digest)
    return json.loads(raw, object_pairs_hook=copies.unique_pairs), claim_identity(before)


def lifecycle(data, attempt, path):
    fields(data, "version attempt case source_merge container_id label_token container_name image events_ns "
                 "query_begin_epoch query_end_epoch fixture_root install_root install_identity protected_roots")
    require(type(data["version"]) is int and data["version"] == 1
            and data["attempt"] == attempt and data["case"] == str(path)
            and data["source_merge"] == SOURCES[attempt] and data["image"] == deck.IMAGE)
    fullhex(data["container_id"], 64)
    fullhex(data["label_token"], 32)
    require(type(data["container_name"]) is str and re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", data["container_name"]))
    times = data["events_ns"]
    require(type(times) is list and len(times) == len(EVENTS))
    for value in times:
        number(value, 1, 2**63 - 1)
    require(all(a < b for a, b in zip(times, times[1:])))
    begin = number(data["query_begin_epoch"], 1, times[0] // NS)
    end = number(data["query_end_epoch"], times[-1] // NS + 1, min(begin + 92, int(time.time())))
    require(begin * NS <= times[0] < times[-1] < end * NS)
    install, original = canonical(data["install_root"]), canonical(data["fixture_root"])
    require(type(data["protected_roots"]) is list and 0 < len(data["protected_roots"]) <= 8)
    protected = tuple(canonical(value) for value in data["protected_roots"])
    require(not any(guard.overlaps(path.parent, root) for root in (install, original, *protected)))
    return install, pin(data["install_identity"]), protected, original


def journal(data, podman):
    def stamp(seconds):
        return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    result = podman("events", "--since", stamp(data["query_begin_epoch"]),
                    "--until", stamp(data["query_end_epoch"]), "--stream=false", "--filter",
                    "type=container", "--filter", f"label={guard.LABEL}", "--format", "json", timeout=8)
    require(result.returncode == 0 and type(result.stdout) is str and len(result.stdout) <= 32 * 1024)
    rows = result.stdout.splitlines()
    require(len(rows) == len(EVENTS))  # No ambiguous second owned lifecycle in this exact window.
    for raw, status, timestamp in zip(rows, EVENTS, data["events_ns"]):
        row = json.loads(raw, object_pairs_hook=copies.unique_pairs)
        require(type(row) is dict and row.get("Type") == "container" and row.get("Status") == status
                and row.get("ID") == data["container_id"] and row.get("Name") == data["container_name"]
                and row.get("Image") == data["image"] and type(row.get("timeNano")) is int
                and row["timeNano"] == timestamp and type(row.get("Attributes")) is dict
                and row["Attributes"].get(guard.LABEL) == data["label_token"])


def idle(podman):
    running = podman("ps", "--all", "--no-trunc", "--quiet", "--filter",
                     f"ancestor={deck.IMAGE}", timeout=5)
    require(running.returncode == 0 and type(running.stdout) is str and not running.stdout.strip())


def absence(data, podman):
    exists = podman("container", "exists", data["container_id"], timeout=5)
    require(exists.returncode == 1)
    labelled = podman("ps", "--all", "--no-trunc", "--quiet", "--filter",
                       f"label={guard.LABEL}={data['label_token']}", timeout=5)
    require(labelled.returncode == 0 and type(labelled.stdout) is str and not labelled.stdout.strip())


def bound_checkout(sha, tree):
    entry = Path(__file__).absolute()
    engine = entry.parents[2]
    approved_build(deck, engine, sha, sha, tree, tree, ancestry=M10)
    git = ("git", "--no-replace-objects", "-C", str(engine))
    require(deck.output(*git, "rev-parse", sha + "^1") == M10)
    right = deck.output(*git, "rev-parse", sha + "^2")
    require(deck.output(*git, "rev-parse", right + "^{tree}") == tree)
    touched = deck.output(*git, "diff", "--name-only", M10, sha).splitlines()
    require(touched and all(path.startswith("tools/bench/") for path in touched))
    entries = (entry.name, "s5_mount_fixture_cleanup.py", "s5_stationary_mount_fixture.py",
               "s5_stationary_boundary.py", "s5_stationary_cleanup_diagnostics.py",
               "deck_copy_tree.py", "deck_guard.py")
    deck.driver_receipt(engine, sha, engine / deck.ARD_PATH,
                        {f"tools/bench/{name}": entry.parent / name for name in entries})


def manifest_path(value):
    require(type(value) is str and 0 < len(value) < 1024 and all(
        re.fullmatch(r"[a-zA-Z0-9._ -]{1,255}", part) and part not in {".", ".."}
        for part in value.split("/")))
    return value


def manifest_inventory(doc, attempt, path, life):
    """Check original private receipt structure; never read retained file payloads."""
    inventory = {}

    def add(relative, kind, size=None, digest=None):
        manifest_path(relative)
        require(relative not in inventory and kind in ("file", "directory"))
        if kind == "file":
            size = number(size, 0, 2**63 - 1)
            fullhex(digest, 64)
        else:
            require(size is None and digest is None)
        inventory[relative] = kind, size

    if attempt == "M4":
        fields(doc, "case source_merge entries")
        require(doc["case"] == str(path) and doc["source_merge"] == SOURCES[attempt])
        require(type(doc["entries"]) is list and 0 < len(doc["entries"]) <= 4096)
        for row in doc["entries"]:
            require(type(row) is dict and row.get("kind") in ("file", "directory"))
            if row["kind"] == "file":
                fields(row, "kind path size sha256")
            else:
                fields(row, "kind path")
            require(manifest_path(row["path"]).startswith("modules/"))
            add(row["path"], row["kind"], row.get("size"), row.get("sha256"))
    else:
        fields(doc, "m7 started finished files directories")
        require(doc["m7"] == SOURCES[attempt])
        times = life["events_ns"]
        started = number(doc["started"], times[1] // NS, times[2] // NS)
        finished = number(doc["finished"], times[4] // NS, life["query_end_epoch"])
        require(started <= finished and times[-1] // NS <= finished)
        require(type(doc["files"]) is list and type(doc["directories"]) is list
                and 0 < len(doc["files"]) + len(doc["directories"]) <= 4096)
        for row in doc["files"]:
            fields(row, "path size sha256")
            add("modules/" + manifest_path(row["path"]), "file", row["size"], row["sha256"])
        for relative in doc["directories"]:
            add("modules/" + manifest_path(relative), "directory")
    return inventory


def outside(path, paths):
    require(not any(guard.overlaps(path, case.parent) for case in paths))
    return path


def evidence_paths(paths, witness_path):
    witness_path = outside(canonical(witness_path), paths)
    witness, sealed = private_record(witness_path, (0o400,))
    fields(witness, "m10 cases")
    require(witness["m10"] == M10 and type(witness["cases"]) is list and len(witness["cases"]) == 2)
    result = []
    used = {witness_path}
    for path, attempt, row in zip(paths, SOURCES, witness["cases"]):
        fields(row, "attempt case generation_identity case_identity visible_entries visible_depth space_entries "
                    "current_space_files private_manifest private_manifest_identity private_manifest_sha256 "
                    "lifecycle_receipt lifecycle_receipt_identity lifecycle_receipt_sha256")
        require(row["attempt"] == attempt and row["case"] == str(path))
        lifecycle_file = outside(canonical(row["lifecycle_receipt"]), paths)
        manifest_file = outside(canonical(row["private_manifest"]), paths)
        require(lifecycle_file not in used and manifest_file not in used and lifecycle_file != manifest_file)
        used.update((lifecycle_file, manifest_file))
        life, lifecycle_seal = private_record(lifecycle_file, (0o400,), expected=pin(row["lifecycle_receipt_identity"]),
                                              digest=fullhex(row["lifecycle_receipt_sha256"], 64))
        manifest_digest = fullhex(row["private_manifest_sha256"], 64)
        require(attempt != "M4" or manifest_digest == M4_MANIFEST)
        manifest, manifest_seal = private_record(manifest_file, (0o400, 0o600),
                                                  expected=pin(row["private_manifest_identity"]),
                                                  digest=manifest_digest)
        install, install_pin, protected, original = lifecycle(life, attempt, path)
        for anchor in (install, original, *protected):
            outside(anchor, paths)
        cleanup_pin = pin(row["generation_identity"]), pin(row["case_identity"])
        counts = tuple(number(row[name], 0, 4096) for name in
                       ("visible_entries", "visible_depth", "space_entries", "current_space_files"))
        result.append(SimpleNamespace(
            path=path, attempt=attempt, life=life, manifest=manifest_inventory(manifest, attempt, path, life),
            install=install, install_pin=install_pin, protected=protected, original=original,
            cleanup_pin=cleanup_pin, counts=counts, seals=(lifecycle_seal, manifest_seal),
        ))
    require(len({seal[:2] for item in result for seal in item.seals} | {sealed[:2]}) == 5)
    for key in ("container_id", "label_token", "container_name"):
        require(result[0].life[key] != result[1].life[key])
    require(result[0].life["events_ns"][-1] < result[1].life["events_ns"][0])
    return sealed, result


def compare_manifest(item, snapshot):
    observed = {path for path in snapshot if path.startswith("modules/")}
    require(item.manifest.keys() == observed)
    for path, (kind, size) in item.manifest.items():
        entry = snapshot[path]
        require(stat.S_ISDIR(entry.st_mode) if kind == "directory"
                else stat.S_ISREG(entry.st_mode) and size == entry.st_size)


def owned_directory(fd, leaf, device, uid):
    entry = _lstat(fd, leaf, ".")
    require(stat.S_ISDIR(entry.st_mode) and identity(entry)[0] == device and entry.st_uid == uid)
    return entry


def creation_ns(entry):
    # st_mtime_ns and st_ctime_ns are not birth times on Linux. An
    # unavailable exact birth timestamp cannot attest the original launch.
    return number(getattr(entry, "st_birthtime_ns", None), 1, 2**63 - 1)


def verify_disk_order(fd, owning, life):
    """The original on-disk timing anchors are mandatory, not inferred."""
    lower = owned_directory(fd, "lower", owning.st_dev, owning.st_uid)
    parent = owned_directory(fd, "game-work", owning.st_dev, owning.st_uid)
    with _directory(fd, "game-work", ".", expected=parent) as work_fd:
        work = owned_directory(work_fd, "work", owning.st_dev, owning.st_uid)
    create, init = life["events_ns"][:2]
    lower_ns, work_ns = creation_ns(lower), creation_ns(work)
    require(lower_ns <= create <= work_ns <= init and init - lower_ns <= 3 * NS)


def verify_case(root, item):
    generation_id, case_id = item.cleanup_pin
    run = item.path
    proof = copies.fixture_manifest(item.original, guard.APPROVED_FIXTURE)
    module = proof[2]
    with _generation(root, run.parent, generation_id) as (_, directory, owning), \
            _space_install(str(item.install), item.protected, run.parent, item.install_pin) as install:
        require(install is not None and os.listdir(directory) == [run.name])
        stamp = owning.st_ctime_ns
        first = item.life["events_ns"][0]
        require(item.life["query_begin_epoch"] == stamp // NS - 1
                and stamp <= first <= stamp + 15 * NS)
        case = _case(run.parent, run, directory, owning, case_id)
        with _directory(directory, run.name, ".", expected=case) as fd:
            verify_disk_order(fd, owning, item.life)
            evidence = SurveyEvidence()
            snapshot = _survey(fd, owning.st_dev, owning.st_uid, special_hidden=True, space_install=install,
                               evidence=evidence, survey_current_module=module)
            visible_depth = max((path.count("/") + 1 for path in snapshot), default=0)
            require((len(snapshot), visible_depth, evidence.spaces, evidence.current_space_files) == item.counts)
            compare_manifest(item, snapshot)
    return module


def record(fd, payload):
    data = (json.dumps(payload, sort_keys=True) + "\n").encode("ascii")
    require(os.write(fd, data) == len(data))
    os.fsync(fd)


def cleanup_pair(root, paths, witness, state, *, podman, cleanup=cleanup_owned_fixture,
                 remove_generation=remove_empty_generation, execute=False):
    """Prevalidate both before any mutation; record once, then M4 and M7 in order."""
    initial, items = evidence_paths(paths, witness)
    modules = []
    idle(podman)
    for item in items:
        modules.append(verify_case(root, item))
        journal(item.life, podman)
        absence(item.life, podman)
    if not execute:
        return

    # The canonical private report is the only durable attempt record. Its
    # exclusive creation also refuses any repeat after a failed cleanup.
    fd = os.open(REPORT, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=state)
    try:
        record(fd, {"record": "historical_cleanup_selected", "count": 2})
        os.fsync(state)
        for item, module in zip(items, modules):
            name = item.attempt
            count = work = None
            try:
                require(evidence_paths(paths, witness)[0] == initial)
                require(verify_case(root, item) == module)
                idle(podman)
                absence(item.life, podman)

                def space_count(value):
                    nonlocal count
                    count = value
                    require(count == item.counts[2])

                ident, token = item.life["container_id"], item.life["label_token"]
                work = cleanup(item.path.parent, item.path, removal=RemovalReceipt(
                    ident, token, True, True, *item.cleanup_pin,
                ), approved_install=item.install, protected=item.protected,
                    install_identity=item.install_pin, record_space_count=space_count,
                    verified_current_module=module)
                remove_generation(root, item.path.parent, generation_identity=item.cleanup_pin[0])
            except (Blocked, CleanupFailure, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
                if isinstance(error, CleanupFailure) and error.work_entries is not None:
                    work = error.work_entries
                relative = error.relative_path if isinstance(error, CleanupFailure) else ""
                scope = relative.split("/", 1)[0]
                record(fd, {"record": "historical_case_cleanup", "attempt": name, "removed": False,
                            "visible_entries": item.counts[0], "space_entries": count, "work_entries": work,
                            "errno": getattr(error, "errno", None) or errno.EINVAL,
                            "scope": scope if scope in {".", "game-work", "game-upper", "modules"} else "other"})
                raise
            record(fd, {"record": "historical_case_cleanup", "attempt": name, "removed": True,
                        "visible_entries": item.counts[0], "space_entries": count, "work_entries": work,
                        "errno": None, "scope": None})
    finally:
        os.close(fd)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        super().error("invalid arguments")


def main(argv=None):
    cli = Parser(description=__doc__, allow_abbrev=False)
    for argument in ("m4-case", "m7-case", "witness", "sha", "reviewed-tree"):
        cli.add_argument("--" + argument, required=True)
    args = cli.parse_args(argv)
    try:
        root = fixture.DECK_TEST_ROOT
        paths = explicit_paths(root, (args.m4_case, args.m7_case))
        bound_checkout(args.sha, args.reviewed_tree)
        lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        with locked_state(deck, SimpleNamespace(lock=lock)) as state:
            guard.require_rootless(timeout=5)
            fixture.private_parent(root)
            # Original provider did not persist a runtime-identity receipt.
            # The journal reconstruction and exact manifest comparison still
            # require a verdict; do not enable physical deletion from the CLI.
            cleanup_pair(root, paths, args.witness, state, podman=guard.run_podman, execute=False)
    except (Blocked, CleanupFailure, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"preflight": False, "removed": False, "errno": getattr(error, "errno", None)
                          or errno.EINVAL}), flush=True)
        return 1
    print(json.dumps({"preflight": True, "removed": False, "awaiting_history_verdict": True}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
