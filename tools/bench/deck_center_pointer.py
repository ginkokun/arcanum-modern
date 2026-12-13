#!/usr/bin/env python3
"""Move the pointer to the center of the focused Deck test window."""

import argparse
import subprocess
import sys


def center(window):
    """Send pointer motion without a click. The caller verifies engine state."""
    geometry = subprocess.check_output(
        ["xdotool", "getwindowgeometry", "--shell", str(window)], text=True, timeout=2
    )
    fields = dict(line.split("=", 1) for line in geometry.splitlines() if "=" in line)
    width, height = int(fields["WIDTH"]), int(fields["HEIGHT"])
    if width <= 16 or height <= 16:
        raise ValueError("The test window has no interior outside the scroll margin.")
    active = subprocess.check_output(
        ["xdotool", "getactivewindow"], text=True, timeout=2
    ).strip()
    if active != str(window):
        raise RuntimeError("The test window lost focus before centering the pointer.")
    subprocess.run(
        ["xdotool", "mousemove", "--window", str(window), str(width // 2), str(height // 2)],
        check=True,
        timeout=2,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("window", type=int, help="focused test window after loading the scene")
    args = parser.parse_args()
    try:
        center(args.window)
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
