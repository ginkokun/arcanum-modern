"""Read-only proof of a copied S5 fixture and its exact WorldUpdates derivatives."""

from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile

WORLD = "ArcanumModern/world-updates"
PACKAGE_TOOL = Path(__file__).absolute().parents[1] / "world-updates/package.py"
HEX = re.compile(r"[a-f0-9]{64}")
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,11})")
MAX_FILES = 16384
MAX_BYTES = 64 * 1024 * 1024
MAX_SAVE = 256 * 1024 * 1024
MAX_ZIP = 2 * 1024**3
MAX_WORLD_BYTES = 512 * 1024 * 1024
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
README_TAIL = (
    "Restore all slot files together and restore matching package revisions. "
    "Removing a package alone does not reverse saved effects.\n"
)


class CopyError(ValueError):
    """Fixed codes only: never disclose a slot name, path or log detail."""


def need(ok, code):
    if not ok:
        raise CopyError(code)


def parts(value):
    fields = value.split("/")
    need(len(value) < 1024 and len(fields) <= 24 and not set(fields) & {"", ".", ".."}
         and not any(ch in "\\:" or ord(ch) < 32 or ord(ch) == 127 for ch in value), "unsafe_path")
    return fields


def directory(path):
    identity = path.lstat()
    need(stat.S_ISDIR(identity.st_mode), "non_directory_or_link")
    return identity


def lookup(root, value, *, optional=False, want_directory=False):
    current = root
    fields = parts(value)
    try:
        directory(root)
        for part in fields[:-1]:
            current /= part
            directory(current)
        current /= fields[-1]
        info = current.lstat()
    except FileNotFoundError:
        if optional:
            return None
        raise CopyError("required_file_missing") from None
    if want_directory:
        need(stat.S_ISDIR(info.st_mode), "non_directory_or_link")
    else:
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "non_regular_or_linked_file")
    return current


@contextmanager
def directory_fd(path):
    path = path.absolute()
    need(path.anchor == "/" and all(p not in (".", "..") for p in path.parts[1:]), "unsafe_read_path")
    fd = os.open("/", DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def bounded_file(path, limit, consume):
    with directory_fd(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
                 "non_regular_linked_or_oversized_file")
            result = consume(stream)
            after = os.fstat(stream.fileno())
            need((before.st_dev, before.st_ino, before.st_mtime_ns, before.st_ctime_ns, before.st_size)
                 == (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_ctime_ns, after.st_size),
                 "file_changed_while_reading")
            return result

def blob(path, limit):
    def consume(stream):
        data = stream.read(limit + 1)
        need(len(data) <= limit, "oversized_file")
        return data
    return bounded_file(path, limit, consume)


def sha_stream(stream, limit):
    h = hashlib.sha256()
    remaining = limit
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        remaining -= len(block)
        need(remaining >= 0, "oversized_file")
        h.update(block)
    return h.hexdigest()


def sha(path, limit=MAX_BYTES):
    return bounded_file(path, limit, lambda stream: sha_stream(stream, limit))


def tree(root):
    """List regular files and directories without following paths the game created."""
    folders, files = set(), set()

    def scan_dir(fd, prefix):
        with os.scandir(fd) as scan:
            for entry in scan:
                name = prefix + entry.name
                parts(name)
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    folders.add(name)
                    child = os.open(entry.name, DIR_FLAGS, dir_fd=fd)
                    try:
                        scan_dir(child, name + "/")
                    finally:
                        os.close(child)
                else:
                    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "non_regular_or_linked_file")
                    files.add(name)
                need(len(folders) + len(files) <= MAX_FILES, "tree_too_large")

    with directory_fd(root) as fd:
        scan_dir(fd, "")
    return files, folders

def parents(files):
    return {str(p) for name in files for p in Path(name).parents if str(p) != "."}


def normalized(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                          .encode("ascii")).hexdigest()


