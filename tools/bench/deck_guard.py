#!/usr/bin/env python3
"""Fail-closed rules of the Deck check: paths, input receipts and container ownership.

Nothing here writes, except cleanup of a container that this run created.
"""

import os
import re
import secrets
import stat
import subprocess as sp
import time
from pathlib import Path

LABEL = "arcanum.deck-check"
APPROVED_FIXTURE = "5644c3a1afe4f092f05dd1c4036e839162f360f365ecf0fbf7701d375297b768"
# Characters that would change the meaning of a podman --volume specification.
UNSAFE = re.compile(r"[:,\n\r\0]")
# Every Podman call runs on this machine: the flag wins over configuration, and
# variables that select another service are not passed on.
PODMAN = ("podman", "--remote=false")
REMOTE_VARIABLES = ("CONTAINER_HOST", "CONTAINER_CONNECTION", "CONTAINER_SSHKEY")


class Blocked(RuntimeError):
    """A precondition or observation failed. Stop; do not retry."""


def need(condition, message):
    if not condition:
        raise Blocked(message)


def local_environment():
    return {k: v for k, v in os.environ.items() if k not in REMOTE_VARIABLES}


def run_podman(*args, timeout=30):
    return sp.run([*PODMAN, *args], env=local_environment(), stdout=sp.PIPE, stderr=sp.PIPE,
                  text=True, timeout=timeout)


def attach_podman(ident, log):
    return sp.Popen([*PODMAN, "start", "--attach", ident], env=local_environment(), stdout=log, stderr=log)


def require_rootless(timeout=30):
    need(os.getuid() != 0 and os.getuid() == os.geteuid(),
         "run the scenario as the unprivileged Deck session user (no sudo)")
    info = run_podman("info", "--format", "{{.Host.Security.Rootless}}", timeout=timeout)
    need(info.returncode == 0 and info.stdout.strip() == "true",
         "local Podman did not confirm rootless operation")


def time_left(deadline):
    remaining = deadline - time.monotonic()
    need(remaining > 0, "scenario time budget exceeded")
    return remaining


def check_containers(image):
    require_rootless()
    running = run_podman("ps", "--quiet")
    need(running.returncode == 0, "cannot list containers")
    need(not running.stdout.strip(), "a container is already running")
    need(run_podman("image", "exists", image).returncode == 0, "SDK image is missing")


def overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def mount_source(path):
    return sp.check_output(["findmnt", "-no", "SOURCE", "--target", str(path)],
                           text=True, stderr=sp.DEVNULL, timeout=5).strip()


def check_paths(out, inputs, lock, protected):
    """Return resolved (out, inputs, lock), or block before anything is written.

    out must be new, inside an existing directory reached without symlinks, and
    disjoint from every input, the lock and every protected path. No input or the
    lock may lie in or around a protected path. The test install is disjoint from
    every other input.
    """
    need(protected and all(str(p) for p in protected), "no protected paths were given")
    protected = [Path(p).resolve() for p in protected]
    need(all(p != Path("/") for p in protected), "a protected path is the filesystem root")

    need(not os.path.lexists(out), "--out already exists; a blocked run is not retried in place")
    out = Path(os.path.abspath(out))
    need(out.parent.is_dir(), "the parent of --out is not an existing directory")
    need(out.parent.resolve() == out.parent, "--out is reached through a symlink")

    inputs = {name: Path(path).resolve() for name, path in inputs.items() if path is not None}
    lock = Path(os.path.abspath(lock))
    need(os.path.lexists(lock) and stat.S_ISREG(lock.lstat().st_mode), "the lock is not a regular file")
    lock = lock.resolve()

    for name, path in [("out", out), ("lock", lock), *inputs.items()]:
        need(not UNSAFE.search(str(path)), f"the {name} path holds a character that is not allowed")
        need(not any(overlaps(path, p) for p in protected), f"the {name} path overlaps a protected path")
    for name, path in [("lock", lock), *inputs.items()]:
        need(not overlaps(out, path), f"--out overlaps the {name} path")
        if name != "install":
            need("install" not in inputs or not overlaps(inputs["install"], path),
                 f"the test install overlaps the {name} path")
    need(not mount_source(out.parent).startswith("/dev/mmcblk"), "--out is on SD/MMC storage")
    return out, inputs, lock


