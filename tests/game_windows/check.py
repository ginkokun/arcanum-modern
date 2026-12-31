#!/usr/bin/env python3
"""Compare the painted windows of the game with the windows they replace.

check.py SDL_INCLUDE_FOLDER. probe.c opens the inventory, a trade, a chest and the other
exchanges with the game's own drawing code, once with the pictures of
tools/game-windows and once without them, which is the former look. The new look must
not cost the player anything: every control and every place is there, in the same order
and no smaller, and nothing is cut that could be read before. It stays in its case, and
what can be clicked is where it is seen. tests/menu_windows has the screen that
remembers and the sizes and languages.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from menu_windows import check as menu  # noqa: E402

BOARD, SHEET = 'game-board.png', 'game-pieces.png'
# The arrows of a card. A card that shows more needs none.
CARD_ARROWS = ('770', '771', '776', '777')
# A hint, a menu or a question lies over the window in these.
COVERED = ('inventory-drag', 'inventory-menu', 'inventory-menu-pad', 'trade-quantity')
HOOKS = {'modern_game_windows.inc': (
    ('static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n',
     'static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n    probe_piece(piece, rect);\n'),)}


def smaller(before, after):
    return after[2] < before[2] - .6 or after[3] < before[3] - .6


def named(window):
    """What can be clicked, by its name: controls, and places of the engine."""
    return {**{f'control {action}': rect for rect, _, action in window.controls}, **{f'place {place}': rect for rect, place in window.places}}


def lost(before, after):
    """What the player had and does not have any more."""
    was, now = ([(action, on) for _, on, action in window.controls if action not in CARD_ARROWS] for window in (before, after))
    if was != now:
        yield f'has other controls: {was} became {now}'
    old, new = named(before), named(after)
    for name in new.keys() - old.keys():
        yield f'has a new {name}'
    for name, rect in old.items():
        if name not in new:
            if name.split()[1] not in CARD_ARROWS:
                yield f'lacks {name}'
        elif smaller(rect, new[name]):
            yield f'has a smaller {name}: {rect[2:]} became {new[name][2:]}'
    shortened = {text for _, text in before.short}
    for rect, label in after.short:
        if label not in shortened:
            yield f'shortens "{label}": {rect}'
    # The same words in letters no smaller than before, unless they were cut there.
    cut = '\n'.join(shortened)
    now_short = {text for _, text in after.short}
    heights = [{text: max(r[3] for r, t in window.texts if t == text) for _, text in window.texts} for window in (before, after)]
    for text, height in heights[0].items():
        # A name may give way to the price beside it, which was cut and is whole now.
        rows = [rect for rect, t in before.texts if t == text]
        gave_way = any(label not in now_short and min(r[1] + r[3], c[1] + c[3]) > max(r[1], c[1]) and -20 < c[0] - r[0] - r[2] < 200
                       for r in rows for c, label in before.short)
        if heights[1].get(text, height) < height - .6 and text not in cut and not text.endswith('...') and not gave_way:
            yield f'draws "{text}" smaller: {height:.1f} became {heights[1][text]:.1f}'
    known = {text for _, _, text in before.cut}
    for rect, rows, text in after.cut:
        # The arrows of a card stand at its right edge, whatever column the text is in.
        area = (rect[0], rect[1] - 60, rect[2] + 300, rect[3] + 120)
        if text not in known and not any(on == '1' and action in CARD_ARROWS and menu.overlap(control, area) > 0 for control, on, action in after.controls):
            yield f'hides {rows} rows of "{text[:40]}" and has no arrows: {rect}'


def misplaced(before, window):
    """What does not stand where it belongs."""
    boards = [rect for rect, name in window.pictures if name.endswith(BOARD)]
    if not boards:
        yield 'has no case'
        return
    left, top = min(rect[0] for rect in boards), min(rect[1] for rect in boards)
    case = (left, top, max(rect[0] + rect[2] for rect in boards) - left, max(rect[1] + rect[3] for rect in boards) - top)
    if menu.outside(case, window.canvas) > 0:
        yield f'does not fit on the screen: {case}'
    places, former = named(window), named(before)
    faces = [face for face, _ in window.faces]
    for name, rect in places.items():
        if menu.outside(rect, case) > 0:
            yield f'{name} leaves the case by {menu.outside(rect, case):.1f}'
        if name.startswith('control') and not any(menu.outside(rect, face) < 3 or menu.outside(face, rect) < 3 for face in faces):
            yield f'{name} is not drawn where it is clicked: {rect}'
    # The buttons of the window wait while a number is asked for.
    for face, kind in window.faces if window.name != 'trade-quantity' else ():
        # The controller's focus is a button around a cell or a row as well.
        rects = [*places.values()]
        if kind == 'P' and not any(menu.near(rect, face, 2) for rect in rects) or kind == 'A' and not any(menu.outside(face, rect) < 1 for rect in rects):
            yield f'shows a button that cannot be clicked: {face}'
    names = list(places)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            depth = menu.overlap(places[first], places[second])
            if depth > 1 and (first not in former or second not in former or menu.overlap(former[first], former[second]) <= 1):
                yield f'{first} and {second} overlap by {depth:.1f}'
    if window.name in COVERED:
        return
    texts = [(rect, text) for rect, text in window.texts if rect[2] > 1 and text.strip()]
    for i, (rect, text) in enumerate(texts):
        if menu.outside(rect, window.canvas) > 0:
            yield f'"{text}" leaves the screen'
        for name, place in places.items():
            if menu.overlap(rect, place) > 1.5 and menu.outside(rect, place) > 2:
                yield f'"{text}" crosses {name} by {menu.overlap(rect, place):.1f}'
        for other, second in texts[i + 1:]:
            if menu.overlap(rect, other) > 2.5 and not (text == second and menu.near(rect, other, 3)):
                yield f'"{text}" and "{second}" overlap by {menu.overlap(rect, other):.1f}'


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    with tempfile.TemporaryDirectory(prefix='arcanum-game-windows-') as temp:
        temp = Path(temp)
        probe = menu.build(temp, sdl, 'game_windows', HOOKS)
        (temp / 'modern-ui').mkdir()
        for path in menu.PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        menu.long_language(temp / 'modern-ui/language-packs/long')

        def draw(language, screens, without):
            environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off',
                           'PROBE_WITHOUT': f'modern-ui/{without}'}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8')
            if made.returncode:
                raise SystemExit(f'{language}, without {without}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            former, painted = draw(language, screens, SHEET), draw(language, screens, '')
            said = []
            # Half of the pictures is as good as none.
            if draw(language, screens[:1], BOARD) not in former:
                said.append(f'{language}: without {BOARD} the windows are not the former ones')
            (before, asked), (after, asked_too) = menu.windows(former), menu.windows(painted)
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pictures of the new look without its sheet'] if any('/game-' in name for _, name in old.pictures) else []
                faults += [*lost(old, new), *misplaced(old, new)]
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return len(after), said

        jobs = [(language, menu.SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    for text in said[:400]:
        print(text)
    assert count > 500
    if said:
        raise SystemExit(f'{len(said)} faults in {count} windows')
    print(f'PASS: {count} windows of the game keep every control, place and text of the former ones')


if __name__ == '__main__':
    main()
