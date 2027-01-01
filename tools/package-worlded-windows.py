#!/usr/bin/env python3
"""Build and smoke-test the independent Windows x64 editor downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = ('worlded-renaissance-v2.exe', 'screditor-renaissance.exe')
GUIDE = 'worlded-renaissance-guide.html'
DOCS = (
    'docs/world-updates.md', 'docs/housing.md', 'resources/house/catalog.json',
    'tools/world-updates/package.py', 'tools/world-updates/package_gui.py',
    'tools/world-updates/FORMAT.md', 'examples/scripts/README.md',
    'examples/scripts/49000_reward_chest.wscript', 'examples/scripts/49001_reward_keeper.wscript',
    'examples/scripts/49001_reward_keeper.wdlg', 'examples/scripts/reward_chest.native.txt',
    'tools/worlded-renaissance-v2/README.md', 'tools/screditor-renaissance/README.md',
    'tools/screditor-renaissance/docs/agents/operations.jsonl',
    *(f'tools/{editor}/docs/{audience}/{file}.md' for editor, audiences in (
        ('worlded-renaissance-v2', {
            'users': ('README', 'atlas', 'distribution', 'scenarios', 'workspace'),
            'agents': ('README', 'atlas', 'editing', 'reference', 'scenarios'),
        }),
        ('screditor-renaissance', {
            'users': ('README', 'language', 'operations'),
            'agents': ('README',),
        }),
    ) for audience, files in audiences.items() for file in files),
)
REQUIRED = (*PROGRAMS, GUIDE, *DOCS, 'README.txt', 'licenses/Rust.txt', 'licenses/arcanum-ce-LICENSE.md')
ART_REQUIRED = ('art-editor.exe', 'docs/art-editor.md', 'Qt6Core.dll', 'Qt6Gui.dll',
                'Qt6Widgets.dll', 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll',
                'platforms/qwindows.dll', 'platforms/qoffscreen.dll',
                'licenses/THIRD-PARTY.txt', 'licenses/LGPL-3.txt', 'licenses/GPL-3.txt',
                'licenses/arcanum-ce-LICENSE.md')
MANIFEST = 'package-manifest.json'
README = """Arcanum Renaissance editors for Windows x64

Extract the entire ZIP into a new folder. Keep the two programs together.
Open worlded-renaissance-guide.html in a browser. Images load from arcanum-renaissance.org.
The Markdown guides and command references are available locally.

Run worlded-renaissance-v2.exe to work on maps, the campaign or an Edwin Harrow house.
Select your own Arcanum installation. Some property sheets and menus require the
original WorldEd.exe 1.0.7.4. Use File > Load WorldEd resources to locate it.

Run screditor-renaissance.exe to edit scripts and dialogues.
Try the example project in examples/scripts. Choose a separate folder for compiled files.
For command examples in the guides, replace ./target/release/ with the extracted folder.

WorldEd guides    tools/worlded-renaissance-v2/docs/users and docs/agents
ScrEditor guides  tools/screditor-renaissance/docs/users and docs/agents
Mod tools         tools/world-updates/package.py and package_gui.py (Python 3, Tk for the GUI)
Housing catalog   resources/house/catalog.json

