"""Offline pilot only. Python 3.10+ on Linux/macOS or the Windows kit, beside the built arc-hd and reader."""
import ctypes, functools, hashlib, json, os, re, shutil, stat, struct, subprocess, sys, zlib
from pathlib import Path

if os.name == 'nt':
    import msvcrt
else:
    import fcntl

here = Path(__file__).resolve()
reader = ctypes.CDLL(str(here.with_name('arc-hd-reader.dll' if os.name == 'nt' else 'libarc-hd-reader.so')))
reader.native_id.restype = ctypes.c_char_p
sha = lambda b: hashlib.sha256(b).hexdigest()
encode = lambda obj: json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
name = lambda key, n: f'images/{key}_{n}.png'


def image_names(key, count, units=None):
    # The loader lists an image's whole folder on every open. One folder per ART and
    # palette, the set it loads together, keeps that list short.
    if units is None:
        return [name(key, i) for i in range(count)]
    return [f'images/u{u}/{i}.png' for u, i in
            zip((u for u, n in enumerate(units) for _ in range(n)), range(count), strict=True)]


def check(ok, reason):
    if not ok: raise ValueError(reason)

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
# Both write plain v1 PNGs. The second keeps each validated input's own DEFLATE stream.
PREPARED = {'prepared': 'prepared-png-1', 'prepared-deflate': 'prepared-deflate-1'}


def png_header(w, h):
    return struct.pack('>2I5B', w, h, 8, 6, 0, 0, 0)


def png_chunk(tag, body):
    return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag+body))


