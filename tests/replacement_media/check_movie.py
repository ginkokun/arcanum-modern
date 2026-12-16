"""Programmatically generate tiny, constant-plane Bink 1 fixtures, no game data."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


probe = Path(sys.argv[1]).resolve()
frames = 120
start = 48 + 4 * frames


def bink(width=16, height=16, packet_size=16):
    packets = []
    for frame in range(frames):
        # BIKk: three 32-bit aligned filled YUV420 planes and no audio.
        planes = struct.pack("<4I", 0, 1 | ((40 + frame % 160) << 1), 257, 257)
        packets.append(planes + bytes(packet_size - len(planes)))
    length = start + frames * packet_size
    header = struct.pack("<4s11I", b"BIKk", length - 8, frames, packet_size, frames,
                         width, height, 30, 1, 0, 0, 0)
    indexes = struct.pack(f"<{frames}I", *((start + i * packet_size) | 1 for i in range(frames)))
    assert len(header) + len(indexes) == start
    return header + indexes + b"".join(packets)


def run(case, data, mode=None, off=False):
    with tempfile.TemporaryDirectory(prefix="arcanum-movie-") as directory:
        root = Path(directory)
        movies = root / "modern-ui" / "hd-movies"
        movies.mkdir(parents=True)
        if off:
            (movies.parent / "media.ini").write_bytes(b"ReplacementMedia=off\n")
        target = movies / "Logo.bik"
        target.write_bytes(data)
        if case == "stock":
            (root / "synthetic-archive-start").write_bytes(data)
        if case == "replace_path":
            (root / "synthetic-second.bik").write_bytes(b"not the verified input")
        receipt = json.loads(subprocess.check_output([probe, mode or case], cwd=root))
        assert (target.stat().st_size != len(data)) == (case in ("late_cut", "replace_path"))
        print(json.dumps({"case": case, **receipt}))
        return receipt


def fails_early(case, data, reason, mode=None, opens=1):
    r = run(case, data, mode)
    assert r["replacement_opens"] == opens and r["original_starts"] == 1, r
    assert r["replacement_frames"] == r["fades"] == 0, r
    assert r["refusals"] == 1 and r["reason"] in reason.split("|"), r


valid = bink()
fails_early("cut_after_60", valid[:start + 60 * 16], "truncated")
fails_early("cut_index", valid[:start - 41], "open_or_format|index")
fails_early("empty", b"", "empty", opens=0)
fails_early("non_bink", b"x" * 64, "open_or_format|format")
fails_early("dimensions", bink(width=3841, height=16), "dimensions")
fails_early("renderer_cap", valid, "dimensions")
fails_early("first_frame_control", valid, "first_frame")
for case, data in (("valid", valid), ("trailing", valid + b"trailing metadata")):
    r = run(case, data)
    assert r["replacement_frames"] == frames and not r["original_starts"] and not r["refusals"], r
    assert r["replacement_opens"] == 1, r
r = run("late_cut", bink(packet_size=32768))
assert r["late_cut"] and 0 < r["replacement_frames"] < frames and r["replacement_opens"] == 1, r
assert r["original_starts"] == r["refusals"] == 1 and r["reason"] == "truncated", r
damaged = bytearray(valid)
damaged[start + 60 * 16:start + 61 * 16] = b"\xff" * 16
r = run("same_length_damage", damaged)
assert r["replacement_opens"] == 1 and (
    (r["replacement_frames"] == frames and not r["original_starts"] and not r["refusals"])
    or (r["original_starts"] == r["refusals"] == 1)
), r
r = run("skip", valid)
assert r["skip"] and 0 < r["replacement_frames"] < frames and not r["original_starts"] and not r["refusals"], r
fails_early("timeout", valid, "timeout")
fails_early("timeout_read", valid, "timeout")
r = run("switch_off", valid, off=True)
assert r["replacement_opens"] == r["replacement_frames"] == r["refusals"] == r["fades"] == 0, r
assert r["original_starts"] == 1, r

for failure, reason in (("read_error", "read"), ("packet_flag", "corrupt_packet")):
    r = run(failure, valid)
    assert r["replacement_frames"] == r["replacement_opens"] == r["original_starts"] == r["refusals"] == 1, r
    assert r["reason"] == reason, r

r = run("stock", valid, off=True)
assert r["replacement_opens"] == r["replacement_frames"] == r["refusals"] == 0, r
assert r["original_starts"] == r["stock_opens"] == 1 and r["original_frames"] == frames, r

r = run("replace_path", valid)
assert r["replacement_opens"] == 1 and r["replacement_frames"] == frames, r
assert r["original_starts"] == r["refusals"] == 0, r
