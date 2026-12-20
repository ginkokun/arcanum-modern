"""Plan or run only the privately approved one-shot Deck stationary control."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from s5_stationary import Blocked, Result, native_plan, hold_slices, run


def verified_launch(forced_elapsed):
    from s5_stationary_backend import OwnedStationary
    from s5_stationary_provider import DeckStationaryProvider, deck
    import os
    import signal
    import time

    if forced_elapsed is not None:
        raise Blocked(Result.PREFLIGHT)
    provider = DeckStationaryProvider(Path(__file__).absolute().parents[2])
    old_mask = os.umask(0o077)
    previous = {sig: signal.signal(sig, deck.stop_signal) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        prior = provider.prior()
        report = run(OwnedStationary(provider, prior, deadline=time.monotonic() + deck.BUDGET), prior)
        attached = provider.transport.attach_attempted
        confirmed = provider.transport.running_confirmed
        return report | {"launch": True if confirmed else None if attached else False,
                         "attach_attempted": attached,
                         "local_provider_verified": bool(provider.prepared_proven),
                         "private_preparation_retained": provider.preparation_retained,
                         "identity": provider.safe_facts or None}
    finally:
        os.umask(old_mask)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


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
        try:
            result = verified_launch(args.prior_elapsed_ms)
        except (Exception, KeyboardInterrupt):
            result = {"result": int(Result.PREFLIGHT), "launch": False,
                      "reserved": False, "attach_attempted": False, "local_provider_verified": False}
        print(json.dumps(result), flush=True)
        return int(result["result"])
    print(json.dumps({"result": 0, "launch": False, "hold_ms": sum(slices),
                      "slices_ms": slices, "plan_sha256": digest}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