def stored_size(n):
    return 2 + n + 5 * ((n + 65534) // 65535) + 4


def png(w, h, raw, packed=False):
    # Stored DEFLATE blocks and fixed tags. The caller supplies scanlines with filter bytes,
    # or a complete stream already validated by prepared_rows when packed.
    if packed:
        body = raw
    else:
        body = bytearray(b'\x78\x01')
        for i in range(0, len(raw), 65535):
            block = raw[i:i+65535]
            body += struct.pack('<BHH', i+65535 >= len(raw), len(block), 65535-len(block)) + block
        body += struct.pack('>I', zlib.adler32(raw))
    return (PNG_SIGNATURE + png_chunk(b'IHDR', png_header(w, h)) + png_chunk(b'sRGB', b'\0')
            + png_chunk(b'IDAT', body) + png_chunk(b'IEND', b''))


def prepared_rows(path, w, h, packed=False):
    def require(ok, reason):
        check(ok, f'{path}: {reason}')

    require(not path.is_symlink() and path.is_file(), 'missing or non-regular prepared PNG')
    with path.open('rb') as f:
        data = f.read((17 << 20) + 1)
    require(len(data) <= 17 << 20, 'prepared PNG exceeds 17 MiB')
    require(data.startswith(PNG_SIGNATURE), 'expected a PNG')
    header, body = png_header(w, h), bytearray()
    position, phase, tagged = len(PNG_SIGNATURE), 'header', False
    while position < len(data):
        require(len(data) - position >= 12, 'truncated PNG chunk')
        n, tag = struct.unpack_from('>I4s', data, position)
        end = position + 8 + n
        require(end + 4 <= len(data), 'truncated PNG chunk')
        payload = data[position + 8:end]
        crc, = struct.unpack_from('>I', data, end)
        require(crc == zlib.crc32(tag + payload), 'PNG checksum mismatch')
        position = end + 4
        if phase == 'header':
            require(tag == b'IHDR' and payload == header,
                    f'expected {w}×{h} non-interlaced RGBA8 PNG (exact 2×)')
            phase = 'metadata'
        elif tag == b'sRGB':
            require(phase == 'metadata' and not tagged and payload in (b'\0', b'\1', b'\2', b'\3'),
                    'invalid or duplicate sRGB chunk')
            tagged = True
        elif tag == b'IDAT':
            phase = 'pixels'
            body.extend(payload)
        elif tag == b'IEND':
            require(phase == 'pixels' and not payload and position == len(data), 'invalid PNG end')
            break
        else:
            raise ValueError(f'{path}: unsupported PNG chunk {tag!r}; use only core PNG chunks and optional sRGB')
    else:
        require(False, 'missing PNG end')

    # Validate the complete filtered raster without converting or resampling the pixels.
    stride = w * 4 + 1
    inflater = zlib.decompressobj()
    try:
        rows = inflater.decompress(body, stride * h + 1)
    except zlib.error as exc:
        raise ValueError(f'{path}: invalid PNG pixel stream') from exc
    require(len(rows) == stride * h and inflater.eof and not inflater.unused_data
            and not inflater.unconsumed_tail and all(f <= 4 for f in rows[::stride]),
            'invalid PNG scanlines')
    if packed:
        # Incompressible pixels can grow slightly. The space budget allows 16 KiB of overhead per image.
        require(len(body) <= stored_size(len(rows)) + 4096, 'PNG pixel stream is padded beyond its stored form')
        return bytes(body)
    # Untagged inputs are sRGB; the v1 output always carries the fixed sRGB tag.
    return rows


def matches_prepared(w, h, rows, data, packed=False):
    """Compare witnessed scanlines to an exact v1 PNG without encoding a new frame."""
    if packed:
        return data == png(w, h, rows, True)
    prefix = PNG_SIGNATURE + png_chunk(b'IHDR', png_header(w, h)) + png_chunk(b'sRGB', b'\0')
    tail = png_chunk(b'IEND', b'')
    # Deterministic stored DEFLATE: no copy of either full pixel buffer.
    size = stored_size(len(rows))
    start = len(prefix)
    if (len(data) != start + size + 12 + len(tail) or not data.startswith(prefix)
            or not data.endswith(tail)
            or data[start:start+10] != struct.pack('>I4s', size, b'IDAT') + b'\x78\x01'):
        return False

    position = start + 10
    encoded, original = memoryview(data), memoryview(rows)
    for begin in range(0, len(rows), 65535):
        block = original[begin:begin+65535]
        n = len(block)
        if (encoded[position:position+5] != struct.pack('<BHH', begin+n == len(rows), n, 65535-n)
                or encoded[position+5:position+5+n] != block):
            return False
        position += 5 + n
    return (encoded[position:position+4] == struct.pack('>I', zlib.adler32(rows))
            and encoded[position+4:position+8] == struct.pack('>I', zlib.crc32(encoded[start+4:position+4])))


def frame_entries(resource):
    return [dict(f, palette=p) for p in resource['palettes'] for f in resource['frames']]


def prepared_group(root, group, packed=False):
    images, directories = {}, {}
    for resource in group:
        for f in frame_entries(resource):
            path = (Path(resource['art_path']) / 'rgba' / f"p{f['palette']}"
                    / f"r{f['rotation']}" / f"{f['frame']:04d}.png")
            check(path not in images, f'{path}: duplicate prepared tuple')
            images[path] = [2 * n for n in f['logical_size']]
            for item in (path, *path.parents):
                if item.name:
                    directories.setdefault(item.parent, set()).add(item.name)
    # Check parents first so a redirected directory is never used to find images.
    for rel in sorted(directories, key=lambda p: p.parts):
        directory = root / rel
        check(not directory.is_symlink() and directory.is_dir(), f'{directory}: missing or linked prepared directory')
        for child in directory.iterdir():
            check(child.name in directories[rel], f'{child}: unexpected or duplicate prepared entry')
    return [(w, h, prepared_rows(root / path, w, h, packed)) for path, (w, h) in images.items()]

def samples(root, module, r):
    sizes = [w*h for w,h in (f['logical_size'] for f in r['frames'])]
    data = ctypes.create_string_buffer(1024*len(r['palettes']) + sum(sizes))
    check(reader.load_art(os.fsencode(root), module.encode(), r['art_path'].encode(),
               bytes.fromhex(r['source_sha256']), data, ctypes.c_size_t(len(data))), 'source changed')
    colors, frames, i = {}, [], 0
    for p in r['palettes']:
        colors[p] = [bytes(4)] + [data[j:j+4] for j in range(i+4, i+1024, 4)]
        i += 1024
    for n in sizes:
        frames.append(data[i:i+n])
        i += n
    return colors, frames

def render(root, module, group, recipe, editor=None):
    if recipe == 'editor':
        # Only the witnessed ART defines the boundaries, not the incoming pixels.
        start = 0
        for frame in group[0]['frames']:
            w,h = frame['logical_size']
            stride = 8*w
            end = start + stride*2*h
            rows = b''.join(b'\0'+editor[i:i+stride] for i in range(start,end,stride))
            yield png(2*w,2*h,rows)
            start = end
        return
    cells = [samples(root, module, r) for r in group]
    for j, r in enumerate(group):
        colors, frames = cells[j]
        for p, palette in colors.items():
            if recipe == 'chart':  # Independently drawn asymmetric fixture; never a player recipe.
                check(r['source_sha256']=='92ac8c66f3522425e77e5290455c02a5d481df6bb2942c4f862385a681d61272', 'not the synthetic chart')
            for f, indices in zip(r['frames'], frames):
                w,h = f['logical_size']
                # Only compatible static strips have known adjacency. Outside is a mask.
                def at(x, y):
                    if not 0 <= y < h:
                        return 0
                    if 0 <= x < w:
                        return indices[y*w+x]
                    k = j + (1 if x >= w else -1)
                    if len(frames) == 1 and 0 <= k < len(cells):
                        c, adjacent = cells[k]
                        width,height = group[k]['frames'][0]['logical_size']
                        if len(adjacent) == 1 and height == h and c.get(p) == palette:
                            return adjacent[0][y*width + (width-1 if x < 0 else 0)]
                    return 0
                raw = bytearray()
                for y in range(h*2):
                    raw.append(0)
                    for x in range(w*2):
                        a,b = x//2,y//2
                        v = at(a,b)
                        if recipe == 'corners' and v > 1:
                            dx,dy = 2*(x%2)-1,2*(y%2)-1
                            edge = at(a+dx,b)
                            if (edge > 1 and edge == at(a,b+dy) and at(a-dx,b) == v
                                    and at(a,b-dy) == v and at(a+dx,b+dy) == edge):
                                v = edge
                        if recipe == 'chart' and (x,y) in ((0,0),(1,1),(3,0),(5,4)):
                            v = 4
                        raw += palette[v]
                yield png(w*2,h*2,raw)

def read(path, limit=16<<20):
    check(not path.is_symlink() and path.is_file(), path)
    size = path.stat().st_size
    check(0 <= size <= limit, path)
    with path.open('rb') as f:
        data = f.read(size + 1)
    check(len(data) == size, path)
    return data


def reuse_prepared(pack, names, prepared, old, packed=False):
    if (type(old) is not list or len(old) != len(prepared)
            or not all(type(digest) is str and re.fullmatch('[a-f0-9]{64}', digest) for digest in old)):
        return None
    for image, (w, h, rows), digest in zip(names, prepared, old, strict=True):
        try:
            data = read(pack/image, 17<<20)
        except (OSError, ValueError):
            return None
        if sha(data) != digest or not matches_prepared(w, h, rows, data, packed):
            return None
        del data  # Keep at most one stored output along with the already planned rows.
    return old


def same_file(path, data):
    try:
        return read(path) == data
    except (OSError, ValueError):
        return False

def stage(tmp, path, data):
    tmp.unlink(missing_ok=True)
    with tmp.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f)
    tmp.replace(path)

