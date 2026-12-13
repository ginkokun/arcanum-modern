"""One-cue observer and sealed-frame proof checks with synthetic input only."""
import fcntl
import hashlib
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
          "sync_mono=91000000 valid=1 drops=0 failed_presents=0 failed_uploads=0 io_error=0 "
          "build=test/RelWithDebInfo flags=0x0\n")
COLUMNS = ("ns,loop_id,present_id,path,success,entry_ns,ticks,last_tick_ms,world_rects,world_area,"
           "window_rects,window_area,attempt_bytes,upload_bytes,upload_errors,width,height,pitch,"
           "format,world_clean,world_locked,world_drawn,other_ns,ui_ns,services_ns,sim_ns,autosave_ns,"
           "camera_ns,iso_ns,main_display_ns,late_ns,world_ns,window_ns,scroll_ns,move_ns,upload_ns,"
           "final_ns,present_ns\n")
LOOP = "9000000,1,0,0,-1" + 33 * "," + "\n"
UPLOAD = ("11000000,1,1,2,1,10500000,0,0,0,0,0,0,19814400,19814400,0,3440,1440,13760,370546692"
          + 19 * ",0" + "\n")
SIDECAR = "route4,1000000,91000000\npresent,11000000,1,1,1,1,1,1,1,0,0,0\nend,2\n"
ORIGIN = [244172, -3487068]
LINK = "route4-frame-v2,10000000,11000000,3440,1440,{}\n"


def check_observer(folder, outcome):
    calls = 0

    def samples():
        nonlocal calls
        calls += 1
        if calls == 1:
            return [(99_000_000, ORIGIN)]
        with (folder / "frame.request").open("rb") as request:
            try:
                fcntl.flock(request, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise AssertionError("request published without a lease")
        if outcome == "interrupt":
            raise KeyboardInterrupt
        (folder / "frame.link").write_text(LINK.format("0" * 64))
        stamp = 180_000_000 if outcome == "gap" else 102_000_000
        return [(stamp, [1, 2] if outcome == "drift" else ORIGIN)]

    try:
        observe(folder, samples, lambda: outcome != "focus" or calls == 1,
                now=lambda: 99_500_000 if calls == 1 else 102_500_000)
    except (CaptureRejected, KeyboardInterrupt):
        assert outcome in ("gap", "drift", "focus", "interrupt")
        assert not (folder / "frame-cue.json").exists()
    else:
        assert outcome == "success"
    assert not list(folder.glob("frame.request*"))


def require_rejected(folder, reason=None):
    try:
        verify(folder)
    except CaptureRejected as error:
        assert reason is None or reason in str(error), error
    else:
        raise AssertionError("invalid input accepted")


with tempfile.TemporaryDirectory() as tmp:
    for case in ("drift", "focus", "gap", "interrupt", "success"):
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
    digest = hashlib.sha256(bmp.read_bytes()).hexdigest()
    link = folder / "frame.link"
    link.write_text(LINK.format(digest))
    bench, route = folder / "trace.csv", folder / "route.csv"
    bench.write_text(HEADER + COLUMNS + LOOP + UPLOAD + "# end\n")
    route.write_text(SIDECAR)
    assert verify(folder) == {"linked": True, "mode": "hd", "reason": "hd"}

    # Same dimensions and file size with different pixels must fail.
    with bmp.open("r+b") as image:
        image.seek(54)
        image.write(b"x")
    require_rejected(folder, "SHA-256 differs")
    with bmp.open("r+b") as image:
        image.seek(54)
        image.write(b"\0")

    later = UPLOAD.replace("11000000,1,1", "13000000,1,2").replace("10500000", "12500000")
    bench.write_text(HEADER + COLUMNS + LOOP + UPLOAD + later + "# end\n")
    require_rejected(folder)
    route.write_text(SIDECAR.replace("end,2\n", SIDECAR.splitlines()[1].replace("11000000", "13000000") + "\nend,3\n"))
    assert verify(folder) == {"linked": True, "mode": "hd", "reason": "hd"}
    # Both traces are sealed and agree on the later return. It still cannot
    # stand in for the first successful output of this readback.
    cue = folder / "frame-cue.json"
    initial_cue = cue.read_text()
    observations = json.loads(initial_cue)
    observations["after"]["mono_ns"] = 104_000_000
    cue.write_text(json.dumps(observations))
    link.write_text(LINK.format(digest).replace("11000000", "13000000"))
    require_rejected(folder, "not the first presentation")
    # Also reject an intervening non-TIG output, which has no route4 row.
    bench.write_text(HEADER + COLUMNS + LOOP + UPLOAD.replace(",1,2,1,", ",1,3,1,") + later + "# end\n")
    route.write_text(SIDECAR.replace("11000000", "13000000"))
    require_rejected(folder, "not the first presentation")
    cue.write_text(initial_cue)
    link.write_text(LINK.format(digest))
    bench.write_text(HEADER + COLUMNS + LOOP + UPLOAD + "# end\n")

    route.write_text(SIDECAR.replace("11000000", "11000001"))
    require_rejected(folder)
    route.write_text(SIDECAR.removesuffix("end,2\n"))
    require_rejected(folder)
    duplicate = SIDECAR.splitlines()[1]
    route.write_text(SIDECAR.replace("end,2\n", duplicate + "\nend,3\n"))
    require_rejected(folder)
    route.write_text(SIDECAR)
    for header, columns, rows, end in (
        (HEADER.replace("valid=1", "valid=0 valid=1"), COLUMNS, LOOP + UPLOAD, "# end\n"),
        (HEADER, COLUMNS.replace("world_ns", "ns"), LOOP + UPLOAD, "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD.replace(",13760,", ",13824,"), "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD.replace(",2,1,10500000", ",2,1,9500000"), "# end\n"),
        (HEADER, COLUMNS, UPLOAD, "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD + UPLOAD.replace(",1,2,1,", ",2,2,1,"), "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD + "\n", "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD + "9000000,2,0,0,-1" + 33 * "," + "\n", "# end\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD, "# end,extra\n"),
        (HEADER, COLUMNS, LOOP + UPLOAD, "# end\n\n"),
    ):
        bench.write_text(header + columns + rows + end)
        require_rejected(folder)
    classic = UPLOAD.replace("3440,1440,13760", "1720,720,6880").replace("19814400", "4953600")
    bench.write_text(HEADER + COLUMNS + LOOP + classic + "# end\n")
    route.write_text("route4,1000000,91000000\npresent,11000000,1,8,0,0,1,0,0,0,0,0\nend,2\n")
    assert verify(folder) == {"linked": True, "mode": "classic", "reason": "pack"}
    with bmp.open("wb") as stream:
        stream.write(bitmap_header[:2] + struct.pack("<I", 54) + bitmap_header[6:])
    require_rejected(folder)
print("route4 observer and single-cue link tests passed")
