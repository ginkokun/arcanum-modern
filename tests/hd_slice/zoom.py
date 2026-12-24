"""Pin what one zoom step costs today, on a synthetic pack in an HD + Bench build.

Counts only: the times of a software renderer say nothing about a device."""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from static_family import png

PREFIX = 'ARC_BENCH_ZOOM '
COUNTS = ('mounts', 'mount_failures', 'art_flushes', 'target_builds', 'source_checks', 'group_loads', 'decoded_bytes')
FRAMES = (1, 1, 2, 1)  # part2 is the actor; part3 is declared and never drawn
DRAWN = FRAMES[:3]
IMAGE = 6 * 8 * 4
HD_CLASSIC, HD_READY, HD_PACK, HD_MEMORY = 0, 1, 8, 9


def fixture(root):
    (root/'art').mkdir()
    version = 'a'*64
    (root/version/'images').mkdir(parents=True)
    resources = []
    for part, count in enumerate(FRAMES):
        header = [1, 12, 8, 1, 0, 0, 0, -1, count] + [0]*8 + [12*count]*8 + [0]*8
        art = struct.pack('<33i', *header) + struct.pack('<I', 0x884422 + part)*256
        art += struct.pack('<7i', 3, 4, 12, -1, 1, -2, 1)*count + bytes([2]*12)*count
        path = f'art/part{part}.art'
        (root/path).write_bytes(art)
        if not part:
            (root/'art/mouse.art').write_bytes(art)
        frames = []
        for f in range(count):
            data = png(b''.join(b'\0' + b''.join(bytes([40*part + f + 1, x + 1, y + 1, 255]) for x in range(6))
                                for y in range(8)))
            image = f'images/{part}-{f}.png'
            (root/version/image).write_bytes(data)
            frames.append(dict(rotation=0, frame=f, palette=0, logical_size=[3, 4], anchor=[-1, 1],
                               offset=[-2, 1], image=image, image_sha256=sha256(data).hexdigest()))
        resources.append(dict(art_path=path, source_sha256=sha256(art).hexdigest(), rotations=1,
                              frames_per_rotation=count, action_frame=-1, fps=12, scale=2, frames=frames))
    (root/version/'manifest.json').write_text(json.dumps(dict(
        schema_version=1, pack_id='zoom', pack_version='0.1.0', pixel_format='rgba8-srgb-straight',
        resources=resources)))
    (root/'active').write_text(json.dumps([version]))


