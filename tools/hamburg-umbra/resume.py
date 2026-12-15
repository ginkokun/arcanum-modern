"""Resume a single Umbra recipe by complete H2 group. Use the same arguments on restart."""
import json
import os
from pathlib import Path
import tempfile

from PIL import Image

from run import child, cli, file_sha, inventory, prepare, render_group, require, sequences, sha, write
from runtime import plain


def lock(handle):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def snapshot(out, jobs, done, failed=None):
    state = dict(schema="hamburg-infer-1", completed=[done[k] for k in jobs if k in done],
                 failed=[jobs[failed]] if failed else [],
                 pending=[jobs[k] for k in jobs if k not in done and k != failed])
    with tempfile.TemporaryDirectory(dir=out, prefix=".snapshot-") as tmp:
        path = Path(tmp) / "inventory.json"
        write(path, state)
        path.replace(out / "inventory.json")


def inputs(group, job):
    raw = child(group, "export.json").read_bytes()
    require(sha(raw) == job["export_sha256"], f"{group.name}: H2 export changed")
    meta = json.loads(raw)
    for _, _, seq in sequences(meta):
        for rel, digest, _ in seq:
            require(file_sha(child(group, rel)) == digest, f"{group.name}: source mismatch: {rel}")
    return meta


def verified(dest, job, meta, recipe, entry):
    # Reject redirected trees; a plain but damaged group can be regenerated.
    files = inventory(dest)
    if entry is None or "result.json" not in files:
        return None
    raw = (dest / "result.json").read_bytes()
    if sha(raw) != entry["result_sha256"]:
        return None
    result = json.loads(raw)
    if (result["schema"] != "hamburg-result-1" or result["recipe"] != recipe or
            result["source_sha256"] != meta["source_sha256"] or
            any(result[k] != job[k] for k in ("group", "model", "export_sha256"))):
        return None
    rows = result["frames"]
    expected = [(rel, digest, f) for _, _, seq in sequences(meta) for rel, digest, f in seq]
    seconds = result["seconds_per_frame"]
    if (type(seconds) not in (int, float) or not 0 <= seconds < float("inf") or
            len(rows) != len(expected) or result["count"] != len(expected) or
            set(files) != {"result.json", *(rel for rel, _, _ in expected)}):
        return None
    for row, (rel, digest, f) in zip(rows, expected):
        size = tuple(2 * n for n in f["logical_size"])
        if (row["path"] != rel or row["input_sha256"] != digest or
                row["anchor"] != f["anchor"] or row["offset"] != f["offset"] or
                (row["width"], row["height"]) != size or file_sha(dest / rel) != row["sha256"]):
            return None
        with Image.open(dest / rel) as image:
            if image.format != "PNG" or image.mode != "RGBA" or image.size != size or image.n_frames != 1:
                return None
            image.load()
    return dict(group=job["group"], model=job["model"], count=len(rows),
                seconds_per_frame=result["seconds_per_frame"], result_sha256=sha(raw))


def resume(args):
    root, out = args.input.resolve(strict=True), args.output.absolute()
    require(".." not in out.parts, "use an output without parent traversal")
    for path in (*reversed(out.parents), out):
        if os.path.lexists(path):
            plain(path, want_directory=True)
    groups, weight, recipe = prepare(args, root, out)
    require(not out.is_relative_to(root) and not any(
        p.is_relative_to(out) for p in (root, args.models, args.runner, args.runtime_manifest.resolve())),
        "keep inputs, models and runtime outside OUT; OUT cannot be inside INPUT")
    require(len({g.name.casefold() for g in groups}) == len(groups), "ambiguous group names")
    recipe["code"]["resume.py"] = file_sha(Path(__file__))
    jobs = {g.name: dict(group=g.name, model=args.mode, weight_sha256=args.weight_sha256,
                         export_sha256=file_sha(child(g, "export.json"))) for g in groups}
    plan = dict(schema="hamburg-umbra-job-1", recipe=recipe, jobs=jobs)
    out.mkdir(parents=True, exist_ok=True)
    marker, index, mode = out / "job.json", out / "inventory.json", out / args.mode
    if not os.path.lexists(marker):
        require(not any(out.iterdir()), "OUT must be empty or a matching job")
        with marker.open("x", encoding="utf-8") as handle:
            json.dump(plan, handle, sort_keys=True)
    plain(marker)
    with marker.open("r+b") as handle:
        lock(handle)
        require(json.load(handle) == plan, "input or recipe changed; choose a fresh OUT")
        mode.mkdir(exist_ok=True)
        plain(mode, want_directory=True)
        require(all(p.name in jobs for p in mode.iterdir()), "unexpected output group")
        previous = {}
        if os.path.lexists(index):
            plain(index)
            state = json.loads(index.read_bytes())
            require(state["schema"] == "hamburg-infer-1", "unknown inventory; check OUT")
            previous = {row["group"]: row for row in state["completed"]}
            recorded = [row["group"] for key in ("completed", "failed", "pending") for row in state[key]]
            require(len(recorded) == len(jobs) and set(recorded) == jobs.keys(),
                    "ambiguous inventory; check OUT")
        else:
            require(not any(mode.iterdir()), "missing inventory; check OUT")
        done = {}
        for group in groups:
            key = group.name
            dest = mode / key
            if os.path.lexists(dest):
                entry = verified(dest, jobs[key], inputs(group, jobs[key]), recipe, previous.get(key))
                if entry:
                    done[key] = dict(entry, reused=True)
        snapshot(out, jobs, done)
        for group in groups:
            key = group.name
            if key in done:
                continue
            try:
                with tempfile.TemporaryDirectory(dir=out, prefix=".stage-") as tmp:
                    staged = Path(tmp) / key
                    row = render_group(args, group, staged, recipe)
                    entry = verified(staged, jobs[key], inputs(group, jobs[key]), recipe, row)
                    require(entry, f"{key}: output verification failed")
                    require(args.runtime_snapshot == inventory(args.runner.parent), "runtime changed")
                    require(file_sha(weight) == args.weight_sha256, "weight changed")
                    dest = mode / key
                    if os.path.lexists(dest):
                        # Preserve everything we did not create in this attempt.
                        dest.rename(Path(tempfile.mkdtemp(dir=out, prefix=".rejected-")) / key)
                    staged.rename(dest)
            except Exception:
                snapshot(out, jobs, done, failed=key)
                raise
            done[key] = dict(entry, reused=False)
            snapshot(out, jobs, done)
        print(json.dumps(dict(event="completed", groups=len(done), model=args.mode,
                              reused=sum(row["reused"] for row in done.values()))))


if __name__ == "__main__":
    cli(resume, __doc__)
