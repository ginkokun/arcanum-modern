"""Inventory an independently verified local Umbra build, or check its pinned receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

PIN = "230e97970caef0ae50ee9d366e1fc4aba1b3ce1e"
SCHEMA = "hamburg-umbra-runtime-1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plain(path, want_directory=False):
    st = path.lstat()
    require(not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT and
            path.resolve(strict=True) == path and
            (stat.S_ISDIR(st.st_mode) if want_directory else stat.S_ISREG(st.st_mode)),
            f"runtime path not a plain {'directory' if want_directory else 'file'}: {path.name}")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def walk_error(exc):
    raise exc


def inventory(root):
    plain(root, want_directory=True)
    found = {}
    seen = set()
    for folder, dirs, files in os.walk(root, onerror=walk_error):
        folder = Path(folder)
        for name in sorted(dirs + files):
            path = folder / name
            rel = path.relative_to(root).as_posix()
            require(rel.casefold() not in seen, f"ambiguous runtime path: {rel}")
            seen.add(rel.casefold())
            info = plain(path, want_directory=name in dirs)
            if name in files:
                found[rel] = info
    return found


def required_files(runner, device, found):
    require(set((runner.name, "UmbraFrames.dll", "Umbra.dll", "Gallean.Common.dll",
                 "TorchSharp.dll", "UmbraFrames.deps.json", "UmbraFrames.runtimeconfig.json"))
            <= set(found), "missing runtime executable, assembly or host configuration")
    if sys.platform == "win32":
        names = ("LibTorchSharp.dll", "torch_cpu.dll", "torch_cuda.dll")
    elif sys.platform == "darwin":
        names = ("libLibTorchSharp.dylib", "libtorch_cpu.dylib", "libtorch_cuda.dylib")
    else:
        names = ("libLibTorchSharp.so", "libtorch_cpu.so", "libtorch_cuda.so")
    for name in names[:2]:
        require(sum(Path(p).name.casefold() == name.casefold() for p in found) == 1,
                f"missing or ambiguous native runtime component: {name}")
    cuda = [p for p in found if Path(p).name.casefold() == names[2]]
    require(not cuda if device == "cpu" else cuda == [names[2]],
            f"{device} runtime must {'not contain' if device == 'cpu' else 'contain one adjacent'} "
            f"{names[2]}; no CPU fallback")


def runner_path(value):
    path = Path(os.path.abspath(value))
    plain(path)
    return path


def verify(runner, device, manifest, expected):
    manifest = Path(os.path.abspath(manifest))
    plain(manifest)
    require(not manifest.is_relative_to(runner.parent), "runtime manifest must be outside the bundle")
    data = manifest.read_bytes()
    require(re.fullmatch("[a-f0-9]{64}", expected) and hashlib.sha256(data).hexdigest() == expected,
            "runtime manifest SHA-256 mismatch; use the independently trusted pin")
    doc = json.loads(data)
    require(doc["schema"] == SCHEMA and doc["umbra"] == PIN and doc["device"] == device and
            doc["runner"] == runner.name, "runtime manifest does not describe the selected Umbra build/device")
    found = inventory(runner.parent)
    require(isinstance(doc["files"], dict) and doc["files"].keys() == found.keys(),
            "runtime files differ from trusted inventory")
    required_files(runner, device, found)
    for rel, pin in doc["files"].items():
        require(re.fullmatch("[a-f0-9]{64}", pin) and digest(runner.parent / rel) == pin,
                f"runtime SHA-256 mismatch: {rel}")
    require(found == inventory(runner.parent), "runtime changed during verification")
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    args = parser.parse_args()
    try:
        runner = runner_path(args.runner)
        found = inventory(runner.parent)
        required_files(runner, args.device, found)
        print(json.dumps(dict(schema=SCHEMA, umbra=PIN, device=args.device, runner=runner.name,
                              files={p: digest(runner.parent / p) for p in found}), sort_keys=True))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
