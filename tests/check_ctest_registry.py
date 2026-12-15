"""Compare top-level test entry points to the runnable CTest inventory."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_dir", type=Path)
    args = parser.parse_args()
    files = {"tests/" + p.name for p in Path(__file__).parent.glob("test_*") if p.is_file()}
    try:
        listing = subprocess.check_output(
            ["ctest", "--test-dir", str(args.build_dir), "-N", "--show-only=json-v1"],
            text=True,
        )
        tests = json.loads(listing)["tests"]
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(json.dumps({"error": str(error), "hint": "Configure tests/ with CMake first."}))
        return 2

    registered = set()
    for test in tests:
        if not test["name"].startswith("tests/test_"):
            continue
        if not test.get("command") or any(
            p["name"] == "DISABLED" and p["value"] for p in test["properties"]
        ):
            continue
        name = test["name"]
        # A script must be invoked, not just used as the name of another command.
        if not name.endswith(".c") and not any(
            arg in (name, str(Path(__file__).resolve().parents[1] / name))
            for arg in test["command"]
        ):
            continue
        registered.add(name)
    missing = sorted(files - registered)
    stale = sorted(registered - files)
    print(json.dumps({"files": len(files), "tests": len(tests), "missing": missing, "stale": stale}))
    return int(not files or bool(missing or stale))


if __name__ == "__main__":
    sys.exit(main())