def fixture_manifest(root, approved):
    """Read only the bounded, pinned original manifest (not any listed payload)."""
    manifest = blob(lookup(root, "SHA256SUMS"), 1024 * 1024)
    need(hashlib.sha256(manifest).hexdigest() == approved, "unapproved_fixture_manifest")
    inventory = {}
    for line in manifest.decode("utf-8").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64}) [ *](?:\./)?(modules/.+)", line)
        need(match is not None, "invalid_fixture_manifest")
        want, path = match.groups()
        need(len(parts(path)) == 3 and path not in inventory, "invalid_fixture_manifest")
        inventory[path] = want
    need(len(inventory) == 4, "invalid_fixture_manifest")
    modules = {parts(name)[1] for name in inventory}
    need(len(modules) == 1, "invalid_fixture_module")
    module = modules.pop()
    need(IDENT.fullmatch(module), "invalid_fixture_module")
    slot_files = {Path(path).name: want for path, want in inventory.items()}
    names = {Path(name).suffix: name for name in slot_files}
    need(set(names) == {".gsi", ".tfaf", ".tfai", ".bmp"}, "invalid_fixture_slot_files")
    slot = names[".tfai"][:-5]
    need(len(slot) == 8 and IDENT.fullmatch(slot) and names[".tfaf"] == slot + ".tfaf"
         and names[".bmp"] == slot + ".bmp" and names[".gsi"].startswith(slot), "invalid_fixture_slot")
    return manifest, inventory, module, slot, slot_files


def fixture(root, approved):
    manifest, inventory, module, slot, slot_files = fixture_manifest(root, approved)
    observed, folders = tree(lookup(root, "modules", want_directory=True))
    need({"modules/" + item for item in observed} == inventory.keys()
         and folders == {module}, "unexpected_original_fixture_members")
    for path, want in inventory.items():
        need(sha(lookup(root, path), MAX_SAVE) == want, "original_fixture_digest_mismatch")
    return manifest, inventory, module, slot, slot_files


def read_registry(install, entry):
    file = lookup(install, WORLD + "/" + entry, optional=True)
    if file is None:
        return {}
    text = blob(file, 256 * 1024).decode("utf-8-sig")
    pattern = r"\{([0-9]{1,10})\}\{([a-z0-9][a-z0-9_.-]{0,62})/([1-9][0-9]{0,9})\}"
    need(not re.sub(pattern, "", text).strip(), "invalid_install_registry")
    found, ids = {}, set()
    for entry_id, package, revision in re.findall(pattern, text):
        need(int(entry_id) not in ids and package not in found and int(revision) <= 2**32 - 1,
             "invalid_install_registry")
        ids.add(int(entry_id))
        found[package] = int(revision)
        need(len(found) <= 128, "install_registry_too_large")
    return found


