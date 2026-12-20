"""Stationary-only ownership and produced-log transport, exercised with fakes."""
import json
import os
import re
import stat
import subprocess
import time

from s5_stationary import Blocked, Result
from s5_stationary_mountinfo import verify_mountinfo

# Exact writable mounts observed for the pinned rootless Deck SDK on Podman
# 6.0.2. This is a closed contract, not a discovery step during startup.
DECK_RUNTIME_WRITABLE = {
    "/proc": ("proc", "proc"),
    "/dev/pts": ("devpts", "devpts"),
    "/dev/mqueue": ("mqueue", "mqueue"),
    **{f"/dev/{dev}": ("devtmpfs", "dev")
       for dev in ("null", "zero", "full", "tty", "random", "urandom")},
}


def require(value):
    if not value:
        raise Blocked(Result.PREFLIGHT)


def verify_owned_mounts(doc, *, ident, token, label, args, run, snapshot, scenario_path, socket, xauth):
    """Check declared mounts only; kernel evidence separately checks overlay dirs."""
    require(type(doc) is dict and doc.get("Id") == ident and
            doc.get("Config", {}).get("Labels", {}).get(label) == token and
            doc.get("HostConfig", {}).get("ReadonlyRootfs") is True)
    declared = {
        "/game": (str(args.install), True),
        "/private/modules": (str(run/"modules"), True),
        "/run/candidate.zip": (str(snapshot), False),
        scenario_path: (str(run/"scenario.txt"), False),
        "/store": (str(args.store), False),
        str(socket): (str(socket), False),
        "/run/host-xauth": (str(xauth), False),
    }
    tmpfs_opts = {"rw", "noexec", "nosuid", "nodev", "size=16m"}
    def exact_tmpfs(value):
        if type(value) is str:
            value = value.split(",")
        require(type(value) is list and all(type(v) is str for v in value)
                and len(value) == len(tmpfs_opts) and set(value) == tmpfs_opts)
    host = doc["HostConfig"]
    host_tmpfs = host.get("Tmpfs")
    if host_tmpfs is not None:
        require(type(host_tmpfs) is dict and set(host_tmpfs) <= {"/tmp"})
        if "/tmp" in host_tmpfs:
            exact_tmpfs(host_tmpfs["/tmp"])
    mounts = doc.get("Mounts")
    require(type(mounts) is list)
    seen = set()
    for mount in mounts:
        require(type(mount) is dict)
        dest = mount.get("Destination")
        if dest == "/tmp":
            # Depending on Podman, tmpfs may appear here or only in HostConfig.
            require(dest not in seen and mount.get("Type") == "tmpfs")
            exact_tmpfs(mount.get("Options"))
            seen.add(dest)
            continue
        require(type(dest) is str and dest in declared and dest not in seen)
        src, rw = declared[dest]
        require(mount.get("Source") == src and mount.get("RW") is rw)
        seen.add(dest)
    require(set(declared) <= seen and ("/tmp" in seen or "/tmp" in (host_tmpfs or {})))


class PrivateLog:
    """Bounded file reading from one private, non-linked owned path."""
    def __init__(self, path, max_log, *, clock=time.monotonic, sleep=time.sleep):
        self.fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        self.clock, self.sleep = clock, sleep
        self.max_log, self.total = max_log, 0
        st = os.fstat(self.fd)
        if not (stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                and st.st_mode & 0o077 == 0):
            self.close()
            raise Blocked(Result.PREFLIGHT)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _read(self):
        if self.fd is None:
            raise Blocked(Result.PROTOCOL)
        b = os.read(self.fd, 65536)
        self.total += len(b)
        if self.total > self.max_log:
            raise Blocked(Result.PROTOCOL)
        return b

    def until_exit(self, child, deadline):
        while self.clock() < deadline:
            status = child.poll()
            b = self._read()
            if b:
                yield b
            elif status is not None:
                return
            else:
                self.sleep(.05)  # Keep the existing owned runner's polling cadence.
        raise TimeoutError

    def trailing(self):
        while b := self._read():
            yield b


