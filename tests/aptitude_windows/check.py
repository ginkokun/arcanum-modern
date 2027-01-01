#!/usr/bin/env python3
"""The finish for magick and technology changes the wood and metal of the windows and nothing else.

check.py SDL_INCLUDE_FOLDER. The probes of game_windows, work_windows and book_window draw their screens for a hero
of technology, of magick and between the two. Every control, place, word, mark and way of the direction pad must be
the same, and so must every picture that is not of wood or metal. Near the middle, and without a picture of the
finish, every line is the same. The new corners lie whole on the steel corners that a case has in its plain colours,
which the checks of the windows keep clear of everything. tests/aptitude_sheet looks after the copies.
"""
from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from aptitude_look import check as look  # noqa: E402
from book_window import check as book  # noqa: E402
from game_windows import check as game  # noqa: E402
from menu_windows import check as menu  # noqa: E402
from work_windows import check as work  # noqa: E402

SIDES = 'technology', 'magick'
PICTURES = [f'aptitude-{side}-{name}.png' for side in SIDES for name in ('hero', 'board', 'sheet', 'windows')]
# The plain pictures that a side has copies of. A copy has no name.
WORN = tuple(f'/game-{name}.png' for name in ('board', 'pieces', 'hero', 'fittings', 'papers', 'slip'))
CORNERS = tuple(f'/aptitude-{side}-sheet.png' for side in SIDES)
MORE = {
    'modern_aptitude.inc': look.HOOKS['modern_aptitude.inc'][:2],
    'modern_aptitude_windows.inc': (
        ('look_power(2) <= 0) return;\n', 'look_power(2) <= 0) return;\n    probe_corners(box);\n'),),
    'modern_ui.c': (
        ('static void update_geometry(void)\n{\n', 'static void update_geometry(void)\n{\n    probe_dress();\n'),)}
PROBES = {'game': ({**game.HOOKS, **game.LAYERS}, game.SCREENS), 'work': (work.HOOKS, work.SCREENS), 'book': (book.HOOKS, work.SCREENS)}
# A pixel of a corner at its full size, and a unit of the large picture its ball is measured on, in units of the screen.
PIXEL, BENCH = 1 / 1.5, .942


def number(name):
    return float(re.search(rf'{name} = ([\d.]+)f?;', (menu.UI / 'modern_aptitude_windows.inc').read_text(encoding='utf-8'))[1])


def corners():
    """What of a new corner reaches beyond the steel corner under it."""
    size, scale = number('LOOK_LESS'), number('LOOK_LARGE')
    assert .5 < size <= 1 and scale > 0
    board = look.rows(menu.PICTURES / 'game-board.png')

    # Steel is the one thing of the board as grey as this near its edges.
    def steel(x, y):
        red, _, blue = board[y][x * 4:x * 4 + 3]
        return 40 < red < 1.7 * blue
    long = max(x + 1 for x in range(20, 70) if steel(x, 6)) / 1.2
    thick = max(y + 1 for y in range(8, 40) if steel(30, y)) / 1.2
    yield from () if 36 < long < 44 and 13 < thick < 20 else [f'the steel corner measures {long:.1f} and {thick:.1f}']
    table = (menu.UI / 'modern_aptitude_sheet_pieces.inc').read_text(encoding='utf-8')
    for side in SIDES:
        picture = look.rows(menu.PICTURES / f'aptitude-{side}-sheet.png')
        part = table.split(f'{side}_sheet[]')[1].split('};')[0]
        found = re.findall(r'LOOK_CORNER \+ (\d), LOOK_LAID, \d, (\d+), (\d+), (\d+), (\d+), (-?\d+), (-?\d+) ', part)
        assert len(found) == 4
        for name, *place in found:
            x, y, w, h, left, top = map(int, place)
            # Counted from the corner of the case inwards, whichever corner it is.
            spots = [(abs(left + u + .5) * PIXEL, abs(top + v + .5) * PIXEL) for v in range(h) for u in range(w) if picture[y + v][(x + u) * 4 + 3] > 170]
            if side == 'magick':
                spots += [((17 + 10.95 * math.cos(k / 8)) * BENCH, (17 + 10.95 * math.sin(k / 8)) * BENCH) for k in range(51)]
            out = max(min(max(a * size - long, b * size - thick), max(a * size - thick, b * size - long)) for a, b in spots)
            if out > .5:
                yield f'{side}: corner {name} reaches {out:.1f} beyond the steel corner of the case'


