"""CLI integration with an explicitly fake executable; no weights or inference."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

from run import WEIGHTS, sha, write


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
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.runner = self.bundle / "synthetic"
        self.called = self.root / "called"
        self.runner.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
_, mode, device, modeldir, tmp = sys.argv
Path(modeldir, 'called').touch()
assert mode == Path(modeldir, 'mode').read_text() and device == 'cpu'
tmp = Path(tmp)
for i, s in enumerate(json.loads((tmp/'frames.json').read_text())):
    assert s['X'] == -i and s['Y'] == 1
    data = (tmp / f'{i}.in').read_bytes()
    assert len(data) == 4*s['W']*s['H']
    (tmp / f'{i}.out').write_bytes(data*4)
(tmp/'completed').write_text('ok')
""")
        self.runner.chmod(0o700)
        for file in ("UmbraFrames.dll", "Umbra.dll", "Gallean.Common.dll", "TorchSharp.dll",
                     "UmbraFrames.deps.json", "UmbraFrames.runtimeconfig.json",
                     "libLibTorchSharp.so", "libtorch_cpu.so"):
            (self.bundle / file).write_bytes(file.encode())
        self.pin_bundle()

    def pin_bundle(self):
        self.manifest = self.root / "runtime.json"
        data = subprocess.check_output([sys.executable, Path(__file__).with_name("runtime.py"),
                                        "--runner", self.runner, "--device", "cpu"])
        self.manifest.write_bytes(data)
        self.runtime_sha = sha(data)

    def cli(self, mode="vsr", ok=True, digest=None, device="cpu", verify_not_invoked=False):
        self.called.unlink(missing_ok=True)
        write(self.group / "export.json", self.meta)
        (self.root / WEIGHTS[mode]).write_bytes(b"synthetic")
        (self.root / "mode").write_text(mode)
        call = subprocess.run([sys.executable, Path(__file__).with_name("run.py"),
                               "--input", self.group.parent, "--output", self.out,
                               "--runner", self.runner, "--models", self.root,
                               "--runtime-manifest", self.manifest, "--runtime-sha256", self.runtime_sha,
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
            if verify_not_invoked:
                self.assertFalse(self.called.exists(), call.stderr)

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
        self.cli(device="cuda", ok=False, verify_not_invoked=True)
        doc = json.loads(self.manifest.read_bytes())
        doc["device"] = "cuda"
        self.runtime_sha = write(self.manifest, doc)
        self.cli(device="cuda", ok=False, verify_not_invoked=True)

    def test_runtime_changes_between_sequences_do_not_publish(self):
        src = self.runner.read_text()
        self.runner.write_text(src + "\nPath(__file__).with_name('Umbra.dll').write_bytes(b'changed')\n")
        self.pin_bundle()
        self.cli(ok=False)
        self.assertTrue(self.called.exists())

    def test_bad_manifest_digest(self):
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        self.cli(ok=False, verify_not_invoked=True)

    def test_stale_apphost_and_mixed_assemblies(self):
        for p in (self.runner, self.bundle / "UmbraFrames.dll", self.bundle / "Umbra.dll",
                  self.bundle / "libtorch_cpu.so"):
            original = p.read_bytes()
            p.write_bytes(b"stale")
            self.cli(ok=False, verify_not_invoked=True)
            p.write_bytes(original)

    def test_missing_or_unexpected_runtime_file(self):
        (self.bundle / "Umbra.dll").unlink()
        self.cli(ok=False, verify_not_invoked=True)
        (self.bundle / "Umbra.dll").write_bytes(b"Umbra.dll")
        (self.bundle / "unexpected.dll").write_bytes(b"stale")
        self.cli(ok=False, verify_not_invoked=True)

    def test_symlink_not_accepted(self):
        p = self.bundle / "Umbra.dll"
        p.rename(self.root / "Umbra.dll")
        p.symlink_to(self.root / "Umbra.dll")
        self.cli(ok=False, verify_not_invoked=True)

    def test_reject_stale_cuda_library(self):
        doc = json.loads(self.manifest.read_bytes())
        doc["device"] = "cuda"
        native = self.bundle / "libtorch_cuda.so"
        doc["files"][native.name] = sha(b"verified CUDA")
        self.runtime_sha = write(self.manifest, doc)
        native.write_bytes(b"stale")
        self.cli(device="cuda", ok=False, verify_not_invoked=True)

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
            self.pin_bundle()
            self.cli(ok=False)
        self.runner.write_text(source.replace("data*4)", "data*4) if i else None"))
        self.pin_bundle()
        self.cli(ok=False)

    def test_no_overwrite(self):
        self.out.mkdir()
        (self.out / "mine").write_text("keep")
        self.cli(ok=False)
        self.assertEqual((self.out / "mine").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
