"""Private cleanup metadata and read-only inspection; no removal entry point."""

import argparse
from collections import Counter
import errno
import json
import os
from pathlib import Path
import re
import stat
import string
import unicodedata

from s5_mount_fixture_cleanup import (
    CleanupFailure, SurveyEvidence, _absolute_directory, _case, _COMPONENT, _directory, _generation,
    _GENERATION, _identity, _lstat, _space_install, _space_leaf, _survey, _valid_pair,
)
from s5_stationary_mount_fixture import DECK_TEST_ROOT, private_parent


_KINDS = {
    stat.S_IFREG: "file", stat.S_IFDIR: "directory", stat.S_IFLNK: "symlink",
    stat.S_IFCHR: "character_device", stat.S_IFBLK: "block_device",
    stat.S_IFIFO: "fifo", stat.S_IFSOCK: "socket",
}


def _relative(value):
    if value == ".":
        return True
    if type(value) is not str or not 0 < len(value) <= 33 * 256:
        return False
    parts = value.split("/")
    return (len(parts) <= 33 and not set(parts) & {".", ".."}
            and all(_COMPONENT.fullmatch(part) for part in parts[:-1])
            and (_COMPONENT.fullmatch(parts[-1]) is not None or _space_leaf(parts[-1], "/".join(parts[:-1]))))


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
    record = {
        "exception": kind if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,80}", kind) else "unknown",
        "errno": number if type(number) is int and number > 0 else None,
        "relative_path": relative,
        "kind": _KINDS.get(stat.S_IFMT(entry.st_mode), "other") if entry is not None else None,
        "owner_matches": entry.st_uid == os.getuid() if entry is not None else None,
        "work_entries": work if type(work) is int and work >= 0 else None,
    }
    admitted = getattr(error, "space_entries", None) if isinstance(error, CleanupFailure) else None
    if type(admitted) is int and admitted >= 0:
        record["space_entries"] = admitted
    return record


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


def inspect_named_case(root, case_name, *, approved_install=None, protected=(), install_identity=None):
    """Inspect one explicitly named owned case. Raw refusal paths stay local."""
    evidence, failure = SurveyEvidence(), None
    allowance = False
    try:
        if type(case_name) is not str:
            raise CleanupFailure(errno.EINVAL, ".")
        names = case_name.split("/")
        if len(names) != 2 or not _GENERATION.fullmatch(names[0]) or names[1] != "positive":
            raise CleanupFailure(errno.EINVAL, ".")
        generation = root / names[0]
        run = generation / names[1]
        with _generation(root, generation) as (_, directory, owning), \
                _space_install(approved_install, protected, generation, install_identity) as space_install:
            allowance = space_install is not None
            case = _case(generation, run, directory, owning)
            with _directory(directory, run.name, ".", expected=case) as fd:
                try:
                    _survey(fd, owning.st_dev, os.getuid(), special_hidden=True,
                            space_install=space_install, evidence=evidence)
                except (CleanupFailure, OSError) as error:
                    failure = failure_record(error, fd, owning.st_dev)
    except (CleanupFailure, OSError) as error:
        failure = failure_record(error)
    work_state = evidence.work_state
    if failure is None and work_state == "not_observed":
        work_state = "absent"
    hidden = work_state == "mode_zero"
    return {"ok": failure is None, "refusal": failure, **_counts(evidence.observed),
            "counts_complete": failure is None and not hidden, "hidden_work": hidden,
            "work_state": work_state, "space_entries": evidence.spaces, "space_rule_active": allowance}


def _shareable_survey(report):
    """Only fixed scopes, metadata classes and counts; do not emit any leaf name."""
    refusal = report["refusal"]
    if refusal is not None:
        relative = refusal["relative_path"]
        scope = relative.split("/", 1)[0] if relative is not None else None
        scope = scope if scope in {".", "game-upper", "game-work", "modules"} else "other"
        refusal = {key: refusal[key] for key in ("errno", "kind", "owner_matches")} | {"scope": scope}
    counts = dict.fromkeys(("game-upper", "game-work", "modules", "other"), 0)
    for name, count in report["per_top_level"].items():
        counts[name if name in counts else "other"] += count
    return report | {"refusal": refusal, "per_top_level": counts}


