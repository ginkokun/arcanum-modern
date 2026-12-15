"""CLI integration with an explicitly fake executable; no weights or inference."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

from run import PIN, WEIGHTS, sha, write


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.group = self.root / "src" / "sample"
        self.out = self.root / "out"
        frames = []
        for r in range(2):
            for i, value in enumerate([20, 1, 20]):
                size = [4 + (i % 2), 3 + r]
                f = dict(rotation=r, frame=i, logical_size=size, anchor=[-i, 1],
                         offset=[r, 0], rgba_images={}, rgba_sha256={})
                for p in (0, 3):
                    name = f"rgba/p{p}/r{r}/{i:04d}.png"
                    path = self.group / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGBA", size, (value, r, p, 99)).save(path)
                    f["rgba_images"][str(p)] = name
                    f["rgba_sha256"][str(p)] = sha(path.read_bytes())
                frames.append(f)
        self.meta = dict(schema="arc-hd-export-1", complete=True, source_sha256="b"*64,
                         rotations=2, frames_per_rotation=3, palettes=[0, 3], frames=frames)
        self.runner = self.root / "synthetic"
        self.runner.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
_, mode, device, modeldir, tmp = sys.argv
assert mode == Path(modeldir, 'mode').read_text() and device == 'cpu'
tmp = Path(tmp)
for i, s in enumerate(json.loads((tmp/'frames.json').read_text())):
    assert s['X'] == -i and s['Y'] == 1
    data = (tmp / f'{i}.in').read_bytes()
    assert len(data) == 4*s['W']*s['H']
    (tmp / f'{i}.out').write_bytes(data*4)
(tmp/'completed').write_text('""" + PIN + """')
""")
        self.runner.chmod(0o700)
        for file in ("UmbraFrames.dll", "Umbra.dll"):
            (self.root / file).write_bytes(b"synthetic")

    def cli(self, mode="vsr", ok=True, digest=None, device="cpu"):
        write(self.group / "export.json", self.meta)
        (self.root / WEIGHTS[mode]).write_bytes(b"synthetic")
        (self.root / "mode").write_text(mode)
        call = subprocess.run([sys.executable, Path(__file__).with_name("run.py"),
                               "--input", self.group.parent, "--output", self.out,
                               "--runner", self.runner, "--models", self.root,
                               "--mode", mode, "--device", device, "--weight-sha256",
                               digest or hashlib.sha256(b"synthetic").hexdigest()],
                              text=True, capture_output=True)
        if ok:
            self.assertEqual(call.returncode, 0, call.stderr)
            rows = [json.loads(s) for s in call.stdout.splitlines()]
            self.assertEqual([r["event"] for r in rows], ["sequence"]*4 + ["completed"])
            self.assertTrue(all(r["seconds"] > 0 for r in rows[:-1]))
        else:
            self.assertNotEqual(call.returncode, 0)
            self.assertEqual(json.loads(call.stderr.splitlines()[-1])["event"], "failed")
            self.assertFalse((self.out / "inventory.json").exists())

    def check_mode(self, mode):
        self.cli(mode)
        dest = self.out / mode / "sample"
        result = json.loads((dest / "result.json").read_bytes())
        self.assertEqual(result["count"], 12)
        inventory = json.loads((self.out / "inventory.json").read_bytes())
        self.assertEqual(inventory["completed"][0]["result_sha256"], sha((dest / "result.json").read_bytes()))
        for i, item in enumerate(result["frames"]):
            f = self.meta["frames"][i % 6]
            self.assertEqual(item["path"], f["rgba_images"]["0" if i < 6 else "3"])
            self.assertEqual(item["anchor"], f["anchor"])
            with Image.open(self.group / item["path"]) as src, Image.open(dest / item["path"]) as out:
                self.assertEqual(out.size, (src.width*2, src.height*2))
                self.assertEqual(out.getpixel((0, 0)), src.getpixel((0, 0)))

    def test_vsr(self):
        self.check_mode("vsr")

    def test_mosr(self):
        self.check_mode("mosr")

    def test_cuda_without_runtime(self):
        self.cli(device="cuda", ok=False)

    def test_reject_bad_model(self):
        self.cli(ok=False, digest="f"*64)

    def test_reject_bad_receipt(self):
        self.meta["frames"][1]["frame"] = 0
        self.cli(ok=False)

    def test_reject_corruption(self):
        self.meta["frames"][1]["rgba_sha256"]["0"] = "0"*64
        self.cli(ok=False)

    def test_reject_bad_dimensions_and_count(self):
        source = self.runner.read_text()
        for bad in ["data", "data*4 if i != 1 else b''"]:
            self.runner.write_text(source.replace("data*4", bad))
            self.cli(ok=False)
        self.runner.write_text(source.replace("data*4)", "data*4) if i else None"))
        self.cli(ok=False)

    def test_no_overwrite(self):
        self.out.mkdir()
        (self.out / "mine").write_text("keep")
        self.cli(ok=False)
        self.assertEqual((self.out / "mine").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
