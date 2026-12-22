"""Plan bounded H8 prepared parts from an ordered catalogue of source metadata."""
import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


# Match the pinned prepared builder and v1 reader, not the editor-only limits.
MAX_MEMBERS, MAX_IMAGES = 64, 4096
MAX_DECODED, MAX_MANIFEST, MAX_SPEC = 64 << 20, 16 << 20, 1 << 20
# One half of the 128 MiB live resident budget. The exact x86_64 charge
# for one HdSource plus one HdGroup is verified by hd_group.c; smaller
# supported ABIs are conservatively charged the same ceiling here.
MAX_RESIDENT_SHARE = 64 << 20
MAX_RECORD, MAX_CATALOGUE = 16 << 20, 100000
MAX_SCAN_ART, MAX_ART_KEY, MAX_ART_COMPONENT = 512, 259, 255
FAMILY = 'prepared-shard'
ART = re.compile(r'art/(?:[a-z0-9_-]+/)*[a-z0-9_.-]+[.]art')
DIGEST = re.compile(r'[a-f0-9]{64}')
LABEL = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
REASON = re.compile(r'[a-z][a-z0-9-]{0,63}')
ORIGIN = re.compile(r'[A-Za-z0-9._ -]+(?:/[A-Za-z0-9._ -]+)*')
FRAME_KEYS = ('rotation', 'frame', 'logical_size', 'anchor', 'offset')
FRAME_FIELDS = frozenset(FRAME_KEYS)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')


EMPTY_SPEC = len(encode([[FAMILY, []]]))
EMPTY_MANIFEST = len(encode(dict(schema_version=1, pack_id='arc-pilot',
                                 pack_version='0.1.0', pixel_format='rgba8-srgb-straight',
                                 resources=[])))
EMPTY_FRAME = len(encode(dict(rotation=0, frame=0, palette=0, logical_size=[],
                              anchor=[], offset=[], image='', image_sha256='')))
# The current writer uses images/<64 hex digits>_<ordinal>.png and a 64-digit hash.
FRAME_FILE_BYTES = len('images/' + '0' * 64 + '_.png') + 64


class CatalogueError(ValueError):
    """The input is ambiguous or malformed; do not emit a partial plan."""


class GroupError(ValueError):
    """This whole group is excluded with a stable reason."""


def require(ok, reason):
    if not ok:
        raise GroupError(reason)


