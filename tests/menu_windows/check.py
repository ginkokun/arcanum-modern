#!/usr/bin/env python3
"""Measure every window of the menu as the game draws it.

check.py SDL_INCLUDE_FOLDER. probe.c compiles the production drawing code against
a screen that only remembers. No window may leave its board, overlap, shorten a
label or show a control that cannot be clicked where it is seen, at any size of
the screen and of the letters, in English, French and a language of long words.
Without one of the pictures the windows must still be complete. The game's own
texts are not needed: labels are filler of the length they have in the game.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import ctypes
import json
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / 'source/src/ui'
PICTURES = ROOT / 'game/modern-ui'
SCREENS = ('1280x800:100:100', '1920x1080:100:100', '1280x720:75:75', '1024x768:125:125', '800x600:150:150',
           '1280x1024:150:150', '1720x720:150:100', '3840x2160:100:150')
UNIT = 900 / 941
# The wood inside the frame of each board, in the pixels of its painting:
# left edge from the middle of the screen, top edge, width and height.
BOARDS = {
    'menu-board.png': (-224, 60, 448, 690),
    'menu-board-plain.png': (-224, 100, 448, 640),
    'menu-board-middle.png': (-357, 126, 710, 622),
    'menu-board-wide.png': (-495, 103.5, 986, 788),
}
# The gun lies over this corner of the middle board.
GUN = ((-440, 716, 100, 90), (-340, 737, 90, 75))
# Controls that stand inside another one: the arrows of a movie size in its row, and those of the history in its field.
NESTED = {('hd1', 'hd13'), ('hd1', 'hd14'), ('hd2', 'hd13'), ('hd2', 'hd14'), ('hd3', 'hd13'), ('hd3', 'hd14'), ('590', '591'), ('590', '592')}
MOTION = ('menu-clockwork.png', 'menu-lamp.png', 'menu-orb.png')
WINDOW_PICTURES = ('menu-board-middle.png', 'menu-board-middle-shade.png', 'menu-board-wide.png', 'menu-board-wide-shade.png',
                   'menu-divider.png', 'menu-plaques.png', 'menu-logo.png')


def hooked(name, *changes):
    text = (UI / name).read_text(encoding='utf-8')
    for old, new in changes:
        assert text.count(old) == 1, (name, text.count(old), old)
        text = text.replace(old, new)
    return text


def source_files(folder, more):
    """The drawing code, with calls that report texts, plaques and what did not fit."""
    folder.mkdir()
    for name, changes in {
        'modern_ui.c': (
            ('    if (!font->texture) return;\n    SDL_SetTextureColorMod(font->texture,',
             '    if (!font->texture) return;\n    probe_text(font_id, text, x, y, scale);\n    SDL_SetTextureColorMod(font->texture,'),
            ('    int row=0, visible_rows=', '    const char* probe_whole=text;\n    int row=0, visible_rows='),
            ("        else if(*text=='\\n') text++;\n    }\n    return row;\n",
             "        else if(*text=='\\n') text++;\n    }\n"
             "    probe_paragraph(rect,visible_rows?row-offset-visible_rows:0,probe_whole);\n    return row;\n"),
            ('static void menu_plaque_texture(SDL_FRect rect, bool whole)\n{\n',
             "static void menu_plaque_texture(SDL_FRect rect, bool whole)\n{\n    probe_face(rect, 'P');\n"),
            ('static void hud_button_texture(SDL_FRect rect)\n{\n',
             "static void hud_button_texture(SDL_FRect rect)\n{\n    probe_face(rect, 'P');\n")),
        'modern_button_text.inc': (
            ('    if(layout.shortened && inside(', '    if(layout.shortened)probe_shortened(text);\n    if(layout.shortened && inside('),),
        'modern_menu_windows.inc': (
            ('static void menu_window_plaque(SDL_FRect rect, bool lit)\n{\n',
             "static void menu_window_plaque(SDL_FRect rect, bool lit)\n{\n    probe_face(rect, 'P');\n"),
            ('static void menu_well(SDL_FRect rect)\n{\n', "static void menu_well(SDL_FRect rect)\n{\n    probe_face(rect, 'L');\n"),
            ('static void menu_list_row(SDL_FRect rect, int action, const char* label, bool selected)\n{\n',
             'static void menu_list_row(SDL_FRect rect, int action, const char* label, bool selected)\n{\n'
             "    probe_face(rect, 'R');\n")),
        **more}.items():
        (folder / name).write_text(hooked(name, *changes), encoding='utf-8', newline='\n')
    (folder / 'zlib.h').touch()  # tig.h includes it for the archives of the game


def build(folder, sdl, name='menu_windows', more={}):
    """The probe defines what the windows ask the engine for. Everything else in the
    interface code gets an empty function that reports a window which calls it."""
    source_files(folder / 'hooked', more)
    cc = shlex.split(os.environ.get('CC', 'cc'))
    includes = [folder / 'hooked', UI, ROOT / 'source/src', ROOT / 'source/first_party/tig/include', ROOT / 'source/third_party/stb', sdl]
    code = folder / 'probe.o'
    subprocess.run([*cc, '-std=gnu11', '-O1', '-g1', '-fno-strict-aliasing', '-fmax-errors=0', '-ffunction-sections', '-fdata-sections',
                    *(f'-I{path}' for path in includes), '-c', str(ROOT / 'tests' / name / 'probe.c'), '-o', str(code)], check=True)
    undefined = subprocess.run(['nm', '-u', str(code)], check=True, capture_output=True, text=True).stdout.split()
    libraries = [ctypes.CDLL(name) for name in ('libc.so.6', 'libm.so.6')]
    unknown = [name for name in undefined
               if re.fullmatch(r'[A-Za-z]\w*', name) and name != 'U' and not any(hasattr(library, name) for library in libraries)]
    empty = folder / 'empty.c'
    empty.write_text('#include <stdio.h>\n' + ''.join(
        f'long {name}(void);\nlong {name}(void) {{ printf("X\\t{name}\\n"); return 0; }}\n' for name in unknown), encoding='utf-8')
    probe = folder / 'probe'
    subprocess.run([*cc, '-std=gnu11', '-w', '-fno-builtin', str(code), str(empty), '-Wl,--gc-sections', '-lm', '-o', str(probe)], check=True)
    return probe


def longer(text):
    """English with as many more letters as the longest translation usually has."""
    words = re.split(r'(\s+)', text)
    grow = [i for i, word in enumerate(words) if re.fullmatch(r'\W*[A-Za-z’]{3,}\W*', word)] or \
           [i for i, word in enumerate(words) if re.search('[A-Za-z]', word) and '%' not in word]
    length = len(text)
    more = 6 if length <= 12 else 9 if length <= 20 else 12 if length <= 40 else 17 if length <= 80 else 22
    extra = 'enstariolent' * 4
    for step in range(more if grow else 0):
        i = grow[step % len(grow)]
        words[i] = re.sub(r'([A-Za-z’])(\W*)$', lambda m: m[1] + extra[step] + m[2], words[i])
    return ''.join(words)


def long_language(folder):
    literal = r'"(?:[^"\\]|\\.)*"'
    pair = re.compile(r'\btr\(\s*' + literal + r'\s*,\s*(' + literal + r')\s*\)', re.S)
    texts = set()
    for path in UI.glob('modern*'):
        if path.suffix in ('.c', '.inc'):
            texts |= {json.loads(match[1]) for match in pair.finditer(path.read_text(encoding='utf-8'))}
    texts = sorted(text for text in texts if '\n' not in text and '\t' not in text and re.search('[A-Za-z]', text))
    assert len(texts) > 200
    folder.mkdir(parents=True)
    (folder / 'interface.tsv').write_text(''.join(f'{text}\t{longer(text)}\n' for text in texts), encoding='utf-8', newline='\n')


def overlap(a, b):
    return min(min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def outside(a, b):
    return max(b[0] - a[0], b[1] - a[1], a[0] + a[2] - b[0] - b[2], a[1] + a[3] - b[1] - b[3])


def near(a, b, most):
    return all(abs(p - q) < most for p, q in zip(a, b))


class Window:
    def __init__(self, name, screen, width, height):
        self.name, self.screen = name, screen
        self.canvas = (0, 0, float(width), float(height))
        self.clear()

    def clear(self):
        self.pictures, self.faces, self.controls, self.texts, self.cut, self.short = [], [], [], [], [], []
        self.places = []


def windows(output):
    found, unknown = [], Counter()
    for line in output.splitlines():
        kind, *values = line.split('\t')
        if kind == 'W':
            found.append(Window(*values))
            continue
        window = found[-1]
        if kind == 'X':
            unknown[f'{window.name} calls {values[0]}, which the probe does not have'] += 1
        elif kind == 'R':
            window.clear()
        elif kind == 'S':
            window.short.append(values[0])
        else:
            rect = tuple(map(float, values[:4]))
            {'D': window.pictures, 'F': window.faces, 'B': window.controls, 'T': window.texts, 'C': window.cut, 'H': window.places}[kind].append(
                (rect, *values[4:]))
    return found, unknown


def problems(window, sizes, complete):
    """Everything wrong with one drawn window. `complete`: no picture is missing."""
    middle, top = window.canvas[2] / 2, (window.canvas[3] - 900) / 2
    painted = [(rect, name.rsplit('/', 1)[-1]) for rect, name in window.pictures]
    boards = [(rect, name) for rect, name in painted if name in BOARDS]
    room = window.canvas
    game = window.name.startswith('game-')
    if game:
        # A window of the game keeps its own frame and buttons, whatever the menu looks like.
        if any(name.startswith('menu-') for _, name in painted):
            yield 'has pictures of the menu'
        panel = [rect for rect, name in painted if name == 'play-panel.png']
        x, y = min(rect[0] for rect in panel), min(rect[1] for rect in panel)
        room = (x + 24, y + 24, max(rect[0] + rect[2] for rect in panel) - x - 48, max(rect[1] + rect[3] for rect in panel) - y - 48)
    elif complete:
        if len(boards) != 1:
            yield f'has {len(boards)} boards'
            return
        x, y, w, h = BOARDS[boards[0][1]]
        room = (middle + x * UNIT, top + y * UNIT, w * UNIT, h * UNIT)
        for name in MOTION:
            if name not in (picture for _, picture in painted):
                yield f'has a still scene behind it: {name} is not drawn'
        for rect, name in painted:
            if name in sizes and name not in MOTION and name != 'menu-plaques.png' and 'shade' not in name:
                wide, high = sizes[name]
                if abs(rect[2] * high - rect[3] * wide) > .01 * rect[3] * wide:
                    yield f'stretches {name}: {rect}'
    pieces = [rect for rect, name in painted if name == 'menu-plaques.png']
    for face, kind in window.faces:
        # The pieces of a plaque cover all of it once.
        area = sum(rect[2] * rect[3] for rect in pieces if outside(rect, face) < 2)
        if kind == 'P' and pieces and not game and not .9 < area / (face[2] * face[3]) < 1.1:
            yield f'has a plaque with gaps: {face}'
    for label in window.short:
        yield f'shortens "{label}"'
    for rect, rows, text in window.cut:
        area = (rect[0], rect[1] - 20, rect[2] + 60, rect[3] + 40)
        if not any(control[2] < 60 and overlap(control, area) > 0 for control, *_ in window.controls):
            yield f'hides {rows} rows of "{text[:40]}" and has no arrows'

    controls = [(rect, action) for rect, _, action in window.controls]
    texts = [(rect, text) for rect, text in window.texts if rect[2] > 1 and text.strip()]
    if not texts:
        yield 'is empty'
    for rect, action in controls:
        if outside(rect, room) > .6:
            yield f'control {action} leaves the board by {outside(rect, room):.1f}'
        if action not in ('hd13', 'hd14') and not any(near(rect, face, 2) for face, _ in window.faces):
            yield f'control {action} is not drawn where it is clicked: {rect}'
    for face, kind in window.faces:
        if kind != 'L' and not any(near(rect, face, 2) for rect, _ in controls):
            yield f'shows a button that cannot be clicked: {face}'
    for i, (rect, action) in enumerate(controls):
        for other, second in controls[i + 1:]:
            if overlap(rect, other) > .6 and not ((action, second) in NESTED and outside(other, rect) < 1.5):
                yield f'controls {action} and {second} overlap by {overlap(rect, other):.1f}'
    if boards and boards[0][1] == 'menu-board-middle.png':
        for x, y, w, h in GUN:
            gun = (middle + x * UNIT, top + y * UNIT, w * UNIT, h * UNIT)
            for rect, what in controls + texts:
                if overlap(rect, gun) > -2:
                    yield f'"{what}" is behind the gun'
    for i, (rect, text) in enumerate(texts):
        if outside(rect, room) > 1.5:
            yield f'"{text}" leaves the board by {outside(rect, room):.1f}'
        for control, action in controls:
            if overlap(rect, control) > 1.5 and outside(rect, control) > 2:
                yield f'"{text}" crosses control {action} by {overlap(rect, control):.1f}'
        for other, second in texts[i + 1:]:
            # Engraved letters are drawn twice, the shadow first.
            if overlap(rect, other) > 2.5 and not (text == second and near(rect, other, 3)):
                yield f'"{text}" and "{second}" overlap by {overlap(rect, other):.1f}'


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    sizes = {path.name: struct.unpack('>II', path.read_bytes()[16:24]) for path in PICTURES.glob('menu-*.png')}
    assert all(name in sizes for name in (*BOARDS, *WINDOW_PICTURES, *MOTION))
    with tempfile.TemporaryDirectory(prefix='arcanum-menu-windows-') as temp:
        temp = Path(temp)
        probe = build(temp, sdl)
        (temp / 'modern-ui').mkdir()
        for path in PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        long_language(temp / 'modern-ui/language-packs/long')

        def run(language, screens, without=''):
            environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off',
                           'PROBE_WITHOUT': f'modern-ui/{without}'}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8')
            what = f'{language}, without {without}' if without else language
            if made.returncode:
                raise SystemExit(f'{what}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            found, unknown = windows(made.stdout)
            said = [f'{what}: {text} ({count} times)' for text, count in unknown.items()]
            for window in found:
                said += [f'{what}, {window.screen}: {window.name} {text}' for text in dict.fromkeys(problems(window, sizes, not without))]
            return len(found), said

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        jobs += [('English', ('1280x800:100:100',), name) for name in ('menu-scene.png', *WINDOW_PICTURES)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    for text in said[:400]:
        print(text)
    assert count > 1000
    if said:
        raise SystemExit(f'{len(said)} faults in {count} windows')
    print(f'PASS: {count} windows of the menu stay on their boards, and every control is where it is seen')


if __name__ == '__main__':
    main()
