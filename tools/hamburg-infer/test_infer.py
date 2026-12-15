"""Synthetic tests only. Never fetch model weights or read the installation."""
import argparse
import contextlib
import io
import importlib.util
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
from PIL import Image

import infer
import models
from fixture import fixture


def graph(dims=(1, "h", "w")):
    """A weightless identity-centre nearest-resize graph with the GameUp I/O contract."""
    from onnx import TensorProto as T, helper as h
    network = h.make_graph([
        h.make_node("Gather", ["x", "channels"], ["centre"], axis=1),
        h.make_node("Resize", ["centre", "", "scales"], ["y"], mode="nearest",
                    coordinate_transformation_mode="asymmetric", nearest_mode="floor")],
        "fixture", [h.make_tensor_value_info("x", T.FLOAT, [dims[0], 15, *dims[1:]])],
        [h.make_tensor_value_info("y", T.FLOAT, [dims[0], 3, "h2", "w2"])],
        [h.make_tensor("channels", T.INT64, [3], [6, 7, 8]),
         h.make_tensor("scales", T.FLOAT, [4], [1, 1, 2, 2])])
    return h.make_model(network, opset_imports=[h.make_opsetid("", 17)], ir_version=9).SerializeToString()


class TestCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src, self.out = self.root / "input", self.root / "output"
        self.cfg = self.root / "weights.json"

    def cli(self, backend="nearest", *extra, code=0):
        result = subprocess.run([sys.executable, "-B", infer.__file__, backend, self.src, self.out,
                                 *extra], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def inventory(self):
        return infer.read(self.out / "inventory.json")

    def verify_pixels(self, name):
        dest = self.out / name / "sample"
        proof = infer.read(dest / "result.json")
        self.assertGreater(proof["seconds_per_frame"], 0)
        self.assertEqual(proof["count"], len(proof["frames"]))
        for row in proof["frames"]:
            self.assertEqual(row["sha256"], models.sha((dest / row["path"]).read_bytes()))
            with Image.open(self.src / "sample" / row["path"]) as image:
                expected = np.array(image.resize((image.width*2, image.height*2), Image.Resampling.NEAREST))
            with Image.open(dest / row["path"]) as actual:
                np.testing.assert_array_equal(np.array(actual), expected)
        return proof

    def test_control_cli_and_corruption(self):
        fixture(self.src, rotations=8, palettes=(0, 3))
        self.assertEqual(self.cli()[0]["count"], 48)
        proof = self.verify_pixels("nearest")
        self.assertEqual([f["path"] for f in proof["frames"]],
                         [f"rgba/p{p}/r{r}/{i:04d}.png" for p in (0, 3) for r in range(8) for i in range(3)])
        self.assertTrue(self.cli()[0]["reused"])
        (self.out / "nearest/sample/rgba/p0/r0/0000.png").write_bytes(b"bad")
        self.assertFalse(self.cli()[0]["reused"])
        self.verify_pixels("nearest")

    def test_interruption_and_resume(self):
        fixture(self.src, "a")
        fixture(self.src, "b")
        args = argparse.Namespace(input=self.src, output=self.out, backend="nearest",
                                  device="cpu", model=None)
        original = models.render
        calls = []

        def interrupt(*args):
            calls.append(1)
            if len(calls) == 5:
                raise KeyboardInterrupt
            return original(*args)

        with patch.object(models, "render", interrupt), self.assertRaises(KeyboardInterrupt), \
                contextlib.redirect_stdout(io.StringIO()):
            infer.run(args)
        first = self.inventory()
        self.assertEqual([j["group"] for j in first["pending"]], ["b"])
        self.assertFalse((self.out / "nearest/b/result.json").exists())
        self.assertEqual([r["reused"] for r in self.cli()[:-1]], [True, False])
        self.assertEqual(self.inventory()["completed"][0]["result_sha256"],
                         first["completed"][0]["result_sha256"])
        self.assertEqual(self.inventory()["pending"], [])

    def test_missing_and_malformed_receipts_and_wrong_identity(self):
        fixture(self.src, "a")
        fixture(self.src, "b")
        self.cli()
        good = self.out / "nearest/a/result.json"
        other = self.out / "nearest/b/result.json"
        originals = good.read_bytes(), good.stat().st_mtime_ns
        for invalid in (None, b'{"group":', b'\xff', b'{"schema":"hamburg-result-1"}', b'[]'):
            with self.subTest(invalid=invalid):
                if invalid is None:
                    other.unlink()
                else:
                    other.write_bytes(invalid)
                self.assertEqual([r["reused"] for r in self.cli()[:-1]], [True, False])
                self.assertEqual((good.read_bytes(), good.stat().st_mtime_ns), originals)
        proof = infer.read(other)
        proof["source_sha256"] = "9" * 64
        infer.write(other, proof)
        expected = other.read_bytes(), other.stat().st_mtime_ns
        self.assertIn("recipe changed", self.cli(code=1)[1]["error"])
        self.assertEqual((other.read_bytes(), other.stat().st_mtime_ns), expected)
        self.assertEqual((good.read_bytes(), good.stat().st_mtime_ns), originals)
        # Input identity is also bound to the job if its result cannot be read.
        other.unlink()
        source = self.src / "b/export.json"
        export = infer.read(source)
        export["source_sha256"] = "9" * 64
        infer.write(source, export)
        self.assertIn("different job", self.cli(code=2)[0]["error"])
        self.assertFalse(other.exists())
        self.assertEqual((good.read_bytes(), good.stat().st_mtime_ns), originals)

    @unittest.skipIf(os.name == "nt", "Windows symlinks require special privileges")
    def test_reject_output_symlinks_before_writing(self):
        fixture(self.src)
        target = self.root / "untouched"
        target.mkdir()
        link = self.root / "redirect"
        link.symlink_to(target, target_is_directory=True)
        for out in (link, link / "nested"):
            with self.subTest(out=out):
                self.out = out
                self.assertIn("link", self.cli(code=2)[0]["error"])
                self.assertEqual(list(target.iterdir()), [])

    def test_check_output_reparse_before_mkdir(self):
        redirected = self.root / "junction"
        redirected.mkdir()
        original = Path.lstat

        def reparse(path, **kwargs):
            if path == redirected:
                return SimpleNamespace(st_mode=0o040755, st_file_attributes=0x400)
            return original(path, **kwargs)

        with patch.object(Path, "lstat", reparse):
            with self.assertRaisesRegex(ValueError, "link"):
                infer.output_root(redirected / "absent")
        self.assertEqual(list(redirected.iterdir()), [])

    def test_cuda_host_tag_required_and_bound_to_job(self):
        fixture(self.src)
        infer.write(self.cfg, {"gameup": {"path": "unused", "sha256": "1"*64}})
        args = ("--weights", self.cfg, "--device", "cuda")
        self.assertIn("--cuda-tag", self.cli("onnx", *args, code=2)[0]["error"])
        self.assertFalse(self.out.exists())
        self.cli("onnx", *args, "--cuda-tag", "synthetic-1", code=1)
        self.assertIn("different job", self.cli("onnx", *args, "--cuda-tag", "synthetic-2", code=2)[0]["error"])

    def test_export_mutation_after_plan_is_not_committed(self):
        fixture(self.src, "a")
        fixture(self.src, "b")
        changed = self.src / "b/export.json"
        expected = models.sha(changed.read_bytes())
        changed_data = infer.read(changed)
        changed_data["source_sha256"] = "9" * 64
        adapter = models.adapter

        def mutate(*args):
            infer.write(changed, changed_data)
            return adapter(*args)

        args = argparse.Namespace(input=self.src, output=self.out, backend="nearest",
                                  device="cpu", model=None)
        with patch.object(models, "adapter", mutate), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(infer.run(args), 1)
        self.assertEqual([j["group"] for j in self.inventory()["completed"]], ["a"])
        failure, = self.inventory()["failed"]
        self.assertEqual(failure["export_sha256"], expected)
        self.assertIn("changed after planning", failure["error"])
        self.assertFalse((self.out / "nearest/b").exists())
        self.assertEqual(infer.read(self.out / "job.json")["exports"]["b"], expected)
        self.assertIn("different job", self.cli(code=2)[0]["error"])

    def test_bad_group_stays_out(self):
        fixture(self.src, "a")
        fixture(self.src, "b")
        (self.src / "a/rgba/p0/r0/0000.png").write_bytes(b"bad")
        self.cli(code=1)
        self.assertEqual([j["group"] for j in self.inventory()["failed"]], ["a"])
        self.assertEqual([j["group"] for j in self.inventory()["completed"]], ["b"])
        self.assertFalse((self.out / "nearest/a/result.json").exists())

    def test_wrong_order_and_overlap(self):
        fixture(self.src)
        path = self.src / "sample/export.json"
        data = infer.read(path)
        data["frames"].reverse()
        infer.write(path, data)
        self.assertIn("order", self.cli(code=1)[0]["error"])
        self.out = self.src / "nested"
        self.cli(code=2)
        self.assertFalse(self.out.exists())

    def test_onnx_cli(self):
        fixture(self.src)
        digest = infer.write(self.root / "test.onnx", graph())
        infer.write(self.cfg, {"gameup": {"path": "test.onnx", "sha256": digest}})
        self.cli("onnx", "--weights", self.cfg)
        recipe = self.verify_pixels("gameup")["recipe"]
        self.assertEqual(recipe["provider"], "CPUExecutionProvider")
        self.assertEqual(recipe["weight_sha256"], digest)
        self.assertEqual(recipe["parameters"]["window"], 5)
        (self.root / "test.onnx").write_bytes(b"changed")
        self.assertIn("SHA-256", self.cli("onnx", "--weights", self.cfg, code=1)[0]["error"])

    def test_onnx_cuda_fixed_shape_sessions(self):
        """CUDA path logic on CPU ORT: CUDAExecutionProvider is swapped for CPU, so
        this checks session options, fixed shapes and lifecycle, not CUDA kernels."""
        import onnxruntime as ort
        fixture(self.src)
        digest = infer.write(self.root / "test.onnx", graph(models.FIXED_DIMS))
        infer.write(self.cfg, {"gameup": {"path": "test.onnx", "sha256": digest}})
        real, cuda = ort.InferenceSession, "CUDAExecutionProvider"
        made, live = [], []
        fail_next = False

        class NodeArg:
            # Model ORT Python's reference_internal ownership: metadata can
            # retain the session after the runner drops its direct reference.
            def __init__(self, owner, node):
                self.owner = owner
                self.name, self.type, self.shape = node.name, node.type, node.shape

        class Session:
            def __init__(self, data, sess_options, providers, *, enable_fallback=True):
                test.assertEqual(live, [], "previous session must be released first")
                test.assertIs(enable_fallback, False)
                if fail_next:
                    raise RuntimeError("synthetic CUDA out of memory")
                (name, options), = providers
                test.assertEqual((name, options), (cuda, {"device_id": "0", "use_tf32": "0"}))
                test.assertEqual(sess_options.get_session_config_entry("session.disable_cpu_ep_fallback"), "1")
                test.assertEqual(sess_options.graph_optimization_level, ort.GraphOptimizationLevel.ORT_ENABLE_ALL)
                # The CPU stand-in rejects disabled CPU fallback; overrides are kept.
                sess_options.add_session_config_entry("session.disable_cpu_ep_fallback", "0")
                self.inner = real(data, sess_options=sess_options, providers=["CPUExecutionProvider"])
                made.append(tuple(self.inner.get_inputs()[0].shape[2:]))
                live.append(id(self))

            def __del__(self):
                if id(self) in live:
                    live.remove(id(self))

            def get_providers(self):
                return [cuda]

            def get_provider_options(self):
                return {cuda: {"device_id": "0", "use_tf32": "0"}}

            def get_inputs(self):
                return [NodeArg(self, node) for node in self.inner.get_inputs()]

            def get_outputs(self):
                return [NodeArg(self, node) for node in self.inner.get_outputs()]

            def __getattr__(self, name):
                return getattr(self.inner, name)

        test = self
        args = SimpleNamespace(backend="onnx", device="cuda", cuda_tag="synthetic-fixed", input=self.src,
                               model=None, output=self.out, weights=self.cfg)
        with patch.object(ort, "get_available_providers", lambda: [cuda, "CPUExecutionProvider"]), \
                patch.object(ort, "InferenceSession", Session), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(infer.run(args), 0)
        recipe = self.verify_pixels("gameup")["recipe"]
        self.assertEqual((recipe["provider"], recipe["onnx_session"]), (cuda, "fixed-shape per HxW"))
        self.assertEqual(made[0], (64, 64))
        self.assertGreater(len(made), 1, "fixture should exercise a shape change")
        self.assertTrue(all(a != b for a, b in zip(made, made[1:])), "one session per consecutive shape")
        self.assertTrue(all(h % 64 == 0 and w % 64 == 0 for h, w in made))
        # Symbolic dims not named batch_size/height/width cannot be fixed: fail before any group.
        with patch.object(ort, "get_available_providers", lambda: [cuda]), \
                patch.object(ort, "InferenceSession", Session):
            with self.assertRaisesRegex(ValueError, "fixed 64x64 shape not applied"):
                models.temporal(graph(), "cuda", {})
            predictor = models.temporal(graph(models.FIXED_DIMS), "cuda", {})
            self.assertEqual(len(live), 1)
            other_shape = np.zeros((1, 15, 64, 128), dtype=np.float32)
            fail_next = True
            with self.assertRaisesRegex(RuntimeError, "synthetic CUDA out of memory"):
                predictor(other_shape)
            self.assertEqual(live, [], "constructor failure must not retain old session")
            fail_next = False
            self.assertEqual(predictor(other_shape).shape, (1, 3, 128, 256))

    def test_onnx_cuda_constructor_failure_is_jsonl_without_retry(self):
        import onnxruntime as ort
        fixture(self.src)
        digest = infer.write(self.root / "test.onnx", graph(models.FIXED_DIMS))
        infer.write(self.cfg, {"gameup": {"path": "test.onnx", "sha256": digest}})
        attempts = []
        cuda = "CUDAExecutionProvider"

        def fail(_session, providers, provider_options, *args, **kwargs):
            attempts.append(providers)
            raise RuntimeError("synthetic CUDA out of memory")

        args = SimpleNamespace(backend="onnx", device="cuda", cuda_tag="synthetic-failure",
                               input=self.src, model=None, output=self.out, weights=self.cfg)
        output = io.StringIO()
        with patch.object(ort, "get_available_providers", lambda: [cuda, "CPUExecutionProvider"]), \
                patch.object(ort.InferenceSession, "_create_inference_session", fail), \
                contextlib.redirect_stdout(output):
            self.assertEqual(infer.run(args), 1)

        self.assertEqual(attempts, [[(cuda, {"device_id": "0", "use_tf32": "0"})]])
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([event["event"] for event in events], ["model_failed", "summary"])
        self.assertIn("synthetic CUDA out of memory", events[0]["error"])
        self.assertFalse((self.out / "gameup/sample").exists())
        self.assertEqual(len(self.inventory()["failed"]), 1)

    def test_three_spatial_candidates(self):
        fixture(self.src)
        names = models.CANDIDATES["spandrel"]
        digest = infer.write(self.root / "synthetic.pth", b"no real weights")
        infer.write(self.cfg, {m: {"path": "synthetic.pth", "sha256": digest} for m in names})

        def spatial(data, suffix, scale, device, recipe):
            recipe.update(precision="float32")
            return lambda x: x.repeat(scale, axis=2).repeat(scale, axis=3)

        args = argparse.Namespace(input=self.src, output=self.out, backend="spandrel",
                                  device="cpu", weights=self.cfg, model=None)
        with patch.object(models, "spatial", spatial), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(infer.run(args), 0)
        self.assertEqual([x["model"] for x in self.inventory()["completed"]], list(names))
        for name in names:
            recipe = self.verify_pixels(name)["recipe"]
            self.assertEqual(recipe["parameters"]["native_scale"], 4 if name == "lollypop" else 2)

    @unittest.skipUnless(importlib.util.find_spec("spandrel"), "optional spatial CPU integration")
    def test_spandrel_cli(self):
        import torch
        from spandrel.architectures.Compact import Compact
        fixture(self.src)
        config = {}
        for name in models.CANDIDATES["spandrel"]:
            scale = 4 if name == "lollypop" else 2
            net = Compact(num_feat=4, num_conv=1, upscale=scale)
            # Zero residual gives exact nearest output; no downloaded weights.
            tensors = {k: torch.zeros_like(v) for k, v in net.state_dict().items()}
            path = self.root / (name + ".pth")
            torch.save({"params_ema": tensors}, path)
            config[name] = dict(path=path.name, sha256=models.sha(path.read_bytes()))
        infer.write(self.cfg, config)
        self.cli("spandrel", "--weights", self.cfg)
        for name in config:
            self.assertEqual(self.verify_pixels(name)["recipe"]["architecture"], "Compact")

    def test_window_edges_and_anchor(self):
        cells = [dict(anchor=[-i, 1], logical_size=[8, 8]) for i in range(3)]
        images = [np.full((8, 8, 4), 255, dtype=np.uint8) for _ in cells]
        for i, image in enumerate(images):
            image[:, :, 0] = 30 + i
            image[1, 4-i, 1] = 0

        def inspect(batch):
            np.testing.assert_array_equal(np.rint(batch[0, ::3, 0, 4]*255), [30, 30, 30, 31, 32])
            np.testing.assert_array_equal(batch[0, 1::3, 1, 4], np.zeros(5))
            return batch[:, 6:9].repeat(2, axis=2).repeat(2, axis=3)

        recipe = {"parameters": {"window": 5, "native_scale": 2}}
        result = models.render(recipe, inspect, cells, images.__getitem__, 0)
        np.testing.assert_array_equal(result, models.nearest(images[0]))

    def test_invalid_predictions(self):
        for value in (np.zeros((1, 3, 1, 1)), np.full((1, 3, 2, 2), np.nan)):
            with self.assertRaises(ValueError):
                models.double_rgb(value, 1, 1, 2)
        np.testing.assert_array_equal(models.padded_rgb(np.zeros((2, 3, 4))), np.zeros((2, 3, 3)))


if __name__ == "__main__":
    unittest.main()