def probe(exe, mode, switches='1', **extra):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        fixture(root)
        env = {k: v for k, v in os.environ.items() if not k.startswith('ARC_')}
        env.update(ARC_HD_STORE=tmp, ARC_HD_STATIC=switches, ARC_HD_ACTOR=switches, ARC_BENCH='1',
                   ARC_BENCH_ZOOM='1', SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software')
        env.update(extra)
        if mode == 'missing':
            env['ARC_HD_STORE'] = str(root/'none')
        result = subprocess.run([exe, 'zoom', mode], env=env, cwd=root, capture_output=True, text=True, timeout=60)
        if result.returncode or not result.stdout.endswith('done\n'):
            raise SystemExit(f'zoom {mode} failed ({result.returncode}):\n{result.stdout}{result.stderr}')
        steps = [json.loads(line[len(PREFIX):]) for line in result.stderr.splitlines() if line.startswith(PREFIX)]
        return result.stdout, steps


def expect(step, counts, **fields):
    wanted = dict(zip(COUNTS, counts), **fields)
    actual = {k: step[k] for k in wanted}
    if actual != wanted:
        raise SystemExit(f'zoom step differs\nexpected {wanted}\nactual   {actual}')
    # Nested times are subsets, and the step contains its parts.
    assert step['start_ns'] <= step['end_ns']
    assert step['window_ns'] + step['modules_ns'] + step['redraw_ns'] <= step['end_ns'] - step['start_ns']
    assert step['first_redraw_ns'] <= step['redraw_ns'] and step['load_ns'] <= step['redraw_ns']
    assert step['pack_ns'] <= step['window_ns'] + step['redraw_ns']


def main(exe):
    # The baseline before any fix (zoom plan, step 0): one mount, two flushes of
    # the ART cache and a reload of every drawn group on every step.
    reload = [1, 0, 2, 2, len(DRAWN), len(DRAWN), IMAGE*sum(DRAWN)]
    out, steps = probe(exe, 'steps')
    assert [s['step'] for s in steps] == list(range(1, 11))
    for i, step in enumerate(steps, 1):
        expect(step, reload, end='presented', wheels=1, zoom_milli=1500, width=800+16*i, height=600+12*i,
               redraws=1, presents=1, classic_presents=0, hd=1, reason=HD_READY)
        assert 0 < step['wheel_ns'] <= step['start_ns'] and step['pack_ns'] and step['load_ns']
    # Independent of the counters: every step hashes each drawn source and image again.
    assert out.count(f'hashes {len(DRAWN) + sum(DRAWN)}\n') == 10

    quiet, silent = probe(exe, 'steps', ARC_BENCH_ZOOM='0')
    assert not silent and quiet == out, 'the recorder changed the frames or printed without its switch'
    quiet, silent = probe(exe, 'steps', ARC_BENCH='0')
    assert not silent and quiet == out

    # HD without replacements keeps the mount and flushes, and loads nothing. Only
    # the front needs a target: no world draw has physical detail of its own.
    out, steps = probe(exe, 'bare', switches='0')
    assert len(steps) == 10 and out.count('hashes 0\n') == 10
    for step in steps:
        expect(step, [1, 0, 2, 1, 0, 0, 0], end='presented', hd=1, reason=HD_READY)

    # Classic never touches the pack, the ART cache or a target.
    out, steps = probe(exe, 'classic')
    assert len(steps) == 10 and out.count('hashes 0\n') == 10
    for step in steps:
        expect(step, [0]*7, end='presented', wheels=1, redraws=1, presents=1, classic_presents=1,
               hd=0, reason=HD_CLASSIC, pack_ns=0, load_ns=0)

    # A missing store is tried again on every step and never counts as a mount.
    _, steps = probe(exe, 'missing')
    assert len(steps) == 10
    for step in steps:
        expect(step, [0, 1, 0, 0, 0, 0, 0], end='presented', classic_presents=1, hd=0, reason=HD_PACK)

    _, (step,) = probe(exe, 'deferred')
    expect(step, reload, end='presented', wheels=3, redraws=2, presents=2, classic_presents=1, hd=1, reason=HD_READY)

    # The renderer refuses the HD frame once. The step ends with the HD frame, not with the Classic one.
    for mode in ('texture', 'output'):
        _, (step,) = probe(exe, mode)
        expect(step, reload, end='presented', wheels=1, redraws=1, presents=2, classic_presents=1, hd=1, reason=HD_READY)

    # Two resizes before a draw: the first closes the pack, the second mounts it.
    _, (first, second) = probe(exe, 'coalesced')
    expect(first, [0, 0, 1, 0, 0, 0, 0], end='superseded', wheels=1, redraws=0, presents=0, hd=0, reason=-1)
    expect(second, [1, 0, 1, *reload[3:]], end='presented', wheels=0, zoom_milli=0, wheel_ns=0,
           redraws=1, presents=1, hd=1, reason=HD_READY)
    assert first['pack_ns'] and second['pack_ns'], 'closing and mounting are both pack time'

    _, (step,) = probe(exe, 'refused')
    expect(step, [0]*7, end='failed', wheels=1, redraws=0, presents=0, reason=-1)

    _, (step,) = probe(exe, 'memory')
    assert step['hd'] == 0 and step['reason'] == HD_MEMORY and step['mounts'] == 1 and step['art_flushes'] == 2
    assert step['end'] == 'presented' and step['classic_presents'] == 1

    # The process ended before a draw. The second flush is the one of the exit.
    _, (step,) = probe(exe, 'unfinished')
    expect(step, [0, 0, 2, 0, 0, 0, 0], end='unfinished', redraws=0, presents=0)
    print('PASS: zoom step baseline: 1 mount, 2 ART cache flushes, 2 target builds and a reload of all '
          f'{len(DRAWN)} drawn groups; Classic, bare HD, missing store, deferred, refused texture and output, coalesced, refused, '
          'over-budget and unfinished steps; recorder off changes no frame')


if __name__ == '__main__':
    main(str(Path(sys.argv[1]).resolve()))