def folder(path, create):
    if create: path.mkdir(mode=0o700, exist_ok=True)
    check(not path.is_symlink() and path.is_dir(), path)

def preflight(store, version, target, loader=True):
    """Refuse a reserved path with another spelling or type before anything is written or removed.

    Absent paths are fine: an interrupted build leaves them. Unrelated names are ignored.
    Reserved names are lowercase ASCII, so a case variant is refused on every file system.
    """
    pack = store/version
    reserved = {store: {version: True, **dict.fromkeys(
                    ('active', '.arc-hd-store', '.arc-hd-txn', version+'.json',
                     version+'.verified.json'), False)},
                pack: {'images': True, 'manifest.json': False}, pack/'images': {}}
    for key, n in target['groups']:
        for image in image_names(key, n, target.get('units')):
            path = pack/image
            if path.parent not in reserved:
                reserved[path.parent] = {}
                reserved[path.parent.parent][path.parent.name] = True
            reserved[path.parent][path.name] = False
    present = {store}
    for directory, names in reserved.items():  # parents come before their children
        if directory not in present:
            continue
        found = set()
        for n, path in enumerate(directory.iterdir(), 3):  # include . and .. as TIG does
            check(not loader or directory == store or n <= 65536, path)
            if path.name.casefold() not in names:
                continue
            check(path.name in names, f'{path}: conflicting spelling')
            info = path.lstat()
            expected = stat.S_ISDIR if names[path.name] else stat.S_ISREG
            # Windows reparse points include junctions, which are not symlinks.
            check(expected(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
                  f'{path}: unexpected type')
            found.add(path.name)
            present.add(path)
        for missing in names.keys() - found:
            check(not os.path.lexists(directory/missing), f'{directory/missing}: conflicting spelling')


def singleton_resident(resource):
    # The scanner supplies the authoritative wire geometry, not the SPEC or the
    # incoming PNG. A prepared singleton keeps every native palette in one ART
    # resource. Charge both the source and one complete palette as hd_group.c
    # does: 440 + 80 fixed bytes, 28 + 16 metadata bytes per stored frame and
    # four RGBA bytes at 2x scale. These are conservative on smaller ABIs.
    rotations, frames, palettes = (resource[k] for k in ('rotations', 'frames', 'palettes'))
    count = resource['frames_per_rotation']
    check(type(rotations) is int and rotations in (1, 8) and type(count) is int
          and 1 <= count <= 4096 and len(frames) == rotations * count,
          'incomplete prepared singleton')
    check(isinstance(palettes, list) and 1 <= len(palettes) <= 4
          and all(type(p) is int and 0 <= p < 4 for p in palettes)
          and palettes == sorted(set(palettes)) and palettes[0] == 0,
          'invalid prepared singleton palettes')
    for i, frame in enumerate(frames):
        check((frame['rotation'], frame['frame']) == divmod(i, count),
              'incomplete prepared singleton')
    bytes_per_palette = sum(16*w*h for w,h in (f['logical_size'] for f in frames))
    return 520 + 44*len(frames) + bytes_per_palette


def plan(root, module, recipe, spec, editor=None, *, scanner_stderr=None):
    """Compatibility entry point used by the production kit."""
    return _plan(root, module, recipe, spec, editor, scanner_stderr=scanner_stderr)[:3]


def _plan(root, module, recipe, spec, editor=None, *, scanner_stderr=None, frames_root=None):
    check(recipe in ('nearest', 'corners', 'chart', 'editor', *PREPARED), 'unknown recipe')
    groups, seen, size, count, prepared = {}, set(), 0, 0, None
    picks = json.loads(read(Path(spec), 1<<20))
    check(isinstance(picks,list) and 1 <= len(picks) <= 8, 'expected 1..8 families')
    tool = dict(backend='cpu-stored-png-1', recipe=recipe, toolchain=sha(here.read_bytes()),
                native=reader.native_id().decode(), module=module, scale=2, schema_version=1)
    if recipe == 'editor':
        check(len(picks) == 1, 'expected one editor item')
        tool['rgba_sha256'] = sha(editor)
    if recipe in PREPARED:
        check(len(picks) == 1 and frames_root is not None, 'expected one prepared family and FRAMES directory')
        tool['backend'] = PREPARED[recipe]
    for family, members in picks:
        check(isinstance(members,list) and 1 <= len(members) <= 64
              and all(isinstance(m,list) and len(m)==2 for m in members), 'bad group')
        cmd = [here.with_name('arc-hd.exe' if os.name == 'nt' else 'arc-hd'),'plan',root,module,family,*sum(members, [])]
        result = json.loads(subprocess.check_output(cmd, stderr=scanner_stderr))
        by_path = {r['art_path']:r for r in result['resources']}
        group = [by_path[path] for path,witness in members]
        check(result['runtime_verified'] and not seen.intersection(by_path), 'duplicate or unverified')
        seen.update(by_path)
        if recipe == 'editor':
            check(len(group) == 1 and group[0]['rotations'] == 1 and group[0]['palettes'] == [0]
                  and 1 <= len(group[0]['frames']) <= 32, 'expected one rotation, 1..32 frames and palette zero only')
            expected = sum(w*h*16 for w,h in (f['logical_size'] for f in group[0]['frames']))
            check(expected <= 16<<20 and len(editor) == expected, 'expected a complete RGBA sequence (max 16 MiB)')
        for r in group:
            for f in r['frames']:
                w,h = f['logical_size']
                check(max(w,h) <= 8192 and w*h <= 1<<20, 'pilot image budget')
                size += w*h*16*len(r['palettes'])
                count += len(r['palettes'])
        check(count <= 4096, 'pilot pack budget')
        if size > 64<<20:
            # Never weaken the ordinary pilot or multi-ART budget. P2's sole
            # exception is a complete prepared ART in its own part, with all
            # its persistent palettes, each independently <= half the live
            # cache. The builder rechecks this from freshly scanned geometry.
            check(recipe in PREPARED and family == 'prepared-shard' and len(picks) == 1
                  and len(members) == len(group) == len(by_path) == 1, 'pilot pack budget')
            check(singleton_resident(group[0]) <= 64<<20, 'unit-over-resident-share')
        if recipe in PREPARED:
            # Snapshot the complete validated family before touching the store.
            # The fixed encoder maps these ordered sizes and scanlines (streams for
            # prepared-deflate) to unique PNG bytes; the private build key does
            # not require encoding them first.
            prepared = prepared_group(frames_root, group, recipe == 'prepared-deflate')
            tool['prepared_sha256'] = sha(encode([[w, h, sha(rows)] for w, h, rows in prepared]))
            if recipe == 'prepared-deflate':
                tool['units'] = [len(r['frames']) for r in group for _ in r['palettes']]
        # Storage is a local witness, not a render input. Keep full records for the final recheck.
        content = [{k:v for k,v in r.items() if k not in ('source_kind','source_location')} for r in group]
        groups[sha(encode([tool, family, content]))] = group
    counts = [[k,sum(len(r['frames'])*len(r['palettes']) for r in g)] for k,g in groups.items()]
    return dict(tool, groups=counts), groups, size+count*16384+(16<<20), prepared

def run(command, store, *args):
    store = Path(store).absolute()
    if command=='uninstall':
        version, = args
        check(re.fullmatch('[a-f0-9]{64}',version), 'bad version')
    else:
        root, module, recipe, spec, *recipe_args, rights = args
        check(rights=='--owned-local' and command in ('build','verify','attest','activate','rollback'), 'usage')
        check(command != 'attest' or recipe == 'prepared-deflate', 'attest requires prepared-deflate')
        root = Path(root).resolve()
        store_path = store.resolve()
        check(not store_path.is_relative_to(root), 'store inside installation')
        frames_root = None
        if recipe in PREPARED:
            check(len(recipe_args) == 1, 'expected SPEC FRAMES --owned-local for prepared recipe')
            check(not root.is_relative_to(store_path), 'ROOT must be outside STORE')
            frames_root = Path(recipe_args[0]).absolute()
            real_frames = frames_root.resolve()
            for other in (root, store_path):
                check(not real_frames.is_relative_to(other) and not other.is_relative_to(real_frames),
                      'FRAMES, ROOT and STORE must be separate')
        else:
            check(not recipe_args, 'unexpected recipe arguments')
        # The editor checks the PNG against the witnessed ART before sending straight RGBA8.
        editor = sys.stdin.buffer.read((16<<20)+1) if recipe == 'editor' else None
        target, groups, required, prepared = _plan(root, module, recipe, spec, editor, frames_root=frames_root)
        version = sha(encode(target))
    folder(store, command=='build')
    if os.name != 'nt':
        fcntl.flock(os.open(store,os.O_RDONLY), fcntl.LOCK_EX | fcntl.LOCK_NB)  # process lifetime
    marker = store/'.arc-hd-store'
    if command=='build' and not any(store.iterdir()):
        marker.touch(exist_ok=False)
    check(read(marker,0)==b'', 'not a private store')
    if os.name == 'nt':
        # Windows locks may extend beyond EOF. Keep the empty marker unchanged.
        msvcrt.locking(os.open(marker, os.O_RDWR | os.O_BINARY), msvcrt.LK_NBLCK, 1)
    write = functools.partial(stage, store/'.arc-hd-txn')  # one reserved scratch name under lock
    active, pack, receipt = store/'active', store/version, store/(version+'.json')
    verified = store/(version+'.verified.json')
    live = json.loads(read(active,256)) if active.exists() or active.is_symlink() else []
    check(isinstance(live,list) and len(live)<=2 and all(re.fullmatch('[a-f0-9]{64}',v) for v in live), active)
    writing = command=='build' and version not in live
    if command != 'uninstall':
        preflight(store, version, target)
    # Live and rollback bytes are already charged; budget a stage plus replacement.
    check(not writing or shutil.disk_usage(store).free >= required+(17<<20), 'insufficient space')
    # Under the existing store lock and after reserved-name preflight, discard
    # only this resolved version's prior attestation before its full check.
    if command == 'attest':
        verified.unlink(missing_ok=True)
    if writing and not receipt.exists():
        check(not pack.exists() and not pack.is_symlink() and not receipt.is_symlink(), 'unmanaged version')
        verified.unlink(missing_ok=True)
        write(receipt,encode(dict(target=target, hashes={})))
    journal = json.loads(read(receipt))
    check(sha(encode(journal['target']))==version, 'receipt mismatch')
    if command != 'uninstall' and prepared is not None:
        check(type(journal.get('hashes')) is dict and len(groups) == 1
              and len(prepared) == target['groups'][0][1], 'prepared receipt or group mismatch')
    if command=='uninstall':
        counts = journal['target']['groups']
        check(1<=len(counts)<=8 and all(re.fullmatch('[a-f0-9]{64}',k)
              and type(n) is int and 0<n<=4096 for k,n in counts),receipt)
        units = journal['target'].get('units')
        check(units is None or (type(units) is list and len(counts)==1 and len(units)<=256
              and all(type(n) is int and n>0 for n in units) and sum(units)==counts[0][1]),receipt)
        preflight(store, version, journal['target'], loader=False)
        verified.unlink(missing_ok=True)
        subfolders = [pack/'images'/f'u{u}' for u in range(len(units or ()))]
        write(active,encode([] if live[:1]==[version] else [v for v in live if v!=version]))
        for key,n in counts:
            for image in image_names(key,n,units):
                (pack/image).unlink(missing_ok=True)
        for path in (pack/'manifest.json',receipt):
            path.unlink(missing_ok=True)
        for path in (*subfolders, pack/'images', pack):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        return
    # A managed inactive build may now create directories or replace bytes.
    if writing:
        verified.unlink(missing_ok=True)
    folder(pack,writing)
    folder(pack/'images',writing)
    packed = recipe == 'prepared-deflate'
    units = target.get('units')
    for u in range(len(units or ())):
        folder(pack/'images'/f'u{u}', writing)
    resources = []
    for key, group in groups.items():
        frames = []
        for r in group:
            entries = frame_entries(r)
            resources.append(dict({k:r[k] for k in ('art_path','source_sha256','rotations',
                'frames_per_rotation','fps','action_frame')}, scale=2, frames=entries))
            frames.extend(entries)
        if prepared is not None:
            names = image_names(key, len(prepared), units)
            digests = reuse_prepared(pack, names, prepared, journal['hashes'].get(key), packed)
            if digests is None:
                # The active pointer contains both protected versions. Never
                # reconstruct either one, even if its prepared inputs still match.
                check(writing, 'prepared group is incomplete or changed; only inactive builds can repair it')
                digests = []
                for relative, prepared_frame in zip(names, prepared, strict=True):
                    data = png(*prepared_frame, packed)
                    image = pack/relative
                    write(image,data)
                    check(read(image,17<<20)==data,image)
                    digests.append(sha(data))
                    del data
                journal['hashes'][key] = digests
                write(receipt,encode(journal))
            elif writing:
                print('reuse',key,file=sys.stderr)
            for frame, image, digest in zip(frames, names, digests, strict=True):
                frame.update(image=image, image_sha256=digest)
            continue
        cached = None
        # Never substitute a cached image for actual editor input.
        if writing and recipe != 'editor':
            for v in [version]+live:
                previous = json.loads(read(store/(v+'.json')))
                check(sha(encode(previous['target']))==v, 'cache receipt mismatch')
                old = previous['hashes'].get(key,[])
                if len(old) != len(frames):
                    continue
                folder(store/v,False)
                folder(store/v/'images',False)
                paths = [store/v/name(key,i) for i in range(len(old))]
                if all(path.exists() and sha(read(path,17<<20))==d for path,d in zip(paths,old)):
                    cached = (read(path,17<<20) for path in paths)
                    print('reuse',key,file=sys.stderr)
                    break
        images = cached or render(root,module,group,recipe,editor)
        for i,(frame,data) in enumerate(zip(frames,images,strict=True)):
            image = name(key,i)
            if writing and (cached is None or v!=version):
                write(pack/image,data)
            check(read(pack/image,17<<20)==data,image)
            frame.update(image=image,image_sha256=sha(data))
        digests = [f['image_sha256'] for f in frames]
        if writing:
            journal['hashes'][key] = digests
            write(receipt,encode(journal))
        check(journal['hashes'][key]==digests,receipt)
    manifest = encode(dict(schema_version=1,pack_id='arc-pilot',pack_version='0.1.0',
                           pixel_format='rgba8-srgb-straight',resources=resources))
    manifest_path = pack/'manifest.json'
    if writing and (prepared is None or not same_file(manifest_path, manifest)):
        write(manifest_path,manifest)
    check(read(manifest_path)==manifest,'manifest mismatch')
    preflight(store, version, target)  # again over the finished pack
    if command in ('activate','rollback') and live[:1]!=[version]:
        check(command!='rollback' or live[1:]==[version], 'not previous version')
        fresh = _plan(root, module, recipe, spec, editor, frames_root=frames_root)
        check((target, groups) == fresh[:2], 'source or prepared PNG changed during verification'
              if frames_root else 'source changed during verification')
        write(active,encode([version]+live[:1]))
    if command == 'attest':
        # Every frame and the exact canonical manifest have just passed the
        # same checks as verify; publish one deterministic receipt, not a set.
        images = sum(len(resource['frames']) for resource in resources)
        write(verified, encode(dict(schema=1, check='h8-verify-1', recipe='prepared-deflate-1',
                                    version=version, part_id=sha(manifest),
                                    manifest_bytes=len(manifest), images=images)))
    print(version)

if __name__ == '__main__':
    argv = sys.argv[1:]
    if len(argv) > 4 and argv[4] in PREPARED:
        try:
            run(*argv)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as exc:
            print(f'arc-hd prepared: {exc}', file=sys.stderr)
            sys.exit(1)
    else:
        run(*argv)
