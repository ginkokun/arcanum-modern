#!/usr/bin/env python3
"""Compare the painted spells, skills, schematics, sleep, fate and amounts with the windows they replace.

check.py SDL_INCLUDE_FOLDER. probe.c opens them with the game's own drawing code, once
with the picture of tools/game-fittings and once without it, which is the former look.
What tests/game_windows asks of the inventory holds here too: every control is there, in
the same order and no smaller, no letter is smaller, and all of it stays in its case.
Besides, parts keep apart: no frame touches another, and letters and the controller's
ring stay clear of the brass, at any size of the letters and in a language of long words.
No piece of wood, paper or brass is drawn out more than one and a half times.
The lamps burn in the rows of the points that are spent, and the clock shows the hour of the
row under the pointer, or of the last one while the pointer is between two of them.
An explanation ends in dots only where the former window lost its end as well. And a press
of the direction pad leads where it led before.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from game_windows import check as game  # noqa: E402
from menu_windows import check as menu  # noqa: E402

SHEET = 'game-fittings.png'
# The arrows of a description. An empty schematic now has them too, switched off.
ARROWS = ('540', '541')
# Not in pairs: the lines beside these arrows are longer than those of a card, which the inventory's test counts.
game.CARD_ARROWS = ('540', None, '541', None)
HOOKS = {**game.HOOKS, 'modern_work_windows.inc': (
    ('static void work_piece_tinted(int fitting, SDL_FRect rect, SDL_Color tint)\n{\n',
     'static void work_piece_tinted(int fitting, SDL_FRect rect, SDL_Color tint)\n{\n    probe_fitting(fitting, rect);\n'),
    ('        text = cut;\n', '        probe_dots(rect, rows - most, text);\n        text = cut;\n')),
    'modern_small_windows.inc': (
        ('static void work_lamp(SDL_FRect r, bool lit)\n{\n', 'static void work_lamp(SDL_FRect r, bool lit)\n{\n    probe_lamp(r, lit);\n'),
        ('    fill((SDL_FRect) { x - half, y - arm, 2 * half, 2 * arm }, color);\n',
         '    fill((SDL_FRect) { x - half, y - arm, 2 * half, 2 * arm }, color);\n    probe_sign((SDL_FRect) { x - half, y - half, 2 * half, 2 * half });\n'),
        ('static void draw_sleep_time(SDL_FRect r, int hours)\n{\n', 'static void draw_sleep_time(SDL_FRect r, int hours)\n{\n    probe_hours(hours);\n'))}
# The windows are drawn on these screens too: large letters on a small screen are the hardest.
SCREENS = (*menu.SCREENS, '1280x800:125:125', '1280x800:150:150', '1920x1080:150:150', '1280x1024:100:100')
# How far the brass of a piece reaches in from its edge, and out of it, in units of the canvas.
BRASS = {'P': (4.9, 0), 'A': (3.8, 0), 'SLOT': (3.8, 0), 'STRIP': (3.8, 0), 'TRAY': (4.4, 0), 'WELL': (4.4, 0), 'SLATE': (4.4, 0), 'FIELD': (3.4, 0),
         'TITLE': (4.9, 0), 'SKILL': (10.4, 0), 'SIGN': (0, 2.5), 'PAPER': (0, 0), 'LAMP': (0, 0), 'CLOCK': (23, 0), 'CASE': (11, 0)}
FRAMES_APART, CLEAR = 2, 4
# The ring is 3 units wide, on the edge of its control.
RING = 1.5
# The legs of the steel corners of the case: how long and how thick they are.
LEGS = 38, 15.5
# What of a picture is the sign itself: a triangle in its cell. The picture of a skill has lost its silver frame.
TURN = 22 / 30, 24 / 30
SKILLS, UNFRAMED = [str(action) for action in range(880, 884)], 430 / 539
# Where the direction pad leads in the schematics, whatever the former window did: to the first
# of these that is there. Down leads to the wheels before Accept, and from the first page there
# is no way aside to the disciplines.
WAYS = {('930', 'down'): ('934',), ('937', 'down'): ('924',), ('923', 'down'): ('541', '540', '922', '929'), ('924', 'down'): ('541', '540', '922', '929'),
        ('541', 'down'): ('922',), ('920', 'right'): ('921', '922'), ('921', 'left'): ('920', '921'), ('921', 'right'): ('922',),
        ('922', 'left'): ('921', '920'), ('922', 'right'): ('929',), ('929', 'left'): ('922',)}
# Controls of one kind stand in rows; up and down may reach another column of the same row.
KINDS = (range(1500, 1510), (*range(1400, 1480), *range(1540, 1560)))


def framed(window):
    """The small box of an amount is one piece of the sheet, and the case of that window."""
    for face in [face for face in window.faces if face[1] == 'BOX']:
        window.faces.remove(face)
        if window.name.startswith('amount'):
            window.pictures.append((face[0], '/' + game.BOARD))


def misplaced(old, new):
    """The inventory's test knows the parts of its own windows by a letter. Those of these windows
    have longer names, and a control lies on them as well: here they take one without rules of its own."""
    parts, new.faces = new.faces, [(rect, kind if len(kind) == 1 and kind != '-' else 'G') for rect, kind in new.faces]
    faults = list(game.misplaced(old, new))
    new.faces = parts
    return faults


def grown(rect, by):
    return rect[0] - by, rect[1] - by, rect[2] + 2 * by, rect[3] + 2 * by


def room(rect, frame):
    """How far something is from the brass of a frame, beside it or inside it."""
    place, kind = frame
    inward, outward = BRASS[kind]
    return max(-menu.overlap(rect, grown(place, outward)), -menu.outside(rect, grown(place, -inward)))


def corners(case):
    left, top, wide, high = case
    for long, thick in (LEGS, LEGS[::-1]):
        for x in (left, left + wide - long):
            for y in (top, top + high - thick):
                yield x, y, long, thick


def crowded(window):
    boards = [rect for rect, name in window.pictures if name.endswith(game.BOARD)]
    if not boards:
        return
    left, top = min(rect[0] for rect in boards), min(rect[1] for rect in boards)
    frames = [((left, top, max(rect[0] + rect[2] for rect in boards) - left, max(rect[1] + rect[3] for rect in boards) - top), 'CASE')]
    for rect, kind in window.faces:
        if kind in BRASS and not any(menu.near(rect, other, 1) for other, _ in frames):
            frames.append((rect, kind))
    for i, first in enumerate(frames):
        for second in frames[i + 1:]:
            apart = max(room(grown(place, BRASS[kind][1]), other) for (place, kind), other in ((first, second), (second, first)))
            if apart < FRAMES_APART - .1:
                yield f'{first[1]} {first[0]} and {second[1]} {second[0]} are {apart:.1f} apart'
    for legs in corners(frames[0][0]):
        for rect, what in (*((rect, kind) for rect, kind in frames[1:]), *((rect, f'control {action}') for rect, _, action in window.controls)):
            if -menu.overlap(rect, legs) < FRAMES_APART - .1:
                yield f'{what} {rect} is {-menu.overlap(rect, legs):.1f} from a steel corner'
    for rect, text in window.texts:
        # The number of a quick slot stands in its corner.
        if rect[2] <= 1 or not text.strip() or text.isdigit():
            continue
        for frame in frames:
            if frame[1] != 'PAPER' and room(rect, frame) < CLEAR - .1:
                yield f'"{text}" is {room(rect, frame):.1f} from the brass of {frame[1]}'
    for rect, _, action in window.controls:
        # A button's own brass is what lights up. An arrow is a little lower than its place.
        if any(kind in 'PA' and menu.near(rect, place, 5) for place, kind in frames):
            continue
        for place, kind in frames:
            # The cells of the field reach to its frame: there the ring lies on the frame itself.
            if kind == 'FIELD' and menu.outside(rect, place) <= 0:
                continue
            apart = max(room(rect, (place, kind)), -menu.outside(grown(place, BRASS[kind][1]), rect)) - RING
            if apart < CLEAR - .1:
                yield f'the ring of control {action} is {apart:.1f} from the brass of {kind}'


def strayed(old, new):
    """Presses of the direction pad that lead somewhere else than in the former window."""
    places = {action: rect for rect, _, action in old.controls}
    live, former = ({action for _, on, action in window.controls if on == '1'} for window in (new, old))
    for (action, way), target in old.steps.items():
        reached = new.steps.get((action, way))
        # The text of a description may have to be scrolled in one of the windows only.
        if reached == target or not {action, target} <= live or reached in ARROWS and reached not in former:
            continue
        if reached not in places:
            yield f'{way} from control {action} leads to {reached}, not to {target}'
            continue
        if target == action:
            yield f'{way} from control {action} leads to {reached} and led nowhere'
            continue
        here, there = places[action], places[target]
        side = 0 if way in ('left', 'right') else 1
        beyond = (there[side] + there[side + 2] / 2 - here[side] - here[side + 2] / 2) * (1 if way in ('right', 'down') else -1)
        # Where nothing lies that way, the former window went to whatever was nearest.
        if beyond <= 8 or side == 0 and min(here[1] + here[3], there[1] + there[3]) <= max(here[1], there[1]):
            continue
        if side == 1 and abs(there[1] - places[reached][1]) < 8 and any(int(target) in kind and int(reached) in kind for kind in KINDS):
            continue
        yield f'{way} from control {action} leads to {reached}, not to {target}'


def astray(window):
    """Presses of the direction pad in the schematics that do not lead where WAYS says."""
    live = {action for _, on, action in window.controls if on == '1'}
    for (action, way), targets in WAYS.items() if window.name.startswith('schem') else ():
        target = next((target for target in targets if target in live), None)
        reached = window.steps.get((action, way))
        # Either arrow of the description will do: which is nearer depends on the screen.
        if action in live and target and reached != target and not (target in ARROWS and reached in ARROWS):
            yield f'{way} from control {action} leads to {reached}, not to {target}'


def signs(window):
    """The size of the largest picture on every control."""
    drawn = [(rect, 1, 1) for rect, name in window.pictures if name.startswith('/menu-')]
    drawn += [(rect, *TURN) for rect, kind in window.faces if kind == 'TURN']
    drawn += [(rect, 1, 1) for rect, kind in window.faces if kind == 'MARK']
    for place, _, action in window.controls:
        inside = [(rect[2] * across, rect[3] * along) for rect, across, along in drawn if menu.outside(rect, place) < 1]
        if inside:
            yield action, max(inside)


def shrunk(old, new):
    now = dict(signs(new))
    for action, size in signs(old):
        least = UNFRAMED if action in SKILLS else 1
        # The lamp of a schematic became two wheels. An arrow of a description is one piece with its button.
        if action == '922' or action in ARROWS:
            continue
        if action not in now:
            yield f'has no sign on control {action}'
        elif min(now[action][i] - size[i] * least for i in (0, 1)) < -.3:
            yield f'has a smaller sign on control {action}: {size} became {now[action]}'


def silent(old, new):
    """Explanations that end in dots, though the former window showed more of them."""
    shown = ''.join(''.join(text.split()) for text in (*(text for _, text in new.texts), *new.slip))
    cut = {text for _, _, text in old.cut}
    for _, rows, text in new.dots:
        for _, line in old.texts:
            # The dots themselves take the place of a word.
            if len(line) > 24 and line in text and ''.join(line[:-16 if text in cut else None].split()) not in shown:
                yield f'hides {rows} rows of "{text[:40]}", which showed "{line}"'


def own(output):
    """The windows one by one. Behind an amount the inventory shows, in the look its own sheet gives it."""
    return [[line for line in part.splitlines() if line.startswith('B')] if part.startswith('amount') else part for part in output.split('W\t')[1:]]


every_gone = game.gone


def gone(old, new):
    """A description can be scrolled, and silent() has the explanations that end in dots."""
    rest = game.words([(None, text) for _, _, text in (*new.cut, *new.dots)])
    return [word for word in every_gone(old, new) if word not in rest]


game.gone = gone


def steps(output):
    """The lines that tests/menu_windows does not know: the ways of the direction pad, the
    explanations that end in dots and the slip with their whole text, and the pieces that are
    drawn out."""
    found, rest = [], []
    for line in output.splitlines():
        kind, *values = line.split('\t')
        if kind == 'W':
            found.append(({}, [], [], []))
        if kind == 'R':
            for lines in found[-1][1:]:
                lines.clear()
        if kind == 'M':
            found[-1][0][values[0], values[1]] = values[2]
        elif kind == 'E':
            found[-1][1].append((tuple(map(float, values[:4])), *values[4:]))
        elif kind == 'Z':
            found[-1][2].append(f'draws piece {values[0]} out {values[1]} times')
        elif kind == 'N':
            found[-1][3].append(values[4])
        else:
            rest.append(line)
    return found, '\n'.join(rest)


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    with tempfile.TemporaryDirectory(prefix='arcanum-work-windows-') as temp:
        temp = Path(temp)
        probe = menu.build(temp, sdl, 'work_windows', HOOKS)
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
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8')
            if made.returncode:
                raise SystemExit(f'{language}, without {without or "nothing"}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            former, painted = draw(language, screens, SHEET, game.SLIP), draw(language, screens)
            said = []
            # These windows need the case and the buttons of the others as well.
            for without in (game.BOARD, game.SHEET):
                made = own(draw(language, screens[:1], without, game.SLIP))
                if made != own(former)[:len(made)]:
                    said.append(f'{language}: without {without} the windows are not the former ones')
            (steps_before, former), (steps_after, painted) = steps(former), steps(painted)
            (before, asked), (after, asked_too) = menu.windows(former), menu.windows(painted)
            for window, taken in zip([*before, *after], [*steps_before, *steps_after]):
                window.steps, window.dots, window.stretched, window.slip = taken
                framed(window)
                assert window.steps or not any(on == '1' for _, on, _ in window.controls), window.name
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pictures of the new look without its sheet'] if any('/game-' in name for _, name in old.pictures) else []
                faults += [*misplaced(old, new), *crowded(new), *strayed(old, new), *shrunk(old, new), *silent(old, new), *astray(new), *new.stretched]
                had = {action for _, _, action in old.controls}
                new.controls = [c for c in new.controls if c[2] not in ARROWS or c[2] in had or c[1] == '1']
                faults += game.lost(old, new)
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return len(after), said

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    for text in said[:400]:
        print(text)
    assert count > 900
    if said:
        raise SystemExit(f'{len(said)} faults in {count} windows')
    print(f'PASS: {count} windows keep what the former ones had, clear of the brass')


if __name__ == '__main__':
    main()
