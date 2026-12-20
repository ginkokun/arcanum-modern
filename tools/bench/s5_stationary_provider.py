"""Tracked, private Deck provider for the single stationary diagnostic only."""
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
import math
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
from s5_mount_fixture_cleanup import (
    CleanupFailure, RemovalReceipt, capture_fixture_identity, cleanup_owned_fixture, remove_empty_generation,
)
from s5_stationary import BackupProof, Blocked, Result
from s5_stationary_backend import Snapshot
from s5_stationary_boundary import (
    CONTROL_RECEIPT, approved_build, checked_container_options, claim_in_state, locked_state, verify_claim,
    prepare_overlay, require, strict_manifest,
)
from s5_stationary_display import require_display
from s5_stationary_mount_fixture import DECK_TEST_ROOT, private_parent, recheck_container_absence
from s5_stationary_podman import (
    PrivateLog, RootlessOwnedTransport, process_readonly_file_identities, verify_owned_mounts,
)
from s5_stationary_wire import pairs
from s5_stationary_cleanup_diagnostics import _approved_fixture_module, owned_failure_record

M12_BASE = "ff836de0b817cddb3260fcd64b94faaf12b8ac41"
SHUTDOWN = "1aa0eb12ee3fff633dab828b7ce6b41288c3d11d"
ADMISSION = ".s5-stationary-m12-approval.json"
PRIVATE_EVIDENCE = ".s5-stationary-m12-private"
REQUIRED_CHECKS = {"linux", "hd-sanitizers", "changed-format"}
BLOB = re.compile(r"[a-f0-9]{64}")
COMMIT = re.compile(r"[a-f0-9]{40}")
FLAGS = {
    "ARC_BENCH": "ON", "ARC_HD_SLICE": "ON", "CMAKE_BUILD_TYPE": "RelWithDebInfo",
    "SDL_WAYLAND": "OFF", "SDL_OPENGL": "OFF", "CMAKE_C_FLAGS": "-ftls-model=initial-exec",
}
DEPS = {"FPATTERN": "v1.9.1", "SDL3": "release-3.4.8",
        "SDL3_MIXER": "release-3.2.2", "ZLIB": "v1.3.2"}
SCRIPT = "tools/deck/bench-package.sh"
_ENGINE_LOG = "engine.private.log"
_ENGINE_LOG_CLASS = "engine_private_log"
_NS = 10**9
# Bound the journal read to one run, plus the already bounded Podman teardown.
_MAX_LIFECYCLE_WINDOW = (deck.BUDGET + 180) * _NS
_AFTER_ATTACH = ("create", "init", "start", "attach", "died", "cleanup", "remove")
_BEFORE_ATTACH = ("create", "init", "died", "cleanup", "remove")


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _event_stamp(nanoseconds):
    seconds, fraction = divmod(nanoseconds, _NS)
    prefix = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{prefix}.{fraction:09d}Z"


def _engine_log_lifecycle(removal, begin, end, attach_attempted, podman):
    """Use owned journal event times only; the host clock bounds the query."""
    def check(condition):
        if not condition:
            raise CleanupFailure(errno.EINVAL, _ENGINE_LOG_CLASS)

    check(_hex(removal.container_id, BLOB) and type(removal.label_token) is str
          and re.fullmatch(r"[a-f0-9]{32}", removal.label_token)
          and removal.ownership_verified is True and removal.absent_after_removal is True
          and type(begin) is int and type(end) is int and 0 < begin < end < 2**63
          and end - begin <= _MAX_LIFECYCLE_WINDOW and type(attach_attempted) is bool)
    try:
        # Podman supports these exact filters even after the container is
        # gone. Recheck every row instead of trusting filtering alone.
        result = podman("events", "--since", _event_stamp(begin), "--until", _event_stamp(end),
                        "--stream=false", "--filter", "type=container", "--filter",
                        f"container={removal.container_id}", "--filter",
                        f"label={guard.LABEL}={removal.label_token}", "--format", "json", timeout=8)
        # Podman can print a journal read error and still exit successfully.
        check(result.returncode == 0 and result.stderr == "" and type(result.stdout) is str
              and len(result.stdout) <= 32 * 1024 and len(result.stdout.encode("utf-8")) <= 32 * 1024)
        statuses = _AFTER_ATTACH if attach_attempted else _BEFORE_ATTACH
        rows = result.stdout.splitlines()
        check(len(rows) == len(statuses))
        times = {}
        last, name = begin, None
        for line, status in zip(rows, statuses):
            row = json.loads(line, object_pairs_hook=pairs)
            check(type(row) is dict and row.get("Type") == "container" and row.get("Status") == status
                  and row.get("ID") == removal.container_id and row.get("Image") == deck.IMAGE)
            attributes, stamp, row_name = row.get("Attributes"), row.get("timeNano"), row.get("Name")
            check(type(attributes) is dict and attributes.get(guard.LABEL) == removal.label_token
                  and type(stamp) is int and last < stamp < end
                  and type(row_name) is str and re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", row_name)
                  and (name is None or row_name == name))
            last, name = stamp, row_name
            times[status] = stamp
    except (ValueError, Blocked, RecursionError, OverflowError):
        raise CleanupFailure(errno.EINVAL, _ENGINE_LOG_CLASS) from None
    except (OSError, subprocess.SubprocessError):
        raise CleanupFailure(errno.EIO, _ENGINE_LOG_CLASS) from None
    return times["create"], times["died"]


