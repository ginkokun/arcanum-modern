"""Writes the transfer files of a set: one per part, set.json and the format 1 list. Python 3.10+.

    pack_parts.py STORE VERSIONS SET DEST

STORE and VERSIONS are those of make_set.py, SET is the set.json it wrote from them. DEST is a new
folder outside STORE. It gets SET unchanged, a file named by the Part ID for each part, and
manifest.json, the list of all these files with their sizes and SHA-256. Every receipt and every
image is checked again. The same input gives the same bytes. DEST appears only when it is complete.
STORE is only read. Nothing is signed, uploaded or activated, and no starter part is chosen here.

A transfer file, without compression or padding:

    ARCPART1 | manifest.json | the size of each image, u32 little-endian | the images

Images follow resources[] and in each its frames[]. The size of the manifest is in set.json, the
number of images is in the manifest. The last character of the mark is the version of this form.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # absent with python -I; tests have a make_set.py too
from make_set import attested, check, images, load, outside, part_row, read, set_bytes  # noqa: E402

MARK = b'ARCPART1'
LIST_LIMIT, FILE_LIMIT = 1 << 20, 8 << 30  # as in the helper that downloads
IMAGE_PATH = re.compile(r'images/([a-z0-9_-]+/)*[a-z0-9_-]+\.png')  # as in the reader
DEVICE = re.compile(r'con|prn|aux|nul|com[1-9]|lpt[1-9]')  # not a file name on Windows


def flush(f):
    f.flush()
    os.fsync(f.fileno())


def image_names(version, resources):
    """What an installer on any system can write. The reader itself allows device names."""
    names = [f['image'] for r in resources for f in r['frames']]
    for name in names:
        check(len(name) <= 512 and IMAGE_PATH.fullmatch(name), f'{version}: {name}: not an image path')
        check(not any(DEVICE.fullmatch(s) for s in name.removesuffix('.png').split('/')),
              f'{version}: {name}: a device name on Windows')
    return names


def pack(path, folder, data, resources):
    """Writes one transfer file. Returns the sizes of the images."""
    count, sizes = len(image_names(folder.name, resources)), []
    with path.open('xb') as f:
        f.write(MARK + data + bytes(4 * count))
        for image in images(folder, resources):
            check(image, f'{folder.name}: an empty image')
            f.write(image)
            sizes.append(len(image))
        f.seek(len(MARK) + len(data))
        f.write(struct.pack(f'<{count}I', *sizes))
        flush(f)
    return sizes


def listed(path):
    """The row of one finished file, from the bytes on the disk."""
    sha, size = sha256(), 0
    with path.open('rb') as f:
        while block := f.read(1 << 20):
            sha.update(block)
            size += len(block)
    check(size <= FILE_LIMIT, f'{path.name}: exceeds 8 GiB')
    return dict(preset='textures', name=path.name, bytes=size, sha256=sha.hexdigest())


def list_bytes(files):
    data = json.dumps(dict(format=1, files=files), separators=(',', ':')).encode() + b'\n'
    check(len(data) <= LIST_LIMIT, 'the list exceeds 1 MiB')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('store', 'versions', 'set', 'dest'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    store, dest = args.store.resolve(strict=True), args.dest.parent.resolve(strict=True) / args.dest.name
    check(dest.name and outside(dest, store), 'DEST must be outside STORE')
    check(not dest.is_symlink() and not dest.exists(), f'{dest}: exists')
    check(read(store / '.arc-hd-store', 0) == b'', 'not a private store')
    wanted = read(args.set)
    rows = {row['id']: row for row in load(wanted, args.set)['parts']}
    versions = load(read(args.versions), args.versions)
    check(type(versions) is list, 'expected a JSON list of versions')
    parts = []
    with tempfile.TemporaryDirectory(prefix='.packing-parts-', dir=dest.parent) as own:
        making = Path(own, 'parts')
        making.mkdir()
        for version in versions:
            folder, data, resources = attested(store, version)
            part = sha256(data).hexdigest()
            check(part in rows, f'{version}: its part {part} is not in the set')
            check(not (making / part).exists(), f'{version}: its part {part} is there twice')
            row = part_row(data, resources, pack(making / part, folder, data, resources))
            for key, value in zip(('manifest_bytes', 'files', 'bytes'), row[1:4]):
                check(rows[part].get(key) == value, f'{part}: the set has another {key}')
            parts.append(row)
        missing = sorted(set(rows) - {part for part, *_ in parts})
        check(not missing, f'{missing[:1]}: a part of the set without a version')
        # All the rest of the set too: its ART rows, its order and its form.
        check(set_bytes(parts, [i for i, row in rows.items() if row['starter'] is True]) == wanted,
              'the set is not the one make_set.py writes for these versions')
        with (making / 'set.json').open('xb') as f:
            f.write(wanted)
            flush(f)
        files = [listed(making / name) for name in (*sorted(rows), 'set.json')]
        text = list_bytes(files)
        with (making / 'manifest.json').open('xb') as f:
            f.write(text)
            flush(f)
        check(not dest.exists(), f'{dest}: exists')  # a rename would replace an empty folder
        making.rename(dest)
    print(json.dumps(dict(list_sha256=sha256(text).hexdigest(), set_sha256=files[-1]['sha256'], parts=len(parts),
                          bytes=sum(f['bytes'] for f in files[:-1]))))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f'pack-parts: {exc!r}' if isinstance(exc, (KeyError, TypeError)) else f'pack-parts: {exc}', file=sys.stderr)
        sys.exit(1)
