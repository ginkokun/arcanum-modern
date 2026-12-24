"""Check the HD movie list builder and what its output promises to the helper."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest



def png(width, height):
    return b'\x89PNG\r\n\x1a\n'+struct.pack('>I4sIIBBBBB', 13, b'IHDR', width, height, 8, 2, 0, 0, 0)+b'crc.'


TOOL = Path(__file__).resolve().parents[1]/'tools/build-hd-media-manifest.py'


class Manifest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def add(self, name, data=b'BIKi synthetic'):
        path = self.folder/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def build(self, component='movies', folder=None):
        result = subprocess.run([sys.executable, '-B', TOOL, folder or self.folder, '--component', component], capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout or result.stderr)

    def test_lists_each_preset(self):
        self.add('800/50000.bik')
        self.add('1440/50000.bik', b'BIKi larger one')
        self.add('800/notes.txt', b'ignored')
        self.add('work/frame.bik', b'ignored')
        code, report = self.build()
        self.assertEqual((code, report['ok'], report['presets']['800']['files'], report['presets']['1080']['files']), (0, True, 1, 0))
        data = (self.folder/'manifest.json').read_bytes()
        self.assertEqual(report['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(json.loads(data), {'format': 1, 'files': [
            {'preset': preset, 'name': '50000.bik', 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()}
            for preset, body in (('800', b'BIKi synthetic'), ('1440', b'BIKi larger one'))]})
        self.assertEqual(self.build()[1], report)

    def test_refuses_what_the_game_could_not_use(self):
        self.assertEqual(self.build()[0], 1)
        for name, data in (('800/clip.bik', b'KB2j newer codec'), ('800/two words.bik', b'BIKi'), ('800/con.bik', b'BIKi')):
            with self.subTest(name=name):
                self.add(name, data)
                code, report = self.build()
                self.assertEqual((code, report['ok']), (1, False))
                self.assertIn(name.split('/')[1], report['error'])
                self.assertFalse((self.folder/'manifest.json').exists())
                (self.folder/name).unlink()

    def test_pictures(self):
        for component, name, data in (
            ('portraits', 'DWM1.png', png(2048, 2048)),
            ('slides', 'arcanum-one.png', png(4096, 3072)),
            ('worldmap', 'arcanum-map.png', png(4096, 4096)),
        ):
            self.add(f'{component}-v1/{component}/{name}', data)
            code, report = self.build(component, self.folder/f'{component}-v1')
            self.assertEqual((code, report['presets'][component]['files']), (0, 1))
            self.assertEqual(set(report['presets']), {component})
        for name, data in (('portraits/DWM1_b.png', png(512, 512)), ('portraits/ELF1.PNG', png(256, 256)),
                           ('portraits/ELF1.png', b'not a picture'), ('portraits/ELF1.png', png(2049, 1)),
                           ('portraits/ELF1.png', png(0, 1)), ('slides/Arcanum-two.png', png(8, 6)),
                           ('slides/two.png', png(8, 6)), ('worldmap/arcanum-big.png', png(4097, 4097))):
            with self.subTest(name=name, data=data):
                component = name.split('/')[0]
                self.add(f'{component}-v1/{name}', data)
                code, report = self.build(component, self.folder/f'{component}-v1')
                self.assertEqual(code, 1)
                self.assertIn(name, report['error'])
                (self.folder/f'{component}-v1'/name).unlink()

    def test_no_mixed_base_is_published(self):
        self.add('800/50000.bik')
        self.add('slides/arcanum-one.png', png(16, 12))
        for component in ('movies', 'slides'):
            code, report = self.build(component)
            self.assertEqual(code, 1)
            self.assertIn('own source base', report['error'])
            self.assertFalse((self.folder/'manifest.json').exists())


if __name__ == '__main__':
    unittest.main()