def _path(value):
    require(type(value) is str and value.startswith("/") and not guard.UNSAFE.search(value)
            and all(part not in ("", ".", "..") for part in value[1:].split("/")))
    path = Path(value)
    require(path.resolve(strict=True) == path)
    return path


def parse_admission(raw):
    row = json.loads(raw, object_pairs_hook=pairs)
    require(type(row) is dict and set(row) == {
        "m12", "reviewed_head", "tree", "checks", "review", "review_model", "fixture", "install", "store",
        "live", "protected", "prior_elapsed_ms", "seed_map", "tile", "origin", "refresh",
        "image_id", "compiler", "cache_sha256", "binary_sha256", "zip_sha256",
        "store_sha256", "pack_manifest_sha256", "local_dependencies", "default_cache_absent", "no_game",
    })
    for name in ("m12", "reviewed_head", "tree"):
        require(_hex(row[name], COMMIT))
    for name in ("cache_sha256", "binary_sha256", "zip_sha256", "store_sha256", "pack_manifest_sha256"):
        require(_hex(row[name], BLOB))
    require(type(row["image_id"]) is str and row["image_id"].startswith("sha256:")
            and _hex(row["image_id"][7:], BLOB))
    require(type(row["compiler"]) is str and re.fullmatch(r"[A-Za-z0-9_.+-]+ [0-9][A-Za-z0-9_.+-]*",
                                                          row["compiler"]))
    require(type(row["checks"]) is dict and set(row["checks"]) == REQUIRED_CHECKS
            and all(type(run) is int and run > 0 for run in row["checks"].values()))
    require(row["review_model"] in {"Astra 6.3 High", "Astra 6.2 High"})
    require(type(row["review"]) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", row["review"]))
    require(type(row["seed_map"]) is int and 0 < row["seed_map"] < 2**31)
    for name in ("tile", "origin"):
        require(type(row[name]) is list and len(row[name]) == 2
                and all(type(value) is int and -(2**31) <= value < 2**31 for value in row[name]))
    require(type(row["refresh"]) in (int, float) and math.isfinite(row["refresh"])
            and 0 < row["refresh"] < 1000)
    require(type(row["no_game"]) is dict and set(row["no_game"]) == {"sha", "positive", "negative", "cleanup", "tmp_entries"}
            and row["no_game"]["sha"] == row["m12"]
            and all(row["no_game"][name] is True for name in ("positive", "negative", "cleanup"))
            and type(row["no_game"]["tmp_entries"]) is int and row["no_game"]["tmp_entries"] >= 0)
    require(type(row["local_dependencies"]) is dict and not row["local_dependencies"]
            and row["default_cache_absent"] is True)
    require(type(row["protected"]) is list and 0 < len(row["protected"]) < 20)
    return row


def _mode_identity(entry):
    return entry.st_dev, entry.st_ino, entry.st_uid, entry.st_mode


@contextmanager
def _modules_directory(parent, name, expected):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        require(_mode_identity(os.fstat(fd)) == expected)
        yield fd
    finally:
        os.close(fd)


def _modules_modes(fd, manifest, *, owned_device=None, before=None):
    """Read anchored mode identities, or normalize only previously pinned copy dirs."""
    files, folders = manifest
    require(before is None or owned_device is not None)
    root_uid = os.getuid()
    modes = {}

    def record(relative, identity):
        if owned_device is not None:
            require(identity[0] == owned_device and identity[2] == root_uid)
        if before is not None:
            require(identity == before.get(relative))
        modes[relative] = identity

    def walk(directory, relative):
        entry = _mode_identity(os.fstat(directory))
        require(stat.S_ISDIR(entry[3]))
        record(relative, entry)
        if before is not None and stat.S_IMODE(entry[3]) != 0o700:
            os.fchmod(directory, 0o700)
            modes[relative] = _mode_identity(os.fstat(directory))
            require(modes[relative] == (*entry[:3], stat.S_IFDIR | 0o700))
        with os.scandir(directory) as scan:
            for child in scan:
                name = f"{relative}/{child.name}" if relative != "." else child.name
                meta = child.stat(follow_symlinks=False)
                identity = _mode_identity(meta)
                if name in folders:
                    require(stat.S_ISDIR(meta.st_mode))
                    with _modules_directory(directory, child.name, identity) as sub:
                        walk(sub, name)
                else:
                    require(name in files and stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)
                    record(name, identity)

    walk(fd, ".")
    require(modes.keys() == files.keys() | folders | {"."})
    return modes


def _stage_modules(source, case, case_identity, original):
    """Copy the approved modules, then change modes only on this new copy's dirs."""
    destination = case / "modules"
    with deck.copies.directory_fd(source) as source_fd, deck.copies.directory_fd(case) as case_fd:
        case_stat = os.fstat(case_fd)
        require((case_stat.st_dev, case_stat.st_ino) == case_identity
                and case_stat.st_uid == os.getuid() and case_stat.st_mode == stat.S_IFDIR | 0o700)
        pristine = _modules_modes(source_fd, original)
        shutil.copytree(source, destination, symlinks=True)
        require(strict_manifest(deck.copies, destination) == original)
        copied = _mode_identity(os.stat("modules", dir_fd=case_fd, follow_symlinks=False))
        with _modules_directory(case_fd, "modules", copied) as copy_fd:
            modes = _modules_modes(copy_fd, original, owned_device=case_stat.st_dev)
            # Copy-created identities must not alias the approved fixture.
            require(not ({value[:2] for value in modes.values()} &
                         {value[:2] for value in pristine.values()}))
            files, folders = original
            require(all(modes[name][3] == pristine[name][3] for name in files))
            normalized = _modules_modes(copy_fd, original, owned_device=case_stat.st_dev, before=modes)
            require(all(normalized[name] == (*modes[name][:3], stat.S_IFDIR | 0o700)
                        for name in folders | {"."}))
            require(all(normalized[name] == modes[name] for name in files))
            require(_modules_modes(copy_fd, original, owned_device=case_stat.st_dev) == normalized)
        require(_modules_modes(source_fd, original) == pristine)
    # strict_manifest compares file paths, sizes and digests, and directory
    # paths, not modes. The only intentional mode difference is the separately
    # verified 0700 on the newly owned directory tree.
    require(original == strict_manifest(deck.copies, source)
            == strict_manifest(deck.copies, destination))
    return normalized


def _recheck_staged_modules(case, case_identity, manifest, modes):
    with deck.copies.directory_fd(case) as case_fd:
        entry = os.fstat(case_fd)
        require((entry.st_dev, entry.st_ino) == case_identity)
        with _modules_directory(case_fd, "modules", modes["."]) as copy_fd:
            require(_modules_modes(copy_fd, manifest, owned_device=entry.st_dev) == modes)


class DeckStationaryProvider:
    max_log = deck.scenario.MAX_LOG
    max_line = deck.scenario.MAX_LINE

    def __init__(self, engine, *, clock=time.monotonic, wall_clock=time.time_ns):
        self.engine, self.clock, self.wall_clock = engine, clock, wall_clock
        self.lock = deck.alignment_home() / "Games/Arcanum-dev/state/heavy.lock"
        self.reserved = False
        self.generation = self.case = self.ids = self.raw = None
        self.reader = self.writer = None
        self.engine_log_identity = self.engine_log_query_begin = None
        self.verified_container = None
        self.prepared_proven = False
        self.transport = RootlessOwnedTransport(guard, clock=clock)
        self.safe_facts = {}
        self.started = self.finished = None
        self.private_evidence_id = None
        self.install_identity = None
        self.reservation_identity = None

    @contextmanager
    def locked(self):
        with locked_state(deck, SimpleNamespace(lock=self.lock)) as self.state:
            yield

    def _receipt(self):
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(ADMISSION, flags, dir_fd=self.state), "rb") as stream:
            before = os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
                    and before.st_nlink == 1 and stat.S_IMODE(before.st_mode) == 0o400
                    and 0 < before.st_size <= 16_384)
            raw = stream.read(16_385)
            after = os.fstat(stream.fileno())
            require(len(raw) == before.st_size and before.st_ino == after.st_ino
                    and before.st_mtime_ns == after.st_mtime_ns and before.st_ctime_ns == after.st_ctime_ns)
        return raw, (before.st_dev, before.st_ino)

    def prior(self):
        # Admission is opened only under the canonical lock. The CLI starts the
        # exact known plan from this receipt, not from caller-provided timing.
        with self.locked():
            self.raw = self._receipt()
            self.approval = parse_admission(self.raw[0])
        return self.approval["prior_elapsed_ms"]

    def _marker_absent(self, marker):
        try:
            os.stat(marker, dir_fd=self.state, follow_symlinks=False)
        except FileNotFoundError:
            return
        except OSError:
            raise Blocked(Result.PREFLIGHT) from None
        # Do not parse it. Even an empty, malformed or linked entry is spent.
        raise Blocked(Result.PREFLIGHT)

    def _unspent(self):
        self._marker_absent(CONTROL_RECEIPT)

    def _verify_display(self, timeout=3):
        require(timeout > 0 and deck.connection() == self.conn)
        warning = require_display(self.conn, self.approval["refresh"], timeout=timeout)
        require(deck.connection() == self.conn)
        self.safe_facts["xwayland_warning"] = self.safe_facts.get("xwayland_warning", False) or warning

    def _idle(self):
        guard.check_containers(deck.IMAGE)
        for name in ("arcanum-ce", "arcanum-modern", "Arcanum.exe"):
            seen = subprocess.run(("pgrep", "-x", name), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=5)
            require(seen.returncode == 1)

    def _image(self):
        image = guard.run_podman("image", "inspect", "--format", "{{.Id}}", deck.IMAGE, timeout=5)
        require(image.returncode == 0 and image.stdout.strip().removeprefix("sha256:") == self.approval["image_id"][7:])

    def _store(self):
        store = self.args.store
        deck.require_same_pack_store(store, self.approval["store_sha256"])
        active = json.loads(deck.copies.blob(store / "active", 256))
        require(type(active) is list and len(active) in (1, 2)
                and all(_hex(value, BLOB) for value in active))
        manifest = store / active[0] / "manifest.json"
        digest = deck.copies.sha(manifest, 8 * 1024**2)
        require(digest == self.approval["pack_manifest_sha256"])
        if hasattr(self, "active_pack"):
            require(active[0] == self.active_pack)
        else:
            self.active_pack = active[0]

    def _build(self, *, full):
        a = self.approval
        deck.checked_sha(self.engine, a["m12"])
        for path, digest in ((self.package, a["zip_sha256"]), (self.binary, a["binary_sha256"]),
                             (self.cache, a["cache_sha256"])):
            require(path.resolve(strict=True) == path and path.is_file() and deck.copies.bounded_file(path, 2 * 1024**3, deck.stream_digest) == digest)
        if not full:
            path, digest = self.compiler_pin
            require(path.resolve(strict=True) == path and deck.copies.bounded_file(path, 2 * 1024**3, deck.stream_digest) == digest)
            return
        require(deck.verify_zip(self.package, self.binary, a["m12"]) == a["binary_sha256"])
        data = deck.copies.blob(self.cache, 1024 * 1024).decode("utf-8")
        wanted = set(FLAGS) | {f"FETCHCONTENT_SOURCE_DIR_{name}" for name in DEPS}
        config = {}
        for line in data.splitlines():
            match = re.fullmatch(r"([A-Z0-9_]+):[^=]+=(.*)", line)
            if match and match[1] in wanted:
                require(match[1] not in config)
                config[match[1]] = match[2]
        require(all(config.get(name) == value for name, value in FLAGS.items()))
        compiler_rows = list(self.cache.parent.glob("CMakeFiles/*/CMakeCCompiler.cmake"))
        require(len(compiler_rows) == 1)
        compiler_file = compiler_rows[0]
        require(compiler_file.resolve(strict=True) == compiler_file)
        compiler_data = deck.copies.blob(compiler_file, 1024 * 1024).decode("utf-8")
        cv = [re.findall(r'^set\(CMAKE_C_COMPILER_' + key + r' "([^"]+)"\)$',
                         compiler_data, re.MULTILINE) for key in ("ID", "VERSION")]
        require(all(len(value) == 1 for value in cv)
                and " ".join(value[0] for value in cv) == a["compiler"])
        self.compiler_pin = compiler_file, deck.digest(compiler_file)
        require(all(not config.get(f"FETCHCONTENT_SOURCE_DIR_{name}") for name in DEPS))

    def _verify_revision(self):
        # The final merge SHA cannot be embedded in the code it identifies.
        # The separately reviewed local approval pins that SHA and the PR
        # head/tree; tracked code pins the first parent to the exact #119 merge.
        a = self.approval
        approved_build(deck, self.engine, a["m12"], a["m12"], a["tree"], a["tree"], ancestry=M12_BASE)
        git = ("git", "--no-replace-objects", "-C", str(self.engine))
        require(deck.output(*git, "rev-parse", a["reviewed_head"] + "^{tree}") == a["tree"])
        require(deck.output(*git, "rev-parse", a["m12"] + "^1") == M12_BASE)
        require(deck.output(*git, "rev-parse", a["m12"] + "^2") == a["reviewed_head"])
        deck.output(*git, "merge-base", "--is-ancestor", SHUTDOWN, a["m12"])
        changed = deck.output(*git, "diff", "--name-only", M12_BASE, a["m12"]).splitlines()
        require(changed and all(path.startswith("tools/bench/") for path in changed))
        files = ("s5_stationary_cli.py", "s5_stationary_provider.py", "s5_stationary_backend.py",
                 "s5_stationary_wire.py", "s5_stationary_mountinfo.py", "s5_stationary_podman.py",
                 "s5_stationary_boundary.py", "s5_stationary.py", "s5_mount_fixture_cleanup.py",
                 "s5_stationary_mount_fixture.py", "deck_copy_tree.py",
                 "s5_stationary_cleanup_diagnostics.py", "s5_stationary_display.py", "deck_guard.py")
        codec = "tools/world-updates/package.py"
        deck.driver_receipt(self.engine, a["m12"], self.engine / deck.ARD_PATH,
                            {SCRIPT: self.engine / SCRIPT, codec: self.engine / codec} |
                            {f"tools/bench/{name}": self.engine / "tools/bench" / name for name in files})

    def verify_locked(self, plan):
        self._unspent()
        require(self.raw == self._receipt())
        a = self.approval
        self._verify_revision()
        private_parent(DECK_TEST_ROOT)
        require(shutil.disk_usage(DECK_TEST_ROOT).free >= 5 * 1024**3)
        self.args = SimpleNamespace(engine=self.engine, sha=a["m12"], lock=self.lock,
                                    **{key: _path(a[key]) for key in ("fixture", "install", "store")})
        self.live = _path(a["live"])
        self.args.protected = [_path(path) for path in a["protected"]]
        self.args.out = DECK_TEST_ROOT / ".s5-preflight-uncreated"
        self._validate_generation_paths(staged=False)
        require(self.live in self.args.protected)
        self.conn = deck.connection()
        self._verify_display()
        deck.require_ac()
        self._idle()
        self._image()
        build = self.engine / "build/linux-x64-bench"
        self.cache, self.binary = build / "CMakeCache.txt", build / "arcanum-ce"
        self.package = self.engine / "dist/bench" / a["m12"] / "ArcanumModern-linux-x64.zip"
        self._build(full=True)
        self._store()
        with deck.copies.directory_fd(self.args.install) as install_fd:
            deck.check_install_receipt(self.args.install, self.args.protected, install_fd=install_fd)
            install_st = os.fstat(install_fd)
            self.install_identity = install_st.st_dev, install_st.st_ino
        self.install_manifest = deck.tree_fingerprint(self.args.install, require_content=True)
        deck.fixture_valid(self.args.fixture)
        _, _, module, _, _ = deck.copies.fixture(self.args.fixture, guard.APPROVED_FIXTURE)
        deck.copies.check_overlay(self.args.install, self.package, a["zip_sha256"])
        deck.copies.approved_sources(self.args.install, module)

        self.generation = Path(tempfile.mkdtemp(prefix="S5-mount-fixture-", dir=DECK_TEST_ROOT))
        self.args.out = self.generation
        _, paths, lock = self._validate_generation_paths(staged=True)
        require(lock == self.lock and all(paths[key] == getattr(self.args, key) for key in paths))
        self.case = self.generation / "positive"
        self.case.mkdir(mode=0o700)
        self.ids = capture_fixture_identity(DECK_TEST_ROOT, self.generation, self.case)
        source = self.args.fixture / "modules"
        original = strict_manifest(deck.copies, source)
        self.live_before = strict_manifest(deck.copies, self.live)
        self.staged_module_modes = _stage_modules(source, self.case, self.ids[1], original)
        require(capture_fixture_identity(DECK_TEST_ROOT, self.generation, self.case) == self.ids)
        (self.case / "scenario.txt").write_bytes(plan)
        prepare_overlay(self.case)
        fd = os.open(self.case / _ENGINE_LOG, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
        self.writer = os.fdopen(fd, "wb")
        log = os.fstat(self.writer.fileno())
        self.engine_log_identity = (log.st_dev, log.st_ino)
        self.reader = PrivateLog(self.case / _ENGINE_LOG, self.max_log, clock=self.clock)
        self.first = self.manifests()
        require(self.first.source == self.first.copy == original
                and self.first.live == self.live_before)
        self.safe_facts |= {"m12": a["m12"], "tree": a["tree"], "sdk_image_id": a["image_id"],
                           "binary_sha256": a["binary_sha256"], "zip_sha256": a["zip_sha256"],
                           "store_sha256": a["store_sha256"],
                           "pack_manifest_sha256": a["pack_manifest_sha256"],
                           "bench": True, "hd": True,
                           "dependency_sources": DEPS.copy(),
                           "compiler": a["compiler"], "compiler_record_sha256": self.compiler_pin[1]}
        return SimpleNamespace(sha=a["m12"], mode=(3440, 1440, a["refresh"]),
                               tile=tuple(a["tile"]), origin=tuple(a["origin"]))

    def _validate_generation_paths(self, *, staged):
        # Before staging, the probe itself is a nonexistent child of the
        # real test root. After staging, use a nonexistent child of the actual
        # generation; the existing guard always requires an existing parent.
        args = self.args
        inputs = {key: getattr(args, key) for key in ("engine", "fixture", "install", "store")}
        all_inputs = tuple(inputs.values())
        require(all(not guard.overlaps(left, right) for i, left in enumerate(all_inputs)
                    for right in all_inputs[i + 1:]))
        require(all(not guard.overlaps(args.out, path)
                    for path in (*inputs.values(), args.lock, *args.protected)))
        probe = args.out / ".uncreated" if staged else args.out
        return guard.check_paths(probe, inputs, args.lock, args.protected)

    def manifests(self):
        return Snapshot(strict_manifest(deck.copies, self.args.fixture / "modules"),
                        strict_manifest(deck.copies, self.case / "modules"),
                        strict_manifest(deck.copies, self.live))

    def post_manifests(self):
        def read(root):
            try:
                return strict_manifest(deck.copies, root)
            except (Exception, KeyboardInterrupt):
                return None

        # A bad copied file must not erase the two independent protected-tree
        # checks. Unavailable evidence cannot compare equal to preflight.
        return Snapshot(read(self.args.fixture / "modules"),
                        read(self.case / "modules"), read(self.live))

    def prepare_owned(self, plan, deadline):
        self.deadline = deadline
        args = self.args
        socket, auth = self.conn[1:3]
        opts = checked_container_options(deck, args, self.case, self.package, self.conn,
                                         self.approval["seed_map"])

        def verify(doc, ident, token):
            # The transport's exact ID/label/PID inspection precedes this callback.
            # Capture only the ownership facts for later cleanup, even if a
            # separate option or kernel mount check refuses the launch.
            self.verified_container = ident, token
            verify_owned_mounts(doc, ident=ident, token=token, label=guard.LABEL, args=args,
                                run=self.case, snapshot=self.package, scenario_path=deck.SCENARIO_PATH,
                                socket=socket, xauth=auth)
            image = doc.get("Image")
            require(type(image) is str and image.removeprefix("sha256:") == self.approval["image_id"][7:])

        def bound_files(pid):
            expected = []
            for path in (self.package, self.case / "scenario.txt"):
                with deck.copies.directory_fd(path.parent) as fd:
                    info = os.stat(path.name, follow_symlinks=False, dir_fd=fd)
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                    expected.append((info.st_dev, info.st_ino))
            require(process_readonly_file_identities(pid) == tuple(expected))

        self.engine_log_query_begin = self.wall_clock()
        self.transport.prepare(opts, deadline=deadline, verify=verify, install=args.install, run=self.case,
                               bound_files=bound_files)
        self.transport.reverify_prepared(deadline)
        self.prepared_proven = True

    def reverify_locked(self, plan):
        require(self.raw == self._receipt() and capture_fixture_identity(
            DECK_TEST_ROOT, self.generation, self.case) == self.ids)
        private_parent(DECK_TEST_ROOT)
        deck.require_ac()
        require(deck.connection() == self.conn)
        self._idle()
        self._image()
        self._store()
        require(self.manifests() == self.first
                and deck.tree_fingerprint(self.args.install, require_content=True) == self.install_manifest
                and deck.copies.blob(self.case / "scenario.txt", 1024) == plan)
        _recheck_staged_modules(self.case, self.ids[1], self.first.copy, self.staged_module_modes)
        self._build(full=False)

    def claim(self, plan_hash):
        self._unspent()
        self.transport.reverify_prepared(self.deadline)
        self.reservation_identity = claim_in_state(self.state, self.args, plan_hash, deck, created=self._reserved)

    def _reserved(self):
        self.reserved = True

    def start_verified_owned(self, plan, deadline):
        require(self.reserved)
        def before_attach():
            verify_claim(self.state, self.reservation_identity, self.approval["m12"], sha256(plan).hexdigest())
            self._verify_display(timeout=min(3, deadline - self.clock()))
            self.started = self.wall_clock() // 10**9

        return self.transport.attach_prepared(log=self.writer, deadline=deadline, before_attach=before_attach)

    @property
    def preparation_retained(self):
        return self.generation is not None and os.path.lexists(self.generation)

    @property
    def attached_child(self):
        return self.transport.child

    def wait_chunks(self, process, deadline):
        yield from self.reader.until_exit(process, deadline)

    def remaining_chunks(self, process):
        yield from self.reader.trailing()

    def terminal(self, process, deadline):
        if process.poll() is not None:
            return process.returncode, False
        try:
            return process.wait(timeout=max(0, deadline - self.clock())), False
        except subprocess.TimeoutExpired:
            return None, True

    def stop_owned(self, process):
        self.transport.stop()
        if self.started is not None and self.finished is None:
            self.finished = self.wall_clock() // 10**9

    def _removal_receipt(self):
        require(self.verified_container == (self.transport.owned.id, self.transport.owned.token))
        require(self.transport.cleanup_attempted and not self.transport.cleanup_failed)
        removal = RemovalReceipt(*self.verified_container, True, True, *self.ids)
        recheck_container_absence(removal)
        return removal

    def _write_private_copy_manifest(self, snapshot):
        files, dirs = snapshot.copy
        evidence = {"m12": self.approval["m12"], "started": self.started, "finished": self.finished,
                    "files": [{"path": p, "size": size, "sha256": sha}
                              for p, (size, sha) in sorted(files.items())],
                    "directories": sorted(dirs)}
        self._write_private_attempt_record("copy-manifest.json", evidence)

    def _write_private_attempt_record(self, filename, evidence):
        encoded = (json.dumps(evidence, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        # No caller-selected destination. Use the already locked canonical state
        # dir with a new private attempt subdirectory, not the copy being removed.
        create = self.private_evidence_id is None
        if create:
            os.mkdir(PRIVATE_EVIDENCE, 0o700, dir_fd=self.state)
            created = os.stat(PRIVATE_EVIDENCE, dir_fd=self.state, follow_symlinks=False)
            expected = (created.st_dev, created.st_ino)
        else:
            expected = self.private_evidence_id
        directory = os.open(PRIVATE_EVIDENCE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.state)
        try:
            st = os.fstat(directory)
            require(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
                    and st.st_dev == os.fstat(self.state).st_dev)
            identity = (st.st_dev, st.st_ino)
            require(identity == expected)
            fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
            with os.fdopen(fd, "wb") as stream:
                require(stream.write(encoded) == len(encoded))
                stream.flush()
                os.fsync(stream.fileno())
                written = os.fstat(stream.fileno())
                require(written.st_uid == os.getuid() and stat.S_ISREG(written.st_mode)
                        and stat.S_IMODE(written.st_mode) == 0o600 and written.st_size == len(encoded)
                        and written.st_nlink == 1)
            current_file = os.stat(filename, dir_fd=directory, follow_symlinks=False)
            require((current_file.st_dev, current_file.st_ino, current_file.st_size, current_file.st_mode,
                     current_file.st_ctime_ns, current_file.st_mtime_ns) ==
                    (written.st_dev, written.st_ino, written.st_size, written.st_mode,
                     written.st_ctime_ns, written.st_mtime_ns))
            os.fsync(directory)
            current = os.stat(PRIVATE_EVIDENCE, dir_fd=self.state, follow_symlinks=False)
            require((current.st_dev, current.st_ino) == identity)
            os.fsync(self.state)
            self.private_evidence_id = identity
        finally:
            os.close(directory)

    def _record_copy_refusal(self, reason):
        # Fixed, local-only diagnostic, outside the retained modules tree.
        try:
            with deck.copies.directory_fd(self.case) as directory:
                current = os.fstat(directory)
                require((current.st_dev, current.st_ino) == self.ids[1])
                fd = os.open("copy-classification.private.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    json.dump({"reason": reason}, stream)
        except (Exception, KeyboardInterrupt):
            pass

    def classify_owned_copy(self, snapshot):
        try:
            self._removal_receipt()
            require(snapshot.copy is not None and self.transport.running_confirmed
                    and capture_fixture_identity(DECK_TEST_ROOT, self.generation, self.case) == self.ids)
            result = deck.copies.classify_stationary_copy(
                self.args.fixture, self.case / "modules", self.args.install, self.package,
                self.approval["zip_sha256"], self.started, self.finished, guard.APPROVED_FIXTURE)
            if result.get("valid") is not True or result.get("backup") is not True:
                reason = result.get("reason")
                self._record_copy_refusal(reason if type(reason) is str and re.fullmatch(r"[a-z0-9_]{1,100}", reason)
                                          else "not_verified_worldupdates_backup")
                return None
            proof = BackupProof(**{field: result[field] for field in BackupProof.__dataclass_fields__})
            require(proof.valid() and self.manifests() == snapshot)
            self._write_private_copy_manifest(snapshot)
            require(self.manifests() == snapshot
                    and capture_fixture_identity(DECK_TEST_ROOT, self.generation, self.case) == self.ids)
            return proof
        except (Exception, KeyboardInterrupt):
            self._record_copy_refusal("copy_classification_or_private_manifest_failed")
            return None

    def _record_work_event(self, event, evidence):
        filename = {
            "work_before_chmod": "cleanup-work-before-chmod.json",
            "chmod_applied": "cleanup-chmod-applied.json",
            "work_after_chmod": "cleanup-work-after-chmod.json",
        }[event]
        self._write_private_attempt_record(filename, evidence)

    def _record_permission_event(self, event, evidence):
        # The reserved live attempt never opts into fixture-directory repair.
        # Only the two count fields, with the fixture count exactly zero, may
        # enter its private pre-mutation plan.
        require(self.reserved)
        if event == "engine_log_validated":
            require(type(evidence) is dict and evidence.keys() == {"class", "size"}
                    and evidence["class"] == _ENGINE_LOG_CLASS
                    and type(evidence["size"]) is int and 0 <= evidence["size"] <= self.max_log)
            self._write_private_attempt_record("cleanup-engine-log.json", evidence)
            return
        require(event == "permission_plan"
                and type(evidence) is dict and evidence.keys() == {"work_0000", "fixture_copy_0500"}
                and type(evidence["work_0000"]) is int and evidence["work_0000"] in (0, 1)
                and type(evidence["fixture_copy_0500"]) is int and evidence["fixture_copy_0500"] == 0)
        self._write_private_attempt_record("cleanup-permission-plan.json", evidence)

    def remove_owned_copy(self):
        try:
            removal = self._removal_receipt()
            self._close_logs()
            if self.reserved:
                require(self.install_identity is not None and self.engine_log_identity is not None)
                log_lifecycle = _engine_log_lifecycle(removal, self.engine_log_query_begin, self.wall_clock(),
                                                      self.transport.attach_attempted, guard.run_podman)
                # The reserved control can only admit direct Current scratch
                # files in the exact manifest-pinned module. The install receipt
                # and the owned live removal receipt are still required.
                current_module = _approved_fixture_module(DECK_TEST_ROOT, str(self.args.fixture))
                cleanup_owned_fixture(
                    self.generation, self.case, removal=removal,
                    approved_install=self.args.install, install_identity=self.install_identity,
                    protected=self.args.protected, verified_current_module=current_module,
                    allow_kernel_whiteout=True,
                    record_work_event=self._record_work_event,
                    record_permission_event=self._record_permission_event,
                    engine_log_lifecycle=log_lifecycle, engine_log_identity=self.engine_log_identity,
                    record_space_count=lambda count: self._write_private_attempt_record(
                        "cleanup-spaces.json", {"space_entries": count}),
                )
            else:
                # Preparation cleanup must not create live attempt evidence.
                cleanup_owned_fixture(self.generation, self.case, removal=removal)
            remove_empty_generation(DECK_TEST_ROOT, self.generation, generation_identity=self.ids[0])
        except (Exception, KeyboardInterrupt) as error:
            if self.reserved:
                # The public driver still reports only CLEANUP (9). Preserve
                # the original failure even if inspection or recording fails.
                try:
                    record = owned_failure_record(error, DECK_TEST_ROOT, self.generation, self.case, self.ids)
                    self._write_private_attempt_record("cleanup-failure.json", record)
                except (Exception, KeyboardInterrupt):
                    pass
            raise
        return True

    def _close_logs(self):
        if self.reader is not None:
            self.reader.close()
        if self.writer is not None:
            self.writer.close()

    def discard_preparation(self):
        try:
            self.transport.stop()
            # On uncertain or partial creation, keep the owned scratch private
            # rather than invent a removal receipt and repair permissions.
            if self.verified_container is not None:
                require(self.first == self.manifests())
                self.remove_owned_copy()
        finally:
            self._close_logs()
