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


def bink(width=16, height=16, packet_size=16, lead_audio=None, audio_rate=8000, every_frame=False, audio_from=0,
         count=frames, gap_start=0, gap_count=0):
    packets = []
    audio_header = b"" if lead_audio is None else struct.pack("<IHHI", 1920, audio_rate, 0, 0)
    first_offset = 48 + 4 * count + len(audio_header)
    offsets = []
    length = first_offset
    for frame in range(count):
        # BIKk: three 32-bit aligned filled YUV420 planes.
        planes = struct.pack("<4I", 0, 1 | ((40 + frame % 160) << 1), 257, 257)
        has_audio = frame >= audio_from and not gap_start <= frame < gap_start + gap_count
        audio = lead_audio if (has_audio if every_frame else not frame) else b""
        audio_prefix = b"" if lead_audio is None else struct.pack("<I", len(audio)) + audio
        packet = audio_prefix + planes + bytes(packet_size - len(planes))
        offsets.append(length | 1)
        packets.append(packet)
        length += len(packet)
    header = struct.pack("<4s11I", b"BIKk", length - 8, count, max(map(len, packets)), count,
                         width, height, 30, 1, 0, int(lead_audio is not None), 0)
    indexes = struct.pack(f"<{count}I", *offsets)
    assert len(header) + len(audio_header) + len(indexes) == first_offset
    return header + audio_header + indexes + b"".join(packets)


def run(case, data, mode=None, off=False):
    with tempfile.TemporaryDirectory(prefix="arcanum-movie-") as directory:
        root = Path(directory)
        movies = root / "modern-ui" / "hd-movies"
        movies.mkdir(parents=True)
        if off:
            (movies.parent / "media.ini").write_bytes(b"ReplacementMedia=off\n")
        target = movies / "Logo.bik"
        if data is not None:
            target.write_bytes(data)
        if case == "large_trailing":
            with target.open("ab") as handle:
                handle.truncate(513 * 1024 * 1024)
        if case == "stock" or case.endswith("_stock"):
            (root / "synthetic-archive-start").write_bytes(data)
        if case == "replace_path":
            (root / "synthetic-second.bik").write_bytes(b"not the verified input")
        receipt = json.loads(subprocess.check_output([probe, mode or case], cwd=root, timeout=8))
        if data is not None:
            assert (target.stat().st_size != len(data)) == (
                case in ("late_cut", "replace_path", "large_trailing", "sync_late_cut_audio_replacement"))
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
fails_early("upload_failure", valid, "first_frame")
for case, data in (("valid", valid), ("trailing", valid + b"trailing metadata"), ("large_trailing", valid)):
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
for case in ("blocked_stat", "blocked_open", "blocked_read", "late_ready", "late_observation"):
    r = run(case, valid)
    assert r["timeouts"] == r["first_uploads"] == 1 and r["busy_fallbacks"] == 12, r
    assert r["original_starts"] == r["refusals"] == 13 and r["replacement_frames"] == frames, r
    assert 2_000_000 <= r["timeout_us"] < 2_750_000 and r["path_checks"] == 2, r
    assert r["callback_cancelled"] == (case in ("blocked_open", "blocked_read")), r
    assert not r["resync_logs"], r

r = run("blocked_shutdown", valid)
assert r["timeouts"] == 1 and r["busy_fallbacks"] == 12 and r["original_starts"] == 13, r
assert r["path_checks"] == 1 and r["replacement_opens"] == r["replacement_frames"] == r["fades"] == 0, r

# 512-sample Bink RDFT block at mono 8 kHz, all-zero transform coefficients.
# Include precisely one block in the selected lead-in and no later packets.
r = run("audio_first", bink(lead_audio=struct.pack("<I", 1920) + bytes(68)))
assert r["first_audio_blocks"] == r["first_uploads"] == r["replacement_opens"] == r["audio_resumes"] == r["lead_audio_reads"] == 1, r
assert r["replacement_frames"] == frames and not r["original_starts"], r
fails_early("audio_first_bad", bink(lead_audio=struct.pack("<I", 1920)), "first_audio")

r = run("no_file", None)
assert r["path_checks"] == r["original_starts"] == 1, r
assert r["replacement_opens"] == r["replacement_frames"] == r["refusals"] == r["fades"] == 0, r
r = run("switch_off", valid, off=True)
assert r["replacement_opens"] == r["replacement_frames"] == r["refusals"] == r["fades"] == 0, r
assert r["original_starts"] == 1 and r["path_checks"] == 0, r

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

# MRV-849: one 480-sample block per 1/30 s frame (mono 14.4 kHz), audio device
# modelled on the probe clock. A 2 s main-thread stall exceeds the queued audio.
frame_ms = 1000 / 30
synced = bink(lead_audio=struct.pack("<I", 1920) + bytes(72), audio_rate=14400, every_frame=True)
for path in ("replacement", "stock"):
    for kind in ("steady", "pause", "stall"):
        r = run(f"sync_{kind}_{path}", synced, off=path == "stock")
        assert r["replacement_frames" if path == "replacement" else "original_frames"] == frames, r
        assert not r["refusals"] and abs(r["audio_put_ms"] - frames * frame_ms) < 0.01, r
        assert r["skew_before_max_ms"] <= frame_ms and r["audio_truncated_ms"] <= frame_ms, r
        assert r["resync_logs"] == (kind == "stall"), r
        assert r["audio_from_frame"] == 0 and r["lead_audio_reads"] == (path == "replacement"), r
        if kind != "steady":
            assert r["skew_after_1s_samples"] > 0 and r["skew_after_1s_max_ms"] <= frame_ms, r

