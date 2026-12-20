"""Stationary-only ownership and produced-log transport, exercised with fakes."""
import json
import os
import re
import stat
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

from s5_stationary import Blocked, Result
from s5_stationary_mountinfo import verify_mountinfo

# Exact writable mounts observed for the pinned rootless Deck SDK on Podman
# 6.0.2. This is a closed contract, not a discovery step during startup.
DECK_RUNTIME_WRITABLE = {
    "/proc": ("proc", "proc", "/"),
    "/dev/pts": ("devpts", "devpts", "/"),
    "/dev/mqueue": ("mqueue", "mqueue", "/"),
    **{f"/dev/{dev}": ("devtmpfs", "dev", f"/{dev}")
       for dev in ("null", "zero", "full", "tty", "random", "urandom")},
}


def require(value):
    if not value:
        raise Blocked(Result.PREFLIGHT)


def _exact_absolute_path(value):
    """Reject alternate spellings before Path can normalize them."""
    require(type(value) is str and value.startswith("/") and "\0" not in value)
    require(all(component not in {"", ".", ".."} for component in value[1:].split("/")))
    return Path(value)


def _require_real_directory(path):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        with ExitStack() as stack:
            fd = os.open("/", flags)
            stack.callback(os.close, fd)
            # Each child is opened from the already-bound parent fd. Do not
            # follow a symlink or re-resolve an earlier verified component.
            for component in path.parts[1:]:
                fd = os.open(component, flags, dir_fd=fd)
                stack.callback(os.close, fd)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None


def _verify_declared_game_source(doc, ident, mount):
    """Bind Podman's synthetic merge directory to this initialized container."""
    state = doc.get("State")
    require(type(ident) is str and re.fullmatch(r"[a-f0-9]{64}", ident)
            and doc.get("Id") == ident and type(state) is dict
            and state.get("Status") == "initialized" and state.get("Running") is False
            and type(state.get("Pid")) is int and state["Pid"] > 0)
    anchor = _exact_absolute_path(doc.get("StaticDir"))
    source = _exact_absolute_path(mount.get("Source"))
    require(anchor.parts[-2:] == (ident, "userdata")
            and mount.get("Type") == "bind" and mount.get("RW") is True)
    prefix = len(anchor.parts)
    relative = source.parts[prefix:]
    require(source.parts[:prefix] == anchor.parts and len(relative) == 3
            and relative[0] == "overlay" and relative[2] == "merge"
            and re.fullmatch(r"0|[1-9][0-9]{0,9}", relative[1]))
    _require_real_directory(source)


def verify_owned_mounts(doc, *, ident, token, label, args, run, snapshot, scenario_path, socket, xauth):
    """Check declared mounts only; kernel evidence separately checks overlay dirs."""
    require(type(doc) is dict and doc.get("Id") == ident and
            doc.get("Config", {}).get("Labels", {}).get(label) == token and
            doc.get("HostConfig", {}).get("ReadonlyRootfs") is True)
    declared = {
        "/game": (None, True),  # Synthetic Source is verified against StaticDir.
        "/private/modules": (str(run/"modules"), True),
        "/run/candidate.zip": (str(snapshot), False),
        scenario_path: (str(run/"scenario.txt"), False),
        "/store": (str(args.store), False),
        str(socket): (str(socket), False),
        "/run/host-xauth": (str(xauth), False),
    }
    tmpfs_opts = {"rw", "noexec", "nosuid", "nodev", "size=16m"}

    def exact_tmpfs(value, *, host_declaration=False):
        if type(value) is str:
            value = value.split(",")
        require(type(value) is list and all(type(v) is str for v in value))
        found = set(value)
        # 6.0.2 reports these defaults in HostConfig.Tmpfs only. Keep the
        # complete required set and reject duplicate or unfamiliar options.
        allowed = tmpfs_opts | ({"rprivate", "tmpcopyup"} if host_declaration else set())
        require(len(value) == len(found) and tmpfs_opts <= found <= allowed)

    host_tmpfs = doc["HostConfig"].get("Tmpfs")
    require(type(host_tmpfs) is dict and set(host_tmpfs) == {"/tmp"})
    exact_tmpfs(host_tmpfs["/tmp"], host_declaration=True)
    mounts = doc.get("Mounts")
    require(type(mounts) is list)
    seen = set()
    for mount in mounts:
        require(type(mount) is dict)
        dest = mount.get("Destination")
        if dest == "/tmp":
            # HostConfig.Tmpfs is required; any supplemental row stays exact-five.
            require(dest not in seen and mount.get("Type") == "tmpfs")
            exact_tmpfs(mount.get("Options"))
            seen.add(dest)
            continue
        require(type(dest) is str and dest in declared and dest not in seen)
        src, rw = declared[dest]
        if dest == "/game":
            _verify_declared_game_source(doc, ident, mount)
        else:
            require(mount.get("Source") == src and mount.get("RW") is rw)
        seen.add(dest)
    require(set(declared) <= seen)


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


DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _fd_identity(fd):
    observed = os.fstat(fd)
    require(stat.S_ISDIR(observed.st_mode))
    return observed.st_dev, observed.st_ino


def _owned_modules_identity(run):
    """Use actual directory handles; refuse symlinks or foreign ownership."""
    try:
        run_fd = os.open(run, DIR_FLAGS)
        try:
            require(os.fstat(run_fd).st_uid == os.getuid())
            modules_fd = os.open("modules", DIR_FLAGS, dir_fd=run_fd)
            try:
                require(os.fstat(modules_fd).st_uid == os.getuid())
                return _fd_identity(modules_fd)
            finally:
                os.close(modules_fd)
        finally:
            os.close(run_fd)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None


def _process_modules_identity(pid_fd):
    # The kernel's /proc/PID/root magic link is intentional. All user-controlled
    # descendants are opened without following symlinks from that bound root fd.
    root_fd = os.open("root", os.O_RDONLY | os.O_DIRECTORY, dir_fd=pid_fd)
    try:
        private_fd = os.open("private", DIR_FLAGS, dir_fd=root_fd)
        try:
            modules_fd = os.open("modules", DIR_FLAGS, dir_fd=private_fd)
            try:
                return _fd_identity(modules_fd)
            finally:
                os.close(modules_fd)
        finally:
            os.close(private_fd)
    finally:
        os.close(root_fd)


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
                return first, None, None
            table = read_at(fd, "mountinfo", 1024 * 1024).decode("utf-8")
            modules = _process_modules_identity(fd)
            require(start_time(fd) == first)
            return first, table, modules
        finally:
            os.close(fd)
    except (OSError, UnicodeError):
        raise Blocked(Result.PREFLIGHT) from None


def process_readonly_file_identities(pid):
    """Report only the two fixed, no-follow staged file bindings."""
    try:
        with ExitStack() as stack:
            proc = os.open(f"/proc/{pid}", DIR_FLAGS)
            stack.callback(os.close, proc)
            root = os.open("root", os.O_RDONLY | os.O_DIRECTORY, dir_fd=proc)
            stack.callback(os.close, root)
            run = os.open("run", DIR_FLAGS, dir_fd=root)
            stack.callback(os.close, run)
            entries = []
            for name in ("candidate.zip", "bench-scenario"):
                fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=run)
                stack.callback(os.close, fd)
                st = os.fstat(fd)
                require(stat.S_ISREG(st.st_mode))
                entries.append((st.st_dev, st.st_ino))
            return tuple(entries)
    except OSError:
        raise Blocked(Result.PREFLIGHT) from None


