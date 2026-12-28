"""Exercise the release names shared by the updater and the download page."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

root = Path(__file__).resolve().parents[1]
index = runpy.run_path(str(root / 'tools/update-index.py'))
resolve = runpy.run_path(str(root / 'tools/website-downloads.py'))['resolve']
names = json.loads((root / 'tools/launcher/release-packages.json').read_text())


class UpdateIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dist = Path(tmp.name)
        self.output = self.dist / 'public'
        self.index = dict(format=1, tag='v2.7.0', packages=[])
        for target in index['TARGETS']:
            path = self.dist / f'build-{target}.zip'
            data = target.encode()
            path.write_bytes(data)
            self.index['packages'].append(dict(target=target, archive=path.name,
                                               sha256=hashlib.sha256(data).hexdigest()))

    def stage(self, public):
        index['stage_packages'](self.dist, self.output, self.index, public)
        page = resolve((root / 'website/index.html').read_text(), self.index)
        for package in self.index['packages']:
            target = package['target']
            self.assertEqual(package['archive'], public[target])
            self.assertEqual((self.output / public[target]).read_bytes(), target.encode())
            self.assertIn(f"/download/v2.7.0/{public[target]}", page)
        self.assertEqual(len(self.index['packages']), 4)

    def test_current(self):
        self.stage(names)
        self.assertEqual({p.name for p in self.output.iterdir()}, set(names.values()) | set(index["LEGACY"].values()))
        self.assertNotIn('macos-x86_64', index['LEGACY'])

    def test_future_renames(self):
        self.stage({target: f'New-2.7-{target}.zip' for target in names})
        for target, name in index['LEGACY'].items():
            self.assertEqual((self.output / name).read_bytes(), target.encode())

    def test_invalid_names(self):
        for bad in ['../bad.zip', '-flag.zip', 'a.zip#label', names['macos-arm64'].upper().replace('.ZIP', '.zip')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.stage({**names, 'macos-x86_64': bad})


class PrivateStageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dist = self.root / 'dist'
        self.dist.mkdir()
        self.output = self.root / 'stage'
        self.tool = self.root / 'tools/update-index.py'
        self.tool.parent.mkdir()
        shutil.copyfile(root / 'tools/update-index.py', self.tool)
        package_names = self.root / 'tools/launcher/release-packages.json'
        package_names.parent.mkdir()
        package_names.write_text(json.dumps(names))
        header = self.root / 'source/src/ui/modern_version.h'
        header.parent.mkdir(parents=True)
        header.write_text('#define ARCANUM_RENAISSANCE_VERSION "2.7.0"\n')
        # Authored markers stand in for the embedded artwork in these tiny test ZIPs.
        artwork = self.root / 'game/modern-ui'
        artwork.mkdir(parents=True)
        self.binary = b'fixture engine'
        for image in ('character-panels', 'character-sheet', 'confirmation',
                      'gamepad-buttons', 'gamepad-wheel', 'inventory-actions', 'inventory-rack'):
            marker = f'fixture-{image}'.encode()
            (artwork / f'{image}.png').write_bytes(marker)
            self.binary += marker

    def package(self, target, suffix=''):
        path = self.dist / f'build-{target}{suffix}.zip'
        engine = 'arcanum-modern'
        binary = self.binary + target.encode()
        meta = dict(version='2.7.0', revision='fixture-revision', launcher_format=1,
                    includes_game_data=False, working_tree_modified=False, target=target,
                    sha256={engine: hashlib.sha256(binary).hexdigest()})
        raw = json.dumps(meta).encode()
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(engine, binary)
            archive.writestr(index['MANIFEST'], raw)
        return path, raw

    def invoke(self, *args):
        return subprocess.run([sys.executable, str(self.tool), str(self.dist),
                               'fixture-revision', *args], capture_output=True, text=True)

    def private(self, *args):
        return self.invoke('--private-target', 'linux-x86_64', '--stage', str(self.output), *args)

    def test_single_target(self):
        path, raw = self.package('linux-x86_64')
        result = self.private()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = dict(target='linux-x86_64', archive=names['linux-x86_64'],
                        size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                        manifest_sha256=hashlib.sha256(raw).hexdigest())
        staged = self.output / 'renaissance-update.json'
        self.assertEqual(json.loads(staged.read_text()),
                         dict(format=1, tag='v2.7.0', packages=[expected]))
        zips = sorted(self.output.glob('*.zip'))
        self.assertEqual({p.name for p in zips}, {names['linux-x86_64'], index['LEGACY']['linux-x86_64']})
        for item in zips:
            self.assertEqual(item.read_bytes(), path.read_bytes())
        self.assertEqual((self.output / 'SHA256SUMS.txt').read_text(),
                         ''.join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                 for p in zips + [staged]))

    def test_missing_or_wrong_runtime(self):
        self.assertNotEqual(self.private().returncode, 0)
        self.package('macos-arm64')
        self.assertNotEqual(self.private().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_multiple_runtime_inputs(self):
        self.package('linux-x86_64')
        self.package('linux-x86_64', '-other')
        self.assertNotEqual(self.private().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_extra_platform(self):
        self.package('linux-x86_64')
        self.package('macos-arm64')
        self.assertNotEqual(self.private().returncode, 0)
        self.assertFalse(self.output.exists())

    def test_requires_fresh_stage_and_no_tag(self):
        self.package('linux-x86_64')
        self.assertNotEqual(self.invoke('--private-target', 'linux-x86_64').returncode, 0)
        self.assertNotEqual(self.private('v2.7.0').returncode, 0)
        self.assertNotEqual(self.private('--private-target', 'macos-arm64').returncode, 0)
        self.assertNotEqual(self.invoke('--private-target', 'unknown',
                                        '--stage', str(self.output)).returncode, 0)
        self.output.mkdir()
        self.assertNotEqual(self.private().returncode, 0)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_default_requires_all_targets(self):
        self.package('linux-x86_64')
        self.assertNotEqual(self.invoke('--stage', str(self.output)).returncode, 0)
        self.assertFalse(self.output.exists())
        for target in index['TARGETS'] - {'linux-x86_64'}:
            self.package(target)
        result = self.invoke('v2.7.0', '--stage', str(self.output))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.output / 'SHA256SUMS.txt').exists())
        self.assertEqual({p.name for p in self.output.glob('*.zip')},
                         set(names.values()) | set(index['LEGACY'].values()))
        self.assertEqual({p['target'] for p in json.loads(
            (self.output / 'renaissance-update.json').read_text())['packages']}, index['TARGETS'])


if __name__ == '__main__':
    unittest.main()