# Audio whose first block arrives after the first picture belongs to that
# picture's media time (Bink audio PTS skips frames without audio), also when
# a 2 s stall happens right before or before the first audio block.
for audio_from, kind in ((10, "late"), (15, "stall_late"), (20, "stall_late")):
    late = bink(lead_audio=struct.pack("<I", 1920) + bytes(72), audio_rate=14400, every_frame=True,
                audio_from=audio_from)
    for path in ("replacement", "stock"):
        r = run(f"sync_{kind}_{path}", late, off=path == "stock")
        assert r["replacement_frames" if path == "replacement" else "original_frames"] == frames, r
        assert r["audio_from_frame"] == audio_from and r["lead_audio_reads"] == 0, r
        assert abs(r["audio_put_ms"] - (frames - audio_from) * frame_ms) < 0.01, r
        assert not r["refusals"] and r["audio_truncated_ms"] <= frame_ms, r
        # Late audio without a stall may start up to one frame early, as on base.
        assert r["skew_before_max_ms"] <= frame_ms + 0.01 and r["skew_resume_window_max_ms"] <= frame_ms, r
        assert r["resync_logs"] == (kind == "stall_late"), r
        if kind == "stall_late":
            assert r["skew_after_1s_samples"] > 0 and r["skew_after_1s_max_ms"] <= frame_ms, r

# Long uninterrupted clips: no false resync, skew and tail within one frame.
long_clip = bink(lead_audio=struct.pack("<I", 1920) + bytes(72), audio_rate=14400, every_frame=True,
                 count=60 * 30)
for path in ("replacement", "stock"):
    r = run(f"sync_steady_{path}", long_clip, off=path == "stock")
    assert r["replacement_frames" if path == "replacement" else "original_frames"] == 60 * 30, r
    assert not r["refusals"] and not r["resync_logs"] and abs(r["audio_put_ms"] - 60000) < 0.01, r
    assert r["skew_before_max_ms"] <= frame_ms and r["audio_truncated_ms"] <= frame_ms, r

# The core follows picture lateness, not absent audio packets.
gapped = bink(lead_audio=struct.pack("<I", 1920) + bytes(72), audio_rate=14400, every_frame=True,
              gap_start=45, gap_count=12)
for path in ("replacement", "stock"):
    off = path == "stock"
    shown = "original_frames" if off else "replacement_frames"
    gap = run(f"sync_gap_steady_{path}", gapped, off=off)
    assert gap[shown] == frames and not gap["resync_logs"] and not gap["refusals"], gap
    assert abs(gap["elapsed_ms"] - frames * frame_ms) <= frame_ms, gap
    stalled = run(f"sync_gap_stall_{path}", gapped, off=off)
    assert stalled[shown] == frames and stalled["resync_logs"] == 1 and not stalled["refusals"], stalled
    assert stalled["skew_after_1s_samples"] and stalled["skew_after_1s_max_ms"] <= frame_ms, stalled

    tail = run(f"sync_tail_normal_{path}", synced, off=off)
    assert tail[shown] == frames and tail["flushes"] == 1 and not tail["tail_reason"], tail
    assert 0 < tail["drain_ms"] <= 250 and not tail["audio_truncated_ms"], tail
    assert tail["counted_movie"] == frames and tail["counted_final"] == 1, tail
    for event in ("skip", "quit"):
        r = run(f"sync_{event}_during_drain_{path}", synced, off=off)
        assert r[shown] == frames and r["flushes"] == 1 and 10 <= r["drain_ms"] <= 16, r
        assert r["quit_posts"] == (event == "quit") and not r["refusals"], r
        assert r["original_starts"] == off, r

    counted = run(f"sync_count_final_{path}", synced, off=off)
    assert counted[shown] == counted["counted_movie"] == frames and counted["counted_final"] == 1, counted

stuck = run("sync_tail_stuck_stock", synced, off=True)
assert stuck["flushes"] == 1 and 250 <= stuck["drain_ms"] <= 254, stuck
assert stuck["tail_reason"] == "drain timed out", stuck
dead = run("sync_tail_unbound_stock", synced, off=True)
assert not dead["flushes"] and dead["tail_reason"] == "inactive device", dead
skipped = run("sync_playback_skip_replacement", synced)
assert skipped["skip"] and 0 < skipped["replacement_frames"] < frames and not skipped["flushes"], skipped
assert not skipped["original_starts"] and not skipped["refusals"], skipped
cut_audio = bink(packet_size=32768, lead_audio=struct.pack("<I", 1920) + bytes(72),
                 audio_rate=14400, every_frame=True)
cut = run("sync_late_cut_audio_replacement", cut_audio)
assert cut["late_cut"] and 0 < cut["replacement_frames"] < frames and not cut["flushes"], cut
assert cut["original_starts"] == cut["refusals"] == 1 and cut["reason"] == "truncated", cut
