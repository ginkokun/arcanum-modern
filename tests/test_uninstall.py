#!/usr/bin/env python3
"""Removes a real package with its own launcher and HD helper from a made-up
game folder: python3 tests/test_uninstall.py dist/ArcanumModern-linux-x64.zip
"""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

LAUNCHER = "renaissance-launcher"
HELPER = "ArcanumModern/hd/hd-media-helper"
PLAYER = {
    "arcanum1.dat": b"synthetic original",
    "Arcanum.exe": b"synthetic original program",
    "modules/Arcanum/Save/Slot0001.gsi": b"synthetic save",
    "modern-ui/settings.ini": b"synthetic settings",
    "modern-ui/local-maps/map.png": b"synthetic map",
    "modern-ui/hd-movies/800/mine.bik": b"a movie of the player",
    "ArcanumModern/launcher.log": b"synthetic log",
}
MOVIE = b"BIKi" + b"synthetic movie" * 100_000


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def unpack(package, folder):
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            path = Path(archive.extract(info, folder))
            if info.external_attr >> 16 & 0o111:
                path.chmod(0o755)


def main(package):
    with tempfile.TemporaryDirectory(prefix="uninstall-") as raw:
        work = Path(raw)
        env = {**os.environ, "XDG_CACHE_HOME": str(work / "cache"), "HOME": str(work / "home")}
        movies = work / "movies"
        (movies / "800").mkdir(parents=True)
        (movies / "800/Intro.bik").write_bytes(MOVIE)
        (movies / "manifest.json").write_text(json.dumps({"format": 1, "files": [{
            "preset": "800", "name": "Intro.bik", "bytes": len(MOVIE),
            "sha256": hashlib.sha256(MOVIE).hexdigest()}]}))
        outside = work / "unpacked"
        unpack(package, outside)

        def launch(folder, *args):
            return subprocess.run([str(folder / LAUNCHER), "--uninstall", *map(str, args)],
                                  env=env, capture_output=True, text=True, timeout=60)

        def hd(game):
            return {name for name, data in files(game).items() if data == MOVIE}

        def only_the_players(game):
            """The HD helper keeps its small notes."""
            left = {name: data for name, data in files(game).items()
                    if not name.startswith("modern-ui/hd-media/") and data != MOVIE}
            assert left == PLAYER, sorted(left.keys() ^ PLAYER.keys())

        def game(name):
            folder = work / name
            unpack(package, folder)
            for file, data in PLAYER.items():
                (folder / file).parent.mkdir(parents=True, exist_ok=True)
                (folder / file).write_bytes(data)
            subprocess.run([str(folder / HELPER), "install", "--game", str(folder), "--source", str(movies),
                            "--preset", "800"], env=env, check=True, capture_output=True, timeout=60)
            assert hd(folder) == {"modern-ui/hd-movies/800/Intro.bik"}
            return folder

        # Without a choice the sizes are shown and nothing changes.
        first = game("game \u041c\u043e\u044f")
        before = files(first)
        shown = launch(first, first)
        assert shown.returncode == 0, shown.stderr
        assert "Nothing was removed." in shown.stdout and "HD textures and movies: 1.5 MB" in shown.stdout, shown.stdout
        assert files(first) == before
        assert launch(first, first, "--all").returncode == 1 and files(first) == before

        # The program goes, with the launcher that removes it. HD stays.
        done = launch(first, first, "--keep-hd")
        assert done.returncode == 0 and "Removed." in done.stdout, done.stderr
        assert hd(first)
        only_the_players(first)
        # Later the HD files go, too, by an unpacked package.
        done = launch(outside, first, "--remove-hd")
        assert done.returncode == 0 and not hd(first), done.stderr
        only_the_players(first)
        assert launch(outside, first).returncode == 1

        # A changed file stays and is named; the freed space is the announced one.
        second = game("second")
        (second / "modern-ui/Book.ttf").write_bytes(b"changed by the player")
        shown = launch(second, second)
        announced = re.search(r"--remove-hd +frees (.*)", shown.stdout).group(1)
        done = launch(second, second, "--remove-hd")
        assert done.returncode == 0 and not hd(second), done.stderr
        assert f"Freed {announced}." in done.stdout, (announced, done.stdout)
        assert "kept modern-ui/Book.ttf: it was changed" in done.stderr, done.stderr
        assert (second / "modern-ui/Book.ttf").read_bytes() == b"changed by the player"
        (second / "modern-ui/Book.ttf").unlink()
        only_the_players(second)
    print("PASS: the package removes itself, with HD or without; the player's files stay")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