def check_install_receipt(install, protected, *, install_fd=None):
    """The marker written by `ard test-install` must name a protected source copy.

    An already pinned root may supply its descriptor; in that case we never
    re-resolve the install pathname or follow a replaced receipt marker.
    """
    if install_fd is None:
        marker = install / ".ard-test-install"
        need(marker.is_file() and not marker.is_symlink(), "the test install has no receipt")
        text = marker.read_text()
    else:
        def identity(info):
            return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns

        marker = ".ard-test-install"
        before = os.stat(marker, dir_fd=install_fd, follow_symlinks=False)
        need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
             and 0 < before.st_size <= 16_384, "the test install has no receipt")
        fd = os.open(marker, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=install_fd)
        with os.fdopen(fd, "rb") as stream:
            need(identity(os.fstat(stream.fileno())) == identity(before), "the test install receipt changed")
            raw = stream.read(16_385)
            need(len(raw) == before.st_size and identity(os.fstat(stream.fileno())) == identity(before),
                 "the test install receipt changed")
        need(identity(os.stat(marker, dir_fd=install_fd, follow_symlinks=False)) == identity(before),
             "the test install receipt changed")
        text = raw.decode("utf-8")
    fields = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    need(fields.get("source", "").startswith("/") and fields.get("created")
         and re.fullmatch(r"[0-9a-f]{64}", fields.get("source_fingerprint", "")),
         "the test install receipt is invalid")
    source = Path(fields["source"]).resolve()
    need(any(source == p or p in source.parents for p in map(lambda p: Path(p).resolve(), protected)),
         "the test install receipt names an unexpected source")


def check_fixture_receipt(fixture):
    """SHA256SUMS must list exactly the regular files under modules/, without links."""
    manifest, modules = fixture / "SHA256SUMS", fixture / "modules"
    need(manifest.is_file() and not manifest.is_symlink(), "the save fixture has no receipt")
    need(modules.is_dir() and not modules.is_symlink(), "the save fixture has no modules directory")
    listed = []
    for line in manifest.read_text().splitlines():
        match = re.fullmatch(r"[0-9a-f]{64} [ *](?:\./)?(modules/.+)", line)
        need(match and ".." not in Path(match[1]).parts, "the save fixture receipt is invalid")
        listed.append(match[1])
    files = []
    for path in modules.rglob("*"):
        mode = path.lstat().st_mode
        need(stat.S_ISREG(mode) or stat.S_ISDIR(mode), "the save fixture holds a link or special file")
        if stat.S_ISREG(mode):
            files.append(path.relative_to(fixture).as_posix())
    need(listed and sorted(listed) == sorted(files), "the save fixture differs from its receipt")


class OwnedContainer:
    """One container, identified by the full ID returned at creation and a random label.

    A name collision or any other failed creation leaves every existing
    container alone. Stop and removal address only the verified full ID.
    """

    def __init__(self):
        self.token, self.id, self.attempted = secrets.token_hex(16), None, False

    def create(self, options, deadline):
        require_rootless(timeout=min(30, time_left(deadline)))
        timeout = min(60, time_left(deadline))
        self.attempted = True
        done = run_podman("create", "--label", f"{LABEL}={self.token}", *options, timeout=timeout)
        need(done.returncode == 0, "podman create failed")
        ident = done.stdout.strip()
        need(re.fullmatch(r"[0-9a-f]{64}", ident), "podman create returned no container ID")
        self.id = ident
        return ident

    def cleanup(self):
        """Remove the owned container and verify that it is gone. Raise if not certain."""
        if not self.attempted:
            return
        if self.id is None:
            # Creation may have failed or timed out after the container appeared.
            found = run_podman("ps", "--all", "--no-trunc", "--quiet", "--filter", f"label={LABEL}={self.token}")
            need(found.returncode == 0, "cannot look for a container of this run")
            ids = found.stdout.split()
            if not ids:
                return
            need(len(ids) == 1 and re.fullmatch(r"[0-9a-f]{64}", ids[0]), "ambiguous containers of this run")
            self.id = ids[0]
        if not self._exists():
            return
        seen = run_podman("inspect", "--type", "container", "--format",
                          f'{{{{.Id}}}} {{{{index .Config.Labels "{LABEL}"}}}}', self.id)
        need(seen.returncode == 0 and seen.stdout.split() == [self.id, self.token],
             f"ownership of container {self.id} is not verified; it was not touched")
        run_podman("stop", "--time", "3", self.id)
        run_podman("rm", "--force", self.id)
        need(not self._exists(), f"container {self.id} is still present")

    def _exists(self):
        code = run_podman("container", "exists", self.id).returncode
        need(code in (0, 1), f"cannot tell whether container {self.id} exists")
        return code == 0
