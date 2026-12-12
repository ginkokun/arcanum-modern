"""Synthetic capture protocol and decision-table checks, no game data or clock changes."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("aa", Path(__file__).resolve().parents[2]/"tools/bench/compare.py")
aa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aa)
NS = aa.NS


class Comparison(unittest.TestCase):
    def test_distribution(self):
        data = aa.metrics([10_000_000]*98+[20_000_000,30_000_000], 100)
        self.assertEqual((data["p50_ms"],data["p95_ms"],data["p99_ms"],data["max_ms"]), (10,10,20,30))
        self.assertEqual((data["missed_slots"],data["late_pct"]), (3,2))
        self.assertAlmostEqual(data["miss_pct"], 300/103)
        for hz, d in [(None,[10]), (100,[1,10_000_000])]:
            self.assertIsNone(aa.metrics(d,hz)["missed_slots"])

    def test_driver(self):
        self.assertEqual(len(aa.PLAN["logical"])*len(aa.PLAN["scenes"]), 15)
        self.assertEqual(len(aa.cues("pan")), 16)
        self.assertEqual(len(aa.cues("roof-hover")), 31)
        self.assertIn(("1:attack",None), aa.cues("combat"))
        route = dict(scene="transition", tolerance_ms=500, expected={k:k for k,_ in aa.cues("transition")})
        stamps = [1,6,7,8,9,10,20]
        obs = [[k,t*NS,k] for (k,_),t in zip(aa.cues("transition"),stamps)]
        self.assertEqual(aa.checkpoints(route, {"observations":obs}, 3)["1:interactive"], 10*NS+3)
        obs[-1][1] -= 1
        with self.assertRaises(ValueError):
            aa.checkpoints(route, {"observations":obs}, 3)

    def test_complete_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            route = root/"route.json"
            expected = {k:"private target" for k,_ in aa.cues("dialogue")}
            cfg = dict(scene="dialogue",logical="1720x720",entry="short",expected=expected,
                       tolerance_ms=500,fixed_hz=50,settings_sha256="0"*64)
            route.write_text(json.dumps(cfg))
            cols = "ns loop_id present_id path success upload_bytes".split()
            cols += [s+"_ns" for s in "other ui services sim autosave camera iso main_display late world window scroll move upload final present".split()]
            start, end, step = 31*NS, 91*NS, NS//50
            def timeline(times, double=0):
                rows = [",".join(cols), "0,1,0,0,-1," + ",".join([""]*17)]
                for i,t in enumerate(times,1):
                    rows.append(f"{t},1,{i},2,1,12,{step},{double}," + ",".join(["0"]*14))
                return "\n".join(rows)+"\n"
            times = range(start-step, end+step+1, step)
            body, dirs = timeline(times), []
            for n in range(10):
                folder=root/str(n); folder.mkdir(); dirs.append(folder)
                off=100+n; receipt=dict(mode="manual",route=aa.digest(route),binary="1"*64,settings="0"*64,
                    observations=[[k,off+(31+t)*NS,v] for (k,t),v in zip(aa.cues("dialogue"),expected.values())],
                    manifest=aa.digest(aa.MANIFEST))
                (folder/"markers.json").write_text(json.dumps(receipt))
                header=f"# v=2 valid=1 drops=0 failed_presents=0 failed_uploads=0 io_error=0 build=test config=1720x720 flags=0 clock=SDL_GetTicksNS sync_sdl=1 sync_mono={off+1}\n"
                trace=folder/"trace.csv"; trace.write_text(header+body+"# end\n")
            result = aa.compare(route,dirs,2)
            row=result["runs"][0]
            self.assertEqual((row["n"],row["seconds"],row["fps"],row["p99_ms"],row["missed_slots"]), (3000,60,50,20,0))
            self.assertEqual((row["all_paths_longest_gap_ms"],row["selected_unmeasured_ms"]), (20,0))
            self.assertEqual(result["summary"]["p99_ms"]["max_abs_paired_noise"], 0)
            self.assertNotIn("private target",json.dumps(result))
            # Exercise the actual one-window CLI using the same trace as the pair reader.
            def check(valid, reason=None):
                proc = subprocess.run([sys.executable, aa.__file__, "preflight", route, folder],
                                      text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0 if valid else 1, proc)
                self.assertFalse(proc.stderr)
                self.assertNotIn(tmp, proc.stdout)
                self.assertNotIn("private", proc.stdout)
                result = json.loads(proc.stdout)
                self.assertIs(result["valid"], valid)
                if reason:
                    self.assertIn(reason, result["reason"])
                return result

            one = check(True)
            self.assertEqual((one["intervals"],one["seconds"]), (3000,60))
            self.assertEqual(one["trace_sha256"], result["runs"][-1]["trace_sha256"])
            self.assertNotIn("summary", one)
            markers = folder/"markers.json"
            markers.unlink()
            check(False, "missing")
            for changes, reason in [
                ({"settings": "a"*64}, "identity"),
                ({"observations": receipt["observations"][:1]}, "missed/extra"),
                ({"observations": [receipt["observations"][0], ["1:end-unchanged",off+91*NS,"private other"]]}, "state"),
                ({"observations": [receipt["observations"][0], ["1:end-unchanged",off+92*NS,"private target"]]}, "action time")]:
                markers.write_text(json.dumps(dict(receipt, **changes)))
                check(False, reason)
            markers.write_text(json.dumps(receipt))
            route.write_text(json.dumps(dict(cfg, expected=list(expected))))
            self.assertEqual(check(False, "uncalibrated")["stage"], "route")
            route.write_text(json.dumps(cfg))
            # Menu-only, orphan main presents, and just 1 s of main in a long TIG window.
            menu = body.replace(",2,1,12,", ",1,1,12,")
            rows = timeline([0, *times]).splitlines()
            orphan = "\n".join([rows[0]] + [line.replace(",1,", ",0,", 1) for line in rows[2:]])+"\n"
            for raw, reason in [(menu,"in-loop"), (orphan,"in-loop"),
                                (body.replace(",2,1,12,", ",1,1,12,", 2950), "coverage"),
                                (body.replace(",2,1,12,", ",private,1,12,", 1), "malformed")]:
                trace.write_text(header+raw+"# end\n")
                check(False, reason)

            def orphan_after(n):
                # Of 3000 complete intervals, leave only the first n inside the loop.
                rows = body.splitlines()
                rows[n+4:] = [r.replace(",1,", ",0,", 1) for r in rows[n+4:]]
                trace.write_text(header+"\n".join(rows)+"\n# end\n")
            orphan_after(1)
            check(False, "coverage")
            self.assertEqual(aa.run(folder, route, cfg, 2)[-1]["seconds"], 60)
            orphan_after(2850)
            edge = check(True)
            self.assertEqual((edge["seconds"], edge["intervals"]), (57, 2850))
            # Excluding the first endpoint leaves only 56.98 s.
            trace.write_text(trace.read_text().replace(f"{start},1,", f"{start},0,"))
            check(False, "coverage")
            # A transition uses its own shorter cue window.
            travel = aa.cues("transition")
            route.write_text(json.dumps(dict(cfg, scene="transition", entry="cold",
                                             expected={k:k for k,_ in travel})))
            obs = [[k,off+(31+t)*NS,k] for (k,_),t in zip(travel, [0,5,6,7,8,9,19])]
            markers.write_text(json.dumps(dict(receipt, route=aa.digest(route), observations=obs)))
            trace.write_text(header+body+"# end\n")
            self.assertEqual(check(True)["seconds"], 19)
            route.write_text(json.dumps(cfg))
            markers.write_text(json.dumps(receipt))
            trace.write_text(header+timeline(t+5_000_000 for t in times)+"# end\n")
            clipped = aa.run(folder,route,cfg,2)[-1]
            self.assertEqual((clipped["n"],clipped["longest_clipped_edge_ms"],clipped["selected_unmeasured_ms"]), (2999,15,20))
            for raw, reason in [(header.replace("1720x720","1280x800")+body+"# end\n","geometry"),
                    (header.replace("drops=0","drops=1")+body+"# end\n","saturated"), (header+body,"unsealed"),
                    (header+timeline(times,step)+"# end\n","exclusive"),
                    (header+timeline([start-step,start,start+step,end+step])+"# end\n","boundary"),
                    (header+timeline([start-step,end-step,end,end+step])+"# end\n","boundary")]:
                trace.write_text(raw)
                check(False,reason)
                with self.assertRaisesRegex(ValueError,reason):
                    aa.run(folder,route,cfg,2)
            trace.write_text((dirs[0]/"trace.csv").read_text().replace(" drops=","  drops="))
            (folder/"markers.json").write_text(json.dumps(json.loads((dirs[0]/"markers.json").read_text()), indent=2))
            with self.assertRaisesRegex(ValueError, "not independent"):
                aa.compare(route,dirs,2)
            receipt["observations"][0][2]="wrong hit"
            with self.assertRaises(ValueError):
                aa.checkpoints(cfg,receipt,0)


if __name__ == "__main__":
    unittest.main()
