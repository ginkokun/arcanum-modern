"""One ordered historical cleanup of the two witnessed M4/M7 stationary copies."""
import argparse
import ctypes
from contextlib import nullcontext
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from types import SimpleNamespace

import deck_check as deck
import deck_copy_tree as copies
import deck_guard as guard
import s5_stationary_mount_fixture as fixture
from s5_mount_fixture_cleanup import (
    CleanupFailure, RemovalReceipt, SurveyEvidence, _absolute_directory, _case,
    _directory, _generation, _lstat, _permission_plan, _space_install, _survey, cleanup_owned_fixture,
    remove_empty_generation, survey_signature,
)
from s5_stationary import Blocked
from s5_stationary_boundary import approved_build, claim_identity, locked_state
from s5_stationary_podman import require

M10 = "0bd16fb26576594193addbfab027bb6f6fb2f4af"
HISTORY_118 = "404797dccc0f55385c8be9a4359add3f9516929b"
HISTORY_118_TREE = "c7e9e86dca66306be22c9786d058e7587c501475"
HISTORY_118_FILES = {
    "s5_stationary_history.py": "d72f7286b760637c5ba317cd8e67eca6bd47775a001343cea9b6871bf9a6ca90",
    "s5_mount_fixture_cleanup.py": "9ee9cb3468c437d37acaa6bda61b3c04805a33e838c6516188cfcecc831255ee",
}
M4_MANIFEST = "98e52b812c2d83d81f0d2108ec06c6d1b697d1b83a507d960dbe149693a87c87"
HISTORY_M11 = "ff836de0b817cddb3260fcd64b94faaf12b8ac41"
HISTORY_M11_TREE = "bde59999db107dbd98f73cb94b7769c21c326140"
HISTORY_M11_FILES = {
    "s5_stationary_history.py": "5a04d674debe4bc7d0029dc98b0563448b20bbb3ce35f46eaff0aa0ceaf3f99b",
    "s5_mount_fixture_cleanup.py": "fdb412ddb33a42dabec02db58b878b241dc6b0ff7743d6c5a259761e6bcb1298",
}
SOURCES = {"M4": "9711cb12e3fed6cd1c2594cb5f3b73523ce722ce",
           "M7": "92a34d4d2b8d2eb696e23f4ea9dbda628fa88ab7"}
NS = 10**9
LIMIT = 1024**2
REPORT = ".s5-stationary-m4-m7-cleanup.jsonl"
CONTINUATION_REPORT = ".s5-stationary-m4-m7-continuation.jsonl"
LEFTOVERS_REPORT = ".s5-stationary-m4-m7-leftovers.jsonl"
M4_MANIFEST_MEMBERS = 131
SCENARIO_LEDGERS = {"M4": ".s5-stationary-after-92.once", "M7": ".s5-stationary-m7.once"}
EVENTS = ("create", "init", "start", "attach", "died", "cleanup", "remove")
SURVEY_COUNTS = (635, 8, 3, 2)  # Visible entries, depth, admitted spaces, direct Current names.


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


def private_record(path, modes, *, expected=None, digest=None, parent_mode=None):
    """Read bounded single-link private JSON and recheck descriptor and entry."""
    with _absolute_directory(path.parent) as parent:
        directory = os.fstat(parent)
        require(directory.st_uid == os.getuid() and directory.st_mode & 0o022 == 0
                and (parent_mode is None or stat.S_IMODE(directory.st_mode) == parent_mode))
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
    parent = HISTORY_M11
    approved_build(deck, engine, sha, sha, tree, tree, ancestry=parent)
    git = ("git", "--no-replace-objects", "-C", str(engine))
    require(deck.output(*git, "rev-parse", sha + "^1") == parent)
    known = ((HISTORY_118, HISTORY_118_TREE, HISTORY_118_FILES),
             (HISTORY_M11, HISTORY_M11_TREE, HISTORY_M11_FILES))
    for merge, old_tree, files in known:
        require(deck.output(*git, "rev-parse", merge + "^{tree}") == old_tree)
        for name, digest in files.items():
            raw = subprocess.check_output((*git, "cat-file", "blob", f"{merge}:tools/bench/{name}"),
                                          stderr=subprocess.DEVNULL, timeout=5)
            require(len(raw) <= LIMIT and hashlib.sha256(raw).hexdigest() == digest)
    right = deck.output(*git, "rev-parse", sha + "^2")
    require(deck.output(*git, "rev-parse", right + "^{tree}") == tree)
    touched = deck.output(*git, "diff", "--name-only", parent, sha).splitlines()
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