def package_compiler():
    # The caller binds this repository source to the reviewed driver's exact SHA.
    spec = importlib.util.spec_from_file_location("s5_trusted_world_codec", PACKAGE_TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorldBudget:
    def __init__(self):
        self.bytes = self.files = 0

    def add(self, size):
        self.bytes += size
        self.files += 1
        need(self.bytes <= MAX_WORLD_BYTES and self.files <= MAX_FILES, "worldupdates_evidence_budget_exceeded")


def load_package(install, identifier, revision, compiler, budget):
    relative = f"{WORLD}/{identifier}/{revision}"
    path = lookup(install, relative, want_directory=True)
    manifest_bytes = blob(lookup(path, "manifest.json"), MAX_BYTES)
    budget.add(len(manifest_bytes))
    manifest = json.loads(manifest_bytes, object_pairs_hook=unique_pairs)
    need(type(manifest) is dict and manifest.get("package_id") == identifier
         and type(manifest.get("revision")) is int and manifest["revision"] == revision
         and isinstance(manifest.get("module"), str) and IDENT.fullmatch(manifest["module"]), "package_identity_mismatch")
    resources = manifest.get("resources", [])
    operations = manifest.get("operations", [])
    need(isinstance(resources, list) and len(resources) <= 4096
         and isinstance(operations, list) and len(operations) <= 8192, "invalid_package_manifest")
    declared = {}
    for row in resources:
        name, want = row["path"], row["sha256"]
        need(isinstance(name, str) and isinstance(want, str) and HEX.fullmatch(want)
             and name not in ("runtime.rwp", "manifest.json") and name not in declared, "invalid_package_resource")
        compiler.relative(name)
        need(name.split("/")[0] in ("objects", "proto", "scr", "dlg"), "invalid_package_resource_namespace")
        resource = lookup(path, name)
        budget.add(resource.stat().st_size)
        need(sha(resource) == want, "install_resource_digest_mismatch")
        declared[name] = want
    runtime = blob(lookup(path, "runtime.rwp"), MAX_BYTES)
    budget.add(len(runtime))
    need(runtime == compiler.compile_manifest(manifest, path), "install_runtime_manifest_mismatch")
    declared["runtime.rwp"] = hashlib.sha256(runtime).hexdigest()
    return manifest["module"], declared, {row["id"] for row in operations}


def unique_pairs(items):
    result = {}
    for name, value in items:
        need(name not in result, "duplicate_manifest_key")
        result[name] = value
    return result


def check_overlay(install, archive, candidate_sha):
    need(isinstance(candidate_sha, str) and HEX.fullmatch(candidate_sha), "unverified_candidate_zip")
    # Hash and inspect the same no-follow file handle.
    def inspect(stream):
        need(sha_stream(stream, MAX_ZIP) == candidate_sha, "unverified_candidate_zip")
        stream.seek(0)
        with ZipFile(stream) as merged:
            members = merged.namelist()
            need(len(members) <= 12000 and len(set(members)) == len(members), "invalid_overlay_zip_members")
            entry = merged.getinfo("ArcanumModern/manifest.json")
            need(entry.file_size <= 2 * 1024 * 1024, "oversized_overlay_manifest")
            digest_map = json.loads(merged.read(entry), object_pairs_hook=unique_pairs)["sha256"]
            covered = 0
            budget = WorldBudget()
            prefix = WORLD + "/"
            for name in members:
                if name.casefold() == WORLD.casefold() or name.casefold().startswith(prefix.casefold()):
                    need(name.startswith(prefix), "noncanonical_overlay_world_root")
                    parts(name)
                    info = merged.getinfo(name)
                    kind = stat.S_IFMT(info.external_attr >> 16)
                    need(not info.is_dir() and kind in (0, stat.S_IFREG) and info.file_size <= MAX_BYTES,
                         "invalid_overlay_world_member")
                    budget.add(info.file_size)
                    protected = lookup(install, name, optional=True)
                    need(protected is not None, "overlay_world_member_missing_from_install")
                    with merged.open(info) as member:
                        archived = sha_stream(member, MAX_BYTES)
                    need(digest_map.get(name) == archived == sha(protected), "overlay_install_digest_mismatch")
                    covered += 1
            return covered

    return bounded_file(archive, MAX_ZIP, inspect)


def approved_sources(install, module):
    manual, bundled = (read_registry(install, entry) for entry in ("index.mes", "bundled.mes"))
    compiler = package_compiler()
    expected, ops, active = {}, {}, 0
    budget = WorldBudget()
    for identity, revision in (bundled | manual).items():
        target, inventory, ids = load_package(install, identity, revision, compiler, budget)
        if target.casefold() != module.casefold():
            continue
        active += 1
        ops[identity] = ids
        for name, want in inventory.items():
            expected[f"{identity}-{revision}/{name}"] = want
            need(len(expected) <= MAX_FILES, "too_many_active_package_files")
    return expected, ops, active


def clock(text, started, finished):
    need(DECIMAL.fullmatch(text) and started <= int(text) <= finished, "worldupdates_time_outside_attempt")
    return int(text)


def read_provenance(root, module, slot, backup, stamp, started, finished, ops):
    readme = blob(lookup(root, backup + "/README.txt"), 1024).decode("utf-8")
    headings = readme.split("\n", 4)
    need(len(headings) == 5 and headings[0] == "Renaissance pre-update backup"
         and headings[1].replace("\\", "/") == f"Module directory: ./Modules/{module}"
         and headings[2] == f"Loaded slot: {slot}" and headings[3].startswith("Created: ")
         and headings[4] == README_TAIL, "invalid_backup_readme")
    created = clock(headings[3][9:], started, finished)
    need(created >= stamp, "backup_chronology_mismatch")
    raw = blob(lookup(root, "updates.log"), 1024 * 1024).decode("utf-8")
    need(raw.endswith("\n") and "\r" not in raw, "invalid_worldupdates_log")
    outcomes, seen, backups, previous = [], set(), 0, started
    for line in raw[:-1].split("\n"):
        fields = line.split("\t")
        need(len(fields) == 6 and len(line) <= 4096 and not any(ord(c) < 32 for f in fields for c in f),
             "invalid_worldupdates_log")
        moment, saved, package, op, outcome, detail = fields
        logged_at = clock(moment, started, finished)
        need(logged_at >= previous and saved == slot, "worldupdates_log_identity_or_order")
        previous = logged_at
        if outcome == "backup":
            need(not backups and not outcomes and not package and not op and logged_at >= created
                 and detail.replace("\\", "/") == f"./Modules/{module}/Save/WorldUpdates/{backup}",
                 "worldupdates_backup_log_mismatch")
            backups += 1
        else:
            need(outcome not in ("failed", "conflict"), "worldupdates_failed_or_conflicting_operation")
            need(backups == 1 and outcome == "applied" and op in ops.get(package, ())
                 and (package, op) not in seen and bool(detail), "unknown_or_duplicate_worldupdates_operation")
            seen.add((package, op))
            outcomes.append((package, op, outcome))
    need(backups == 1, "worldupdates_backup_log_missing")
    return outcomes


def verify(original, copied, install, archive, candidate_sha, started, finished, approved, *, historical=False):
    """No mutation or execution. Return only counts, verdicts and normalized hashes."""
    def modules(original_manifest):
        need(blob(lookup(copied, "SHA256SUMS"), 1024 * 1024) == original_manifest, "copied_manifest_changed")
        return lookup(copied, "modules", want_directory=True)

    return _verify(original, modules, install, archive, candidate_sha, started, finished, approved, historical)


def classify_stationary_copy(original, copied_modules, install, archive, candidate_sha, started, finished, approved):
    """Read-only classification of a retained modules tree, not stationary acceptance.

    Only the approved original supplies SHA256SUMS. The caller supplies the
    already identified retained modules root and the exact candidate inputs.
    """
    return _verify(original, lambda _manifest: copied_modules,
                   install, archive, candidate_sha, started, finished, approved, False)


def _verify(original, modules, install, archive, candidate_sha, started, finished, approved, historical):
    result = {"valid": False, "original_verified": False, "pinned_copied": 0}
    try:
        need(type(started) is int and type(finished) is int and 0 < started <= finished
             and finished - started <= 720, "unverified_attempt_time_window")
        overlays = check_overlay(install, archive, candidate_sha) if historical else None
        original_manifest, original_paths, module, slot, slot_files = fixture(original, approved)
        result["original_verified"] = True
        _verify_modules(result, modules(original_manifest), original_paths, module, slot, slot_files,
                        install, archive, candidate_sha, started, finished, historical, overlays)
    except CopyError as error:
        result["reason"] = str(error)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError, BadZipFile, EOFError, OverflowError):
        result["reason"] = "unreadable_or_invalid_copy_evidence"
    return result


