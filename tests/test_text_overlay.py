"""MRV-700 / L2. Generated records only. Run the public CLI from a clean directory."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_localization_baseline as baseline

TOOL = Path(__file__).resolve().parents[1] / 'tools/text_overlay.py'
MES = 'mes/probe.mes'
DLG = 'dlg/probe.dlg'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tree(path):
    return {f.relative_to(path).as_posix(): f.read_bytes() for f in path.rglob('*') if f.is_file()}


class Overlay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.root = self.work / 'overlay-inputs'
        self.root.mkdir()
        self.spec = dict(profile='arcanum-uap2.0.2-hotfix1.1.0-v1', language='uk',
                         module='arcanum', translation_encoding='utf-8', engine='a' * 40, files=[])

    def add(self, path, base, target, translation, display, protected=(), scope='module'):
        row = dict(path=path, scope=scope, display=display, protected=protected,
                   winner='hotfix' if scope == 'module' else 'archive',
                   surface='dialogue' if path == DLG else 'inventory')
        for side, text in [('baseline', base), ('target', target), ('translation', translation)]:
            if text is None:
                row[side] = None
                continue
            data = text.encode(self.spec['translation_encoding'] if side == 'translation' else 'cp1252')
            dest = self.root / side / scope / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            row[side] = sha(data)
        row['for_english'] = row['baseline']
        self.spec['files'].append(row)
        return row

    def run_cli(self, out='result', action='build', language='uk', code=0):
        (self.root / 'inventory.json').write_text(json.dumps(self.spec))
        cmd = [sys.executable, '-B', TOOL, action, self.root, self.work / out]
        if language:
            cmd.extend(['--language', language])
        proc = subprocess.run(cmd, capture_output=True, cwd=self.work)
        self.assertEqual(proc.returncode, code, (proc.stderr, proc.stdout))
        self.assertEqual(proc.stderr, b'')
        return json.loads(proc.stdout)

    def test_scopes_and_three_way(self):
        source = '// Note\r\n{401}{Synth %d}\r\n{42}{Old}\r\n{54}{Removed}\r\n{8}{103}\r\n'
        target = source.replace('Old', 'Changed').replace('{54}{Removed}', '{55}{Added}')
        donor = '{401}{Зразок %d}\n{42}{Чуже}\n{54}{Старе}\n{8}{999}\n'
        self.add(MES, source, target, donor, [401, 42, 55], [8])
        self.add(MES, '{401}{Cloud}', '{401}{Cloud}', '{401}{ҐЄІЇ}', [401], scope='global')
        dlg = ('// {ignored}\r\n{401}{Ask @pcname@}{1}{-5}{check1}{402}{act1}\r\n'
               '{402}{Red}{Blue}{}{check2}{401}{act2}\r\n'
               '{403}{No}{1}{5}{}{401}{}\r\n{404}{a:}{1}{5}{}{401}{}\r\n')
        tr = (dlg.replace('Ask', 'Запит').replace('Red', 'Червоне').replace('Blue', 'Синє')
              .replace('{No}{1}', '{Так}{0}').replace('{a:}', '{Так}'))
        self.add(DLG, dlg, dlg, tr, [401, 402, 403, 404])
        (self.root / 'inventory.json').write_text(json.dumps(self.spec))
        original = tree(self.root)
        absent = self.run_cli(action='lookup', language=None)
        self.assertEqual(absent, self.run_cli(action='lookup', language='off'))
        self.assertEqual(absent['lookups'], {k[7:]: sha(v) for k, v in original.items()
                                             if k.startswith('target/')})
        self.assertEqual(self.run_cli(action='lookup', code=1)['lookups'], absent['lookups'])
        result = self.run_cli()
        self.assertEqual(result['fields'], dict(translated=5, changed=1, added=1, conflict=1,
                                                unused=2, rejected=1))
        self.assertEqual(self.run_cli(out='repeat'), result)
        output = tree(self.work / 'result')
        self.assertEqual(output, tree(self.work / 'repeat'))
        self.assertEqual(output['uk/module/' + MES], target.replace('Synth', 'Зразок').encode('cp1251'))
        self.assertEqual(output['uk/global/' + MES], '{401}{ҐЄІЇ}'.encode('cp1251'))
        self.assertEqual(output['uk/module/' + DLG], dlg.replace('Ask', 'Запит').replace(
            'Red', 'Червоне').replace('Blue', 'Синє').encode('cp1251'))
        gaps = list(csv.DictReader(output['gaps.csv'].decode().splitlines()))
        self.assertEqual({g['reason'] for g in gaps}, {'unused', 'changed', 'added', 'conflict', 'rejected'})
        for value in ('Зразок', 'Synth', 'Removed', 'Чуже', 'Ask', 'Changed', 'check1', 'act1'):
            self.assertNotIn(value, (output['gaps.csv'] + output['receipt.json']).decode())
        active = self.run_cli(action='lookup')
        self.assertEqual(active['lookups'], {k[3:]: sha(v) for k, v in output.items() if k.startswith('uk/')})
        self.assertNotEqual(absent['lookups'], active['lookups'])
        self.assertEqual(absent, self.run_cli(action='lookup', language='off'))
        self.assertEqual(original, tree(self.root))
        # Run the production parsing functions against the selected fixtures, not a game install.
        baseline.check(self.work, False)
        for path, translated, reference in [(MES, 'Зразок %d', 'Synth %d'),
                                             (DLG, 'Запит @pcname@', 'Ask @pcname@')]:
            for mode, value in [('uk', translated), ('off', reference)]:
                selected = self.run_cli(action='lookup', language=mode)
                root = self.root / 'target' if selected['status'] == 'reference' else self.work / 'result/uk'
                file = root / 'module' / path
                self.assertEqual(sha(file.read_bytes()), selected['lookups']['module/' + path])
                got = subprocess.check_output([self.work / 'probe', path[-3:] + '-text', file])
                self.assertEqual(got, value.encode('cp1251'))
        (self.work / 'result/uk/module' / DLG).write_bytes(b'broken')
        self.assertEqual(self.run_cli(action='lookup', code=1)['lookups'], absent['lookups'])
        self.assertEqual(self.run_cli(code=2)['error'], 'use-new-output-directory')

    def test_ru_and_fallback(self):
        self.spec.update(language='ru', translation_encoding='cp1251')
        src = '{401}{Test}\n{2}{Missing}\n{3}{Cost 5 %d}\n{4}{Hi @pcname@}\n{5}{Text}\n'
        self.add(MES, src, src, '{401}{Ёж}\n{3}{А 6 %s}\n{4}{Имя @npcname@}\n{5}{a:}', [401, 2, 3, 4, 5])
        self.assertEqual(self.run_cli(language='ru')['fields'], dict(translated=1, missing=1, rejected=3))
        self.assertEqual((self.work / 'result/ru/module' / MES).read_bytes(),
                         src.replace('Test', 'Ёж').encode('cp1251'))
        self.assertEqual(self.run_cli(code=2)['error'], 'unknown-profile')

    def test_no_partial_output(self):
        self.add(MES, '{401}{Term}', '{401}{Term}', '{401}{🧪}', [401])
        self.add(MES, None, '{401}{Café}', None, [401], scope='global')
        self.assertEqual(self.run_cli(code=1)['fields'], {'unrepresentable': 2})
        self.assertEqual(set(tree(self.work / 'result')), {'receipt.json', 'gaps.csv'})

    def test_dialogue_safety(self):
        src = '{401}{Word}{1}{5}{test1}{402}{act1}\n'
        for i, patch in enumerate(('5', 'test1', '402', 'act1')):
            self.spec['files'].clear()
            text = src.replace('Word', 'Зразок').replace(patch, '9')
            self.add(DLG, src, src, text, [401])
            self.assertEqual(self.run_cli(out=str(i))['fields'], {'conflict': 1})
            self.assertEqual((self.work / str(i) / 'uk/module' / DLG).read_bytes(), src.encode())
        self.spec['files'].clear()
        control = src.replace('Word', 'Note %s @pcname@\\n\r\n')
        bad = control.replace('Note', 'Слово').replace('\\n', '').replace('%s', '%d')
        self.add(DLG, control, control, bad, [401])
        self.assertEqual(self.run_cli()['fields'], {'rejected': 1})

    def test_size_bound_is_on_legacy_bytes(self):
        for size in (999, 1000):
            self.spec['files'].clear()
            src = '{401}{Term}{1}{5}{}{0}{}'
            self.add(DLG, src, src, src.replace('Term', 'Ї' * size), [401])
            result = self.run_cli(out=str(size), code=int(size > 999))
            self.assertEqual(result['fields'], {'translated' if size == 999 else 'too-long': 1})

    def test_bad_inventory_and_bytes(self):
        key = '{401}{Test}'
        row = self.add(MES, key, key, key, [401])
        for option, value in [('path', '../secret.mes'), ('scope', '../global'), ('display', []),
                              ('protected', [401]), ('for_english', 'b' * 64), ('target', 'c' * 64)]:
            old = row[option]
            row[option] = value
            self.run_cli(code=2)
            row[option] = old
        for data in [b'\xff', b'{401}{bad', b'{401}{a}{401}{b}', b'{401}{a}\0', b'{401}{x}{402}']:
            (self.root / 'translation/module' / MES).write_bytes(data)
            row['translation'] = sha(data)
            self.run_cli(code=2)
        self.assertFalse((self.work / 'result').exists())


if __name__ == '__main__':
    unittest.main()
