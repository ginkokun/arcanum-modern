"""Run one H4 comparison job, or resume it with exactly the same arguments."""
import argparse
import io
import json
import os
import re
import stat
import tempfile
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin

import models
from models import require, sha


def read(path):
    return json.loads(path.read_bytes())


def emit(**event):
    print(json.dumps(event, sort_keys=True), flush=True)


def plain(path):
    # Reject redirected outputs, including Windows junctions.
    info = path.lstat()
    require(not path.is_symlink() and not (getattr(info, "st_file_attributes", 0)
                                          & stat.FILE_ATTRIBUTE_REPARSE_POINT), "link in job tree")
    return path


def existing(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    plain(path)
    return True


def output_root(path):
    # Inspect before resolve(): resolving would hide the redirects we reject.
    path = path.absolute()
    require(".." not in path.parts, "use an OUT path without parent traversal")
    for item in (*reversed(path.parents), path):
        if existing(item):
            require(item.is_dir(), "OUT path component is not a directory")
    return path.resolve()


def local(root, rel, create=False):
    path = root
    for part in Path(rel).parts[:-1]:
        path = path / part
        if create:
            path.mkdir(exist_ok=True)
        plain(path)
    target = path / Path(rel).name
    existing(target)
    return target


def write(path, data):
    if not isinstance(data, bytes):
        data = (json.dumps(data, sort_keys=True, allow_nan=False) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".partial") as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return sha(data)


def lock(f):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def parse_export(group):
    raw = plain(group / "export.json").read_bytes()
    meta = json.loads(raw)
    require(meta["schema"] == "arc-hd-export-1" and meta["complete"] is True, "incomplete H2 export")
    require(re.fullmatch("[0-9a-f]{64}", meta["source_sha256"]), "bad source SHA-256")
    nr, nf, slots = meta["rotations"], meta["frames_per_rotation"], meta["palettes"]
    require(type(nr) is int and type(nf) is int and 1 <= nr <= 8 and 1 <= nf <= 4096
            and len(meta["frames"]) == nr*nf, "incomplete rotations or frames")
    require(slots and len(set(slots)) == len(slots)
            and all(type(p) is int and 0 <= p <= 3 for p in slots), "invalid palette slots")
    paths = []
    for n, cell in enumerate(meta["frames"]):
        r, i = divmod(n, nf)
        require((cell["rotation"], cell["frame"]) == (r, i), "frame order mismatch")
        w, h = cell["logical_size"]
        x, y = cell["anchor"]
        require(all(type(t) is int for t in (w, h, x, y)) and w > 0 and h > 0, "invalid geometry")
        names = {str(p): f"rgba/p{p}/r{r}/{i:04d}.png" for p in slots}
        require(cell["rgba_images"] == names and set(cell["rgba_sha256"]) == set(names),
                "bad RGBA paths or palette count")
        for p, rel in names.items():
            require(sha(local(group, rel).read_bytes()) == cell["rgba_sha256"][p],
                    f"{rel}: input SHA-256 mismatch; check export")
            paths.append(rel)
    require({p.relative_to(group).as_posix() for p in (group / "rgba").rglob("*.png")} == set(paths),
            "unexpected RGBA image count")
    return meta, sha(raw)


def sequence(group, cells, palette, output, recipe, predict):
    @lru_cache(maxsize=5)
    def load(i):
        cell = cells[i]
        rel = cell["rgba_images"][palette]
        data = local(group, rel).read_bytes()
        require(sha(data) == cell["rgba_sha256"][palette], f"{rel}: changed during run")
        with Image.open(io.BytesIO(data)) as image:
            require(image.format == "PNG" and image.mode == "RGBA" and not image.is_animated
                    and list(image.size) == cell["logical_size"], f"{rel}: wrong input format or size")
            return np.array(image)

    for i, cell in enumerate(cells):
        rel = cell["rgba_images"][palette]
        start = time.perf_counter()
        result = models.render(recipe, predict, cells, load, i)
        target = local(output, rel, create=True)
        png = io.BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add(b"sRGB", b"\x00")
        Image.fromarray(result).save(png, format="PNG", pnginfo=metadata)
        digest = write(target, png.getvalue())
        seconds = time.perf_counter() - start
        yield dict(path=rel, width=result.shape[1], height=result.shape[0],
                   input_sha256=cell["rgba_sha256"][palette], sha256=digest,
                   seconds=seconds, png_bytes=len(png.getvalue()))


def verify(meta, output, receipt):
    records = receipt["frames"]
    expected = []
    for p in map(str, meta["palettes"]):
        for cell in meta["frames"]:
            rel = cell["rgba_images"][p]
            record = records[len(expected)]
            w, h = cell["logical_size"]
            data = local(output, rel).read_bytes()
            require(record["path"] == rel and record["sha256"] == sha(data)
                    and record["input_sha256"] == cell["rgba_sha256"][p]
                    and (record["width"], record["height"]) == (2*w, 2*h),
                    f"{rel}: output metadata or hash mismatch")
            with Image.open(io.BytesIO(data)) as image:
                require(image.mode == "RGBA" and image.size == (2*w, 2*h), "wrong output size")
                image.load()
            expected.append(rel)
    require(len(records) == len(expected) == receipt["count"] and
            {p.relative_to(output).as_posix() for p in output.rglob("*.png")} == set(expected),
            "output count mismatch; check for foreign files")


def receipt_identity(value):
    """Recognize well-formed provenance, independently of its output images."""
    keys = ("schema", "group", "model", "source_sha256", "export_sha256", "recipe")
    if not isinstance(value, dict) or not all(k in value for k in keys):
        return None
    if isinstance(value["schema"], str) and value["schema"].startswith("hamburg-result-"):
        require(value["schema"] == "hamburg-result-1", "unknown result schema; use a fresh OUT")
    else:
        return None
    recipe = value["recipe"]
    if not (isinstance(value["group"], str) and isinstance(value["model"], str)
            and all(isinstance(value[k], str) and re.fullmatch("[0-9a-f]{64}", value[k])
                    for k in ("source_sha256", "export_sha256"))
            and isinstance(recipe, dict)
            and recipe.get("model") == value["model"]
            and isinstance(recipe.get("parameters"), dict)
            and recipe.get("device") in ("cpu", "cuda")
            and isinstance(recipe.get("precision"), str)):
        return None
    return {k: value[k] for k in keys}


def process(group, dest, recipe, predict, job):
    meta, digest = parse_export(group)
    require(digest == job["export_sha256"], "H2 export changed after planning; use a fresh OUT")
    receipt = dict(schema="hamburg-result-1", group=group.name, model=recipe["model"],
                   source_sha256=meta["source_sha256"], export_sha256=digest, recipe=recipe)
    dest.mkdir(exist_ok=True)
    stamp = plain(dest) / "result.json"
    if existing(stamp):
        require(stamp.is_file(), "result receipt is not a regular file")
        raw = stamp.read_bytes()
        try:
            previous = json.loads(raw)
        except (ValueError, UnicodeError):
            previous = None
        identity = receipt_identity(previous)
        if identity:
            require(identity == receipt, "input or recipe changed; use a fresh OUT")
            try:
                verify(meta, dest, previous)
                seconds = previous["seconds_per_frame"]
                require(type(seconds) in (float, int) and 0 <= seconds < float("inf"),
                        "invalid receipt timing")
            except (ValueError, KeyError, IndexError, TypeError, OSError):
                pass
            else:
                return dict(reused=True, count=previous["count"], result_sha256=sha(raw),
                            seconds_per_frame=seconds)
        # This is no longer a completed group. Drop its stale commit marker
        # before regenerating, so a failed recovery cannot appear complete.
        stamp.unlink()

    frames = []
    nf = meta["frames_per_rotation"]
    for p in map(str, meta["palettes"]):
        for i in range(0, len(meta["frames"]), nf):
            frames.extend(sequence(group, meta["frames"][i:i+nf], p, dest, recipe, predict))
    mean = sum(f["seconds"] for f in frames) / len(frames)
    receipt.update(count=len(frames), seconds_per_frame=mean, frames=frames)
    verify(meta, dest, receipt)
    return dict(reused=False, count=len(frames), result_sha256=write(stamp, receipt),
                seconds_per_frame=mean)


def run(args):
    src, dst = args.input.resolve(strict=True), output_root(args.output)
    cuda_tag = getattr(args, "cuda_tag", None)
    if args.device == "cuda":
        require(cuda_tag and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", cuda_tag),
                "CUDA needs --cuda-tag for this host and GPU; see README")
    else:
        require(cuda_tag is None, "--cuda-tag is for CUDA only")
    require(src.is_dir() and not dst.is_relative_to(src) and not src.is_relative_to(dst),
            "INPUT and OUT must be disjoint")
    groups = sorted(plain(p) for p in src.iterdir() if p.is_dir())
    require(groups and len({p.name.casefold() for p in groups}) == len(groups),
            "need distinct H2 group folders under INPUT")
    config, root = {}, None
    if args.backend != "nearest":
        require(args.weights, "supply --weights with the trusted H5 hashes")
        root = args.weights.resolve(strict=True).parent
        require(not root.is_relative_to(dst), "weights must not be in OUT")
        config = read(args.weights)
    names = models.CANDIDATES[args.backend]
    if args.model:
        require(args.model in names, "--model does not match backend")
        names = (args.model,)
    # Even a pending job has a link to the input's source and image hashes.
    exports = {}
    for group in groups:
        try:
            exports[group.name] = sha(plain(group / "export.json").read_bytes())
        except (OSError, ValueError):
            exports[group.name] = None  # Report the precise reason when this group runs.
    jobs = [dict(group=g.name, model=m, export_sha256=exports[g.name],
                 weight_sha256=config.get(m, {}).get("sha256")) for m in names for g in groups]
    plan = dict(schema="hamburg-job-1", backend=args.backend, device=args.device,
                groups=[g.name for g in groups], models=list(names), exports=exports,
                weights={m: config.get(m, {}).get("sha256") for m in names})
    if cuda_tag:
        plan["cuda_tag"] = cuda_tag
    dst.mkdir(parents=True, exist_ok=True)
    marker = dst / "job.json"
    if existing(marker):
        require(read(plain(marker)) == plan, "different job in OUT; choose a fresh directory")
    else:
        require(not any(dst.iterdir()), "OUT must be empty or a matching job")
        with marker.open("x", encoding="utf-8") as f:
            json.dump(plan, f)
    inventory = local(dst, "inventory.json")
    with plain(marker).open("r+b") as handle:
        lock(handle)
        done, errors = [], []

        def snapshot():
            write(inventory, dict(schema="hamburg-infer-1", completed=done, failed=errors,
                                  pending=jobs[len(done)+len(errors):]))

        snapshot()
        try:
            for model in names:
                dest = dst / model
                dest.mkdir(exist_ok=True)
                plain(dest)
                try:
                    recipe, predict = models.adapter(model, args.device, config, root)
                    if cuda_tag:
                        recipe["cuda_tag"] = cuda_tag
                except Exception as exc:
                    emit(event="model_failed", model=model, error=str(exc))
                    for group in groups:
                        errors.append(dict(**jobs[len(done)+len(errors)], error=str(exc)))
                    continue
                for group in groups:
                    job = jobs[len(done)+len(errors)]
                    try:
                        metrics = process(group, dest / group.name, recipe, predict, job)
                    except Exception as exc:
                        errors.append(dict(**job, error=f"{type(exc).__name__}: {exc}"))
                        emit(event="failed", **errors[-1])
                    else:
                        done.append(dict(**job, **metrics))
                        emit(event="completed", **done[-1])
                    if (len(done)+len(errors)) % 100 == 0:
                        snapshot()
                del predict
        finally:
            snapshot()
    emit(event="summary", completed=len(done), failed=len(errors), pending=0)
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=models.CANDIDATES)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--cuda-tag", help="unique non-private label for this CUDA host/GPU setup")
    parser.add_argument("--model", help="run just one named candidate in this backend")
    try:
        return run(parser.parse_args())
    except KeyboardInterrupt:
        emit(event="interrupted", action="rerun the same command")
        return 130
    except Exception as exc:
        emit(event="invalid", error=f"{type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
