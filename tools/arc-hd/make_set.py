"""Writes the set.json (schema 1) of attested prepared-deflate versions in an H8 store. Python 3.10+.

    make_set.py STORE VERSIONS STARTER DEST

VERSIONS is a JSON file: [VERSION, ...], the names the builder printed, in any order. Each needs the
receipt that `arc-hd.py attest` writes; there is no way around it. STARTER is a JSON file:
{"schema": 1, "starter": [PART ID, ...]}, ascending. This tool does not choose starter parts: with
none chosen, the file says "starter": []. The result is DEST/<set version>/set.json and, beside it,
set.receipt.json with counts and the SHA-256 of STARTER. STORE is only read; nothing is activated.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ENGINE = {'min': 1, 'below': 2}  # HD_SET_READER_LEVEL is the only level these parts were checked for.
LIMIT = 16 << 20  # of set.json and of each manifest, as in the reader
IMAGE_LIMIT = 17 << 20  # as in the builder
HEX64 = re.compile('[0-9a-f]{64}')
ART_PATH = re.compile(r'art/([a-z0-9_-]+/)*[a-z0-9_.-]+\.art')  # as in the planner


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()


def read(path, limit=LIMIT):
    check(not path.is_symlink() and path.is_file(), f'{path}: missing or not a regular file')
    with path.open('rb') as f:
        data = f.read(limit + 1)
    check(len(data) <= limit, f'{path}: too large')
    return data


def members(pairs):
    check(len(dict(pairs)) == len(pairs), 'a JSON member is there twice')
    return dict(pairs)


def load(data, name):
    try:
        return json.loads(data, object_pairs_hook=members)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f'{name}: {exc}') from None


def starter_ids(data):
    """The Part IDs of a starter list. A wrong list is refused, never repaired."""
    wanted = load(data, 'starter list')
    check(type(wanted) is dict and set(wanted) == {'schema', 'starter'} and type(wanted['schema']) is int
          and wanted['schema'] == 1 and type(wanted['starter']) is list,
          'expected the starter list {"schema": 1, "starter": [...]}')
    ids = wanted['starter']
    check(all(type(i) is str and HEX64.fullmatch(i) for i in ids), 'starter list: not a Part ID')
    check(all(a < b for a, b in zip(ids, ids[1:])), 'starter list: IDs must ascend and differ')
    return ids


def set_bytes(parts, starter):
    """The one form of a set. Each part is (Part ID, manifest size, files, bytes, [(ART path, source SHA-256)]).

    `files` and `bytes` describe the folder of a part, its manifest.json included.
    """
    arts = {}
    for part, _, _, _, rows in parts:
        check(rows, f'{part}: a part without ART')
        for path, source in rows:
            check(ART_PATH.fullmatch(path) and len(path) <= 512, f'{path}: not an ART path')
            check(path not in arts, f"{path}: in two places of the set, {arts.get(path, {}).get('part')} and {part}")
            arts[path] = dict(path=path, part=part, source_sha256=source)
    check(parts and len({p[0] for p in parts}) == len(parts), 'expected one or more different parts')
    unknown = sorted(set(starter) - {p[0] for p in parts})
    check(not unknown, f'starter list: {unknown[:1]} is not a part of this set')
    # Paths and IDs are ASCII, so this is byte order.
    data = encode(dict(schema=1, engine=ENGINE, arts=[arts[path] for path in sorted(arts)],
                       parts=[dict(id=part, manifest_bytes=size, files=files, bytes=total, starter=part in starter)
                              for part, size, files, total, _ in sorted(parts)])) + b'\n'
    check(len(data) <= LIMIT, 'set.json exceeds 16 MiB')
    return data


def outside(dest, store):
    # By identity: a disk may take another spelling of a name for the same folder.
    return not any(p.exists() and p.samefile(store) for p in (dest, *dest.parents))


def attested(store, version):
    """Compares one version with its receipt: all but the bytes of its images. Returns its folder, manifest and resources."""
    check(type(version) is str and HEX64.fullmatch(version), f'{version}: not a version')
    folder, receipt = store / version, store / f'{version}.verified.json'
    check(receipt.is_symlink() or receipt.exists(), f'{version}: not attested')
    text = read(receipt)
    row = load(text, receipt)
    check(not folder.is_symlink() and folder.is_dir(), f'{folder}: missing or not a folder')
    data = read(folder / 'manifest.json')
    # Compared before the manifest is parsed: only checked bytes are worth reading.
    expected = dict(schema=1, check='h8-verify-1', recipe='prepared-deflate-1', version=version,
                    part_id=digest(data), manifest_bytes=len(data))
    check(type(row) is dict and set(row) == {*expected, 'images'}, f'{version}: receipt has other members')
    for key, value in expected.items():
        check(row[key] == value, f'{version}: receipt has another {key}')
    resources = json.loads(data)['resources']
    names = [f['image'] for r in resources for f in r['frames']]
    # The exact bytes also refuse a number of another type and any other form.
    check(text == encode(dict(expected, images=len(names))), f'{version}: receipt has other images or another form')
    files = {folder / name for name in ('manifest.json', *names)}
    check(len(files) == len(names) + 1, f'{version}: an image is named twice')
    folders = {parent for path in files for parent in path.parents if folder in parent.parents}
    present = set(folder.rglob('*'))
    check(present == files | folders and not any(path.is_symlink() for path in present),
          f'{version}: missing or unexpected file')
    return folder, data, resources


def images(folder, resources):
    """The bytes of each image, compared with the manifest, in its order."""
    for f in (f for r in resources for f in r['frames']):
        image = read(folder / f['image'], IMAGE_LIMIT)
        check(digest(image) == f['image_sha256'], f"{folder.name}/{f['image']}: changed image")
        yield image


def part_row(data, resources, sizes):
    """One part for set_bytes, from its manifest and the sizes of its images."""
    return (digest(data), len(data), 1 + len(sizes), len(data) + sum(sizes),
            [(r['art_path'], r['source_sha256']) for r in resources])


def part(store, version):
    folder, data, resources = attested(store, version)
    return part_row(data, resources, [len(image) for image in images(folder, resources)])


def write(dest, files):
    """A set folder holds these files and nothing else. It gets its name when they are complete."""
    folder = dest / digest(files['set.json'])
    if not folder.exists():
        dest.mkdir(parents=True, exist_ok=True)
        # A place of its own for every run: another run or an interrupted one cannot mix in.
        with tempfile.TemporaryDirectory(prefix='.making-set-', dir=dest) as own:
            making = Path(own, 'set')
            making.mkdir()
            for name, data in files.items():
                with making.joinpath(name).open('xb') as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            try:
                making.rename(folder)
            except OSError:  # another run was first; its files are compared below
                if not folder.exists():
                    raise
    check({p.name for p in folder.iterdir()} == set(files)
          and all(read(folder / name) == data for name, data in files.items()), f'{folder}: exists and differs')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('store', 'versions', 'starter', 'dest'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    store, dest = args.store.resolve(strict=True), args.dest.resolve()
    check(outside(dest, store), 'DEST must be outside STORE')
    check(read(store / '.arc-hd-store', 0) == b'', 'not a private store')
    marks = read(args.starter)
    starter = set(starter_ids(marks))
    versions = load(read(args.versions), args.versions)
    check(type(versions) is list, 'expected a JSON list of versions')
    parts = [part(store, version) for version in versions]
    data = set_bytes(parts, starter)
    record = dict(schema=1, set=digest(data), set_bytes=len(data), parts=len(parts), arts=sum(len(rows) for *_, rows in parts),
                  starter_parts=len(starter), starter_bytes=sum(total for part, _, _, total, _ in parts if part in starter),
                  starter_list_sha256=digest(marks))
    write(dest, {'set.json': data, 'set.receipt.json': encode(record)})
    print(json.dumps(record))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f'make-set: {exc!r}' if isinstance(exc, (KeyError, TypeError)) else f'make-set: {exc}', file=sys.stderr)
        sys.exit(1)
