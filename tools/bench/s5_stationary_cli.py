"""Fail-closed command for preparing, not activating, the stationary control."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from s5_stationary import Blocked, native_plan, hold_slices


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--prior-elapsed-ms", type=int)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--show-plan", action="store_true")
    mode.add_argument("--launch", action="store_true")
    args = p.parse_args(argv)
    try:
        slices = hold_slices(args.prior_elapsed_ms)
        digest = hashlib.sha256(native_plan(args.prior_elapsed_ms)).hexdigest()
    except Blocked:
        print(json.dumps({"result": 1, "launch": False}))
        return 1
    if args.launch:
        # The exact local provider is not available until owned-overlay semantics
        # and complete lock/ownership/provenance checks are independently proven.
        # This is not a fallback to any existing S5 executable.
        print(json.dumps({"result": 1, "launch": False, "local_provider_verified": False}))
        return 1
    print(json.dumps({"result": 0, "launch": False, "hold_ms": sum(slices),
                      "slices_ms": slices, "plan_sha256": digest}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