def evidence_paths(paths, witness_path, state):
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
        if attempt == "M7":
            # The original M7 provider only published this one private file
            # after positive backup classification and stable copy checks.
            require(manifest_file.name == "copy-manifest.json"
                    and manifest_file.parent.name == ".s5-stationary-m7-private")
            with _absolute_directory(manifest_file.parent.parent) as canonical_state:
                require(identity(os.fstat(canonical_state)) == identity(os.fstat(state)))
        manifest, manifest_seal = private_record(
            manifest_file, (0o600,) if attempt == "M7" else (0o400, 0o600),
            expected=pin(row["private_manifest_identity"]), digest=manifest_digest,
            parent_mode=0o700 if attempt == "M7" else None,
        )
        install, install_pin, protected, original = lifecycle(life, attempt, path)
        for anchor in (install, original, *protected):
            outside(anchor, paths)
        cleanup_pin = pin(row["generation_identity"]), pin(row["case_identity"])
        counts = tuple(number(row[name], 0, 4096) for name in
                       ("visible_entries", "visible_depth", "space_entries", "current_space_files"))
        require(counts == SURVEY_COUNTS)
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



class _StatxTimestamp(ctypes.Structure):
    _fields_ = [("seconds", ctypes.c_int64), ("nano", ctypes.c_uint32), ("reserved", ctypes.c_int32)]


class _Statx(ctypes.Structure):
    # Fixed Linux UAPI 256-byte record. Remaining fields are unused.
    _fields_ = [("mask", ctypes.c_uint32), ("block_size", ctypes.c_uint32), ("attributes", ctypes.c_uint64),
                ("links", ctypes.c_uint32), ("uid", ctypes.c_uint32), ("gid", ctypes.c_uint32),
                ("mode", ctypes.c_uint16), ("spare", ctypes.c_uint16), ("ino", ctypes.c_uint64),
                ("size", ctypes.c_uint64), ("blocks", ctypes.c_uint64), ("attributes_mask", ctypes.c_uint64),
                ("atime", _StatxTimestamp), ("btime", _StatxTimestamp), ("ctime", _StatxTimestamp),
                ("mtime", _StatxTimestamp), ("rdev_major", ctypes.c_uint32), ("rdev_minor", ctypes.c_uint32),
                ("dev_major", ctypes.c_uint32), ("dev_minor", ctypes.c_uint32),
                ("unused", ctypes.c_uint8 * 112)]


