"""One-cue observer and sealed-frame proof checks with synthetic input only."""
import json
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/bench"))
from compare import CaptureRejected
from route4_frame import verify
from route4_observe import observe

HEADER = ("# v=2 diagnostic=route4 config=1720x720 clock=SDL_GetTicksNS sync_sdl=1000000 "
          "sync_mono=91000000 valid=1 drops=0 failed_presents=0 failed_uploads=0 io_error=0\n"
          "ns,path,success,present_id,width,height,pitch,format,attempt_bytes,upload_bytes,upload_errors\n")
UPLOAD = "11000000,2,1,1,3440,1440,13760,370546692,19814400,19814400,0\n"
SIDECAR = "route4,1000000,91000000\npresent,11000000,1,1,1,1,1,1,1,0,0,0\nend,2\n"
ORIGIN = [244172, -3487068]


def check_observer(folder, outcome):
    calls = 0

    def samples():
        nonlocal calls
        calls += 1
        if calls == 1:
            return [(99_000_000, ORIGIN)]
        assert (folder / "frame.request").is_file()
        (folder / "frame.link").write_text("route4,10000000,11000000,3440,1440\n")
        stamp = 180_000_000 if outcome == "gap" else 102_000_000
        return [(stamp, [1, 2] if outcome == "drift" else ORIGIN)]

    try:
        observe(folder, samples, lambda: outcome != "focus" or calls == 1,
                now=lambda: 99_500_000 if calls == 1 else 102_500_000)
    except CaptureRejected:
        assert outcome in ("gap", "drift", "focus")
        assert not (folder / "frame-cue.json").exists()
    else:
        assert outcome == "success"


def require_rejected(folder):
    try:
        verify(folder)
    except CaptureRejected:
        pass
    else:
        raise AssertionError("invalid input accepted")


with tempfile.TemporaryDirectory() as tmp:
    for case in ("drift", "focus", "gap", "success"):
        root = Path(tmp) / case
        root.mkdir()
        (root / "trace.csv").write_text(HEADER)
        check_observer(root, case)
    folder = Path(tmp) / "success"
    assert json.loads((folder / "frame-cue.json").read_text())["after"]["mono_ns"] == 102_000_000
    # Synthetic BMP envelope with a sparse pixel buffer. The SDL oracle checks a real image.
    bmp = folder / "frame.bmp"
    pixels = 3440 * 1440 * 3
    bitmap_header = struct.pack("<2sIIIIiiHHIIiiII", b"BM", 54 + pixels, 0, 54,
                                40, 3440, 1440, 1, 24, 0, pixels, 0, 0, 0, 0)
    with bmp.open("wb") as stream:
        stream.write(bitmap_header)
        stream.truncate(54 + pixels)
    bench, route = folder / "trace.csv", folder / "route.csv"
    bench.write_text(HEADER + UPLOAD + "# end\n")
    route.write_text(SIDECAR)
    assert verify(folder) == {"linked": True, "mode": "hd", "reason": "hd"}

    route.write_text(SIDECAR.replace("11000000", "11000001"))
    require_rejected(folder)
    route.write_text(SIDECAR.removesuffix("end,2\n"))
    require_rejected(folder)
    route.write_text(SIDECAR)
    bench.write_text(HEADER + UPLOAD.replace(",13760,", ",13824,") + "# end\n")
    require_rejected(folder)
    classic = UPLOAD.replace("3440,1440,13760", "1720,720,6880").replace("19814400", "4953600")
    bench.write_text(HEADER + classic + "# end\n")
    route.write_text("route4,1000000,91000000\npresent,11000000,1,8,0,0,1,0,0,0,0,0\nend,2\n")
    assert verify(folder) == {"linked": True, "mode": "classic", "reason": "pack"}
    with bmp.open("wb") as stream:
        stream.write(bitmap_header[:2] + struct.pack("<I", 54) + bitmap_header[6:])
    require_rejected(folder)
print("route4 observer and single-cue link tests passed")
