"""Arm the one-shot route4 capture while the existing observer holds 1:east."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import time

from compare import CaptureRejected, require
from route4_frame import ORIGIN, SYNC_MARGIN_NS, bench_header

MAX_GAP_NS = 75_000_000


@contextmanager
def capture_request(report):
    request = report / "frame.request"
    pending = report / "frame.request.pending"
    # Publish only after locking. A dead observer drops its lock even if it
    # cannot run the unlink cleanup.
    with pending.open("xb") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX)
            os.link(pending, request)
            try:
                pending.unlink()
                yield
            finally:
                request.unlink()
        finally:
            pending.unlink(missing_ok=True)


def observe(report, samples, focus, now=time.monotonic_ns, sleep=time.sleep):
    require(not any((report / name).exists() for name in
                    ("frame.request", "frame.link", "frame.bmp", "frame-cue.json")),
            "capture directory already used")
    recent = samples()
    require(focus(), "game lost focus")
    before = recent[-1] if recent else None
    require(before is not None and 0 <= now() - before[0] <= MAX_GAP_NS
            and before[1] == ORIGIN, "missing fresh observation at 1:east")

    with (report / "trace.csv").open(encoding="ascii", newline="") as trace:
        fields = bench_header(trace)
    sdl, mono = int(fields["sync_sdl"]), int(fields["sync_mono"])
    require(min(sdl, mono) > 0, "missing clock bridge")
    offset = mono - sdl

    with capture_request(report):
        wait_for_frame(report, samples, focus, now, sleep, before, offset)


def wait_for_frame(report, samples, focus, now, sleep, before, offset):
    deadline = now() + 2_000_000_000
    readings = [before]
    linked = report / "frame.link"
    while now() < deadline:
        require(focus(), "game lost focus")
        for stamp, origin in samples():
            gap = stamp - readings[-1][0]
            require(0 < gap <= MAX_GAP_NS and origin == ORIGIN, "camera moved or observation gap")
            readings.append((stamp, origin))
        require(0 <= now() - readings[-1][0] <= MAX_GAP_NS, "camera observation stalled")
        require(focus(), "game lost focus")
        if linked.exists():
            line = linked.read_text(encoding="ascii")
            if line.endswith("\n"):
                schema, start, returned, _, _ = line.strip().split(",")
                start, returned = int(start), int(returned)
                require(schema == "route4" and 0 < start < returned, "invalid frame link")
                first = [row for row in readings if row[0] <= start + offset - SYNC_MARGIN_NS]
                last = [row for row in readings if row[0] >= returned + offset + SYNC_MARGIN_NS]
                if first and last:
                    require(last[0][0] - first[-1][0] <= 250_000_000,
                            "frame observations too far apart")
                    result = {"id": "1:east"}
                    for key, (stamp, origin) in (("before", first[-1]), ("after", last[0])):
                        result[key] = {"mono_ns": stamp, "origin": origin, "focused": True}
                    with (report / "frame-cue.json").open("x", encoding="ascii") as out:
                        json.dump(result, out)
                    return
        sleep(0.005)
    raise CaptureRejected("timed out waiting for linked frame and matching camera samples")


def read_samples(stream, *, initial=False):
    if initial:
        offset = max(0, stream.seek(0, os.SEEK_END) - 4096)
        stream.seek(offset)
        if offset:
            stream.readline()
    rows = []
    while True:
        offset = stream.tell()
        line = stream.readline(160)
        if not line.endswith(b"\n"):
            require(len(line) < 160, "invalid camera observation")
            stream.seek(offset)
            return rows
        stamp, x, y = map(int, line.split())
        rows.append((stamp, [x, y]))


def interrupted(_signum, _frame):
    raise CaptureRejected("observer interrupted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="fresh private directory mounted as the capture output")
    parser.add_argument("origins", type=Path, help="existing disposable driver's origins.log")
    parser.add_argument("window", type=int, help="Xwayland window ID from the disposable driver")
    args = parser.parse_args()
    os.umask(0o077)
    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, interrupted)
    try:
        report = args.report
        require(report.is_absolute() and report == report.resolve(strict=True) and report.is_dir()
                and report.stat().st_uid == os.getuid() and stat.S_IMODE(report.stat().st_mode) == 0o700,
                "unsafe capture directory")
        require(args.window > 0, "invalid window ID")

        def focus():
            window = subprocess.check_output(["xdotool", "getactivewindow"], timeout=0.075)
            return int(window) == args.window

        with args.origins.open("rb") as stream:
            initial = read_samples(stream, initial=True)

            def samples():
                if initial:
                    # Include samples that arrived while validating window and report.
                    result = initial + read_samples(stream)
                    initial.clear()
                    return result
                return read_samples(stream)

            observe(report, samples, focus)
        print(json.dumps({"captured": True, "cue": "1:east"}))
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, CaptureRejected) as exc:
        reason = str(exc) if isinstance(exc, CaptureRejected) else "invalid observer or capture input"
        print(json.dumps({"captured": False, "reason": reason}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
