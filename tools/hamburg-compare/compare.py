"""Build a local blind comparison from H2 export receipts and 2x result folders."""
import argparse
import base64
import hashlib
import io
import json
import random
import string
import sys
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


def children(folder):
    entries = []
    for path in folder.iterdir():
        check(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
              f"Remove redirected entry: {path}")
        entries.append(path)
    return sorted(entries)


def folders(root):
    return [p for p in children(root) if p.is_dir()]


def images(root):
    for path in children(root):
        if path.is_dir():
            yield from images(path)
        elif path.suffix.lower() == ".png":
            check(path.is_file(), f"Not a file: {path}")
            yield path


def plain_png(path, size):
    from PIL import Image
    # Verify PNG integrity, then re-encode only pixels (no text, profile names or EXIF).
    with path.open("rb") as stream:
        header = stream.read(26)
        check(header[24:26] == b"\x08\x06", f"Expected RGBA8 PNG: {path}")
        check(header[16:24] == b"".join(n.to_bytes(4, "big") for n in size),
              f"Expected 2x size {size}: {path}")
        with Image.open(stream, formats=["PNG"]) as image:
            check(image.size == size, f"Expected 2x size {size}: {path}")
            check(not image.is_animated, f"Expected one frame per file: {path}")
            image.verify()
    with Image.open(path, formats=["PNG"]) as image:
        pixels = Image.frombytes("RGBA", size, image.tobytes())
    buf = io.BytesIO()
    pixels.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def integer(value, low, high):
    check(type(value) is int and low <= value <= high, f"Expected integer {low}..{high}")
    return value


def sequence(group, roots):
    receipt = group / "export.json"
    check(receipt in children(group) and receipt.is_file(), f"Missing export receipt: {receipt}")
    meta = json.loads(receipt.read_bytes())
    check(meta["schema"] == "arc-hd-export-1" and meta["complete"] is True,
          f"Need complete H2 export: {group}")
    count = integer(meta["frames_per_rotation"], 1, 4096)
    rotations = integer(meta["rotations"], 1, 8)
    fps = meta["fps"]
    check(type(fps) in (float, int) and 0 < fps <= 1000, "Invalid frame rate")
    palettes = [integer(p, 0, 3) for p in meta["palettes"]]
    check(palettes and len(set(palettes)) == len(palettes), "Missing or duplicate palettes")
    frames = {}
    for frame in meta["frames"]:
        r = integer(frame["rotation"], 0, rotations - 1)
        n = integer(frame["frame"], 0, count - 1)
        w, h = frame["logical_size"]
        x, y = frame["anchor"]
        check((r, n) not in frames, "Duplicate frame in export")
        frames[r, n] = (integer(w, 1, 4096), integer(h, 1, 4096),
                        integer(x, -32768, 32767), integer(y, -32768, 32767))
    check(len(frames) == rotations * count, f"Missing export frames: {group}")
    expected = {f"p{p}/r{r}/{n:04d}.png" for p in palettes for r, n in frames}
    for root in roots:
        check(root in folders(root.parent), f"Missing RGBA directory: {root}")
        actual = {f.relative_to(root).as_posix() for f in images(root)}
        if actual != expected:
            bad = min(actual ^ expected)
            raise ValueError(f"Missing or extra frame: {root / bad}")

    for p in palettes:
        for r in range(rotations):
            cells = []
            for n in range(count):
                w, h, x, y = frames[r, n]
                name = f"p{p}/r{r}/{n:04d}.png"
                data = [plain_png(root / name, (2 * w, 2 * h)) for root in roots]
                cells.append(dict(x=x, y=y, w=w, h=h, images=data))
            yield dict(p=p, r=r, fps=fps, frames=cells)


def build(exports, results, out):
    groups, candidates = folders(exports), folders(results)
    check(groups, "No export groups; provide the parent of the H2 group folders")
    check(2 <= len(candidates) <= 26, "Provide 2 to 26 candidate folders")
    random.SystemRandom().shuffle(candidates)
    for folder in candidates:
        check([p.name for p in folders(folder)] == [p.name for p in groups],
              f"Group folders do not match exports: {folder}")

    clips = []
    for index, group in enumerate(groups, 1):
        roots = [c / group.name / "rgba" for c in candidates]
        clips.extend(dict(group=index, **clip) for clip in sequence(group, roots))
    # No user strings reach the page: numbers, generated fields and PNG base64 only.
    template = Path(__file__).with_name("template.html").read_text(encoding="utf-8")
    page = template.replace("__CLIPS__", json.dumps(clips, separators=(",", ":"))).encode()
    key = dict(html_sha256=hashlib.sha256(page).hexdigest(),
               candidates=dict(zip(string.ascii_uppercase, (c.name for c in candidates))),
               groups={i: g.name for i, g in enumerate(groups, 1)})
    out.mkdir(mode=0o700)
    with (out / "reveal.json").open("x", encoding="utf-8") as file:
        json.dump(key, file, indent=2)
    with (out / "comparison.html").open("xb") as file:
        file.write(page)
    return dict(ok=True, groups=len(groups), candidates=len(candidates), sequences=len(clips),
                frames_per_candidate=sum(len(c["frames"]) for c in clips),
                html_sha256=key["html_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exports", required=True, type=Path, help="Parent of H2 group folders")
    cli.add_argument("--results", required=True, type=Path, help="Parent of 2x candidate folders")
    cli.add_argument("--out", required=True, type=Path, help="New private output directory")
    args = cli.parse_args()
    try:
        print(json.dumps(build(args.exports, args.results, args.out)))
    except (OSError, ValueError, TypeError, KeyError, ImportError, SyntaxError) as error:
        print(json.dumps(dict(ok=False, error=str(error))), file=sys.stderr)
        sys.exit(1)
