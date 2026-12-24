#!/usr/bin/env python3
"""Sign the HD source catalogue with an Ed25519 key. Needs OpenSSL 3; see docs/hd-media.md.

sign-hd-catalogue.py --key KEY.pem --public                 print the key for catalogue.json
sign-hd-catalogue.py --key KEY.pem --revision N --days N --sources sources.json --output catalogue
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

PURPOSE = b'Arcanum Renaissance HD source catalogue\n'
TEXTURE_PURPOSE = b'Arcanum Renaissance HD texture catalogue\n'
LIMIT = 64 << 10


def openssl(*words):
    return subprocess.run(['openssl', *map(str, words)], check=True, stdout=subprocess.PIPE).stdout


def public(key):
    der = openssl('pkey', '-in', key, '-pubout', '-outform', 'DER')
    if len(der) != 44 or der[:12] != bytes.fromhex('302a300506032b6570032100'):
        raise SystemExit('not an Ed25519 key')
    return der[12:]


def sign(key, data, purpose=PURPOSE):
    public(key)
    with tempfile.TemporaryDirectory() as folder:
        message = Path(folder)/'message'
        message.write_bytes(purpose+data)
        signature = openssl('pkeyutl', '-sign', '-rawin', '-inkey', key, '-in', message)
    return signature.hex().encode()+b'\n'+data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--key', type=Path, required=True)
    parser.add_argument('--public', action='store_true')
    parser.add_argument('--revision', type=int)
    parser.add_argument('--days', type=int, help='valid for this long')
    parser.add_argument('--sources', type=Path, help='a source list of format 2')
    parser.add_argument('--textures', type=Path, help='texture entry object or null, as a separate signed document')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.public:
        return print(public(args.key).hex())
    if None in (args.revision, args.days, args.output) or min(args.revision, args.days) < 1 or (args.sources is None) == (args.textures is None):
        parser.error('--revision, --days, --output and exactly one of --sources or --textures are needed')
    if args.output.exists():
        # Going back to earlier files also takes a higher revision.
        earlier_doc = json.loads(args.output.read_bytes().split(b'\n', 1)[1])
        if ('textures' in earlier_doc) != (args.textures is not None):
            raise SystemExit('choose a separate output for the texture catalogue')
        earlier = earlier_doc['revision']
        if args.revision <= earlier:
            raise SystemExit(f'the revision must be higher than {earlier}')
    if args.textures is None:
        sources = json.loads(args.sources.read_bytes())
        if sources.get('format') != 2:
            raise SystemExit('a source list of format 2 is needed')
        expires = int(time.time())+args.days*86400
        data = json.dumps({'format': 1, 'revision': args.revision, 'expires': expires, 'sources': sources}, indent=1).encode()
        signed = sign(args.key, data)
    else:
        textures = json.loads(args.textures.read_bytes())
        if textures is not None and not isinstance(textures, dict):
            raise SystemExit('a texture entry object or null is needed')
        expires = int(time.time())+args.days*86400
        data = json.dumps({'format': 1, 'revision': args.revision, 'expires': expires, 'textures': textures}, indent=1).encode()
        signed = sign(args.key, data, TEXTURE_PURPOSE)
    if len(signed) > LIMIT:
        raise SystemExit('the catalogue is too large')
    temporary = args.output.with_name(args.output.name+'.new')
    temporary.write_bytes(signed)
    os.replace(temporary, args.output)
    print(json.dumps({'revision': args.revision, 'expires': expires, 'bytes': len(signed)}))


if __name__ == '__main__':
    main()
