#!/usr/bin/env python3
"""The finish for magick and technology changes the look of the character sheet and nothing else.

check.py SDL_INCLUDE_FOLDER. probe.c draws the screens of tests/sheet_window for heroes from all technology
to all magick, whose companion leans to the other side. Every control, word, number, piece and way of the
direction pad must stand where it stands for a hero between the two; near the middle, and without a picture of
the finish, every line of what is drawn is the same. The probe itself looks after the copies and their files.
"""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from aptitude_look import check as look  # noqa: E402
from menu_windows import check as menu  # noqa: E402
from sheet_window import check as sheet  # noqa: E402

SIDES = 'technology', 'magick'
PICTURES = [f'aptitude-{side}-{name}.png' for side in SIDES for name in ('hero', 'board', 'sheet')]
DRAWN = 'SDL_RenderTexture(renderer, look_sheet, &src, &dst);\n'
HOOKS = {**sheet.HOOKS, 'modern_aptitude.inc': look.HOOKS['modern_aptitude.inc'][:2] + (
    ('float light, float alpha)\n{\n    SDL_SetTextureColorModFloat(sheet,',
     'float light, float alpha)\n{\n    probe_finish(sheet, src, dst);\n    SDL_SetTextureColorModFloat(sheet,'),
), 'modern_aptitude_sheet.inc': (
    ('look_glow(l->step)) : 1);\n        ' + DRAWN, 'look_glow(l->step)) : 1);\n        probe_finish(look_sheet, src, dst);\n        ' + DRAWN),
), 'modern_game_windows.inc': (
    ('static SDL_Texture* game_sheet_load(const char* path, int width, int height)\n{\n',
     'static SDL_Texture* game_sheet_load(const char* path, int width, int height)\n{\n    probe_load(path);\n'),
    ('    if (!sheet || rect.w <= 0 || rect.h <= 0) return;\n',
     '    if (!sheet || rect.w <= 0 || rect.h <= 0) return;\n    probe_piece(sheet, p->y + p->h + p->edge);\n'),
)}


def apart(one, other):
    """Two rows of opacity differ by more than how a browser smooths an edge: a shifted piece differs by 255."""
    return one != other and any(abs(a - b) > 80 for a, b in zip(one, other))


def outlines(pictures):
    """A piece in the metal of a side lies where the plain one does. The game keeps the edge of the plain one."""
    plain, board, *sides = pictures
    table = (menu.UI / 'modern_game_hero.inc').read_text(encoding='utf-8')
    for side, hero, case in zip(SIDES, sides[::2], sides[1::2]):
        for name, *place in re.findall(r'\[HERO_(\w+)\] = \{ (\d+), (\d+), (\d+), (\d+), (\d+),', table):
            x, y, w, h, edge = map(int, place)
            # The roots of magick take the place of these, and come with a sheet of their own.
            if name.startswith(('WORKS', 'WHEELS')) and side == 'magick':
                continue
            span = slice((x - edge) * 4 + 3, (x + w + edge) * 4, 4)
            if any(apart(hero[line][span], plain[line][span]) for line in range(y - edge, y + h + edge)):
                yield f'{side}: {name} has another outline'
        if any(a[3::4] != b[3::4] for a, b in zip(board, case)):
            yield f'{side}: the case has another outline'


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    sheets = [menu.PICTURES / name for name in ('game-hero.png', 'game-board.png', *(name for name in PICTURES if 'sheet' not in name))]
    with tempfile.TemporaryDirectory(prefix='arcanum-aptitude-sheet-') as temp, ProcessPoolExecutor(3) as unpacking:
        temp, unpacked = Path(temp), unpacking.map(look.rows, sheets)  # while the probe is built
        probe = menu.build(temp, sdl, 'aptitude_sheet', HOOKS)
        (temp / 'modern-ui').mkdir()
        for path in menu.PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        menu.long_language(temp / 'modern-ui/language-packs/long')

        def draw(language, screens, points, *without):
            environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off',
                              'PROBE_APTITUDE': str(points), 'PROBE_WITHOUT': ' '.join(f'modern-ui/{name}' for name in without)}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if made.returncode:
                raise SystemExit(f'{language}, {points}, without {without}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout.partition('SCREENS\n')[2]

        def run(language, screens):
            found, middle = [], draw(language, screens, 0)
            # A copy has no name, and what is laid on it is drawn under none, so a picture is no measure here.
            still = [line for line in middle.splitlines() if line[:1] not in 'DR']
            english = language == 'English'
            for points in (-100, -50, 50, 100) if english else (-100, 100):
                there = [line for line in draw(language, screens, points).splitlines() if line[:1] not in 'DR']
                different = next((pair for pair in zip(still, there) if pair[0] != pair[1]), None)
                if different or len(still) != len(there):
                    found.append(f'{language}, {screens}, {points}: {different or (len(still), len(there))}')
            same = [(-5, ''), (10, '')] + [(-100, name) for name in PICTURES[:3]] + [(100, name) for name in PICTURES[3:]]
            for points, name in same if english else ():
                if not middle.startswith(draw(language, screens[:1], points, *([name] if name else []))):
                    found.append(f'{language}, {points} without {name}: not the sheet itself')
            return middle.count('\nW\t') + 1, found

        jobs = [(language, sheet.SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
        faulty = list(outlines(list(unpacked)))
    count = sum(sheets for sheets, _ in results)
    faulty += [text for _, texts in results for text in texts]
    for text in faulty[:400]:
        print(text)
    assert count > 1000
    if faulty:
        raise SystemExit(f'{len(faulty)} faults in {count} sheets')
    print(f'PASS: {count} character sheets keep every control, word and number at every aptitude')


if __name__ == '__main__':
    main()