def drawn():
    """Each picture of a new corner as it was drawn, in units from the corner of the case it belongs to: its silver or
    steel, its ball, what holds the ball, and the light, which is the widest (131 pixels, or 52.4 units)."""
    size, table = number('LOOK_LESS'), (menu.UI / 'modern_aptitude_sheet_pieces.inc').read_text(encoding='utf-8')
    found = {}
    for side in SIDES:
        rows = re.findall(r'LOOK_CORNER \+ (\d), LOOK_(?:LAID|ABOVE|LIT), \d, \d+, \d+, (\d+), (\d+), (-?\d+), (-?\d+) ', table.split(f'{side}_sheet[]')[1].split('};')[0])
        places = [(int(name), *(int(v) * PIXEL * size for v in (left, top, w, h))) for name, w, h, left, top in rows]
        if side == 'magick':
            middle, radius = 17 * BENCH * size, 10.95 * BENCH * size
            places += [(name, (-1 if name % 2 else 1) * middle - radius, (-1 if name > 1 else 1) * middle - radius, 2 * radius, 2 * radius) for name in range(4)]
        assert {name for name, *_ in places} == set(range(4))
        found[f'/aptitude-{side}-sheet.png'] = places
    return found


def strays(worn, places):
    """New corners that do not lie as they were drawn: in the four corners of a large case, as large as their
    pictures, and before anything else is drawn on that case, so that their light lies under letters, things and keys."""
    case, left, before, rounded = None, [], True, 0
    for line in (*worn.splitlines(), 'W\t'):
        kind, *values = line.split('\t')
        if kind == 'D' and values[4].endswith(CORNERS):
            at = list(map(float, values[:4]))
            if not case or not before:
                yield f'drawn without a case or over what lies on it: {line}'
                continue
            own = places[next(side for side in CORNERS if values[4].endswith(side))]
            left = own[:] if left is None else left
            same = [place for place in own if max(abs(a - b) for a, b in zip(at, (
                case[0] + (case[2] if place[0] % 2 else 0) + place[1], case[1] + (case[3] if place[0] > 1 else 0) + place[2], *place[3:]))) <= rounded]
            if not same:
                yield f'not where or not as large as it was drawn: {line}'
            left = [place for place in left if place not in same]
        elif kind in 'WL':
            if kind == 'W' and len(values) > 1:
                # An edge of a case is laid on a whole pixel of the screen (menu_pixels), at most half of one away.
                rounded = .5 * float(values[3]) / int(re.match(r'\d+x(\d+)', values[1])[1]) + .03
            if case and (left is None or left):
                yield f'the case at {case} lacks {"every corner" if left is None else left}'
            case, left, before = (tuple(map(float, values[:4])), None, True) if kind == 'L' else (None, [], True)
        else:
            before = False


def broken(worn):
    """Outputs of a program with one corner wrong each. All of them must be found."""
    lines = worn.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith('L\t'))
    corners = [i for i in range(first + 1, len(lines)) if lines[i].endswith(CORNERS)]
    end = next(i for i in range(first + 1, len(lines)) if not lines[i].endswith(CORNERS))
    largest = max((i for i in corners if i < end), key=lambda i: float(lines[i].split('\t')[3]))

    def changed(i, *by):
        kind, *values = lines[i].split('\t')
        return [*lines[:i], '\t'.join([kind, *(f'{float(v) + d:.2f}' for v, d in zip(values, by)), *values[4:]]), *lines[i + 1:]]
    yield 'a corner two units further in', changed(corners[0], 2, 2, 0, 0)
    yield 'a corner two units outside', changed(corners[0], -2, 0, 0, 0)
    yield 'the widest picture two units wider', changed(largest, 0, 0, 2, 0)
    yield 'the widest picture a tenth larger', changed(largest, 0, 0, 5, 5)
    yield 'a corner missing', lines[:corners[0]] + lines[corners[0] + 1:]
    yield 'the widest picture over what lies on the case', [*lines[:largest], *lines[largest + 1:end + 1], lines[largest], *lines[end + 1:]]