def statx_birth_ns(fd, expected):
    require(sys.platform.startswith("linux") and ctypes.sizeof(_Statx) == 256 and _Statx.btime.offset == 80)
    libc = ctypes.CDLL(None, use_errno=True)
    statx = getattr(libc, "statx", None)
    require(statx is not None)
    statx.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(_Statx)]
    statx.restype = ctypes.c_int
    timestamp = _Statx()
    want = 0x800 | 0x100 | 0x8 | 0x2 | 0x1  # STATX_BTIME, INO, UID, MODE, TYPE
    flags = 0x1000 | 0x100  # AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW
    require(statx(fd, b"", flags, want, ctypes.byref(timestamp)) == 0 and timestamp.mask & want == want)
    require((os.makedev(timestamp.dev_major, timestamp.dev_minor), timestamp.ino, timestamp.uid,
             timestamp.mode) == (expected.st_dev, expected.st_ino, expected.st_uid, expected.st_mode))
    sec = number(timestamp.btime.seconds, 1, (2**63 - 1) // NS)
    nano = number(timestamp.btime.nano, 0, NS - 1)
    return number(sec * NS + nano, 1, 2**63 - 1)


class TimingFailure(CleanupFailure):
    def __init__(self, gap_ns):
        self.gap_ns = gap_ns
        super().__init__(errno.EINVAL, "game-upper")


def verify_disk_order(fd, owning, case, life, *, birth=None, prior_stop=None):
    """Use only Linux statx birth time of the three exact pinned inodes."""
    birth = statx_birth_ns if birth is None else birth
    case_birth = birth(fd, case)
    upper = owned_directory(fd, "game-upper", owning.st_dev, owning.st_uid)
    with _directory(fd, "game-upper", ".", expected=upper) as upper_fd:
        upper_birth = birth(upper_fd, upper)
    create, init = life["events_ns"][:2]
    gap = create - upper_birth
    if not (case_birth <= upper_birth <= create and gap <= 30 * NS):
        raise TimingFailure(gap)
    parent = owned_directory(fd, "game-work", owning.st_dev, owning.st_uid)
    with _directory(fd, "game-work", ".", expected=parent) as work_fd:
        work = owned_directory(work_fd, "work", owning.st_dev, owning.st_uid)
        require(stat.S_IMODE(work.st_mode) == (0o700 if prior_stop is not None else 0)
                and hasattr(os, "O_PATH"))
        with _directory(work_fd, "work", ".", expected=work,
                        flags=os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW) as pinned:
            work_birth = birth(pinned, work)
    if not create <= work_birth <= init:
        raise TimingFailure(gap)
    if prior_stop is not None:
        # The old exclusive report was created only after both preflights,
        # and its stopped M4 row was fsynced after the refusal.
        require(prior_stop.born < work.st_ctime_ns < prior_stop.written and gap == prior_stop.gap)
    return gap, identity(work), survey_signature({"game-work/work": work})


def read_prior_stop(state):
    """The canonical, exact #118 failure and its original statx write interval."""
    before = os.stat(REPORT, dir_fd=state, follow_symlinks=False)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) == 0o600 and before.st_uid == os.getuid()
            and before.st_dev == os.fstat(state).st_dev and 0 < before.st_size <= 4096
            and before.st_mtime_ns == before.st_ctime_ns)
    fd = os.open(REPORT, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=state)
    with os.fdopen(fd, "rb") as stream:
        seal = claim_identity(before)
        require(claim_identity(os.fstat(stream.fileno())) == seal)
        opened = statx_birth_ns(stream.fileno(), before)
        raw = stream.read(4097)
        require(len(raw) == before.st_size and claim_identity(os.fstat(stream.fileno())) == seal)
    require(claim_identity(os.stat(REPORT, dir_fd=state, follow_symlinks=False)) == seal)
    require(opened < before.st_mtime_ns and raw.endswith(b"\n"))
    rows = [json.loads(row, object_pairs_hook=copies.unique_pairs) for row in raw.splitlines()]
    require(len(rows) == 2 and rows[0] == {"record": "historical_cleanup_selected", "count": 2})
    expected = {"record": "historical_case_cleanup", "attempt": "M4", "removed": False,
                "errno": errno.EINVAL, "scope": "game-work", "visible_entries": 635,
                "visible_depth": 8, "space_entries": 3, "space_current": 2,
                "space_install_exact": 1, "work_entries": None, "upper_to_create_ns": 446165490}
    fields(rows[1], " ".join(expected))
    require(all(type(rows[1][name]) is type(value) and rows[1][name] == value for name, value in expected.items()))
    expected_bytes = "".join(json.dumps(row, sort_keys=True) + "\n" for row in
                             ({"record": "historical_cleanup_selected", "count": 2}, expected)).encode("ascii")
    require(raw == expected_bytes)
    return SimpleNamespace(seal=seal, born=opened, written=before.st_mtime_ns, gap=expected["upper_to_create_ns"])



def backup_epoch(inventory, module, slot):
    """Read the unique backup timestamp from the pinned private inventory only."""
    prefix = f"modules/{module}/WorldUpdates/"
    require(inventory.get(prefix + "updates.log", (None,))[0] == "file")
    folders = {relative[len(prefix):].split("/", 1)[0] for relative in inventory
               if relative.startswith(prefix) and relative != prefix + "updates.log"}
    require(len(folders) == 1)
    folder = folders.pop()
    name = re.fullmatch(rf"before-{re.escape(slot)}-([0-9]{{1,12}})-([1-9][0-9]{{0,9}})", folder)
    require(name is not None and inventory.get(prefix + folder, (None,))[0] == "directory"
            and int(name[2]) <= 2**32 - 1)
    return int(name[1])


