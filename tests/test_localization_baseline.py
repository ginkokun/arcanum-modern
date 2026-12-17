#!/usr/bin/env python3
"""MRV-735: no-pack baseline and synthetic L1 encoding checks."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {'ru': 'ЁЖёж', 'uk': 'ҐЄІЇґєії'}
PACK = Path('modern-ui/language-packs/ru')


def fixtures(out):
    """Use a new empty directory only; never inspect a game or donor installation."""
    out.mkdir()

    def write(path, text, encoding):
        path = out / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode(encoding))

    for locale, marker in [('en', 'Level'), ('fr', 'Niveau'), ('unknown', 'Probe')]:
        write(Path(locale) / 'mes/intgame.mes', f'{{7}}{{decoy}}\n{{0}}{{{marker}}}\n', 'ascii')
    # Deliberately use the same path/key in both trees but different CP1251 values.
    for scope, value in [('global', 'Глобус-Ё'), ('module', 'Модуль-ё')]:
        write(PACK / scope / 'mes/probe.mes', f'{{401}}{{{value}}}\n', 'cp1251')
    write(PACK / 'module/dlg/00401probe.dlg',
          '{401}{Probe NPC}{Probe alternate}{}{condA}{402}{actA}\n'
          '{402}{Probe PC}{1}{5}{condB}{401}{actB}\n', 'ascii')
    write(PACK / 'interface.tsv', '# synthetic\r\nProbe %d\tПроба ё %d\r\n', 'utf-8')

    for locale, sample in SAMPLES.items():
        write(Path(locale) / 'probe.mes', f'{{401}}{{{sample}}}\n', 'cp1251')
        write(Path(locale) / 'probe.dlg', f'{{401}}{{{sample}}}{{1}}{{5}}{{}}{{0}}{{}}\n', 'cp1251')
        write(Path(locale) / 'probe.tsv', f'Probe\t{sample}\r\n', 'utf-8')


def definition(file, name):
    """Use the production bodies, as in test_mes_bounds.py and test_ui_localization.py."""
    src = (ROOT / 'source/src' / file).read_text()
    match = re.search(r'^(?:static )?(?:bool |void |const char\* )' + name + r'\([^\n]*\)\n(?:\{[^\n]*\}$|\{\n.*?^\})',
                      src, re.M | re.S)
    if not match:
        raise ValueError(f'Cannot extract {name} from {file}')
    return match.group()


def sdl_probe(tmp):
    """Compile the UI boundary with real SDL, using no window or installed font."""
    ui = (ROOT / 'source/src/ui/modern_ui.c').read_text()
    font = re.search(r'^typedef struct NativeFont \{.*?^\} NativeFont;', ui, re.M | re.S).group()
    functions = ('load_settings', 'settings_ini_known', 'save_settings', 'game_text', 'fold', 'glyph_points', 'text_draw')
    (tmp / 'display.inc').write_text(font + '\nstatic NativeFont fonts[1];\n' +
                                     '\n'.join(definition('ui/modern_ui.c', f) for f in functions))
    flags = os.getenv('L1_SDL_FLAGS')
    if not flags:
        flags = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'sdl3'], text=True)
    exe = tmp / 'display'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/localization_encoding_probe.c'), '-o', str(exe),
                    *shlex.split(flags)], check=True)
    (tmp / 'modern-ui').mkdir(exist_ok=True)
    return exe


def check_settings_sync(tmp):
    """E2: assert state, the rewritten keys and reload on three synthetic INIs."""
    ini = tmp / 'modern-ui/settings.ini'
    ini.parent.mkdir(exist_ok=True)
    (tmp / 'settings_sync.inc').write_text('\n'.join(
        definition('ui/modern_ui.c', f) for f in ('load_settings', 'settings_ini_known', 'save_settings')))
    exe = tmp / 'settings_sync'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-DARC_HD_SLICE', '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/settings_sync_probe.c'), '-o', str(exe)], check=True)
    env = {k: v for k, v in os.environ.items() if k != 'ARCANUM_GAME_ENCODING'}
    cases = {
        'pre-sync': ('TextScale=125\nFollowCamera=1\nSkipMapGeneration=1\nGameEncoding=windows-1251\n',
                     '125 125 1 1 50 100 0 settings 1', 'classic'),
        'hd': ('graphics.mode=hd\n', '100 100 0 0 50 100 1 default 0', 'hd'),
        'upstream': ('TextScale=75\nButtonTextScale=150\nLevelCap=100\nXPGain=50\n',
                     '75 150 0 0 100 50 0 default 0', 'classic'),
    }
    for label, (original, state, mode) in cases.items():
        ini.write_text(original)
        assert subprocess.check_output([exe], cwd=tmp, env=env, text=True).strip() == state, label
        saved = ini.read_text()
        assert set(original.splitlines()) <= set(saved.splitlines()), label
        assert f'graphics.mode={mode}' in saved.splitlines(), label
        assert subprocess.check_output([exe], cwd=tmp, env=env, text=True).strip() == state, label
        assert ini.read_text() == saved, label
    print('PASS: E2 Classic default, HD and upstream options survive settings read/write/reload')

    classic = tmp / 'settings_classic'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/settings_sync_probe.c'), '-o', str(classic)], check=True)
    # Canonical-looking text at the old 511-byte reader boundary is not a new record.
    prefix = b'FutureField='
    unknown = (b'# retained comment\r\n' + prefix + b'x' * (511 - len(prefix))
               + b'TextScale=100\x00\xff-tail\r\n'
               + b'TextScale=75\x00opaque\r\n'
               + b'TextScale=75' + b' ' * 128 + b'\x00-overlong\r\nFutureLast=untouched')
    for program, hd_mode in [(exe, True), (classic, False)]:
        graphics = b'graphics.mode=hd\r\n'
        ini.write_bytes(b'TextScale=125\r\n' + graphics + unknown)
        state = subprocess.check_output([program, '--change'], cwd=tmp, env=env, text=True).split()
        assert state[0] == '125' and state[6] == str(int(hd_mode)), state
        saved = ini.read_bytes()
        assert b'TextScale=150\n' in saved and saved.count(b'graphics.mode=') == 1, saved
        assert saved.endswith(unknown if hd_mode else graphics + unknown), saved
        state = subprocess.check_output([program], cwd=tmp, env=env, text=True).split()
        assert state[0] == '150' and state[6] == str(int(hd_mode)), state
        assert ini.read_bytes() == saved
        original = b'TextScale=125\r\n' + graphics + unknown
        for failure in ('--fail-open', '--open-exhausted', '--fail-close', '--fail-rename'):
            ini.write_bytes(original)
            subprocess.run([program, failure], cwd=tmp, env=env, check=True, capture_output=True)
            assert ini.read_bytes() == original and not list(ini.parent.glob('settings.ini.tmp.*')), failure
        subprocess.run([program, '--retry-open'], cwd=tmp, env=env, check=True, capture_output=True)
        assert ini.read_bytes() == saved and not list(ini.parent.glob('settings.ini.tmp.*'))
    # If existing settings cannot be read, don't replace them with defaults.
    ini.unlink()
    ini.mkdir()
    subprocess.run([classic], cwd=tmp, env=env, check=True, capture_output=True)
    assert ini.is_dir() and not list(ini.parent.glob('settings.ini.tmp.*'))
    ini.rmdir()
    print('PASS: E6 settings raw bytes and no-HD graphics; failure-safe open/read/close/rename')


def check(tmp, use_sdl):
    tree = tmp / 'inputs'
    fixtures(tree)
    functions = [('game/mes.c', 'parse_field'), ('game/mes.c', 'parse_entry'),
                 ('game/dialog.c', 'dialog_parse_field'), ('game/dialog.c', 'dialog_parse_entry'),
                 ('ui/intgame.c', 'modern_intgame_text'), ('ui/modern_ui.c', 'modern_ui_translate')]
    dialog = (ROOT / 'source/src/game/dialog.c').read_text()
    entry_type = re.search(r'^typedef struct DialogFileEntry \{.*?^\} DialogFileEntry;',
                           dialog, re.M | re.S).group()
    capacity = re.search(r'^#define MES_BOOK_CAPACITY .+$',
                         (ROOT / 'source/src/game/mes.c').read_text(), re.M).group()
    (tmp / 'engine.inc').write_text(capacity + '\n' + entry_type + '\n' +
                                   '\n'.join(definition(*f) for f in functions))
    exe = tmp / 'probe'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/localization_baseline_probe.c'), '-o', str(exe)], check=True)
    for locale, chosen in [('en', 'EN'), ('fr', 'FR'), ('unknown', 'EN')]:
        subprocess.run([exe, 'ui', tree / locale / 'mes/intgame.mes', chosen], check=True)
    for scope, value in [('global', 'Глобус-Ё'), ('module', 'Модуль-ё')]:
        subprocess.run([exe, 'mes', tree / PACK / scope / 'mes/probe.mes', value.encode('cp1251')], check=True)
    subprocess.run([exe, 'dlg', tree / PACK / 'module/dlg/00401probe.dlg'], check=True)
    lines = (tree / PACK / 'interface.tsv').read_bytes().splitlines(keepends=True)
    assert lines and all(line.endswith(b'\r\n') for line in lines), 'synthetic TSV must use CRLF on every line'
    rows = [line[:-2].decode('utf-8') for line in lines]
    assert [r.split('\t') for r in rows if r and not r.startswith('#')] == [['Probe %d', 'Проба ё %d']]
    display = sdl_probe(tmp) if use_sdl else None
    for locale, expected in SAMPLES.items():
        for kind in ('mes', 'dlg', 'tsv'):
            path = tree / locale / ('probe.' + kind)
            if kind == 'tsv':
                key, raw = path.read_bytes().removesuffix(b'\r\n').split(b'\t')
                assert key == b'Probe' and raw.decode() == expected
            else:
                raw = subprocess.check_output([exe, kind + '-text', path])
                assert raw.decode('cp1251') == expected
            if display:
                # The UI takes UTF-8 labels but the game stores names in its configured encoding.
                subprocess.run([display, kind, raw, expected, expected.lower(), expected.encode('cp1251')],
                               cwd=tmp, check=True, env={**os.environ, 'ARCANUM_GAME_ENCODING': ''})
    if display:
        print('PASS: RU/UK x MES/DLG/TSV: SDL draw pixels, search and input; settings and fallback')
    print('PASS: no-pack EN/FR/other; two scoped legacy MES files, NPC/PC DLG and UTF-8 TSV fixtures')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--emit-fixtures', type=Path, metavar='NEW_DIRECTORY')
    parser.add_argument('--sdl', action='store_true', help='also test native SDL3 display, search and input')
    args = parser.parse_args()
    if args.emit_fixtures:
        fixtures(args.emit_fixtures)
    else:
        with tempfile.TemporaryDirectory(prefix='arcanum-lang-baseline-') as directory:
            check(Path(directory), args.sdl)
            check_settings_sync(Path(directory))
