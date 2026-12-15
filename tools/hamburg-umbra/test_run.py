"""CLI integration with an explicitly fake executable; no weights or inference."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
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


    def resume_args(self, mode="vsr"):
        write(self.group / "export.json", self.meta)
        (self.root / WEIGHTS[mode]).write_bytes(b"synthetic")
        (self.root / "mode").write_text(mode)
        return [sys.executable, Path(__file__).with_name("resume.py"),
                "--input", self.group.parent, "--output", self.out,
                "--runner", self.runner, "--models", self.root,
                "--runtime-manifest", self.manifest, "--runtime-sha256", self.runtime_sha,
                "--mode", mode, "--device", "cpu", "--weight-sha256", sha(b"synthetic")]

    def resumed(self, args, ok=True, called=True):
        self.called.unlink(missing_ok=True)
        call = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(call.returncode == 0, ok, call.stderr)
        self.assertEqual(self.called.exists(), called, call.stderr)
        report = json.loads((call.stdout if ok else call.stderr).splitlines()[-1])
        self.assertEqual(report["event"], "completed" if ok else "failed")
        return report

    def test_interrupted_group_resume(self):
        for mode in WEIGHTS:
            with self.subTest(mode=mode):
                self.out = self.root / ("out-" + mode)
                args = self.resume_args(mode)
                second = self.group.parent / "second"
                if not second.exists():
                    shutil.copytree(self.group, second)
                image = second / "rgba/p3/r1/0002.png"
                image.write_bytes(b"interrupted")
                self.resumed(args, ok=False)
                index = self.out / "inventory.json"
                state = json.loads(index.read_bytes())
                self.assertEqual([r["group"] for r in state["failed"]], ["second"])
                first = self.out / mode / "sample" / "result.json"
                digest = state["completed"][0]["result_sha256"]
                self.assertEqual(sha(first.read_bytes()), digest)
                self.assertFalse((self.out / mode / "second").exists())
                self.assertFalse(list(self.out.glob(".stage-*")))
                shutil.copyfile(self.group / image.relative_to(second), image)
                self.assertEqual(self.resumed(args)["reused"], 1)
                state = json.loads(index.read_bytes())
                self.assertEqual(state["failed"] + state["pending"], [])
                self.assertEqual([r["reused"] for r in state["completed"]], [True, False])
                self.assertEqual(self.resumed(args, called=False)["reused"], 2)
                self.assertEqual(sha(first.read_bytes()), digest)

    def test_abrupt_exit_before_publish_and_concurrent_writer(self):
        args = self.resume_args()
        shutil.copytree(self.group, self.group.parent / "second")
        # No unwinding: terminate *after* rendering the second group, before
        # publishing it. Both the temporary files and original lock matter.
        script = """
import os, resume
original = resume.render_group
def stop(*args):
    row = original(*args)
    if row["group"] == "second":
        os._exit(37)
    return row
resume.render_group = stop
resume.cli(resume.resume, "test abrupt exit")
"""
        call = subprocess.run([sys.executable, "-c", script, *args[2:]],
                              cwd=Path(__file__).parent, capture_output=True)
        self.assertEqual(call.returncode, 37, call.stderr)
        index = self.out / "inventory.json"
        state = json.loads(index.read_bytes())
        self.assertEqual([r["group"] for r in state["pending"]], ["second"])
        self.assertEqual([r["group"] for r in state["completed"]], ["sample"])
        from resume import lock
        with (self.out / "job.lock").open("r+b") as handle:
            lock(handle)
            self.resumed(args, ok=False, called=False)
        self.assertEqual(self.resumed(args)["reused"], 1)
        self.assertEqual(state["completed"][0]["result_sha256"],
                         json.loads(index.read_bytes())["completed"][0]["result_sha256"])

    def test_abrupt_exit_before_first_job_marker(self):
        args = self.resume_args()
        script = """
import os, resume
original = resume.json.dump
def stop(value, handle, **kwargs):
    if value.get("schema") == "hamburg-umbra-job-1":
        handle.write('{"schema":"partial')
        handle.flush()
        os._exit(38)
    return original(value, handle, **kwargs)
resume.json.dump = stop
resume.cli(resume.resume, "test abrupt initialization")
"""
        call = subprocess.run([sys.executable, "-c", script, *args[2:]],
                              cwd=Path(__file__).parent, capture_output=True)
        self.assertEqual(call.returncode, 38, call.stderr)
        self.assertFalse((self.out / "job.json").exists())
        self.assertTrue((self.out / "job.lock").is_file())
        self.assertEqual(len(list(self.out.glob(".job-*/job.json"))), 1)
        self.assertEqual(self.resumed(args)["groups"], 1)

    def test_abrupt_exit_during_native_worker_blocks_rerun(self):
        start = self.root / "child-started"
        release = self.root / "release-child"
        finish = self.root / "child-finished"
        source = self.runner.read_text().replace(
            "tmp = Path(tmp)", """tmp = Path(tmp)
