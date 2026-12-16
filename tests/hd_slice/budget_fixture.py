"""Generate ten ordinary indexed ART files and verified 2x PNGs."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


def fixture(root, mode):
    (root / 'art').mkdir()
    store = root / 'store'
    version = '0' * 64
    images = store / version / 'images'
    images.mkdir(parents=True)
    (store / 'active').write_text(json.dumps([version]))
    resources = []
    for i in range(10):
        w = 1024
        h = 1024
        if i == 2 and mode == 'budget-metadata-actor-retry':
            h = 1023
        if i == 7:
            if mode == 'budget-too-few-victims':
                h = 2048
            elif mode.startswith('budget-metadata-'):
                h = 1023
        header = [1, 12, 8, 1, 0, 0, 0, -1, 1] + [0] * 8 + [w * h] * 8 + [0] * 8
        art = struct.pack('<33i', *header) + struct.pack('<I', 0x884422) * 256
        art += struct.pack('<7i', w, h, w * h, -1, 1, -2, 1) + bytes([2]) * (w * h)
        path = f'art/part{i}.art'
        (root / path).write_bytes(art)
        rgba = bytes([32 + i, 0x7e, 0x92, 0xff])
        png = (bytes([137, 80, 78, 71, 13, 10, 26, 10])
               + chunk(b'IHDR', struct.pack('>2I5B', w * 2, h * 2, 8, 6, 0, 0, 0))
               + chunk(b'sRGB', bytes([0]))
               + chunk(b'IDAT', zlib.compress((bytes([0]) + rgba * (w * 2)) * (h * 2)))
               + chunk(b'IEND', b''))
        if i == 7 and mode in ('budget-queued', 'budget-corrupt', 'budget-metadata-corrupt'):
            png = png[:-12]  # hash matches, but the selected image cannot decode
        name = f'{i}.png'
        (images / name).write_bytes(png)
        frames = [dict(rotation=0, frame=0, palette=0, logical_size=[w, h], anchor=[-1, 1], offset=[-2, 1],
                       image=f'images/{name}', image_sha256=hashlib.sha256(png).hexdigest())]
        resources.append(dict(art_path=path, source_sha256=hashlib.sha256(art).hexdigest(), rotations=1,
                              frames_per_rotation=1, action_frame=-1, fps=12, scale=2, frames=frames))
    mouse = [1, 12, 8, 1, 0, 0, 0, -1, 1] + [0] * 8 + [768] * 8 + [0] * 8
    mouse = struct.pack('<33i', *mouse) + struct.pack('<I', 0x884422) * 256
    mouse += struct.pack('<7i', 32, 24, 768, -1, 1, -2, 1) + bytes([2]) * 768
    (root / 'art/mouse.art').write_bytes(mouse)
    manifest = dict(schema_version=1, pack_id='f8-budget-fixture', pack_version='0.1.0',
                    pixel_format='rgba8-srgb-straight', resources=resources)
    (store / version / 'manifest.json').write_text(json.dumps(manifest))
    return store


def run_one(probe, mode):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        store = fixture(root, mode)
        selected = store / ('0' * 64) / 'images/7.png'
        env = dict(os.environ, ARC_HD_STORE=str(store), ARC_HD_STATIC='1', ARC_HD_ACTOR='1',
                   ARC_HD_REMOVE_SELECTED_PNG=str(selected), ARC_BENCH='0',
                   SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software')
        result = subprocess.run([probe, 'sequence', mode], cwd=root, env=env, text=True,
                                capture_output=True, timeout=90)
        if result.returncode:
            raise RuntimeError(f'{mode}: {result.stdout}{result.stderr}')
        print(result.stdout.strip())


def run(probe):
    for mode in ('budget-live', 'budget-queued', 'budget-corrupt', 'budget-disappeared',
                 'budget-too-few-victims', 'budget-retry', 'budget-metadata-valid', 'budget-metadata-corrupt',
                 'budget-metadata-art-changed', 'budget-metadata-actor-retry', 'budget-metadata-static-retry',
                 'budget-metadata-saturated', 'budget-metadata-saturated-pin-change', 'budget-stand-walk', 'budget-stand-walk-full'):
        run_one(probe, mode)