class RootlessOwnedTransport:
    """Initialise and verify a single owned process before attaching to it."""

    def __init__(self, guard, *, clock=time.monotonic, sleep=time.sleep,
                 read_process=process_snapshot, read_owned_modules=_owned_modules_identity):
        self.guard, self.clock, self.sleep = guard, clock, sleep
        self.read_process = read_process
        self.read_owned_modules = read_owned_modules
        self.owned = guard.OwnedContainer()
        self.child = None
        self.attach_attempted = False
        self.running_confirmed = False
        self.prepared = None
        self.cleanup_attempted = False
        self.cleanup_failed = False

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

    def prepare(self, argv, *, deadline, verify, install, run, bound_files=None):
        require(self.child is None and not self.owned.attempted and not self.cleanup_attempted
                and self.clock() < deadline)
        try:
            ident = self.owned.create(argv, deadline)
            require(isinstance(ident, str) and re.fullmatch(r"[a-f0-9]{64}", ident)
                    and ident == self.owned.id)
            self._podman(deadline, "init", ident)
            doc, state, pid = self._inspect(deadline, ident)
            require(state.get("Status") == "initialized" and state.get("Running") is False)
            verify(doc, ident, self.owned.token)
            owned_modules = self.read_owned_modules(run)
            start, table, modules = self.read_process(pid, with_mounts=True)
            require(type(start) is int and start > 0 and type(table) is str
                    and type(modules) is tuple and len(modules) == 2 and modules == owned_modules)
            verify_mountinfo(table, run=run, install=install, runtime_writable=DECK_RUNTIME_WRITABLE,
                             modules_identity=modules)
            self.prepared = (ident, pid, start, owned_modules, table, verify, install, run, bound_files)
        except (Exception, KeyboardInterrupt):
            try:
                self.stop()
            except (Exception, KeyboardInterrupt):
                # Cleanup status is latched separately; preserve the first failure.
                pass
            raise

    def reverify_prepared(self, deadline):
        require(self.prepared is not None and not self.attach_attempted and not self.cleanup_attempted)
        ident, pid, start, owned_modules, table, verify, install, run, bound_files = self.prepared
        doc, state, ready_pid = self._inspect(deadline, ident)
        require(ident == self.owned.id and ready_pid == pid
                and state.get("Status") == "initialized" and state.get("Running") is False)
        verify(doc, ident, self.owned.token)
        current_start, current_table, modules = self.read_process(pid, with_mounts=True)
        require((current_start, current_table, modules) == (start, table, owned_modules))
        require(self.read_owned_modules(run) == owned_modules)
        verify_mountinfo(current_table, run=run, install=install,
                         runtime_writable=DECK_RUNTIME_WRITABLE, modules_identity=modules)
        if bound_files is not None:
            bound_files(pid)
        require(self.read_process(pid, with_mounts=False) == (start, None, None)
                and self.clock() < deadline)

    def attach_prepared(self, *, log, deadline, before_attach=None):
        try:
            self.reverify_prepared(deadline)
            ident, pid, start, *_ = self.prepared
            if before_attach is not None:
                before_attach()
                require(self.read_process(pid, with_mounts=False) == (start, None, None)
                        and self.clock() < deadline)
            self.attach_attempted = True
            self.child = self.guard.attach_podman(ident, log)
            while True:
                _, state, active_pid = self._inspect(deadline, ident)
                require(active_pid == pid and self.read_process(pid, with_mounts=False) == (start, None, None))
                if state.get("Status") == "running" and state.get("Running") is True:
                    self.running_confirmed = True
                    return self.child
                require(state.get("Status") == "initialized" and state.get("Running") is False
                        and self.child.poll() is None)
                self.sleep(.05)
        except (Exception, KeyboardInterrupt):
            try:
                self.stop()
            except (Exception, KeyboardInterrupt):
                # Cleanup status is latched separately; preserve the first failure.
                pass
            raise

    def launch(self, argv, *, log, deadline, verify, install, run):
        """Existing no-game fixture convenience; gameplay reserves between stages."""
        self.prepare(argv, deadline=deadline, verify=verify, install=install, run=run)
        return self.attach_prepared(log=log, deadline=deadline)

    def stop(self):
        if self.cleanup_failed:
            raise Blocked(Result.CLEANUP)
        if self.cleanup_attempted:
            return
        self.cleanup_attempted = True
        try:
            # An interrupted create with no usable ID is discoverable by its
            # random label, and cleanup verifies the full ID + label before stop.
            ident = self.owned.id
            if ident is not None and not (isinstance(ident, str) and re.fullmatch(r"[a-f0-9]{64}", ident)):
                self.owned.id = None
            self.owned.cleanup()
        except (Exception, KeyboardInterrupt):
            self.cleanup_failed = True
            raise Blocked(Result.CLEANUP) from None
