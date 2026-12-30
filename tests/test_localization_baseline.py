#!/usr/bin/env python3
"""MRV-735: no-pack baseline and synthetic L1 encoding checks."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
from player_text_fixture import legacy_setting_source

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
    # Follow the Modern journal path, whose UTF-8 search is separate from atlas fallback.
    functions = ('load_settings', 'save_settings', 'game_text', 'fold_search',
                 'glyph_points', 'text_draw_scaled', 'text_draw')
    (tmp / 'display.inc').write_text(font + '\nstatic NativeFont fonts[1];\n' + legacy_setting_source(ROOT / 'source/src/ui') +
                                     '\n'.join(definition('ui/modern_ui.c', f) for f in functions))
    flags = os.getenv('L1_SDL_FLAGS')
    if not flags:
        flags = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'sdl3'], text=True)
    exe = tmp / 'display'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/localization_encoding_probe.c'), '-o', str(exe),
                    *shlex.split(flags)], check=True)
    (tmp / 'modern-ui').mkdir(exist_ok=True)
    return exe


def check_settings_sync(tmp):
    """Run the exact settings routines and the mode switch entry points."""
    ini = tmp / 'modern-ui/settings.ini'
    ini.parent.mkdir(exist_ok=True)
    ui = (ROOT / 'source/src/ui/modern_ui.c').read_text()
    # Upstream subtitles remain exclusive to the Audio tab (action 449).
    audio = re.search(r'^    case 449:.*?^        break;', ui, re.M | re.S)
    assert audio, 'Audio subtitle dispatch case must exist'
    menu = 'static void menu_dispatch(int type, int action) { switch (action) {\n' + audio.group() + '\n} }\n'
    tick = re.search(r'^    if\(graphics_key .*?^    graphics_key=false;', ui, re.M | re.S).group()
    switch = '\n'.join(definition('ui/modern_ui.c', f) for f in (
        'read_hd_ini_line', 'apply_world_graphics', 'load_settings', 'save_settings', 'switch_improved_graphics',
        'menu_media_action', 'handle_graphics_key_event'))
    (tmp / 'settings_sync.inc').write_text('static bool graphics_key;\n' + legacy_setting_source(ROOT / 'source/src/ui') + switch + '\n' + menu
        + 'static void key_tick(void) {\n' + tick + '\n}\n')
    env = {k: v for k, v in os.environ.items() if k != 'ARCANUM_GAME_ENCODING'}

    exe = tmp / 'settings_sync'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror', '-DARC_HD_SLICE',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    str(ROOT / 'tests/settings_sync_probe.c'), '-o', str(exe)], check=True)

    def run(flow='save'):
        return subprocess.check_output([exe, flow], cwd=tmp, env=env, text=True).strip()

    # The world follows the one switch. A choice of an earlier version cannot leave it original.
    cases = {
        'pre-sync': ('TextScale=125\nFollowCamera=1\nSkipMapGeneration=1\nGameEncoding=windows-1251\n', '125 125 1 1 50 100 1 settings 1'),
        'mixed-panel-hd': ('CompareEquipment=0\nShowMapNotes=0\ngraphics.mode=hd\nJournalFavoritesOnly=1\nLegacyGameEncoding=windows-1252\n',
                           '100 100 0 0 50 100 1 default 0'),
        'classic': ('graphics.mode=classic', '100 100 0 0 50 100 1 default 0'),
        'upstream': ('TextScale=75\nButtonTextScale=150\nLevelCap=100\nXPGain=50\n', '75 150 0 0 100 50 1 default 0'),
    }
    for label, (original, expected) in cases.items():
        ini.write_text(original)
        assert run() == expected, label
        saved = ini.read_text()
        kept = {line for line in original.splitlines() if not line.startswith('graphics.mode=')}
        assert kept <= set(saved.splitlines()) and 'graphics.mode=' not in saved, label
        assert run() == expected and ini.read_text() == saved, label

    # A damaged line costs only itself.
    for original in (b'', b'graphics.mode=hd\rtrailing\n', b'graphics.mode=hd\0trailing\n',
                     b'unknown=' + b'x' * 119 + b'TextScale=75\n', b'TextScale=75\r' + b'x' * 200 + b'\n'):
        ini.write_bytes(original + b'TextScale=125\r\n')
        assert run().split()[0] == '125', original

    for step in ('menu-blocked', 'menu-wrong-tab', 'key-repeat', 'key-up', 'key-panel', 'key-dialog', 'key-menu'):
        assert run(step).split()[6] == '1', step
    for flow in ('menu', 'key'):
        assert run(flow).split()[6] == '0', flow
        assert run(flow + '-master-off').split()[6] == '1', flow

    # Audio changes only the dedicated subtitle key, never the Graphics INI or HD state.
    for step, expected in (('audio-subtitles', '1'), ('audio-subtitles-master-off', '0'),
                           ('audio-wrong-window', '1'), ('audio-wrong-tab', '1')):
        before = ini.read_bytes()
        assert run(step).split()[6] == expected, step
        assert ini.read_bytes() == before, step

    print('PASS: the HD world follows Improved graphics from the menu and the shortcut, whatever an earlier version stored; Audio subtitles are independent')



def check(tmp, use_sdl):
    tree = tmp / 'inputs'
    fixtures(tree)
    functions = [('game/mes.c', 'parse_field'), ('game/mes.c', 'parse_entry'),
                 ('game/dialog.c', 'dialog_parse_field'), ('game/dialog.c', 'dialog_parse_entry'),
                 ('ui/intgame.c', 'modern_intgame_text')]
    ui = (ROOT / 'source/src/ui/modern_ui.c').read_text()
    start = ui.index('typedef struct UiTranslation')
    catalogue = ui[start:ui.index('\n}', ui.index('const char* modern_ui_translate(', start)) + 2]
    dialog = (ROOT / 'source/src/game/dialog_internal.h').read_text()
    entry_type = re.search(r'^typedef struct DialogFileEntry \{.*?^\} DialogFileEntry;',
                           dialog, re.M | re.S).group()
    mes = (ROOT / 'source/src/game/mes.c').read_text()
    view = re.search(r'^typedef enum MesTextView \{.*?^\} MesTextView;', mes, re.M | re.S).group()
    encoding = (ROOT / 'source/src/game/text_encoding_selection.h').read_text()
    capacity = re.search(r'^#define GAME_TEXT_PRESENTATION_CAPACITY .+$', encoding, re.M).group()
    (tmp / 'engine.inc').write_text(capacity + '\n' + view + '\n' + entry_type + '\n' +
                                   '\n'.join(definition(*f) for f in functions) + '\n' + catalogue)
    exe = tmp / 'probe'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(tmp), '-I', str(ROOT / 'source/src'),
                    '-I', str(ROOT / 'source/src/ui'),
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
