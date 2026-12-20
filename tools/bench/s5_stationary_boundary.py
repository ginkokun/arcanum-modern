"""Stationary-only adapters for the established Deck runner. No runnable CLI."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import stat

from s5_stationary import Blocked, Result
# The exact M8 provider already honors this name. M8 through M12 share one attempt.
CONTROL_RECEIPT = ".s5-stationary-m8.once"


def require(ok):
    if not ok:
        raise Blocked(Result.PREFLIGHT)


@contextmanager
def locked_state(deck, args):
    """Reuse the original canonical, same-UID heavy lock and already-open state fd."""
    with deck.canonical_run_lock(args) as (lock, state):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Blocked(Result.PREFLIGHT) from None
        yield state


def claim_in_state(state, args, expected_hash, deck, *, created=lambda: None):
    """Reserve after locked preflight and final package/store check. Never reset."""
    marker = args.lock.with_name(CONTROL_RECEIPT)
    roots = (args.engine, args.install, args.fixture, args.store, args.out,
             *(Path(p).resolve() for p in args.protected))
    require(all(p is not None and marker != p and marker not in p.parents
                and p not in marker.parents for p in roots))
    require(not deck.guard.mount_source(args.lock.parent).startswith("/dev/mmcblk"))
    require(re.fullmatch(r"[a-f0-9]{64}", expected_hash) and re.fullmatch(r"[a-f0-9]{40}", args.sha))
    st = os.fstat(state)
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o022 == 0)
    id_pin = (args.lock.parent.stat().st_dev, args.lock.parent.stat().st_ino)
    require(id_pin == (st.st_dev, st.st_ino))
    # A previous marker is not a reservation made by this run.
    try:
        os.stat(CONTROL_RECEIPT, dir_fd=state, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise Blocked(Result.PREFLIGHT)
    fd = None
    try:
        fd = os.open(CONTROL_RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=state)
        created()  # Mark spent before fdopen, writing, or either fsync.
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(f"{args.sha} {expected_hash}\n".encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(state)
        return claim_identity(os.fstat(fd))
    except FileExistsError:
        raise Blocked(Result.PREFLIGHT) from None
    except BaseException as error:
        # Even if an asynchronous exception came after the kernel created
        # the file but before Python stored the fd, account for the marker.
        # This runs under the same canonical lock and never unlinks it.
        try:
            os.stat(CONTROL_RECEIPT, dir_fd=state, follow_symlinks=False)
        except FileNotFoundError:
            pass
        except OSError:
            created()  # Unknown marker state after a failed exclusive create: fail closed.
        else:
            created()
        if isinstance(error, OSError):
            raise Blocked(Result.PREFLIGHT) from None
        raise
    finally:
        if fd is not None:
            os.close(fd)


def claim_identity(st):
    return st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_nlink, st.st_size, st.st_ctime_ns, st.st_mtime_ns


def verify_claim(state, expected, sha, plan_hash):
    """Check only the marker this run atomically claimed; never repair or replace it."""
    content = f"{sha} {plan_hash}\n".encode("ascii")
    try:
        fd = os.open(CONTROL_RECEIPT, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=state)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            require(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o600
                    and st.st_uid == os.getuid() and st.st_nlink == 1
                    and st.st_size == len(content) and claim_identity(st) == expected
                    and stream.read(len(content) + 1) == content
                    and claim_identity(os.fstat(stream.fileno())) == expected)
        require(claim_identity(os.stat(CONTROL_RECEIPT, dir_fd=state, follow_symlinks=False)) == expected)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None


def strict_manifest(copies, root):
    """Like the existing bounded tree walker, but never accepts backup/log extras."""
    files, folders = copies.tree(root)
    rows = {}
    for rel in sorted(files):
        path = copies.lookup(root, rel)
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
        digest = copies.sha(path)
        after = path.lstat()
        require((before.st_dev, before.st_ino, before.st_size, before.st_ctime_ns, before.st_mtime_ns)
                == (after.st_dev, after.st_ino, after.st_size, after.st_ctime_ns, after.st_mtime_ns))
        rows[rel] = before.st_size, digest
    require(copies.tree(root) == (files, folders))
    return rows, frozenset(folders)


def changes(before, after):
    """Local only: pairs of relative names and old/new sizes, never bytes or hashes."""
    a, af = before
    b, bf = after
    return [(name, a.get(name, (None,))[0], b.get(name, (None,))[0])
            for name in sorted(a.keys() | b.keys() | af | bf)
            if a.get(name) != b.get(name) or (name in af) != (name in bf)]


def approved_build(deck, engine, sha, pinned_merge, pinned_tree, reviewed_tree, *, ancestry):
    """Bind the engine and tracked driver to the exact final #92 merge and reviewed tree."""
    require(sha == pinned_merge and all(re.fullmatch(r"[a-f0-9]{40}", v or "")
                for v in (sha, pinned_tree, reviewed_tree, ancestry)) and pinned_tree == reviewed_tree)
    deck.checked_sha(engine, sha)
    git = ("git", "--no-replace-objects", "-C", str(engine))
    head, *parents = deck.output(*git, "rev-list", "--parents", "-n", "1", sha).split()
    require(head == sha and len(parents) == 2)
    require(deck.output(*git, "rev-parse", sha + "^{tree}") == pinned_tree)
    deck.output(*git, "merge-base", "--is-ancestor", ancestry, sha)
    return pinned_tree


