"""Metadata-only CLI tests for the bounded prepared-shard planner."""
import hashlib
import io
import runpy
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
import unittest


PLANNER = Path(__file__).resolve().parents[2] / 'tools/arc-hd/plan_prepared_shards.py'
SHA = '0' * 64


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def art(label, rotations=1, frames=1, palettes=(0,), size=(3, 5)):
    path = f'art/fixture/{label}.art'
    return dict(art_path=path, path_sha256=hashlib.sha256(path.encode()).hexdigest(),
                source_sha256=hashlib.sha256(label.encode()).hexdigest(),
                source_kind='loose', source_location='Data/' + path,
                rotations=rotations, frames_per_rotation=frames, fps=13, action_frame=frames,
                palettes=list(palettes), frames=[
                    dict(rotation=r, frame=f, logical_size=list(size),
                         anchor=[-777 - r, 12], offset=[f - 18, -132])
                    for r in range(rotations) for f in range(frames)])


def group(label, *resources):
    return dict(group=label, resources=list(resources))


def reference_manifest(rows):
    """Serialize tiny dummy v1 metadata using ordinary H8 field/filename rules."""
    next_image = 0
    resources = []
    for row in rows:
        for record in row['resources']:
            frames = []
            for palette in record['palettes']:
                for stored in record['frames']:
                    image = f'images/{SHA}_{next_image}.png'
                    frames.append(dict(stored, palette=palette, image=image, image_sha256=SHA))
                    next_image += 1
            header = {k: record[k] for k in ('art_path', 'source_sha256', 'rotations',
                                             'frames_per_rotation', 'fps', 'action_frame')}
            resources.append(dict(header, scale=2, frames=frames))
    return encoded(dict(schema_version=1, pack_id='arc-pilot', pack_version='0.1.0',
                        pixel_format='rgba8-srgb-straight', resources=resources))


