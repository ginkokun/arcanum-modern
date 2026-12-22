"""Asset-free A3a proof: prepared-deflate parts, real native sampling and private-store recovery."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile

from catalogue_parts import HEX64, STATIC, expected_rgba, write_static
from prepared import ART, fixture

RECIPE = 'prepared-deflate'
PYTHON = (sys.executable, '-I', '-B')


def command(argv, cwd):
    env = dict(os.environ, ARC_HD_STATIC='1', ARC_HD_ACTOR='1', ARC_HD_AMBIENT='0')
    env.pop('ARC_HD_STORE', None)
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)


def passed(argv, cwd):
    result = command(argv, cwd)
    assert result.returncode == 0, (result.args, result.stdout, result.stderr)
    return result.stdout.strip()


def arc(builder, operation, store, install, spec, frames):
    return [*PYTHON, builder, operation, store, install, 'Arcanum', RECIPE, spec, frames, '--owned-local']


def part(builder, operation, store, install, spec, frames, cwd):
    version = passed(arc(builder, operation, store, install, spec, frames), cwd)
    assert HEX64.fullmatch(version), version
    return version


def capture(paths):
    """Include version directory metadata and separately journaled receipt, never store atime."""
    result = {}
    for path in paths:
        for member in [path, *path.rglob('*')]:
            info = member.stat()
            assert not member.is_symlink() and (member.is_file() or member.is_dir())
            data = sha256(member.read_bytes()).hexdigest() if member.is_file() else None
            result[member] = (info.st_ino, info.st_mtime_ns, data)
    return result


def version_paths(store, slot):
    return (store / slot, store / (slot + '.json'))


def version_hashes(store, slot):
    return {path.relative_to(store).as_posix(): data
            for path, (_, _, data) in capture(version_paths(store, slot)).items()}


def planner_rows(root, builder, planner, install, picks):
    scanner = builder.with_name('arc-hd')
    rows = []
    for group, spec in zip(('first', 'second'), picks, strict=True):
        report = json.loads(passed([scanner, 'plan', install, 'Arcanum', group, *sum(spec, [])], root))
        assert report['runtime_verified'] is True and len(report['resources']) == 1
        rows.append(dict(group=group, resources=report['resources']))
    assert [row['resources'][0]['art_path'] for row in rows] == [STATIC, ART]

    source = root / 'plan.jsonl'
    args = [*PYTHON, planner, source, '--max-members', '1']
    duplicate = dict(group='different-root', resources=rows[0]['resources'])
    for invalid in ([rows[0], duplicate], [duplicate, rows[0]]):
        source.write_text(''.join(json.dumps(row) + '\n' for row in invalid), encoding='utf-8')
        result = command(args, root)
        assert result.returncode != 0 and not result.stdout and 'duplicate-canonical-art' in result.stderr, result
        assert not (root / 'uninterrupted').exists() and not (root / 'resumed').exists()
    source.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    plans = json.loads(passed(args, root))['parts']
    assert len(plans) == 2 and len({p['id'] for p in plans}) == 2
    assert [p['spec'][0][1] for p in plans] == picks
    return [p['spec'] for p in plans]


def fault_worker(mode, builder, store, install, spec, frames):
    """Only invoked by the parent fixture; the only signalled process is this worker."""
    cwd = Path.cwd()
    if mode == 'after-first-verified':
        store = Path(store)
        active = store / 'active'
        protected = (active, *(path for v in json.loads(active.read_bytes()) for path in version_paths(store, v)))
        frozen = capture(protected)
        built = part(builder, 'build', store, install, spec, frames, cwd)
        assert capture(protected) == frozen
        assert part(builder, 'verify', store, install, spec, frames, cwd) == built
        assert capture(protected) == frozen
        print(mode, flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    assert mode == 'second-after-two-images'
    run = runpy.run_path(builder)['run']
    stage = run.__globals__['stage']
    staged = 0

    def stop_after_stage(tmp, dest, data):
        nonlocal staged
        stage(tmp, dest, data)
        if dest.suffix == '.png':
            staged += 1
            if staged == 2:
                print(mode, flush=True)
                os.kill(os.getpid(), signal.SIGKILL)

    run.__globals__['stage'] = stop_after_stage
    run(*arc(builder, 'build', store, install, spec, frames)[4:])
    raise AssertionError('interruption boundary was not reached')


def stop(mode, builder, store, install, spec, frames, cwd):
    result = command([sys.executable, '-B', __file__, '--fault', mode, builder, store, install, spec, frames], cwd)
    assert result.returncode == -signal.SIGKILL and result.stdout.strip() == mode, (mode, result)


def exercise(root, builder, probe, manifest_probe, planner):
    install, animation_spec, animation, _ = fixture(root / 'authored')
    static, prior = root / 'static-frames', root / 'prior-frames'
    first = write_static(install, static)
    alternate = write_static(install, prior, (222, 113, 42, 255))
    second = json.loads(animation_spec.read_bytes())[0][1]
    plans = planner_rows(root, builder, planner, install, [first, second])
    specs = [root / f'part-{i}.json' for i in range(2)]
    prior_spec = root / 'prior.json'
    for path, spec in zip([prior_spec, *specs], [[['prior', alternate]], *plans], strict=True):
        path.write_text(json.dumps(spec), encoding='utf-8')
    frames = [static, animation]
    expected, recovered = root / 'uninterrupted', root / 'resumed'

    def call(op, store, spec, frame_root):
        return part(builder, op, store, install, spec, frame_root, root)

    def pointer(store, slots):
        assert json.loads((store / 'active').read_bytes()) == slots
        art = ART if slots[0] == versions[1] else STATIC
        assert passed([probe, 'a3a-active', store, slots[0], art], root) == 'active-root-selected'

    def verify_native(store, slot, oracle):
        result = json.loads(passed([manifest_probe, '--verify-part', store / slot], root))
        assert result['resources'] == 1 and result['rgba_sha256'] == oracle
        return result

    # Ground truth comes from uninterrupted production CLI builds.
    a = call('build', expected, prior_spec, prior)
    assert call('activate', expected, prior_spec, prior) == a
    expected_protected = (expected / 'active', *version_paths(expected, a))
    expected_frozen = capture(expected_protected)
    versions = []
    for spec, folder in zip(specs, frames, strict=True):
        version = call('build', expected, spec, folder)
        assert capture(expected_protected) == expected_frozen
        assert call('verify', expected, spec, folder) == version
        assert capture(expected_protected) == expected_frozen
        versions.append(version)
    assert len({a, *versions}) == 3
    pointer(expected, [a])
    oracles = expected_rgba()
    expected_native = [verify_native(expected, v, pixels) for v, pixels in zip(versions, oracles, strict=True)]

    assert call('build', recovered, prior_spec, prior) == call('activate', recovered, prior_spec, prior) == a
    protected = (recovered / 'active', *version_paths(recovered, a))
    initial = capture(protected)
    stop('after-first-verified', builder, recovered, install, specs[0], frames[0], root)
    assert capture(protected) == initial
    p, b = versions
    assert not (recovered / b).exists() and not (recovered / (b + '.json')).exists()
    assert verify_native(recovered, p, oracles[0]) == expected_native[0]
    p_frozen = capture(version_paths(recovered, p))
    stop('second-after-two-images', builder, recovered, install, specs[1], frames[1], root)
    assert capture(protected) == initial and capture(version_paths(recovered, p)) == p_frozen
    assert len(list((recovered / b / 'images').rglob('*.png'))) == 2
    assert not (recovered / b / 'manifest.json').exists()
    failed = command(arc(builder, 'activate', recovered, install, specs[1], frames[1]), root)
    assert failed.returncode == 1 and not failed.stdout and 'only inactive builds can repair' in failed.stderr, failed
    assert capture(protected) == initial and capture(version_paths(recovered, p)) == p_frozen
    assert call('build', recovered, specs[1], frames[1]) == b
    assert capture(protected) == initial and capture(version_paths(recovered, p)) == p_frozen
    for v, spec, folder in zip(versions, specs, frames, strict=True):
        assert call('verify', recovered, spec, folder) == v
        assert capture(protected) == initial and capture(version_paths(recovered, p)) == p_frozen
    assert [version_hashes(recovered, v) for v in (a, *versions)] == [
        version_hashes(expected, v) for v in (a, *versions)]
    assert [verify_native(recovered, v, pixels) for v, pixels in zip(versions, oracles, strict=True)] == expected_native

    roots = [recovered / v for v in versions]
    native = [json.loads(passed([probe, 'a3a-roots', *order], install / 'data'))
              for order in (roots, roots[::-1])]
    assert native[0] == native[1]
    assert (native[0]['static_sampled'], native[0]['animation_sampled']) == (1, 32)
    assert 0 < native[0]['resident_bytes'] <= 64 << 20
    # Each control is two independently opened, valid manifests, but lacks one ART key.
    for single, expected_check in zip(roots, ('walk[0] && walk[1]', 'image && image->w'), strict=True):
        missing = command([probe, 'a3a-roots', single, single], install / 'data')
        assert missing.returncode == 1 and not missing.stdout and expected_check in missing.stderr, missing

    def except_pointer():
        return capture(path for path in recovered.iterdir() if path.name != 'active')

    frozen = except_pointer()
    pointer(recovered, [a])
    # The first new part and the prior version both contain STATIC. Do not
    # accept the right ART key through the wrong directory descriptor.
    wrong_slot = command([probe, 'a3a-active', recovered, p, STATIC], root)
    assert wrong_slot.returncode == 1 and not wrong_slot.stdout and 'same directory' in wrong_slot.stderr, wrong_slot
    assert call('activate', recovered, specs[1], frames[1]) == b
    pointer(recovered, [b, a])
    assert except_pointer() == frozen
    assert call('rollback', recovered, prior_spec, prior) == a
    pointer(recovered, [a, b])
    assert except_pointer() == frozen
    return dict(event='synthetic_a3a_pass', roots_in_one_generation=2, input_orders=2,
                matched_native=native[0], duplicate_orders_refused=2, missing_art_controls=2,
                interrupted_after_first_and_mid_second=True, active_and_first_part_unchanged=True,
                invalid_activation_refused=True, wrong_same_art_slot_refused=True,
                rollback_pointer_only=True, versions=versions)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--fault':
        fault_worker(*sys.argv[2:])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for name in ('builder', 'probe', 'manifest_probe', 'planner'):
            parser.add_argument(name, type=Path)
        options = parser.parse_args()
        with tempfile.TemporaryDirectory(prefix='arcanum-a3a-') as tmp:
            result = exercise(Path(tmp).resolve(), *(p.resolve(strict=True) for p in vars(options).values()))
        print(json.dumps(result, sort_keys=True))
