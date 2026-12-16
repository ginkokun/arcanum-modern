"""Check H4's evidence with the private environment's PNG decoder."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image


def check(ok, expected):
    if not ok:
        raise ValueError(f"expected {expected}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root):
    out = root / "out"
    data = json.loads((out / "inventory.json").read_bytes())
    check(data["schema"] == "hamburg-infer-1" and data["pending"] == data["failed"] == [],
          "completed H4 run")
    entry, = data["completed"]
    check((entry["model"], entry["group"], entry["count"]) == ("gameup", "sample", 3),
          "one three-frame GameUp sequence")
    group = out / "gameup/sample"
    stamp = group / "result.json"
    check(not entry["reused"] and entry["result_sha256"] == digest(stamp), "fresh H4 receipt")
    receipt = json.loads(stamp.read_bytes())
    recipe = receipt["recipe"]
    check(receipt["schema"] == "hamburg-result-1" and recipe["model"] == "gameup"
          and recipe["device"] == "cpu" and recipe["provider"] == "CPUExecutionProvider"
          and recipe["weight_sha256"] == entry["weight_sha256"] == digest(root / "candidate.onnx"),
          "CPU ONNX recipe with pinned model")
    check(len(receipt["frames"]) == 3, "three results")
    source = root / "input/sample/rgba/p0/r0"
    target = out / "gameup/sample/rgba/p0/r0"
    names = [f"{i:04d}.png" for i in range(3)]
    for folder, sequence in ((root / "input/sample/rgba", source), (out, target)):
        check(sorted(folder.rglob("*.png")) == [sequence / n for n in names], "exact PNG set")
    hashes = []
    for name, row in zip(names, receipt["frames"]):
        check(row["path"] == f"rgba/p0/r0/{name}" and row["sha256"] == digest(target / name)
              and row["input_sha256"] == digest(source / name), "ordered input/output hashes")
        with Image.open(source / name) as frame, Image.open(target / name) as result:
            check(result.format == "PNG" and result.mode == frame.mode == "RGBA", "RGBA PNG")
            check(result.size == (2 * frame.width, 2 * frame.height), "2x dimensions")
            alpha = frame.getchannel("A").resize(result.size, Image.Resampling.NEAREST)
            check(result.getchannel("A").tobytes() == alpha.tobytes(), "aligned alpha")
            hashes.append(row['sha256'])
    return dict(model="gameup", frames=3, scale=2, output_sha256=hashes)


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]))))
