#!/usr/bin/env python3
"""MRV-781: generated TSV values only. No installation, fonts or external text."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import ui_catalogue as ui


def fixture(key, language):
    parts = ['Ёж' if language == 'ru' else 'ҐЄІЇ']
    parts.extend('%,' if token == '%' else token for token in ui.signature(key))
    return ' '.join(parts)


class Catalogue(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sites = ui.inventory()
        for lang in ui.LANGUAGES:
            path = self.root / lang / 'interface.tsv'
            path.parent.mkdir()
            rows = [key + '\t' + fixture(key, lang) for key in sorted(self.sites)]
            path.write_bytes(('# generated\r\n' + '\r\n'.join(rows)).encode())

    def run_check(self, code):
        result = subprocess.run([sys.executable, '-B', TOOLS / 'ui_catalogue.py', self.root],
                                cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stderr, b'')
        self.assertNotIn('ҐЄІЇ'.encode(), result.stdout)
        self.assertNotIn('Ёж'.encode(), result.stdout)
        return json.loads(result.stdout)

    def test_numeric_percent_sentence_boundary(self):
        self.assertEqual(ui.signature("XP gain to 100%. Change it in Options."), ["%"])
        self.assertEqual(ui.signature("Value %.2f, %08X, %%."), ["%.2f", "%08X", "%%"])
        for invalid in ("100%.2q", "number %. then", "100%.Unknown", "%n", "5% remaining"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "unsupported-format"):
                ui.signature(invalid)

    def test_scoped_catalogues(self):
        result = self.run_check(0)
        self.assertEqual(result, self.run_check(0))
        self.assertTrue(result['valid'])
        for surface in ('menu', 'hud', 'loading', 'tactical'):
            self.assertGreater(result['call_sites'][surface], 0)
        for lang, report in result['languages'].items():
            self.assertFalse(report['problems'])
            self.assertEqual(report['accepted'], len(self.sites))
            rows, errors = ui.read_catalogue(self.root / lang / 'interface.tsv', self.sites)
            self.assertFalse(errors)
            for key in self.sites:
                self.assertEqual(ui.lookup(rows, key), fixture(key, lang))

    def test_deleted_stale_and_changed_format(self):
        before = self.run_check(0)['languages']
        path = self.root / 'uk/interface.tsv'
        rows = path.read_text().splitlines()[1:]
        by_surface = {site[0]: k for k, sites in self.sites.items() if not ui.signature(k) for site in sites}
        removed = set(by_surface.values())
        bad = next(key for key in self.sites if ui.signature(key) == ['%d', '%08X'])
        retained = [line for line in rows if line.split('\t')[0] not in removed | {bad}]
        retained.extend(['Test-unused-key\tProbe', bad + '\t%08X %d'])
        path.write_bytes('\n'.join(retained).encode())
        reports = self.run_check(1)['languages']
        self.assertEqual(reports['ru'], before['ru'])
        issues = reports['uk']['problems']
        self.assertEqual({i['reason'] for i in issues}, {'missing', 'stale', 'format-incompatible'})
        self.assertEqual({i['key'] for i in issues if i['reason'] == 'missing'},
                         {ui.identifier(key) for key in removed | {bad}})
        rows, _ = ui.read_catalogue(path, self.sites)
        for key in removed | {bad}:
            self.assertEqual(ui.lookup(rows, key), key)

    def test_fail_closed(self):
        path = self.root / 'ru/interface.tsv'
        for value in (b'%n', b'%1$s', b'%ld', b'%d %s', b'%s%%', b'%s\tfoo', b'%s\0'):
            path.write_bytes(b'K %s\t' + value)
            rows, issues = ui.read_catalogue(path, {'K %s'})
            self.assertFalse(rows)
            self.assertTrue(issues)
        for data in (b'K\tX\nK\tY', b'K\t ', b'\xff', b'\xef\xbb\xbfK\tX', b'x' * (ui.MAX_BYTES + 1)):
            path.write_bytes(data)
            rows, issues = ui.read_catalogue(path, {'K'})
            self.assertFalse(rows)
            self.assertTrue(issues)
        many = {str(n) for n in range(ui.MAX_KEYS + 1)}
        path.write_bytes(''.join(f'{key}\tX\n' for key in sorted(many)).encode())
        self.assertEqual(ui.read_catalogue(path, many), ({}, [{'reason': 'too-many-keys'}]))
        path.unlink()
        self.assertFalse(self.run_check(1)['valid'])

    def test_tactical_routes_through_accessor(self):
        src = (ui.UI / 'modern_combat.inc').read_text()
        body = re.search(r'static const char\* tactical_text\(int id\).*?\n}', src, re.S)[0]
        # Check that every table index goes through tr, not a local EN/FR selector.
        count = len(re.findall(ui.LITERAL, re.search(r'en\[\].*?\{([^}]+)}', body)[1]))
        code = '''
#include <assert.h>
#include <string.h>
static int calls;
static const char* tr(const char* fr, const char* en) {
    assert(fr && *fr && en && *en);
    ++calls;
    return "probe";
}
''' + body + '''
int main(void) {
    for (int i = 0; i < COUNT; i++) assert(!strcmp(tactical_text(i), "probe"));
    assert(calls == COUNT);
}
'''
        source = self.root / 'probe.c'
        source.write_text(code, encoding='utf-8')
        probe = self.root / 'probe'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=c17', '-Wall', '-Wextra', '-Werror',
                        '-DCOUNT=' + str(count), source, '-o', probe], check=True)
        subprocess.run([probe], check=True)


if __name__ == '__main__':
    unittest.main()
