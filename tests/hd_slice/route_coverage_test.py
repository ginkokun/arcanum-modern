"""Asset-free route prepass: real TIG and CLI, independent synthetic timestamps."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import actor
import store_smoke

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools/bench"))
import compare as aa
import route_coverage as coverage

builder, probe = [Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def capture(name):
        return dict(ARC_BENCH="1", ARC_BENCH_FILE=str(root/f"{name}.csv"),
                    ARC_HD_ROUTE_FILE=str(root/f"{name}.private"))

    def read(name):
        header = (root/f"{name}.csv").read_text().splitlines()[0]
        meta = dict(item.split("=", 1) for item in header[2:].split())
        assert meta["diagnostic"] == "route"
        sync = int(meta["sync_sdl"]), int(meta["sync_mono"])
        path = root/f"{name}.private"
        assert path.stat().st_mode & 0o077 == 0
        return coverage.inventory(path, sync, 0, 2**64)

    store_smoke.smoke(root, builder, probe, capture)
    for name in ("valid", "corrupt"):
        entries, frames, drops, _ = read(name)
        assert not any(drops.values())
        entry, = entries.values()
        assert tuple(entries) == (("static","art/part0.art",0,0,0),)
        assert entry["draws"] == 3 and entry["sampled_draws"] == (name == "valid")
        assert frames == {"classic":2, "pack_loaded":1, "hd" if name=="valid" else "pack":1}
    env = dict(os.environ, ARC_HD_STORE=str(root/"store"), ARC_HD_STATIC="1", ARC_HD_ACTOR="0",
               SDL_VIDEO_DRIVER="dummy", SDL_RENDER_DRIVER="software", **capture("mixed"))
    subprocess.run([probe, "store", "mixed"], cwd=root/"scene/data", env=env, check=True)
    entries, frames, drops, _ = read("mixed")
    assert next(iter(entries.values()))["sampled_draws"] == 1
    assert frames == {"classic":2, "pack_loaded":1, "rejected":1}
    assert drops["static"] == {"palette_override":1}
    fixture = root/"scene/data/art"
    (fixture/"part2.art").write_bytes((fixture/"part0.art").read_bytes())  # synthetic actor
    for flag in "01":
        name = "nostore"+flag
        env = dict(os.environ, ARC_HD_STATIC=flag, ARC_HD_ACTOR=flag,
                   SDL_VIDEO_DRIVER="dummy", SDL_RENDER_DRIVER="software", **capture(name))
        env.pop("ARC_HD_STORE", None)
        subprocess.run([probe, "store", "classic"], cwd=root/"scene/data", env=env, check=True)
        entries, frames, drops, shadow = read(name)
        entry, = entries.values()
        assert entry["draws"] == 3 and not entry["sampled_draws"]
        assert frames == {"classic":3, "pack_loaded":0}
        assert drops["static"] == {"palette_override":3, "palette_changed":15}, drops
        assert drops["actor"] == {"palette_changed":9}, drops
        assert shadow["static"]["ambient"] == {"shape_pass":3, "scaled":3}, shadow
        assert shadow["static"]["source_only"] == {"shape_pass":3}
        assert shadow["actor"]["ambient"] == {"shape_pass":3, "owner_missing":3}
        assert shadow["batches"] == {"ambient_shape_pass":3, "also_other_target_rejections":3}
    actor.run(probe, capture)
    for mode in ("classic","both"):
        entries, _, _, _ = read(mode)
        assert len(entries) == 54, entries
        assert all(k[0]=="actor" and v["sampled_draws"] == v["draws"]*(mode=="both")
                   for k,v in entries.items())
        assert sum(v["draws"] for v in entries.values()) == 864

    route = root/"route.json"
    cfg = dict(scene="pan",logical="1720x720",entry="short",tolerance_ms=500,fixed_hz=50,
               expected={k:"private" for k,_ in aa.cues("pan")},settings_sha256="0"*64)
    route.write_text(json.dumps(cfg))
    start = 31*aa.NS
    receipt = dict(mode="manual",route=aa.digest(route),binary=aa.digest(probe),settings="0"*64,
                   observations=[[k,start+t*aa.NS,"private"] for k,t in aa.cues("pan")],
                   manifest=aa.digest(aa.MANIFEST))
    (root/"markers.json").write_text(json.dumps(receipt))
    cols = "ns loop_id present_id path success upload_bytes".split()
    cols += [s+"_ns" for s in "other ui services sim autosave camera iso main_display late world window scroll move upload final present".split()]
    with (root/"trace.csv").open("w") as stream:
        print("# v=2 valid=1 drops=0 failed_presents=0 failed_uploads=0 io_error=0 build=test config=1720x720 flags=0 clock=SDL_GetTicksNS diagnostic=route sync_sdl=1 sync_mono=1", file=stream)
        print(",".join(cols), file=stream)
        print("0,1,0,0,-1," + ",".join([""]*17), file=stream)
        for i in range(3003):
            print(f"{start+(i-1)*20000000},1,{i+1},2,1,12," + ",".join(["1"]*16), file=stream)
        print("# end", file=stream)
    assert not aa.preflight(route,root)["valid"]
    def check(data, ok, private=False):
        (root/"route.csv").write_text(data)
        cmd = [sys.executable, "-B", coverage.__file__, route, root, probe]
        run = subprocess.run(cmd + (["--private-keys"] if private else []), capture_output=True, text=True)
        assert run.returncode == (0 if ok else 1) and not run.stderr, run
        assert tmp not in run.stdout and "private" not in run.stdout
        assert ("art/" in run.stdout) == (ok and private)
        return json.loads(run.stdout)
    rows = (f"route1,1,1\nkey,0,art/unit.art,1,1\ndraw,{start-1},0,0,0,0,0,32,24,0\n"
            f"draw,{start},0,0,0,0,0,32,24,0\n"
            + "".join(f"present,{start+i*20000000},0,0\n" for i in range(3001)) + "end,3005\n")
    assert check(rows,True)["static"]["draws"] == 1
    assert check(rows,True,True)["local_only"][0]["art_path"]=="art/unit.art"
    empty = "route2,1,1\n"+rows[rows.index("present,"):].replace("end,3005", "end,3002")
    result = check(empty,False)
    assert result["capture_valid"] and "no sorted" in result["reason"]
    legacy = check(empty.replace("route2","route1"),False)
    assert legacy["capture_valid"] and legacy["actor"]["attempts"] is None
    filtered = empty.replace("present,", f"drop,{start},0,8,7\ndrop,{start},1,3,2\npresent,",1).replace("end,3002","end,3004")
    result = check(filtered,False)
    assert result["capture_valid"] and not result["valid"]
    assert result["static"]["attempts"] == 7 and result["static"]["rejections"] == {"palette_changed":7}
    assert result["actor"]["attempts"] == 2 and result["actor"]["rejections"] == {"palette_override":2}
    assert result["what_if"] is None
    newer = filtered.replace("route2","route3").replace(",0,8,7\n",",0,20,7,2\n").replace(",1,3,2\n",",1,3,2,0\n")
    result = check(newer,False)
    assert result["capture_valid"] and not result["valid"] and result["static"]["draws"] == 0
    assert result["what_if"]["static"]["ambient"] == {"shape_pass":7}
    assert result["what_if"]["batches"] == {"ambient_shape_pass":1, "also_other_target_rejections":1}
    assert result["static"]["attempts"] == 7 and result["static"]["rejections"] == {"palette_changed":7}
    for bad in (newer.replace(",20,7,2",",20,7,0"), newer.replace(",20,7,2",",8,7,2"),
                newer.replace(",20,7,2",",20,7,3"), newer.replace(",0,20,7,2",",2,20,7,2"),
                filtered.replace(",8,7\n",",8,0\n"),filtered.replace(",8,7\n",",8,1048576\n"),
                filtered.replace(",8,7\n",",88,7\n"),filtered.replace(f"drop,{start}",f"drop,{start-1}"),
                rows[:-6], rows+"extra\n", rows.replace("route1,1,1","route1,2,1"),
                rows.replace("art/unit","art/../unit"),rows.replace("end,3005","end,3004"),
                rows.replace("end,3005","key,1,art/unit.art,1,1\nend,3006")):
        assert not check(bad,False)["capture_valid"]
    # Same observer/calibration, keyless aggregate stream. The synthetic rows
    # here validate framing only; ambient_route_test.py proves actual pixels.
    trace = root/"trace.csv"
    short = trace.read_text().replace("diagnostic=route ","diagnostic=route4 ")
    trace.write_text(short)
    assert not aa.preflight(route,root)["valid"]
    assert not check(newer,False)["capture_valid"]
    batch = "1,1,1,1,1,1,1,1,1,1"
    combined = ("route4,1,1\n" + "".join(f"present,{start+i*20000000},{batch}\n"
                                         for i in range(3001)) + "end,3002\n")
    assert not check(combined,False)["capture_valid"]  # missing upload metadata
    template = (short.replace(",upload_bytes,", ",attempt_bytes,upload_bytes,upload_errors,width,height,pitch,format,")
                .replace("0,1,0,0,-1,", "0,1,0,0,-1," + ","*6)
                .replace(",2,1,12,", ",2,1,UPLOAD,"))
    physical = "19814400,19814400,0,3440,1440,13760,370546692"
    classic = "4953600,4953600,0,1720,720,6880,370546692"
    fallback = combined.replace(batch,"1,3,0,0,1,1,1,1,1,1")
    for metadata in (classic, physical.replace("3440","3441"), physical.replace("1440,","720,"),
                     physical.replace("13760","13761"), physical.replace("370546692","0"),
                     physical.replace(",0,",",1,"), physical.replace("19814400","1",1),
                     physical.replace("19814400,0,","0,0,")):
        trace.write_text(template.replace("UPLOAD", metadata))
        assert not check(combined,False)["capture_valid"], metadata
    trace.write_text(template.replace("UPLOAD", classic))
    for reason in (6, 7):
        assert not check(fallback.replace(",1,3,0,0,", f",1,{reason},0,0,"),False)["capture_valid"]
    assert check(fallback,False)["aggregate"]["batches"]["classic_fallback"] == 3001
    trace.write_text(template.replace("UPLOAD", classic.replace("4953600","24768000")))
    assert not check(fallback.replace(",1,3,0,0,",",1,5,0,0,"),False)["capture_valid"]
    trace.write_text(template.replace("UPLOAD", physical))
    assert not check(fallback,False)["capture_valid"]
    assert check(combined,True)["aggregate"]["batches"]["detail_with_tinted_samples"] == 3001
    assert not check(combined,False,True)["capture_valid"]
    for replacement in ("1,3,0,0,1,1,1,1,1,1","1,1,1,0,1,1,1,1,1,1",
                        "1,1,1,1,1,0,0,1,0,0","0,0,0,0,0,0,0,0,0,0"):
        trace.write_text(template.replace("UPLOAD", physical if replacement.startswith("1,1,") else classic))
        result = check(combined.replace(batch,replacement),False)
        assert result["capture_valid"] and not result["aggregate"]["batches"]["detail_with_tinted_samples"]
    trace.write_text(template.replace("UPLOAD", physical))
    for bad in (combined.replace(batch,"1,3,0,1,1,1,1,1,1,1",1),
                combined.replace(batch,"1,1,1,1,1,0,1,1,1,1",1),
                combined.replace(str(start),str(start+1),1),
                combined.replace("present,", "key,0,art/unit.art,1,1\npresent,",1)):
        assert not check(bad,False)["capture_valid"]
print("PASS: synthetic candidate, replacement, fallback, route isolation and diagnostic-only CLI")
