"""Validate one owned container's kernel mount table before start."""

from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from s5_stationary import Blocked, Result


_ESCAPE = re.compile(r"\\([0-3][0-7]{2})")


def require(ok):
    if not ok:
        raise Blocked(Result.PREFLIGHT)


def decode(field):
    """Split transport delimiters first, then decode one kernel escape at a time."""
    require("\\" not in _ESCAPE.sub("", field))
    chunks = []
    end = 0
    for match in _ESCAPE.finditer(field):
        chunks.append(os.fsencode(field[end:match.start()]))
        chunks.append(bytes([int(match.group(1), 8)]))
        end = match.end()
    chunks.append(os.fsencode(field[end:]))
    decoded = os.fsdecode(b"".join(chunks))
    require("\0" not in decoded)
    return decoded


def options(field):
    result = {}
    for raw in field.split(","):
        key, sep, value = raw.partition("=")
        require(key and key not in result and (not sep or value))
        result[key] = decode(value) if sep else None
    return result


@dataclass(frozen=True)
class Mount:
    mount_id: str
    root: str
    target: str
    vfs: dict
    fs: str
    source: str
    superblock: dict

    @property
    def writable(self):
        return "rw" in self.vfs


def mount_rows(table):
    require(type(table) is str and bool(table) and "\0" not in table)
    rows = []
    ids = set()
    for line in table.splitlines():
        # mountinfo uses ASCII spaces, never literal whitespace inside fields.
        left, sep, right = line.partition(" - ")
        a, b = left.split(" "), right.split(" ")
        require(sep and len(a) >= 6 and len(b) == 3 and all(a) and all(b))
        require(all(re.fullmatch(r"[0-9]+", part) for part in a[:2])
                and re.fullmatch(r"[0-9]+:[0-9]+", a[2]))
        require(a[0] not in ids)
        ids.add(a[0])
        root, target = decode(a[3]), decode(a[4])
        require(root.startswith("/") and target.startswith("/")
                and "\0" not in root and "\0" not in target)
        vfs = options(a[5])
        require(("ro" in vfs) != ("rw" in vfs)
                and all(vfs.get(flag) is None for flag in ("ro", "rw")))
        rows.append(Mount(a[0], root, target, vfs, b[0], decode(b[1]), options(b[2])))
    return rows


def owned_directory(path, uid):
    try:
        # resolve() equality rejects aliases and symlinks in ancestors too.
        require(path.is_absolute() and path.resolve(strict=True) == path)
        entry = path.lstat()
        require(stat.S_ISDIR(entry.st_mode) and entry.st_uid == uid)
        return entry
    except (OSError, RuntimeError) as err:
        raise Blocked(Result.PREFLIGHT) from err


def verify_mountinfo(table: str, *, run: Path, install: Path,
                     runtime_writable: Mapping[str, tuple[str, str, str]],
                     modules_identity: tuple[int, int], uid: int | None = None) -> None:
    """Require kernel evidence and the bound PID's no-symlink modules identity.

    The transport supplies the container-side device and inode separately.
    """
    rows = mount_rows(table)
    uid = os.getuid() if uid is None else uid
    upper, work = run / "game-upper", run / "game-work"
    for path in (run, upper, work):
        owned_directory(path, uid)
    modules_entry = owned_directory(run / "modules", uid)
    require(type(modules_identity) is tuple and len(modules_identity) == 2
            and all(type(part) is int for part in modules_identity)
            and modules_identity == (modules_entry.st_dev, modules_entry.st_ino))
    try:
        # Match the named kernel lowerdir to one canonical existing install.
        require(install.is_absolute() and install.resolve(strict=True) == install
                and install.is_dir())
    except (OSError, RuntimeError) as err:
        raise Blocked(Result.PREFLIGHT) from err

    by_target = {}
    for row in rows:
        by_target.setdefault(row.target, []).append(row)

    def one(name):
        entries = by_target.get(name, [])
        require(len(entries) == 1)
        return entries[0]

    root, game, modules, tmp = map(one, ("/", "/game", "/private/modules", "/tmp"))
    require(not root.writable)
    require(game.writable and game.fs == "overlay" and game.root == "/")
    lower = game.superblock.get("lowerdir")
    require(lower == str(install) and ":" not in lower
            and not {"lowerdir+", "datadir", "datadir+"} & game.superblock.keys())
    require(all(game.superblock.get(key) == str(path) for key, path in (
        ("upperdir", upper), ("workdir", work))))
    require(modules.writable)
    require(tmp.writable and (tmp.fs, tmp.source, tmp.root) == ("tmpfs", "tmpfs", "/"))
    require(all(flag in tmp.vfs and tmp.vfs[flag] is None
                for flag in ("noexec", "nosuid", "nodev")))
    # Kernel mountinfo reports the 16 MiB request in KiB.
    require(tmp.superblock.get("size") == "16384k")
    for row in rows:
        if not row.writable or row.target in {"/game", "/private/modules", "/tmp"}:
            continue
        require(len(by_target[row.target]) == 1)
        require(runtime_writable.get(row.target) == (row.fs, row.source, row.root))
