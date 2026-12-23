#!/usr/bin/env python3
"""List one finished HD component for the in-game download.

The folder holds <preset>/<original name>.bik with presets 800, 1080 and 1440,
portraits/<original name>.png, and slides/ and worldmap/ with
<module>-<original name>.png in lower case. Writes manifest.json beside them
and prints a JSON summary. See docs/hd-media.md.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

# Largest side the game accepts for each kind of picture.
PICTURES = {'portraits': 2048, 'slides': 4096, 'worldmap': 4096}
PRESETS = ('800', '1080', '1440', *PICTURES)
COMPONENTS = {'movies': PRESETS[:3], **{p: (p,) for p in PICTURES}}
NAME = re.compile(r'(?!(?:con|prn|aux|nul|com.|lpt.)\.)[A-Za-z0-9_-]{1,64}\.(?:bik|png)', re.I)


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        while block := source.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def check(path, label, side):
    """Refuse what the game would ignore, so that nobody downloads it."""
    with path.open('rb') as source:
        head = source.read(33)
    if side is None:
        # Bink 1 only: the game's decoder does not read Bink 2 (KB2).
        if head[:3] != b'BIK':
            raise ValueError(f'not a Bink 1 file: {label}')
        return
    if side == PICTURES['portraits']:
        if path.suffix != '.png' or path.stem.lower().endswith('_b'):
            raise ValueError(f'the game asks for <name>.png, never for <name>_b.png: {label}')
    elif path.name != path.name.lower() or '-' not in path.stem:
        raise ValueError(f'the game asks for <module>-<name>.png in lower case: {label}')
    if len(head) < 33 or head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR':
        raise ValueError(f'not a PNG file: {label}')
    width, height = struct.unpack('>II', head[16:24])
    if not 0 < width <= side or not 0 < height <= side or path.stat().st_size > 64 << 20:
        raise ValueError(f'larger than {side} x {side} or 64 MiB: {label}')


def build(folder, component):
    presets = COMPONENTS[component]
    if any((folder/p).exists() for p in PRESETS if p not in presets):
        raise ValueError(f"{component} requires its own source base, without other preset folders")
    files = []
    for preset in presets:
        seen = set()
        for path in sorted((folder/preset).glob('*')) if (folder/preset).is_dir() else ():
            if path.suffix.lower() != ('.png' if preset in PICTURES else '.bik'):
                continue
            label = f'{preset}/{path.name}'
            if not path.is_file() or path.is_symlink() or not NAME.fullmatch(path.name):
                raise ValueError(f'unusable file or name: {label}')
            if path.name.lower() in seen:
                raise ValueError(f'names differ only by case: {label}')
            seen.add(path.name.lower())
            check(path, label, PICTURES.get(preset))
            files.append({'preset': preset, 'name': path.name,
                          'bytes': path.stat().st_size, 'sha256': sha256(path)})
    if not files:
        raise ValueError('no files found under '+', '.join(presets))
    return {'format': 1, 'files': files}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--component', choices=COMPONENTS, default='movies')
    parser.add_argument('--output', type=Path, help='default: FOLDER/manifest.json')
    args = parser.parse_args()
    output = args.output or args.folder/'manifest.json'
    try:
        manifest = build(args.folder, args.component)
        data = (json.dumps(manifest, indent=1)+'\n').encode()
        temporary = output.with_name(output.name+'.new')
        temporary.write_bytes(data)
        os.replace(temporary, output)
    except (OSError, ValueError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}), file=sys.stderr)
        return 1
    totals = {p: {'files': sum(f['preset'] == p for f in manifest['files']),
                  'bytes': sum(f['bytes'] for f in manifest['files'] if f['preset'] == p)} for p in COMPONENTS[args.component]}
    print(json.dumps({'ok': True, 'manifest': str(output), 'sha256': hashlib.sha256(data).hexdigest(),
                      'presets': totals}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
