"""Private cleanup metadata and read-only inspection; no removal entry point."""

import argparse
from collections import Counter
import errno
import json
import os
from pathlib import Path
import re
import stat

from s5_mount_fixture_cleanup import (
    CleanupFailure, _case, _COMPONENT, _directory, _generation, _GENERATION,
    _lstat, _names, _SPECIAL, _survey,
)
from s5_stationary_mount_fixture import DECK_TEST_ROOT, private_parent


_KINDS = {
    stat.S_IFREG: "file", stat.S_IFDIR: "directory", stat.S_IFLNK: "symlink",
    stat.S_IFCHR: "character_device", stat.S_IFBLK: "block_device",
    stat.S_IFIFO: "fifo", stat.S_IFSOCK: "socket",
}


def _relative(value):
    return (value == "." or type(value) is str and
            0 < len(value) <= 33 * 256 and len(value.split("/")) <= 33 and
            all(part not in {".", ".."} and _COMPONENT.fullmatch(part)
                for part in value.split("/")))


def _entry_at(fd, relative, device):
    if relative == ".":
        return os.fstat(fd)

    def visit(directory, parts):
        info = _lstat(directory, parts[0], ".")
        if len(parts) == 1:
            return info
        if not (stat.S_ISDIR(info.st_mode) and info.st_dev == device
                and info.st_uid == os.getuid()):
            return None
        with _directory(directory, parts[0], ".", expected=info) as child:
            return visit(child, parts[1:])

    return visit(fd, relative.split("/"))


def failure_record(error, fd=None, device=None):
    """Fixed fields only; never use exception text, filename, or raw owner ID."""
    relative = getattr(error, "relative_path", None) if isinstance(error, CleanupFailure) else None
    if not _relative(relative):
        relative = None
    entry = None
    if relative is not None and fd is not None:
        try:
            entry = _entry_at(fd, relative, device)
        except (CleanupFailure, OSError):
            pass
    number = getattr(error, "errno", None)
    work = getattr(error, "work_entries", None) if isinstance(error, CleanupFailure) else None
    kind = type(error).__name__
    return {
        "exception": kind if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,80}", kind) else "unknown",
        "errno": number if type(number) is int and number > 0 else None,
        "relative_path": relative,
        "kind": _KINDS.get(stat.S_IFMT(entry.st_mode), "other") if entry is not None else None,
        "owner_matches": entry.st_uid == os.getuid() if entry is not None else None,
        "work_entries": work if type(work) is int and work >= 0 else None,
    }


def owned_failure_record(error, root, generation, run, ids):
    """Try to enrich a live failure, without following a swapped or unsafe case."""
    try:
        generation_id, case_id = ids
        with _generation(root, generation, generation_id) as (_, directory, owning):
            entry = _case(generation, run, directory, owning, case_id)
            with _directory(directory, run.name, ".", expected=entry) as fd:
                return failure_record(error, fd, owning.st_dev)
    except (CleanupFailure, OSError, TypeError, ValueError):
        return failure_record(error)


def _counts(paths):
    by_top = Counter(path.split("/", 1)[0] for path in paths)
    return {
        "entries": len(paths), "depth": max((path.count("/") + 1 for path in paths), default=0),
        "per_top_level": dict(sorted(by_top.items())),
    }


def _partial_paths(fd, device, refusal):
    """Best-effort prefix counters, never a second survey or an approval.

    The first strict refusal remains authoritative. This metadata-only walk
    stops at its path (inclusive), the first unavailable/unsafe entry, or a
    fixed cap. It never descends into a denied or hidden subtree.
    """
    paths = []

    def walk(directory, relative, depth):
        if depth >= 33 or relative == refusal:
            return False
        for name in _names(directory, relative or "."):
            path = f"{relative}/{name}" if relative else name
            paths.append(path)
            if path == refusal or len(paths) >= 4097:
                return False
            info = _lstat(directory, name, path)
            mode = info.st_mode
            if (info.st_uid != os.getuid() or info.st_dev != device
                    or stat.S_IFMT(mode) not in {stat.S_IFDIR, stat.S_IFREG, stat.S_IFLNK}
                    or path in {"game-work", _SPECIAL} and not stat.S_ISDIR(mode)):
                return False
            if stat.S_IMODE(mode) == 0:
                if path == _SPECIAL:
                    continue
                return False
            if stat.S_ISDIR(mode):
                with _directory(directory, name, path, expected=info) as child:
                    if not walk(child, path, depth + 1):
                        return False
        return True

    if refusal is not None and refusal != ".":
        try:
            walk(fd, "", 0)
        except (CleanupFailure, OSError):
            pass
    return paths


def inspect_named_case(root, case_name):
    """Inspect one explicitly named owned case. Result paths stay device-local."""
    paths, hidden, failure = (), False, None
    try:
        if type(case_name) is not str:
            raise CleanupFailure(errno.EINVAL, ".")
        names = case_name.split("/")
        if len(names) != 2 or not _GENERATION.fullmatch(names[0]) or names[1] != "positive":
            raise CleanupFailure(errno.EINVAL, ".")
        generation = root / names[0]
        run = generation / names[1]
        with _generation(root, generation) as (_, directory, owning):
            case = _case(generation, run, directory, owning)
            with _directory(directory, run.name, ".", expected=case) as fd:
                try:
                    snapshot = _survey(fd, owning.st_dev, os.getuid(), special_hidden=True)
                    paths = tuple(snapshot)
                    work = snapshot.get(_SPECIAL)
                    hidden = work is not None and stat.S_IMODE(work.st_mode) == 0
                except (CleanupFailure, OSError) as error:
                    failure = failure_record(error, fd, owning.st_dev)
                    paths = _partial_paths(fd, owning.st_dev, failure["relative_path"])
    except (CleanupFailure, OSError) as error:
        failure = failure_record(error)
    return {"ok": failure is None, "refusal": failure, **_counts(paths),
            "counts_complete": failure is None and not hidden, "hidden_work": hidden}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", metavar="GENERATION/positive")
    args = parser.parse_args(argv)
    try:
        private_parent(DECK_TEST_ROOT)
    except (Exception, KeyboardInterrupt) as error:
        report = {"ok": False, "refusal": failure_record(error), **_counts(()),
                  "counts_complete": False, "hidden_work": False}
    else:
        report = inspect_named_case(DECK_TEST_ROOT, args.case)
    # This stdout is private device-local evidence, not the shareable run result.
    print(json.dumps(report), flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
