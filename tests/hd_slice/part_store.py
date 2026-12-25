"""Synthetic sets of parts, and the two probes that read them. Used by the drivers of sets."""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import zlib

reader, painter = (str(Path(p).resolve()) for p in sys.argv[1:3])
W, H = 3, 4


def art(n, count=1):
    header = [1, 12, 8, 1, 1, 0, 0, count if count > 1 else -1, count] + [0] * 8 + [W * H] * 8 + [0] * 8
    colours = struct.pack("<I", 0x884422 + n) * 256 + struct.pack("<I", 0x226688 + n) * 256
    return struct.pack("<33i", *header) + colours + struct.pack("<7i", W, H, W * H, -1, 1, -2, 1) * count + bytes([2]) * (W * H * count)


def png(n, palette, frame):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes((n, palette * 100 + frame, y, 255)) * (2 * W) for y in range(2 * H))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 2 * W, 2 * H, 8, 6, 0, 0, 0))
            + chunk(b"sRGB", b"\0") + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def resource(folder, n, palettes=(0, 1), source=None, count=1):
    frames = []
    for palette in palettes:
        for frame in range(count):
            name, data = f"images/{n}_{palette}_{frame}.png", png(n, palette, frame)
            folder.joinpath("images").mkdir(parents=True, exist_ok=True)
            folder.joinpath(name).write_bytes(data)
            frames.append(dict(rotation=0, frame=frame, palette=palette, logical_size=[W, H], anchor=[-1, 1], offset=[-2, 1],
                               image=name, image_sha256=sha256(data).hexdigest()))
    return dict(art_path=f"art/part{n}.art", source_sha256=sha256(source or art(n, count)).hexdigest(), scale=2, rotations=1,
                frames_per_rotation=count, fps=12, action_frame=count if count > 1 else -1, frames=frames)


def manifest(resources):
    return json.dumps(dict(schema_version=1, pack_id="z", pack_version="0.0.1", pixel_format="rgba8-srgb-straight",
                           resources=resources)).encode()


def publish(root, parts):
    """Writes the index of (Part ID, size of its manifest, its rows) and returns its version."""
    index = json.dumps(dict(
        schema=1, engine=dict(min=1, below=2),
        parts=[dict(id=i, starter=True, manifest_bytes=size) for i, size, _ in sorted(parts, key=lambda p: p[0])],
        arts=sorted((dict(path=r["art_path"], part=i, source_sha256=r["source_sha256"]) for i, _, rows in parts for r in rows),
                    key=lambda r: r["path"]))).encode()
    version = sha256(index).hexdigest()
    root.joinpath(version).mkdir()
    root.joinpath(version, "set.json").write_bytes(index)
    return version


def activate(root, *versions):
    root.joinpath("active").write_text(json.dumps(versions))


class Store:
    """Each part is a list of ART numbers. Keeps the manifests as Python objects."""

    def __init__(self, root, parts, change=lambda number, rows: rows, declare=lambda rows: rows, pad=lambda number: 0, more=0, **options):
        self.root, self.docs = root, {}
        made = []
        for number, arts in enumerate(parts):
            folder = root / "making"
            rows = change(number, [resource(folder, n, **options) for n in arts])
            text = manifest(rows)
            text += b" " * max(0, pad(number) - len(text))
            folder.joinpath("manifest.json").write_bytes(text)
            name = sha256(text).hexdigest()
            root.joinpath("parts").mkdir(exist_ok=True)
            folder.rename(root / "parts" / name)
            self.docs[name] = rows
            made.append((name, len(text) + more, declare(rows)))
        self.ids = sorted(self.docs)
        self.version = publish(root, made)
        activate(root, self.version)

    def of(self, n):
        """The part of an ART: its number in the index and its folder."""
        name = next(i for i, rows in self.docs.items() if any(r["art_path"] == f"art/part{n}.art" for r in rows))
        return self.ids.index(name), self.root / "parts" / name


class Run:
    def __init__(self, *command, **more):
        self.p = subprocess.Popen([str(c) for c in command], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, **more)

    def __call__(self, *command):
        self.p.stdin.write(" ".join(map(str, command)) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline().rstrip("\n")
        assert line, (command, self.p.communicate())
        return line

    def end(self):
        out, err = self.p.communicate()
        assert (self.p.returncode, out) == (0, ""), (self.p.returncode, out, err)
        return [line for line in err.splitlines() if line.startswith("HD:")]


class Table(Run):
    """Answers of the table probe: result, open tables, their bytes, leases, calls to the system."""

    def __init__(self, store, *budget):
        super().__init__(reader, "--parts", store.root, *budget)

    def __call__(self, *command):
        head, tail = super().__call__(*command).split(" | ")
        words = tail.split()
        return (head, *map(int, words[1::2]))


class Paint(Run):
    """Answers of the drawing probe: picture, failure flag, open parts, leases, hashes."""

    def __init__(self, work, store="", v1=""):
        super().__init__(painter, "parts", store and store.root, v1, cwd=work,
                         env=dict(os.environ, ARC_HD_STATIC="1", ARC_HD_ACTOR="1"))

    def __call__(self, *command):
        words = super().__call__(*command).split()
        at = words.index("failed")
        failed, opened, leases, hashes = map(int, words[at + 1::2])
        # No lease outlives a call, except the one a test holds itself.
        assert leases == self.held, words
        return " ".join(words[:at]), failed, opened, hashes

    held = 0


class Live(Run):
    """Answers of the video probe: what was shown, then the counters of the store by name."""

    def __init__(self, work, store):
        super().__init__(painter, "live", cwd=work,
                         env=dict(os.environ, ARC_HD_STORE=str(store), ARC_HD_STATIC="1", ARC_HD_ACTOR="1", ARC_HD_AMBIENT="0",
                                  ARC_BENCH="0", SDL_VIDEO_DRIVER="dummy", SDL_RENDER_DRIVER="software"))

    def __call__(self, *command):
        shown, tail = super().__call__(*command).split(" | ")
        kind, *words = tail.split()
        self.now = dict(zip(words[::2], map(int, words[1::2])), kind=kind)
        # No lease is open when a frame ends, and nothing here may stop HD for the whole world.
        assert not self.now["leases"] and not self.now["failed"], (command, tail)
        return shown


def quarantined(store, number, marker=False):
    return f"HD: part {store.ids[number]} quarantined until restart ({'marker left' if marker else 'no marker'})"


HEADER, ART, FRAME = 40, 24, 60  # 64-bit sizes; every table is charged exactly


def size_of(rows):
    frames = [f for r in rows for f in r["frames"]]
    return HEADER + ART * len(rows) + FRAME * len(frames) + sum(len(f["image"]) + 1 for f in frames)
