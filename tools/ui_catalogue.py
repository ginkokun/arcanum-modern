#!/usr/bin/env python3
"""Check both project-side interface.tsv files against native UI keys; never dump text."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

UI = Path(__file__).resolve().parents[1] / 'source/src/ui'
LANGUAGES = ('ru', 'uk')
MAX_BYTES, MAX_KEYS = 256 * 1024, 1024
LITERAL = r'"(?:[^"\\]|\\.)*"'
TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|' + LITERAL + r"|'(?:[^'\\]|\\.)*'"
                   r'|(?P<call>\b(?:tr|modern_ui_translate|portrait_editor_error)\s*\()', re.S)
PAIR = re.compile(r'\s*(?:' + LITERAL + r'|game_text\(modern_map_text\(\d+\)\))\s*,\s*'
                  r'(' + LITERAL + r')\s*\)')
# #24 matches the exact directive, not just the number or type of arguments.
# In translated plain text, %, in the operator list and a digit followed by
# %. at a sentence boundary are literal punctuation. Precision such as %.2f
# remains a printf directive, and unknown sequences still fail closed.
FORMAT = re.compile(r"%%|%[-+ #0']*(?:\*|\d+)?(?:\.(?:\*|\d+))?(?:hh?|ll?|[jztL])?[diuoxXfFeEgGaAcsp]|%(?=,)|(?<=[0-9])%(?=\.\s)")


def signature(text):
    if '%' in FORMAT.sub('', text):
        raise ValueError('unsupported-format')
    return FORMAT.findall(text)


def identifier(key):
    return sha256(key.encode()).hexdigest()


def inventory(ui=UI):
    """Recognize the fork's literal calls and finite tables, not arbitrary C expressions."""
    sites = defaultdict(list)
    for path in sorted(ui.glob('modern*')):
        if path.suffix not in ('.inc', '.c') or path.name == 'modern_aid_data.inc':
            continue
        name = path.name
        source = path.read_text(encoding='utf-8')

        def add(literal, offset):
            key = json.loads(literal)
            if not key.strip() or key.startswith('#') or re.search(r'[\x00-\x1f]', key):
                raise ValueError('invalid-key')
            signature(key)
            surface = 'other'
            if name == 'modern_ui.c':
                if source.index('static void draw_maintained_spells(') <= offset:
                    surface = 'hud'
                elif source.index('static bool draw_main_menu(void)\n{') <= offset:
                    surface = 'menu'
            elif name in ('modern_graphics.c', 'modern_keys.inc', 'modern_save_directory_ui.inc'):
                surface = 'menu'
            elif name.startswith('modern_combat'):
                surface = 'tactical'
            elif name == 'modern_map_startup.inc':
                surface = 'loading'
            elif name in ('modern_party.inc', 'modern_top_bar.inc', 'modern_bottom_bar.inc'):
                surface = 'hud'
            sites[key].append([surface, name, source.count('\n', 0, offset) + 1])

        # Known indirect sites are either indexed below, a forwarding wrapper,
        # or generated item descriptions, which are not native interface labels.
        indirect = {
            'modern_keys.inc': ('fr,en)', 'fr[i-KB_END],en[i-KB_END])'),
            'modern_combat.inc': ('fr[id], en[id])',),
            'modern_portrait_import.inc': ('NULL,NULL)', 'portrait_editor.error_fr,portrait_editor.error_en)'),
            'modern_background_rules.inc': ('c->fr,c->en)', 'messages[i].fr,messages[i].reason)'),
            'modern_aid.inc': ('entry->fr,entry->en)',),
        }
        for match in TOKEN.finditer(source):
            if not match['call']:
                continue
            pair = PAIR.match(source, match.end())
            if pair:
                add(pair[1], pair.start(1))
            elif not source.startswith(('const char* fr,const char* en)', 'const char* fr, const char* en)', *indirect.get(name, ())), match.end()):
                raise ValueError('unindexed-call:%s:%d' % (name, source.count('\n', 0, match.start()) + 1))

        if name in ('modern_keys.inc', 'modern_combat.inc'):
            groups = []
            for lang in ('fr', 'en'):
                table = re.search(r'\b' + lang + r'\[\]\s*=\s*\{([^}]+)\}', source)
                if not table or not re.fullmatch(r'\s*' + LITERAL + r'(?:\s*,\s*' + LITERAL + r')*\s*,?\s*', table[1]):
                    raise ValueError('unindexed-table:' + name)
                groups.append(list(re.compile(LITERAL).finditer(source, table.start(1), table.end(1))))
            if len(groups[0]) != len(groups[1]):
                raise ValueError('table-length:' + name)
            for item in groups[1]:
                add(item[0], item.start())
        if name == 'modern_background_rules.inc':
            for table, field in [('background_rule_controls', 2), ('messages', 0)]:
                block = re.search(r'\b' + table + r'\[\]\s*=\s*\{(.*?)\};', source, re.S)
                if not block:
                    raise ValueError('unindexed-table:' + table)
                for entry in re.finditer(r'\{([^{}]+)\}', block[1]):
                    strings = list(re.finditer(LITERAL, entry[1]))
                    if field and entry[1].endswith('NULL,NULL'):
                        continue
                    if len(strings) != (3 if field else 2):
                        raise ValueError('unindexed-row:' + table)
                    add(strings[field][0], block.start(1) + entry.start(1) + strings[field].start())
    if not {'menu', 'hud', 'loading', 'tactical'} <= {site[0] for group in sites.values() for site in group}:
        raise ValueError('incomplete-surfaces')
    return sites


