#!/usr/bin/env python3
"""Count installed replacement media files without opening or naming any file."""

import argparse
import json
import os
from pathlib import Path


FOLDERS = {"portraits": "hd-portraits", "icons": "hd-icons", "movies": "hd-movies"}
MOVIE_PRESETS = ("800", "1080", "1440")


def count_files(path, kind):
    if path.is_symlink():
        raise ValueError(f"{kind} folder must not be a symlink")
    try:
        with os.scandir(path) as files:
            return sum(entry.is_file(follow_symlinks=False) for entry in files)
    except FileNotFoundError:
        return 0


def count_media(root):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("the supplied installation root is not a directory")
    ui = root / "modern-ui"
    if ui.is_symlink() or (ui.exists() and not ui.is_dir()):
        raise ValueError("modern-ui is not an ordinary directory")
    counts = {kind: count_files(ui / folder, kind) for kind, folder in FOLDERS.items()}
    counts["movie_presets"] = {
        preset: count_files(ui / FOLDERS["movies"] / preset, "movie preset") for preset in MOVIE_PRESETS}
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="an existing isolated test-installation root")
    args = parser.parse_args()
    try:
        counts = count_media(args.root)
    except OSError:
        print(json.dumps({"error": "could not read a replacement media directory"}))
        return 1
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps({"replacement_files": counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
