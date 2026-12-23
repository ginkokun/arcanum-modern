"""Actual macOS mounted-volume mismatch check, using a disposable exFAT image.

Usage: component_volume.py HELPER
Runs only on macOS, with hdiutil; no real game, source, administrator access
or existing mounted volume is used.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from component_compat import invoke, make_source, snapshot


def main(helper):
    if sys.platform != 'darwin':
        raise SystemExit('macOS hdiutil required')
    with tempfile.TemporaryDirectory(prefix='hd-component-volume-') as tmp:
        root = Path(tmp)
        game = root/'game'
        ui = game/'modern-ui'
        ui.mkdir(parents=True)
        shared = ui/'hd-media'
        state = shared/'slides'
        target = ui/'hd-slides'
        source = root/'slides-source'
        data = b'synthetic slide'*2000
        make_source(source, [('slides','arcanum-one.png',data)])
        args = ['--component','slides']
        invoke(helper, game, source, 'install', *args, '--preset','slides')
        for path in [state, target]:
            backup = root/'unmounted-backup'
            path.rename(backup)
            path.mkdir()
            image = root/'disposable.dmg'
            subprocess.run(['hdiutil','create','-quiet','-size','100m','-fs','exFAT','-volname','HDMISMATCH','-ov',str(image)], check=True)
            mounted = False
            try:
                subprocess.run(['hdiutil','attach','-quiet','-nobrowse','-mountpoint',str(path),str(image)], check=True)
                mounted = True
                mounted_dev = os.stat(path).st_dev
                shared_dev = os.stat(shared).st_dev
                assert mounted_dev != shared_dev, 'not a distinct volume'
                shutil.copytree(backup, path, dirs_exist_ok=True)
                before = (snapshot(state), snapshot(target))
                for command in [
                    ['status','--refresh'], ['install','--preset','slides'],
                    ['cancel','--preset','slides'], ['remove','--preset','slides']
                ]:
                    invoke(helper, game, source, *command, *args, expected=8)
                    assert (snapshot(state), snapshot(target)) == before, command
                print(f'{path.name}: mounted st_dev={mounted_dev}, shared st_dev={shared_dev}; all four commands exit 8, component and target bytes unchanged')
            finally:
                if mounted:
                    subprocess.run(['hdiutil','detach','-quiet',str(path)], check=True)
                path.rmdir()
                backup.rename(path)
                image.unlink()
        invoke(helper, game, source, 'remove', *args, '--preset','slides')
        assert not (target/'arcanum-one.png').exists()
        assert os.stat(ui).st_dev == os.stat(shared).st_dev
        print(f'same-volume positive control: st_dev={os.stat(shared).st_dev}; install/remove passed')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).resolve())