_ASCII_PUNCTUATION = frozenset(string.punctuation) - frozenset("._-")
_UPPER_KINDS = ("file", "directory", "symlink", "character_device_0_0",
                "other_character_device", "other")
_CHARACTER_CLASSES = ("space", "non_ascii_utf8", "undecodable_bytes", "control",
                      "other_ascii_punctuation")


def _safe_leaf(name):
    return type(name) is str and bool(name) and name not in {".", ".."} and "/" not in name and "\0" not in name


def _name_classes(name):
    raw = os.fsencode(name)
    decoded = raw.decode("utf-8", "surrogateescape")
    bad_bytes = any(0xDC80 <= ord(ch) <= 0xDCFF for ch in decoded)
    punctuation = _ASCII_PUNCTUATION.intersection(decoded)
    classes = {
        "space": b" " in raw,
        "non_ascii_utf8": not bad_bytes and not raw.isascii(),
        "undecodable_bytes": bad_bytes,
        "control": any(unicodedata.category(ch) == "Cc" for ch in decoded),
        "other_ascii_punctuation": bool(punctuation),
    }
    return classes, punctuation


def _upper_kind(entry):
    kind = stat.S_IFMT(entry.st_mode)
    if kind == stat.S_IFCHR:
        return ("character_device_0_0" if (os.major(entry.st_rdev), os.minor(entry.st_rdev)) == (0, 0)
                else "other_character_device")
    return _KINDS.get(kind, "other") if kind in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK) else "other"


def _upper_counts(upper, install):
    accepted = {"kind": dict.fromkeys(_UPPER_KINDS, 0), "owner_matches": {"yes": 0, "no": 0}}
    rejected = {"kind": dict.fromkeys(_UPPER_KINDS, 0), "owner_matches": {"yes": 0, "no": 0},
                "present_in_install": {"yes": 0, "no": 0}, "character_class": dict.fromkeys(_CHARACTER_CLASSES, 0)}
    punctuation = set()
    counts = {"entries": 0, "accepted": 0, "rejected": 0}
    names = os.listdir(upper)
    for name in names:
        if not _safe_leaf(name):
            raise CleanupFailure(errno.EINVAL, "game-upper")
        entry = os.stat(name, dir_fd=upper, follow_symlinks=False)
        allowed = _COMPONENT.fullmatch(name) is not None
        row = accepted if allowed else rejected
        counts["accepted" if allowed else "rejected"] += 1
        row["kind"][_upper_kind(entry)] += 1
        row["owner_matches"]["yes" if entry.st_uid == os.getuid() else "no"] += 1
        if not allowed:
            try:
                # The exact same leaf, even when it is a link or has invalid UTF-8 bytes.
                os.stat(name, dir_fd=install, follow_symlinks=False)
            except FileNotFoundError:
                row["present_in_install"]["no"] += 1
            else:
                row["present_in_install"]["yes"] += 1
            classes, chars = _name_classes(name)
            punctuation.update(chars)
            for label, observed in classes.items():
                row["character_class"][label] += int(observed)
    counts["entries"] = len(names)
    rejected["ascii_punctuation"] = sorted(punctuation)
    return {**counts, "accepted_counts": accepted, "rejected_counts": rejected}


