"""Offline v1 pilot controller. One local agent and one private job per work root."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys

KIT = Path(__file__).absolute().parent
WIN = os.name == "nt"
OPTIONS = ("preflight", "build", "resume", "verify", "export", "cleanup")
MARKER = ".hd-job"
INDEX = "inventory.json"


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}, sort_keys=True), flush=True)


class Problem(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Problem(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def inspect(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT, "remove links or junctions")
    directory = stat.S_ISDIR(info.st_mode)
    require(directory or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            "use separate regular files and directories only")
    return directory


def local(path):
    require(".." not in path.parts and not (path.drive and not path.is_absolute()),
            "use direct local paths, no parent traversal")
    path = path.absolute()
    if WIN:
        require(len(path.drive) == 2 and all(":" not in s and s == s.rstrip(" .")
                                             for s in path.parts[1:]), "use local drive paths")
    require(path != path.parent, "do not use filesystem roots")
    for parent in reversed(path.parents):
        require(inspect(parent), "create the parent directory first")
    if os.path.lexists(path):
        inspect(path)
    return path.resolve()


def files(root):
    require(inspect(root), "expected a private directory")
    for child in root.iterdir():
        if inspect(child):
            yield from files(child)
        else:
            yield child


def check_bundle(pin):
    require(digest(KIT / "kit.lock") == pin, "restore the pinned kit.lock")
    lock = json.loads((KIT / "kit.lock").read_bytes())
    require(lock["platform"] == ("win-x64" if WIN else "host-test")
            and (lock["recipe"], lock["scale"], lock["weights"]) == ("nearest", 2, []),
            "wrong host or recipe; reassemble for this platform")
    actual = {p.relative_to(KIT).as_posix(): digest(p) for p in files(KIT) if p != KIT / "kit.lock"}
    require(actual == lock["files"], "bundle changed; restore the original files")
    if WIN:
        os_version = sys.getwindowsversion()
        supported = os_version.build >= 22000 or (os_version.product_type == 3 and os_version.build == 20348)
        require(supported and sys.maxsize > 2**32
                and sys.version_info[:3] == (3, 12, 10)
                and Path(sys.executable).resolve() == KIT.resolve() / "runtime/python.exe",
                "launch hd-kit.cmd on Windows 11 x64 with its embedded Python")


def cuda_probe():
    # Probe driver's API, never infer recipe support or change the driver.
    if not WIN:
        return {"status": "not-windows"}
    try:
        lib = ctypes.WinDLL("nvcuda.dll", winmode=0x800)  # System32 only
        version, memory, device = ctypes.c_int(), ctypes.c_size_t(), ctypes.c_int()
        for func, args in [(lib.cuInit, (0,)), (lib.cuDriverGetVersion, (ctypes.byref(version),)),
                           (lib.cuDeviceGet, (ctypes.byref(device), 0)),
                           (lib.cuDeviceTotalMem_v2, (ctypes.byref(memory), device))]:
            status = func(*args)
            if status:
                return {"status": "driver-error", "code": status}
        return {"status": "detected", "driver_api": version.value, "device0_mib": memory.value >> 20}
    except (OSError, AttributeError):
        return {"status": "unavailable"}


def invoke(operation, store, args, version):
    cmd = [sys.executable, "-I", "-B", KIT / "arc-hd.py", operation, store,
           args.input, "Arcanum", "nearest", args.spec, "--owned-local"]
    result = subprocess.run(cmd, capture_output=True, timeout=1800)
    require(result.returncode == 0 and result.stdout.strip() == version.encode(),
            f"{operation} failed; check source witnesses, disk and receipts before retry")
    return result.stderr.count(b"reuse ")


def exact(root, expected):
    require({p.relative_to(root).as_posix() for p in files(root)} == expected
            and {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()}
            == {str(parent.as_posix()) for f in expected for parent in Path(f).parents if parent != Path(".")},
            "unexpected or missing files; inspect the private job, do not clean")


def run(args):
    kit, args.input, args.spec, work = map(local, (KIT, args.input, args.spec, args.work))
    out = local(args.out) if args.out else None
    paths = [kit, args.input, args.spec, work] + ([out] if out else [])
    for i, p in enumerate(paths):
        for other in paths[:i]:
            require(not (p.is_relative_to(other) or other.is_relative_to(p)),
                    "use disjoint input, spec, work, kit and export paths")
    check_bundle(args.lock_sha256)
    require(not WIN or str(args.input).isascii(), "use ASCII input paths for the native scanner")
    require(not inspect(args.spec) and args.spec.stat().st_size <= 1 << 20, "check SPEC (max 1 MiB)")
    for _ in files(args.input):
        pass  # refuse redirected source components before launching the planner
    command = args.command
    if command in ("preflight", "build"):
        require(not work.exists(), "choose a new work root")
    if command == "export":
        require(not out.exists(), "export to a new directory")
    builder = runpy.run_path(str(KIT / "arc-hd.py"))
    target, _, required = builder["plan"](args.input, "Arcanum", "nearest", args.spec,
                                              scanner_stderr=subprocess.PIPE)
    version = hashlib.sha256(encode(target)).hexdigest()
    free = shutil.disk_usage(work.parent).free
    groups = target["groups"]
    metadata = dict(version=version, lock_sha256=args.lock_sha256, spec_sha256=digest(args.spec),
                    recipe="nearest", backend="cpu", weights=[], groups=groups,
                    recipe_sha256=hashlib.sha256(encode({k: v for k, v in target.items() if k != "groups"})).hexdigest())
    emit("planned", **metadata, images=sum(n for _, n in groups), free_bytes=free,
         required_bytes=required + (17 << 20), cuda=cuda_probe() if command == "preflight" else None)
    if command in ("preflight", "build", "resume"):
        require(free >= required + (17 << 20), "insufficient workspace; move to a larger disk")
    if command == "preflight":
        return

    marker = encode(dict(metadata, work=str(work), source=str(args.input)))
    store = work / "cache"
    if command == "build":
        work.mkdir()
        (work / MARKER).write_bytes(marker)
    exported_only = command == "verify" and out and not work.exists()
    if exported_only:
        store = out / "cache"
        require(not inspect(out / INDEX), "missing export inventory")
    else:
        require(not inspect(work / MARKER) and (work / MARKER).read_bytes() == marker,
                "job identity changed; use a new work root")
    for _ in files(store.parent):
        pass
    require(not os.path.lexists(store / "active"), "never use an activated store")
    if command in ("build", "resume"):
        emit("building", version=version, pending_verification=[k for k, _ in groups])
        reused = invoke("build", store, args, version)
        emit("built", reused_groups=reused, version=version)

    invoke("verify", store, args, version)
    names = {".arc-hd-store", version + ".json", version + "/manifest.json"}
    names.update(version + "/" + builder["name"](key, i) for key, n in groups for i in range(n))
    expected = {"cache/" + n for n in names}
    exact(store.parent, expected | ({INDEX} if exported_only else {MARKER}))
    emit("verified", version=version, complete_groups=len(groups))
    if not out:
        return
    index = encode(dict(metadata, completed=[key for key, _ in groups], pending=[], failed=[],
                        files={name: digest(store.parent / name) for name in sorted(expected)}))
    if command == "export":
        require(shutil.disk_usage(out.parent).free >= required, "free disk space on export volume")
        out.mkdir()
        # Copy only the allowlist. Publish the completion receipt last.
        for name in sorted(expected):
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / name, out / name)
        invoke("verify", out / "cache", args, version)
        (out / INDEX).write_bytes(index)
    exact(out, expected | {INDEX})
    require((out / INDEX).read_bytes() == index and
            (exported_only or all(digest(out / n) == digest(work / n) for n in expected)),
            "invalid export; keep workspace and export to a fresh destination")
    emit("export_verified", version=version, inventory_sha256=digest(out / INDEX))
    if command == "cleanup":
        emit("cleanup", dry_run=not args.apply, files=len(expected) + 1)
        if args.apply:
            for name in sorted(expected):
                (work / name).unlink()
            (store / version / "images").rmdir()
            (store / version).rmdir()
            store.rmdir()
            (work / MARKER).unlink()
            work.rmdir()


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("invalid arguments; see --help")


def main():
    if sys.argv[1:2] == ["cuda-smoke"]:
        gpu = Parser(prog="hd-kit.cmd cuda-smoke", allow_abbrev=False,
                     description="Optional synthetic GPU check only. No fallback or game inputs.")
        gpu.add_argument("--lock-sha256", required=True, help="trusted kit pin")
        gpu.add_argument("--driver-sha256", required=True, help="approved System32 nvcuda.dll pin")
        args = gpu.parse_args(sys.argv[2:])
        local(KIT)
        check_bundle(args.lock_sha256)
        pin = args.driver_sha256.lower()
        require(len(pin) == 64 and not set(pin) - set("0123456789abcdef"),
                "provide the trusted SHA-256 of the installed NVIDIA driver DLL")
        result = runpy.run_path(str(KIT / "cuda_smoke.py"))["smoke"](pin)
        if "error" in result:
            emit("error", command="cuda-smoke", **result)
            sys.exit(2)
        emit("ok", command="cuda-smoke", **result)
        return
    parser = Parser(description=__doc__, allow_abbrev=False,
                    epilog="Separate GPU execution test: cuda-smoke --help")
    parser.add_argument("command", choices=OPTIONS)
    for name in ("input", "spec", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--out", type=Path, help="export directory; required for export and cleanup")
    parser.add_argument("--lock-sha256", required=True, help="trusted SHA-256 from assembly")
    parser.add_argument("--owned-local", action="store_true", required=True)
    parser.add_argument("--apply", action="store_true", help="apply cleanup; default dry run")
    args = parser.parse_args()
    require(not args.apply or args.command == "cleanup", "--apply is only for cleanup")
    require(args.command not in ("export", "cleanup") or args.out, "supply --out")
    require(not args.out or args.command in ("export", "verify", "cleanup"),
            "--out is only for export, verify or cleanup")
    run(args)
    emit("ok", command=args.command)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never echo native argv, paths or source contents into a shared log.
        message = {Problem: str(exc), ValueError: "check SPEC, selected resources and pilot budgets", FileExistsError: "choose a fresh destination",
                   FileNotFoundError: "restore missing inputs, receipt or dependencies",
                   subprocess.CalledProcessError: "check selected ART paths and independent witnesses",
                   subprocess.TimeoutExpired: "reduce the batch and retry in a fresh job"}
        emit("error", error=message.get(type(exc), "inspect the private job and pinned inputs"),
             kind=type(exc).__name__)
        sys.exit(2)
