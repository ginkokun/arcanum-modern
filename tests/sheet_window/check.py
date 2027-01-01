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
import re
import subprocess
import sys
import tempfile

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
SHADE = 16 # around a slip, in units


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


def shared(window):
    """A message lies in the field of the description while there is the note of a lesson."""
    return window.name.startswith('lesson-message')


def share(rect, lesson):
    """How much of this lies under the note of a lesson."""
    return max(0, menu.overlap(rect, lesson)) / min(rect[3], lesson[3])


def lost(old, new):
    before, after = controls(old), controls(new)
    scrolls = ('540', '541') if shared(new) else ()
    if [(action, action in scrolls or on) for action, (_, on) in before.items()] != [(action, action in scrolls or on) for action, (_, on) in after.items()]:
        changed = [action for action in {**before, **after} if before.get(action, (0, None))[1] != after.get(action, (0, None))[1]]
        yield f'has other controls: {changed or "in another order"}'
        return
    for action, (rect, _) in before.items():
        if game.smaller(rect, after[action][0]):
            yield f'has a smaller control {action}: {rect[2:]} became {after[action][0][2:]}'
    for word in () if shared(new) else game.gone(old, new):
        yield f'does not say "{word}" any more'
    known = {plain(text) for _, text in old.short}
    for rect, text in new.short:
        if plain(text) not in known:
            yield f'shortens "{text}": {rect}'
    heights = [{}, {}] # the name of a scheme stands in the field as well, in larger letters
    for window, found in zip((old, new), heights):
        for rect, text in window.texts:
            found[plain(text)] = max(rect[3], found.get(plain(text), 0))
    # A letter is measured with the edge of its picture, which is up to a pixel wide. What is left
    # of a word that had no room says nothing: another word may be cut to the same letters.
    for text, height in heights[0].items():
        if not text.endswith('...') and not shared(new) and heights[1].get(text, height) < height * .97 - .6:
            yield f'draws "{text}" smaller: {height:.1f} became {heights[1][text]:.1f}'
    hidden = [place(window, 'hidden')[2] for window in (old, new)]
    if hidden[1] > hidden[0] and not shared(new):
        yield f'hides {hidden[1]:.0f} rows of the description, not {hidden[0]:.0f}'
    lessons = place(old, 'lesson'), place(new, 'lesson')
    if all(lessons):
        for action, (rect, _) in before.items():
            covered = share(rect, lessons[0]), share(after[action][0], lessons[1])
            if covered[1] > covered[0] + .04:
                yield f'has {covered[1]:.0%} of control {action} under the lesson, not {covered[0]:.0%}'


def strayed(old, new):
    """Presses of the direction pad that lead somewhere else than on the former sheet."""
    narrow = new.canvas[2] < 1400 or shared(new)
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
        right, low = max(rect[0] + rect[2] for rect in slips), max(rect[1] + rect[3] for rect in slips)
        hint = x + SHADE, y + SHADE, right - x - 2 * SHADE, low - y - 2 * SHADE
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
    if hint and menu.outside(hint, new.canvas) > .5:
        yield f'has a slip that leaves the screen: {hint}'
    if 'message' in new.name and not hint:
        yield 'shows no message'
    lesson = place(new, 'lesson')
    if hint and lesson and menu.overlap(hint, lesson) > 0:
        yield f'has the message under the lesson: {hint}'
    hovered = place(new, 'hovered')
    if hint and hovered and 'message' not in new.name:
        under = next((action for action, (rect, _) in places.items() if menu.near(rect, hovered, 1)), None)
        for family in FAMILIES if 'skills' not in new.name or under not in FAMILIES[2] else ():
            for action in family if under in family else ():
                if action != under and action in places and menu.overlap(hint, places[action][0]) > 1:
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
        probe = menu.build(temp, sdl, 'sheet_window', HOOKS)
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
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if made.returncode:
                raise SystemExit(f'{language}, without {without or "nothing"}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            former, painted = draw(language, screens, HERO), draw(language, screens)
            said = []
            # The sheet needs the pieces of the other windows as well.
            if draw(language, screens[:1], FITTINGS) not in former:
                said.append(f'{language}: without {FITTINGS} the sheet is not the former one')
            (before, asked), (after, asked_too) = read(former), read(painted)
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pieces of the new look without them'] if any(kind != 'P' for _, kind in old.faces) else []
                faults += [*lost(old, new), *strayed(old, new), *misplaced(new)]
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return len(after), said

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    kinds = {}
    for text in said:
        kinds.setdefault(re.sub(r'"[^"]*"|\([^)]*\)|[\d.]+', '…', text.split(': ', 1)[-1]), []).append(text)
    for texts in kinds.values():
        print('\n'.join([*texts[:6], *([f'... {len(texts) - 6} more'] if len(texts) > 6 else [])]))
    assert count > 1000
    if said:
        raise SystemExit(f'{len(said)} faults in {count} sheets')
    print(f'PASS: {count} character sheets keep what the former ones had')


if __name__ == '__main__':
    main()
