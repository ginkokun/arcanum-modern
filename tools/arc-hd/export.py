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
MARKER, RECEIPT, SCHEMA = '.arc-hd-export', 'export.json', 'arc-hd-export-1'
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


def layout(meta):
    """Relative file names; sequence folders keep frame order for temporal models."""
    files = []
    for f in meta['frames']:
        cell = f"r{f['rotation']}/{f['frame']:04d}.png"
        f['index_image'] = 'index/' + cell
        f['rgba_images'] = {str(p): f'rgba/p{p}/' + cell for p in meta['palettes']}
        files += [f['index_image'], *f['rgba_images'].values()]
    return files


def inside(out, rel):
    """Refuse any path that leaves OUT through a symlink or a '..'."""
    path = out / rel
    check(Path(os.path.realpath(path)) == Path(os.path.realpath(out)) / rel, f'redirected path: {rel}')
    return path


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:  # never overwrite
        f.write(data)


def clean(out):
    """Remove exactly what the receipt lists, then empty folders. Foreign files are kept."""
    out = Path(out).absolute()
    check(out.is_dir() and not out.is_symlink(), f'not an export folder: {out.name}')
    marker = out / MARKER
    check(marker.is_file() and not marker.is_symlink() and marker.stat().st_size == 0,
          f'no {MARKER} marker; refusing to touch {out.name}')
    receipt = out / RECEIPT
    files = []
    if receipt.exists():
        meta = json.loads(receipt.read_bytes())
        check(meta.get('schema') == SCHEMA and isinstance(meta.get('files'), list), 'bad receipt')
        files = meta['files']
    removed = 0
    for rel in files:
        check(isinstance(rel, str) and rel.endswith('.png') and not Path(rel).is_absolute()
              and '..' not in Path(rel).parts, f'bad receipt entry: {rel!r}')
        path = inside(out, rel)
        if path.is_file():
            path.unlink()
            removed += 1
    receipt.unlink(missing_ok=True)
    marker.unlink()
    for folder in sorted((p for p in out.rglob('*') if p.is_dir() and not p.is_symlink()),
                         key=lambda p: -len(p.parts)):
        if not any(folder.iterdir()):
            folder.rmdir()
    left = sorted(str(p.relative_to(out)) for p in out.rglob('*'))
    if not left:
        out.rmdir()
    check(not left, f'kept {len(left)} files this export did not create: {left[:5]}')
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
    write(out / RECEIPT, json.dumps(meta, indent=1).encode())
    try:
        for f, indices in zip(meta['frames'], frames, strict=True):
            w, h = f['logical_size']
            data = png(w, h, 1, indices)
            write(inside(out, f['index_image']), data)
            f['index_sha256'] = sha(data)
            f['rgba_sha256'] = {}
            for p, rel in f['rgba_images'].items():
                data = png(w, h, 4, rgba(indices, colors[int(p)]))
                write(inside(out, rel), data)
                f['rgba_sha256'][p] = sha(data)
        meta['complete'] = True
        (out / RECEIPT).write_bytes(json.dumps(meta, indent=1).encode())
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
