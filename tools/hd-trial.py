#!/usr/bin/env python3
"""Prepare and start a private copy of the game that downloads HD files from Lab-01 or from R2.

  build    the download helper that trusts one source
  prepare  a new copy of a game folder, with that helper
  play     start the copy; for Lab-01 through an SSH tunnel

The source is chosen by the trust file, which has the format of tools/hd-media/catalogue.json
and holds no secret: "lab" has addresses on this computer only, "r2" has HTTPS addresses only.
Nothing here uploads, and no release contains such a helper. See docs/hd-media.md.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
NOTE = "hd-trial.json"
SIGNALS = [n for n in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, n)]
LOCAL = {"localhost", "127.0.0.1", "::1"}
GAME = {"win32": "arcanum-modern.exe", "darwin": "Arcanum Modern.app/Contents/MacOS/Arcanum Community Edition"}.get(
    sys.platform, "arcanum-modern")
# What an earlier download left, and the file that can point at the player's real saves.
LEFT_OUT = ("hd-media", "hd-store", "hd-movies", "hd-portraits", "hd-slides", "hd-worldmap", "save-directory.txt")


def fail(text):
    raise SystemExit(f"hd-trial: {text}")


def read_trust(path, source):
    """The trust file and, for Lab-01, the local port that has to lead there."""
    trust = json.loads(path.read_text())
    urls = [urlsplit(u) for name in ("addresses", "texture_addresses", "origins") for u in trust.get(name, [])]
    if not trust.get("keys") or not trust.get("origins") or len(urls) == len(trust["origins"]):
        fail(f"{path} names no source yet: it needs a key, an address and an origin")
    if source == "r2":
        if any(u.scheme != "https" or u.hostname in LOCAL for u in urls):
            fail(f"{path} is not an R2 source: every address must be HTTPS on another computer")
        return None
    ports = {u.port for u in urls}
    if any(u.scheme != "http" or u.hostname != "127.0.0.1" for u in urls) or len(ports) != 1 or None in ports:
        fail(f"{path} is not a Lab-01 source: every address must be http://127.0.0.1 with the same port")
    return ports.pop()


def helper_path(game):
    found = [p for p in (game / "ArcanumModern/hd" / n for n in ("hd-media-helper", "hd-media-helper.exe")) if p.is_file()]
    return found[0] if found else fail(f"{game} has no HD download helper; use an unpacked game of this fork")


def build(args):
    read_trust(args.trust, args.source)
    env = dict(os.environ, HD_MEDIA_STAGE_TRUST=str(args.trust.resolve()))
    lines = subprocess.check_output(
        ["cargo", "build", "--locked", "--release", "-p", "hd-media-helper", "--features", "stage",
         "--message-format=json-render-diagnostics"], cwd=ROOT, env=env)
    built = [item["executable"] for item in map(json.loads, lines.splitlines())
             if item.get("reason") == "compiler-artifact" and item.get("executable")]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built[-1], args.output)
    print(f"Helper for {args.source}: {args.output}")


def identity(path):
    info = os.stat(path)
    return info.st_dev, info.st_ino


def folders(game):
    """Every folder that the copy would read, also behind links. Refuses links that cannot be copied."""
    found = set()

    def visit(folder, above):
        this = identity(folder)
        if this in above:
            fail(f"{folder} leads back to a folder above it")
        found.add(this)
        for entry in os.scandir(folder):
            if not os.path.exists(entry.path):
                fail(f"{entry.path} is a link to nothing")
            if entry.is_dir():
                visit(entry.path, above | {this})
    visit(game, frozenset())
    return found


def prepare(args):
    port = read_trust(args.trust, args.source)
    game, copy = args.game.resolve(), args.copy.resolve()
    helper_path(game)
    if os.path.lexists(copy):
        fail(f"{copy} exists; a trial always starts from a new copy")
    # Compared by identity: names can differ in case and still be the same folder.
    inside = folders(game)
    if any(identity(p) in inside for p in copy.parents if p.exists()):
        fail("the copy cannot lie inside the game or a folder that it links to")
    # The helper carries the trust file it was built with, so a mix-up is found here, not in the game.
    if args.trust.read_bytes() not in args.helper.read_bytes():
        fail(f"{args.helper} was not built with {args.trust}")

    def skip(folder, names):
        path = Path(folder)
        if path.parent != game or path.name.lower() != "modern-ui":
            return []
        return [n for n in names if n.lower() in LEFT_OUT]
    try:
        # Links are followed, so that nothing in the copy can lead back to the real game.
        shutil.copytree(game, copy, ignore=skip)
        target = helper_path(copy)
        shutil.copyfile(args.helper, target)
        target.chmod(0o755)
        note = {"source": args.source, "port": port, "helper": digest(target)}
        (copy / NOTE).write_text(json.dumps(note) + "\n")
    except BaseException:
        shutil.rmtree(copy, ignore_errors=True)  # new above, and ours alone
        raise
    print(f"Trial copy that downloads from {args.source}: {copy}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def answers(port):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        return True
    except OSError:
        return False


def environment(game):
    """Nothing from outside may choose a source or lead to the player's own HD textures."""
    env = {k: v for k, v in os.environ.items() if k != "ARCANUM_HD_MEDIA_SOURCE" and not k.startswith("ARC_HD_")}
    store = game / "modern-ui/hd-store"
    if store.is_dir():
        env.update(ARC_HD_STORE=str(store), ARC_HD_STATIC="1", ARC_HD_ACTOR="1")
    return env


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def play(args):
    game = args.copy.resolve()
    if not (game / NOTE).is_file():
        fail(f"{game} is not a trial copy; run prepare first")
    note = json.loads((game / NOTE).read_text())
    if digest(helper_path(game)) != note["helper"]:
        fail("the download helper in this copy was replaced; prepare a new copy")
    # Straight to the game: the launcher would return at once and could install a public release.
    command = [c for c in args.command if c != "--"] or [str(game / GAME), "--renaissance-launcher"]
    for name in SIGNALS[1:]:
        signal.signal(getattr(signal, name), lambda number, frame: sys.exit(128 + number))
    tunnel = running = None
    try:
        if note["source"] == "lab" and args.host:
            port = note["port"]
            if answers(port):
                fail(f"port {port} is already in use here; close that program or tunnel first")
            tunnel = subprocess.Popen(
                ["ssh", "-N", "-S", "none", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                 "-L", f"127.0.0.1:{port}:127.0.0.1:{port}", args.host], stdin=subprocess.DEVNULL)
            end = time.monotonic() + 15
            while not answers(port) and tunnel.poll() is None and time.monotonic() < end:
                time.sleep(0.1)
            if tunnel.poll() is not None or not answers(port):
                fail(f"no connection to {args.host}")
        print(f"Downloads come from {note['source']}", flush=True)
        try:
            running = subprocess.Popen(command, cwd=game, env=environment(game))
        except OSError as error:
            fail(f"cannot start {command[0]}: {error.strerror}")
        return running.wait()
    finally:
        # A second signal must not interrupt this and leave the game or the tunnel behind.
        for name in SIGNALS:
            signal.signal(getattr(signal, name), signal.SIG_IGN)
        stop(running)
        stop(tunnel)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="name", required=True)
    for run in (build, prepare):
        sub = commands.add_parser(run.__name__)
        sub.set_defaults(run=run)
        sub.add_argument("--from", dest="source", choices=("lab", "r2"), required=True)
        sub.add_argument("--trust", type=Path, required=True)
        if run is build:
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--helper", type=Path, required=True)
            sub.add_argument("--game", type=Path, required=True, help="an unpacked game; only read")
            sub.add_argument("--copy", type=Path, required=True, help="the new folder")
    sub = commands.add_parser("play")
    sub.set_defaults(run=play)
    sub.add_argument("--copy", type=Path, required=True)
    sub.add_argument("--host", help="SSH name of Lab-01; leave out on Lab-01 itself")
    sub.add_argument("command", nargs=argparse.REMAINDER, help="after --, kept in the foreground; default: the game itself")
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
