"""Why a store read failed: shortage or damage. Synthetic v1 root and PNG only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

probe = str(Path(sys.argv[1]).resolve())
LOGICAL, W, H = [3, 2], 6, 4
PIXELS = bytes((7 * i + i // 5) % 256 for i in range(W * H * 4))


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(w=W, h=H, depth=8, colour=6, extra=(chunk(b"sRGB", b"\0"),), pixels=PIXELS):
    rows = b"".join(b"\0" + pixels[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, colour, 0, 0, 0))
            + b"".join(extra) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


good = png()
# Many rows and a long path: the JSON arrays, its hash tables and its tokens all grow.
row = lambda path, digest: dict(
    art_path=path, source_sha256="a" * 64, scale=2, rotations=1, frames_per_rotation=1, fps=12, action_frame=-1,
    frames=[dict(rotation=0, frame=0, palette=0, logical_size=LOGICAL, anchor=[0, 0], offset=[0, 0],
                 image="images/a/unit.png", image_sha256=digest)])


def manifest(digest=sha256(good).hexdigest()):
    return json.dumps(dict(schema_version=1, pack_id="z", pack_version="0.0.1", pixel_format="rgba8-srgb-straight",
                           resources=[row(f"art/{'n' * 40}/{n:02}.art", digest) for n in range(20)])).encode()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp, "root")
    image = root / "images/a/unit.png"
    image.parent.mkdir(parents=True)
    document = root / "manifest.json"

    def write(picture=good, text=None):
        image.write_bytes(picture)
        document.write_bytes(text or manifest(sha256(picture).hexdigest()))

    def run(mode, *more):
        p = subprocess.run([probe, mode, root, *map(str, more)], text=True, capture_output=True)
        assert p.returncode == 0 and not p.stderr, (mode, p)
        return p.stdout

    def damaged(mode, why):
        got = run(mode).split("\n")[0]
        assert got == "damage", (mode, why, got)

    write()
    assert run("--manifest") == "ok\n"
    assert run("--image") == f"ok\n{PIXELS.hex()}\n"

    # Bytes that were read whole and are wrong.
    text = manifest()
    for bad in (b"{", text[:-1], text + b"x", b"[]", text.replace(b'"scale": 2', b'"scale": 3', 1),
                text.replace(b'"schema_version": 1', b'"schema_version": 1\0'),  # the library alone skips this NUL
                text.replace(b'"pack_id"', b'"pack_id": "y", "pack_id"'), text.replace(b"/01.art", b"/00.art")):
        assert bad != text
        write(text=bad)
        damaged("--manifest", bad[:60])
    write()
    for flaw, picture in {
            "cut": good[:-20], "tail": good + b"\0", "CRC": good[:-1] + bytes([good[-1] ^ 1]),
            "no sRGB": png(extra=()), "size": png(w=H, h=W), "not a PNG": b"x" * 200, "one byte": b"x",
            "pixels": good[:60] + bytes([good[60] ^ 255]) + good[61:]}.items():
        assert picture != good
        write(picture)
        damaged("--image", flaw)
    write()
    image.write_bytes(png(pixels=PIXELS[::-1]))  # a sound image, but not the declared one
    damaged("--image", "hash")
    write()
    # A store that is not as the installer left it.
    image.write_bytes(b"")
    damaged("--image", "empty")
    image.unlink()
    damaged("--image", "absent")
    image.symlink_to(document)
    damaged("--image", "link")
    image.unlink()
    image.mkdir()
    damaged("--image", "folder")
    assert run("--open", "images/a/unit.png") == "damage damage\n"  # refused by the open, before any read
    image.rmdir()
    os.mkfifo(image)
    assert run("--open", "images/a/unit.png") == "damage damage\n"
    image.unlink()
    write()
    twin = image.with_name("Unit.png")
    twin.write_bytes(good)
    if len(list(image.parent.iterdir())) == 2:
        damaged("--image", "twin")
        twin.unlink()
    document.rename(root / "kept")
    damaged("--manifest", "absent")
    (root / "kept").rename(document)

    # A path no installer writes is not a shortage. The limit is 512 bytes.
    assert run("--open") == run("--open", "images/A.png") == "damage damage\n"
    assert run("--open", "manifest.json") == "ok damage\n"
    longest = "images/" + "d" * 250 + "/" + "e" * 250 + ".png"
    for path, wanted in ((longest, "ok ok\n"), (longest.replace("/d", "/dd"), "damage damage\n")):
        assert len(path) == 512 + (path != longest)
        root.joinpath(path).parent.mkdir()
        root.joinpath(path).write_bytes(b"x")
        assert run("--open", path) == wanted, len(path)

    # A folder may hold 65536 names, "." and ".." included.
    many = root / "many"
    many.mkdir()
    for n in range(65536 - 2):
        many.joinpath(f"{n}").touch()
    assert run("--open", "many/7") == "ok damage\n"
    many.joinpath("one more").touch()
    assert run("--open", "many/7") == "damage damage\n"

    # The active file: 256 bytes, spaces included, and not one more.
    slot = "c" * 64
    root.joinpath(slot).mkdir()
    root.joinpath(slot, "manifest.json").write_bytes(text)
    for size, wanted in ((256, "active\n"), (257, "none\n")):
        root.joinpath("active").write_text(json.dumps([slot]).ljust(size))
        assert run("--active") == wanted, size

    # The cap covers the file and libpng's memory together, and belongs to the
    # contract: never a shortage. A chunk libpng skips costs only its own bytes.
    enough = int(run("--staging", 200000))
    assert len(good) < enough < 200000, enough
    padded = png(extra=(chunk(b"sRGB", b"\0"), chunk(b"prVt", b"p" * 5000)))
    write(padded)
    cap = enough + len(padded) - len(good)
    assert run("--image", cap).startswith("ok\n")
    assert run("--image", cap - 1) == "damage\n\n"
    write()

    # Every failing call under every errno, and every failed allocation, alone and from there on.
    # Each run also checks blocks and descriptors.
    lines = [line.split(": ") for line in run("--faults").splitlines()]
    beneath = "openat openat2 fdopendir readdir fstat fdopen fread fgetc"
    assert [(a.split()[0], b) for a, b in lines] == [
        ("manifest", "open " + beneath), ("image", beneath), ("dropped", beneath)], lines
    counts = [tuple(map(int, a.split()[2::2])) for a, _ in lines]
    assert all(c >= 12 * 9 and a >= 10 for c, a in counts), counts

    # No guarded parse is possible: the store is not to blame.
    p = subprocess.run([probe, "--no-realloc", root], text=True, capture_output=True)
    assert (p.returncode, p.stdout, p.stderr) == (
        0, "shortage\n", "HD: unavailable until restart: the JSON allocator has no realloc\n"), p

print("PASS: store reads, " + ", ".join(f"{a.split()[0]} {c} failed calls and {n} failed allocations"
                                        for (a, _), (c, n) in zip(lines, counts)))
