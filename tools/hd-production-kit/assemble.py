"""Assemble from verified local inputs; no package managers or downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import zipfile

PYTHON = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
ZLIB = "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23"
src = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assemble():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path, help="WorldEd CMake build directory")
    cli.add_argument("dest", type=Path, help="new, private bundle path")
    cli.add_argument("--python-zip", type=Path, required=os.name == "nt")
    cli.add_argument("--zlib-source", type=Path, required=os.name == "nt")
    args = cli.parse_args()
    dest = args.dest
    windows = os.name == "nt"
    if windows and (digest(args.python_zip) != PYTHON or digest(args.zlib_source) != ZLIB):
        cli.error("wrong dependency hash; restore pinned Python and zlib archives")
    dest.mkdir()
    if windows:
        import tarfile
        with zipfile.ZipFile(args.python_zip) as archive:
            archive.extractall(dest / "runtime")  # exact pinned bytes only
        with tarfile.open(args.zlib_source) as archive:
            (dest / "zlib-license.txt").write_bytes(archive.extractfile("zlib-1.3.1/LICENSE").read())
        shutil.copyfile(src / "hd-kit.cmd", dest / "hd-kit.cmd")
        for native in ("arc-hd.exe", "arc-hd-reader.dll"):
            shutil.copyfile(args.build / "Release" / native, dest / native)
    else:
        for native in ("arc-hd", "libarc-hd-reader.so"):
            shutil.copy(args.build / native, dest / native)
    shutil.copyfile(args.build / "arc-hd.py", dest / "arc-hd.py")
    shutil.copyfile(src / "kit.py", dest / "kit.py")
    shutil.copyfile(src / "smoke.py", dest / "smoke.py")
    shutil.copyfile(src / "cuda_smoke.py", dest / "cuda_smoke.py")
    lock = dict(format=1, recipe="nearest", scale=2, weights=[],
                dependencies={"python-3.12.10-embed-amd64.zip": PYTHON,
                              "zlib-1.3.1.tar.gz": ZLIB} if windows else {},
                platform="win-x64" if windows else "host-test",
                files={p.relative_to(dest).as_posix(): digest(p)
                       for p in dest.rglob("*") if p.is_file()})
    receipt = dest / "kit.lock"
    receipt.write_bytes(json.dumps(lock, sort_keys=True).encode())
    print(json.dumps({"lock_sha256": digest(receipt), "platform": lock["platform"]}))


if __name__ == "__main__":
    assemble()
