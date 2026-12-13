"""Link one unscaled 1:east readback to sealed route4 and bench streams."""
import csv
import json
from pathlib import Path
import struct
import sys

from compare import CaptureRejected, require, route_upload
from route_coverage import inventory, REASONS

ORIGIN = [244172, -3487068]
LOGICAL = "1720x720"
OUTPUT = (3440, 1440)
SYNC_MARGIN_NS = 500_000


def frame(folder):
    link = (folder / "frame.link").read_text(encoding="ascii").splitlines()
    require(len(link) == 1, "expected one frame link")
    schema, start, returned, width, height = link[0].split(",")
    start, returned = int(start), int(returned)
    require(schema == "route4" and 0 < start < returned, "invalid frame link")
    require((int(width), int(height)) == OUTPUT, "unexpected unscaled output dimensions")
    image = folder / "frame.bmp"
    with image.open("rb") as stream:
        header = stream.read(54)
    magic, length, _, pixel_offset = struct.unpack_from("<2sIII", header)
    info_size, width, height, planes, bits, compression = struct.unpack_from("<IiiHHI", header, 14)
    require(magic == b"BM" and length == image.stat().st_size and (width, height) == OUTPUT
            and info_size >= 40 and planes == 1
            and (bits, compression) in ((24, 0), (32, 0), (32, 3)),
            "bad final image dimensions or format")
    stride = ((width * bits + 31) // 32) * 4
    require(pixel_offset >= 14 + info_size and pixel_offset + stride * height <= length,
            "truncated final image")
    return start, returned


def find_return(path, stamp):
    require(path.stat().st_size <= 64 * 1024**2, "trace exceeds recorder cap")
    with path.open(encoding="ascii", newline="") as stream:
        header = stream.readline(2048)
        require(header.startswith("# v=2 "), "not a v2 trace")
        fields = dict(kv.split("=", 1) for kv in header[2:].split())
        require(fields["diagnostic"] == "route4" and fields["valid"] == "1"
                and fields["config"] == LOGICAL and fields["clock"] == "SDL_GetTicksNS"
                and all(int(fields[k]) == 0 for k in ("drops", "failed_presents", "failed_uploads", "io_error")),
                "invalid route4 bench trace")
        sync = int(fields["sync_sdl"]), int(fields["sync_mono"])
        require(min(sync) > 0, "missing clock bridge")
        matched = []
        sealed = False
        for row in csv.DictReader(stream):
            require(not sealed, "data after bench seal")
            if row["ns"] == "# end":
                sealed = True
                continue
            if int(row["ns"]) == stamp:
                matched.append(row)
        require(sealed and len(matched) == 1, "missing seal or unique bench return")
        row, = matched
        require(int(row["path"]) == 2 and int(row["success"]) == 1 and int(row["present_id"]) > 0,
                "linked return is not a successful main presentation")
        return sync, route_upload(row, LOGICAL)


def verify(folder):
    start, stamp = frame(folder)
    sync, result = find_return(folder / "trace.csv", stamp)
    _, frames, _, _ = inventory(folder / "route.csv", sync, stamp, stamp,
                                aggregate={}, returns=[result])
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
    except (OSError, ValueError, TypeError, KeyError, struct.error, csv.Error, CaptureRejected) as exc:
        reason = str(exc) if isinstance(exc, CaptureRejected) else "malformed frame, cue or trace data"
        print(json.dumps({"linked": False, "reason": reason}))
        sys.exit(1)
