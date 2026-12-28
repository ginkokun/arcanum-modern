#!/usr/bin/env python3
"""Refuse an HD movie list that lacks one of the release's ten movies.

Reads the manifest.json of a movie base, as written by
build-hd-media-manifest.py, and compares the names listed for each preset with
the movies of the release. Opens no movie and uses no network. Run it before
publishing a movie base; see docs/hd-media.md.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

PRESETS = ('800', '1080', '1440')
MOVIES = ('00069.bik', '01138.bik', '02112.bik', '50000.bik', '51169.bik', '91568.bik',
          'A0021.bik', 'G0021.bik', 'SierraLogo.bik', 'TroikaLogo.bik')


def check(manifest, presets=PRESETS):
    """Return one line for every difference; an empty list means complete."""
    if not isinstance(manifest, dict) or type(manifest.get('format')) is not int or manifest['format'] != 1:
        return ['not a movie list of format 1']
    files = manifest.get('files')
    if not isinstance(files, list) or not all(
            isinstance(f, dict) and isinstance(f.get('preset'), str) and isinstance(f.get('name'), str) for f in files):
        return ['every entry of "files" needs a preset and a name']
    errors = [f'{preset}: unknown preset' for preset in sorted({f['preset'] for f in files} - set(PRESETS))]
    for preset in presets:
        # Names count as the same whatever their case, as on the player's disk.
        listed = Counter(f['name'].lower() for f in files if f['preset'] == preset)
        spelled = {f['name'] for f in files if f['preset'] == preset}
        known = {name.lower(): name for name in MOVIES}
        for key, name in known.items():
            if not listed[key]:
                errors.append(f'{preset}: missing {name}')
            elif listed[key] > 1:
                errors.append(f'{preset}: {name} is listed {listed[key]} times')
            elif name not in spelled:
                errors.append(f'{preset}: {name} is spelled differently')
        errors += [f'{preset}: unexpected {name}' for name in sorted(spelled) if name.lower() not in known]
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--preset', action='append', choices=PRESETS, help='check only this preset; may be repeated')
    args = parser.parse_args()
    try:
        errors = check(json.loads(args.manifest.read_bytes()), args.preset or PRESETS)
    except (OSError, ValueError, RecursionError) as error:
        errors = [str(error)]
    if errors:
        print(json.dumps({'ok': False, 'errors': errors}, indent=1), file=sys.stderr)
        return 1
    print(json.dumps({'ok': True, 'presets': list(args.preset or PRESETS), 'movies': len(MOVIES)}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
