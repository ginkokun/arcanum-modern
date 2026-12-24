"""Exercise the native movie player with an SDL virtual controller in an isolated runtime."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def placeholder_art():
    # TIG needs a cursor and a default font even with dummy video. One 2x2 frame suffices.
    header = [1, 10, 8, 1, 0, 0, 0, 0, 1] + [0] * 8 + [4] + [0] * 15
    palette = bytes(256 * 4)
    frame = struct.pack("<7I", 2, 2, 4, 0, 0, 0, 0)
    return struct.pack("<33I", *header) + palette + frame + bytes(4)


def main():
    player = Path(sys.argv[1]).resolve(strict=True)
    movie = Path(__file__).resolve().parents[1] / "resources/movies/train_leaving.bik"
    with tempfile.TemporaryDirectory(prefix="movie-gamepad-") as directory:
        root = Path(directory)
        art = root / "tig.dat/art"
        art.mkdir(parents=True)
        for name in ("mouse.art", "morph15font.art"):
            (art / name).write_bytes(placeholder_art())
        logs = root / "ArcanumModern"
        logs.mkdir()
        subprocess.run([player, movie], cwd=root, check=True, timeout=60)
        lines = (logs / "gamepad.log").read_text().splitlines()
        assert any("event=movie-pad-start context=1 action=1" in line for line in lines)
        assert any("event=movie-pad-start context=0 action=1" in line for line in lines)
        skips = [line.split("action=")[-1] for line in lines if "event=movie-skip " in line]
        south, east, start = "1", "2", "64"
        assert skips == [south, east, start] * 2 + [start], skips


if __name__ == "__main__":
    main()
