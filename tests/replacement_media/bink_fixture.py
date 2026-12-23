"""Tiny constant-plane Bink 1 files made from nothing, no game data."""

import struct

frames = 120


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
