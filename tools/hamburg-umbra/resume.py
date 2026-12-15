"""Resume a single Umbra recipe by complete H2 group. Use the same arguments on restart."""
import json
import os
import re
import socket
import subprocess
from pathlib import Path
import tempfile

from PIL import Image

from run import child, cli, execute, file_sha, inventory, prepare, render_group, require, scratch, sequences, sha
from runtime import plain


def lock(handle):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def sync_dir(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_json(path, value):
    # Publish only a fully written file, including at the first job creation.
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=f".{path.stem}-") as tmp:
        stage = Path(tmp) / path.name
        with stage.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        stage.replace(path)
        sync_dir(path.parent)


def initialization_scratch(path):
    if not re.fullmatch(r"\.job-[a-z0-9_]{8}", path.name):
        return False
    plain(path, want_directory=True)
    for entry in path.iterdir():
        if entry.name != "job.json":
            return False
        plain(entry)
    return True


def guarded_inference(record, args, work, group):
    # Record before spawning, not after: the parent can die during spawn. A
    # failed wait or interruption never authorizes clearing the record.
    atomic_json(record, dict(schema="hamburg-umbra-in-flight-1", launcher_pid=os.getpid(),
                             host=socket.gethostname(), runner=str(args.runner),
                             device=args.device, model=args.mode,
                             group=group, scratch=str(work)))
    try:
        execute(args, work)
    except subprocess.CalledProcessError:
        # subprocess.run has waited for this pinned native apphost to exit.
        record.unlink()
        sync_dir(record.parent)
        raise
    else:
        record.unlink()
        sync_dir(record.parent)


def snapshot(out, jobs, done, failed=None):
    state = dict(schema="hamburg-infer-1", completed=[done[k] for k in jobs if k in done],
                 failed=[jobs[failed]] if failed else [],
                 pending=[jobs[k] for k in jobs if k not in done and k != failed])
    atomic_json(out / "inventory.json", state)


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
    lockfile, active = out / "job.lock", out / "in-flight.json"
    if os.path.lexists(lockfile):
        plain(lockfile)
    elif not os.path.lexists(marker):
        require(not any(out.iterdir()), "OUT must be empty or a matching job")
    fd = os.open(lockfile, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as handle:
        lock(handle)
        require(not os.path.lexists(active),
                "in-flight.json remains; Umbra may still be running. Do not retry or clean up "
                "before verified shutdown; see the P1 recovery instructions")
        if os.path.lexists(marker):
            plain(marker)
            require(json.loads(marker.read_bytes()) == plan, "input or recipe changed; choose a fresh OUT")
        else:
            require(all(p == lockfile or initialization_scratch(p) for p in out.iterdir()),
                    "OUT must be empty or a matching job")
            atomic_json(marker, plan)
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
                def keep():
                    return os.path.lexists(active)

                def invoke(config, work):
                    guarded_inference(active, config, work, key)

                with scratch(out, keep, prefix=".stage-") as tmp:
                    staged = tmp / key
                    row = render_group(args, group, staged, recipe, invoke, keep)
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
