#!/usr/bin/env python3
"""Compare the painted character sheet with the one it replaces.

check.py SDL_INCLUDE_FOLDER. probe.c opens the sheet of the hero, of a companion and of a
new hero with the game's own drawing code, once with the pieces of tools/game-hero and once
without them, which is the former look. Nothing may be lost: every control is there, in the
same order, no smaller and drawn where it is clicked, no letter is smaller, no word is cut
or gone, and the direction pad leads from each control to the same one as before. The sheet
stays on the screen, its words stay on their plates and off one another, a hint does not
cover what stands beside the part it explains, and the note of a lesson covers no more than
it did. No piece is drawn out of its shape.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from game_windows import check as game  # noqa: E402
from menu_windows import check as menu  # noqa: E402

HERO, FITTINGS, SLIP = 'game-hero.png', 'game-fittings.png', 'game-slip.png'
SCREENS = (*menu.SCREENS, '1280x800:125:125', '1280x800:150:150', '1920x1080:150:150', '1280x1024:100:100')
# The modern_panels.inc that includes the window has to lie beside it, or the one without the hook is read.
HOOKS = {'modern_panels.inc': (), 'modern_sheet_window.inc': (
    game.within('static void sheet_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n', '    probe_hero(piece, rect);\n'),)}
# A hint stands clear of all controls of the row it belongs to.
FAMILIES = [{str(action) for action in kind} for kind in (range(651, 655), range(684, 688), range(660, 676))]
# These are round and have a piece of their own. Of the others one sees the row, the plate or the button.
ROUND = {str(action) for action in (*range(600, 608), *range(620, 642), *range(651, 655), *range(684, 688))}
# What stands under the sheet. On a narrow screen it was lower beside the controls of the sheet than it is now.
FOOT = {'500', '501', '540', '541', '720'}
CLEAR = 4


def plain(text):
    return ' '.join(text.split())


def controls(window):
    """Every control with all its parts: an attribute had one for its name and one for its number."""
    found = {}
    for (x, y, wide, high), on, action in window.controls:
        if action in found:
            (left, top, across, along), _ = found[action]
            right, low = max(x + wide, left + across), max(y + high, top + along)
            x, y = min(x, left), min(y, top)
            wide, high = right - x, low - y
        found[action] = (x, y, wide, high), on
    return found


def place(window, name):
    return next((rect for rect, kind in window.places if kind == name), None)


def share(rect, lesson):
    """How much of this lies under the note of a lesson."""
    return max(0, menu.overlap(rect, lesson)) / min(rect[3], lesson[3])


def lost(old, new):
    before, after = controls(old), controls(new)
    if [(action, on) for action, (_, on) in before.items()] != [(action, on) for action, (_, on) in after.items()]:
        yield f'has other controls: {before} became {after}'
        return
    for action, (rect, _) in before.items():
        if game.smaller(rect, after[action][0]):
            yield f'has a smaller control {action}: {rect[2:]} became {after[action][0][2:]}'
    for word in game.gone(old, new):
        yield f'does not say "{word}" any more'
    known = {plain(text) for _, text in old.short}
    for rect, text in new.short:
        if plain(text) not in known:
            yield f'shortens "{text}": {rect}'
    heights = [{}, {}]
    for window, found in zip((old, new), heights):
        for rect, text in window.texts:
            found[plain(text)] = max(rect[3], found.get(plain(text), 0))
    for text, height in heights[0].items():
        if heights[1].get(text, height) < height - .6:
            yield f'draws "{text}" smaller: {height:.1f} became {heights[1][text]:.1f}'
    # Of a description one reads as many rows at once.
    hidden = [{text: min(rows for _, rows, other in window.cut if other == text) for *_, text in window.cut} for window in (old, new)]
    for text, rows in hidden[1].items():
        if int(rows) > int(hidden[0].get(text, 0)):
            yield f'hides {rows} rows of "{text[:40]}", not {hidden[0].get(text, 0)}'
    lessons = place(old, 'lesson'), place(new, 'lesson')
    if all(lessons):
        for action, (rect, _) in before.items():
            covered = share(rect, lessons[0]), share(after[action][0], lessons[1])
            if covered[1] > covered[0] + .04:
                yield f'has {covered[1]:.0%} of control {action} under the lesson, not {covered[0]:.0%}'


def strayed(old, new):
    """Presses of the direction pad that lead somewhere else than on the former sheet."""
    narrow = new.canvas[2] < 1400
    for (action, way), target in old.steps.items():
        reached = new.steps.get((action, way))
        if reached == target or narrow and FOOT & {action, target, reached}:
            continue
        # The first row of skills lies under the middle of these two.
        if {target, reached} == {'685', '686'}:
            continue
        yield f'{way} from control {action} leads to {reached}, not to {target}'


def misplaced(new):
    boards = [rect for rect, name in new.pictures if name.endswith(game.BOARD)]
    if not boards:
        yield 'has no case'
        return
    left, top = min(rect[0] for rect in boards), min(rect[1] for rect in boards)
    case = left, top, max(rect[0] + rect[2] for rect in boards) - left, max(rect[1] + rect[3] for rect in boards) - top
    if menu.outside(case, new.canvas) > 0:
        yield f'does not fit on the screen: {case}'
    keys = [rect for rect, kind in new.faces if kind == 'KEY']
    places = controls(new)
    for action, (rect, _) in places.items():
        if menu.outside(rect, case) > 0:
            yield f'control {action} leaves the case by {menu.outside(rect, case):.1f}'
        if (action in ROUND or 'tech' in new.name and action in FAMILIES[2]) and not any(
                abs(key[i] + key[i + 2] / 2 - rect[i] - rect[i + 2] / 2) < 2 for key in keys for i in (0,) if abs(key[1] + key[3] / 2 - rect[1] - rect[3] / 2) < 2):
            yield f'control {action} is not drawn where it is clicked: {rect}'
    for rect, kind in new.faces:
        if kind.startswith('STRETCHED'):
            yield f'draws a piece out of its shape: {kind}'
        elif menu.outside(rect, case) > 0:
            yield f'{kind} {rect} leaves the case'
    texts = sorted(((rect, text) for rect, text in new.texts if rect[2] > 1 and text.strip()), key=lambda it: it[0][1])
    plates = [(rect, kind) for rect, kind in new.faces if kind in ('WORDS', 'NAMES', 'TABLE', 'PANEL', 'PLATE', 'OVAL', 'WORKS')]
    slips = [rect for rect, name in new.pictures if name.endswith(SLIP)]
    hint = None
    if slips:
        x, y = min(rect[0] for rect in slips), min(rect[1] for rect in slips)
        hint = x, y, max(rect[0] + rect[2] for rect in slips) - x, max(rect[1] + rect[3] for rect in slips) - y
    for i, (rect, text) in enumerate(texts):
        if menu.outside(rect, new.canvas) > 0:
            yield f'"{text}" leaves the screen'
        if hint and menu.overlap(rect, hint) > 0:
            continue
        for plate, kind in plates:
            if menu.overlap(rect, plate) > rect[3] / 2 and menu.outside(rect, plate) > -CLEAR:
                yield f'"{text}" is {-menu.outside(rect, plate):.1f} from the edge of {kind}'
        for other, second in texts[i + 1:]:
            if other[1] > rect[1] + rect[3]:
                break
            if menu.overlap(rect, other) > 2.5 and not (hint and menu.overlap(other, hint) > 0) and not (text == second and menu.near(rect, other, 3)):
                yield f'"{text}" and "{second}" overlap by {menu.overlap(rect, other):.1f}'
    hovered = place(new, 'hovered')
    if hint and hovered:
        if menu.outside(hint, new.canvas) > 0:
            yield f'has a hint that leaves the screen: {hint}'
        under = next((action for action, (rect, _) in places.items() if menu.near(rect, hovered, 1)), None)
        for family in FAMILIES if 'skills' not in new.name or under not in FAMILIES[2] else ():
            for action in family if under in family else ():
                if action in places and menu.overlap(hint, places[action][0]) > 0:
                    yield f'has the hint of control {under} over control {action}'
        if under is None and menu.overlap(hint, hovered) > 0:
            yield 'has the hint of the dial over the dial'


def read(output):
    """The windows, and the ways of the direction pad that tests/menu_windows does not know."""
    steps, rest = [], []
    for line in output.splitlines():
        kind, *values = line.split('\t')
        if kind == 'W':
            steps.append({})
        if kind == 'M':
            steps[-1][values[0], values[1]] = values[2]
        else:
            rest.append(line)
    found, asked = menu.windows('\n'.join(rest))
    for window, ways in zip(found, steps):
        window.steps = ways
        assert ways or not window.name.endswith('-pad'), window.name
    return found, asked


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    with tempfile.TemporaryDirectory(prefix='arcanum-sheet-window-') as temp:
        temp = Path(temp)
        began = time.monotonic()
        probe = menu.build(temp, sdl, 'sheet_window', HOOKS)
        print(f'built in {time.monotonic() - began:.1f} s', flush=True)
        (temp / 'modern-ui').mkdir()
        for path in menu.PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        menu.long_language(temp / 'modern-ui/language-packs/long')

        def draw(language, screens, *without):
            environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off',
                           'PROBE_WITHOUT': ' '.join(f'modern-ui/{name}' for name in without)}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            began = time.monotonic()
            with subprocess.Popen([str(probe), *screens], cwd=temp, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as running:
                threading.Timer(50, running.kill).start()
                said = running.stdout.read(40_000_000)
                running.kill()
            said = said.decode('utf-8', 'replace')
            windows = [line for line in said.splitlines() if line.startswith('W')]
            print(f'{language} {screens} without {without}: {time.monotonic() - began:.1f} s, {len(said)} letters, {len(windows)} windows, last {windows[-1:]}', flush=True)
            if len(said) > 30_000_000 or running.returncode:
                lines = said.splitlines()
                print('\n'.join(lines[-12:]), flush=True)
                os._exit(3)
            made = subprocess.CompletedProcess([], 0, said, '')
            if made.returncode:
                raise SystemExit(f'{language}, without {without or "nothing"}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            former, painted = draw(language, screens, HERO), draw(language, screens)
            said = []
            # The sheet needs the pieces of the other windows as well.
            if draw(language, screens[:1], FITTINGS) not in former:
                said.append(f'{language}: without {FITTINGS} the sheet is not the former one')
            began = time.monotonic()
            (before, asked), (after, asked_too) = read(former), read(painted)
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pieces of the new look without them'] if any(kind != 'P' for _, kind in old.faces) else []
                faults += [*lost(old, new), *strayed(old, new), *misplaced(new)]
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            print(f'{language} {screens} compared in {time.monotonic() - began:.1f} s', flush=True)
            return len(after), said

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    for text in said[:400]:
        print(text)
    assert count > 1000
    if said:
        raise SystemExit(f'{len(said)} faults in {count} sheets')
    print(f'PASS: {count} character sheets keep what the former ones had')


if __name__ == '__main__':
    main()
