"""Synthetic only. Export every rotation, frame and palette of one eight-rotation ART, then clean up."""
import hashlib, json, os, struct, subprocess, sys, tempfile, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_worlded import archive

exporter, scanner = (str(Path(a).resolve()) for a in sys.argv[1:3])
sha = lambda b: hashlib.sha256(b).hexdigest()
KEY, ROTATIONS, FRAMES, SLOTS, FPS, ACTION = 'art/critter/unit.art', 8, 3, (0, 1, 3), 15, 1


def color(p, i):
    return ((i*3 + p*50) & 255) << 16 | ((i*5 + p) & 255) << 8 | (i*7) & 255


def pixels(r, f):
    w, h = 3 + r, 2 + f
    if (r, f) == (7, 2):
        return w, h, bytes(w*h)  # stored with size 0: fully transparent
    return w, h, bytes(0 if (x + y) % 4 == 0 else (x*11 + y*w + r*7 + f*13) % 255 + 1
                       for y in range(h) for x in range(w))


def encode(r, f, data):
    if (r, f) == (7, 2):
        return b''
    if (r + f) % 3 == 0:
        return data  # raw
    out = bytearray()
    for i in range(0, len(data), 127):  # literal runs
        chunk = data[i:i+127]
        out += bytes([128 | len(chunk)]) + chunk
    return bytes(out)


def art():
    cells = [(r, f) for r in range(ROTATIONS) for f in range(FRAMES)]
    heads, body = b'', b''
    for r, f in cells:
        w, h, data = pixels(r, f)
        enc = encode(r, f, data)
        heads += struct.pack('<3I4i', w, h, len(enc), -2 - r, 9 + f, r - 4, -f)
        body += enc
    header = struct.pack('<3I4IiI', 0, FPS, 8, *(p in SLOTS for p in range(4)), ACTION, FRAMES)
    palettes = b''.join(struct.pack('<256I', *(color(p, i) for i in range(256))) for p in SLOTS)
    return header + bytes(96) + palettes + heads + body


def decode_png(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    i, idat, ihdr = 8, b'', None
    while i < len(data):
        n = int.from_bytes(data[i:i+4], 'big')
        tag, body = data[i+4:i+8], data[i+8:i+8+n]
        assert zlib.crc32(tag + body) == int.from_bytes(data[i+8+n:i+12+n], 'big')
        if tag == b'IHDR': ihdr = struct.unpack('>2I5B', body)
        if tag == b'IDAT': idat += body
        i += 12 + n
    w, h, depth, kind = ihdr[:4]
    assert depth == 8 and kind in (0, 6)
    channels = 1 if kind == 0 else 4
    raw = zlib.decompress(idat)
    rows = [raw[y*(w*channels+1):(y+1)*(w*channels+1)] for y in range(h)]
    assert all(row[0] == 0 for row in rows)
    return w, h, channels, b''.join(row[1:] for row in rows)


def tree(path):
    return {str(p.relative_to(path)): sha(p.read_bytes()) for p in sorted(path.rglob('*')) if p.is_file()}


def snapshot(path):
    """lstat view: links and folders are recorded, never followed."""
    out = {}
    for base, dirs, files in os.walk(path):
        for name in dirs + files:
            p = Path(base) / name
            rel = p.relative_to(path).as_posix()
            out[rel] = ('link', os.readlink(p)) if p.is_symlink() else 'dir' if p.is_dir() else sha(p.read_bytes())
    return out


def run(*args, ok=True):
    p = subprocess.run([sys.executable, exporter, *map(str, args)], capture_output=True, text=True, timeout=60)
    if ok:
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)
    assert p.returncode and not p.stdout, (p.returncode, p.stdout, p.stderr)
    return p.stderr


