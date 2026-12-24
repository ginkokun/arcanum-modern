#!/usr/bin/env python3
"""Verify the worker object, native ownership, and process exit with blocked I/O."""
import argparse
import pathlib
import queue
import re
import subprocess
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]

def audit(build):
    cache = (build / "CMakeCache.txt").read_text()
    nm = re.search(r"^CMAKE_NM:[^=]+=(.+)$", cache, re.M).group(1).strip()
    objects = list((build / "CMakeFiles/movie-worker-audit.dir").rglob("modern_movie_worker.c.o"))
    objects += list((build / "CMakeFiles/movie-worker-audit.dir").rglob("modern_movie_worker.c.obj"))
    assert len(objects) == 1, objects
    undefined = subprocess.check_output([nm, "-u", str(objects[0])], text=True)
    assert not re.search(r"SDL_", undefined), undefined
    depfile = pathlib.Path(str(objects[0]) + ".d")
    if depfile.is_file():
        assert not re.search(r"(?i)(?:^|[/\\])SDL[^/\\]*\.h(?:\s|$)", depfile.read_text()), depfile
    # Compile audit target does not have SDL include dirs or link SDL. Check the
    # complete small application header chain as well, not just worker source.
    for name in ("modern_movie_worker.c", "modern_movie_worker.h", "modern_movie_file.h"):
        text = (ROOT / "source/src/ui" / name).read_text()
        assert not re.search(r'^\s*#\s*include[^\n]*SDL', text, re.M)
    # No project FFmpeg log callback or custom AVIO user data can reach SDL
    # from a native FFmpeg worker. Its interrupt callback is the atomic state.
    for filename in subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "source"], text=True).splitlines():
        path = ROOT / filename
        if path.suffix in (".c", ".h", ".inc"):
            text = path.read_text(errors="replace")
            assert not re.search(r"\b(av_log_set_callback|avio_alloc_context)\s*\(", text), path
    print("PASS: native worker object has no undefined SDL symbols; no SDL headers, FFmpeg log callback or custom AVIO")

def run_worker(executable):
    with tempfile.TemporaryDirectory(prefix="arcanum-movie-worker-") as directory:
        subprocess.run([str(executable)], cwd=directory, check=True, timeout=30)

def run_movies(executable):
    with tempfile.TemporaryDirectory(prefix="arcanum-movie-play-") as directory:
        subprocess.run([str(executable)], cwd=directory, check=True, timeout=60)
    with tempfile.TemporaryDirectory(prefix="arcanum-movie-quit-") as directory:
        with subprocess.Popen([str(executable), "--never-return"], cwd=directory,
                              stdout=subprocess.PIPE, text=True) as child:
            lines = queue.Queue()
            def reader():
                for line in child.stdout:
                    lines.put((time.monotonic(), line))
                lines.put((time.monotonic(), None))
            threading.Thread(target=reader, daemon=True).start()
            try:
                # The replacement has had its two-second startup budget and
                # is still blocked. Measure only shutdown, not that startup.
                timestamp, marker = lines.get(timeout=10)
                assert marker and marker.strip() == "BEGIN SHUTDOWN", marker
                child.wait(timeout=max(0.001, 1 - (time.monotonic() - timestamp)))
                elapsed = time.monotonic() - timestamp
                assert child.returncode == 0 and elapsed <= 1, (child.returncode, elapsed)
                _, result = lines.get(timeout=1)
                assert result and "PASS: process exits" in result, result
                print(f"PASS: blocked worker child exits 0 after {elapsed:.3f}s")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=pathlib.Path)
    parser.add_argument("--worker", type=pathlib.Path)
    parser.add_argument("--movies", type=pathlib.Path)
    args = parser.parse_args()
    if args.audit:
        audit(args.audit.resolve())
    if args.worker:
        run_worker(args.worker.resolve())
    if args.movies:
        run_movies(args.movies.resolve())