def prepare_overlay(run):
    """Create only new same-owner upper/work directories under the owned attempt."""
    require(run.is_absolute() and run.resolve() == run)
    root = os.open(run, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(root)
        require(info.st_uid == os.getuid() and info.st_mode & 0o077 == 0)
        for name in ("game-upper", "game-work"):
            os.mkdir(name, mode=0o700, dir_fd=root)
            st = os.stat(name, dir_fd=root, follow_symlinks=False)
            require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_dev == info.st_dev)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None
    finally:
        os.close(root)
    return run / "game-upper", run / "game-work"


def checked_container_options(deck, args, run, snapshot, connection, seed_map):
    """Prepare existing fixed Deck settings plus the sole stationary native mode."""
    require(type(seed_map) is int and seed_map > 0)
    opts = list(deck.container_options(args, 1, run, snapshot, connection))
    require(opts.count("--network=none") == 1)
    require(opts[opts.index("--memory") + 1] == "8g")
    require(opts[opts.index("--cpus") + 1] == "6")
    require(opts[-3:] == ["bash", "-euc", deck.START])
    require(deck.START.rstrip().endswith("exec /game/arcanum-modern --renaissance-launcher"))
    require(not any("ARC_BENCH_ROUTE_" in opt or "ARC_BENCH_FIXTURE_SEED_MAP" in opt for opt in opts))
    require(f"ARC_BENCH_SCENARIO={deck.SCENARIO_PATH}" in opts)
    overlay = f"{args.install}:/game:O"
    require(opts.count(overlay) == 1 and opts[opts.index(overlay) - 1] == "--volume")
    require(run.is_absolute() and not any(c in str(run) for c in ",:\n\r"))
    upper, work = run / "game-upper", run / "game-work"
    opts[opts.index(overlay)] = f"{overlay},upperdir={upper},workdir={work}"
    mounts = [opts[i+1] for i, flag in enumerate(opts) if flag == "--volume"]
    require(f"{run / 'modules'}:/private/modules:rw" in mounts
            and f"{snapshot}:/run/candidate.zip:ro" in mounts
            and f"{run / 'scenario.txt'}:{deck.SCENARIO_PATH}:ro" in mounts
            and f"{args.store}:/store:ro" in mounts
            and not any(str(run)+":" in m for m in mounts))
    require(all(m.endswith(":ro") or m == f"{run / 'modules'}:/private/modules:rw" or
                m == f"{overlay},upperdir={upper},workdir={work}" for m in mounts))
    edge = opts.index("--workdir")
    opts[edge:edge] = ["--read-only", "--read-only-tmpfs=false",
                       "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
                       "--env", "ARC_BENCH_ROUTE_CONTROL=1",
                       "--env", f"ARC_BENCH_FIXTURE_SEED_MAP={seed_map}"]
    return opts