def alike(plain, worn, places):
    """What differs between two outputs beside the wood, the metal and the corners."""
    def kept(output):
        return [line for line in output.splitlines() if line[:2] != 'L\t' and not (line[:2] == 'D\t' and line.endswith((*WORN, *CORNERS)))]
    window, here, notes = '', set(plain.splitlines()), 0
    for line in worn.splitlines():
        window = line if line[:2] == 'W\t' else window
        if line[:2] == 'D\t' and line.endswith(WORN):
            # The notes on a map keep their look, also under the window of a note.
            if not window.startswith(('W\tmap', 'W\tnote')) or line not in here or max(map(float, line.split('\t')[3:5])) > 40:
                return f'{window}: draws the plain {line}'
            notes += 1
    if 'W\tmap-town\t' in worn and not notes:
        return 'the notes on a map have another look'
    for fault in strays(worn, places):
        return f'a corner {fault}'
    one, other = kept(plain), kept(worn)
    for a, b in zip(one, other):
        window = a if a[:2] == 'W\t' else window
        if a != b:
            return f'{window}: {a!r} became {b!r}'
    return None if len(one) == len(other) else f'{len(one)} lines became {len(other)}'


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    said, places = list(corners()), drawn()
    with tempfile.TemporaryDirectory(prefix='arcanum-aptitude-windows-') as temp, ThreadPoolExecutor(os.cpu_count()) as pool:
        temp = Path(temp)

        def build(name):
            hooks = {file: (*PROBES[name][0].get(file, ()), *MORE.get(file, ())) for file in {**PROBES[name][0], **MORE}}
            (temp / name / 'modern-ui').mkdir(parents=True)
            for path in menu.PICTURES.iterdir():
                if path.is_file():
                    (temp / name / 'modern-ui' / path.name).symlink_to(path)
            menu.long_language(temp / name / 'modern-ui/language-packs/long')
            return menu.build(temp / name, sdl, f'aptitude_windows/{name}', hooks)

        probes = dict(zip(PROBES, pool.map(build, PROBES)))

        def draw(name, language, screens, points, *without):
            environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off',
                           'PROBE_APTITUDE': str(points), 'PROBE_WITHOUT': ' '.join(f'modern-ui/{picture}' for picture in without)}
            environment.pop('PROBE_FRENCH', None)
            made = subprocess.run([str(probes[name]), *screens], cwd=temp / name, env=environment, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if made.returncode:
                raise SystemExit(f'{name}, {language}, {points}, without {without}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(name, language, screens, same):
            found, middle = [], draw(name, language, screens, 0)
            for points in (-100, 100) if language == 'English' else (100,):
                worn = draw(name, language, screens, points)
                fault = alike(middle, worn, places)
                if fault or 'L\t' not in worn:
                    found.append(f'{name}, {language}, {points}: {fault or "no case has corners"}')
                else:
                    found += [f'{name}, {language}, {points}: nobody would see {what}' for what, lines in broken(worn) if not any(strays('\n'.join(lines), places))]
            for points, picture in same:
                if draw(name, language, screens[:1], points, *picture) not in middle:
                    found.append(f'{name}, {language}, {points} without {picture}: not the windows themselves')
            return middle.count('W\t'), found

        same = [(-5, ()), (10, ())] + [(100 if 'magick' in name else -100, (name,)) for name in PICTURES]
        jobs = [(name, language, PROBES[name][1][i::4], same[i::4] if language == 'English' else ())
                for name in PROBES for language in ('English', 'long') for i in range(4)]
        results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(windows for windows, _ in results)
    said += [text for _, texts in results for text in texts]
    for text in said[:100]:
        print(text[:600])
    assert count > 1000
    if said:
        raise SystemExit(f'{len(said)} faults in {count} windows')
    print(f'PASS: {count} windows keep everything but their wood and metal at every aptitude')


if __name__ == '__main__':
    main()
