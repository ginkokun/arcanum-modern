"""Check that a short, long or repeated HD movie list is refused before publication."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1]/'tools/check-hd-movie-list.py'
PRESETS = ('800', '1080', '1440')
MOVIES = ('00069.bik', '01138.bik', '02112.bik', '50000.bik', '51169.bik', '91568.bik',
          'A0021.bik', 'G0021.bik', 'SierraLogo.bik', 'TroikaLogo.bik')


class MovieList(unittest.TestCase):
    def setUp(self):
        self.files = [{'preset': p, 'name': n, 'bytes': 1, 'sha256': '0'*64} for p in PRESETS for n in MOVIES]

    def check(self, *options, data=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'manifest.json'
            path.write_text(json.dumps({'format': 1, 'files': self.files}) if data is None else data)
            result = subprocess.run([sys.executable, '-B', TOOL, path, *options], capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout or result.stderr)

    def test_complete_list(self):
        self.assertEqual(self.check(), (0, {'ok': True, 'presets': list(PRESETS), 'movies': 10}))

    def test_each_missing_movie_is_named(self):
        for entry in list(self.files):
            with self.subTest(preset=entry['preset'], name=entry['name']):
                self.files.remove(entry)
                self.assertEqual(self.check(), (1, {'ok': False, 'errors': [f"{entry['preset']}: missing {entry['name']}"]}))
                self.files.append(entry)

    def test_one_preset(self):
        self.files = [f for f in self.files if f['preset'] == '1080']
        self.assertEqual(self.check('--preset', '1080')[0], 0)
        code, report = self.check()
        self.assertEqual((code, len(report['errors'])), (1, 20))

    def test_extra_repeated_and_misspelled_names(self):
        for change, error in (
            ({'name': 'other.bik'}, '800: unexpected other.bik'),
            ({'name': '50000.bik'}, '800: 50000.bik is listed 2 times'),
            ({'name': '50000.BIK'}, '800: 50000.bik is listed 2 times'),
            ({'preset': '720', 'name': '50000.bik'}, '720: unknown preset'),
        ):
            with self.subTest(change=change):
                self.files.append({**self.files[0], **change})
                self.assertEqual(self.check(), (1, {'ok': False, 'errors': [error]}))
                self.files.pop()
        self.files[8]['name'] = 'sierralogo.bik'
        self.assertEqual(self.check(), (1, {'ok': False, 'errors': ['800: SierraLogo.bik is spelled differently']}))

    def test_unusable_lists(self):
        for data in ('', '[]', '{}', '{"format": 2, "files": []}', '{"format": 1}',
                     '{"format": true, "files": []}', '{"format": 1, "files": [{"name": "50000.bik"}]}'):
            with self.subTest(data=data):
                code, report = self.check(data=data)
                self.assertEqual((code, report['ok'], len(report['errors'])), (1, False, 1))


if __name__ == '__main__':
    unittest.main()
