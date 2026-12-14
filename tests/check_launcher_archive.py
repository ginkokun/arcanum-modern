"""Run only the Linux ZIP integration modes of the prebuilt launcher tests."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


TESTS = ("TestDistributedPackage", "TestPosixNativeArchiveDetection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    for path in (args.runner, args.archive):
        if not path.is_file():
            parser.error(f"Required prebuilt launcher input missing: {path}")

    env = dict(os.environ, RENAISSANCE_LAUNCHER_PACKAGE=str(args.archive.resolve()))
    # A binary override would bypass the ZIP in TestPosixNativeArchiveDetection.
    env.pop("RENAISSANCE_LAUNCHER_BINARY", None)
    env.pop("RENAISSANCE_ENGINE_BINARY", None)
    result = subprocess.run(
        [args.runner.resolve(), "-test.v", "-test.run=^(" + "|".join(TESTS) + ")$"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    print(result.stdout, end="")
    if result.returncode:
        return 1
    # Go exits zero for skipped tests and for a pattern matching no tests.
    passed = set(re.findall(r"^--- PASS: (\w+) ", result.stdout, re.MULTILINE))
    missing = sorted(set(TESTS) - passed)
    if missing:
        print("Missing launcher test passes:", ", ".join(missing), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
