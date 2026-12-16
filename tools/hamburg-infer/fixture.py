"""Generate a small synthetic H2-compatible group. No weights or game data."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image


def fixture(root, name="sample", rotations=1, palettes=(0,), count=3):
    group = root / name
    group.mkdir(parents=True)
    frames, files = [], []
    for r in range(rotations):
        for i in range(count):
            w, h = 64 + i, 65 + r
            pixel = bytes((x + 2 * y + 3 * i + r) % 8 for y in range(h) for x in range(w))
            index = Image.frombytes("L", (w, h), pixel)
            cell = f"r{r}/{i:04d}.png"
            row = dict(rotation=r, frame=i, logical_size=[w, h], anchor=[12 + i, 31],
                       offset=[0, 0], index_image="index/" + cell, rgba_images={}, rgba_sha256={})
            for p in (None, *palettes):
                if p is None:
                    rel, image = row["index_image"], index
                else:
                    rel = row["rgba_images"][str(p)] = f"rgba/p{p}/" + cell
                    image = Image.new("RGBA", (w, h))
                    image.putdata([(30*j, p*40, 13*j, 255 if j else 0) for j in pixel])
                path = group / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path)
                files.append(rel)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if p is None:
                    row["index_sha256"] = digest
                else:
                    row["rgba_sha256"][str(p)] = digest
            frames.append(row)
    data = dict(schema="arc-hd-export-1", complete=True, runtime_verified=False,
                source_sha256=hashlib.sha256(json.dumps(frames).encode()).hexdigest(),
                rotations=rotations, frames_per_rotation=count, palettes=palettes,
                fps=10, frame_ms=100, action_frame=0, frames=frames, files=files)
    (group / "export.json").write_text(json.dumps(data), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    fixture(parser.parse_args().input)
    print(json.dumps({"group": "sample", "count": 3}))
