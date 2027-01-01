"""Portable editor packaging, guide and standalone mod workflow contracts."""
import hashlib
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('package_worlded', ROOT/'tools/package-worlded-windows.py')
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class ManualParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.links, self.images = [], [], []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a':
            self.links.append(attrs.get('href', ''))
        if tag == 'img':
            self.images.append(attrs.get('src', ''))


class PackageTests(unittest.TestCase):
    def make_archive(self, path, *, art=False, omit=None, corrupt=False, extra=None):
        required = package.ART_REQUIRED if art else package.REQUIRED
        files = {name: b'fixture' for name in required if name != omit}
        if extra:
            files[extra] = b'fixture'
        manifest = {'format': 'art-editor-windows-package' if art else 'worlded-windows-package',
                    'version': 2, 'files': {n: hashlib.sha256(v).hexdigest() for n, v in files.items()}}
        if corrupt:
            files[required[0]] = b'changed'
        with zipfile.ZipFile(path, 'w') as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr('package-manifest.json', json.dumps(manifest))

    def test_archive_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'test.zip'
            for art in (False, True):
                self.make_archive(path, art=art)
                package.verify_archive(path, art=art)
                with self.assertRaises(ValueError):
                    package.verify_archive(path, art=not art)
                required = package.ART_REQUIRED if art else package.REQUIRED
                for kwargs in ([dict(omit=name) for name in required]
                               + [dict(extra=name) for name in ('../escape.dll', 'Slot0001.sav',
                                  'worlded-explorer.exe', 'script-editor.exe', required[0].upper())]
                               + [dict(corrupt=True)]):
                    with self.subTest(art=art, **kwargs):
                        self.make_archive(path, art=art, **kwargs)
                        with self.assertRaises(ValueError):
                            package.verify_archive(path, art=art)

    def test_manual_links(self):
        parser = ManualParser()
        html = (ROOT/package.GUIDE).read_text(encoding='utf-8')
        parser.feed(html)
        self.assertNotIn('base64,', html)
        self.assertTrue(parser.images)
        for src in parser.images:
            self.assertTrue(src.startswith('https://arcanum-renaissance.org/'), src)
        self.assertTrue(parser.links)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        for href in parser.links:
            if href.startswith('#'):
                self.assertIn(href[1:], parser.ids)
            elif not href.startswith(('https:', 'http:')):
                self.assertIn(href.split('#')[0], package.REQUIRED)

    def test_extracted_download(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for program in ('worlded-renaissance-v2.exe', 'screditor-renaissance.exe',
                            'worlded-explorer.exe', 'Qt6Core.dll', 'game.dat'):
                (root/program).write_bytes(b'fixture')
            output = root/'editors.zip'

            def notices(path, *args, **kwargs):
                self.assertTrue(kwargs['for_editors'])
                path.write_bytes(b'fixture')

            with patch.object(package.runpy, 'run_path', return_value={'rust_notices': notices}):
                package.package(SimpleNamespace(build_dir=root, output=output, art=False, smoke_test=False))
            extracted = root/'New editors'
            with zipfile.ZipFile(output) as archive:
                archive.extractall(extracted)
                names = archive.namelist()
            self.assertEqual(sorted(n for n in names if n.lower().endswith(('.exe', '.dll'))),
                             ['screditor-renaissance.exe', 'worlded-renaissance-v2.exe'])
            self.assertIn('worlded-renaissance-guide.html', names)
            self.assertNotIn('game.dat', names)
            for editor in ('worlded-renaissance-v2', 'screditor-renaissance'):
                for audience in ('users', 'agents'):
                    for doc in (ROOT/'tools'/editor/'docs'/audience).rglob('*'):
                        if doc.suffix in ('.md', '.jsonl'):
                            self.assertIn(doc.relative_to(ROOT).as_posix(), names)
            for name in names:
                if not name.endswith('.md'):
                    continue
                markdown = (extracted/name).read_text(encoding='utf-8')
                for target in re.findall(r'\]\(([^ )#]+)', markdown):
                    if '://' in target:
                        continue
                    dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
                    with self.subTest(source=name, link=target):
                        self.assertTrue(dest in names or any(n.startswith(dest + '/') for n in names), dest)

            game = root/'game'
            (game/'modules').mkdir(parents=True)
            spec = dict(format='renaissance-world-update', format_version=1, package_id='my-update',
                        version='1.0', revision=1, module='Arcanum', min_abi=1, max_abi=1,
                        requires=[], resources=[], operations=[
                            dict(kind='global', id='flag', revision=1, field='global_flag', index=21)])
            (root/'manifest.json').write_text(json.dumps(spec), encoding='utf-8')

            def tool(*args):
                subprocess.run([sys.executable, '-I', 'tools/world-updates/package.py', *args],
                               cwd=extracted, check=True, stdout=subprocess.DEVNULL, timeout=30)

            tool('compile', root/'manifest.json', root/'compiled')
            tool('prepare', root/'compiled', root/'publish')
            self.assertTrue((root/'publish/contribution/resources/world-updates/my-update/manifest.json').is_file())
            with zipfile.ZipFile(root/'publish/my-update-r1.zip') as mod:
                mod.extractall(root)
            tool('check', root/'my-update')
            tool('install', root/'my-update', game)
            self.assertTrue((game/'ArcanumModern/world-updates/index.mes').is_file())


if __name__ == '__main__':
    unittest.main()