def verify_case(root, item, *, prior_stop=None, fixture_permissions=None):
    generation_id, case_id = item.cleanup_pin
    run = item.path
    proof = copies.fixture_manifest(item.original, guard.APPROVED_FIXTURE)
    module, slot = proof[2:4]
    epoch = backup_epoch(item.manifest, module, slot)
    start, died = (item.life["events_ns"][index] // NS for index in (2, 4))
    require(start <= epoch <= died)
    with _generation(root, run.parent, generation_id) as (_, directory, owning), \
            _space_install(str(item.install), item.protected, run.parent, item.install_pin) as install:
        require(install is not None and os.listdir(directory) == [run.name])
        case = _case(run.parent, run, directory, owning, case_id)
        with _directory(directory, run.name, ".", expected=case) as fd:
            gap, work_identity, work_signature = verify_disk_order(fd, owning, case, item.life, prior_stop=prior_stop)
            evidence = SurveyEvidence()
            snapshot = _survey(fd, owning.st_dev, owning.st_uid, special_hidden=True, space_install=install,
                               evidence=evidence, survey_current_module=module,
                               allow_kernel_whiteout=prior_stop is not None)
            old_visible = {path: entry for path, entry in snapshot.items() if not path.startswith("game-work/work/")}
            require(len(snapshot) - len(old_visible) == (1 if prior_stop is not None else 0)
                    and survey_signature({"game-work/work": snapshot["game-work/work"]}) == work_signature)
            visible_depth = max((path.count("/") + 1 for path in old_visible), default=0)
            require((len(old_visible), visible_depth, evidence.spaces, evidence.current_space_files) == item.counts)
            visible_mtimes = (entry.st_mtime_ns for entry in old_visible.values())
            require(all(stamp <= item.life["events_ns"][4] + NS for stamp in visible_mtimes))
            compare_manifest(item, snapshot)
            if fixture_permissions is not None:
                expected_fixture_plan(snapshot, module, fixture_permissions, may_repair_work=True)
    return module, gap, survey_signature(snapshot), work_identity


def record(fd, payload):
    data = (json.dumps(payload, sort_keys=True) + "\n").encode("ascii")
    require(os.write(fd, data) == len(data))
    os.fsync(fd)


def cleanup_pair(root, paths, witness, state, *, podman, cleanup=cleanup_owned_fixture,
                 remove_generation=remove_empty_generation, execute=False, outcomes=None, continuation=False):
    """Prevalidate both before any mutation; record once, then M4 and M7 in order."""
    attempt_report = CONTINUATION_REPORT if continuation else REPORT
    if execute:
        try:
            os.stat(attempt_report, dir_fd=state, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(errno.EEXIST, "historical cleanup report already exists")
    prior = read_prior_stop(state) if continuation else None
    initial, items = evidence_paths(paths, witness, state)
    original_seals = [item.seals for item in items]
    outcomes = [] if outcomes is None else outcomes

    def recheck_evidence():
        witness_seal, current = evidence_paths(paths, witness, state)
        require(witness_seal == initial and [item.seals for item in current] == original_seals)
        if continuation:
            require(read_prior_stop(state) == prior)

    verified = []
    idle(podman)
    for item in items:
        verified.append(verify_case(root, item, prior_stop=prior if item.attempt == "M4" else None))
        journal(item.life, podman)
        absence(item.life, podman)
    if not execute:
        return [gap for _, gap, _, _ in verified]

    # The canonical private report is the only durable attempt record. Its
    # exclusive creation also refuses any repeat after a failed cleanup.
    fd = os.open(attempt_report, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=state)
    try:
        selected = {"record": "historical_cleanup_selected", "count": 2}
        if continuation:
            selected["accepted_substitute_evidence"] = {
                "exact_118_stopped_refusal": True,
                "generation_and_case_identity_unchanged": True,
                "work_birth_in_create_init_window": True,
                "work_ctime_after_preflight_before_stop": True,
                "owned_mode_0700_work_and_only_approved_whiteout": True,
                "m7_work_still_mode_0000": True,
            }
        record(fd, selected)
        os.fsync(state)
        for item, (module, gap, identities, work_identity) in zip(items, verified):
            name = item.attempt
            count = work = None
            removed = False
            try:
                recheck_evidence()
                stopped_m4 = prior if name == "M4" else None
                require(verify_case(root, item, prior_stop=stopped_m4) == (module, gap, identities, work_identity))
                idle(podman)
                journal(item.life, podman)
                absence(item.life, podman)

                def space_count(value):
                    nonlocal count
                    count = value
                    require(count == item.counts[2])

                def work_event(event, metadata):
                    record(fd, {"record": "historical_work_event", "attempt": name, "event": event, **metadata})

                extra = {}
                if continuation:
                    extra["allow_kernel_whiteout"] = True
                    extra["record_work_event"] = work_event
                    if stopped_m4 is not None:
                        extra["verified_work_continuation"] = work_identity
                ident, token = item.life["container_id"], item.life["label_token"]
                work = cleanup(item.path.parent, item.path, removal=RemovalReceipt(
                    ident, token, True, True, *item.cleanup_pin,
                ), approved_install=item.install, protected=item.protected,
                    install_identity=item.install_pin, record_space_count=space_count,
                    verified_current_module=module, verified_visible_snapshot=identities, **extra)
                if stopped_m4 is not None:
                    require(work is None)  # This is a continuation, never a second chmod.
                    work = 1  # Sole whiteout proven by the anchored continuation survey.
                remove_generation(root, item.path.parent, generation_identity=item.cleanup_pin[0])
                removed = True
                recheck_evidence()
            except (Blocked, CleanupFailure, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
                if isinstance(error, CleanupFailure) and error.work_entries is not None:
                    work = error.work_entries
                relative = error.relative_path if isinstance(error, CleanupFailure) else ""
                scope = relative.split("/", 1)[0]
                outcome = cleanup_outcome(item, removed, count, work, gap,
                                          getattr(error, "errno", None) or errno.EINVAL,
                                          scope if scope in {".", "game-work", "game-upper", "modules"} else "other")
                outcomes.append(outcome)
                record(fd, outcome)
                raise
            outcome = cleanup_outcome(item, removed, count, work, gap, None, None)
            outcomes.append(outcome)
            record(fd, outcome)
        return [gap for _, gap, _, _ in verified]
    finally:
        os.close(fd)


def cleanup_outcome(item, removed, count, work, gap, error, scope):
    return {"record": "historical_case_cleanup", "attempt": item.attempt, "removed": removed,
            "visible_entries": item.counts[0], "visible_depth": item.counts[1],
            "space_entries": count, "space_current": item.counts[3],
            "space_install_exact": item.counts[2] - item.counts[3],
            "work_entries": work, "upper_to_create_ns": gap, "errno": error, "scope": scope}


def read_m11_stop(state):
    """The canonical M11 report has exactly one stopped M4 outcome."""
    before = os.stat(CONTINUATION_REPORT, dir_fd=state, follow_symlinks=False)
    require(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode) == 0o600
            and before.st_nlink == 1 and before.st_uid == os.getuid()
            and before.st_dev == os.fstat(state).st_dev and 0 < before.st_size <= 4096)
    seal = claim_identity(before)
    fd = os.open(CONTINUATION_REPORT, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=state)
    with os.fdopen(fd, "rb") as stream:
        require(claim_identity(os.fstat(stream.fileno())) == seal)
        raw = stream.read(4097)
        require(len(raw) == before.st_size and claim_identity(os.fstat(stream.fileno())) == seal)
    require(claim_identity(os.stat(CONTINUATION_REPORT, dir_fd=state, follow_symlinks=False)) == seal)
    selected = {"record": "historical_cleanup_selected", "count": 2, "accepted_substitute_evidence": {
        "exact_118_stopped_refusal": True, "generation_and_case_identity_unchanged": True,
        "work_birth_in_create_init_window": True, "work_ctime_after_preflight_before_stop": True,
        "owned_mode_0700_work_and_only_approved_whiteout": True, "m7_work_still_mode_0000": True,
    }}
    stopped = {"record": "historical_case_cleanup", "attempt": "M4", "removed": False,
               "errno": errno.EACCES, "scope": "modules", "visible_entries": 635, "visible_depth": 8,
               "space_entries": 3, "space_current": 2, "space_install_exact": 1,
               "work_entries": None, "upper_to_create_ns": 446165490}
    expected = "".join(json.dumps(row, sort_keys=True) + "\n" for row in (selected, stopped)).encode("ascii")
    require(raw == expected)
    return seal


def verify_case_identity(root, item):
    with _generation(root, item.path.parent, item.cleanup_pin[0]) as (_, directory, owning):
        _case(item.path.parent, item.path, directory, owning, item.cleanup_pin[1])
        require(os.listdir(directory) == [item.path.name])


def expected_fixture_plan(snapshot, module, permissions, *, may_repair_work):
    fd, pin = permissions
    planned = _permission_plan(snapshot, approved_fixture_modules_fd=fd,
                               approved_fixture_modules_identity=pin, may_repair_work=may_repair_work)
    require(planned.keys() == {"modules", f"modules/{module}"})
    return planned


def scenario_ledger(state, item):
    name = SCENARIO_LEDGERS[item.attempt]
    try:
        before = os.stat(name, dir_fd=state, follow_symlinks=False)
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode) == 0o600
            and before.st_nlink == 1 and before.st_uid == os.getuid()
            and before.st_dev == os.fstat(state).st_dev and before.st_size == 106
            and item.life["events_ns"][1] <= before.st_mtime_ns <= item.life["events_ns"][4])
    seal = claim_identity(before)
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=state)
    with os.fdopen(fd, "rb") as stream:
        require(claim_identity(os.fstat(stream.fileno())) == seal)
        raw = stream.read(107)
        require(claim_identity(os.fstat(stream.fileno())) == seal)
    require(claim_identity(os.stat(name, dir_fd=state, follow_symlinks=False)) == seal)
    row = re.fullmatch(rb"([a-f0-9]{40}) ([a-f0-9]{64})\n", raw)
    require(row is not None and row[1].decode("ascii") == SOURCES[item.attempt])
    return row[2].decode("ascii"), seal


