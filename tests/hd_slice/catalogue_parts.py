"""Asset-free multi-part test. Only builds and verifies; never writes an active slot.

Run with an H8-or-newer built arc-hd.py and the check-hd-manifest test target.
Supply --planner to exercise its generated part specs and eligibility gates.
Resume is optional: pin the exact independently reviewed P1 builder bytes
with --reviewed-resume-builder-sha256. The harness doesn't establish approval.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import tempfile
import zlib

from prepared import ART, PALETTES, fixture, png as authored_png


STATIC = 'art/catalogue-static.art'
HEX64 = re.compile(r'[a-f0-9]{64}')


def write_static(install, root, color=(31, 64, 201, 255)):
    source = install/'data'/STATIC
    pixels = bytes((0, 1, 2, 2, 1, 0, 0, 2, 1))
    header = [1, 12, 8, 1, 0, 0, 0, 0, 1] + [0]*8 + [9]*8 + [0]*8
    art = (struct.pack('<33i', *header) + struct.pack('<256I', *range(256))
           + struct.pack('<7i', 3, 3, 9, -2, 7, -4, 5) + pixels)
    source.write_bytes(art)

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag+data))

    img = root/STATIC/'rgba/p0/r0/0000.png'
    img.parent.mkdir(parents=True)
    pixels = b''.join(b'\0' + bytes(color)*6 for _ in range(6))
    img.write_bytes(b'\x89PNG\r\n\x1a\n' +
                    chunk(b'IHDR', struct.pack('>2I5B', 6, 6, 8, 6, 0, 0, 0)) +
                    chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))
    return [[STATIC, sha256(art).hexdigest()+'@data/'+STATIC]]


def expected_rgba():
    # A separate oracle for the authored fixtures. It derives no bytes or
    # digests from the PNGs, a manifest, or the native report.
    static = [sha256(bytes((31, 64, 201, 255))*36).hexdigest()]
    animation = []
    for palette in (0, 2):
        for rotation in range(8):
            for frame in range(2):
                w, h = 2*(3 + rotation % 2), 2*(2 + frame)
                red = 1 + 16*palette + 2*rotation + frame
                rgba = bytes(component for y in range(h) for x in range(w)
                             for component in (red, x + 1, y + 3, 0 if x == y == 0 else 128 + x + y))
                animation.append(sha256(rgba).hexdigest())
    return static, animation


def child(argv, cwd):
    env = dict(os.environ)
    env.pop('ARC_HD_STORE', None)
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=30)


def ok(result):
    assert result.returncode == 0, (result.args, result.returncode, result.stdout, result.stderr)
    return result.stdout


def native_refusal(result, reason):
    assert (result.returncode, result.stdout, result.stderr) == (1, '', reason+'\n'), result


def no_active(store):
    path = store/'active'
    assert not path.exists() and not path.is_symlink(), 'the synthetic part harness never selects a pack'


def snapshot(store):
    return {path.relative_to(store): (path.stat().st_ino, path.stat().st_mtime_ns, path.read_bytes())
            for path in store.rglob('*') if path.is_file()}


def build_args(builder, op, store, install, spec, frames):
    assert op in ('build', 'verify')
    return [builder, op, store, install, 'Arcanum', 'prepared', spec, frames, '--owned-local']


def trace_resume(builder, *argv):
    # Test-only entry for the later independently approved P1. Count actual
    # encoder and transaction calls, not merely identical resulting pack bytes.
    assert argv[0] == 'build'
    run = runpy.run_path(builder)['run']
    g = run.__globals__
    original_png, original_stage = g['png'], g['stage']
    counts = dict(encodes=0, writes=0)

    def png(*args):
        counts['encodes'] += 1
        return original_png(*args)

    def stage(*args):
        counts['writes'] += 1
        return original_stage(*args)

    g.update(png=png, stage=stage)
    run(*argv)
    print(json.dumps(counts))


def planner_refusals(root, command, authored):
    source = root/'invalid-catalogue.jsonl'
    long_art = 'art/' + 'a'*126 + '/' + 'b'*125 + '.art'
    assert len(long_art.encode('ascii')) == 260
    changes = ((dict(palettes=[2]), 'missing-palette-zero'),
               (dict(art_path=long_art, source_location='data/'+long_art,
                     path_sha256=sha256(long_art.encode()).hexdigest()), 'art-path-length-limit'))
    for resource_updates, reason in changes:
        bad = json.loads(json.dumps(authored))
        bad['resources'][0].update(resource_updates)
        source.write_text(json.dumps(bad)+'\n', encoding='utf-8')
        plan = json.loads(ok(child([*command[:4], source, *command[5:]], root)))
        assert plan['parts'] == [] and plan['totals']['admitted'] == 0, (reason, plan)
        assert plan['exclusions'] == [dict(group=authored['group'], reason=reason)], (reason, plan)


def exercise(root, builder, probe, planner, resume_sha):
    install, animation_spec, animation, _ = fixture(root/'authored')
    static = root/'static-frames'
    moving, = json.loads(animation_spec.read_bytes())
    specs = [write_static(install, static), moving[1]]
    groups = ('static-1', 'animation-1')
    scanner = builder.with_name('arc-hd.exe' if os.name == 'nt' else 'arc-hd')
    catalogue = []
    for group, spec in zip(groups, specs, strict=True):
        report = json.loads(ok(child([scanner, 'plan', install, 'Arcanum', group, *sum(spec, [])], root)))
        assert report['runtime_verified'] is True and len(report['resources']) == 1
        catalogue.append(dict(group=group, resources=report['resources']))

    if planner is not None:
        source = root/'authored-catalogue.jsonl'
        source.write_text(''.join(json.dumps(row)+'\n' for row in catalogue), encoding='utf-8')
        args = [sys.executable, '-I', '-B', planner, source, '--max-members', '1']
        first = ok(child(args, root))
        assert first == ok(child(args, root)), 'planner output is not deterministic'
        parts = json.loads(first)['parts']
        assert len(parts) == 2 and len({part['id'] for part in parts}) == 2
        for part, spec, images in zip(parts, specs, (1, 32), strict=True):
            family, = part['spec']
            assert family[1] == spec and part['images'] == images
        plans = [part['spec'] for part in parts]
        planner_refusals(root, args, catalogue[0])
    else:
        # Keep the no-activation reader test runnable before the planner lands;
        # this fallback only supplies authored specs and claims no planner check.
        plans = [[[group, spec]] for group, spec in zip(groups, specs, strict=True)]

    store = root/'store'
    results = []
    oracle = expected_rgba()
    seen_art = set()
    first_part = None
    for i, (plan, frames, input_row) in enumerate(zip(plans, (static, animation), catalogue, strict=True)):
        spec = root/f'part-{i}.json'
        spec.write_text(json.dumps(plan), encoding='utf-8')
        no_active(store)
        output = ok(child([sys.executable, '-I', '-B', *build_args(builder, 'build', store, install, spec, frames)], root))
        assert HEX64.fullmatch(output.strip()) and len(output.splitlines()) == 1
        version = output.strip()
        no_active(store)
        verified = ok(child([sys.executable, '-I', '-B', *build_args(builder, 'verify', store, install, spec, frames)], root))
        assert verified == output
        pack = store/version
        manifest = json.loads((pack/'manifest.json').read_bytes())
        resource, = manifest['resources']
        source, = input_row['resources']
        assert manifest['schema_version'] == 1 and resource['scale'] == 2
        assert resource['art_path'] not in seen_art
        seen_art.add(resource['art_path'])
        for key in ('art_path', 'source_sha256', 'rotations', 'frames_per_rotation', 'fps', 'action_frame'):
            assert resource[key] == source[key], key
        expected = [dict(f, palette=p) for p in source['palettes'] for f in source['frames']]
        fields = ('palette', 'rotation', 'frame', 'logical_size', 'anchor', 'offset')
        assert [{k: f[k] for k in fields} for f in resource['frames']] == expected
        if i == 0:
            assert len(expected) == 1 and source['rotations'] == source['frames_per_rotation'] == 1
        else:
            assert len(expected) == 32 and source['rotations'] == 8 and source['frames_per_rotation'] == 2
            assert tuple(source['palettes']) == PALETTES and source['action_frame'] == 2
        native = json.loads(ok(child([probe, '--verify-part', pack], root)))
        decoded = sum(w*h*16 for f in expected for w, h in [f['logical_size']])
        assert native == dict(event='verified_v1_part', resources=1, images=len(expected), decoded_bytes=decoded,
                              rgba_sha256=oracle[i]), (i, native)
        if planner is not None:
            part = parts[i]
            assert part['members'] == 1 and part['decoded_bytes'] == decoded
            assert (pack/'manifest.json').stat().st_size <= part['manifest_bytes']
        results.append((version, len(expected), pack))
        if i == 0:
            assert len(list(store.glob('*/manifest.json'))) == 1  # second part hasn't started yet
            first_part = snapshot(store)
        else:
            after_second = snapshot(store)
            assert all(after_second.get(path) == identity for path, identity in first_part.items())
        if resume_sha is not None:
            saved = snapshot(store)
            assert sha256(builder.read_bytes()).hexdigest() == resume_sha
            # Run in a child because the builder's store lock lives until process exit.
            worker = ('import runpy,sys; from pathlib import Path; '
                      'sys.path.insert(0,str(Path(sys.argv[1]).parent)); '
                      "runpy.run_path(sys.argv[1])['trace_resume'](*sys.argv[2:])")
            resumed = ok(child([sys.executable, '-I', '-B', '-c', worker, __file__,
                                *build_args(builder, 'build', store, install, spec, frames)], root))
            resumed_version, counts = resumed.splitlines()
            assert resumed_version == version and json.loads(counts) == dict(encodes=0, writes=0)
            assert snapshot(store) == saved
        no_active(store)

    assert len({version for version, _, _ in results}) == 2
    # Change only a throwaway output of the second part. The other part
    # remains independently loadable; no global selection is consulted.
    first, second = [pack for _, _, pack in results]
    manifest_path = second/'manifest.json'
    original = manifest_path.read_bytes()
    altered = json.loads(original)
    frame = altered['resources'][0]['frames'][0]
    image = second/frame['image']
    kept = image.read_bytes()
    invalid = b'authored bad PNG'
    image.write_bytes(invalid)
    native_refusal(child([probe, '--verify-part', second], root), 'part image digest mismatch')
    frame['image_sha256'] = sha256(invalid).hexdigest()
    manifest_path.write_text(json.dumps(altered), encoding='utf-8')
    native_refusal(child([probe, '--verify-part', second], root), 'part image decode failed')
    assert json.loads(ok(child([probe, '--verify-part', first], root)))['rgba_sha256'] == oracle[0]

    # A valid PNG with changed pixels and a corrected manifest digest still
    # decodes successfully; the independent pixel oracle must see the change.
    wrong_pixels = authored_png(0, 0, 0, edited=True)
    image.write_bytes(wrong_pixels)
    frame['image_sha256'] = sha256(wrong_pixels).hexdigest()
    manifest_path.write_text(json.dumps(altered), encoding='utf-8')
    changed = json.loads(ok(child([probe, '--verify-part', second], root)))['rgba_sha256']
    assert len(changed) == len(oracle[1]) and changed[0] != oracle[1][0] and changed[1:] == oracle[1][1:]

    image.write_bytes(kept)
    manifest_path.write_bytes(original)
    assert json.loads(ok(child([probe, '--verify-part', second], root)))['rgba_sha256'] == oracle[1]
    no_active(store)
    assert seen_art == {STATIC, ART}
    return dict(event='synthetic_catalogue_parts_pass', planner_verified=planner is not None,
                parts=[dict(version=version, images=images) for version, images, _ in results],
                rgba_frames_verified=sum(map(len, oracle)),
                resume_checked=resume_sha is not None, active_slot_present=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('builder', type=Path)
    parser.add_argument('probe', type=Path)
    parser.add_argument('--planner', type=Path)
    parser.add_argument('--reviewed-resume-builder-sha256', help='externally reviewed exact builder SHA-256')
    args = parser.parse_args()
    builder, probe = (p.resolve(strict=True) for p in (args.builder, args.probe))
    planner = args.planner.resolve(strict=True) if args.planner is not None else None
    if args.reviewed_resume_builder_sha256 is not None and (
            not HEX64.fullmatch(args.reviewed_resume_builder_sha256)
            or sha256(builder.read_bytes()).hexdigest() != args.reviewed_resume_builder_sha256):
        parser.error('builder does not match the independently reviewed resume SHA-256')
    with tempfile.TemporaryDirectory() as work:
        result = exercise(Path(work).resolve(), builder, probe, planner, args.reviewed_resume_builder_sha256)
    print(json.dumps(result, sort_keys=True))
