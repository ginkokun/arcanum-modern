#!/usr/bin/env python3
"""Build a scoped MES/DLG overlay from the project's pinned English and translation snapshots."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile


class Invalid(ValueError):
    """Fixed diagnostic codes only. Do not copy resource or path contents to logs."""


def require(ok, code):
    if not ok:
        raise Invalid(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode_json(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'duplicate-json-key')
    return dict(pairs)


def file_bytes(root, relative):
    path = root
    for part in relative.split('/'):
        path = path / part
        require(not path.is_symlink(), 'symlink')
    require(path.is_file(), 'missing-file')
    return path.read_bytes()


def number(field, signed=False):
    require(re.fullmatch(rb'-?[0-9]+' if signed else rb'[0-9]+', field)
            and len(field) <= 11 and -(2**31) <= int(field) < 2**31, 'invalid-number')
    return int(field)


def parse(data, dlg, *, utf8=False):
    """Strict subset of parse_field / dialog_parse_field. Keep spans, not rebuilt lines."""
    require(not re.search(rb'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', data), 'control-byte')
    pattern = rb'//[^\n]*|\{([^{}]*)\}|[{}]' if dlg else rb'\{([^{}]*)\}|[{}]'
    fields = []
    records = {}
    for match in re.finditer(pattern, data):
        if match[0].startswith(b'//'):
            continue
        require(match[1] is not None, 'bad-braces')
        if not utf8:  # Bound the target and emitted legacy bytes, not UTF-8 staging bytes.
            require(len(match[1]) <= (999 if dlg else 1999), 'field-too-long')
        fields.append(match)
        if len(fields) == (7 if dlg else 2):
            key = number(fields[0][1])
            require(key not in records, 'duplicate-id')
            if dlg:
                if fields[3][1]:
                    require(number(fields[3][1], signed=True) != 0, 'bad-iq')
                    if fields[2][1]:
                        number(fields[2][1], signed=True)
                if fields[5][1]:
                    number(fields[5][1], signed=True)
            records[key] = fields
            fields = []
    require(not fields, 'partial-row')
    return records


def display_indices(row):
    # A nonempty IQ means PC: the third field is a selector, not alternate prose.
    return (1, 2) if len(row) == 7 and not row[3][1] else (1,)


def logic(row):
    return tuple(m[1] for i, m in enumerate(row) if i not in display_indices(row))


# Preserve printf directives, symbolic substitutions, controls and numeric literals in order.
TOKEN = re.compile(
    r"%%|%[-+ #0']*(?:\*|\d+)?(?:\.(?:\*|\d+))?(?:hh?|ll?|[jztL])?[diouxXfFeEgGaAcsp]"
    r"|@[A-Za-z0-9_]+@|\\(?:[A-Za-z0-9_]+|\\)|<[^<>\r\n]+>|\[[^\[\]\r\n]+\]"
    r"|[+-]?\d+(?:[.,]\d+)*|\r\n|[\n\r\t]"
)


def safe_change(source, candidate):
    # Treat command-bearing dialogue, mixed records and unsupported markup as opaque.
    for value in (source, candidate):
        if re.match(r'\s*[A-Za-z]:', value) or re.search(r'[@%\\$#<>[\]^|~{}]', TOKEN.sub('', value)):
            return False
    return TOKEN.findall(source) == TOKEN.findall(candidate)


def choose(base, target, donor, i, encoding):
    original = target[i][1].decode('cp1252')
    if not base:
        return original, 'added'
    if [m[1] for m in base] != [m[1] for m in target]:
        return original, 'changed'
    if not donor:
        return original, 'missing'
    if logic(donor) != logic(target):
        return original, 'conflict'
    text = donor[i][1].decode(encoding)
    if not text.strip() or text == original:
        return original, 'fallback'
    if not original.strip() or not safe_change(original, text):
        return original, 'rejected'
    return text, 'translated'


def render(raw, edits):
    result = bytearray()
    last = 0
    for start, end, value in sorted(edits):
        result.extend(raw[last:start])
        result.extend(value)
        last = end
    result.extend(raw[last:])
    return bytes(result)


def merge(spec, inputs, encoding, audit):
    dlg = spec['path'].endswith('.dlg')
    base, target = (parse(data, dlg) for data in inputs[:2])
    donor = parse(inputs[2], dlg, utf8=encoding == 'utf-8')
    display, protected = spec['display'], spec['protected']
    require(isinstance(display, list) and isinstance(protected, list)
            and all(type(n) is int for n in display + protected)
            and len(display + protected) == len(target) and set(display + protected) == target.keys()
            and target, 'classify-every-target-id-once')
    require(not (display and spec['path'] == 'mes/gamearea.mes'), 'mixed-record-not-supported')
    edits = []
    blocked = False
    for key in sorted(display):
        row = target[key]
        for i in display_indices(row):
            value, status = choose(base.get(key), row, donor.get(key), i, encoding)
            try:
                encoded = value.encode('cp1251')
                require(encoded.decode('cp1251') == value, 'round-trip')
                if len(encoded) > (999 if dlg else 1999):
                    status, blocked = 'too-long', True
                edits.append((*row[i].span(1), encoded))
            except UnicodeEncodeError:
                status, blocked = 'unrepresentable', True
            audit(key, i, status, row[i].start(1))
    for key in sorted(donor.keys() - set(display)):
        for i in display_indices(donor[key]):
            audit(key, i, 'unused', None)
    if blocked:
        return None

    output = render(inputs[1], edits)
    check = parse(output, dlg)
    require(list(check) == list(target), 'key-drift')
    # Mask only permitted spans in both files; even surrounding comments must match.
    def skeleton(data, records):
        return render(data, [(*records[k][i].span(1), b'') for k in display
                             for i in display_indices(records[k])])

    require(skeleton(inputs[1], target) == skeleton(output, check), 'protected-byte-drift')
    return output


def inventory(root, language):
    spec = json.loads(file_bytes(root, 'inventory.json').decode(), object_pairs_hook=unique)
    require(spec['profile'] == 'arcanum-uap2.0.2-hotfix1.1.0-v1'
            and spec['language'] in ('ru', 'uk') and language in (None, spec['language'])
            and spec['module'] == 'arcanum'
            and spec['translation_encoding'] in ('cp1251', 'utf-8')
            and re.fullmatch('[a-f0-9]{40}', spec['engine'])
            and isinstance(spec['files'], list) and spec['files'], 'unknown-profile')
    seen = set()
    for entry in spec['files']:
        name = entry['path']
        require(re.fullmatch(r'(?:mes|dlg)/(?:[a-z0-9_-]+/)*[a-z0-9_-]+\.(?:mes|dlg)', name)
                and name[:3] == name[-3:] and entry['scope'] in ('global', 'module')
                and entry['surface'] in ('dialogue', 'hud', 'inventory', 'journal', 'menu', 'other')
                and entry['winner'] in ('archive', 'loose', 'uap', 'hotfix'), 'invalid-resource')
        path = entry['scope'] + '/' + name
        require(path not in seen, 'duplicate-resource')
        seen.add(path)
        require(entry['target'] and entry['for_english'] == entry['baseline']
                and (entry['baseline'] or entry['translation'] is None), 'unbound-profile')
    return spec


def snapshot(root, entry, kind, encoding):
    expected = entry[kind]
    if expected is None:
        return b''
    raw = file_bytes(root, kind + '/' + entry['scope'] + '/' + entry['path'])
    require(digest(raw) == expected, 'snapshot-digest')
    raw.decode(encoding)  # Reject malformed inputs, including unused rows.
    return raw


def assemble(root, language, spec):
    files, rows, receipts = {}, [], []
    encoding = spec['translation_encoding']
    for entry in sorted(spec['files'], key=lambda e: (e['scope'], e['path'])):
        path = entry['scope'] + '/' + entry['path']
        sources = [snapshot(root, entry, k, encoding if k == 'translation' else 'cp1252')
                   for k in ('baseline', 'target', 'translation')]

        def audit(key, field, status, offset):
            rows.append([entry['scope'], entry['path'], entry['surface'], entry['winner'],
                         key, field, status, offset])

        result = merge(entry, sources, encoding, audit)
        if result is not None:
            files[language + '/' + path] = result
        receipts.append({k: entry[k] for k in ('scope', 'path', 'winner', 'baseline', 'target',
                                               'translation', 'protected')})
    blocked = len(files) != len(receipts)
    if blocked:
        files.clear()  # A failed batch has diagnostics only, never a partial pack.
    gaps = io.StringIO()
    writer = csv.writer(gaps, lineterminator='\n')
    writer.writerow(['scope', 'path', 'surface', 'winner', 'id', 'field', 'reason', 'target_offset'])
    writer.writerows(r for r in rows if r[6] != 'translated')
    files['gaps.csv'] = gaps.getvalue().encode()
    report = dict(language=language, profile=spec['profile'], engine=spec['engine'], module=spec['module'],
                  builder=digest(Path(__file__).read_bytes()), inventory=digest(encode_json(spec)),
                  english='cp1252', translation=encoding, output='cp1251', sources=receipts,
                  fields=rows, blocked=blocked, hashes={k: digest(v) for k, v in files.items()})
    files['receipt.json'] = encode_json(report)
    return files, report


def publish(out, files):
    require(not out.exists() and not out.is_symlink(), 'use-new-output-directory')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / 'new'
        for path, data in files.items():
            dest = stage / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        stage.rename(out)


def lookup(root, spec, out, language):
    """Offline whole-file lookup proof only. Never mount or modify a game installation."""
    reference = {}
    for entry in spec['files']:
        path = entry['scope'] + '/' + entry['path']
        reference[path] = digest(snapshot(root, entry, 'target', 'cp1252'))
    if language == 'off':
        return 'reference', reference
    expected, receipt = assemble(root, language, spec)
    if receipt['blocked']:
        return 'fallback', reference
    try:
        # Validate even the receipt and decline unlisted files.
        paths = list(out.rglob('*'))
        if (out.is_symlink() or any(p.is_symlink() for p in paths)
                or {p.relative_to(out).as_posix() for p in paths if not p.is_dir()} != expected.keys()
                or any(file_bytes(out, k) != v for k, v in expected.items())):
            return 'fallback', reference
    except (OSError, Invalid):
        return 'fallback', reference
    return 'overlay', {path: receipt['hashes'][language + '/' + path] for path in reference}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'lookup'))
    parser.add_argument('inputs', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--language', choices=('ru', 'uk', 'off'), default='off')
    args = parser.parse_args()
    root, out = args.inputs.resolve(), args.output.absolute()
    require(root not in out.resolve().parents and root != out.resolve(), 'separate-output')
    lang = args.language
    if args.action == 'build':
        require(lang != 'off', 'choose-ru-or-uk')
        files, report = assemble(root, lang, inventory(root, lang))
        publish(out, files)
        counts = {}
        for row in report['fields']:
            counts[row[6]] = counts.get(row[6], 0) + 1
        print(json.dumps(dict(status='blocked' if report['blocked'] else 'built', fields=counts,
                              receipt=digest(files['receipt.json'])), sort_keys=True))
        return int(report['blocked'])
    spec = inventory(root, lang if lang != 'off' else None)
    status, hashes = lookup(root, spec, out, lang)
    print(json.dumps(dict(status=status, lookups=hashes), sort_keys=True))
    return int(status == 'fallback')


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        print(json.dumps({'error': str(error) if isinstance(error, Invalid) else 'invalid-input-or-io',
                          'hint': 'Check the pinned inventory, file encodings and a fresh output path.'}))
        raise SystemExit(2)
