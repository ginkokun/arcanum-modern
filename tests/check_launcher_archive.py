"""Run only the Linux ZIP integration modes of the prebuilt launcher tests."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


TESTS = ("install::tests::distributed_package", "platform::native::tests::native_archive_detection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    for path in (args.runner, args.archive):
        if not path.is_file():
            parser.error(f"Required prebuilt launcher input missing: {path}")

    env = dict(os.environ, RENAISSANCE_LAUNCHER_PACKAGE=str(args.archive.resolve()))
    # A launcher override would bypass the ZIP in native_archive_detection.
    env.pop("RENAISSANCE_LAUNCHER_BINARY", None)
    env.pop("RENAISSANCE_ENGINE_BINARY", None)
    for name in TESTS:
        result = subprocess.run(
            [args.runner.resolve(), "--exact", name, "--test-threads=1"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        print(result.stdout, end="")
        if result.returncode:
            return 1
        # libtest exits zero if the filter matches no tests.
        if not re.search(rf"^test {re.escape(name)} \.\.\. ok$", result.stdout, re.MULTILINE):
            print("Missing launcher test pass:", name, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
