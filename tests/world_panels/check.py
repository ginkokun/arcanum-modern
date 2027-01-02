#!/usr/bin/env python3
"""Compare the painted panels over the world with those they replace.

check.py SDL_INCLUDE_FOLDER. probe.c opens a walk, a crowd, a talk and a fight with the
game's own drawing code, once with the picture of tools/world-panels and once without it,
which is the former look. The new look must not cost the player anything: every control is
there, in the same order and no smaller, and every word and figure, in letters no smaller.
What can be clicked is where it is seen, nothing crosses the edge of what it lies on, and
under the pointer nothing moves. The probe itself looks after what has no words: gauges, signs and
icons, and that no wood, paper or brass is drawn out by more than half. tests/menu_windows has the screen that remembers, the
sizes and the languages; tests/game_windows compares.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from menu_windows import check as menu  # noqa: E402
from game_windows import check as game  # noqa: E402

SHEET, WINDOWS, SLIP = 'world-panels.png', 'game-pieces.png', 'game-slip.png'
HOOKS = {
    'modern_world_panels.inc': (
        ('static void world_part(int piece, SDL_FRect rect, float left, float top, float right, float bottom, SDL_Color tint)\n{\n',
         'static void world_part(int piece, SDL_FRect rect, float left, float top, float right, float bottom, SDL_Color tint)\n{\n'
         '    probe_world(piece, rect, right, bottom - top);\n'),),
    'modern_talk.inc': (
        ('static void talk_piece(int piece, SDL_FRect r)\n{\n', 'static void talk_piece(int piece, SDL_FRect r)\n{\n    probe_talk(piece, r);\n'),),
    'modern_world_fight.inc': (
        ('static void world_length(int piece, SDL_FRect rect, SDL_Color tint)\n{\n',
         'static void world_length(int piece, SDL_FRect rect, SDL_Color tint)\n{\n    probe_length(piece, rect);\n'),),
    'modern_combat_scale.inc': (
        ('    SDL_RenderTexture(renderer, world_sheet, &wood, &middle);\n',
         '    probe_strip(rect, middle.w * scale / wood.w);\n    SDL_RenderTexture(renderer, world_sheet, &wood, &middle);\n'),),
    'modern_bottom_bar.inc': (
        ('static void world_icon(int number, SDL_FRect r)\n{\n',
         'static void world_icon(int number, SDL_FRect r)\n{\n    probe_icon(number, r);\n'),),
    'modern_top_bar.inc': (
        ('    SDL_FRect dst = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);\n',
         '    probe_sky(from + seen / 2, midnight, hour, moon);\n    SDL_FRect dst = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);\n'),),
    'modern_pad_tips.inc': (
        ('    if (draw) button_label(0, tip->text,', '    if (draw) probe_tip(tip->text, tip->signs, tip->count, (SDL_FRect) { start, y - sign / 2, x + width - start, sign }, x);\n'
         '    if (draw) button_label(0, tip->text,'),
        ('static void pad_tips_shade(SDL_FRect r)\n{\n', 'static void pad_tips_shade(SDL_FRect r)\n{\n    probe_shade(r);\n'),),
    'modern_speech.inc': (
        ('static void speech_plate(SDL_FRect r, float tail, int side)\n{\n', 'static void speech_plate(SDL_FRect r, float tail, int side)\n{\n    probe_speech(r, tail, side);\n'),),
    'modern_gamepad_ui.inc': (
        ('static bool pad_world_ready(void)\n{\n', 'static bool pad_world_ready(void)\n{\n    if(probe_near)return true;\n'),
        ('static int64_t pad_front_target(int64_t actor)\n{\n',
         'static int64_t pad_front_target(int64_t actor)\n{\n    if(probe_near)return probe_near;\n'),
        ('static bool pad_target_valid(int64_t actor)\n{\n', 'static bool pad_target_valid(int64_t actor)\n{\n    if(probe_aimed)return true;\n'),
        ('sx, float sy, SDL_Color tint)\n{\n    const int pad = 2;\n',
         'sx, float sy, SDL_Color tint)\n{\n    if(probe_near || probe_aimed)return;\n    const int pad = 2;\n')),
    'modern_slip.inc': (
        ('static void hud_slip(SDL_FRect r)\n{\n', 'static void hud_slip(SDL_FRect r)\n{\n    probe_slip(r);\n'),),
    'modern_combat.inc': (
        ('    SDL_RenderTexture(renderer,texture,&src,&dst);\n}\nstatic bool tactical_portrait_fills;\n',
         '    probe_portrait(texture, src, dst, rect, sign);\n}\nstatic bool tactical_portrait_fills;\n'),),
    'modern_game_windows.inc': (
        ('static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n',
         'static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n    probe_piece(piece, rect);\n'),
        ('static void game_row_light(SDL_FRect r)\n{\n', 'static void game_row_light(SDL_FRect r)\n{\n    probe_light(r);\n'),),
}
# Quick slots and maintained spells lie in recesses of the panels, the figure of fate in its window; the quest is a board.
BAKED = {*map(str, range(300, 320)), *map(str, range(2500, 2505)), '4', '2301'}
SCREENS = (*menu.SCREENS, '1280x800:150:150')
# Every other control answers where it always did. These moved or grew on purpose: x, y, width and height in units.
SCALE = 930 / 1370, 980 / 2080  # a pixel of the top and of the bottom panel
MOVED = {
    'the figure of fate': (lambda action, rect: action == '4' and rect[2] < 35, tuple(v * SCALE[0] for v in (-4, 0, 10, 9))),
    'the key to group': (lambda action, rect: 2600 <= int(action) < 2728, (-1.2, -1, 0, 0)),
    'the key for points': (lambda action, rect: 2800 <= int(action) < 2928, (15.2, -10, 3, 3)),
    'the character in a fight': (lambda action, rect: action == '1105', tuple(v * SCALE[1] for v in (0, -7, 28.5, 15))),
    'the bag in a fight': (lambda action, rect: action == '1104', tuple(v * SCALE[1] for v in (12.5, -7, 13, 15))),
    'the key that turns the order': (lambda action, rect: action in ('1101', '1102'), (-.5, 0, 2.2, 2.3)),
    'the spell in a fight': (lambda action, rect: 2500 <= int(action) < 2505 and rect[3] == 44, (-1 / 3, -1, 1, 2)),
}


def shifted(name, by, action, window):
    """How far this control moved. Up to five fighters have a seat for their whole name, and the
    key of a fight in real time lies on a rail."""
    seats = fighters(window)
    if 1200 <= int(action) < 1328 and seats <= 5:
        return (int(action) - 1200) * 76.2, 0, 76, 0
    if action == '1112' and not seats:
        return 0, -2, 0, 0
    return by


def said(window):
    """Every word and figure that can be read. A sign such as + may have become a picture."""
    seen, words = [], Counter()
    for rect, text in window.texts:
        if rect[2] > 1 and not any(text == other and menu.near(rect, place, 3) for place, other in seen):
            seen.append((rect, text))
            words.update(word for word in text.split() if any(map(str.isalnum, word)) and not word.endswith('...'))
    return words


def quest(window):
    """The texts at the place of the tracked quest."""
    return [(rect, text) for rect, text in window.texts if rect[0] > window.canvas[2] - 335 and 85 < rect[1] < 201]


# The round controls of a fight by turns became keys above the bottom panel: lower, much wider, with more to hit.
KEYS = '1100', '1109', '1112'
# So did the four aims beside the target.
AIMS = '1120', '1121', '1122', '1123'


def fighters(window):
    return sum(1200 <= int(action) < 1328 for _, _, action in window.controls)


def moved(before, after):
    """Controls that do not answer where they did, but for those of the list."""
    for keys in KEYS, AIMS:
        row = [rect for rect, _, action in after.controls if fighters(after) and action in keys]
        for first, second in zip(row, row[1:]):
            if first[1] != second[1] or first[3] != second[3] or second[0] < first[0] + first[2]:
                yield f'the keys of a fight stand in no row: {first} and {second}'
    for (old, _, action), (new, _, other) in zip(before.controls, after.controls):
        if action == other and action in KEYS + AIMS and fighters(before):
            if new[2] * new[3] < old[2] * old[3]:
                yield f'control {action} has less to hit: {new} instead of {old}'
            if new[3] < 29.9:
                yield f'control {action} is too low to hit: {new}'
            continue
        name, shift = next(((name, by) for name, (fits, by) in MOVED.items() if fits(action, old)), ('', (0, 0, 0, 0)))
        shift = shifted(name, shift, action, before)
        if action != other or not menu.near(new, tuple(a + b for a, b in zip(old, shift)), .1):
            yield f'control {action} {name} answers at {new} instead of {old} moved by {shift}'


def crossings(window):
    """Pairs of texts that lie over each other."""
    texts = [(rect, text) for rect, text in window.texts if rect[2] > 1 and text.strip()]
    for i, (rect, text) in enumerate(texts):
        for other, second in texts[i + 1:]:
            if menu.overlap(rect, other) > 2.5 and not (text == second and menu.near(rect, other, 3)):
                yield (text, second), menu.overlap(rect, other)


def misplaced(before, window):
    """What does not stand where it belongs. The brass around a face may be part of the panel."""
    boards = [rect for rect, kind in window.faces if kind == 'B']
    faces = [rect for rect, kind in window.faces if kind == 'P']
    plates = [rect for rect, _, action in window.controls if action == '2730' or 1800 <= int(action) < 1900]
    if not boards or not plates:
        yield 'has no panels'
        return
    grounds = boards + plates
    # The log is as wide as the bottom panel, and on a narrow screen the party has always stood before it.
    log = [rect for rect in boards if rect[2] > 900 and rect[3] > 250]
    if len(log) != window.name.endswith('log'):
        yield f'has {len(log)} logs'
    for i, first in enumerate(grounds):
        if menu.outside(first, window.canvas) > 0:
            yield f'a panel leaves the screen: {first}'
        for second in grounds[i + 1:]:
            if menu.overlap(first, second) > 0 and not (first in log and second in plates and window.canvas[2] < 1190):
                yield f'two panels overlap: {first} and {second}'
    for rect, _, action in window.controls:
        if action not in BAKED and not any(menu.outside(face, rect) < 1 and face[2] > rect[2] * .75 and face[3] > rect[3] * .75 for face in faces):
            yield f'control {action} is not drawn where it is clicked: {rect}'
        if action in BAKED and not any(menu.outside(rect, board) < 1 for board in boards):
            yield f'control {action} lies on no panel: {rect}'
    quotes = [rect for rect, kind in window.faces if kind == 'Q']
    if len(quotes) != ('quote' in window.name):
        yield f'has {len(quotes)} prices of an order'
    for quote in quotes:
        if menu.outside(quote, window.canvas) > 0:
            yield f'the price of an order leaves the screen: {quote}'
        for other in [*boards, *(rect for rect, kind in window.faces if kind == 'N')]:
            if menu.overlap(quote, other) > 0:
                yield f'the price of an order lies under a panel: {quote} and {other}'
        rows = [(rect, text) for rect, text in window.texts if menu.overlap(rect, quote) > 0]
        if not rows:
            yield 'the price of an order is empty'
        for rect, text in rows:
            if menu.outside(rect, (quote[0] + 13, quote[1], quote[2] - 26, quote[3])) > .6:
                yield f'"{text}" leaves the price of an order: {rect} on {quote}'
    hints = [rect for rect, kind in window.faces if kind == 'N']
    if len(hints) != window.name.startswith('hint'):
        yield f'has {len(hints)} hints'
    for hint in hints:
        if menu.outside(hint, window.canvas) > 0:
            yield f'a hint leaves the screen: {hint}'
        for board in boards:
            if menu.near(board, (window.canvas[2] - 335, 85, 320, 116), 1) and any(menu.overlap(hint, rect) > 0 for rect, _ in quest(window) if rect[2] > 1):
                yield f'a hint lies on the words of the tracked quest: {hint}'
            if menu.overlap(hint, board) > 0 and window.faces.index((hint, 'N')) < window.faces.index((board, 'B')):
                yield f'a panel lies over a hint: {board} over {hint}'
        # It stands beside its control, or above or below it and over at least half of one of the two.
        control = next(rect for rect, kind in window.faces if kind == 'C')
        across, down = (min(hint[i] + hint[i + 2], control[i] + control[i + 2]) - max(hint[i], control[i]) for i in (0, 1))
        if not (across > -12 if down > 0 else down > -36 and across >= min(hint[2], control[2]) / 2):
            yield f'a hint stands apart from its control: {hint} and {control}'
        # Nothing else is written there, and its words have some air at the sides.
        words = [(rect, text) for rect, text in window.texts if menu.overlap(rect, hint) > 0]
        if not words:
            yield f'a hint is empty: {hint}'
        for rect, text in words:
            if menu.outside(rect, (hint[0] + 13, hint[1], hint[2] - 26, hint[3])) > .6:
                yield f'"{text}" leaves a hint: {rect} on {hint}'
    # A key on a plate lies on it; any other two controls keep apart.
    for i, (first, _, name) in enumerate(window.controls):
        for second, _, other in window.controls[i + 1:]:
            if first not in plates and second not in plates and name != other and menu.overlap(first, second) > 1:
                was = [rect for rect, _, action in before.controls if action in (name, other)]
                if len(was) < 2 or menu.overlap(was[0], was[1]) <= 1:
                    yield f'controls {name} and {other} overlap by {menu.overlap(first, second):.1f}'
    for rect, text in window.texts:
        if rect[2] <= 1 or not text.strip():
            continue
        middle = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2, 0, 0)
        for ground in grounds:
            # The brass around a plate is wider than the edge of a board.
            if menu.outside(middle, ground) <= 0 and menu.outside(rect, ground) > (-4.5 if ground in plates else -3):
                yield f'"{text}" touches the edge of its panel: {rect} on {ground}'
    known = dict(crossings(before))
    for pair, depth in crossings(window):
        if depth > known.get(pair, 0) + .5:
            yield f'"{pair[0]}" and "{pair[1]}" overlap by {depth:.1f}'


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    with tempfile.TemporaryDirectory(prefix='arcanum-world-panels-') as temp:
        temp = Path(temp)
        probe = menu.build(temp, sdl, 'world_panels', HOOKS)
        (temp / 'modern-ui').mkdir()
        for path in menu.PICTURES.iterdir():
            if path.is_file():
                (temp / 'modern-ui' / path.name).symlink_to(path)
        menu.long_language(temp / 'modern-ui/language-packs/long')

        def draw(language, screens, without):
            environment = {**os.environ, 'ARCANUM_UI_LANGUAGE': 'long' if language == 'long' else 'off', 'PROBE_WITHOUT': f'modern-ui/{without}'}
            environment.pop('PROBE_FRENCH', None)
            if language == 'French':
                environment['PROBE_FRENCH'] = '1'
            made = subprocess.run([str(probe), *screens], cwd=temp, env=environment, capture_output=True, text=True, encoding='utf-8')
            if made.returncode:
                raise SystemExit(f'{language}, without {without}: the probe stopped with {made.returncode}\n{made.stdout[-600:]}\n{made.stderr[-6000:]}')
            return made.stdout

        def run(language, screens):
            former, painted = draw(language, screens, SHEET), draw(language, screens, '')
            faulty = []
            # The panels are of one piece with the windows: both looks change together.
            if draw(language, screens[:1], WINDOWS) not in former:
                faulty.append(f'{language}: without {WINDOWS} the panels are not the former ones')
            (before, asked), (after, asked_too) = menu.windows(former), menu.windows(painted)
            # Without the slip the quest and the hints are the former ones, and say no more than those on it.
            for old, slip, new in zip(before, after, menu.windows(draw(language, screens, SLIP))[0]):
                # In a fight a price or a name may hang there, which has another place without it.
                over = fighters(new) and ('quote' in new.name or 'hint' in new.name)
                if not over and quest(old) != quest(new):
                    faulty.append(f'{language}, {new.screen}: without {SLIP} {new.name} has not the former quest')
                for word in said(new) - said(slip):
                    faulty.append(f'{language}, {new.screen}: {new.name} says "{word}" only without {SLIP}')
            faulty += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pieces of the new look without its picture'] if any(SHEET in name or WINDOWS in name for _, name in old.pictures) else []
                faults += [text for text in game.lost(old, new) if not (fighters(old) and text.startswith(tuple(f'has a smaller control {key}:' for key in KEYS + AIMS)))]
                faults += [*moved(old, new), *misplaced(old, new)]
                faults += [f'does not say "{word}" any more' for word in said(old) - said(new)]
                faulty += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return len(after), faulty

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    faulty = [text for _, texts in results for text in texts]
    for text in faulty[:400]:
        print(text)
    assert count > 200
    if faulty:
        raise SystemExit(f'{len(faulty)} faults in {count} frames')
    print(f'PASS: {count} frames of the panels keep every control, word and figure of the former ones')


if __name__ == '__main__':
    main()