def integer(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def bounded_token(value, pattern, maximum):
    return isinstance(value, str) and len(value) <= maximum and bool(pattern.fullmatch(value))


def pair(value, lo, hi):
    return isinstance(value, list) and len(value) == 2 and all(integer(n, lo, hi) for n in value)


def digits(start, count):
    """Total decimal ordinal digits in [start, start + count), without a frame array."""
    result = 0
    while count:
        width = len(str(start))
        step = min(count, 10 ** width - start)
        result += width * step
        start += step
        count -= step
    return result


@dataclass(frozen=True)
class Group:
    label: str
    members: list
    fingerprint: str
    images: int
    decoded_bytes: int
    manifest_fixed: int
    spec_fixed: int
    resident_max: int


def creature_family(path):
    # name_resolve_path in source/src/game/name.c: all equipment and animation
    # variants of one body/species/unique NPC share the containing directory.
    # Do not infer identity from display text, a partial filename or a donor ID.
    if not isinstance(path, str):
        return None
    segments = path.split('/')
    if len(segments) < 2 or segments[0] != 'art' or segments[1] not in (
            'critter', 'monster', 'unique_npc'):
        return None
    suffix = 3 if segments[1] == 'unique_npc' else 5
    require(len(segments) == 4 and bounded_token(path, ART, MAX_SCAN_ART),
            'ambiguous-creature-family')
    directory, filename = segments[2:]
    require(re.fullmatch(r'[a-z0-9_]+', directory) and re.fullmatch(
        re.escape(directory) + rf'[a-z0-9]{{{suffix}}}[.]art', filename),
        'ambiguous-creature-family')
    return '/'.join(segments[:3])


def describe(label, resources):
    members, raw_bytes, image_count, manifest_bytes = [], 0, 0, 0
    fingerprint = hashlib.sha256()
    resident_max = 0
    for resource in resources:
        require(isinstance(resource, dict), 'invalid-resource')
        path, digest, origin = (resource.get(k) for k in ('art_path', 'source_sha256',
                                                          'source_location'))
        require(bounded_token(path, ART, MAX_SCAN_ART), 'outside-v1-path')
        # The scan grammar is ASCII and broader than prepared paths/runtime keys.
        require(all(len(part) <= MAX_ART_COMPONENT for part in path.split('/')),
                'art-path-component-limit')
        require(len(path) <= MAX_ART_KEY, 'art-path-length-limit')
        require(bounded_token(digest, DIGEST, 64), 'invalid-source-hash')
        if 'path_sha256' in resource:
            require(resource['path_sha256'] == hashlib.sha256(path.encode()).hexdigest(),
                    'invalid-path-hash')
        require(bounded_token(origin, ORIGIN, 512)
                and all(part not in ('.', '..') for part in origin.split('/')),
                'invalid-source-origin')
        rotations, count, fps, action, palettes, frames = (
            resource.get(k) for k in ('rotations', 'frames_per_rotation', 'fps',
                                      'action_frame', 'palettes', 'frames'))
        require(integer(rotations, 1, 8) and rotations in (1, 8)
                and integer(count, 1, 4096) and integer(fps, 1, 1000)
                and integer(action, -1, count), 'unsupported-animation-metadata')
        require(isinstance(palettes, list) and 1 <= len(palettes) <= 4
                and all(integer(p, 0, 3) for p in palettes)
                and palettes == sorted(set(palettes)), 'invalid-palette-slots')
        require(palettes[0] == 0, 'missing-palette-zero')
        require(isinstance(frames, list) and len(frames) == rotations * count,
                'incomplete-frames')
        header = dict(art_path=path, source_sha256=digest, rotations=rotations,
                      frames_per_rotation=count, fps=fps, action_frame=action,
                      scale=2, frames=[])
        fingerprint.update(encode([header, origin, palettes]) + b'\n')
        frame_bytes = 0
        # hd_source_prepare + group_charge at the live v1 reader. Its largest
        # supported layout is 440-byte HdSource, 80-byte HdGroup and 28/16
        # bytes of geometry/image metadata per stored frame. One complete
        # palette is charged, not all palettes and not just the pixels.
        resident = 520 + 44 * len(frames)
        for index, frame in enumerate(frames):
            require(isinstance(frame, dict) and frame.keys() == FRAME_FIELDS,
                    'invalid-frame-metadata')
            r, f, size, anchor, offset = (frame[k] for k in FRAME_KEYS)
            require(integer(r, 0, rotations - 1) and integer(f, 0, count - 1)
                    and (r, f) == divmod(index, count), 'invalid-frame-order')
            require(pair(size, 1, 8192) and size[0] * size[1] <= 1 << 20,
                    'image-shape-limit')
            require(pair(anchor, -(1 << 31), (1 << 31) - 1)
                    and pair(offset, -(1 << 31), (1 << 31) - 1), 'invalid-frame-geometry')
            rgba_bytes = 16 * size[0] * size[1]
            raw_bytes += rgba_bytes * len(palettes)
            resident += rgba_bytes
            # Rotation and palette are single digits. Charge decimal image ordinals
            # after placement, since H8 numbers them across all members of the family.
            frame_bytes += (EMPTY_FRAME + FRAME_FILE_BYTES + len(str(f)) - 1
                            + sum(len(str(a)) + len(str(b)) + 1
                                  for a, b in (size, anchor, offset)))
            fingerprint.update(encode([r, f, size, anchor, offset]) + b'\n')
        resident_max = max(resident_max, resident)
        images = len(frames) * len(palettes)
        image_count += images
        manifest_bytes += len(encode(header)) + frame_bytes * len(palettes) + images - 1
        members.append([path, digest + '@' + origin])
    return Group(label, members, fingerprint.hexdigest(), image_count, raw_bytes,
                 manifest_bytes + len(members) - 1, len(encode(members)) - 2, resident_max)


@dataclass
class Part:
    members: list = field(default_factory=list)
    groups: list = field(default_factory=list)
    fingerprints: list = field(default_factory=list)
    images: int = 0
    decoded_bytes: int = 0
    manifest_bytes: int = EMPTY_MANIFEST
    spec_bytes: int = EMPTY_SPEC

    def append_sizes(self, group):
        comma = int(bool(self.members))
        return dict(members=len(self.members) + len(group.members),
                    images=self.images + group.images,
                    decoded_bytes=self.decoded_bytes + group.decoded_bytes,
                    manifest_bytes=self.manifest_bytes + group.manifest_fixed + comma
                    + digits(self.images, group.images),
                    spec_bytes=self.spec_bytes + group.spec_fixed + comma)

    def append(self, group, sizes):
        self.members.extend(group.members)
        self.groups.append(group.label)
        self.fingerprints.append(group.fingerprint)
        for key in ('images', 'decoded_bytes', 'manifest_bytes', 'spec_bytes'):
            setattr(self, key, sizes[key])

    def as_record(self):
        spec = [[FAMILY, self.members]]
        if len(encode(spec)) != self.spec_bytes:
            raise RuntimeError('internal SPEC size disagreement')
        return dict(id=hashlib.sha256(encode([1, spec, self.fingerprints])).hexdigest(),
                    groups=self.groups, spec=spec, members=len(self.members), images=self.images,
                    decoded_bytes=self.decoded_bytes, manifest_bytes=self.manifest_bytes,
                    spec_bytes=self.spec_bytes)


def json_map(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogueError('duplicate-json-key')
        result[key] = value
    return result


def numeric_constant(_):
    raise CatalogueError('invalid-json-number')


def bounded_json_int(value):
    if len(value) > 20:
        raise CatalogueError('invalid-json-integer')
    return int(value)


def catalogue(stream):
    for line in range(1, MAX_CATALOGUE + 2):
        data = stream.readline(MAX_RECORD + 1)
        if not data:
            return
        if line > MAX_CATALOGUE or len(data) > MAX_RECORD:
            raise CatalogueError(f'line {line}: catalogue-record-limit')
        try:
            row = json.loads(data.decode('utf-8'), object_pairs_hook=json_map,
                             parse_constant=numeric_constant, parse_int=bounded_json_int)
        except (UnicodeError, json.JSONDecodeError, CatalogueError, RecursionError) as error:
            reason = error.args[0] if isinstance(error, CatalogueError) else 'invalid-json'
            raise CatalogueError(f'line {line}: {reason}') from None
        if not isinstance(row, dict) or set(row) not in (
                {'group', 'resources'}, {'group', 'exclude'}):
            raise CatalogueError(f'line {line}: expected-group-record')
        if not bounded_token(row['group'], LABEL, 64):
            raise CatalogueError(f'line {line}: invalid-group-id')
        yield line, row


def plan(stream, limits):
    result, exclusions, seen_groups, seen_paths = [], [], set(), set()
    # Keep compact validated summaries for the family exclusion prepass. Raw
    # JSON frame arrays are discarded immediately; stdin still needs one pass.
    candidates, blocked_families = [], set()
    ambiguous_family = False
    total_resources = 0

    def exceeded(sizes):
        return [name for name, maximum in limits.items() if sizes[name] > maximum]

    for line, row in catalogue(stream):
        label = row['group']
        if label in seen_groups:
            raise CatalogueError(f'line {line}: duplicate-group-id')
        seen_groups.add(label)
        if 'exclude' in row:
            if not bounded_token(row['exclude'], REASON, 64):
                raise CatalogueError(f'line {line}: invalid-exclusion-reason')
            candidates.append((label, None, set(), False, dict(group=label, reason=row['exclude'])))
            continue
        resources = row['resources']
        if not isinstance(resources, list) or not resources:
            raise CatalogueError(f'line {line}: expected-nonempty-resources')
        total_resources += len(resources)
        if total_resources > MAX_CATALOGUE:
            raise CatalogueError(f'line {line}: catalogue-member-limit')
        families = set()
        for resource in resources:
            path = resource.get('art_path') if isinstance(resource, dict) else None
            if bounded_token(path, ART, MAX_SCAN_ART):
                if path in seen_paths:
                    raise CatalogueError(f'line {line}: duplicate-canonical-art')
                seen_paths.add(path)
            try:
                family = creature_family(path)
                if family:
                    families.add(family)
            except GroupError:
                # Ambiguous actor metadata must not allow a half-HD creature.
                # Preserve legacy behavior if no resident-share exclusion
                # requires a family policy in this catalogue.
                ambiguous_family = True
        if len(resources) > limits['members']:
            candidates.append((label, None, families, False, dict(group=label, reason='group-over-limit',
                                                                  limits_exceeded=['members'])))
            continue
        try:
            group = describe(label, resources)
        except GroupError as error:
            candidates.append((label, None, families, False, dict(group=label, reason=str(error))))
            continue
        over = exceeded(Part().append_sizes(group))
        if over:
            # Classify resident overflow independently of other exceeded caps.
            # A high image count can never hide a creature's budget refusal
            # and accidentally admit its sibling animations. Tightened
            # aggregate policies retain their legacy behavior.
            singleton_candidate = (limits['decoded_bytes'] == MAX_DECODED
                                   and group.decoded_bytes > MAX_DECODED and len(group.members) == 1)
            if singleton_candidate and group.resident_max > MAX_RESIDENT_SHARE:
                blocked_families.update(families)
                # If the rejected singleton itself has an ambiguous actor
                # path we cannot determine the family to hold Classic.
                path = group.members[0][0]
                try:
                    creature_family(path)
                except GroupError:
                    raise CatalogueError('ambiguous-creature-family') from None
                candidates.append((label, None, families, False,
                                   dict(group=label, reason='unit-over-resident-share')))
            elif singleton_candidate and over == ['decoded_bytes']:
                candidates.append((label, group, families, True, None))
            else:
                candidates.append((label, None, families, False, dict(group=label, reason='group-over-limit',
                                                                      limits_exceeded=over)))
            continue
        candidates.append((label, group, families, False, None))
    if not seen_groups:
        raise CatalogueError('empty-catalogue')
    if blocked_families and ambiguous_family:
        raise CatalogueError('ambiguous-creature-family')

    part = Part()
    for label, group, families, solo, exclusion in candidates:
        if exclusion:
            exclusions.append(exclusion)
            continue
        if families & blocked_families:
            exclusions.append(dict(group=label, reason='creature-family-over-resident-share'))
            continue
        if solo:
            # Emit at the original position, never coalesce or split this ART
            # (including all of its native palettes) with another group.
            if part.members:
                result.append(part.as_record())
                part = Part()
            part.append(group, part.append_sizes(group))
            record = part.as_record()
            record['resident_share_bytes'] = group.resident_max
            result.append(record)
            part = Part()
            continue
        sizes = part.append_sizes(group)
        if exceeded(sizes):
            result.append(part.as_record())
            part = Part()
            sizes = part.append_sizes(group)
        part.append(group, sizes)
    if part.members:
        result.append(part.as_record())
    return dict(schema_version=1, status='planned', limits=limits, parts=result,
                exclusions=exclusions,
                totals=dict(groups=len(seen_groups), admitted=len(seen_groups)-len(exclusions),
                            excluded=len(exclusions), parts=len(result),
                            members=sum(p['members'] for p in result),
                            images=sum(p['images'] for p in result),
                            decoded_bytes=sum(p['decoded_bytes'] for p in result)))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('catalogue', help='UTF-8 JSONL metadata file, or - for stdin')
    defaults = dict(members=MAX_MEMBERS, images=MAX_IMAGES, decoded_bytes=MAX_DECODED,
                    manifest_bytes=MAX_MANIFEST, spec_bytes=MAX_SPEC)
    for name in ('members', 'images', 'decoded_bytes', 'manifest_bytes'):
        parser.add_argument('--max-' + name.replace('_', '-'), type=int,
                            default=defaults[name], help=f'tighten {name} (maximum {defaults[name]})')
    args = parser.parse_args()
    try:
        limits = {name: getattr(args, 'max_' + name, maximum)
                  for name, maximum in defaults.items()}
        if not all(1 <= n <= defaults[key] for key, n in limits.items()):
            raise CatalogueError('limits-must-tighten-pilot')
        if args.catalogue == '-':
            output = plan(sys.stdin.buffer, limits)
        else:
            with Path(args.catalogue).open('rb') as stream:
                output = plan(stream, limits)
    except CatalogueError as error:
        print(encode(dict(status='error', reason=str(error))).decode(), file=sys.stderr)
        return 2
    except OSError:
        print('{"reason":"cannot-read-catalogue","status":"error"}', file=sys.stderr)
        return 2
    sys.stdout.buffer.write(encode(output) + b'\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
