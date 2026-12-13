"""Cloud-only, aggregate counter checks against the independent SDL readback oracle."""
import contextlib
import csv
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import ambient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/bench"))
import route_coverage as coverage
from route4_observe import capture_request


def run(probe, root):
    trace = root/"trace.csv"
    side = root/"route.csv"
    frame = root / "frame"
    frame.mkdir(mode=0o700)
    captured = io.StringIO()
    with capture_request(frame), contextlib.redirect_stdout(captured):
        ambient.run(probe, capture=dict(ARC_BENCH="1", ARC_BENCH_FILE=str(trace),
                 ARC_HD_ROUTE_FILE=str(side), ARC_HD_ROUTE_CAPTURE=str(frame)))
    oracle = json.loads(captured.getvalue())["frames"]
    with trace.open() as stream:
        header = dict(item.split("=", 1) for item in stream.readline()[2:].split())
        assert header["valid"] == "1" and header["diagnostic"] == "route4"
        sync = int(header["sync_sdl"]), int(header["sync_mono"])
        rows = list(csv.DictReader(line for line in stream if not line.startswith("#")))
        # Synthetic rig switches to 800×600 logical after video init.
        stamps = [coverage.compare.route_upload(row, "800x600") for row in rows
                  if row["path"] in ("1","2") and row["success"]=="1"]
        assert len(stamps) == len(oracle) == 15
    link = (frame / "frame.link").read_text().splitlines()
    assert len(link) == 1
    schema, requested, returned, width, height, digest = link[0].split(",")
    assert schema == "route4-frame-v2" and 0 < int(requested) < int(returned) == stamps[0][0]
    bmp = (frame / "frame.bmp").read_bytes()
    assert hashlib.sha256(bmp).hexdigest() == digest
    assert bmp[:2] == b"BM" and struct.unpack_from("<ii", bmp, 18) == (int(width), int(height))
    assert {p.name for p in frame.iterdir()} == {"frame.link", "frame.bmp"}
    # A leftover request from a dead observer has no lock and never arms SDL.
    stale = root / "stale"
    stale.mkdir(mode=0o700)
    (stale / "frame.request").touch()
    with contextlib.redirect_stdout(io.StringIO()):
        ambient.run(probe, capture=dict(ARC_BENCH="1", ARC_BENCH_FILE=str(root / "stale-trace.csv"),
                    ARC_HD_ROUTE_FILE=str(root / "stale-route.csv"), ARC_HD_ROUTE_CAPTURE=str(stale)))
    assert {p.name for p in stale.iterdir()} == {"frame.request"}
    assert side.stat().st_mode & 0o077 == 0
    assert set(line.split(",")[0] for line in side.read_text().splitlines()) == {"route4","drop","present","end"}
    summary = {}
    keys, frames, drops, shadow = coverage.inventory(side,sync,0,2**64,aggregate=summary,returns=stamps)
    assert not keys and frames == dict(classic=3, hd=6, rejected=6, pack_loaded=12), frames
    assert summary["batches"] == dict(hd_surface=6, hd_surface_with_detail=5, detail_with_samples=5,
                                       detail_with_tinted_samples=3, classic_after_samples=5, classic_fallback=6)
    assert summary["static"] == dict(candidates=12, sampled=11, tinted=9)
    assert summary["actor"] == dict(candidates=8, sampled=8, tinted=6)
    assert shadow["static"]["ambient"] == shadow["actor"]["ambient"] == {"shape_pass":2}
    assert drops["static"]["palette_override"] == 3 and drops["static"]["color_blend"] == 1
    for name, stamp in zip(oracle,stamps):
        one = {}
        time = stamp[0]
        coverage.inventory(side,sync,time,time,aggregate=one,returns=[stamp])
        hd = name in ("ambient","cool","original","white","recovered")
        assert one["batches"]["hd_surface"] == (hd or name=="covered")
        assert one["batches"]["hd_surface_with_detail"] == hd
        if name=="covered":
            assert one["static"]["tinted"] == one["actor"]["tinted"] == 1
        assert one["batches"]["detail_with_tinted_samples"] == (name in ("ambient","cool","recovered"))
        assert one["batches"]["classic_fallback"] == name.endswith("-fallback")
    # Stale cache, stale executable: neither reaches package assembly.
    script = ROOT/"tools/package-linux.py"
    for flag, binary in (("OFF",probe),("TRUE",root/"fake")):
        (root/"CMakeCache.txt").write_text(f"ARC_HD_AMBIENT_POC:BOOL={flag}\n")
        if flag!="OFF":
            binary.write_bytes(probe.read_bytes()[:64])
        result = subprocess.run([sys.executable,"-B",script,"--exe",binary,"--build-dir",root,
                                 "--output",root/"never.zip"],capture_output=True,text=True)
        assert result.returncode==1 and "Ambient proof is not packageable" in result.stderr, result.stderr
        assert not (root/"never.zip").exists()
    print(json.dumps(dict(event="ambient_route_pass", readbacks=len(oracle), frames=frames, **summary),
                     sort_keys=True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(strict=True),Path(tmp))
