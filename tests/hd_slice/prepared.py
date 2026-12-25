"""Run the prepared recipe end to end using newly drawn PNGs and a synthetic ART."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib


PALETTES = (0, 2)  # Deliberately nonconsecutive native slots.
ART = 'art/unit.art'


def png(palette, rotation, frame, *, wrong_size=False, bad_filter=False, edited=False, metadata=False,
        compression=-1):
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
    body = zlib.compress(rows, compression)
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


def stored_blocks(builder):
    ns = runpy.run_path(builder)
    png, match, signature, chunk, header = (ns[n] for n in ('png', 'matches_prepared', 'PNG_SIGNATURE',
                                                            'png_chunk', 'png_header'))
    w = h = 128
    rows = (b'\0' + bytes([17, 40, 73, 255])*w)*h
    assert len(rows) > 65535
    exact = png(w, h, rows)
    assert match(w, h, rows, exact)
    assert not match(w, h, rows[:-1]+b'\0', exact)
    # Valid pixels and CRCs alone do not prove canonical pack octets.
    alternate = (signature + chunk(b'IHDR', header(w, h)) + chunk(b'sRGB', b'\0')
                 + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    assert alternate != exact and not match(w, h, rows, alternate)


def traced_build(builder, inject, *argv):
    # The sealed CLI builder runs normally; observe encoder and atomic writes.
    run = runpy.run_path(builder)['run']
    original_png, original_stage = (run.__globals__[key] for key in ('png', 'stage'))
    store = Path(argv[1])
    counts = dict(encoded=0, writes=[])

    def png_call(*args):
        counts['encoded'] += 1
        return original_png(*args)

    def stage_call(tmp, dest, data):
        counts['writes'].append(dest.relative_to(store).as_posix())
        if inject == 'before-attested-repair' and dest.suffix == '.png':
            version = dest.relative_to(store).parts[0]
            assert not (store/(version+'.verified.json')).exists(), 'old receipt before first write'
            raise OSError('authored interruption before repair write')
        if ((inject == 'before-manifest' and dest.name == 'manifest.json')
                or (inject == 'during-images' and counts['encoded'] == 3 and dest.suffix == '.png')):
            raise OSError('authored interruption')
        return original_stage(tmp, dest, data)

    run.__globals__.update(png=png_call, stage=stage_call)
    try:
        run(*argv)
    finally:
        print('trace:', json.dumps(counts), file=sys.stderr)


def resume(root, builder):
    install, spec, frames, _ = fixture(root)
    store, interrupted, partial = (root / s for s in ('clean', 'interrupted', 'partial'))
    sample = frames / ART / 'rgba/p2/r7/0001.png'
    valid = sample.read_bytes()

    def run(op='build', target=store, *, encode=0, writes=None, fail=None, inject=''):
        p = subprocess.run([sys.executable, '-I', '-B', __file__, '--trace', builder, inject,
                            op, target, install, 'Arcanum', 'prepared', spec, frames, '--owned-local'],
                           capture_output=True, text=True, timeout=30)
        if fail:
            assert p.returncode != 0 and not p.stdout and fail in p.stderr, (op, p.stdout, p.stderr)
        else:
            assert p.returncode == 0 and re.fullmatch('[a-f0-9]{64}\n', p.stdout), (op, p.stdout, p.stderr)
        trace, = [json.loads(line[7:]) for line in p.stderr.splitlines() if line.startswith('trace: ')]
        assert trace['encoded'] == encode, (op, inject, trace)
        if writes is not None:
            assert trace['writes'] == writes, (op, inject, trace)
        return p.stdout.strip()

    version = run(encode=32)
    assert not (store/'active').exists()
    before = tree_bytes(store)
    malformed = root/'malformed-receipt'
    malformed.mkdir()
    (malformed/'.arc-hd-store').touch()
    receipt_name = version + '.json'
    for malformed_hashes in ([], None, 'not a mapping'):
        bad_receipt = json.loads(before[Path(receipt_name)])
        bad_receipt['hashes'] = malformed_hashes
        (malformed/receipt_name).write_text(json.dumps(bad_receipt))
        unchanged = tree_bytes(malformed)
        run(target=malformed, writes=[], fail='prepared receipt')
        assert not (malformed/version).exists(), 'invalid receipt created an unmanaged version folder'
        assert tree_bytes(malformed) == unchanged
    assert run(writes=[]) == version  # A complete inactive pack is verified, not rewritten.
    sample.write_bytes(png(2, 7, 1, compression=0))
    assert sample.read_bytes() != valid
    assert run(writes=[]) == version  # Equivalent complete scanlines, different PNG encoding.
    sample.write_bytes(valid)

    run(target=interrupted, encode=32, fail='authored interruption', inject='before-manifest')
    assert not (interrupted/version/'manifest.json').exists()
    assert run(target=interrupted, writes=[version+'/manifest.json']) == version
    run(target=partial, encode=3, fail='authored interruption', inject='during-images')
    assert len(list((partial/version/'images').iterdir())) == 2
    assert run(target=partial, encode=32) == version
    assert before == tree_bytes(store) == tree_bytes(interrupted) == tree_bytes(partial)

    sample.write_bytes(png(2, 7, 1, edited=True))
    revised = run(encode=32)
    assert revised != version and run('verify', writes=[]) == revised
    sample.write_bytes(valid)
    manifest_path = store/version/'manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    original_frame = manifest['resources'][0]['frames'][-1]
    revised_frame = json.loads((store/revised/'manifest.json').read_bytes())['resources'][0]['frames'][-1]
    old = store/version/original_frame['image']
    wrong = (store/revised/revised_frame['image']).read_bytes()
    assert wrong != old.read_bytes()
    old.write_bytes(wrong)  # Consistent stored hashes alone are insufficient.
    original_frame['image_sha256'] = hashlib.sha256(wrong).hexdigest()
    receipt_path = store/(version+'.json')
    receipt = json.loads(receipt_path.read_bytes())
    group, = receipt['hashes'].values()
    group[-1] = original_frame['image_sha256']
    manifest_path.write_text(json.dumps(manifest))
    receipt_path.write_text(json.dumps(receipt))
    assert run(encode=32) == version
    assert all((store/path).read_bytes() == data for path, data in before.items())

    assert run('activate', writes=['active']) == version
    sample.write_bytes(png(2, 7, 1, edited=True))
    assert run('activate', writes=['active']) == revised
    active = store/'active'
    assert json.loads(active.read_bytes()) == [revised, version]
    # The same repair request on either live slot must fail and write nothing.
    for target, frame, prepared in ((version, original_frame, valid),
                                    (revised, revised_frame, png(2, 7, 1, edited=True))):
        sample.write_bytes(prepared)
        packed = store/target/frame['image']
        kept = packed.read_bytes()
        packed.write_bytes(b'authored damaged cache')
        damaged = tree_bytes(store)
        run(writes=[], fail='prepared')
        assert tree_bytes(store) == damaged
        packed.write_bytes(kept)
    sample.write_bytes(valid)
    assert run('rollback', writes=['active']) == version
    assert json.loads(active.read_bytes()) == [version, revised]
    print('PASS: prepared zero-encode repeat/resume, invalid cache rebuild, and live/rollback guard')


def deflate(root, builder, probe=None):
    """The opt-in recipe keeps validated input streams; pixels, metadata and the stored recipe do not change."""
    install, spec, frames, _ = fixture(root)
    store = root / 'store'
    sample = frames / ART / 'rgba/p2/r7/0001.png'
    valid = sample.read_bytes()

    def run(op, recipe='prepared-deflate', *, error=None):
        p = subprocess.run([sys.executable, '-I', '-B', builder, op, store, install, 'Arcanum', recipe,
                            spec, frames, '--owned-local'], capture_output=True, text=True, timeout=30)
        if error is not None:
            assert p.returncode == 1 and not p.stdout and error in p.stderr, (op, p.stdout, p.stderr)
            return
        assert p.returncode == 0 and re.fullmatch('[a-f0-9]{64}\n', p.stdout), (op, p.stdout, p.stderr)
        return p.stdout.strip()

    def chunks(data):
        assert data[:8] == b'\x89PNG\r\n\x1a\n'
        at, found = 8, []
        while at < len(data):
            n, tag = struct.unpack_from('>I4s', data, at)
            found.append((tag, data[at+8:at+8+n]))
            at += n + 12
        return found

    def native(version):
        assert json.loads((store/'active').read_bytes())[0] == version
        if probe is None:
            return
        env = dict(os.environ, ARC_HD_STORE=str(store), ARC_HD_STATIC='0', ARC_HD_ACTOR='1', ARC_BENCH='0')
        loaded = subprocess.run([probe, 'prepared'], cwd=install/'data', env=env,
                                capture_output=True, text=True, timeout=30)
        assert loaded.returncode == 0 and loaded.stdout.strip() == 'prepared: native 32/32 RGBA frames', (
            loaded.stdout, loaded.stderr)

    stored, packed = run('build', 'prepared'), run('build')
    assert stored != packed and run('verify', 'prepared') == stored and run('verify') == packed
    documents = [json.loads((store/v/'manifest.json').read_bytes()) for v in (stored, packed)]
    images = [[f.pop('image') for r in d['resources'] for f in r['frames']] for d in documents]
    digests = [[f.pop('image_sha256') for r in d['resources'] for f in r['frames']] for d in documents]
    assert documents[0] == documents[1]
    order = [(p, r, f) for p in PALETTES for r in range(8) for f in range(2)]
    # One folder per ART and palette, never one flat folder that every open has to list.
    assert images[1] == [f'images/u{i // 16}/{i}.png' for i in range(32)]
    assert all(re.fullmatch(r'images/[a-f0-9]{64}_\d+[.]png', image) for image in images[0])
    for a, b, digest, (p, r, f) in zip(*images, digests[1], order, strict=True):
        old, new = (store/stored/a).read_bytes(), (store/packed/b).read_bytes()
        source = chunks((frames/ART/f'rgba/p{p}/r{r}/{f:04d}.png').read_bytes())
        assert hashlib.sha256(new).hexdigest() == digest
        assert [t for t, _ in chunks(new)] == [b'IHDR', b'sRGB', b'IDAT', b'IEND']
        assert chunks(new)[2][1] == b''.join(d for t, d in source if t == b'IDAT')
        assert chunks(new)[0] == chunks(old)[0]
        assert zlib.decompress(chunks(new)[2][1]) == zlib.decompress(chunks(old)[2][1])

    before = tree_bytes(store)
    assert run('build') == packed and tree_bytes(store) == before
    image = store/packed/images[1][0]
    kept = image.read_bytes()
    # The same pixels in another encoding, and the same length with one changed byte, are both refused.
    for data in ((store/stored/images[0][0]).read_bytes(), kept[:-20] + bytes([kept[-20] ^ 1]) + kept[-19:]):
        image.write_bytes(data)
        run('verify', error='incomplete or changed')
        assert run('build') == packed and tree_bytes(store) == before

    # A missing unit folder is repaired only by an inactive build; a linked one is never followed.
    unit, aside = store/packed/'images/u1', root/'aside'
    unit.rename(aside)
    run('verify', error='images/u1')
    unit.symlink_to(aside, target_is_directory=True)
    for op in ('build', 'verify'):
        run(op, error='images/u1')
    unit.unlink()
    assert run('build') == packed and tree_bytes(store) == before

    # A valid stream padded with empty blocks could defeat the space budget.
    source = chunks(valid)
    pack = zlib.compressobj(0)
    body = pack.compress(zlib.decompress(b''.join(d for t, d in source if t == b'IDAT')))
    body += pack.flush(zlib.Z_FULL_FLUSH)  # byte-aligned, so empty stored blocks can follow
    body += b'\0\0\0\xff\xff'*1000 + pack.flush()
    ihdr = source[0][1]
    chunk = runpy.run_path(builder)['png_chunk']
    sample.write_bytes(valid[:8] + chunk(b'IHDR', ihdr) + chunk(b'IDAT', body) + chunk(b'IEND', b''))
    run('build', error='padded beyond its stored form')
    assert run('build', 'prepared') == stored and tree_bytes(store) == before
    sample.write_bytes(png(2, 7, 1, compression=0))
    other = run('build')  # A different valid stream is different output, so it gets its own version.
    assert other not in (packed, stored)
    sample.write_bytes(valid)

    assert run('activate', 'prepared') == stored
    native(stored)
    assert run('activate') == packed
    native(packed)
    assert run('rollback', 'prepared') == stored
    native(stored)

    # Uninstall removes exactly its own files and folders, also from an interrupted version.
    def uninstall(version):
        p = subprocess.run([sys.executable, '-I', '-B', builder, 'uninstall', store, version],
                           capture_output=True, text=True, timeout=30)
        assert p.returncode == 0, p.stderr
    keep = store/other/'images/u0/user.png'
    keep.write_bytes(b'mine')
    uninstall(other)
    assert [p for p in (store/other).rglob('*') if p.is_file()] == [keep]
    (store/packed/'images/u1/16.png').unlink()
    uninstall(packed)
    assert not (store/packed).exists() and not (store/(packed+'.json')).exists()
    assert json.loads((store/'active').read_bytes()) == [stored] and run('verify', 'prepared') == stored
    print('PASS: prepared-deflate keeps pixels, metadata and stored packs; exact verify, refusal, switch, rollback and uninstall'
          + ('' if probe else ' (native load not checked)'))


def attest(root, builder):
    """H8 verification receipts, using only the ordinary authored prepared fixture."""
    install, spec, frames, _ = fixture(root)
    store, second = root/'store', root/'second'

    def run(op, target=store, recipe='prepared-deflate', error=None, trace=None):
        cmd = [sys.executable, '-I', '-B', builder]
        if trace is not None:
            cmd = [sys.executable, '-I', '-B', __file__, '--trace', builder, trace]
        args = [op, target, install, 'Arcanum', recipe, spec, frames, '--owned-local']
        result = subprocess.run(cmd + args, capture_output=True, text=True, timeout=30)
        if error is not None:
            assert result.returncode != 0 and not result.stdout and error in result.stderr, result.stderr
        else:
            assert result.returncode == 0 and re.fullmatch('[a-f0-9]{64}\n', result.stdout), result.stderr
        if trace is not None:
            written, = [json.loads(line[7:])['writes'] for line in result.stderr.splitlines()
                        if line.startswith('trace: ')]
            if op == 'verify':
                assert not written, written
            if trace == 'before-attested-repair':
                assert len(written) == 1 and written[0].endswith('.png'), written
        return result.stdout.strip()

    version = run('build')
    verified = store/(version+'.verified.json')
    manifest = (store/version/'manifest.json').read_bytes()
    document = json.loads(manifest)
    images = [f['image'] for r in document['resources'] for f in r['frames']]
    assert len(images) == 32
    expected = json.dumps(dict(schema=1, check='h8-verify-1', recipe='prepared-deflate-1',
                               version=version, part_id=hashlib.sha256(manifest).hexdigest(),
                               manifest_bytes=len(manifest), images=32),
                          sort_keys=True, separators=(',', ':')).encode()
    assert not verified.exists()
    before = tree_bytes(store)
    assert run('verify', trace='') == version and tree_bytes(store) == before  # R8: no receipt or writes.
    assert run('attest') == version and verified.read_bytes() == expected
    assert tree_bytes(store) == before | {Path(verified.name): expected}
    with_receipt = tree_bytes(store)
    assert run('verify', trace='') == version and tree_bytes(store) == with_receipt  # R8: existing receipt unchanged.
    assert run('attest') == version and tree_bytes(store) == with_receipt
    print('PASS R8: verify writes nothing, with or without a verification receipt')

    # R7: two independent stores, same witnessed inputs and builder, byte-identical receipt.
    assert run('build', second) == version and run('attest', second) == version
    assert (second/verified.name).read_bytes() == expected
    assert tree_bytes(second) == with_receipt
    print('PASS R7: independent builds/attestations have identical receipts')

    # R5: a missing, empty or replaced stored image invalidates this exact version's receipt.
    image = store/version/images[0]
    kept = image.read_bytes()
    different = (store/version/images[1]).read_bytes()
    assert different != kept
    for replacement in (None, b'', different):
        if replacement is None:
            image.unlink()
        else:
            image.write_bytes(replacement)
        run('attest', error='incomplete or changed')
        assert not verified.exists()
        image.write_bytes(kept)
        assert run('attest') == version and verified.read_bytes() == expected
    print('PASS R5: missing, empty and replaced stored images leave no old receipt')

    # R6: interrupt the first ordinary repair write and check receipt absence at the stage call.
    image.unlink()
    assert verified.exists()
    run('build', trace='before-attested-repair', error='authored interruption before repair write')
    assert not verified.exists() and not image.exists()
    assert run('build') == version and not verified.exists()
    assert run('attest') == version and verified.read_bytes() == expected
    assert run('build') == version and not verified.exists()  # Even reuse invalidates an inactive build.
    assert run('attest') == version
    print('PASS R6: inactive build invalidates before repair write; interrupted and reuse paths covered')

    # An unrecognized ordinary directory at the reserved name refuses without changing other files.
    verified.unlink()
    verified.mkdir()
    before_conflict = tree_bytes(store)
    run('attest', error='unexpected type')
    assert verified.is_dir() and tree_bytes(store) == before_conflict
    verified.rmdir()
    assert run('attest') == version
    # A different prepared input resolves a new version, not an instruction to erase the old receipt.
    sample = frames/ART/'rgba/p2/r7/0001.png'
    original = sample.read_bytes()
    sample.unlink()
    before_plan = tree_bytes(store)
    run('attest', error='missing or non-regular prepared PNG')
    assert tree_bytes(store) == before_plan  # No resolved version; no unrelated receipt invalidation.
    sample.write_bytes(png(2, 7, 1, edited=True))
    revised = run('build')
    assert revised != version and run('attest') == revised and verified.read_bytes() == expected
    revised_receipt = store/(revised+'.verified.json')
    sample.write_bytes(original)
    assert run('verify') == version and verified.read_bytes() == expected
    # A different recipe is not eligible for an H8 receipt.
    run('attest', recipe='prepared', error='attest requires prepared-deflate')
    assert not (store/'active').exists() and not (second/'active').exists()
    result = subprocess.run([sys.executable, '-I', '-B', builder, 'uninstall', store, version],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert not verified.exists() and revised_receipt.is_file()
    assert (second/verified.name).read_bytes() == expected
    assert not (store/version).exists()
    print('PASS: reserved receipt name, recipe scope, unresolved plan, independent version and uninstall')


def conflicts(root, builder):
    """A reserved path with another spelling or type stops build and uninstall before any change."""
    install, spec, frames, _ = fixture(root)
    clean = root / 'store'

    def run(op, store, *args):
        return subprocess.run([sys.executable, '-I', '-B', builder, op, store, *args],
                              capture_output=True, text=True, timeout=30)

    def make(op, store, recipe='prepared-deflate'):
        p = run(op, store, install, 'Arcanum', recipe, spec, frames, '--owned-local')
        assert p.returncode == 0, p.stderr
        return p.stdout.strip()

    def snapshot(directory):
        found = {}
        for base, folders, files in os.walk(directory):
            for name in folders + files:
                path = Path(base) / name
                found[str(path.relative_to(directory))] = (
                    ('link', os.readlink(path)) if path.is_symlink() else
                    'folder' if path.is_dir() else path.read_bytes())
        return found

    def respell(path):
        path.rename(path.with_name('respell'))
        path.with_name('respell').rename(path.with_name(path.name.upper()))
        return path.with_name(path.name.upper())

    def folder_at(path):
        path.unlink(missing_ok=True)
        path.mkdir()
        (path/'user.txt').write_bytes(b'mine')

    def link(path):
        moved = root / f'aside-{len(list(root.iterdir()))}'
        path.rename(moved)
        path.symlink_to(moved, target_is_directory=moved.is_dir())

    version = make('build', clean)
    probe = root / 'case'
    probe.touch()
    sensitive = not (root / 'CASE').exists()
    cases = {
        'unit spelling': lambda s, p: (respell(p/'images/u1')/'16.png').write_bytes(b'sentinel'),
        'image spelling': lambda s, p: respell(p/'images/u1/16.png').write_bytes(b'sentinel'),
        'images spelling': lambda s, p: respell(p/'images'),
        'manifest spelling': lambda s, p: respell(p/'manifest.json'),
        'version spelling': lambda s, p: respell(p),
        'image folder': lambda s, p: folder_at(p/'images/u1/16.png'),
        'manifest folder': lambda s, p: folder_at(p/'manifest.json'),
        'scratch folder': lambda s, p: folder_at(s/'.arc-hd-txn'),
        'image link': lambda s, p: link(p/'images/u1/16.png'),
        'unit link': lambda s, p: link(p/'images/u1'),
        'images link': lambda s, p: link(p/'images'),
        'manifest link': lambda s, p: link(p/'manifest.json'),
        'version link': lambda s, p: link(p),
        'unit file': lambda s, p: (link(p/'images/u1'), (p/'images/u1').unlink(),
                                   (p/'images/u1').write_bytes(b'mine')),
    }
    if sensitive:
        cases['second unit spelling'] = lambda s, p: folder_at(p/'images/U1')
    for number, (label, damage) in enumerate(cases.items()):
        for selected in (False, True):
            store = root / f'conflict-{number}-{selected}'
            shutil.copytree(clean, store)
            if selected:
                assert make('activate', store) == version
            # Repairable damage in the first group folder must stay as it is too.
            (store/version/'images/u0/0.png').write_bytes(b'corrupt')
            damage(store, store/version)
            before = snapshot(store)
            outside = snapshot(root/'frames')
            for op, args in (('build', (install, 'Arcanum', 'prepared-deflate', spec, frames, '--owned-local')),
                             ('uninstall', (version,))):
                p = run(op, store, *args)
                assert snapshot(store) == before, (label, op, 'changed the store')
                assert p.returncode == 1 and ('conflicting spelling' in p.stderr or 'unexpected type' in p.stderr), (
                    label, op, p.stderr)
            assert snapshot(root/'frames') == outside
            shutil.rmtree(store)

    # Unrelated names stay; absent files, folders or the whole version are what an interrupted build leaves.
    pack = clean/version
    (pack/'images/u1/16.png').unlink()
    (pack/'manifest.json').unlink()
    (pack/'images/u9').mkdir()
    (pack/'images/u9/user.png').write_bytes(b'mine')
    (pack/'notes.txt').write_bytes(b'mine')
    assert run('uninstall', clean, version).returncode == 0
    assert snapshot(pack) == {'images': 'folder', 'images/u9': 'folder',
                              'images/u9/user.png': b'mine', 'notes.txt': b'mine'}
    bare = root / 'bare'
    assert make('build', bare) == version
    shutil.rmtree(bare/version)
    assert run('uninstall', bare, version).returncode == 0
    assert snapshot(bare) == {'.arc-hd-store': b'', 'active': b'[]'}

    # A flat prepared-deflate pack from before the unit folders has no units in its receipt.
    make('build', bare)
    target = json.loads((bare/(version+'.json')).read_bytes())['target']
    del target['units']
    encoded = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
    flat = hashlib.sha256(encoded(target)).hexdigest()
    (bare/flat/'images').mkdir(parents=True)
    (bare/(flat+'.json')).write_bytes(encoded(dict(target=target, hashes={})))
    (bare/'active').write_bytes(encoded([flat, version]))
    (key, count), = target['groups']
    for i in range(count):
        (bare/flat/f'images/{key}_{i}.png').write_bytes(b'old')
    (bare/flat/'images/user.png').write_bytes(b'mine')
    assert run('uninstall', bare, flat).returncode == 0
    assert snapshot(bare/flat) == {'images': 'folder', 'images/user.png': b'mine'}
    assert json.loads((bare/'active').read_bytes()) == [] and make('verify', bare) == version
    print(f'PASS: {len(cases)} conflicting paths refused without a change; interrupted and flat packs uninstall '
          f'(case-{"" if sensitive else "in"}sensitive file system)')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--trace':
        traced_build(*sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == '--attest':
        builder = Path(sys.argv[2]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as tmp:
            attest(Path(tmp)/'attest', builder)
    else:
        builder, probe = [Path(s).resolve(strict=True) for s in sys.argv[1:]]
        stored_blocks(builder)
        with tempfile.TemporaryDirectory() as tmp:
            smoke(Path(tmp)/'smoke', builder, probe)
            resume(Path(tmp)/'resume', builder)
            deflate(Path(tmp)/'deflate', builder, probe)
            attest(Path(tmp)/'attest', builder)
            conflicts(Path(tmp)/'conflicts', builder)