with tempfile.TemporaryDirectory(prefix='arc-hd-export-synthetic-') as tmp:
    tmp = Path(tmp)
    root = tmp / 'game'
    (root / 'modules').mkdir(parents=True)
    data = art()
    decoy = data[:4] + struct.pack('<I', 30) + data[8:]  # shadowed older layer, different bytes
    (root / 'arcanum1.dat').write_bytes(archive([(r'art\critter\unit.art', decoy, True)]))
    (root / 'modules/Arcanum.dat').write_bytes(archive([(r'art\critter\unit.art', data, True)]))
    witness = sha(data) + '@modules/Arcanum.dat'
    before = tree(root)

    scan = subprocess.run([scanner, 'scan', root, 'Arcanum', 'unit', KEY], capture_output=True, text=True)
    assert scan.returncode == 0, scan.stderr
    (scanned,) = json.loads(scan.stdout)['resources']

    out = tmp / 'frames'
    summary = run('export', out, root, 'Arcanum', KEY, witness, '--owned-local')
    assert summary == dict(out='frames', rotations=8, frames_per_rotation=3, palettes=[0, 1, 3],
                           index_images=24, rgba_images=72, runtime_verified=True), summary
    meta = json.loads((out / 'export.json').read_bytes())
    assert meta['complete'] and meta['runtime_verified'] and meta['source_sha256'] == sha(data)
    assert (meta['fps'], meta['action_frame'], meta['frame_ms']) == (FPS, ACTION, 1000 / FPS)
    for k in ('rotations', 'frames_per_rotation', 'fps', 'action_frame', 'palettes', 'source_sha256'):
        assert meta[k] == scanned[k], k
    strip = lambda f: {k: f[k] for k in ('rotation', 'frame', 'logical_size', 'anchor', 'offset')}
    assert [strip(f) for f in meta['frames']] == scanned['frames']  # sizes and offsets match arc-hd scan

    pngs = sorted(str(p.relative_to(out)) for p in out.rglob('*.png'))
    assert len(pngs) == len(meta['files']) == ROTATIONS*FRAMES*(1 + len(SLOTS)) == 96
    assert sorted(meta['files']) == pngs
    assert len([p for p in pngs if p.startswith('rgba/')]) == ROTATIONS*FRAMES*len(SLOTS)
    assert sorted(p.name for p in out.iterdir()) == ['.arc-hd-export', 'export.json', 'index', 'rgba']
    for f in meta['frames']:
        r, n = f['rotation'], f['frame']
        assert f['anchor'] == [-2 - r, 9 + n] and f['offset'] == [r - 4, -n]
        w, h, expected = pixels(r, n)
        image = (out / f['index_image']).read_bytes()
        assert f['index_sha256'] == sha(image) and decode_png(image) == (w, h, 1, expected)
        for p in SLOTS:
            image = (out / f['rgba_images'][str(p)]).read_bytes()
            assert f['rgba_sha256'][str(p)] == sha(image)
            rgba = b''.join(bytes(4) if i == 0 else bytes([color(p, i) >> 16 & 255, color(p, i) >> 8 & 255,
                                                           color(p, i) & 255, 255]) for i in expected)
            assert decode_png(image) == (w, h, 4, rgba), (r, n, p)

    # Refusals leave nothing behind.
    assert 'already exists' in run('export', out, root, 'Arcanum', KEY, witness, '--owned-local', ok=False)
    for args in [(tmp / 'w', root, 'Arcanum', KEY, sha(b'x') + '@modules/Arcanum.dat', '--owned-local'),
                 (tmp / 'w', root, 'Arcanum', KEY, witness),
                 (root / 'inside', root, 'Arcanum', KEY, witness, '--owned-local'),
                 (tmp / 'w', root, 'Arcanum', 'art/critter/missing.art', '--owned-local')]:
        run('export', *args, ok=False)
        assert not Path(args[0]).exists()
    assert run('export', tmp / 'u', root, 'Arcanum', KEY, '--owned-local')['runtime_verified'] is False
    assert run('clean', tmp / 'u') == dict(removed=96) and not (tmp / 'u').exists()

    # Clean removes exactly what it made.
    assert run('clean', out) == dict(removed=96) and not out.exists()
    assert 'no .arc-hd-export marker' in run('clean', root, ok=False) and tree(root) == before

    # Foreign files and folders survive; only this export's own entries go.
    run('export', out, root, 'Arcanum', KEY, witness, '--owned-local')
    (out / 'rgba/p1/notes.txt').write_bytes(b'mine')
    (out / 'index/extra').mkdir()
    (out / 'mine').mkdir()
    (out / 'mine/x.txt').write_bytes(b'mine')
    assert 'did not create' in run('clean', out, ok=False)
    assert snapshot(out) == {'index': 'dir', 'index/extra': 'dir', 'mine': 'dir', 'mine/x.txt': sha(b'mine'),
                             'rgba': 'dir', 'rgba/p1': 'dir', 'rgba/p1/notes.txt': sha(b'mine')}, snapshot(out)
    for p in ('rgba/p1/notes.txt', 'mine/x.txt'): (out / p).unlink()
    for d in ('rgba/p1', 'rgba', 'index/extra', 'index', 'mine', ''): (out / d).rmdir()

    # Every refusal happens before the first change, inside or outside OUT.
    victim = tmp / 'victim'
    (victim / 'r0').mkdir(parents=True)
    (victim / 'r0/0000.png').write_bytes(b'keep')
    (victim / 'export.json').write_bytes(b'keep')
    outside = snapshot(victim)

    def relink(path, target):
        saved = path.read_bytes()
        path.unlink()
        path.symlink_to(target)
        return lambda: (path.unlink(), path.write_bytes(saved))

    def edit(change):
        path = out / 'export.json'
        saved = path.read_bytes()
        path.write_text(json.dumps(change(json.loads(saved))))
        return lambda: path.write_bytes(saved)

    def swap_folder():
        (out / 'rgba/p3').rename(tmp / 'p3-saved')
        (out / 'rgba/p3').symlink_to(victim, target_is_directory=True)
        return lambda: ((out / 'rgba/p3').unlink(), (tmp / 'p3-saved').rename(out / 'rgba/p3'))

    def drop_receipt():
        (out / 'export.json').rename(tmp / 'receipt-saved')
        return lambda: (tmp / 'receipt-saved').rename(out / 'export.json')

    first = 'index/r0/0000.png'
    cases = [
        ('export.json is not a regular file', lambda: relink(out / 'export.json', victim / 'export.json')),
        ('.arc-hd-export is not a regular file', lambda: relink(out / '.arc-hd-export', victim / 'export.json')),
        (f'{first} is not a regular file', lambda: relink(out / first, victim / 'r0/0000.png')),
        ('redirected folder: rgba/p3', swap_folder),
        ('do not match', lambda: edit(lambda m: dict(m, files=m['files'] + ['keep.png']))),
        ('do not match', lambda: edit(lambda m: dict(m, files=['../game/x.png'] + m['files'][1:]))),
        ('do not match', lambda: edit(lambda m: dict(m, files=m['files'][::-1]))),
        ('bad frame entry', lambda: edit(lambda m: dict(m, frames=[dict(m['frames'][0], rotation=9)]))),
        ('bad frame entry', lambda: edit(lambda m: dict(m, frames=['x']))),
        ('bad palette slots', lambda: edit(lambda m: dict(m, palettes=[0, '../x']))),
        ('bad receipt', lambda: edit(lambda m: dict(m, schema='other'))),
        ('no receipt', drop_receipt),
    ]
    run('export', out, root, 'Arcanum', KEY, witness, '--owned-local')
    for message, setup in cases:
        undo = setup()
        state = snapshot(out)
        assert message in run('clean', out, ok=False), message
        assert snapshot(out) == state and snapshot(victim) == outside, message
        undo()
    assert run('clean', out) == dict(removed=96) and not out.exists()
    assert snapshot(victim) == outside and tree(root) == before

    # An error mid-export removes its own partial output; a killed export stays cleanable.
    fail = ('import runpy,sys,os;ns=runpy.run_path(sys.argv[1]);g=ns["main"].__globals__;w=g["write"];n=[0]\n'
            'def bad(p,d):\n n[0]+=1\n if n[0]==9: (os._exit(9) if sys.argv[2]=="kill" else (_ for _ in ()).throw(OSError("injected")))\n w(p,d)\n'
            'g["write"]=bad;sys.exit(ns["main"](sys.argv[3:]))')
    for mode in ('raise', 'kill'):
        target = tmp / mode
        p = subprocess.run([sys.executable, '-c', fail, exporter, mode, 'export', target, root, 'Arcanum', KEY,
                            witness, '--owned-local'], capture_output=True, text=True, timeout=60)
        assert p.returncode, p
        if mode == 'raise':
            assert 'injected' in p.stderr and not target.exists()
        else:
            assert p.returncode == 9 and not json.loads((target / 'export.json').read_bytes())['complete']
            assert run('clean', target) == dict(removed=8) and not target.exists()

    # Receipt publication is atomic: a kill at the final rename keeps the previous receipt usable.
    kill = ('import runpy,sys,os;ns=runpy.run_path(sys.argv[1]);r=os.replace;n=[0]\n'
            'def rep(a,b):\n n[0]+=1\n if n[0]==int(sys.argv[2]): os._exit(9)\n r(a,b)\n'
            'os.replace=rep;sys.exit(ns["main"](sys.argv[3:]))')
    for step, published in ((1, False), (2, True)):
        target = tmp / f'publish{step}'
        p = subprocess.run([sys.executable, '-c', kill, exporter, str(step), 'export', target, root, 'Arcanum', KEY,
                            witness, '--owned-local'], capture_output=True, text=True, timeout=60)
        assert p.returncode == 9, p
        pending = json.loads((target / '.export.json.pending').read_bytes())
        if published:  # all images written; the old receipt is intact and the new one waits
            old = json.loads((target / 'export.json').read_bytes())
            assert not old['complete'] and pending['complete'] and old['files'] == pending['files']
            assert run('clean', target) == dict(removed=96) and not target.exists()
        else:  # killed before the first receipt existed: only the marker and the pending file
            assert sorted(p.name for p in target.iterdir()) == ['.arc-hd-export', '.export.json.pending']
            assert run('clean', target) == dict(removed=0) and not target.exists()
    # A torn pending file next to a valid receipt is ours and goes; the receipt still governs.
    run('export', out, root, 'Arcanum', KEY, witness, '--owned-local')
    (out / '.export.json.pending').write_bytes(b'{"tor')
    assert run('clean', out) == dict(removed=96) and not out.exists()
    # Native action timing is independent of the zero-based image indices.
    active_archive = root / 'modules/Arcanum.dat'
    original_archive = active_archive.read_bytes()
    try:
        for action in (-1, 0, FRAMES, FRAMES + 1):
            native = bytearray(data)
            struct.pack_into('<i', native, 28, action)
            active_archive.write_bytes(archive([(r'art\critter\unit.art', bytes(native), True)]))
            action_witness = sha(native) + '@modules/Arcanum.dat'
            if action > FRAMES:
                err = run('export', out, root, 'Arcanum', KEY, action_witness, '--owned-local', ok=False)
                assert 'Unsupported ART timing' in err and not out.exists(), err
                continue
            assert run('export', out, root, 'Arcanum', KEY, action_witness, '--owned-local')['runtime_verified']
            receipt = json.loads((out / 'export.json').read_bytes())
            assert (receipt['fps'], receipt['action_frame'], receipt['frames_per_rotation']) == (FPS, action, FRAMES)
            assert receipt['frames'][-1]['frame'] == FRAMES - 1
            assert run('clean', out) == dict(removed=96) and not out.exists()
    finally:
        active_archive.write_bytes(original_archive)
    assert tree(root) == before
print('arc-hd export: synthetic rotations, native action bounds and cleanup passed')
