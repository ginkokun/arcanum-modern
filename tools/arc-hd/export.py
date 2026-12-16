"""Offline working-file export of one ART: every rotation, frame and palette. Not a pack.

Run beside the built arc-hd, its reader and arc-hd.py (Linux/macOS build tree; not yet in the Windows kit):
  arc-hd-export.py export OUT ROOT MODULE ART [SHA256@ORIGIN] --owned-local
  arc-hd-export.py clean OUT
"""
import json, os, runpy, shutil, subprocess, sys, zlib
from pathlib import Path

here = Path(__file__).resolve()
builder = runpy.run_path(str(here.with_name('arc-hd.py')))  # reuse the pilot's reader bridge
check, sha, samples = builder['check'], builder['sha'], builder['samples']
MARKER, RECEIPT, PENDING, SCHEMA = '.arc-hd-export', 'export.json', '.export.json.pending', 'arc-hd-export-1'
USAGE = 'usage: export OUT ROOT MODULE ART [SHA256@ORIGIN] --owned-local | clean OUT'


def png(w, h, channels, raw):
    """8-bit grey (1) or straight RGBA (4) PNG, filter 0, no metadata beyond sRGB."""
    def chunk(tag, b):
        return len(b).to_bytes(4, 'big') + tag + b + zlib.crc32(tag + b).to_bytes(4, 'big')
    stride = w * channels
    rows = b''.join(b'\0' + raw[y*stride:(y+1)*stride] for y in range(h))
    ihdr = w.to_bytes(4, 'big') + h.to_bytes(4, 'big') + bytes([8, 0 if channels == 1 else 6, 0, 0, 0])
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + (chunk(b'sRGB', b'\0') if channels == 4 else b'')
            + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))


def rgba(indices, colors):
    """Index 0 is transparent, as in Art::rgba and the pilot builder."""
    out = bytearray(len(indices) * 4)
    for c in range(4):
        out[c::4] = indices.translate(bytes(colors[i][c] for i in range(256)))
    return out


def names(frames, palettes):
    """Relative image names derived from the frame table; sequence folders keep frame order."""
    check(isinstance(palettes, list) and palettes and len(set(palettes)) == len(palettes)
          and all(type(p) is int and 0 <= p <= 3 for p in palettes), 'bad palette slots')
    check(isinstance(frames, list) and 0 < len(frames) <= 32768, 'bad frame table')
    out = []
    for f in frames:
        check(isinstance(f, dict), 'bad frame entry')
        r, n = f.get('rotation'), f.get('frame')
        check(type(r) is int and type(n) is int and 0 <= r <= 7 and 0 <= n <= 4095, 'bad frame entry')
        cell = f'r{r}/{n:04d}.png'
        out.append(('index/' + cell, {str(p): f'rgba/p{p}/' + cell for p in palettes}))
    return out


def layout(meta):
    files = []
    for f, (index, colours) in zip(meta['frames'], names(meta['frames'], meta['palettes'])):
        f['index_image'], f['rgba_images'] = index, colours
        files += [index, *colours.values()]
    return files


def folders(files):
    """Every folder this export creates, deepest first."""
    dirs = {Path(rel).parents[i].as_posix() for rel in files for i in range(len(Path(rel).parts) - 1)}
    return sorted(dirs, key=lambda d: (-d.count('/'), d))


def regular(path, what):
    """An existing plain file of ours: not a link, owned by this user where that is known."""
    st = path.lstat()
    check(path.is_file() and not path.is_symlink(), f'{what} is not a regular file')
    check(not hasattr(os, 'getuid') or st.st_uid == os.getuid(), f'{what} belongs to another user')
    return st


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:  # never overwrite
        f.write(data)


def publish(out, meta):
    """Atomic receipt: the previous receipt stays valid until the new one is complete on disk."""
    tmp = out / PENDING
    if os.path.lexists(tmp):
        regular(tmp, PENDING)
        tmp.unlink()
    with tmp.open('xb') as f:
        f.write(json.dumps(meta, indent=1).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, out / RECEIPT)


