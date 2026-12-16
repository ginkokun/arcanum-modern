"""H3: H2 group folders -> 2x RGBA groups with pinned Gallean Umbra."""
import argparse
from contextlib import contextmanager
import hashlib
import io
from importlib.metadata import version
import os
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from PIL import Image

from runtime import digest as file_sha, inventory, PIN, runner_path, verify
WEIGHTS = {"vsr": "basicvsrpp-reds4.safetensors", "mosr": "mosr-aomr-2x.safetensors"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, obj):
    data = (json.dumps(obj, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    return sha(data)


def child(root, rel):
    path = root / rel
    require(path.resolve(strict=True) == path and path.is_file(), f"missing or redirected: {rel}")
    return path


def coords(pair):
    return (isinstance(pair, list) and len(pair) == 2 and
            all(type(n) is int and abs(n) <= 16384 for n in pair))


def sequences(meta):
    require(meta["schema"] == "arc-hd-export-1" and meta["complete"] is True and
            re.fullmatch("[a-f0-9]{64}", meta["source_sha256"]), "need complete H2 export")
    nr, nf, slots = meta["rotations"], meta["frames_per_rotation"], meta["palettes"]
    require(type(nr) is int and 1 <= nr <= 8 and type(nf) is int and 1 <= nf <= 10000 and
            len(meta["frames"]) == nr * nf and slots and len(set(slots)) == len(slots) and
            all(type(p) is int and 0 <= p < 4 for p in slots), "invalid sequence layout")
    for p in slots:
        for r in range(nr):
            seq = []
            for n in range(nf):
                f = meta["frames"][r * nf + n]
                rel = f"rgba/p{p}/r{r}/{n:04d}.png"
                require((f["rotation"], f["frame"]) == (r, n) and f["rgba_images"][str(p)] == rel and
                        coords(f["logical_size"]) and min(f["logical_size"]) > 0 and
                        coords(f["anchor"]) and coords(f["offset"]), f"invalid H2 frame {rel}")
                seq.append((rel, f["rgba_sha256"][str(p)], f))
            yield p, r, seq


def execute(args, work):
    # Do not let inherited injection/extra-dependency variables substitute bundle files.
    overrides = {"DOTNET_STARTUP_HOOKS", "DOTNET_ADDITIONAL_DEPS", "DOTNET_SHARED_STORE",
                 "LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT"}
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in overrides and not k.upper().startswith("DYLD_")}
    subprocess.run([args.runner, args.mode, args.device, args.models, work],
                   check=True, cwd=args.runner.parent, env=env)


@contextmanager
def scratch(parent, keep, prefix=None):
    work = Path(tempfile.mkdtemp(dir=parent, prefix=prefix))
    try:
        yield work
    finally:
        if not keep():
            shutil.rmtree(work)


def process(args, group, dest, seq, invoke, keep):
    start = time.monotonic()
    with scratch(dest, keep) as work:
        specs = []
        for i, (rel, digest, f) in enumerate(seq):
            raw = child(group, rel).read_bytes()
            require(sha(raw) == digest, f"source hash mismatch: {rel}")
            w, h = f["logical_size"]
            x, y = f["anchor"]
            with Image.open(io.BytesIO(raw)) as im:
                require(im.format == "PNG" and im.mode == "RGBA" and im.size == (w, h) and
                        im.n_frames == 1, f"expected single RGBA PNG: {rel}")
                (work / f"{i}.in").write_bytes(im.tobytes())
            specs.append(dict(W=w, H=h, X=x, Y=y))
        write(work / "frames.json", specs)
        require(args.runtime_snapshot == inventory(args.runner.parent), "runtime changed after verification")
        invoke(args, work)
        require(child(work, "completed").read_text() == "ok" and
                len(list(work.glob("*.out"))) == len(seq), "missing completion marker or wrong frame count")
        rows = []
        for i, (rel, digest, f) in enumerate(seq):
            w, h = (n * 2 for n in f["logical_size"])
            raw = child(work, f"{i}.out").read_bytes()
            require(len(raw) == w * h * 4, f"not 2x RGBA: {rel}")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            out = Image.frombytes("RGBA", (w, h), raw)
            out.save(target)
            rows.append(dict(path=rel, width=w, height=h, sha256=sha(target.read_bytes()),
                             input_sha256=digest, anchor=f["anchor"], offset=f["offset"]))
    seconds = time.monotonic() - start
    for row in rows:
        row["seconds"] = seconds / len(seq)
    return rows, seconds


def prepare(args, root, out):
    groups = sorted(root.iterdir())
    require(groups and all(g.is_dir() and g.resolve() == g for g in groups), "expected group directories")
    args.models = args.models.resolve(strict=True)
    weight = child(args.models, WEIGHTS[args.mode])
    require(file_sha(weight) == args.weight_sha256, "wrong safetensors SHA-256")
    args.runner = runner_path(args.runner)
    require(not out.is_relative_to(args.runner.parent), "output must be outside the runtime bundle")
    args.runtime_snapshot = verify(args.runner, args.device, args.runtime_manifest, args.runtime_sha256)
    vsr = args.mode == "vsr"
    recipe = dict(model=args.mode, weight_sha256=args.weight_sha256,
                  runtime_manifest_sha256=args.runtime_sha256, device=args.device,
                  precision="float32", umbra=PIN, pillow=version("Pillow"),
                  code={p.name: file_sha(p) for p in (Path(__file__), Path(__file__).with_name("runtime.py"))},
                  parameters=dict(scale=2, native_scale=4 if vsr else 2, tiling=False, batch=1,
                                  reduction="avg_pool2d(2)" if vsr else None,
                                  alpha="Umbra", palette="per-palette", alignment="negative anchor"))
    return groups, weight, recipe


def render_group(args, group, dest, recipe, invoke=execute, keep=lambda: False):
    receipt = child(group, "export.json").read_bytes()
    meta = json.loads(receipt)
    dest.mkdir(parents=True)
    frames, times = [], []
    for p, r, seq in sequences(meta):
        rows, seconds = process(args, group, dest, seq, invoke, keep)
        frames.extend(rows)
        timing = dict(palette=p, rotation=r, count=len(seq), seconds=seconds)
        times.append(timing)
        print(json.dumps(dict(event="sequence", model=args.mode, group=group.name, **timing)), flush=True)
    avg = sum(t["seconds"] for t in times) / len(frames)
    common = dict(group=group.name, model=args.mode, count=len(frames), seconds_per_frame=avg)
    result = dict(schema="hamburg-result-1", **common, source_sha256=meta["source_sha256"],
                  export_sha256=sha(receipt), recipe=recipe, frames=frames, sequences=times)
    return dict(**common, reused=False, result_sha256=write(dest / "result.json", result))


def run(args, invoke=execute):
    root, out = args.input.resolve(strict=True), args.output.resolve()
    require(root not in out.parents and out != root and not out.exists() and not args.output.is_symlink(),
            "choose a fresh output outside input")
    groups, weight, recipe = prepare(args, root, out)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp)
        completed = [render_group(args, group, stage / args.mode / group.name, recipe, invoke)
                     for group in groups]
        require(args.runtime_snapshot == inventory(args.runner.parent), "runtime changed during inference")
        require(file_sha(weight) == args.weight_sha256, "weight changed")
        write(stage / "inventory.json", dict(schema="hamburg-infer-1", completed=completed, pending=[], failed=[]))
        out.mkdir()
        for item in sorted(stage.iterdir(), key=lambda p: p.name == "inventory.json"):
            item.rename(out / item.name)
    print(json.dumps(dict(event="completed", groups=len(completed), model=args.mode)))


def cli(command, description):
    parser = argparse.ArgumentParser(description=description)
    for key in ("input", "output", "runner", "models", "runtime-manifest"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--weight-sha256", required=True)
    parser.add_argument("--runtime-sha256", required=True)
    parser.add_argument("--mode", choices=WEIGHTS, required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    try:
        command(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.CalledProcessError) as exc:
        print(json.dumps(dict(event="failed", error=str(exc))), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    cli(run, __doc__)
