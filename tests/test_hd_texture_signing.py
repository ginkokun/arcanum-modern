#!/usr/bin/env python3
"""Synthetic Ed25519 signing contract; run with Python and OpenSSL 3."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('sign_hd_catalogue', ROOT / 'tools/sign-hd-catalogue.py')
SIGNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SIGNER)
BASELINE = '0808d44e4f5a5b2f72c244bd32681e78b20c70b0e802f8172a37cfb407d98bc0'
MEDIA_PURPOSE = b'Arcanum Renaissance HD source catalogue\n'
TEXTURE_PURPOSE = b'Arcanum Renaissance HD texture catalogue\n'

with tempfile.TemporaryDirectory() as directory:
    folder = Path(directory)
    key = folder / 'test.pem'
    # Publicly known test seed 07*32, never accepted by a production build.
    der = bytes.fromhex('302e020100300506032b657004220420') + bytes([7])*32
    key.write_text('-----BEGIN PRIVATE KEY-----\n' + base64.b64encode(der).decode() + '\n-----END PRIVATE KEY-----\n')
    sources = folder / 'sources.json'
    sources.write_text(json.dumps({'format': 2, 'components': {'movies': [], 'portraits': [], 'slides': [], 'worldmap': []}}))
    textures = folder / 'textures.json'
    textures.write_text('null')

    def run(flag, src, out):
        argv = ['sign-hd-catalogue', '--key', str(key), '--revision', '7', '--days', '4', flag, str(src), '--output', str(out)]
        with patch.object(sys, 'argv', argv), patch('time.time', return_value=1798761600):
            SIGNER.main()
        return out.read_bytes()

    media = run('--sources', sources, folder / 'media')
    # Exact output of the unmodified signer at 1966075c for this input and clock.
    assert len(media) == 312 and hashlib.sha256(media).hexdigest() == BASELINE
    texture = run('--textures', textures, folder / 'texture')
    assert json.loads(texture.split(b'\n', 1)[1])['textures'] is None
    public = folder / 'public.pem'
    subprocess.run(['openssl', 'pkey', '-in', str(key), '-pubout', '-out', str(public)], check=True)
    for signed, right, wrong in ((media, MEDIA_PURPOSE, TEXTURE_PURPOSE), (texture, TEXTURE_PURPOSE, MEDIA_PURPOSE)):
        signature, body = signed.split(b'\n', 1)
        sig = folder / 'sig'
        sig.write_bytes(bytes.fromhex(signature.decode()))
        message = folder / 'message'
        command = ['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', str(public), '-sigfile', str(sig), '-in', str(message)]
        for purpose, wanted in ((right, True), (wrong, False)):
            message.write_bytes(purpose + body)
            result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            assert (result.returncode == 0) == wanted
print('PASS: identical media signature and cross-purpose texture rejection')