Playtesting requires Arcanum Renaissance. Purchase tests also require Python 3.
Use a matching source checkout for contributions and full housing catalog builds.
"""


def verify_archive(path, *, art=False):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(name.casefold() for name in names)):
            raise ValueError('Duplicate or case-colliding archive entries')
        required = set(ART_REQUIRED if art else REQUIRED) | {MANIFEST}
        missing = required.difference(names)
        if missing:
            raise ValueError('Missing package files: ' + ', '.join(sorted(missing)))
        for name in names:
            if '\\' in name or ':' in name or any(not p or p.endswith((' ', '.')) for p in name.split('/')):
                raise ValueError('Unsafe archive path: ' + name)
            if name not in required and not (art and name.lower().endswith('.dll')):
                raise ValueError('Unexpected file in editor archive: ' + name)
            if not archive.getinfo(name).file_size:
                raise ValueError('Empty file in editor archive: ' + name)
        manifest = json.loads(archive.read(MANIFEST))
        if (manifest.get('format') != ('art-editor-windows-package' if art else 'worlded-windows-package')
                or manifest.get('version') != 2 or set(manifest['files']) != set(names) - {MANIFEST}):
            raise ValueError('Package manifest does not match ZIP')
        for name, digest in manifest['files'].items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError('Package digest mismatch: ' + name)
        if archive.testzip():
            raise ValueError('ZIP checksum failure')


def smoke_test(path, *, art=False):
    if os.name != 'nt':
        raise RuntimeError('Windows is required for executable smoke tests')
    verify_archive(path, art=art)
    with tempfile.TemporaryDirectory(prefix='Renaissance editors ') as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(path) as archive:
            archive.extractall(root)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('QT_', 'QML'))}
        system = Path(env.get('SystemRoot', 'C:/Windows'))
        env['PATH'] = str(system/'System32') + os.pathsep + str(system)
        if art:
            subprocess.run([root/'art-editor.exe', '--smoke-test', '-platform', 'offscreen'],
                           cwd=root, env=env, check=True, timeout=30)
        else:
            for script, argument in [('test_worlded_v2_cli.py', root),
                                     ('test_script_editor_cli.py', root/PROGRAMS[1]),
                                     ('test_rust_editors.py', root)]:
                subprocess.run([sys.executable, '-X', 'utf8', ROOT/'tests'/script, argument],
                               cwd=root, env=env, check=True, timeout=210)
            subprocess.run([root/PROGRAMS[1], '--compile-project', 'examples/scripts', '--output', 'compiled'],
                           cwd=root, env=env, check=True, timeout=30)
            subprocess.run([sys.executable, 'tools/world-updates/package.py', '--help'],
                           cwd=root, env=env, check=True, timeout=30, stdout=subprocess.DEVNULL)


def stage_editors(stage, build):
    for name in PROGRAMS:
        shutil.copy2(build/name, stage/name)
    for name in (*DOCS, GUIDE):
        target = stage/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/name, target)
    (stage/'README.txt').write_text(README, encoding='utf-8')
    rust = runpy.run_path(str(ROOT/'tools/build-rust.py'))
    rust['rust_notices'](stage/'licenses/Rust.txt', 'windows', 'x86_64', for_editors=True)


def copy_msvc_runtime(stage):
    """Ship app-local CRT libraries even outside a VS developer prompt."""
    vswhere = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)'))/'Microsoft Visual Studio/Installer/vswhere.exe'
    roots = []
    if os.environ.get('VCINSTALLDIR'):
        roots.append(Path(os.environ['VCINSTALLDIR'])/'Redist/MSVC')
    if vswhere.is_file():
        result = subprocess.run([str(vswhere), '-latest', '-products', '*', '-requires',
                                 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                                 '-property', 'installationPath'], check=True, capture_output=True, text=True)
        if result.stdout.strip():
            roots.append(Path(result.stdout.strip())/'VC/Redist/MSVC')
    for root in roots:
        versions = sorted((p for p in root.glob('*') if p.name[0].isdigit()),
                          key=lambda p: tuple(int(n) for n in p.name.split('.')), reverse=True)
        for version in versions:
            libraries = list(version.glob('x64/Microsoft.VC*.CRT/*.dll'))
            if libraries:
                for library in libraries:
                    shutil.copy2(library, stage/library.name)
                return
    raise RuntimeError('MSVC x64 redistributable DLLs not found; install Visual Studio C++ build tools')


def stage_art(stage, build, qtbin, extra_dll):
    programs = build/'Release' if (build/'Release/art-editor.exe').is_file() else build
    shutil.copy2(programs/'art-editor.exe', stage/'art-editor.exe')
    for path in extra_dll:
        if path.suffix.lower() != '.dll':
            raise ValueError('--extra-dll accepts DLL files only')
        shutil.copy2(path, stage/path.name)
    subprocess.run([qtbin/'windeployqt.exe', '--release', '--no-compiler-runtime', '--no-translations',
                    stage/'art-editor.exe'], check=True)
    shutil.copy2(qtbin.parent/'plugins/platforms/qoffscreen.dll', stage/'platforms/qoffscreen.dll')
    copy_msvc_runtime(stage)
    (stage/'docs').mkdir()
    shutil.copy2(ROOT/'docs/art-editor.md', stage/'docs/art-editor.md')
    for name in ('THIRD-PARTY.txt', 'LGPL-3.txt', 'GPL-3.txt'):
        shutil.copy2(ROOT/'tools/script-editor/licenses'/name, stage/'licenses'/name)


def package(args):
    build = args.build_dir.resolve()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.editor-package-', dir=output.parent) as temporary:
        stage = Path(temporary)/'stage'
        (stage/'licenses').mkdir(parents=True)
        shutil.copy2(ROOT/'source/LICENSE.md', stage/'licenses/arcanum-ce-LICENSE.md')
        if args.art:
            stage_art(stage, build, args.qt_bin.resolve(), args.extra_dll)
        else:
            stage_editors(stage, build)
        files = {p.relative_to(stage).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(stage.rglob('*')) if p.is_file()}
        manifest = {'format': 'art-editor-windows-package' if args.art else 'worlded-windows-package',
                    'version': 2, 'files': files}
        archive = stage.parent/'output.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as out:
            for name in files:
                out.write(stage/name, name)
            out.writestr(MANIFEST, json.dumps(manifest, indent=2)+'\n')
        check = smoke_test if args.smoke_test else verify_archive
        check(archive, art=args.art)
        os.replace(archive, output)
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--smoke-test', action='store_true')
    parser.add_argument('--verify', type=Path)
    parser.add_argument('--art', action='store_true', help='Package the standalone Qt ART Editor')
    parser.add_argument('--qt-bin', type=Path)
    parser.add_argument('--extra-dll', type=Path, action='append', default=[])
    args = parser.parse_args()
    if args.verify:
        check = smoke_test if args.smoke_test else verify_archive
        check(args.verify, art=args.art)
        print('Verified', args.verify)
        return
    if args.art and not args.qt_bin:
        parser.error('--art requires --qt-bin')
    if not args.art and (args.qt_bin or args.extra_dll):
        parser.error('Qt and extra DLLs are only supported with --art')
    args.build_dir = args.build_dir or ROOT/('build/art-release' if args.art else 'target/x86_64-pc-windows-msvc/release')
    args.output = args.output or ROOT/'dist'/('worlded-renaissance-art-editor-win.zip' if args.art else 'worlded-renaissance-win.zip')
    package(args)


if __name__ == '__main__':
    main()