def classify_named_game_upper(root, case_name, approved_install, install_identity):
    """Count immediate metadata on one named retained case and an exact lower root."""
    if type(case_name) is not str:
        raise CleanupFailure(errno.EINVAL, ".")
    names = case_name.split("/")
    if len(names) != 2 or not _GENERATION.fullmatch(names[0]) or names[1] != "positive":
        raise CleanupFailure(errno.EINVAL, ".")
    if type(approved_install) is not str or not _valid_pair(install_identity):
        raise CleanupFailure(errno.EINVAL, ".")
    path = Path(approved_install)
    generation = root / names[0]
    run = generation / names[1]
    if (path.anchor != "/" or path == Path("/") or str(path) != approved_install
            or ".." in path.parts or "\0" in approved_install
            or path == generation or path in generation.parents or generation in path.parents):
        raise CleanupFailure(errno.EINVAL, ".")
    with _generation(root, generation) as (root_fd, parent, owning):
        case = _case(generation, run, parent, owning)
        with _directory(parent, run.name, ".", expected=case) as fd:
            upper = _lstat(fd, "game-upper", "game-upper")
            if not (stat.S_ISDIR(upper.st_mode) and upper.st_uid == os.getuid()
                    and upper.st_dev == case.st_dev):
                raise CleanupFailure(errno.EPERM, "game-upper")
            with _directory(fd, "game-upper", "game-upper", expected=upper) as upper_fd, \
                    _absolute_directory(path) as install_fd:
                install = os.fstat(install_fd)
                if (install.st_dev, install.st_ino) != install_identity:
                    raise CleanupFailure(errno.ESTALE, ".")
                counts = _upper_counts(upper_fd, install_fd)
                # Refuse results after a visible change to either directory during collection.
                for directory, before in ((upper_fd, upper), (install_fd, install)):
                    after = os.fstat(directory)
                    if (_identity(before), before.st_mtime_ns, before.st_ctime_ns) != (
                            _identity(after), after.st_mtime_ns, after.st_ctime_ns):
                        raise CleanupFailure(errno.ESTALE, ".")
            if (_identity(_lstat(fd, "game-upper", "game-upper")) != _identity(upper)
                    or _identity(_lstat(parent, run.name, ".")) != _identity(case)
                    or _identity(_lstat(root_fd, generation.name, ".")) != _identity(owning)):
                raise CleanupFailure(errno.ESTALE, ".")
    return {"ok": True, **counts}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        super().error("invalid arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", metavar="GENERATION/positive")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--classify-game-upper", action="store_true")
    mode.add_argument("--survey-approved-spaces", action="store_true")
    parser.add_argument("--approved-install-root")
    parser.add_argument("--install-identity", metavar="DEV:INO")
    parser.add_argument("--protected-source-root", action="append", default=[])
    args = parser.parse_args(argv)
    if args.classify_game_upper or args.survey_approved_spaces:
        try:
            raw = args.install_identity
            if type(raw) is not str or not re.fullmatch(r"[0-9]{1,20}:[1-9][0-9]{0,19}", raw):
                raise CleanupFailure(errno.EINVAL, ".")
            pin = tuple(map(int, raw.split(":")))
            private_parent(DECK_TEST_ROOT)
            if args.survey_approved_spaces:
                if args.approved_install_root is None or not args.protected_source_root or any(
                        Path(path).anchor != "/" or Path(path) == Path("/") or ".." in Path(path).parts
                        or str(Path(path)) != path or "\0" in path for path in args.protected_source_root):
                    raise CleanupFailure(errno.EINVAL, ".")
                report = _shareable_survey(inspect_named_case(
                    DECK_TEST_ROOT, args.case, approved_install=args.approved_install_root,
                    protected=args.protected_source_root, install_identity=pin))
            else:
                if args.protected_source_root:
                    raise CleanupFailure(errno.EINVAL, ".")
                report = classify_named_game_upper(DECK_TEST_ROOT, args.case, args.approved_install_root, pin)
        except (Exception, KeyboardInterrupt) as error:
            report = {"ok": False, "errno": failure_record(error)["errno"]}
    else:
        if args.approved_install_root is not None or args.install_identity is not None or args.protected_source_root:
            parser.error("install pin is only accepted for the explicit inspection modes")
        try:
            private_parent(DECK_TEST_ROOT)
        except (Exception, KeyboardInterrupt) as error:
            report = {"ok": False, "refusal": failure_record(error), **_counts(()),
                      "counts_complete": False, "hidden_work": False}
        else:
            report = inspect_named_case(DECK_TEST_ROOT, args.case)
        # Ordinary survey stdout is private. Classifier stdout contains counts only.
    print(json.dumps(report), flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
