"""Run the replacement-media probe in a private, disposable synthetic fixture."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


root = Path(__file__).resolve().parents[2]
probe = Path(sys.argv[1]).resolve()


def png(width, height, red):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    rgba = bytes((red, 0, 0, 255))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(
        b"IDAT", zlib.compress((b"\x00" + rgba * width) * height)) + chunk(b"IEND", b"")


with tempfile.TemporaryDirectory(prefix="arcanum-media-") as directory:
    fixture = Path(directory)
    ui = fixture / "modern-ui"
    ui.mkdir()

    def bench():
        return json.loads(subprocess.check_output([sys.executable, "-B", root / "tools/bench/media_report.py", fixture]))

    assert bench() == {"replacement_files": {"icons": 0, "portraits": 0, "movies": 0,
                                              "movie_presets": {"800": 0, "1080": 0, "1440": 0}}}
    for folder in ("hd-icons", "hd-portraits", "hd-movies"):
        (ui / folder).mkdir()
    (ui / "settings.ini").write_bytes(b"TextScale=125\nButtonTextScale=75\nGameEncoding=utf-8\n")
    (ui / "graphics.ini").write_bytes(b"Intro=1\nLogos=1\n")
    original_settings = {p: p.read_bytes() for p in (ui / "settings.ini", ui / "graphics.ini")}

    (fixture / "ok-icon.png").write_bytes(png(1, 1, 0x42))
    (fixture / "ok-portrait.png").write_bytes(png(1, 1, 0x55))
    (fixture / "ok-movie.bik").write_bytes(b"Valid synthetic backend marker")
    for kind in ("icon.png", "portrait.png", "movie.bik"):
        (fixture / f"broken-{kind}").write_bytes(b"broken")
    (fixture / "large-icon.png").write_bytes(png(257, 1, 0x42))
    (fixture / "large-portrait.png").write_bytes(png(2049, 1, 0x55))
    # The routing stub stands in for a frame rejected by the renderer cap.
    # Bink dimensions and >512 MiB sparse trailing bytes are tested natively.
    (fixture / "large-movie.bik").write_bytes(b"Frame too large for the renderer")

    receipt = json.loads(subprocess.check_output([probe], cwd=fixture))
    assert receipt["no_files"] == receipt["off"] == receipt["off_again"] == "original"
    assert receipt["on"] == "replacement_where_available"
    assert receipt["broken"] == receipt["oversized"] == "original"
    assert receipt["master_off_rgba_identical"] is True
    assert not (ui / "media.ini").exists()
    assert (ui / "media-v2.ini").read_bytes() == (
        b"ReplacementPreferences=2\nCharacterPortraits=on\nItemIcons=off\nHDVideos=off\n"
    )
    assert (ui / "visual.ini").read_bytes() == b"VisualPreferences=1\nImprovedGraphics=on\n"
    assert all(p.read_bytes() == saved for p, saved in original_settings.items())
    print(json.dumps(receipt))

    # Restore a valid stand-in to prove the persisted setting still wins before
    # UI setup in a new process. No real decoder call or physical device.
    (ui / "hd-movies/Logo.bik").write_bytes(b"Valid synthetic backend marker")
    startup = json.loads(subprocess.check_output([probe, "startup-off"], cwd=fixture))
    assert startup == {"startup_movie": "original", "ui_initialized": False}
    print(json.dumps(startup))

    (ui / "media-v2.ini").write_bytes(b"ReplacementPreferences=2\nHDVideos=on\n")
    (ui / "visual.ini").write_bytes(b"VisualPreferences=1\nImprovedGraphics=off\n")
    startup_master_off = json.loads(subprocess.check_output([probe, "startup-master-off"], cwd=fixture))
    assert startup_master_off == {"startup_movie": "original", "master_off": True, "ui_initialized": False}
    print(json.dumps(startup_master_off))

    (ui / "hd-icons/not-a-file").mkdir()
    (ui / "hd-portraits/second.png").write_bytes(png(1, 1, 0x55))
    (ui / "hd-movies/1080").mkdir()
    (ui / "hd-movies/1080/Logo.bik").write_bytes(b"synthetic")
    assert bench() == {"replacement_files": {"icons": 1, "portraits": 2, "movies": 1,
                                              "movie_presets": {"800": 0, "1080": 1, "1440": 0}}}
    print(json.dumps(bench()))