def process_snapshot(pid, *, with_mounts):
    """Read stat and optionally mountinfo through the same /proc directory fd."""
    def read_at(fd, name, maximum):
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as f:
            data = f.read(maximum + 1)
        require(0 < len(data) <= maximum)
        return data

    def start_time(fd):
        raw = read_at(fd, "stat", 65536)
        prefix, sep, fields = raw.rpartition(b") ")
        require(sep and prefix.startswith(f"{pid} (".encode()))
        words = fields.split()
        require(len(words) > 19 and re.fullmatch(rb"[0-9]{1,20}", words[19]))
        return int(words[19])

    require(type(pid) is int and pid > 0)
    try:
        fd = os.open(f"/proc/{pid}", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            first = start_time(fd)
            if not with_mounts:
                return first, None
            table = read_at(fd, "mountinfo", 1024 * 1024).decode("utf-8")
            require(start_time(fd) == first)
            return first, table
        finally:
            os.close(fd)
    except (OSError, UnicodeError):
        raise Blocked(Result.PREFLIGHT) from None


class RootlessOwnedTransport:
    """Initialise and verify a single owned process before attaching to it."""

    def __init__(self, guard, *, clock=time.monotonic, sleep=time.sleep,
                 read_process=process_snapshot):
        self.guard, self.clock, self.sleep = guard, clock, sleep
        self.read_process = read_process
        self.owned = guard.OwnedContainer()
        self.child = None

    def _podman(self, deadline, *argv):
        remaining = deadline - self.clock()
        require(remaining > 0)
        try:
            result = self.guard.run_podman(*argv, timeout=min(5, remaining))
        except (OSError, subprocess.SubprocessError):
            raise Blocked(Result.PREFLIGHT) from None
        require(result.returncode == 0)
        return result.stdout

    def _inspect(self, deadline, ident):
        raw = self._podman(deadline, "inspect", "--type", "container", ident)
        try:
            docs = json.loads(raw)
        except (TypeError, ValueError):
            raise Blocked(Result.PREFLIGHT) from None
        require(type(docs) is list and len(docs) == 1 and type(docs[0]) is dict)
        doc = docs[0]
        config, state = doc.get("Config"), doc.get("State")
        require(doc.get("Id") == ident and type(config) is dict and type(state) is dict)
        labels, pid = config.get("Labels"), state.get("Pid")
        require(type(labels) is dict and labels.get(self.guard.LABEL) == self.owned.token
                and type(pid) is int and pid > 0)
        return doc, state, pid

    def launch(self, argv, *, log, deadline, verify, install, run):
        require(self.child is None and not self.owned.attempted and self.clock() < deadline)
        ident = self.owned.create(argv, deadline)
        require(isinstance(ident, str) and re.fullmatch(r"[a-f0-9]{64}", ident)
                and ident == self.owned.id)
        try:
            self._podman(deadline, "init", ident)
            doc, state, pid = self._inspect(deadline, ident)
            require(state.get("Status") == "initialized" and state.get("Running") is False)
            verify(doc, ident, self.owned.token)
            start, table = self.read_process(pid, with_mounts=True)
            require(type(start) is int and start > 0 and type(table) is str)
            verify_mountinfo(table, run=run, install=install, runtime_writable=DECK_RUNTIME_WRITABLE)
            _, state, ready_pid = self._inspect(deadline, ident)
            require(ready_pid == pid and state.get("Status") == "initialized"
                    and state.get("Running") is False)
            require(self.read_process(pid, with_mounts=False) == (start, None)
                    and self.clock() < deadline)
            self.child = self.guard.attach_podman(ident, log)
            while True:
                _, state, active_pid = self._inspect(deadline, ident)
                require(active_pid == pid and self.read_process(pid, with_mounts=False) == (start, None))
                if state.get("Status") == "running" and state.get("Running") is True:
                    return self.child
                require(state.get("Status") == "initialized" and state.get("Running") is False
                        and self.child.poll() is None)
                self.sleep(.05)
        except (Blocked, OSError):
            self.stop()
            raise

    def stop(self):
        self.owned.cleanup()  # Existing exact full ID + label ownership verification.
