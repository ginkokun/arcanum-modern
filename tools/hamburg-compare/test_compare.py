"""Synthetic tests through the public H7 CLI. Set H7_CHROME for browser smoke."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, PngImagePlugin

SCRIPT = Path(__file__).with_name("compare.py")
MODELS = ["amber-secret", "azure-secret"]


class BlindComparison(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        base = Path(work.name)
        self.exports, self.results, self.out = base / "exports", base / "results", base / "review"
        self.group("private-creature", 8, [0, 3], 3)
        self.group("private-static", 1, [1], 1)
        self.group("private-wave", 1, [0], 35)
        self.first = self.results / MODELS[0] / "private-creature/rgba/p0/r0/0000.png"

    def group(self, name, rotations, palettes, count):
        group = self.exports / name
        group.mkdir(parents=True)
        frames = []
        for r in range(rotations):
            for n in range(count):
                frames.append(dict(rotation=r, frame=n, logical_size=[32+n, 20], anchor=[n, 8]))
                for p in palettes:
                    for m, model in enumerate(MODELS):
                        path = self.results / model / name / f"rgba/p{p}/r{r}/{n:04d}.png"
                        path.parent.mkdir(parents=True, exist_ok=True)
                        info = PngImagePlugin.PngInfo()
                        info.add_text("Comment", model)
                        Image.new("RGBA", (64+2*n, 40), (m*128, n*6, p*70, 220)).save(path, pnginfo=info)
        meta = dict(schema="arc-hd-export-1", complete=True, rotations=rotations, palettes=palettes,
                    frames_per_rotation=count, fps=8, frames=frames[::-1], private=MODELS)
        (group / "export.json").write_text(json.dumps(meta))

    def build(self, success=True):
        result = subprocess.run([sys.executable, "-B", SCRIPT, "--exports", self.exports,
                                 "--results", self.results, "--out", self.out],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        if not success:
            self.assertFalse(json.loads(result.stderr)["ok"])
            self.assertFalse((self.out / "comparison.html").exists())
            return
        return json.loads(result.stdout)

    def test_blind_complete(self):
        report = self.build()
        self.assertEqual((report["sequences"], report["frames_per_candidate"]), (18, 84))
        key = json.loads((self.out / "reveal.json").read_bytes())
        page = (self.out / "comparison.html").read_bytes()
        self.assertEqual(report["html_sha256"], hashlib.sha256(page).hexdigest())
        self.assertEqual(key["html_sha256"], report["html_sha256"])
        self.assertCountEqual(key["candidates"].values(), MODELS)
        self.assertCountEqual(key["candidates"], ["A", "B"])
        for secret in [*MODELS, "private-", "0000.png"]:
            self.assertNotIn(secret, page.decode())
        clips = json.loads(page.split(b"const clips = ")[1].split(b";\n", 1)[0])
        self.assertEqual(len(clips), 18)
        for clip in clips:
            for n, frame in enumerate(clip["frames"]):
                self.assertEqual(len(frame["images"]), 2)
                for label, src in zip("AB", frame["images"]):
                    png = base64.b64decode(src.removeprefix("data:image/png;base64,"))
                    with Image.open(io.BytesIO(png)) as image:
                        self.assertFalse(image.info)
                        model = MODELS.index(key["candidates"][label])
                        self.assertEqual(image.getpixel((0, 0)), (model*128, n*6, clip["p"]*70, 220))

    def test_missing_everywhere(self):
        for model in MODELS:
            (self.results / model / self.first.relative_to(self.results / MODELS[0])).unlink()
        self.build(False)

    def test_extra(self):
        self.first.with_name("0004.png").write_bytes(self.first.read_bytes())
        self.build(False)

    def test_wrong_size(self):
        Image.new("RGBA", (63, 40)).save(self.first)
        self.build(False)

    def test_corrupt_png(self):
        self.first.write_bytes(self.first.read_bytes()[:50])
        self.build(False)

    def test_duplicate_export_frame(self):
        path = self.exports / "private-creature/export.json"
        meta = json.loads(path.read_bytes())
        meta["frames"][0] = meta["frames"][1]
        path.write_text(json.dumps(meta))
        self.build(False)

    def test_existing_directory(self):
        self.out.mkdir()
        key = self.out / "reveal.json"
        key.write_text("keep")
        self.build(False)
        self.assertEqual(key.read_text(), "keep")

    @unittest.skipUnless(os.environ.get("H7_CHROME"), "Set H7_CHROME for browser test")
    def test_browser(self):
        self.build()
        page = self.out / "comparison.html"
        # Test-only assertion code, appended after the unmodified player.
        with page.open("a", encoding="utf-8") as file:
            file.write("""<script>
            const initial = document.querySelector("img").src;
            setTimeout(() => {
              play.click();
              if (timer || initial === document.querySelector("img").src) return;
              document.querySelector('article button').click();
              const scales = [...document.images].map(i => parseFloat(i.style.width));
              if (scales.length !== 3 || scales[0]*4 !== scales[1]*3 ||
                  scales[2] !== scales[0]*2) return;
              step.click();
              all.click();
              if (document.images.length !== 2) return;
              select.selectedIndex = 16;
              select.onchange();
              if (!play.disabled) return;
              setTimeout(() => {
                if ([...document.images].every(i => i.naturalWidth === 64))
                  document.title = 'PASS';
              }, 300);
            }, 200);
            </script>""")
        run = subprocess.run([os.environ["H7_CHROME"], "--headless", "--disable-gpu",
                              "--user-data-dir=" + str(self.out / "profile"),
                              "--virtual-time-budget=1500", "--dump-dom", page.as_uri()],
                             capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(b"<title>PASS</title>", run.stdout[:1500], run.stderr)


if __name__ == "__main__":
    unittest.main()
