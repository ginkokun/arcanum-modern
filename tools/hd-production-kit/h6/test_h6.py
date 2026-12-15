"""Synthetic runner double, no trained weights or game data."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import h6

FIXTURE = """
from pathlib import Path
import sys
from PIL import Image
folder = Path(sys.argv[1]) / 'sample/rgba/p0/r0'
folder.mkdir(parents=True)
for i in range(3):
    Image.new('RGBA', (8+i, 7), (i, 0, 0, 30*i)).save(folder / f'{i:04d}.png')
"""

DOUBLE = """
import argparse, hashlib, json, os
from pathlib import Path
from PIL import Image
import models
p = argparse.ArgumentParser()
p.add_argument('mode')
p.add_argument('source', type=Path)
p.add_argument('out', type=Path)
p.add_argument('--weights', type=Path)
p.add_argument('--device')
a = p.parse_args()
assert (a.mode, a.device, os.environ['CUDA_VISIBLE_DEVICES']) == ('onnx', 'cpu', '-1')
assert (a.weights.parent / json.loads(a.weights.read_text())['gameup']['path']).read_bytes() == b'double'
if os.name == 'nt' and Path('env').exists():
    import onnxruntime, numpy, scipy
    assert 'CPUExecutionProvider' in onnxruntime.get_available_providers()
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
frames = []
for f in sorted(a.source.rglob('*.png')):
    output = a.out / 'gameup' / f.relative_to(a.source)
    output.parent.mkdir(exist_ok=True, parents=True)
    with Image.open(f) as im:
        im.resize((im.width*2, im.height*2), Image.Resampling.NEAREST).save(output)
    frames.append(dict(path=f.relative_to(a.source / 'sample').as_posix(), sha256=digest(output),
                       input_sha256=digest(f)))
pin = digest(a.weights.parent / 'candidate.onnx')
stamp = a.out / 'gameup/sample/result.json'
recipe = dict(model='gameup', device='cpu', provider='CPUExecutionProvider', weight_sha256=pin)
stamp.write_text(json.dumps(dict(schema='hamburg-result-1', recipe=recipe, frames=frames)))
entry = dict(model='gameup', group='sample', count=3, weight_sha256=pin, reused=False,
             result_sha256=digest(stamp))
record = dict(schema='hamburg-infer-1', completed=[entry], failed=[], pending=[])
(a.out / 'inventory.json').write_text(json.dumps(record))
"""


class TestH6(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.root = self.parent / "arcanum-h6"
        runner = self.parent / "h4 runner"
        runner.mkdir()
        (runner / "fixture.py").write_text(FIXTURE)
        (runner / "infer.py").write_text(DOUBLE)
        (runner / "models.py").write_text("import os\n")
        model = self.parent / "test.onnx"
        model.write_bytes(b"double")
        self.args = SimpleNamespace(model=model, model_sha256=h6.digest(model),
                                    runner=runner, runner_sha256=h6.runner_pin(runner))

    def cli(self, *args, status=0):
        proc = subprocess.run([sys.executable, "-I", "-B", HERE / "h6.py", *args],
                              capture_output=True, text=True, timeout=1000)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        return [json.loads(line) for line in proc.stdout.splitlines()]

    def install(self, error=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), patch.object(h6, "provision", return_value=sys.executable):
            with self.assertRaises(error) if error else contextlib.nullcontext():
                h6.install(self.root, self.args)
        return [json.loads(line) for line in buf.getvalue().splitlines()]

    def uninstall(self, pin, status=0):
        return self.cli("uninstall", "--parent", self.parent,
                        "--receipt-sha256", pin, status=status)[-1]

    def test_roundtrip(self):
        args = self.args
        pin = self.cli("fingerprint", "--runner", args.runner)[0]["runner_sha256"]
        self.assertEqual(pin, args.runner_sha256)
        if os.name == "nt" and os.getenv("H6_TEST_WHEELS") == "1":
            receipt, result = self.cli("install", "--parent", self.parent,
                                       "--runner", args.runner, "--runner-sha256", pin,
                                       "--model", args.model, "--model-sha256", args.model_sha256)
        else:
            receipt, result = self.install()
        self.assertEqual((result["event"], result["frames"], result["cuda"]),
                         ("sequence_verified", 3, "not_run"))
        self.assertEqual(len(result["output_sha256"]), 3)
        pin = receipt["receipt_sha256"]
        self.assertEqual(self.uninstall(pin)["paths_left"], [])
        self.assertFalse(self.root.exists())
        self.assertEqual(h6.digest(args.model), args.model_sha256)
        self.assertEqual(h6.runner_pin(args.runner), args.runner_sha256)
        self.uninstall(pin, 2)

    def test_refuse_drift_and_foreign_paths_before_deletion(self):
        pin = self.install()[0]["receipt_sha256"]
        self.uninstall("0" * 64, 2)
        self.install(FileExistsError)
        copy = self.parent / "other" / self.root.name
        shutil.copytree(self.root, copy)
        self.cli("uninstall", "--parent", copy.parent, "--receipt-sha256", pin, status=2)
        self.assertTrue((copy / h6.RECEIPT).is_file())
        foreign = self.root / "foreign"
        foreign.mkdir()
        self.uninstall(pin, 2)
        foreign.rmdir()
        os.link(self.args.model, foreign)
        self.uninstall(pin, 2)
        foreign.unlink()
        if os.name == "nt":
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", foreign, self.args.runner],
                           check=True, stdout=subprocess.DEVNULL)
            self.uninstall(pin, 2)
            foreign.rmdir()
        else:
            foreign.symlink_to(self.args.runner)
            self.uninstall(pin, 2)
            foreign.unlink()
        (self.root / "candidate.onnx").write_bytes(b"change")
        self.uninstall(pin, 2)
        self.assertTrue((self.root / "fixture.py").exists())
        self.assertEqual(h6.runner_pin(self.args.runner), self.args.runner_sha256)

    def test_failed_install_keeps_cleanup_receipt(self):
        self.args.model_sha256 = "0" * 64
        receipt, = self.install(h6.Problem)
        self.uninstall(receipt["receipt_sha256"])
        self.args.runner_sha256 = "1" * 64
        self.assertEqual(self.install(h6.Problem), [])
        self.assertFalse(self.root.exists())

    def test_fail_closed(self):
        for appendix in ("raise SystemExit(4)", "output.unlink()", "output.write_bytes(b'bad')",
                         "stamp.write_bytes(b'bad')",
                         "record['failed']=[1]; (a.out / 'inventory.json').write_text(json.dumps(record))"):
            with self.subTest(appendix=appendix):
                (self.args.runner / "infer.py").write_text(DOUBLE + appendix)
                self.args.runner_sha256 = h6.runner_pin(self.args.runner)
                receipt, = self.install(h6.Problem)
                self.uninstall(receipt["receipt_sha256"])


if __name__ == "__main__":
    unittest.main()