class PlannerTest(unittest.TestCase):
    def invoke(self, rows, *options, status=0):
        raw = rows if isinstance(rows, bytes) else b''.join(encoded(row) + b'\n' for row in rows)
        proc = subprocess.run([sys.executable, '-B', PLANNER, *options, '-'], input=raw,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, (proc.stdout[:100], proc.stderr))
        if status:
            self.assertEqual(proc.stdout, b'')
            return json.loads(proc.stderr)
        self.assertEqual(proc.stderr, b'')
        plan = json.loads(proc.stdout)
        self.assertEqual(plan['status'], 'planned')
        return plan

    def test_exact_default_caps_and_oversize_member_group(self):
        rows = [group('members', *(art(f'member-{n:02d}') for n in range(64))),
                group('images', art('max-images', 8, 128, (0, 1, 2, 3), size=(1, 1))),
                group('decoded', art('max-decoded', frames=4, size=(1024, 1024))),
                group('too-many-members', *(art(f'over-{n:02d}') for n in range(65)))]
        plan = self.invoke(rows)
        self.assertEqual([p['groups'] for p in plan['parts']], [['members'], ['images'], ['decoded']])
        self.assertEqual(plan['parts'][0]['members'], 64)
        self.assertEqual(plan['parts'][1]['images'], 4096)
        self.assertEqual(plan['parts'][2]['decoded_bytes'], 64 << 20)
        self.assertEqual(plan['exclusions'], [dict(group='too-many-members', reason='group-over-limit',
                                                  limits_exceeded=['members'])])

    def test_ordinary_plan_is_byte_identical_to_pinned_old_planner(self):
        rows = [group('before', art('one', frames=3), art('two', 8, 3, (0, 3))),
                group('boundary', art('max-decoded', frames=4, size=(1024, 1024))),
                group('after', art('three', frames=2)), dict(group='known-exclusion', exclude='unsupported-timing')]
        raw = b''.join(encoded(row) + b'\n' for row in rows)
        result = subprocess.run([sys.executable, '-B', PLANNER, '-'], input=raw, capture_output=True, check=True)
        # Deterministic output SHA256 recorded by bb32ea4d for this exact input.
        self.assertEqual(hashlib.sha256(result.stdout).hexdigest(),
                         'b1c21ea926416f97d11e1f97e479abeaf69d51ccd8985ad4c6a61e4ba62c5d65')

    def test_exact_metadata_and_order(self):
        rows = [group('pair', art('still'), art('walk', 8, 8, (0, 3))),
                group('single', art('other', 1, 23))]
        plan = self.invoke(rows)
        part, = plan['parts']
        self.assertEqual(part['groups'], ['pair', 'single'])
        self.assertEqual(part['images'], 152)
        self.assertEqual(part['decoded_bytes'], 152 * 3 * 5 * 16)
        self.assertEqual(part['members'], 3)
        self.assertEqual(part['manifest_bytes'], len(reference_manifest(rows)))
        self.assertEqual(part['spec_bytes'], len(encoded(part['spec'])))
        (family, members), = part['spec']
        self.assertEqual(family, 'prepared-shard')
        for member, source in zip(members, (r for row in rows for r in row['resources']), strict=True):
            self.assertEqual(member, [source['art_path'], source['source_sha256']
                                      + '@' + source['source_location']])

    def test_tight_limits_split_only_between_groups(self):
        rows = [group('pair', art('a', frames=3), art('b', 8, 3, (0, 3))),
                group('single', art('c', frames=2))]
        maximal = self.invoke(rows[:1])['parts'][0]
        for field in ('members', 'images', 'decoded_bytes', 'manifest_bytes'):
            with self.subTest(field=field):
                flag = '--max-' + field.replace('_', '-')
                plan = self.invoke(rows, flag, str(maximal[field]))
                self.assertEqual([p['groups'] for p in plan['parts']], [['pair'], ['single']])
                self.assertEqual([p['manifest_bytes'] for p in plan['parts']],
                                 [len(reference_manifest(rows[:1])), len(reference_manifest(rows[1:]))])
                plan = self.invoke(rows, flag, str(maximal[field] - 1))
                self.assertEqual([p['groups'] for p in plan['parts']], [['single']])
                self.assertEqual(plan['exclusions'], [
                    dict(group='pair', reason='group-over-limit', limits_exceeded=[field])])
        for option, value in (('--max-members', '65'), ('--max-images', '4097'),
                              ('--max-decoded-bytes', '67108865'),
                              ('--max-manifest-bytes', '16777217'), ('--max-members', '0')):
            with self.subTest(option=option, value=value):
                self.assertEqual(self.invoke(rows, option, value, status=2)['reason'],
                                 'limits-must-tighten-pilot')

    def test_invalid_and_oversize_groups_are_whole_exclusions(self):
        partial = art('missing', 8, 2, (0, 3))
        partial['frames'].pop()
        duplicate = art('duplicate', frames=2)
        duplicate['frames'][1] = duplicate['frames'][0].copy()
        traversal = art('outside')
        traversal['source_location'] = 'Data/../other'
        unsafe_art = art('invalid')
        unsafe_art['art_path'] = 'art/../invalid.art'
        rows = [group('one-valid', art('fine')), group('partial', partial),
                group('duplicate-frame', duplicate), group('traversal', traversal),
                group('unsafe-art', unsafe_art),
                group('large-shape', art('wide', size=(8193, 1))),
                group('many-images', art('many', rotations=8, frames=257, palettes=(0, 3))),
                group('many-bytes', art('big', frames=5, size=(1024, 1024))),
                dict(group='ledger-incompatible', exclude='unsupported-timing')]
        plan = self.invoke(rows)
        self.assertEqual([p['groups'] for p in plan['parts']], [['one-valid']])
        self.assertEqual([e['reason'] for e in plan['exclusions']],
                         ['incomplete-frames', 'invalid-frame-order', 'invalid-source-origin',
                          'outside-v1-path', 'image-shape-limit', 'group-over-limit',
                          'unit-over-resident-share', 'unsupported-timing'])
        self.assertEqual(plan['exclusions'][-3]['limits_exceeded'], ['images'])
        self.assertNotIn('limits_exceeded', plan['exclusions'][-2])

    def test_oversized_singleton_resident_share_and_order(self):
        # For N=6, 520 + 44*N = 784; the remaining charge is exactly
        # 16*4,194,255. Three legal 1024² frames plus these three complete
        # geometries make one palette exactly 64 MiB resident.
        edge = art('edge', frames=6, palettes=(0, 2, 3))
        for frame, size in zip(edge['frames'], ((1024, 1024),)*3 +
                               ((1024, 1023), (487, 2), (1, 1)), strict=True):
            frame['logical_size'] = list(size)
        above = art('above', frames=6, palettes=(0, 2, 3))
        for target, original in zip(above['frames'], edge['frames'], strict=True):
            target['logical_size'] = original['logical_size'].copy()
        above['frames'][-1]['logical_size'][0] += 1  # +16 RGBA bytes, smallest step for this geometry
        below = art('below', frames=6, palettes=(0, 2))
        for target, original in zip(below['frames'], edge['frames'], strict=True):
            target['logical_size'] = original['logical_size'].copy()
        below['frames'][4]['logical_size'][0] -= 1
        rows = [group('first', art('ordinary1')), group('edge', edge),
                group('above', above), group('below', below),
                group('end', art('ordinary2'))]
        plan = self.invoke(rows)
        self.assertEqual(plan, self.invoke(rows))
        self.assertEqual([p['groups'] for p in plan['parts']], [['first'], ['edge'], ['below'], ['end']])
        normal, edge_part, below_part, last = plan['parts']
        self.assertEqual(edge_part['resident_share_bytes'], 64 << 20)
        self.assertEqual(below_part['resident_share_bytes'], (64 << 20) - 32)
        self.assertEqual(edge_part['images'], 18)
        self.assertEqual(edge_part['members'], 1)
        self.assertEqual(edge_part['manifest_bytes'], len(reference_manifest(rows[1:2])))
        self.assertEqual(edge_part['decoded_bytes'], ((64 << 20) - 784)*3)
        self.assertEqual(plan['exclusions'], [dict(group='above', reason='unit-over-resident-share')])
        # Geometry advances in multiples of four / sixteen bytes. Lower only
        # the test-time resident threshold by one byte to exercise exact +1.
        planner = runpy.run_path(PLANNER)
        policy = planner['plan']
        policy.__globals__['MAX_RESIDENT_SHARE'] = (64 << 20) - 1
        self.assertEqual(policy(io.BytesIO(encoded(rows[1])+b'\n'), plan['limits'])['exclusions'],
                         [dict(group='edge', reason='unit-over-resident-share')])
        self.assertNotIn('resident_share_bytes', normal)
        self.assertNotIn('resident_share_bytes', last)
        tighter = self.invoke(rows, '--max-decoded-bytes', str((64 << 20)-1))
        self.assertEqual([p['groups'] for p in tighter['parts']], [['first', 'end']])
        self.assertTrue(all(x['reason'] == 'group-over-limit' for x in tighter['exclusions']))
        multi = self.invoke([group('multi', edge, art('second-art'))])
        self.assertEqual(multi['exclusions'], [dict(group='multi', reason='group-over-limit',
                                                   limits_exceeded=['decoded_bytes'])])
        # Missing/duplicated palette/frame never receives the exception.
        partial = json.loads(json.dumps(edge))
        partial['frames'].pop()
        self.assertEqual(self.invoke([group('partial', partial)])['exclusions'][0]['reason'], 'incomplete-frames')
        palette = json.loads(json.dumps(edge)); palette['palettes'] = [0, 2, 2]
        self.assertEqual(self.invoke([group('duplicate-palette', palette)])['exclusions'][0]['reason'], 'invalid-palette-slots')

    def test_family_consistency_prepass_includes_all_equipment_and_animations(self):
        def actor(label, directory, suffix, **kw):
            record = art(label, **kw)
            record['art_path'] = f'art/unique_npc/{directory}/{directory}{suffix}.art'
            record['path_sha256'] = hashlib.sha256(record['art_path'].encode()).hexdigest()
            return record
        blocked = actor('bad', 'synthetic', 'xaa', frames=5, size=(1024, 1024))
        first = actor('first', 'synthetic', 'sbb')
        second = actor('second', 'synthetic', 'xcc', frames=2)
        unaffected = actor('other', 'different', 'xaa')
        rows = [group('before', first), group('different', unaffected), group('blocked', blocked),
                group('after', second)]
        plan = self.invoke(rows)
        self.assertEqual([p['groups'] for p in plan['parts']], [['different']])
        self.assertEqual(plan['exclusions'], [dict(group='before', reason='creature-family-over-resident-share'),
                                             dict(group='blocked', reason='unit-over-resident-share'),
                                             dict(group='after', reason='creature-family-over-resident-share')])
        # Same folder name in a different ART category is not the same model.
        other_category = json.loads(json.dumps(unaffected))
        other_category['art_path'] = 'art/monster/synthetic/syntheticxxxxx.art'
        other_category['path_sha256'] = hashlib.sha256(other_category['art_path'].encode()).hexdigest()
        self.assertEqual(self.invoke(rows+[group('other-category', other_category)])['totals']['admitted'], 2)
        # The classifier never guesses an identity from a malformed actor path.
        malformed = actor('malformed', 'synthetic', 'xx')
        self.assertEqual(self.invoke(rows+[group('ambiguous', malformed)], status=2)['reason'],
                         'ambiguous-creature-family')

        # Combined overflow: 1,025 native frames × four palettes exceeds the
        # image cap as well as decoded bytes. The share refusal must still
        # block sibling animations; a resident-valid multi-cap row remains
        # excluded, but does not claim that budget reason.
        many = actor('many', 'synthetic', 'xaa', frames=1025, palettes=(0, 1, 2, 3), size=(1, 1))
        for f in many['frames'][:5]:
            f['logical_size'] = [1024, 1024]
        combined = [group('earlier', first), group('multi-cap', many), group('later', second)]
        rejected = self.invoke(combined)
        self.assertEqual(rejected['parts'], [])
        self.assertEqual(rejected['exclusions'], [dict(group='earlier', reason='creature-family-over-resident-share'),
                                                 dict(group='multi-cap', reason='unit-over-resident-share'),
                                                 dict(group='later', reason='creature-family-over-resident-share')])
        many['frames'][4]['logical_size'] = [1, 1]
        many['frames'][3]['logical_size'] = [1, 1]
        many['frames'][2]['logical_size'] = [1, 1]
        both = self.invoke(combined)
        self.assertEqual([p['groups'] for p in both['parts']], [['earlier', 'later']])
        self.assertEqual(both['exclusions'], [dict(group='multi-cap', reason='group-over-limit',
                                                 limits_exceeded=['images', 'decoded_bytes'])])
        # The stricter caller-specified aggregate cap remains a cap and does
        # not invoke the default singleton or family-consistency exception.
        many['frames'][2]['logical_size'] = [1024, 1024]
        many['frames'][3]['logical_size'] = [1024, 1024]
        many['frames'][4]['logical_size'] = [1024, 1024]
        tight = self.invoke(combined, '--max-decoded-bytes', str((64 << 20)-1))
        self.assertEqual([p['groups'] for p in tight['parts']], [['earlier', 'later']])
        self.assertEqual(tight['exclusions'][0]['reason'], 'group-over-limit')

    def test_default_palette_is_required_without_synthesis(self):
        admitted = [group('default', art('default')), group('sparse', art('sparse', palettes=(0, 2)))]
        rows = [admitted[0],
                group('single-nonzero', art('skip-together'), art('p2', palettes=(2,))),
                group('two-nonzero', art('p13', palettes=(1, 3))),
                group('unordered', art('p20', palettes=(2, 0))), admitted[1]]
        plan = self.invoke(rows)
        part, = plan['parts']
        self.assertEqual(part['groups'], ['default', 'sparse'])
        self.assertEqual(part['images'], 3)
        self.assertEqual(part['manifest_bytes'], len(reference_manifest(admitted)))
        self.assertEqual(plan['exclusions'], [
            dict(group='single-nonzero', reason='missing-palette-zero'),
            dict(group='two-nonzero', reason='missing-palette-zero'),
            dict(group='unordered', reason='invalid-palette-slots')])

    def test_runtime_key_and_prepared_component_byte_boundaries(self):
        def archived_art(label, path):
            return dict(art(label), art_path=path, path_sha256=hashlib.sha256(path.encode()).hexdigest(),
                        source_kind='archive', source_location='fixture.dat')

        key_259 = 'art/' + 'a' * 120 + '/' + 'b' * 130 + '.art'
        key_260 = 'art/' + 'c' * 120 + '/' + 'd' * 131 + '.art'
        component_255 = 'art/' + 'e' * 251 + '.art'
        component_256 = 'art/' + 'f' * 252 + '.art'
        scan_512 = 'art/' + 'g' * 250 + '/' + 'h' * 240 + '/' + 'i' * 12 + '.art'
        self.assertEqual([len(p.encode('ascii')) for p in (key_259, key_260, scan_512)],
                         [259, 260, 512])
        self.assertEqual([len(p.split('/')[-1]) for p in (component_255, component_256)],
                         [255, 256])
        admitted = [group('at-key-limit', archived_art('key259', key_259)),
                    group('at-component-limit', archived_art('comp255', component_255))]
        rows = [admitted[0], group('over-key-limit', archived_art('key260', key_260)),
                group('over-component-limit', art('keep-out-with-group'),
                      archived_art('comp256', component_256)),
                group('at-scan-limit', archived_art('scan512', scan_512)), admitted[1]]
        plan = self.invoke(rows)
        part, = plan['parts']
        self.assertEqual(part['groups'], ['at-key-limit', 'at-component-limit'])
        self.assertEqual(part['manifest_bytes'], len(reference_manifest(admitted)))
        self.assertEqual([member[0] for member in part['spec'][0][1]], [key_259, component_255])
        self.assertEqual(plan['exclusions'], [
            dict(group='over-key-limit', reason='art-path-length-limit'),
            dict(group='over-component-limit', reason='art-path-component-limit'),
            dict(group='at-scan-limit', reason='art-path-length-limit')])

    def test_malformed_catalogue_never_yields_partial_stdout(self):
        row = group('a', art('duplicate'))
        for data, reason in (
                ([], 'empty-catalogue'),
                ([row, row], 'duplicate-group-id'),
                ([row, group('b', art('duplicate'))], 'duplicate-canonical-art'),
                (b'{"group":"a","group":"b","exclude":"unsupported-timing"}', 'duplicate-json-key'),
                ([row, dict(group='b', exclude='bad path / secret')], 'invalid-exclusion-reason'),
                ([row, dict(group='b', resources=[])], 'expected-nonempty-resources'),
                (encoded(row) + b'\nnot-json\n', 'invalid-json')):
            with self.subTest(reason=reason):
                self.assertIn(reason, self.invoke(data, status=2)['reason'])

    def test_identity_change_local_to_part_when_membership_is_unchanged(self):
        rows = [group('first', art('a', 8, 2, (0, 3))), group('second', art('b'))]
        before = self.invoke(rows, '--max-members', '1')['parts']
        rows[0]['resources'][0]['frames'][0]['anchor'][0] += 1
        after = self.invoke(rows, '--max-members', '1')['parts']
        self.assertNotEqual(before[0]['id'], after[0]['id'])
        self.assertEqual(before[0]['spec'], after[0]['spec'])
        self.assertEqual(before[1], after[1])

    def test_catalogue_scale_metadata_and_repeat(self):
        # Published counts are sizes only. All paths, geometry, hashes and shapes below are authored.
        admitted, image_count = 13965, 1151038
        special = [art('tiny'), art('animated', 8, 2, (0, 3)),
                   art('long', 8, 29, (0, 1, 2, 3), size=(23, 17))]
        accounted = 1 + 8 * 2 * 2 + 8 * 29 * 4
        quotient, extra = divmod(image_count - accounted, admitted - len(special))
        with tempfile.TemporaryDirectory(prefix='prepared-shards-test-') as name:
            path = Path(name) / 'authored.jsonl'
            started = time.monotonic()
            with path.open('wb') as f:
                for i, record in enumerate(special):
                    f.write(encoded(group(f'group-{i:05d}', record)) + b'\n')
                for i in range(admitted - len(special)):
                    label = f'group-{i+len(special):05d}'
                    f.write(encoded(group(label, art(label, frames=quotient + (i < extra)))) + b'\n')
                for i in range(28):
                    reason = 'outside-v1-path' if i < 15 else 'unsupported-timing'
                    f.write(encoded(dict(group=f'excluded-{i:02d}', exclude=reason)) + b'\n')
            authored_ms = round(1000 * (time.monotonic() - started))
            durations = []
            first = None
            for _ in range(2):
                started = time.monotonic()
                result = subprocess.run([sys.executable, '-B', PLANNER, path],
                                        capture_output=True, check=True, timeout=90)
                durations.append(round(1000 * (time.monotonic() - started)))
                self.assertEqual(result.stderr, b'')
                if first is None:
                    first = result.stdout
                else:
                    self.assertTrue(result.stdout == first, 'non-deterministic catalogue plan')
            started = time.monotonic()
            plan = json.loads(first)
            self.assertEqual(plan['totals']['groups'], admitted + 28)
            self.assertEqual(plan['totals']['admitted'], admitted)
            self.assertEqual(plan['totals']['excluded'], 28)
            self.assertEqual(plan['totals']['members'], admitted)
            self.assertEqual(plan['totals']['images'], image_count)
            self.assertEqual([g for p in plan['parts'] for g in p['groups']],
                             [f'group-{i:05d}' for i in range(admitted)])
            self.assertEqual([e['group'] for e in plan['exclusions']],
                             [f'excluded-{i:02d}' for i in range(28)])
            self.assertEqual(len({p['id'] for p in plan['parts']}), len(plan['parts']))
            for part in plan['parts']:
                for field, cap in plan['limits'].items():
                    self.assertLessEqual(part[field], cap)
            checked_ms = round(1000 * (time.monotonic() - started))
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ['authored.jsonl'])
            peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            print(encoded(dict(event='synthetic-shard-receipt', catalogue_bytes=path.stat().st_size,
                               plan_bytes=len(first), authored_ms=authored_ms, plan_ms=durations,
                               check_ms=checked_ms, parts=len(plan['parts']),
                               peak_child_rss_bytes=peak * (1 if sys.platform == 'darwin' else 1024),
                               maxima={field: max(p[field] for p in plan['parts'])
                                       for field in plan['limits']})).decode(), flush=True)


if __name__ == '__main__':
    unittest.main()
