#!/usr/bin/env python3
"""Compare the painted log book with the one it replaces.

check.py SDL_INCLUDE_FOLDER. probe.c opens its chapters with the game's own drawing code, with
the pictures of tools/game-book and without them, which is the former look. What tests/game_windows
and tests/work_windows ask of their windows holds here too. Besides:
Every chapter is read from the first page to the last, and nobody turns more pages than before.
Every entry that begins on a page has its star, and a quest its pin, clear of the letters.
The leaf in the air only follows a single turn of the page, ends with the next one and is gone a quarter of a second later. It
has the former page in front and the new one on its back, at first and at last in their places. The page that it will
cover keeps its former words, and marks become actionable only when the leaf settles.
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
from work_windows import check as work  # noqa: E402

game, menu = work.game, work.menu
BOOK = 'game-book.png'
HOOKS = {**work.HOOKS, 'modern_book_window.inc': (
    ('    const float side = 22;\n', "    probe_face(r, 'G');\n    const float side = 22;\n"),
    ('    SDL_SetRenderScale(renderer, x * narrow,', '    probe_leaf(leaf);\n    SDL_SetRenderScale(renderer, x * narrow,'),
    ('    written_cover(r, page % 2);\n', '    written_cover(r, page % 2);\n    probe_sheet();\n'),
    ('    if (hint) hud_control_hint', '    if (hint) probe_hint(), hud_control_hint')),
    'modern_gamepad_ui.inc': (
        *work.HOOKS.get('modern_gamepad_ui.inc', ()),
        ('            if (draw) pad_glyph((SDL_FRect) { x, r.y + (r.h - sign) / 2, sign, sign }, glyphs[i]);',
         '            if (draw) probe_book_tip(glyphs[i]), pad_glyph((SDL_FRect) { x, r.y + (r.h - sign) / 2, sign, sign }, glyphs[i]);')),
    'modern_ui.c': (
        ('        text_draw(l->heading?0:1,l->text,x,y,c);\n', '        text_draw(l->heading?0:1,l->text,x,y,c);\n        probe_row(start+row,x,y);\n'),)}
CROSS, CLOSE, TURNS, FILTERS = '200', '206', ('204', '205'), ('210', '211', '212', '213', '214', '2300')
# What stands side by side: left and right go along each of these.
LINES = ('201', CROSS), FILTERS, ('202', '203', *TURNS, CLOSE)
CHAPTERS = [str(action) for action in range(100, 108)]
# Lacquer without a drawing under the search may be as wide as it likes.
SEARCH = 'game-pieces 13 '
# A filter is wider than high: it became a third higher and a little narrower. The search shares its
# line with the cross and is higher as well.
NARROWER = {**dict.fromkeys(FILTERS, .85), '201': .9}


def mark(action):
    return 2000 <= int(action) < 2128


def alike(old, new):
    """What differs on purpose: the key that closes under the book, beside the former cross, and the
    marks, of which there are as many as entries on these pages. probe.c counts them."""
    if [action for *_, action in new.controls].count(CLOSE) != 1:
        yield 'has no key that closes under the book'
    sizes = [[min(rect[2:]) for rect, _, action in window.controls if mark(action)] for window in (old, new)]
    if all(sizes) and min(sizes[1]) < min(sizes[0]) - .01:
        yield f'has smaller marks: {min(sizes[0])} became {min(sizes[1])}'
    for window in (old, new):
        window.controls = sorted((c for c in window.controls if c[2] != CLOSE and not mark(c[2])), key=lambda c: int(c[2]))
    now = {action: (rect, on) for rect, on, action in new.controls}
    if new.read[0] < old.read[0] or work.lesson(new):
        old.controls = [(rect, now[action][1] if action in TURNS and action in now else on, action) for rect, on, action in old.controls]
    for i, (rect, on, action) in enumerate(old.controls):
        if action in NARROWER and action in now:
            least = rect[2] * NARROWER[action], rect[3]
            if game.smaller((0, 0, *least), now[action][0]):
                yield f'has a much smaller control {action}: {rect[2:]} became {now[action][0][2:]}'
            old.controls[i] = ((*rect[:2], *(min(a, b) for a, b in zip(rect[2:], now[action][0][2:]))), on, action)


def strayed(window):
    """The direction pad goes along every line, up and down the chapters, where it formerly stopped
    at the marks of the entries beside them, and to every control, every mark too."""
    live = {action for _, on, action in window.controls if on == '1'}
    for line in LINES:
        line = [action for action in line if action in live]
        for first, second in zip(line, line[1:]):
            for here, way, there in ((first, 'right', second), (second, 'left', first)):
                if window.steps[here, way] != there:
                    yield f'{way} from control {here} leads to {window.steps[here, way]}, not to {there}'
    for first, second in zip(CHAPTERS, CHAPTERS[1:]):
        for here, way, there in ((first, 'down', second), (second, 'up', first)):
            if window.steps[here, way] != there:
                yield f'{way} from control {here} leads to {window.steps[here, way]}, not to {there}'
    # Down from the last chapter to larger letters, as before, and back; from the filters up to the entries
    # and down to the keys for the pages.
    larger = '203' if '203' in live else '202'
    if window.steps['107', 'down'] != larger:
        yield f'down from the last chapter leads to {window.steps["107", "down"]}, not to {larger}'
    for here in {'202', '203'} & live:
        if window.steps[here, 'up'] != '107':
            yield f'up from control {here} leads to {window.steps[here, "up"]}, not to the last chapter'
    for here in {*FILTERS} & live:
        if window.steps[here, 'up'] in CHAPTERS:
            yield f'up from control {here} leads to chapter {window.steps[here, "up"]}'
        if window.steps[here, 'down'] not in (*TURNS, CLOSE):
            yield f'down from control {here} leads to {window.steps[here, "down"]}, not to the keys for the pages'
    for start in ('100', CLOSE):
        reached, todo = {start}, [start]
        while todo:
            here = todo.pop()
            for way in ('left', 'right', 'up', 'down'):
                if (there := window.steps[here, way]) not in reached:
                    reached.add(there)
                    todo.append(there)
        if live - reached:
            yield f'has controls that the direction pad never reaches from {start}: {sorted(live - reached, key=int)}'


def crowded(window, language):
    """Two lines of the letters that a player made larger fill a key up to the slope of its brass, as
    they filled the former ones. At 100 % only the invented long names, as of the
    filters, take two lines; they come a little nearer than the names of the published languages."""
    least = -1.5 if window.screen.split(':')[1:] != ['100', '100'] else 1.5 if language == 'long' else 3
    for text in work.crowded(window):
        near = re.search(r'" is (-?[\d.]+) from the brass of P', text)
        if not near or float(near[1]) < least:
            yield text


def main():
    sdl = Path(sys.argv[1]).resolve()
    assert (sdl / 'SDL3/SDL.h').is_file(), f'{sdl} has no SDL headers'
    with tempfile.TemporaryDirectory(prefix='arcanum-book-window-') as temp:
        temp = Path(temp)
        probe = menu.build(temp, sdl, 'book_window', HOOKS)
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
            former, painted = draw(language, screens, BOOK), draw(language, screens)
            said = []
            # The book needs the case, the buttons, the plates and the paper of the others as well.
            for without in (game.BOARD, game.SHEET, work.SHEET, work.PAPERS):
                if draw(language, screens[:1], without) not in former:
                    said.append(f'{language}: without {without} the log book is not the former one')
            (steps_before, former), (steps_after, painted) = work.steps(former), work.steps(painted)
            (before, asked), (after, asked_too) = menu.windows(former), menu.windows(painted)
            for window, taken in zip([*before, *after], [*steps_before, *steps_after]):
                window.steps, window.dots, window.stretched, window.slip, window.read, window.slips = taken
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            count = 0
            for old, new in zip(before, after):
                if new.name == 'log-check':
                    continue
                count += 1
                assert old.steps and new.steps, new.name
                faults = ['has pictures of the new look without its sheet'] if any('/game-' in name for _, name in old.pictures) else []
                faults += [*work.misplaced(old, new), *game.unseen(old, new, work.misplaced), *crowded(new, language), *strayed(new), *alike(old, new), *(text for text in new.stretched if SEARCH not in text)]
                # The former book was a picture of the game, and short names of chapters stand in the entries too.
                old.read[3] = new.read[3] = 0
                faults += [*(text for text in work.unread(old, new) if text != 'repeats a row'), *game.lost(old, new)]
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return count, said

        jobs = [(language, screens[i::4]) for language, screens in (('English', work.SCREENS), ('long', work.SCREENS), ('French', work.SCREENS[:4])) for i in range(4)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda job: run(*job), jobs))
    count = sum(found for found, _ in results)
    said = [text for _, texts in results for text in texts]
    for text in said[:400]:
        print(text)
    assert count > 400
    if said:
        raise SystemExit(f'{len(said)} faults in {count} windows')
    print(f'PASS: {count} windows of the log book keep what the former ones had, clear of the brass')


if __name__ == '__main__':
    main()