def verify_scenario(fd, owning, case, item, ledger, scenario=None):
    entry = _lstat(fd, "scenario.txt", "scenario.txt")
    require(scenario is None or claim_identity(entry) == claim_identity(scenario))
    require(stat.S_ISREG(entry.st_mode) and entry.st_uid == owning.st_uid
            and entry.st_dev == owning.st_dev and entry.st_nlink == 1 and 0 < entry.st_size <= 1024)
    if ledger is None:
        require(statx_birth_ns(fd, case) <= entry.st_mtime_ns <= item.life["events_ns"][0])
        return survey_signature({"scenario.txt": entry})["scenario.txt"]
    opened = os.open("scenario.txt", os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    with os.fdopen(opened, "rb") as stream:
        seal = claim_identity(entry)
        require(claim_identity(os.fstat(stream.fileno())) == seal)
        raw = stream.read(1025)
        require(len(raw) == entry.st_size and hashlib.sha256(raw).hexdigest() == ledger[0]
                and claim_identity(os.fstat(stream.fileno())) == seal)
    require(claim_identity(_lstat(fd, "scenario.txt", "scenario.txt")) == seal)
    return survey_signature({"scenario.txt": entry})["scenario.txt"]


def verify_residual_m4(root, item, permissions, ledger):
    """Exact manifest-derived modules inventory plus original staged scenario."""
    _, _, module, _, _ = copies.fixture_manifest(item.original, guard.APPROVED_FIXTURE)
    require(len(item.manifest) == M4_MANIFEST_MEMBERS)
    run = item.path
    with _generation(root, run.parent, item.cleanup_pin[0]) as (_, directory, owning), \
            _space_install(str(item.install), item.protected, run.parent, item.install_pin) as install:
        require(install is not None and os.listdir(directory) == [run.name])
        case = _case(run.parent, run, directory, owning, item.cleanup_pin[1])
        with _directory(directory, run.name, ".", expected=case) as fd:
            require(set(os.listdir(fd)) == {"modules", "scenario.txt"})
            snapshot = _survey(fd, owning.st_dev, owning.st_uid, special_hidden=False)
            require(snapshot.keys() == item.manifest.keys() | {"modules", "scenario.txt"})
            compare_manifest(item, snapshot)
            expected_fixture_plan(snapshot, module, permissions, may_repair_work=False)
            for relative in ("modules", f"modules/{module}"):
                entry = snapshot[relative]
                require(stat.S_IMODE(entry.st_mode) == 0o500
                        and entry.st_ctime_ns <= item.life["events_ns"][4] + NS)
            verify_scenario(fd, owning, case, item, ledger, snapshot["scenario.txt"])
    return module, survey_signature(snapshot)


def verify_deferred_m7(root, item, permissions, ledger):
    # No read/stat payload access and no implicit admission of log files.
    with _generation(root, item.path.parent, item.cleanup_pin[0]) as (_, directory, owning):
        case = _case(item.path.parent, item.path, directory, owning, item.cleanup_pin[1])
        with _directory(directory, item.path.name, ".", expected=case) as fd:
            entries = set(os.listdir(fd))
            allowed = {"modules", "scenario.txt", "game-upper", "game-work"}
            if entries != allowed:
                raise CleanupFailure(errno.EINVAL, "unapproved_case_entry")
            scenario = verify_scenario(fd, owning, case, item, ledger)
    verified = verify_case(root, item, fixture_permissions=permissions)
    signature = verified[2]
    if {path.split("/", 1)[0] for path in signature} != allowed:
        raise CleanupFailure(errno.ESTALE, "unapproved_case_entry")
    require(signature["scenario.txt"] == scenario)
    return verified


def cleanup_leftovers(root, paths, witness, state, *, podman, cleanup=cleanup_owned_fixture,
                      remove_generation=remove_empty_generation, execute=False, outcomes=None):
    """One M12 historical recovery, with M7 deferred entirely until M4 succeeds."""
    if execute:
        try:
            os.stat(LEFTOVERS_REPORT, dir_fd=state, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(errno.EEXIST, "leftover cleanup report already exists")
    prior = read_prior_stop(state)
    m11 = read_m11_stop(state)
    initial, items = evidence_paths(paths, witness, state)
    seals = [item.seals for item in items]
    ledgers = {"M4": scenario_ledger(state, items[0])}
    outcomes = [] if outcomes is None else outcomes

    def recheck_evidence():
        witness_seal, current = evidence_paths(paths, witness, state)
        require(witness_seal == initial and [item.seals for item in current] == seals
                and read_prior_stop(state) == prior and read_m11_stop(state) == m11
                and all(scenario_ledger(state, item) == ledgers[item.attempt]
                        for item in items if item.attempt in ledgers))

    for item in items:
        verify_case_identity(root, item)
    idle(podman)
    first, second = items
    with _absolute_directory(first.original / "modules") as source:
        permissions = source, identity(os.fstat(source))
        initial_m4 = verify_residual_m4(root, first, permissions, ledgers["M4"])
        journal(first.life, podman)
        absence(first.life, podman)
        if not execute:
            return

        report = os.open(LEFTOVERS_REPORT, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=state)
        try:
            record(report, {"record": "historical_leftovers_selected", "count": 2,
                            "exact_118_and_m11_records": True,
                            "m4_case_and_generation_unchanged": True,
                            "m4_scenario_content_compared": ledgers["M4"] is not None, "m7_full_evidence_deferred": True})
            os.fsync(state)
            for item in (first, second):
                removed = False
                attempt = item.attempt
                # Only report a count from a freshly validated survey, not the sealed expectation.
                surveyed_entries = None
                try:
                    recheck_evidence()
                    opened_proof = nullcontext(source) if item is first else _absolute_directory(item.original / "modules")
                    with opened_proof as proof:
                        permission = proof, identity(os.fstat(proof))
                        if item is first:
                            module, signature = verify_residual_m4(root, item, permission, ledgers["M4"])
                            require((module, signature) == initial_m4)
                        else:
                            ledgers["M7"] = scenario_ledger(state, item)
                            module, _, signature, _ = verify_deferred_m7(root, item, permission, ledgers["M7"])
                            record(report, {"record": "historical_scenario_proof", "attempt": "M7",
                                            "content_compared": ledgers["M7"] is not None})
                        surveyed_entries = len(signature)
                        idle(podman)
                        journal(item.life, podman)
                        absence(item.life, podman)

                        def permission_event(event, metadata):
                            if event == "permission_plan":
                                require(metadata == {
                                    "work_0000": int(item is second), "fixture_copy_0500": 2})
                            record(report, {"record": "historical_permission_event", "attempt": attempt,
                                            "event": event, **metadata})

                        def work_event(event, metadata):
                            record(report, {"record": "historical_work_event", "attempt": attempt,
                                            "event": event, **metadata})

                        def space_count(count):
                            require(count == (0 if item is first else item.counts[2]))

                        token, ident = item.life["label_token"], item.life["container_id"]
                        cleanup(item.path.parent, item.path, removal=RemovalReceipt(
                            ident, token, True, True, *item.cleanup_pin,
                        ), approved_install=item.install, protected=item.protected,
                            install_identity=item.install_pin, record_space_count=space_count,
                            verified_current_module=module, verified_visible_snapshot=signature,
                            allow_kernel_whiteout=item is second, record_work_event=work_event,
                            approved_fixture_modules_fd=permission[0], approved_fixture_modules_identity=permission[1],
                            record_permission_event=permission_event)
                        remove_generation(root, item.path.parent, generation_identity=item.cleanup_pin[0])
                        removed = True
                    recheck_evidence()
                except (Blocked, CleanupFailure, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
                    scope = getattr(error, "relative_path", "").split("/", 1)[0]
                    failure = {"record": "historical_leftovers_case", "attempt": attempt, "removed": removed,
                               "visible_entries": surveyed_entries, "errno": getattr(error, "errno", None) or errno.EINVAL,
                               "scope": scope if scope in {".", "modules", "game-work", "game-upper",
                                                           "unapproved_case_entry"} else "other"}
                    outcomes.append(failure)
                    record(report, failure)
                    raise
                done = {"record": "historical_leftovers_case", "attempt": attempt, "removed": True,
                        "visible_entries": surveyed_entries, "errno": None, "scope": None}
                outcomes.append(done)
                record(report, done)
        finally:
            os.close(report)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        super().error("invalid arguments")


def main(argv=None):
    cli = Parser(description=__doc__, allow_abbrev=False)
    for argument in ("m4-case", "m7-case", "witness", "sha", "reviewed-tree"):
        cli.add_argument("--" + argument, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--continue-m4", action="store_true", help="check the original §11.4 historical evidence")
    mode.add_argument("--resume-leftovers", action="store_true", help="use the exact §11.6 stopped-cleanup evidence")
    cli.add_argument("--execute", action="store_true", help="perform the witnessed one-shot residual cleanup (requires --resume-leftovers)")
    args = cli.parse_args(argv)
    if args.execute and not args.resume_leftovers:
        print(json.dumps({"ok": False, "mode": "execute", "removed_all": False, "cases": [],
                          "errno": errno.EINVAL, "reason": "explicit_continuation_required"}), flush=True)
        return 1
    outcomes = []
    try:
        root = fixture.DECK_TEST_ROOT
        paths = explicit_paths(root, (args.m4_case, args.m7_case))
        bound_checkout(args.sha, args.reviewed_tree)
        lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        with locked_state(deck, SimpleNamespace(lock=lock)) as state:
            guard.require_rootless(timeout=5)
            fixture.private_parent(root)
            if args.resume_leftovers:
                cleanup_leftovers(root, paths, args.witness, state, podman=guard.run_podman,
                                  execute=args.execute, outcomes=outcomes)
                gaps = None
            else:
                gaps = cleanup_pair(root, paths, args.witness, state, podman=guard.run_podman,
                                    execute=False, outcomes=outcomes, continuation=args.continue_m4)
    except (Blocked, CleanupFailure, guard.Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
        result = {"ok": False, "mode": "execute" if args.execute else "preflight", "removed_all": False,
                  "cases": outcomes, "errno": getattr(error, "errno", None) or errno.EINVAL}
        if isinstance(error, TimingFailure):
            result["upper_to_create_ns"] = error.gap_ns
        print(json.dumps(result), flush=True)
        return 1
    print(json.dumps({"ok": True, "mode": "execute" if args.execute else "preflight",
                      "removed_all": args.execute, "cases": outcomes, "upper_to_create_ns": gaps}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
