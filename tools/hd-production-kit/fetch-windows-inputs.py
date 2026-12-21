"""Fetch the two pinned Windows assembly inputs for CI, without extracting them."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile

ASSEMBLY = runpy.run_path(str(Path(__file__).with_name("assemble.py")))
ARCHIVES = (
    ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
     "python.zip", ASSEMBLY["PYTHON"]),
    ("https://zlib.net/fossils/zlib-1.3.1.tar.gz", "zlib.tar.gz", ASSEMBLY["ZLIB"]),
)
ATTEMPTS = 3


class FetchError(RuntimeError):
    pass


def https_fetch(url, dest):
    subprocess.run(["curl.exe", "-fsS", "--proto", "=https", "--max-time", "90",
                    "--remove-on-error", url, "-o", str(dest)], check=True)


def fetch_archive(url, output, pin, transfer=https_fetch):
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        candidate = Path(scratch) / "download"
        for _ in range(ATTEMPTS):
            candidate.unlink(missing_ok=True)
            try:
                transfer(url, candidate)
                digest = hashlib.sha256()
                with candidate.open("rb") as data:
                    for block in iter(lambda: data.read(128 * 1024), b""):
                        digest.update(block)
                verified = digest.hexdigest() == pin
            except (OSError, subprocess.CalledProcessError):
                continue
            if verified:
                candidate.replace(output)
                return
    raise FetchError(f"{output.name}: expected pinned SHA-256 after {ATTEMPTS} attempts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path, help="new CI scratch directory")
    args = parser.parse_args()
    try:
        # A concurrent or previous result must not substitute for these downloads.
        args.dest.mkdir()
        for url, name, pin in ARCHIVES:
            fetch_archive(url, args.dest / name, pin)
    except (OSError, FetchError) as error:
        parser.exit(1, f"Windows input download failed: {error}\n")


if __name__ == "__main__":
    main()
