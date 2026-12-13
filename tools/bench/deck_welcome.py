#!/usr/bin/env python3
"""Dismiss a visually confirmed Arcanum welcome dialog on the docked Deck."""

import argparse
import subprocess
import sys


def dismiss(window):
    """Send the dialog's Later shortcut while the identified window has focus."""
    active = subprocess.check_output(
        ["xdotool", "getactivewindow"], text=True, timeout=2
    ).strip()
    if active != str(window):
        raise RuntimeError("The test window lost focus before welcome dismissal.")
    subprocess.run(["xdotool", "key", "Escape"], check=True, timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("window", type=int, help="focused test window with the visible welcome dialog")
    args = parser.parse_args()
    try:
        dismiss(args.window)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
