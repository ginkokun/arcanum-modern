"""Run the prepared recipe end to end using newly drawn PNGs and a synthetic ART."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zlib


PALETTES = (0, 2)  # Deliberately nonconsecutive native slots.
ART = 'art/unit.art'


def png(palette, rotation, frame, *, wrong_size=False, bad_filter=False, edited=False, metadata=False):
    w, h = 2 * (3 + rotation % 2) + 2 * wrong_size, 2 * (2 + frame)

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

    rows = bytearray()
    for y in range(h):
        row = b''.join(bytes((1 + 16 * palette + 2 * rotation + frame + edited, x + 1, y + 3,
                              128 + x + y if x + y else 0)) for x in range(w))
        if y % 2:
            rows.append(5 if bad_filter else 1)  # Also exercise a real nonzero PNG row filter.
            rows.extend((n - (row[x - 4] if x >= 4 else 0)) % 256 for x, n in enumerate(row))
        else:
            rows.extend(b'\0' + row)
    body = zlib.compress(rows)
    mid = len(body) // 2
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', w, h, 8, 6, 0, 0, 0))
            + (chunk(b'sRGB', b'\0') if palette == 0 else b'')  # Also accepts untagged sRGB.
            + (chunk(b'tEXt', b'Title\0Authored test pixels') if metadata else b'')
            + chunk(b'IDAT', body[:mid]) + chunk(b'IDAT', body[mid:]) + chunk(b'IEND', b''))


def fixture(root):
    install = root / 'scene'
    source = install / 'data' / ART
    source.parent.mkdir(parents=True)
    pixels, records = [], []
    for r in range(8):
        for f in range(2):
            w, h = 3 + r % 2, 2 + f
            records.append(struct.pack('<7i', w, h, w * h, f - 1, r - 3, f - 2, -r))
            pixels.append(bytes([2]) * (w * h))
    lengths = [len(pixels[r * 2]) + len(pixels[r * 2 + 1]) for r in range(8)]
    header = [0, 13, 8, 1, 0, 1, 0, 2, 2] + [0] * 8 + lengths + [0] * 8
    art = struct.pack('<33i', *header)
    art += struct.pack('<256I', *[0x581000 + i for i in range(256)])
    art += struct.pack('<256I', *[0x245000 + i for i in range(256)])
    art += b''.join(records + pixels)
    source.write_bytes(art)
    digest = hashlib.sha256(art).hexdigest()
    spec = root / 'spec.json'
    spec.write_text(json.dumps([['walk', [[ART, digest + '@data/' + ART]]]]))
    frames = root / 'frames'
    # Directory order must not select the palette, rotation or frame.
    for p in reversed(PALETTES):
        for r in reversed(range(8)):
            for f in reversed(range(2)):
                path = frames / ART / f'rgba/p{p}/r{r}/{f:04d}.png'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(png(p, r, f))
    return install, spec, frames, digest


def tree_bytes(directory):
    return {p.relative_to(directory): p.read_bytes() for p in directory.rglob('*') if p.is_file()}


def kit_preflight(root, builder, install, spec):
    # Exercise the production consumer's imported plan contract via its normal CLI.
    tool = Path(__file__).resolve().parents[2] / 'tools/hd-production-kit/assemble.py'
    kit, work = root / 'kit', root / 'kit-work'
    assembled = subprocess.check_output([sys.executable, '-I', '-B', tool, builder.parent, kit],
                                        text=True, timeout=30)
    pin = json.loads(assembled)['lock_sha256']
    result = subprocess.run([sys.executable, '-I', '-B', kit / 'kit.py', 'preflight',
                             '--lock-sha256', pin, '--owned-local',
                             '--input', install, '--spec', spec, '--work', work],
                            capture_output=True, text=True, timeout=30)
    assert not work.exists(), 'preflight must not create a work root'
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    planned, ok = [json.loads(line) for line in result.stdout.splitlines()]
    assert ok == dict(event='ok', command='preflight')
    assert planned['event'] == 'planned' and planned['recipe'] == 'nearest' and planned['images'] == 32
    assert planned['required_bytes'] > 0 and planned['weights'] == []
    print('PASS: production kit preflight uses the live nearest plan contract')


def smoke(root, builder, probe):
    install, spec, frames, digest = fixture(root)
    kit_preflight(root, builder, install, spec)
    store, second, refused = (root / s for s in ('store', 'second', 'refused'))

    def run(op, target=store, *, error=None):
        p = subprocess.run([sys.executable, '-I', '-B', builder, op, target, install,
                            'Arcanum', 'prepared', spec, frames, '--owned-local'],
                           capture_output=True, text=True, timeout=30)
        if error is not None:
            assert p.returncode != 0 and not p.stdout and error in p.stderr, (op, p.stdout, p.stderr)
            assert 'arc-hd prepared:' in p.stderr, p.stderr
            return
        assert p.returncode == 0 and re.fullmatch('[a-f0-9]{64}\n', p.stdout), (op, p.stdout, p.stderr)
        return p.stdout.strip()

    version = run('build')
    assert not (store/'active').exists()
    assert run('build', second) == run('verify') == run('verify', second) == version
    assert tree_bytes(store) == tree_bytes(second)
    manifest = json.loads((store / version / 'manifest.json').read_bytes())
    assert set(manifest) == {'schema_version', 'pack_id', 'pack_version', 'pixel_format', 'resources'}
    assert manifest['schema_version'] == 1 and manifest['pixel_format'] == 'rgba8-srgb-straight'
    resource, = manifest['resources']
    assert {k: v for k, v in resource.items() if k != 'frames'} == dict(
        art_path=ART, source_sha256=digest, rotations=8, frames_per_rotation=2,
        fps=13, action_frame=2, scale=2)
    order = [(p, r, f) for p in PALETTES for r in range(8) for f in range(2)]
    paths = set()
    for frame, (p, r, f) in zip(resource['frames'], order, strict=True):
        assert (frame['palette'], frame['rotation'], frame['frame']) == (p, r, f)
        assert frame['logical_size'] == [3 + r % 2, 2 + f]
        assert frame['anchor'] == [f - 1, r - 3] and frame['offset'] == [f - 2, -r]
        image = frame['image']
        assert image not in paths
        paths.add(image)
        assert hashlib.sha256((store / version / image).read_bytes()).hexdigest() == frame['image_sha256']

    assert run('activate') == version and json.loads((store/'active').read_bytes()) == [version]
    env = dict(os.environ, ARC_HD_STORE=str(store), ARC_HD_STATIC='0', ARC_HD_ACTOR='1', ARC_BENCH='0')
    loaded = subprocess.run([probe, 'prepared'], cwd=install/'data', env=env,
                            capture_output=True, text=True, timeout=30)
    assert loaded.returncode == 0 and loaded.stdout.strip() == 'prepared: native 32/32 RGBA frames', (
        loaded.stdout, loaded.stderr)
    print(loaded.stdout.strip())

    before = tree_bytes(store)
    sample = frames / ART / 'rgba/p2/r7/0001.png'
    valid = sample.read_bytes()

    def reject(what):
        # Even with 31 good samples and an already verified store, do not stage or activate.
        run('build', refused, error=what)
        assert not refused.exists()
        for op in ('build', 'verify', 'activate'):
            run(op, error=what)
            assert tree_bytes(store) == before

    sample.unlink()
    reject('missing or non-regular prepared PNG')
    sample.write_bytes(valid)
    alias = sample.with_name('1.png')
    alias.write_bytes(valid)
    reject('unexpected or duplicate prepared entry')
    alias.unlink()
    for data, why in ((png(2, 7, 1, wrong_size=True), 'exact 2×'),
                      (png(2, 7, 1, bad_filter=True), 'invalid PNG scanlines'),
                      (png(2, 7, 1, metadata=True), 'unsupported PNG chunk'),
                      (valid[:-12], 'missing PNG end'),
                      (valid[:-1] + bytes([valid[-1] ^ 1]), 'PNG checksum mismatch')):
        sample.write_bytes(data)
        reject(why)

    sample.unlink()
    sample.symlink_to(frames / ART / 'rgba/p0/r7/0001.png')
    reject('missing or non-regular prepared PNG')
    sample.unlink()
    sample.write_bytes(valid)

    # The scanner itself refuses duplicate ART identities. No new pack is staged.
    original = spec.read_bytes()
    picks = json.loads(original)
    picks[0][1] *= 2
    spec.write_text(json.dumps(picks))
    reject('Duplicate canonical family member')
    spec.write_bytes(original)

    # New valid bytes create a new pack version, never overwrite the selected version.
    sample.write_bytes(png(2, 7, 1, edited=True))
    run('activate', error='arc-hd prepared:')
    assert tree_bytes(store) == before
    revised = run('build')
    assert revised != version and run('verify') == revised
    assert (store/'active').read_bytes() == before[Path('active')]
    assert all((store / path).read_bytes() == data for path, data in before.items())
    print('PASS: prepared build, byte-identical repeat, verify, activation, incomplete/duplicate/invalid refusal')


if __name__ == '__main__':
    builder, probe = [Path(s).resolve(strict=True) for s in sys.argv[1:]]
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp), builder, probe)
