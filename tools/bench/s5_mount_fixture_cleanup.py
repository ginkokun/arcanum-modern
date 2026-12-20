"""FD-anchored cleanup for one authorized owned stationary fixture case."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
import ctypes
import errno as err
import os
from pathlib import Path
import re
import stat
import sys

import deck_guard


_CASES = {"positive", "negative"}
_GENERATION = re.compile(r"S5-mount-fixture-[A-Za-z0-9_-]{1,32}")
_COMPONENT = re.compile(r"[A-Za-z0-9._-]{1,255}")
_SPACE_COMPONENT = re.compile(r"[A-Za-z0-9._ -]{1,255}")
_DIR = os.O_DIRECTORY | os.O_NOFOLLOW
_NS = 10**9
_ENGINE_LOG = "engine.private.log"
_ENGINE_LOG_CLASS = "engine_private_log"
ENGINE_LOG_CASE_ENTRIES = frozenset({"modules", "scenario.txt", "game-upper", "game-work", _ENGINE_LOG})
_ENGINE_LOG_LIMIT = 64 * 1024**2  # Exact historical M7 MAX_LOG.
_SPECIAL = "game-work/work"
_WHITEOUT = re.compile(r"#[0-9a-f]{1,8}", re.ASCII)


@dataclass(frozen=True)
class RemovalReceipt:
    """Live fixture only: caller verified exact full ID and owner label before removal.

    These facts come from the tracked owned-container adapter, not command-line
    data or a generic check that an old container is absent.
    """

    container_id: str
    label_token: str
    ownership_verified: bool
    absent_after_removal: bool
    generation_identity: tuple[int, int]
    case_identity: tuple[int, int]


class CleanupFailure(RuntimeError):
    def __init__(self, number, relative_path, work_entries=None):
        self.errno = number
        self.relative_path = relative_path
        self.work_entries = work_entries
        self.space_entries = None
        super().__init__(number, relative_path)


class WorkEntryFailure(CleanupFailure):
    """Fixed-scope failure after a completed listing of the pinned work inode."""

    def __init__(self, number, count, entry=None, expected_work=None):
        super().__init__(number, _SPECIAL, work_entries=count)
        self.entry_kind = stat.S_IFMT(entry.st_mode) if entry is not None else None
        self.entry_owner_matches = entry.st_uid == expected_work.st_uid if entry is not None else None


def _require(ok, relative=".", number=err.EPERM):
    if not ok:
        raise CleanupFailure(number, relative)


def _call(relative, function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except OSError as failure:
        raise CleanupFailure(failure.errno or err.EIO, relative) from None


def _valid_pair(value):
    return (type(value) is tuple and len(value) == 2
            and all(type(part) is int and part >= 0 for part in value)
            and value[1] > 0)


def _pair(st):
    return st.st_dev, st.st_ino


def _receipt_ok(receipt):
    return (
        type(receipt) is RemovalReceipt
        and type(receipt.container_id) is str
        and re.fullmatch(r"[a-f0-9]{64}", receipt.container_id)
        and type(receipt.label_token) is str
        and re.fullmatch(r"[a-f0-9]{32}", receipt.label_token)
        and receipt.ownership_verified is True
        and receipt.absent_after_removal is True
        and _valid_pair(receipt.generation_identity)
        and _valid_pair(receipt.case_identity)
    )


def _identity(st):
    return st.st_dev, st.st_ino, st.st_uid, st.st_mode


def _entry_signature(entry):
    return (*_identity(entry), entry.st_nlink, entry.st_size, entry.st_ctime_ns, entry.st_mtime_ns)


def survey_signature(snapshot):
    """Visible entry names and exact metadata, never entry payloads."""
    return {path: _entry_signature(entry) for path, entry in snapshot.items()}


def _space_leaf(name, relative):
    return ((relative == "game-upper" or relative.startswith("game-upper/"))
            and " " in name and _SPACE_COMPONENT.fullmatch(name) is not None)


def _is_current_parent(relative, module):
    return module is not None and tuple(relative.split("/")) == (
        "game-upper", "modules", module, "Save", "Current")


def _current_space_match(module, relative, entry):
    parent, _, name = relative.rpartition("/")
    return (_is_current_parent(parent, module) and _space_leaf(name, parent)
            and stat.S_ISREG(entry.st_mode))


def _allowed_space(space_install, current_module, relative, entry):
    # Current is positively identified from the pinned fixture manifest. The
    # new rule never grants a deeper entry, even an exact lower copy-up.
    parts = relative.split("/")
    if current_module is not None and tuple(parts[:5]) == (
            "game-upper", "modules", current_module, "Save", "Current"):
        return _current_space_match(current_module, relative, entry)
    return _space_match(space_install, relative, entry)


def _names(fd, relative, *, space_install=None, survey_current_module=None):
    names = _call(relative, os.listdir, fd)
    _require(all(name not in {".", ".."} and (_COMPONENT.fullmatch(name)
                 or (space_install is not None or _is_current_parent(relative, survey_current_module))
                 and _space_leaf(name, relative)) for name in names),
             relative, err.EINVAL)
    return tuple(sorted(names))


def _lstat(fd, name, relative):
    return _call(relative, os.stat, name, dir_fd=fd, follow_symlinks=False)


@contextmanager
def _directory(parent_fd, name, relative, *, expected=None, flags=None) -> Iterator[int]:
    fd = _call(relative, os.open, name, (_DIR | os.O_RDONLY) if flags is None else flags,
               dir_fd=parent_fd)
    try:
        if expected is not None:
            _require(_identity(_call(relative, os.fstat, fd)) == _identity(expected),
                     relative, err.ESTALE)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _absolute_directory(path) -> Iterator[int]:
    fd = _call(".", os.open, "/", _DIR | os.O_RDONLY)
    try:
        for component in path.parts[1:]:
            next_fd = _call(".", os.open, component, _DIR | os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _generation(test_root, generation, expected=None):
    _require(test_root.anchor == "/" and ".." not in test_root.parts
             and generation.parent == test_root
             and _GENERATION.fullmatch(generation.name), ".", err.EINVAL)
    with _absolute_directory(test_root) as root_fd:
        entry = _lstat(root_fd, generation.name, ".")
        _require(entry.st_uid == os.getuid() and entry.st_mode == stat.S_IFDIR | 0o700)
        _require(entry.st_dev == _call(".", os.fstat, root_fd).st_dev, ".", err.EXDEV)
        if expected is not None:
            _require(_valid_pair(expected) and _pair(entry) == expected, ".", err.ESTALE)
        with _directory(root_fd, generation.name, ".", expected=entry) as generation_fd:
            yield root_fd, generation_fd, entry


def _case(generation, run, fd, owning, expected=None):
    _require(run.parent == generation and run.name in _CASES, ".", err.EINVAL)
    entry = _lstat(fd, run.name, ".")
    _require(entry.st_dev == owning.st_dev, ".", err.EXDEV)
    _require(entry.st_uid == owning.st_uid and entry.st_mode == stat.S_IFDIR | 0o700)
    if expected is not None:
        _require(_pair(entry) == expected, ".", err.ESTALE)
    return entry


def capture_fixture_identity(test_root: Path, generation: Path, case: Path):
    """Read both identities from the staged/verified rooted path without mutation."""
    with _generation(test_root, generation) as (_, fd, owning):
        entry = _case(generation, case, fd, owning)
        with _directory(fd, case.name, ".", expected=entry):
            return _pair(owning), _pair(entry)


def remove_empty_generation(test_root: Path, generation: Path, *, generation_identity):
    """Remove only the captured generation, and only if empty."""
    _require(_valid_pair(generation_identity), ".", err.EINVAL)
    with _generation(test_root, generation, generation_identity) as (root, fd, entry):
        _require(not _names(fd, "."), ".", err.ENOTEMPTY)
        _require(_identity(_lstat(root, generation.name, ".")) == _identity(entry),
                 ".", err.ESTALE)
        _call(".", os.rmdir, generation.name, dir_fd=root)


@contextmanager
def _space_install(install, protected, generation, expected):
    """Yield the exact approved lower root, or keep the old strict rule."""
    with ExitStack() as stack:
        fd = None
        try:
            if install is not None and _valid_pair(expected):
                root = Path(install)
                _require(root.anchor == "/" and root != Path("/") and str(root) == str(install)
                         and ".." not in root.parts and not deck_guard.overlaps(root, generation),
                         ".", err.EINVAL)
                pinned = stack.enter_context(_absolute_directory(root))
                _require(_pair(os.fstat(pinned)) == expected, ".", err.ESTALE)
                deck_guard.check_install_receipt(root, protected, install_fd=pinned)
                fd = pinned
        except (CleanupFailure, OSError, TypeError, ValueError, deck_guard.Blocked):
            # An invalid receipt or root gives no additional name allowance.
            pass
        yield fd


def _space_match(install, relative, upper):
    if install is None or not stat.S_ISREG(upper.st_mode):
        return False
    parts = relative.split("/")
    if (len(parts) < 2 or parts[0] != "game-upper"
            or any(part in {"", ".", ".."} or not _COMPONENT.fullmatch(part) for part in parts[1:-1])
            or not _space_leaf(parts[-1], "/".join(parts[:-1]))):
        return False
    try:
        # Exact directory membership also refuses case aliases on a filesystem
        # where spelling variants could otherwise resolve to the same entry.
        with ExitStack() as stack:
            directory = install
            for index, name in enumerate(parts[1:]):
                if name not in os.listdir(directory):
                    return False
                entry = _lstat(directory, name, relative)
                if index == len(parts) - 2:
                    return stat.S_ISREG(entry.st_mode)
                if not stat.S_ISDIR(entry.st_mode):
                    return False
                directory = stack.enter_context(_directory(directory, name, relative, expected=entry))
    except (CleanupFailure, OSError):
        return False
    return False


@dataclass
class SurveyEvidence:
    observed: set[str] = field(default_factory=set)
    spaces: int = 0
    current_space_files: int = 0
    work_state: str = "not_observed"


def _whiteout_entry(fd, name, expected_work):
    """Only the one exact whiteout under the already-pinned work descriptor."""
    _require(expected_work is not None
             and _identity(_call(_SPECIAL, os.fstat, fd)) == _identity(expected_work)
             and stat.S_ISDIR(expected_work.st_mode), _SPECIAL, err.ESTALE)
    _require(_WHITEOUT.fullmatch(name) is not None, _SPECIAL, err.EINVAL)
    try:
        entry = _lstat(fd, name, _SPECIAL)
    except CleanupFailure as error:
        raise WorkEntryFailure(error.errno, 1) from None
    if not (stat.S_ISCHR(entry.st_mode) and stat.S_IMODE(entry.st_mode) == 0
            and entry.st_uid == expected_work.st_uid and entry.st_dev == expected_work.st_dev
            and entry.st_nlink == 1 and (os.major(entry.st_rdev), os.minor(entry.st_rdev)) == (0, 0)):
        raise WorkEntryFailure(err.EINVAL, 1, entry, expected_work)
    return entry


def _work_names(fd, expected_work):
    _require(expected_work is not None
             and _identity(_call(_SPECIAL, os.fstat, fd)) == _identity(expected_work),
             _SPECIAL, err.ESTALE)
    names = _call(_SPECIAL, os.listdir, fd)
    if len(names) > 1 or names and _WHITEOUT.fullmatch(names[0]) is None:
        raise WorkEntryFailure(err.EINVAL, len(names))
    return tuple(names)


def _survey(fd, device, uid, *, special_hidden, space_install=None, evidence=None, survey_current_module=None,
            allow_kernel_whiteout=False):
    """Survey with a Current module derived by the owned caller from its pinned manifest."""
    snapshot = {}

    def walk(directory, relative, depth, expected_directory=None):
        _require(depth <= 32, relative, err.EOVERFLOW)
        whiteout_scope = allow_kernel_whiteout and relative == _SPECIAL
        names = (_work_names(directory, expected_directory) if whiteout_scope
                 else _names(directory, relative or ".", space_install=space_install,
                             survey_current_module=survey_current_module))
        for name in names:
            child = f"{relative}/{name}" if relative else name
            if evidence is not None:
                evidence.observed.add(child)
            if whiteout_scope:
                if len(snapshot) >= 4096:
                    raise WorkEntryFailure(err.EOVERFLOW, len(names))
                snapshot[child] = _whiteout_entry(directory, name, expected_directory)
                continue
            _require(len(snapshot) < 4096, child, err.EOVERFLOW)
            entry = _lstat(directory, name, child)
            kind = stat.S_IFMT(entry.st_mode)
            _require(entry.st_dev == device, child, err.EXDEV)
            _require(entry.st_uid == uid, child)
            _require(kind in {stat.S_IFDIR, stat.S_IFREG, stat.S_IFLNK}, child, err.EINVAL)
            if child in {"game-work", _SPECIAL}:
                _require(kind == stat.S_IFDIR, child, err.ENOTDIR)
            has_space = " " in name
            current_space = _current_space_match(survey_current_module, child, entry)
            if has_space:
                _require(_allowed_space(space_install, survey_current_module, child, entry),
                         child, err.EINVAL)
            snapshot[child] = entry
            if child == _SPECIAL and evidence is not None:
                evidence.work_state = "mode_zero" if stat.S_IMODE(entry.st_mode) == 0 else "present_nonzero_mode"
            if stat.S_IMODE(entry.st_mode) == 0:
                _require(special_hidden and child == _SPECIAL and kind == stat.S_IFDIR,
                         child, err.EACCES)
                # Its descendants cannot be read with mode 000. Scan all
                # visible siblings first, then scan this subtree after recovery.
                continue
            if has_space and evidence is not None:
                evidence.spaces += 1
                if current_space:
                    evidence.current_space_files += 1
            if kind == stat.S_IFDIR:
                with _directory(directory, name, child, expected=entry) as sub:
                    walk(sub, child, depth + 1, entry)

    walk(fd, "", 0)
    return snapshot


def _record_work_identity(record, name, entry):
    if record is not None:
        record(name, {"device": entry.st_dev, "inode": entry.st_ino})


def _reopen_work(case_fd, snapshot, *, allow_kernel_whiteout=False, record_work_event=None):
    expected = snapshot[_SPECIAL]
    _require(hasattr(os, "O_PATH"), _SPECIAL, err.ENOTSUP)
    with _directory(case_fd, "game-work", "game-work", expected=snapshot["game-work"]) as parent:
        _require(_identity(_lstat(parent, "work", _SPECIAL)) == _identity(expected),
                 _SPECIAL, err.ESTALE)
        with _directory(parent, "work", _SPECIAL, expected=expected,
                        flags=_DIR | os.O_PATH) as pinned:
            # O_RDONLY cannot open mode 000. O_PATH binds the no-follow inode
            # without changing it. The kernel's self/fd link identifies only
            # that already validated inode, not a writable fixture path.
            proc_fd = f"/proc/self/fd/{pinned}"
            before = _call(_SPECIAL, os.stat, proc_fd)
            _require(_identity(before) == _identity(expected), _SPECIAL, err.ESTALE)
            _record_work_identity(record_work_event, "work_before_chmod", before)
            # Writing the private pre-record is allowed to be slow; recheck
            # the already-pinned inode immediately before the single chmod.
            if record_work_event is not None:
                _require(_entry_signature(_call(_SPECIAL, os.fstat, pinned)) == _entry_signature(before)
                         and _entry_signature(_lstat(parent, "work", _SPECIAL)) == _entry_signature(before),
                         _SPECIAL, err.ESTALE)
            _call(_SPECIAL, os.chmod, proc_fd, 0o700)
            if record_work_event is not None:
                record_work_event("chmod_applied", {"applied": True})
            healed = _call(_SPECIAL, os.fstat, pinned)
            _record_work_identity(record_work_event, "work_after_chmod", healed)
            _require(_identity(healed) == (
                expected.st_dev, expected.st_ino, expected.st_uid, stat.S_IFDIR | 0o700),
                _SPECIAL, err.ESTALE)
            with _directory(parent, "work", _SPECIAL, expected=healed) as reopened:
                names = (_work_names(reopened, healed) if allow_kernel_whiteout else _names(reopened, _SPECIAL))
                return healed, len(names)


@contextmanager
def _pin_continued_work(case_fd, snapshot, expected_identity):
    """Keep the externally verified work inode pinned; never repair it."""
    work = snapshot.get(_SPECIAL)
    _require(work is not None and _pair(work) == expected_identity
             and work.st_uid == os.getuid() and work.st_mode == stat.S_IFDIR | 0o700,
             _SPECIAL, err.ESTALE)
    with _directory(case_fd, "game-work", "game-work", expected=snapshot["game-work"]) as parent, \
            _directory(parent, "work", _SPECIAL, expected=work) as directory:
        _require(_entry_signature(_call(_SPECIAL, os.fstat, directory)) == _entry_signature(work),
                 _SPECIAL, err.ESTALE)
        names = _work_names(directory, work)
        if len(names) != 1:
            raise WorkEntryFailure(err.EINVAL, len(names))
        name, = names
        entry = _whiteout_entry(directory, name, work)
        prior = snapshot.get(f"{_SPECIAL}/{name}")
        if (prior is None or _entry_signature(entry) != _entry_signature(prior)
                or entry.st_rdev != prior.st_rdev):
            raise WorkEntryFailure(err.ESTALE, 1, entry, work)
        yield


def _fixture_directory_signature(fd, identity, relative):
    """Prove the corresponding mode on an already authenticated fixture fd."""
    _require(_valid_pair(identity) and type(fd) is int and fd >= 0, ".", err.EINVAL)
    root = _call(".", os.fstat, fd)
    _require(_pair(root) == identity and stat.S_ISDIR(root.st_mode) and root.st_uid == os.getuid(),
             ".", err.ESTALE)
    parts = relative.split("/")
    _require(parts[0] == "modules" and len(parts) <= 33
             and all(_COMPONENT.fullmatch(part) and part not in {".", ".."} for part in parts[1:]),
             relative, err.EPERM)
    before = root
    with ExitStack() as stack:
        current = fd
        for part in parts[1:]:
            # Compare the selected safe component exactly; unrelated fixture
            # sibling names are not part of this metadata proof.
            _require(part in _call(relative, os.listdir, current), relative, err.EPERM)
            before = _lstat(current, part, relative)
            _require(stat.S_ISDIR(before.st_mode) and before.st_dev == root.st_dev
                     and before.st_uid == root.st_uid, relative, err.EPERM)
            current = stack.enter_context(_directory(current, part, relative, expected=before))
        pinned = _call(relative, os.fstat, current)
        _require(_entry_signature(pinned) == _entry_signature(before) and stat.S_IMODE(pinned.st_mode) == 0o500,
                 relative, err.EPERM)
        return _entry_signature(pinned)


def _permission_plan(snapshot, *, approved_fixture_modules_fd=None, approved_fixture_modules_identity=None,
                     may_repair_work):
    """Inventory all directories before modifying any of them or their children."""
    planned, repair_inodes = {}, set()
    for relative, entry in sorted(snapshot.items()):
        if not stat.S_ISDIR(entry.st_mode):
            continue
        mode = stat.S_IMODE(entry.st_mode)
        if mode & 0o300 == 0o300:
            continue
        if relative == _SPECIAL and mode == 0 and may_repair_work:
            continue
        _require(mode == 0o500 and relative.split("/", 1)[0] == "modules"
                 and approved_fixture_modules_fd is not None, relative, err.EACCES)
        _require(hasattr(os, "O_PATH"), relative, err.ENOTSUP)
        source = _fixture_directory_signature(
            approved_fixture_modules_fd, approved_fixture_modules_identity, relative)
        copied = _pair(entry)
        _require(source[:2] != copied and copied not in repair_inodes, relative, err.EPERM)
        repair_inodes.add(copied)
        planned[relative] = source
    return planned


def _repair_fixture_directory(parent, name, relative, original, source, record):
    """The one permission repair for one preplanned exact 0500 copy directory."""
    _require(stat.S_IMODE(original.st_mode) == 0o500 and source(), relative, err.ESTALE)
    with _directory(parent, name, relative, expected=original, flags=_DIR | os.O_PATH) as pinned:
        proc_fd = f"/proc/self/fd/{pinned}"
        before = _call(relative, os.stat, proc_fd)
        _require(_entry_signature(before) == _entry_signature(original), relative, err.ESTALE)
        record("directory_before_chmod", {"class": "fixture_copy_0500", "device": before.st_dev,
                                          "inode": before.st_ino, "mode": 0o500})
        _require(_entry_signature(_call(relative, os.fstat, pinned)) == _entry_signature(before)
                 and _entry_signature(_lstat(parent, name, relative)) == _entry_signature(before)
                 and source(), relative, err.ESTALE)
        _call(relative, os.chmod, proc_fd, 0o700)
        record("directory_chmod_applied", {"class": "fixture_copy_0500", "applied": True})
        healed = _call(relative, os.fstat, pinned)
        _require(_identity(healed) == (
            before.st_dev, before.st_ino, before.st_uid, stat.S_IFDIR | 0o700)
            and _entry_signature(_lstat(parent, name, relative)) == _entry_signature(healed),
            relative, err.ESTALE)
        record("directory_after_chmod", {"class": "fixture_copy_0500", "device": healed.st_dev,
                                         "inode": healed.st_ino, "mode": 0o700})
        _require(_entry_signature(_lstat(parent, name, relative)) == _entry_signature(healed),
                 relative, err.ESTALE)
        return healed


def _remove(case_fd, snapshot, *, space_install=None, current_module=None, verify_metadata=False,
            allow_kernel_whiteout=False, verify_work_metadata=False,
            planned_dirs=None, fixture_source=None, record_permission_event=None, verify_engine_log=False):
    children = {}
    for relative in snapshot:
        parent, _, name = relative.rpartition("/")
        children.setdefault(parent, []).append(name)

    def walk(directory, relative, parent_fd=None, entry_name=None):
        directory_entry = snapshot.get(relative)
        pending_grant = planned_dirs is not None and relative in planned_dirs
        expected = tuple(sorted(children.get(relative, ())))
        if allow_kernel_whiteout and relative == _SPECIAL:
            work = snapshot[_SPECIAL]
            if verify_work_metadata:
                _require(_entry_signature(_call(_SPECIAL, os.fstat, directory)) == _entry_signature(work),
                         _SPECIAL, err.ESTALE)
            listed = _work_names(directory, work)
            if listed != expected:
                raise WorkEntryFailure(err.ESTALE, len(listed))
            if expected:
                name, = expected
                child = f"{relative}/{name}"
                entry = _whiteout_entry(directory, name, work)
                prior = snapshot[child]
                if _entry_signature(entry) != _entry_signature(prior) or entry.st_rdev != prior.st_rdev:
                    raise WorkEntryFailure(err.ESTALE, 1, entry, work)
                # The sole entry, not opened or chmod'ed. Its work rmdir follows.
                try:
                    _call(_SPECIAL, os.unlink, name, dir_fd=directory)
                except CleanupFailure as error:
                    raise WorkEntryFailure(error.errno, 1, entry, work) from None
            return work

        def grant_before_removal():
            nonlocal directory_entry, pending_grant
            if not pending_grant:
                return False
            # 0500 is enough to open, inspect and descend. Only deleting a
            # direct child needs write permission on this pinned directory.
            _require(_entry_signature(_call(relative, os.fstat, directory))
                     == _entry_signature(directory_entry), relative, err.ESTALE)
            directory_entry = _repair_fixture_directory(
                parent_fd, entry_name, relative, directory_entry,
                lambda: fixture_source(relative) == planned_dirs[relative], record_permission_event)
            _require(_entry_signature(_call(relative, os.fstat, directory))
                     == _entry_signature(directory_entry), relative, err.ESTALE)
            pending_grant = False
            return True

        _require(_names(directory, relative or ".", space_install=space_install,
                        survey_current_module=current_module) == expected,
                 relative or ".", err.ESTALE)
        for name in expected:
            child = f"{relative}/{name}" if relative else name
            entry = snapshot[child]
            _require(_identity(_lstat(directory, name, child)) == _identity(entry),
                     child, err.ESTALE)
            if " " in name:
                _require(_allowed_space(space_install, current_module, child, entry),
                         child, err.EINVAL)
            if stat.S_ISDIR(entry.st_mode):
                _require(stat.S_IMODE(entry.st_mode) & 0o300 == 0o300
                         or (planned_dirs is not None and child in planned_dirs
                             and stat.S_IMODE(entry.st_mode) == 0o500), child, err.ESTALE)
                with _directory(directory, name, child, expected=entry) as sub:
                    final_entry = walk(sub, child, directory, name)

                    def verify_empty_child():
                        _require(not _names(sub, child), child, err.ESTALE)
                        _require(_identity(_lstat(directory, name, child)) == _identity(final_entry),
                                 child, err.ESTALE)

                    verify_empty_child()
                    if grant_before_removal():
                        verify_empty_child()
                    _call(child, os.rmdir, name, dir_fd=directory)
            else:
                # unlink() removes a symlink entry itself, never its target.
                if verify_metadata or (verify_engine_log and child == _ENGINE_LOG):
                    _require(_entry_signature(_lstat(directory, name, child)) == _entry_signature(entry),
                             child, err.ESTALE)
                if grant_before_removal():
                    check = _entry_signature if verify_metadata else _identity
                    _require(check(_lstat(directory, name, child)) == check(entry),
                             child, err.ESTALE)
                _call(child, os.unlink, name, dir_fd=directory)
        return directory_entry

    walk(case_fd, "")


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
    _require(sys.platform.startswith("linux") and ctypes.sizeof(_Statx) == 256 and _Statx.btime.offset == 80)
    libc = ctypes.CDLL(None, use_errno=True)
    statx = getattr(libc, "statx", None)
    _require(statx is not None)
    statx.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(_Statx)]
    statx.restype = ctypes.c_int
    timestamp = _Statx()
    want = 0x800 | 0x100 | 0x8 | 0x2 | 0x1  # STATX_BTIME, INO, UID, MODE, TYPE
    flags = 0x1000 | 0x100  # AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW
    _require(statx(fd, b"", flags, want, ctypes.byref(timestamp)) == 0 and timestamp.mask & want == want)
    _require((os.makedev(timestamp.dev_major, timestamp.dev_minor), timestamp.ino, timestamp.uid,
             timestamp.mode) == (expected.st_dev, expected.st_ino, expected.st_uid, expected.st_mode))
    sec, nano = timestamp.btime.seconds, timestamp.btime.nano
    value = sec * _NS + nano
    _require(sec >= 1 and 0 <= nano < _NS and 1 <= value <= 2**63 - 1)
    return value


def validate_staged_engine_log(case_fd, case, lifecycle, *, birth=None):
    """Prove the exact staged direct-child log without opening its payload."""
    scope = _ENGINE_LOG_CLASS
    _require(type(lifecycle) is tuple and len(lifecycle) == 2
             and all(type(value) is int and 0 < value <= 2**63 - 1 for value in lifecycle)
             and lifecycle[0] <= lifecycle[1] and hasattr(os, "O_PATH"), scope, err.EINVAL)
    create, died = lifecycle
    birth = statx_birth_ns if birth is None else birth
    entry = _lstat(case_fd, _ENGINE_LOG, scope)
    _require(stat.S_ISREG(entry.st_mode) and stat.S_IMODE(entry.st_mode) == 0o600
             and (entry.st_dev, entry.st_uid) == (case.st_dev, case.st_uid)
             and entry.st_nlink == 1 and 0 <= entry.st_size <= _ENGINE_LOG_LIMIT
             and entry.st_mtime_ns <= died + _NS, scope, err.EINVAL)
    signature = _entry_signature(entry)
    log_fd = _call(scope, os.open, _ENGINE_LOG, os.O_PATH | os.O_NOFOLLOW, dir_fd=case_fd)
    try:
        _require(_entry_signature(_call(scope, os.fstat, log_fd)) == signature, scope, err.ESTALE)
        try:
            case_birth, log_birth = birth(case_fd, case), birth(log_fd, entry)
        except CleanupFailure as error:
            raise CleanupFailure(error.errno, scope) from None
        _require(case_birth <= log_birth <= create, scope, err.EINVAL)
        _require(_entry_signature(_call(scope, os.fstat, log_fd)) == signature
                 and _entry_signature(_lstat(case_fd, _ENGINE_LOG, scope)) == signature,
                 scope, err.ESTALE)
    finally:
        os.close(log_fd)
    return signature, entry.st_size


def cleanup_owned_fixture(parent: Path, run: Path, *, removal: RemovalReceipt,
                          approved_install=None, install_identity=None, protected=(),
                          record_space_count=None, verified_current_module=None,
                          verified_visible_snapshot=None, allow_kernel_whiteout=False,
                          verified_work_continuation=None, record_work_event=None,
                          approved_fixture_modules_fd=None, approved_fixture_modules_identity=None,
                          record_permission_event=None, engine_log_lifecycle=None, engine_log_identity=None) -> int | None:
    """Remove one exact case only after validating its authorized receipt.

    Return the count in game-work/work after its one allowed permission repair
    and reopen, or None if no permission change was made. An optional private
    record callback receives the count of verified space names before mutation.
    An independent preflight may require an exact match of the first visible
    anchored survey before any repair or unlink. Only an exact opt-in caller
    may admit the direct kernel whiteout under its owned work inode. For a
    separately verified historical continuation require the supplied device
    and inode and full visible survey, with exactly one whiteout and no chmod.
    Optional synchronous private work events surround each actual chmod; an
    exception from the recorder stops further mutation and never retries.
    Optional 0500 repair uses a caller-authenticated original modules fd and
    its exact identity; mode is obtained from a corresponding inode, never
    from a save manifest. A synchronous private recorder is required.
    Each approved repair is applied only before that directory's first
    direct-child removal; an empty directory needs no repair of its own.
    An attested engine-log lifetime requires the sole exact staged log and
    records only its class and size to the private callback before mutation.
    Live callers can also bind it to the original O_EXCL writer's inode.
    """
    _require(_receipt_ok(removal))  # Nothing on disk is touched without proof.
    _require(record_work_event is None or callable(record_work_event), _SPECIAL, err.EINVAL)
    _require(record_permission_event is None or callable(record_permission_event), ".", err.EINVAL)
    _require((approved_fixture_modules_fd is None and approved_fixture_modules_identity is None)
             or (type(approved_fixture_modules_fd) is int and approved_fixture_modules_fd >= 0
                 and _valid_pair(approved_fixture_modules_identity) and callable(record_permission_event)),
             ".", err.EINVAL)
    _require(engine_log_lifecycle is None or callable(record_permission_event), _ENGINE_LOG_CLASS, err.EINVAL)
    _require(engine_log_identity is None or (engine_log_lifecycle is not None and _valid_pair(engine_log_identity)),
             _ENGINE_LOG_CLASS, err.EINVAL)
    continuing = verified_work_continuation is not None
    _require(not continuing or (_valid_pair(verified_work_continuation)
                                and allow_kernel_whiteout is True
                                and type(verified_visible_snapshot) is dict),
             _SPECIAL, err.EINVAL)
    _require(approved_install is None or callable(record_space_count), ".", err.EINVAL)
    _require(verified_current_module is None or (
        type(verified_current_module) is str and _COMPONENT.fullmatch(verified_current_module)
        and verified_current_module not in {".", ".."} and approved_install is not None
        and run.name == "positive"), ".", err.EINVAL)
    _require(parent.anchor == "/" and ".." not in parent.parts
             and _GENERATION.fullmatch(parent.name)
             and run.parent == parent and run.name in _CASES, ".", err.EINVAL)
    count = None
    evidence = SurveyEvidence()
    try:
        with _generation(parent.parent, parent, removal.generation_identity) as (root, parent_fd, owning), \
                _space_install(approved_install, protected, parent, install_identity) as space_install:
            _require(verified_current_module is None or space_install is not None, ".", err.EPERM)
            uid = os.getuid()
            case = _case(parent, run, parent_fd, owning, removal.case_identity)

            def verify_names():
                _require(_identity(_lstat(root, parent.name, ".")) == _identity(owning),
                         ".", err.ESTALE)
                _require(_identity(_lstat(parent_fd, run.name, ".")) == _identity(case),
                         ".", err.ESTALE)

            with _directory(parent_fd, run.name, ".", expected=case) as case_fd, ExitStack() as pins:
                snapshot = _survey(case_fd, owning.st_dev, uid, special_hidden=not continuing,
                                   space_install=space_install, evidence=evidence,
                                   survey_current_module=verified_current_module,
                                   allow_kernel_whiteout=allow_kernel_whiteout)
                if verified_visible_snapshot is not None:
                    _require(survey_signature(snapshot) == verified_visible_snapshot, ".", err.ESTALE)
                if engine_log_lifecycle is not None:
                    _require({path for path in snapshot if "/" not in path} == ENGINE_LOG_CASE_ENTRIES
                             and {path for path in snapshot if path.rsplit("/", 1)[-1] == _ENGINE_LOG} == {_ENGINE_LOG},
                             _ENGINE_LOG_CLASS, err.EINVAL)
                    _require(engine_log_identity is None or _identity(snapshot[_ENGINE_LOG])[:2] == engine_log_identity,
                             _ENGINE_LOG_CLASS, err.ESTALE)
                    log_signature, log_size = validate_staged_engine_log(case_fd, case, engine_log_lifecycle)
                    _require(_entry_signature(snapshot[_ENGINE_LOG]) == log_signature, _ENGINE_LOG_CLASS, err.ESTALE)
                proof = {"approved_fixture_modules_fd": approved_fixture_modules_fd,
                         "approved_fixture_modules_identity": approved_fixture_modules_identity}
                planned = _permission_plan(snapshot, may_repair_work=not continuing, **proof)
                if record_permission_event is not None:
                    work_entry = snapshot.get(_SPECIAL)
                    record_permission_event("permission_plan", {
                        "work_0000": int(work_entry is not None and stat.S_IMODE(work_entry.st_mode) == 0),
                        "fixture_copy_0500": len(planned),
                    })
                if engine_log_lifecycle is not None:
                    record_permission_event("engine_log_validated", {"class": _ENGINE_LOG_CLASS, "size": log_size})
                if continuing:
                    pins.enter_context(_pin_continued_work(case_fd, snapshot, verified_work_continuation))
                if record_space_count is not None:
                    record_space_count(evidence.spaces)
                if record_permission_event is not None:
                    # Audit callbacks may be slow. Recheck the whole plan before
                    # the first permission repair or unlink.
                    current = _survey(case_fd, owning.st_dev, uid, special_hidden=not continuing,
                                      space_install=space_install, survey_current_module=verified_current_module,
                                      allow_kernel_whiteout=allow_kernel_whiteout)
                    _require(survey_signature(current) == survey_signature(snapshot)
                             and _permission_plan(current, may_repair_work=not continuing, **proof) == planned,
                             ".", err.ESTALE)
                work = snapshot.get(_SPECIAL)
                if not continuing and work is not None and stat.S_IMODE(work.st_mode) == 0:
                    verify_names()
                    repair = {"allow_kernel_whiteout": True} if allow_kernel_whiteout else {}
                    if record_work_event is not None:
                        repair["record_work_event"] = record_work_event
                    healed, count = _reopen_work(case_fd, snapshot, **repair)
                    snapshot[_SPECIAL] = healed
                    current = _survey(case_fd, owning.st_dev, uid, special_hidden=False,
                                      space_install=space_install,
                                      survey_current_module=verified_current_module,
                                      allow_kernel_whiteout=allow_kernel_whiteout)
                    _require(set(snapshot) <= current.keys(), ".", err.ESTALE)
                    for path, observed in current.items():
                        if path in snapshot:
                            _require(_identity(observed) == _identity(snapshot[path]), path, err.ESTALE)
                            expected = (_entry_signature(snapshot[path])
                                        if path == _SPECIAL or verified_visible_snapshot is None
                                        else verified_visible_snapshot[path])
                            _require(_entry_signature(observed) == expected, path, err.ESTALE)
                        else:
                            _require(path.startswith(_SPECIAL + "/"), path, err.ESTALE)
                    _require(_permission_plan(current, may_repair_work=False, **proof) == planned,
                             ".", err.ESTALE)
                    snapshot = current
                verify_names()
                if continuing:
                    current = _survey(case_fd, owning.st_dev, uid, special_hidden=False,
                                      space_install=space_install,
                                      survey_current_module=verified_current_module,
                                      allow_kernel_whiteout=True)
                    _require(survey_signature(current) == verified_visible_snapshot, ".", err.ESTALE)
                extra = {}
                if planned:
                    extra = dict(planned_dirs=planned, record_permission_event=record_permission_event,
                                 fixture_source=lambda path: _fixture_directory_signature(
                                     approved_fixture_modules_fd, approved_fixture_modules_identity, path))
                if engine_log_lifecycle is not None:
                    extra["verify_engine_log"] = True
                if not allow_kernel_whiteout and verified_visible_snapshot is None:
                    _remove(case_fd, snapshot, space_install=space_install,
                            current_module=verified_current_module, **extra)
                else:
                    _remove(case_fd, snapshot, space_install=space_install,
                            current_module=verified_current_module,
                            verify_metadata=verified_visible_snapshot is not None,
                            allow_kernel_whiteout=allow_kernel_whiteout,
                            verify_work_metadata=continuing, **extra)
                _require(not _names(case_fd, "."), ".", err.ESTALE)
            verify_names()
            _call(".", os.rmdir, run.name, dir_fd=parent_fd)
    except CleanupFailure as failure:
        if failure.work_entries is None:
            failure.work_entries = count
        if approved_install is not None:
            failure.space_entries = evidence.spaces
        raise
    return count
