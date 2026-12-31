"""Run the slide and world map probe in a private, disposable synthetic fixture."""

from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


def png(width, height, color):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    rows = b"".join(b"\0" + b"".join(color(x, y) for x in range(width)) for y in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(
        b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


probe = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="arcanum-stills-") as directory:
    fixture = Path(directory)
    for folder in ("hd-slides", "hd-worldmap", "hd-portraits"):
        (fixture / "modern-ui" / folder).mkdir(parents=True)
    (fixture / "modern-ui/hd-portraits/face.png").write_bytes(b"synthetic")
    (fixture / "slide.png").write_bytes(png(16, 12, lambda x, y: b"\x11\x22\x33"))
    # Obsolete 8 x 8 replacement intentionally differs from the game map; must be ignored.
    (fixture / "map.png").write_bytes(png(8, 8, lambda x, y: b"\xff\0\0" if x // 2 == 2 and y // 2 == 1 else b"\0\0\xff"))
    (fixture / "wide.png").write_bytes(png(4097, 1, lambda x, y: b"\0\0\0"))
    # Tiny encoded header declaring a huge image. The native probe checks the
    # decoder is never entered, so this cannot allocate from the header.
    giant = bytearray(png(16, 12, lambda x, y: b"\0\0\0"))
    giant[16:24] = struct.pack(">II", 30000, 22500)
    giant[29:33] = struct.pack(">I", zlib.crc32(giant[12:29]))
    (fixture / "giant.png").write_bytes(giant)
    (fixture / "broken.png").write_bytes(b"broken")
    print(subprocess.check_output([probe], cwd=fixture, text=True), end="")
    saved = (fixture / "modern-ui/visual.ini").read_bytes()
    assert saved == b"VisualPreferences=1\nImprovedGraphics=on\n", saved
