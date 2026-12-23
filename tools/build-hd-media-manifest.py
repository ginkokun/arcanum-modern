#!/usr/bin/env python3
"""List finished HD movies for the in-game download.

The folder holds <preset>/<original name>.bik with presets 800, 1080 and 1440.
Writes manifest.json beside them and prints a JSON summary. See docs/hd-media.md.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

PRESETS = ('800', '1080', '1440')
NAME = re.compile(r'(?!(?:con|prn|aux|nul|com.|lpt.)\.)[A-Za-z0-9_-]{1,64}\.bik', re.I)


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        while block := source.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def build(folder):
    files = []
    for preset in PRESETS:
        seen = set()
        for path in sorted((folder/preset).glob('*')) if (folder/preset).is_dir() else ():
            if path.suffix.lower() != '.bik':
                continue
            label = f'{preset}/{path.name}'
            if not path.is_file() or path.is_symlink() or not NAME.fullmatch(path.name):
                raise ValueError(f'unusable file or name: {label}')
            if path.name.lower() in seen:
                raise ValueError(f'names differ only by case: {label}')
            seen.add(path.name.lower())
            # Bink 1 only: the game's decoder does not read Bink 2 (KB2).
            with path.open('rb') as source:
                if source.read(3) != b'BIK':
                    raise ValueError(f'not a Bink 1 file: {label}')
            files.append({'preset': preset, 'name': path.name,
                          'bytes': path.stat().st_size, 'sha256': sha256(path)})
    if not files:
        raise ValueError('no movies found under '+', '.join(PRESETS))
    return {'format': 1, 'files': files}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, help='default: FOLDER/manifest.json')
    args = parser.parse_args()
    output = args.output or args.folder/'manifest.json'
    try:
        manifest = build(args.folder)
        data = (json.dumps(manifest, indent=1)+'\n').encode()
        temporary = output.with_name(output.name+'.new')
        temporary.write_bytes(data)
        os.replace(temporary, output)
    except (OSError, ValueError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}), file=sys.stderr)
        return 1
    totals = {p: {'files': sum(f['preset'] == p for f in manifest['files']),
                  'bytes': sum(f['bytes'] for f in manifest['files'] if f['preset'] == p)} for p in PRESETS}
    print(json.dumps({'ok': True, 'manifest': str(output), 'sha256': hashlib.sha256(data).hexdigest(),
                      'presets': totals}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
