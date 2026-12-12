#!/usr/bin/env python3
"""Retry a benchmark launch only when its driver reports a setup mismatch."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


SETUP_MISMATCH = 75


def run(output, command, attempts):
    if os.path.lexists(output):
        raise FileExistsError(output)
    for attempt in range(1, attempts + 1):
        folder = Path(tempfile.mkdtemp(prefix=f".{output.name}-setup-", dir=output.parent))
        status = subprocess.run([*command, str(folder)], check=False).returncode
        if status == 0:
            folder.rename(output)
            return 0
        if status != SETUP_MISMATCH:
            return 128 - status if status < 0 else status
        if os.path.lexists(folder / "markers.json"):
            print("Capture already started. Refusing to retry.", file=sys.stderr)
            return SETUP_MISMATCH
        print(f"Setup mismatch on attempt {attempt}/{attempts}. Kept {folder}.",
              file=sys.stderr)
    return SETUP_MISMATCH


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempts", type=int, default=3, choices=range(1, 4))
    parser.add_argument("output", type=Path, help="new private directory for the accepted window")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="driver and its arguments")
    args = parser.parse_args()
    if not args.command:
        parser.error("a driver command is required")
    try:
        return run(args.output.absolute(), args.command, args.attempts)
    except OSError as error:
        print(f"Benchmark setup: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
