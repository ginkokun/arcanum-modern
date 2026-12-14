"""Link one unscaled 1:east readback to sealed route4 and bench streams."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

from compare import CaptureRejected, require, route_upload
from route_coverage import inventory, REASONS

ORIGIN = [244172, -3487068]
LOGICAL = "1720x720"
OUTPUT = (3440, 1440)
SYNC_MARGIN_NS = 500_000


BENCH_COLUMNS = (
    "ns loop_id present_id path success entry_ns ticks last_tick_ms world_rects world_area "
    "window_rects window_area attempt_bytes upload_bytes upload_errors width height pitch format "
    "world_clean world_locked world_drawn other_ns ui_ns services_ns sim_ns autosave_ns camera_ns "
    "iso_ns main_display_ns late_ns world_ns window_ns scroll_ns move_ns upload_ns final_ns present_ns"
).split()
BENCH_FIELDS = set("v valid drops failed_presents failed_uploads io_error build config flags "
                   "clock diagnostic sync_sdl sync_mono".split())
UNSIGNED = re.compile(r"[0-9]{1,20}")


def bench_header(stream):
    header = stream.readline(2048)
    require(header.startswith("# v=2 ") and header.endswith("\n"), "not a v2 trace")
    entries = [item.split("=", 1) for item in header[2:-1].split(" ")]
    fields = dict(entries)
    require(len(entries) == len(fields) and set(fields) == BENCH_FIELDS
            and all(fields.values()), "invalid or duplicate trace header fields")
    require(fields["diagnostic"] == "route4" and fields["config"] == LOGICAL
            and fields["clock"] == "SDL_GetTicksNS", "unexpected route4 trace")
    return fields


def read_frame_link(path):
    with path.open(encoding="ascii", newline="") as stream:
        line = stream.readline(256)
        require(line.endswith("\n") and not stream.read(1), "expected one complete frame link")
    schema, start, returned, width, height, digest = line[:-1].split(",")
    require(schema == "route4-frame-v2" and all(UNSIGNED.fullmatch(v) for v in (start, returned, width, height))
            and re.fullmatch(r"[a-f0-9]{64}", digest), "invalid frame link")
    start, returned = int(start), int(returned)
    require(0 < start < returned, "invalid readback time")
    require((int(width), int(height)) == OUTPUT, "unexpected unscaled output dimensions")
    return start, returned, digest


def frame(folder):
    start, returned, digest = read_frame_link(folder / "frame.link")
    with (folder / "frame.bmp").open("rb") as stream:
        header = stream.read(54)
        magic, length, _, pixel_offset = struct.unpack_from("<2sIII", header)
        info_size, width, height, planes, bits, compression = struct.unpack_from("<IiiHHI", header, 14)
        require(magic == b"BM" and length == os.fstat(stream.fileno()).st_size and (width, height) == OUTPUT
                and info_size >= 40 and planes == 1
                and (bits, compression) in ((24, 0), (32, 0), (32, 3)),
                "bad final image dimensions or format")
        stride = ((width * bits + 31) // 32) * 4
        require(pixel_offset >= 14 + info_size and pixel_offset + stride * height <= length <= 32 * 1024**2,
                "invalid final image length")
        actual = hashlib.sha256(header)
        for block in iter(lambda: stream.read(1 << 16), b""):
            actual.update(block)
    require(actual.hexdigest() == digest, "final image SHA-256 differs from frame link")
    return start, returned


def find_return(path, start, stamp):
    require(path.stat().st_size <= 64 * 1024**2, "trace exceeds recorder cap")
    with path.open(encoding="ascii", newline="") as stream:
        fields = bench_header(stream)
        require(fields["valid"] == "1" and all(UNSIGNED.fullmatch(fields[k]) and int(fields[k]) == 0
                for k in ("drops", "failed_presents", "failed_uploads", "io_error")), "invalid route4 bench trace")
        require(all(UNSIGNED.fullmatch(fields[k]) for k in ("sync_sdl", "sync_mono")), "invalid clock bridge")
        sync = int(fields["sync_sdl"]), int(fields["sync_mono"])
        require(min(sync) > 0, "missing clock bridge")
        require(stream.readline(2048) == ",".join(BENCH_COLUMNS) + "\n", "unexpected bench columns")
        matched = None
        returns = []
        previous = loop = serial = 0
        while (line := stream.readline(2048)) != "# end\n":
            require(line.endswith("\n"), "missing seal or torn bench row")
            values = line[:-1].split(",")
            require(len(values) == len(BENCH_COLUMNS) and
                    all(UNSIGNED.fullmatch(value) for value in values[:4]), "malformed bench row")
            ns, lid, pid, path_id = map(int, values[:4])
            require(0 < ns and previous <= ns, "reversed bench clock")
            previous = ns
            if ns == stamp:
                require(matched is None and path_id == 2, "ambiguous or non-main bench return")
            if path_id == 0:
                require(lid == loop + 1 and pid == 0 and values[4] == "-1" and not any(values[5:]),
                        "invalid loop sequence")
                loop = lid
                continue
            require(1 <= path_id <= 5 and lid in (0, loop) and pid == serial + 1 and values[4] == "1"
                    and all(UNSIGNED.fullmatch(value) for value in values[5:]), "invalid bench presentation")
            if ns >= start and matched is None:
                require(ns == stamp, "linked return is not the first presentation after readback")
            serial = pid
            row = dict(zip(BENCH_COLUMNS, values))
            entry = int(row["entry_ns"])
            require(0 < entry <= ns and int(row["upload_errors"]) == 0, "invalid bench presentation metrics")
            if path_id in (1, 2):
                returns.append(route_upload(row, LOGICAL))
            if ns == stamp:
                require(lid > 0 and start <= entry, "readback outside the main presentation")
                matched = returns[-1]
        require(not stream.read(1) and matched is not None, "trailing data or missing bench return")
        return sync, matched, returns


def verify(folder):
    require(not (folder / "frame.request").exists(), "frame request still present")
    start, stamp = frame(folder)
    sync, result, returns = find_return(folder / "trace.csv", start, stamp)
    _, frames, _, _ = inventory(folder / "route.csv", sync, stamp, stamp,
                                aggregate={}, returns=returns, check_all_returns=True)
    reason, = (name for name in REASONS if frames[name])
    # The driver supplies independent same-clock observations on either side
    # of the renderer readback through the successful SDL return.
    cue = json.loads((folder / "frame-cue.json").read_bytes())
    require(cue["id"] == "1:east", "wrong cue")
    before, after = cue["before"], cue["after"]
    offset = sync[1] - sync[0]
    require(before["mono_ns"] <= start + offset - SYNC_MARGIN_NS
            and after["mono_ns"] >= stamp + offset + SYNC_MARGIN_NS
            and 0 < after["mono_ns"] - before["mono_ns"] <= 250_000_000,
            "cue observations do not bracket the frame")
    for sample in before, after:
        require(sample["origin"] == ORIGIN and sample["focused"] is True, "cue origin or focus mismatch")
    return {"linked": True, "mode": "hd" if result[1] else "classic", "reason": reason}


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "usage: route4_frame.py PRIVATE_REPORT_DIR")
        print(json.dumps(verify(Path(sys.argv[1]))))
    except (OSError, ValueError, TypeError, KeyError, struct.error, CaptureRejected) as exc:
        reason = str(exc) if isinstance(exc, CaptureRejected) else "malformed frame, cue or trace data"
        print(json.dumps({"linked": False, "reason": reason}))
        sys.exit(1)
