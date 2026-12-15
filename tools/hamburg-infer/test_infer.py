"""Synthetic tests only. Never fetch model weights or read the installation."""
import argparse
import contextlib
import io
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import infer
import models
from fixture import fixture


def graph():
    """A weightless identity-centre nearest-resize graph with the GameUp I/O contract."""
    from onnx import TensorProto as T, helper as h
    network = h.make_graph([
        h.make_node("Gather", ["x", "channels"], ["centre"], axis=1),
        h.make_node("Resize", ["centre", "", "scales"], ["y"], mode="nearest",
                    coordinate_transformation_mode="asymmetric", nearest_mode="floor")],
        "fixture", [h.make_tensor_value_info("x", T.FLOAT, [1, 15, "h", "w"])],
        [h.make_tensor_value_info("y", T.FLOAT, [1, 3, "h2", "w2"])],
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
