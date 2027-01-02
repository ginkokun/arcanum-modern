#!/usr/bin/env python3
"""The finish for magick and technology changes the look of the panels over the world and nothing else.

check.py SDL_INCLUDE_FOLDER [LANGUAGE...]. probe.c draws the screens of tests/world_panels for heroes from all
technology to all magick. Every control, word, figure, face and hint must stand where it stands for
a hero between the two; near the middle, and without a picture of the finish, every line of what is
drawn is the same. The probe itself looks after the points, the gauges, the signs and the sheets.
"""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from menu_windows import check as menu  # noqa: E402
from world_panels import check as world  # noqa: E402

PICTURES = [f'aptitude-{side}-{sheet}.png' for side in ('technology', 'magick') for sheet in ('still', 'live')]
HOOKS = {**world.HOOKS, 'modern_aptitude.inc': (
    ('50 * stat_base_get(pc, STAT_MAGICK_POINTS) - 55 * stat_base_get(pc, STAT_TECH_POINTS)',
     '50 * probe_points(pc, STAT_MAGICK_POINTS) - 55 * probe_points(pc, STAT_TECH_POINTS)'),
    ('? art_pixels(', '? probe_icon_pixels('),
    ('static SDL_Texture* aptitude_picture(const char* path, int height)\n{\n',
     'static SDL_Texture* aptitude_picture(const char* path, int height)\n{\n    probe_loads++;\n'),
    ('static void aptitude_draw_from(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst, float light, float alpha)\n{\n',
     'static void aptitude_draw_from(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst, float light, float alpha)\n{\n    probe_finish(src, dst);\n'),
    ('        SDL_RenderTextureRotated(renderer, aptitude_live, ', '        probe_finish(src, dst);\n        SDL_RenderTextureRotated(renderer, aptitude_live, '),
)}


def rows(path):
    """The width and the lines of an RGBA picture."""
    data, at, packed = path.read_bytes(), 8, b''
    while at < len(data):
        size, kind = struct.unpack('>I4s', data[at:at + 8])
        if kind == b'IHDR':
            width, height, depth, color = struct.unpack('>IIBB', data[at + 8:at + 18])
            assert (depth, color) == (8, 6), path
        packed += data[at + 8:at + 8 + size] if kind == b'IDAT' else b''
        at += size + 12
    raw, line, step = zlib.decompress(packed), width * 4, 4
    last, found = bytearray(line), []
    for y in range(height):
        kind, now = raw[y * (line + 1)], bytearray(raw[y * (line + 1) + 1:(y + 1) * (line + 1)])
        if kind == 1:
            for i in range(step, line):
                now[i] = now[i] + now[i - step] & 255
        elif kind == 2:
            now = bytearray(a + b & 255 for a, b in zip(now, last))
        elif kind == 3:
            for i in range(line):
                now[i] = now[i] + ((now[i - step] if i >= step else 0) + last[i] >> 1) & 255
        elif kind == 4:
            for i in range(line):
                a, b, c = now[i - step] if i >= step else 0, last[i], last[i - step] if i >= step else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                now[i] = now[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c) & 255
        found.append(now)
        last = now
    return found


def table(name):
    """The rows of numbers of a generated table, with the names in front of them."""
    text = (menu.UI / 'modern_aptitude_pieces.inc').read_text(encoding='utf-8').split(f' {name}[] = {{\n')[1].split('\n};')[0]
    return [[value.strip() for value in row.strip(' {},').split(',')] for row in text.splitlines()]


def outlines(pictures):
    """A whole panel in the metal of a side lets through exactly what the panel itself does."""
    base, *sides = pictures
    pieces = (menu.UI / 'modern_world_pieces.inc').read_text(encoding='utf-8')
    for side, sheet in zip(('technology', 'magick'), sides):
        for panel, step, *place in table(f'{side}_still'):
            x, y, w, h, left, top = map(int, place)
            if step != '0':
                continue
            px, py = map(int, pieces.split(f'[{panel}] = {{ ')[1].split(',')[:2])
            for line in range(h):
                own = sheet[y + line][x * 4 + 3:(x + w) * 4:4]
                if own != base[py + top + line][(px + left) * 4 + 3:(px + left + w) * 4:4]:
                    yield f'{side}: {panel} has another outline in line {line}'
                    break


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    sheets = [menu.PICTURES / name for name in ('world-panels.png', PICTURES[0], PICTURES[2])]
    with tempfile.TemporaryDirectory(prefix='arcanum-aptitude-') as temp, ProcessPoolExecutor(3) as unpacking:
        temp, unpacked = Path(temp), unpacking.map(rows, sheets)  # while the probe is built
        probe = menu.build(temp, sdl, 'aptitude_look', HOOKS)
        (temp / 'modern-ui').mkdir()
        for path in menu.PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        menu.long_language(temp / 'modern-ui/language-packs/long')

        def draw(language, screens, points, without='', changes=''):
            environment = {**os.environ, 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off', 'PROBE_APTITUDE': str(points),
                           'PROBE_WITHOUT': f'modern-ui/{without}', 'PROBE_CHANGES': changes}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8')
            if made.returncode:
                raise SystemExit(f'{language}, {points}, without {without}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            found, middle = [], draw(language, screens, 0)
            # What lies on a sheet of its own is drawn under no name, so a picture is no measure here.
            still = [line for line in middle.splitlines() if line[:1] not in 'DR']
            # Half the way and the plain panels do not depend on the language, so one is enough for them.
            english = language == 'English'
            for points in (-100, -50, 50, 100) if english else (-100, 100):
                there = [line for line in draw(language, screens, points).splitlines() if line[:1] not in 'DR']
                different = next((pair for pair in zip(still, there) if pair[0] != pair[1]), None)
                if different or len(still) != len(there):
                    found.append(f'{language}, {screens}, {points}: {different or (len(still), len(there))}')
            same = [(-5, ''), (10, '')] + [(-100, name) for name in PICTURES[:2]] + [(100, name) for name in PICTURES[2:]]
            for points, name in same if english else ():
                plain = draw(language, screens[:1], points, name)
                if not plain or not middle.startswith(plain):
                    found.append(f'{language}, {points} without {name}: not the panels themselves')
            return middle.count('\nW\t') + 1, found

        jobs = [(language, world.SCREENS[i::4]) for language in sys.argv[2:] or ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            changes = pool.submit(draw, 'English', world.SCREENS[:1], 0, changes='1')
            results = list(pool.map(lambda job: run(*job), jobs))
            changes.result()
        faulty = list(outlines(unpacked))
    count = sum(frames for frames, _ in results)
    faulty += [text for _, texts in results for text in texts]
    for text in faulty[:400]:
        print(text)
    assert count > 200
    if faulty:
        raise SystemExit(f'{len(faulty)} faults in {count} frames')
    print(f'PASS: {count} frames keep every control, word and figure at every aptitude')


if __name__ == '__main__':
    main()
