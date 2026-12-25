"""Asset-free F8 fixture: two palettes, playback, pin capacity and bounded tracking."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib


def png(color):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

    pixels = (b'\0' + (color.to_bytes(3, 'big') + b'\xff') * 64) * 48
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', 64, 48, 8, 6, 0, 0, 0))
            + chunk(b'sRGB', b'\0') + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


def run(probe):
    for mode in ('both', 'missing', 'corrupt', 'pins', 'saturated', 'budget', 'source-changed', 'source-short', 'pinned-oversize'):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / 'art').mkdir()
            store = root / 'store'
            version = '0' * 64
            images = store / version / 'images'
            images.mkdir(parents=True)
            (store / 'active').write_text(json.dumps([version]))
            header = [1, 12, 8, 1, 1, 0, 0, -1, 1] + [0] * 8 + [768] * 8 + [0] * 8
            art = struct.pack('<33i', *header) + struct.pack('<I', 0x884422) * 256 + struct.pack('<I', 0x226688) * 256
            art += struct.pack('<7i', 32, 24, 768, -1, 1, -2, 1) + bytes([2]) * 768
            (root / 'art/part0.art').write_bytes(b'' if mode == 'source-short' else art + (b'changed' if mode == 'source-changed' else b''))
            (root / 'art/mouse.art').write_bytes(art)
            frames = []
            for palette, color in enumerate((0x00ffff, 0xffff00)):
                if palette == 1 and mode == 'missing':
                    continue
                image = png(color)
                if palette == 1 and mode == 'corrupt':
                    image = image[:-12]  # remove IEND but retain the matching checksum
                name = f'{palette}.png'
                (images / name).write_bytes(image)
                frames.append(dict(rotation=0, frame=0, palette=palette, logical_size=[32, 24], anchor=[-1, 1],
                                   offset=[-2, 1], image=f'images/{name}',
                                   image_sha256=hashlib.sha256(image).hexdigest()))
            source = dict(art_path='art/part0.art', source_sha256=hashlib.sha256(art).hexdigest(), rotations=1,
                          frames_per_rotation=1, action_frame=-1, fps=12, scale=2, frames=frames)
            resources = [source]
            if mode in ('source-changed', 'source-short'):
                (root / 'art/part1.art').write_bytes(art)
                resources.append(dict(source, art_path='art/part1.art'))
            has_actor = mode in ('pins', 'saturated', 'pinned-oversize')
            if has_actor:
                header[7:9] = [2, 3]
                actor = struct.pack('<33i', *header) + art[132:132 + 2048]
                actor += struct.pack('<7i', 32, 24, 768, -1, 1, -2, 1) * 3 + bytes([2]) * (3 * 768)
                if mode == 'pinned-oversize':
                    # Keep staged images legal below the same deliberately small ART ceiling.
                    actor += bytes(131072)
                actor_path = 'art/actor/part2.art' if mode == 'pins' else 'art/part2.art'
                (root / actor_path).parent.mkdir(exist_ok=True)
                (root / actor_path).write_bytes(actor)
                if mode == 'pins':
                    placeholder = actor[:1156] + struct.pack('<I', 0x662266) * 256 + actor[2180:]
                    (root / 'art/badart.art').write_bytes(placeholder)
                sequence = [dict(frame, frame=i) for frame in frames for i in range(3)]
                resources.append(dict(source, art_path=actor_path, source_sha256=hashlib.sha256(actor).hexdigest(),
                                      frames_per_rotation=3, action_frame=2, frames=sequence))
            manifest = dict(schema_version=1, pack_id='f8-fixture', pack_version='0.1.0',
                            pixel_format='rgba8-srgb-straight', resources=resources)
            (store / version / 'manifest.json').write_text(json.dumps(manifest))
            env = dict(os.environ, ARC_HD_STORE=str(store), ARC_HD_STATIC='1', ARC_HD_ACTOR=str(int(has_actor)),
                       ARC_BENCH='0', SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software')
            result = subprocess.run([probe, 'sequence', mode], cwd=root, env=env, text=True, capture_output=True, timeout=30)
            if result.returncode:
                raise RuntimeError(f'{mode}: {result.stdout}{result.stderr}')
            expected = 0 if mode in ('both', 'pinned-oversize') else 1
            if mode in ('source-changed', 'source-short'):
                assert result.stderr.count('(source_mismatch)') == 1, (mode, result.stderr)
            if result.stderr.count('HD: original for ') != expected:
                raise RuntimeError(f'{mode}: expected {expected} sequence diagnostics: {result.stderr}')
            print(result.stdout.strip())
