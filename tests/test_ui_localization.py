#!/usr/bin/env python3
"""Check English/French/Spanish UI selection and translated format arguments."""
from pathlib import Path
import json, os, re, subprocess, tempfile

root=Path(__file__).resolve().parents[1]
ui=root/'source/src/ui'
source=(ui/'modern_ui.c').read_text()
function=re.search(r'^const char\* modern_ui_translate\([^\n]+\)\n\{[^}]+\}',source,re.M).group()
literal=r'"(?:[^"\\]|\\.)*"'
pair=re.compile(r'\b(?:tr|modern_ui_translate)\(\s*('+literal+r')\s*,\s*('+literal+r')\s*\)',re.S)
formats=re.compile(r'%(?:[-+ #0]*\d*(?:\.\d+)?(?:hh|ll|[hljztL])?[diuoxXfFeEgGaAcsp]|%)')
pairs=[]
for path in sorted(ui.glob('modern*')):
    if path.suffix not in ('.c','.inc'):continue
    for match in pair.finditer(path.read_text()):
        fr,en=map(json.loads,match.groups())
        assert en.strip(),(path,fr)
        assert formats.findall(fr)==formats.findall(en),(path,fr,en)
        pairs.append(match.groups())
assert pairs
spanish_row = re.compile(r'[ \t]*\{[ \t]*('+literal+r')[ \t]*,[ \t]*('+literal+r')[ \t]*\},[ \t]*')


def parse_spanish_row(row):
    match = spanish_row.fullmatch(row)
    if not match:
        raise ValueError(f'Malformed Spanish label row: {row!r}')
    return tuple(map(json.loads,match.groups()))


assert parse_spanish_row('{"Label", "Etiqueta"},') == parse_spanish_row(
    '{ "Label", "Etiqueta" },') == ('Label', 'Etiqueta')
for invalid in ('{"Label" "Etiqueta"},', '{"Label",},', ''):
    try:
        parse_spanish_row(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError(f'Accepted malformed or missing Spanish label: {invalid!r}')
spanish_body = re.search(r'^[^\n]*\bspanish_labels\[\] = \{\n(.*?)^\};',
                         (ui/'modern_spanish.inc').read_text(), re.M | re.S).group(1)
spanish_rows = [parse_spanish_row(row) for row in spanish_body.splitlines()]
spanish_keys = [en.encode('utf-8') for en, _ in spanish_rows]
assert all(a < b for a,b in zip(spanish_keys,spanish_keys[1:])), 'Spanish labels must be sorted and unique'
spanish = dict(spanish_rows)
code='''#include <assert.h>
#include <string.h>
#include <stdio.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#include "modern_spanish.inc"
static const char* level;
static int modern_uap_spanish(void){return !strcmp(level,"Nivel");}
static const char* modern_intgame_text(int id){(void)id;return level;}
'''+function+'\nint main(void){\n'
for fr,en in pairs:
    es = spanish[json.loads(en)]
    assert formats.findall(json.loads(en)) == formats.findall(es), (en, es)
    code+=f'level="Nivel";assert(!strcmp(modern_ui_translate({fr},{en}),{json.dumps(es, ensure_ascii=False)}));\n'
    code+=f'level="Level";assert(!strcmp(modern_ui_translate({fr},{en}),{en}));\n'
    code+=f'level="Niveau";assert(!strcmp(modern_ui_translate({fr},{en}),{fr}));\n'
code+='level="Stufe";assert(!strcmp(modern_ui_translate("fr","en"),"en"));\n'
code+=f'puts("PASS: {len(pairs)} trilingual UI strings, format arguments and English fallback");\n}}\n'
with tempfile.TemporaryDirectory(prefix='arcanum-localization-') as directory:
    p=Path(directory);(p/'test.c').write_text(code)
    subprocess.run([os.environ.get('CC','cc'),'-std=c17','-Wall','-Wextra','-I'+str(ui),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