def _verify_modules(result, copied_modules, original_paths, module, slot, slot_files,
                    install, archive, candidate_sha, started, finished, historical, overlays):
    files, folders = tree(copied_modules)
    files = {"modules/" + item for item in files}
    for path, want in original_paths.items():
        need(path in files and sha(lookup(copied_modules, path.removeprefix("modules/")), MAX_SAVE) == want,
             "copied_slot_missing_or_changed")
        result["pinned_copied"] += 1
    extra = files - original_paths.keys()
    result["generated_files"] = len(extra)
    world_path = f"modules/{module}/WorldUpdates"
    if not extra:
        need(folders == {module}, "unexpected_copy_directory")
        need(not historical, "historical_backup_missing")
        result.update(valid=True, backup=False, normalized=normalized(["unchanged"]))
        return
    prefix = world_path + "/"
    need(all(p.startswith(prefix) for p in extra), "unexpected_copy_file")
    world = lookup(copied_modules, f"{module}/WorldUpdates", want_directory=True)
    children = {name[len(prefix):] for name in extra}
    roots = {item.split("/")[0] for item in children} - {"updates.log"}
    need(len(roots) == 1, "expected_one_worldupdates_backup")
    backup = roots.pop()
    match = re.fullmatch(f"before-{re.escape(slot)}-([0-9]{{1,12}})-([1-9][0-9]{{0,9}})", backup)
    need(match is not None and int(match.group(2)) <= 2**32 - 1, "wrong_backup_slot_or_name")
    stamp = clock(match.group(1), started, finished)
    need("updates.log" in children, "worldupdates_backup_log_missing")
    if overlays is None:
        overlays = check_overlay(install, archive, candidate_sha)
    expected, ops, active = approved_sources(install, module)
    need(active > 0, "no_trusted_active_packages")
    comparable = slot_files | expected
    expected_members = {backup + "/" + name for name in comparable} | {backup + "/README.txt", "updates.log"}
    need(children == expected_members, "unexpected_or_missing_backup_members")
    all_dirs = parents(files)
    need({"modules/" + name for name in folders} == all_dirs - {"modules"}, "unexpected_copy_directory")
    for path, want in comparable.items():
        need(sha(lookup(world, backup + "/" + path), MAX_SAVE) == want, "backup_content_digest_mismatch")
    outcomes = read_provenance(world, module, slot, backup, stamp, started, finished, ops)
    result.update(valid=True, backup=True, log_present=True, active_packages=active,
                  matched_overlay_members=overlays, recorded_operations=len(outcomes),
                  normalized=normalized({"members": comparable, "operations": outcomes, "log_present": True}))