def read_catalogue(path, sites):
    accepted, problems, seen = {}, [], set()
    try:
        with path.open('rb') as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return {}, [{'reason': 'too-large'}]
        lines = data.decode('utf-8').split('\n')
    except (OSError, UnicodeDecodeError):
        return {}, [{'reason': 'unreadable-utf8'}]
    if data.startswith(b'\xef\xbb\xbf') or b'\x00' in data:
        return {}, [{'reason': 'bom-or-nul'}]
    for number, line in enumerate(lines, start=1):
        line = line.removesuffix('\r')
        if not line or line.startswith('#'):
            continue
        if line.count('\t') != 1 or '\r' in line:
            problems.append(dict(reason='malformed', line=number))
            continue
        key, value = line.split('\t')
        reason = None
        if key in seen:
            reason = 'duplicate'
        elif key not in sites:
            reason = 'stale'
        elif not value.strip():
            reason = 'empty'
        else:
            try:
                if signature(key) != signature(value):
                    reason = 'format-incompatible'
            except ValueError:
                reason = 'format-incompatible'
        seen.add(key)
        if reason:
            accepted.pop(key, None)
            problems.append(dict(reason=reason, line=number, key=identifier(key)))
        else:
            accepted[key] = value
    if len(seen) > MAX_KEYS:
        return {}, problems + [{'reason': 'too-many-keys'}]
    return accepted, problems


def lookup(accepted, english):
    """Reference lookup for a selected TSV; not an engine pack mount."""
    return accepted.get(english, english)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packs', type=Path, help='root containing ru/interface.tsv and uk/interface.tsv')
    args = parser.parse_args()
    sites = inventory()
    reports = {}
    for language in LANGUAGES:
        accepted, problems = read_catalogue(args.packs / language / 'interface.tsv', sites)
        for key in sorted(sites.keys() - accepted.keys()):
            problems.append(dict(reason='missing', key=identifier(key), sites=sites[key]))
        # Stable, text-free fingerprint of the effective (including fallback) values.
        effective = [identifier(lookup(accepted, key)) for key in sorted(sites)]
        reports[language] = dict(accepted=len(accepted), problems=problems,
                                 effective_sha256=identifier(''.join(effective)))
    counts = Counter(site[0] for group in sites.values() for site in group)
    passed = not any(report['problems'] for report in reports.values())
    print(json.dumps(dict(valid=passed, keys=len(sites), call_sites=counts, languages=reports), sort_keys=True))
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(json.dumps({'error': 'source-inventory', 'reason': str(error) if type(error) is ValueError
                          else 'unreadable-source', 'hint': 'Check native UI keys and table definitions.'}))
        sys.exit(2)