def owned(out):
    """Validate the whole folder before anything is changed; return what this export may remove."""
    check(out.is_dir() and not out.is_symlink(), f'not an export folder: {out.name}')
    marker = out / MARKER
    check(os.path.lexists(marker), f'no {MARKER} marker; refusing to touch {out.name}')
    check(regular(marker, MARKER).st_size == 0, f'{MARKER} is not empty')
    receipt, files = out / RECEIPT, []
    if os.path.lexists(receipt):
        check(regular(receipt, RECEIPT).st_size <= 64 << 20, 'receipt too large')
        meta = json.loads(receipt.read_bytes())
        check(isinstance(meta, dict) and meta.get('schema') == SCHEMA, 'bad receipt')
        files = [rel for index, colours in names(meta.get('frames'), meta.get('palettes'))
                 for rel in (index, *colours.values())]
        check(meta.get('files') == files, 'receipt files do not match its frame table')
    else:  # interrupted before the first receipt was published
        check({p.name for p in out.iterdir()} <= {MARKER, PENDING}, 'no receipt; refusing to touch other files')
    for d in folders(files):
        path = out / d
        check(not os.path.lexists(path) or (path.is_dir() and not path.is_symlink()), f'redirected folder: {d}')
    for rel in files:
        path = out / rel
        if os.path.lexists(path):
            regular(path, rel)
            check(Path(os.path.realpath(path)) == Path(os.path.realpath(out)) / rel, f'redirected path: {rel}')
    if os.path.lexists(out / PENDING):
        regular(out / PENDING, PENDING)
    return files


def clean(out):
    """Remove exactly what this export created. Anything else stays, and clean then exits nonzero."""
    out = Path(out).absolute()
    files = owned(out)  # refuses before the first change
    removed = 0
    for rel in files:
        if os.path.lexists(out / rel):
            (out / rel).unlink()
            removed += 1
    (out / PENDING).unlink(missing_ok=True)
    for d in folders(files):
        path = out / d
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    (out / RECEIPT).unlink(missing_ok=True)
    (out / MARKER).unlink()  # last: a crash before here leaves a cleanable folder
    left = sorted(str(p.relative_to(out)) for p in out.iterdir())
    if not left:
        out.rmdir()
    check(not left, f'kept {len(left)} entries this export did not create: {left[:5]}')
    return dict(removed=removed)


def export(out, root, module, art, *rest):
    check(rest[-1:] == ('--owned-local',) and len(rest) in (1, 2), USAGE)
    root = Path(root).resolve()
    out = Path(out).absolute()
    check(root.is_dir(), 'expected an installation root')
    check(not out.resolve().is_relative_to(root), 'OUT must be outside the installation')
    check(not out.exists() and not out.is_symlink(), 'OUT already exists; clean it or choose another')
    scanner = here.with_name('arc-hd.exe' if os.name == 'nt' else 'arc-hd')
    witness = rest[:-1]
    cmd = [scanner, 'plan' if witness else 'scan', root, module, 'export', art, *witness]
    plan = subprocess.run(cmd, capture_output=True, text=True)
    check(plan.returncode == 0, plan.stderr.strip() or 'arc-hd failed')
    (r,) = json.loads(plan.stdout)['resources']
    colors, frames = samples(root, module, r)  # re-reads and checks the scanned hash
    meta = dict(schema=SCHEMA, runtime_verified=bool(witness), frame_ms=1000 / r['fps'],
                **{k: r[k] for k in ('art_path', 'source_sha256', 'source_kind', 'source_location',
                                     'rotations', 'frames_per_rotation', 'fps', 'action_frame',
                                     'palettes', 'frames')})
    files = layout(meta)
    need = sum(w*h*5*len(meta['palettes']) for w, h in (f['logical_size'] for f in meta['frames']))
    check(shutil.disk_usage(out.parent).free > need + (64 << 20), 'insufficient space')
    out.mkdir()
    (out / MARKER).touch(exist_ok=False)
    meta['complete'] = False
    meta['files'] = files  # listed first, so an interrupted export is still cleanable
    publish(out, meta)
    try:
        for f, indices in zip(meta['frames'], frames, strict=True):
            w, h = f['logical_size']
            data = png(w, h, 1, indices)
            write(out / f['index_image'], data)
            f['index_sha256'] = sha(data)
            f['rgba_sha256'] = {}
            for p, rel in f['rgba_images'].items():
                data = png(w, h, 4, rgba(indices, colors[int(p)]))
                write(out / rel, data)
                f['rgba_sha256'][p] = sha(data)
        meta['complete'] = True
        publish(out, meta)
    except BaseException:
        try:
            clean(out)
        except ValueError:
            pass  # the original error matters; clean refused foreign files
        raise
    return dict(out=out.name, rotations=r['rotations'], frames_per_rotation=r['frames_per_rotation'],
                          palettes=r['palettes'], index_images=len(meta['frames']),
                          rgba_images=len(files) - len(meta['frames']), runtime_verified=bool(witness))


def main(argv):
    try:
        check(argv[:1] in (['export'], ['clean']), USAGE)
        if argv[0] == 'clean':
            check(len(argv) == 2, USAGE)
            result = clean(argv[1])
        else:
            check(len(argv) >= 6, USAGE)
            result = export(*argv[1:])
        print(json.dumps(result))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f'arc-hd-export: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
