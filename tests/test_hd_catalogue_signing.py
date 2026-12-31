#!/usr/bin/env python3
"""Sign an HD source catalogue with a throwaway key and verify it. Needs OpenSSL 3."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

TOOL = Path(__file__).resolve().parents[1]/'tools/sign-hd-catalogue.py'
PURPOSE = b'Arcanum Renaissance HD source catalogue\n'

with tempfile.TemporaryDirectory() as directory:
    folder = Path(directory)
    key, output, sources = folder/'key.pem', folder/'catalogue', folder/'sources.json'
    subprocess.run(['openssl', 'genpkey', '-algorithm', 'ed25519', '-out', key], check=True)
    subprocess.run(['openssl', 'pkey', '-in', key, '-pubout', '-out', folder/'public.pem'], check=True)
    listed = {'format': 2, 'components': {'movies': []}}
    sources.write_text(json.dumps(listed))

    def sign(revision):
        return subprocess.run([sys.executable, TOOL, '--key', key, '--revision', str(revision), '--days', '1',
                               '--sources', sources, '--output', output], capture_output=True).returncode

    def verified(message):
        (folder/'message').write_bytes(message)
        return subprocess.run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', folder/'public.pem',
                               '-sigfile', folder/'signature', '-in', folder/'message'], capture_output=True).returncode == 0

    assert sign(2) == 0
    signature, body = output.read_bytes().split(b'\n', 1)
    (folder/'signature').write_bytes(bytes.fromhex(signature.decode()))
    document = json.loads(body)
    assert (document['format'], document['revision'], document['sources']) == (1, 2, listed)
    assert verified(PURPOSE+body) and not verified(body)
    before = output.read_bytes()
    assert sign(2) != 0 and output.read_bytes() == before, 'a revision is never used twice'
    sources.write_text(json.dumps({**listed, 'format': 1}))
    assert sign(3) != 0 and output.read_bytes() == before
print('PASS: an HD catalogue is signed for its purpose, and each revision only once')