import os, time
directory = Path(modeldir)
if not (directory / 'release-child').exists():
    (directory / 'child-started').write_text(str(os.getpid()))
    deadline = time.monotonic() + 15
    while not (directory / 'release-child').exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert (directory / 'release-child').exists()
    (directory / 'child-finished').touch()
    sys.exit(0)""")
        self.runner.write_text(source)
        self.pin_bundle()
        args = self.resume_args()

        def wait(path):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if path.exists() and (path != start or path.stat().st_size):
                    return
                time.sleep(0.01)
            self.fail(f"synthetic worker did not report {path.name}")

        with (self.root / "worker.log").open("w+b") as log:
            launcher = subprocess.Popen(args, stdout=log, stderr=log)
            try:
                wait(start)
                launcher.kill()
                self.assertEqual(launcher.wait(timeout=10), -signal.SIGKILL)
                os.kill(int(start.read_text()), 0)
                guard = self.out / "in-flight.json"
                state = json.loads(guard.read_bytes())
                scratch = Path(state["scratch"])
                self.assertTrue(scratch.joinpath("frames.json").is_file())
                report = self.resumed(args, ok=False, called=False)
                self.assertIn("Umbra may still be running", report["error"])
                self.assertFalse(finish.exists())
                self.assertEqual(json.loads(guard.read_bytes()), state)
                self.assertTrue(scratch.exists())
            finally:
                release.touch()
                if launcher.poll() is None:
                    launcher.kill()
                    launcher.wait(timeout=10)
        wait(finish)
        self.assertTrue(guard.exists())  # Exit does not clear a stale record.
        self.resumed(args, ok=False, called=False)
        # Controlled fixture: the child promises it will now exit without
        # rendering any frames. Emulate the documented operator recovery.
        guard.rename(self.out / "in-flight.fixture.json")
        self.assertEqual(self.resumed(args)["groups"], 1)

    def test_corrupt_or_partial_output(self):
        args = self.resume_args()
        self.resumed(args)
        dest = self.out / "vsr/sample"
        image = dest / "rgba/p0/r0/0000.png"
        original = image.read_bytes()
        image.write_bytes(b"bad")
        self.assertEqual(self.resumed(args)["reused"], 0)
        self.assertEqual(image.read_bytes(), original)
        (dest / "result.json").unlink()
        (dest / "other").write_text("keep")
        self.assertEqual(self.resumed(args)["reused"], 0)
        self.assertEqual(next(self.out.glob(".rejected-*/sample/other")).read_text(), "keep")
        (dest / "result.json").write_text("broken")
        self.assertEqual(self.resumed(args)["reused"], 0)

    def test_mismatched_recipe_not_reused_even_with_updated_index(self):
        args = self.resume_args()
        self.resumed(args)
        result = self.out / "vsr/sample/result.json"
        receipt = json.loads(result.read_bytes())
        receipt["recipe"]["weight_sha256"] = "0"*64
        index = self.out / "inventory.json"
        state = json.loads(index.read_bytes())
        state["completed"][0]["result_sha256"] = write(result, receipt)
        write(index, state)
        self.assertEqual(self.resumed(args)["reused"], 0)
        self.assertEqual(json.loads(result.read_bytes())["recipe"]["weight_sha256"], args[-1])

    def test_never_skip_verification_on_resume(self):
        args = self.resume_args()
        self.resumed(args)
        index = self.out / "inventory.json"
        original = index.read_bytes()
        for path in (self.group / "export.json", self.group / "rgba/p0/r0/0000.png",
                     self.runner, self.manifest, self.root / WEIGHTS["vsr"]):
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            self.resumed(args, ok=False, called=False)
            path.write_bytes(before)
        self.resumed(self.resume_args("mosr"), ok=False, called=False)
        self.assertEqual(index.read_bytes(), original)

    def test_foreign_or_redirected_resume(self):
        args = self.resume_args()
        self.out.mkdir()
        foreign = self.out / "other"
        foreign.write_text("keep")
        self.resumed(args, ok=False, called=False)
        self.assertEqual(foreign.read_text(), "keep")
        foreign.unlink()
        self.resumed(args)
        image = self.out / "vsr/sample/rgba/p0/r0/0000.png"
        source = self.group / "rgba/p0/r0/0000.png"
        before = source.read_bytes()
        image.unlink()
        image.symlink_to(source)
        self.resumed(args, ok=False, called=False)
        self.assertEqual(source.read_bytes(), before)
        self.assertTrue(image.is_symlink())


if __name__ == "__main__":
    unittest.main()
