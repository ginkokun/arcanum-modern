#!/usr/bin/env python3
"""Compare the painted windows of the game with the windows they replace.

check.py SDL_INCLUDE_FOLDER. probe.c opens the inventory, a trade, a chest and the other
exchanges with the game's own drawing code, once with the pictures of
tools/game-windows and once without them, which is the former look. The new look must
not cost the player anything: every control and every place is there, in the same order
and no smaller, no letter, mark or portrait is smaller, and no word is cut or gone that
could be read before. probe.c itself checks the light around magical and cursed things. The window stays in its case, nothing touches the brass, and what can be
clicked is where it is seen. tests/menu_windows has the screen that remembers and the
sizes and languages.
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
from menu_windows import check as menu  # noqa: E402

BOARD, SHEET, SLIP = 'game-board.png', 'game-pieces.png', 'game-slip.png'
# The signs of containers, and the windows that have one: the last container is of an unknown kind.
CONTAINERS, SIGNED = 'game-signs.png', {'chest': True, 'chest-pad': True, 'chest-lesson-pad': False}
# The Steam Deck and a large screen with large letters as well, and a screen of 5:4.
SCREENS = (*menu.SCREENS, '1280x800:150:150', '1920x1080:150:150', '1280x1024:125:125', '1280x1024:100:100')
# The arrows of a card. A card that shows more needs none.
CARD_ARROWS = ('770', '771', '776', '777')
# The field for a part of a name.
SEARCH = 'control 2400'
# The controller is in use in these and in all that end in -pad.
PADS = ('inventory-crowd', 'inventory-size', 'repair')
# A hint, a menu or a question lies over the window in these.
COVERED = ('inventory-drag', 'inventory-menu', 'inventory-menu-pad', 'inventory-menu-worn-pad', 'inventory-lesson', 'inventory-lesson-pad',
           'trade-lesson-pad', 'chest-lesson-pad', 'inventory-slot-pad', 'trade-quantity')
# The last of the controller's tips.
BACK = {text for name in ('Back', 'Retour') for text in (name, menu.longer(name))}
# What a player knows by its size, in both looks. The probe has the letters.
SIGNS = {'M': 'mark of an item', 'V': 'mark for want of gold', 'H': 'portrait', 'O': 'lens', 'I': 'sign of money or ammunition', 'W': 'sign of attack or defence'}


def before(line, call):
    return line, call + line


def within(head, call):
    return head, head + call


HOOKS = {
    'modern_game_windows.inc': (
        within('static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)\n{\n', '    probe_piece(piece, rect);\n'),),
    'modern_item_fit.inc': (
        within('static void draw_item_mark(ItemFitMark mark,float x,float y,float size)\n{\n',
               "    if(mark)probe_face((SDL_FRect){x,y,size,size},'M');\n"),),
    # Every sign of a button is a kind of its own: the two looks do not show the same number of them.
    'modern_pad_icons.inc': (
        within('static void pad_mark_draw(int mark, SDL_FRect rect, SDL_Color tint)\n{\n', "    probe_face(rect, (char)('a' + mark));\n"),),
    # The glass of the lens as well: 88 of the 800 units of this place.
    'modern_sheet.inc': (
        within('static bool sheet_draw_lens(int64_t obj,SDL_FRect board)\n{\n', "    probe_face((SDL_FRect){board.x,board.y,board.w*.11f,board.w*.11f},'O');\n"),),
    'modern_panels.inc': (
        before('    if(number<=0 || !draw_portrait(number,face)){\n', "    probe_face(face,'H');\n"),
        # Its painting has a margin of wood around the ring.
        within('        SDL_FRect round={r.x,r.y+(r.h-size)/2,size,size};\n', "        probe_face((SDL_FRect){round.x+size*.05f,round.y+size*.05f,size*.9f,size*.9f},'O');\n"),
        within('static void inventory_stat_icon(int number,SDL_FRect rect)\n{\n', "    if(number==676 || number==677)probe_face(rect,'W');\n"),
        before('                fill(mark,(SDL_Color){66,24,12,255});outline(mark,GOLD);\n', "                probe_face(mark,'V');\n"),
        before('    if(proto && size>12)draw_art_id(', "    if(proto && size>12)probe_face((SDL_FRect){r.x,r.y,size,r.h},'I');\n")),
    'modern_inventory_window.inc': (
        within('static void game_portrait(int64_t viewer, int64_t obj, SDL_FRect face)\n{\n', "    probe_face(face, 'H');\n"),
        before('    draw_portrait(portrait_get(inv->pc), face);\n', "    probe_face(face, 'H');\n"),
        before('    inventory_item(id, (SDL_FRect) { r.x + edge + (art - wide) / 2, r.y + (r.h - tall) / 2, wide, tall });\n',
               "    probe_face((SDL_FRect) { r.x + edge + (art - wide) / 2, r.y + (r.h - tall) / 2, wide, tall }, 'S');\n"),
        before('\n    if (coin) inventory_item(', "\n    if (coin) probe_face((SDL_FRect) { 0, 0, side, side }, 'I');"),
        before('        if (proto && side > 12) inventory_item(', "        if (proto && side > 12) probe_face((SDL_FRect) { x, y, side, side }, 'I');\n")),
}
# What lies under what: the lights around things, the light under the pointer, the things and the signs on their
# cards. Only this probe asks.
LAYERS = {
    'modern_item_aura.inc': (
        before('    SDL_RenderTexture(renderer, aura->texture, &from, &to);\n', '    probe_lay(framed ? LAID_CARD : LAID_AURA, item, framed ? to : place, color);\n'
               '    probe_aura(from, to, place);\n'),),
    'modern_inventory_window.inc': (
        *HOOKS['modern_inventory_window.inc'],
        before('            draw_art(details->icon, icon, true);\n', '            probe_lay(LAID_SIGN, 0, icon, (SDL_Color) { 0 });\n'),
        within('static ArtDrawResult inventory_item(tig_art_id_t id, SDL_FRect rect)\n{\n', '    probe_lay(LAID_THING, 0, rect, (SDL_Color) { 0 });\n'),
        within('static void inventory_item_light(SDL_FRect r)\n{\n', '    probe_lay(LAID_LIGHT, 0, r, (SDL_Color) { 0 });\n')),
}
# The controller's line names what a button does here instead, and a hint for the mouse is not shown beside it.
RENAMED = ('Confirm', 'Assign quick slot', 'Assign quick slot · LB/RB: scroll · LT/RT: filter', 'Shift + click: transfer stack',
           'Valider', 'Affecter un raccourci', 'Maj + clic : transférer la pile')
# Without the pictures the row of tips is that of every other window, where signs and letters grow without a limit. Here
# the signs had 28 units, and in the longest language this word may fall back to letters of 100 %.
TIP_SIGN, TIP_WORDS = 28, 'Assign'
# These names give way to another one of the same figure: the total weight and the speed.
SHORTER = {'gesamtgewichte', 'sp'}
# How much more of the two corners of the figure a lesson of two lines may cover than it did. Their signs and numbers
# stand higher.
LESSON = {'control 738': .13, 'control 739': .13}
# The player's own field. A part of its last row is nothing beside the whole of it, and is looked at alone.
OWN_FIELD = 'place 368,49,'
# What the figures of a load mean. Letters of 100 % leave room for it, whatever the window.
LOAD = ('Gesamtgewichte', 'Traglastgrad')


def smaller(before, after):
    return after[2] < before[2] - .6 or after[3] < before[3] - .6


def words(texts):
    """The words that can be read, without those of a text that is cut."""
    return {word for _, text in texts if not text.endswith('...') for word in re.findall(r"[^\W_]{2,}", text.lower())}


def under(rect, window):
    """How much of this lies under a lesson."""
    lesson = next((face for face, kind in window.faces if kind == 'N'), (0, 0, 0, 0))
    wide, high = (min(rect[i] + rect[i + 2], lesson[i] + lesson[i + 2]) - max(rect[i], lesson[i]) for i in (0, 1))
    return max(wide, 0) * max(high, 0) / max(rect[2] * rect[3], 1)


def in_sight(window):
    return [(rect, text) for rect, text in window.texts if under(rect, window) < .3]


def gone(before, after):
    """Words that could be read before and cannot any more."""
    new = words(in_sight(after))
    allowed = {word for text in RENAMED for word in words([(None, text), (None, menu.longer(text))])} if '-pad' in after.name or after.name in PADS else set()
    for word in sorted(words(in_sight(before)) - new - allowed - SHORTER):
        # A long word was broken at the end of a line, and is now broken elsewhere or whole.
        if not word.isdigit() and not any(other.startswith(word) or other.endswith(word) for other in new):
            yield word


def named(window):
    """What can be clicked, by its name: controls, and places of the engine."""
    return {**{f'control {action}': rect for rect, _, action in window.controls}, **{f'place {place}': rect for rect, place in window.places}}


def hidden(window):
    """How much of everything that can be clicked lies under a lesson."""
    share = {name: under(rect, window) for name, rect in named(window).items()}
    for name, (x, y, wide, high) in named(window).items():
        if name.startswith(OWN_FIELD):
            share[f'the last row of {name}'] = under((x, y + high - wide / 10, wide, wide / 10), window)
    return share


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
    for word in gone(before, after):
        yield f'does not say "{word}" any more'
    if after.screen.split(':')[1] == '100':
        for name in LOAD:
            told = [sum(name in text for _, text in window.texts) for window in (before, after)]
            if told[1] < told[0]:
                yield f'says "{name}" {told[1]} times instead of {told[0]}'
    covered = hidden(before)
    for name, share in hidden(after).items():
        if share > covered.get(name, 0) + next((more for start, more in LESSON.items() if name.startswith(start)), .04):
            yield f'has {share:.0%} of {name} under the lesson instead of {covered.get(name, 0):.0%}'
    for kind, name in SIGNS.items():
        sizes = [sorted(min(rect[2:]) for rect, found in window.faces if found == kind) for window in (before, after)]
        if len(sizes[0]) != len(sizes[1]):
            yield f'has {len(sizes[1])} of {name} instead of {len(sizes[0])}'
        for old_size, new_size in zip(*sizes):
            if new_size < old_size - .6:
                yield f'has a smaller {name}: {old_size:.1f} became {new_size:.1f}'
    marks = [{kind: min(min(rect[2:]) for rect, found in window.faces if found == kind) for _, kind in window.faces if kind.islower()} for window in (before, after)]
    for kind, size in marks[0].items():
        if marks[1].get(kind, size) < min(size, TIP_SIGN) - .6:
            yield f'has a smaller sign of button {ord(kind) - ord("a")}: {size:.1f} became {marks[1][kind]:.1f}'
    # The same words in letters no smaller than before, unless they were cut there.
    cut = '\n'.join(shortened)
    heights = [{text: max(r[3] for r, t in window.texts if t == text) for _, text in window.texts} for window in (before, after)]
    for text, height in heights[0].items():
        if text.startswith(TIP_WORDS):
            height /= max(1, int(after.screen.split(':')[1]) / 100)
        if heights[1].get(text, height) < height - .6 and text not in cut and not text.endswith('...'):
            yield f'draws "{text}" smaller: {height:.1f} became {heights[1][text]:.1f}'
    known = {text for _, _, text in before.cut}
    for rect, rows, text in after.cut:
        # The arrows of a card stand at its right edge, whatever column the text is in.
        area = (rect[0], rect[1] - 60, rect[2] + 300, rect[3] + 120)
        if text not in known and not any(on == '1' and action in CARD_ARROWS and menu.overlap(control, area) > 0 for control, on, action in after.controls):
            yield f'hides {rows} rows of "{text[:40]}" and has no arrows: {rect}'


# Attack and defence of the hero and of whom they look at: two corners of the doll, or two rows of one counter.
CORNERS = tuple(f'control {action}' for action in (738, 739, 2410, 2411))


def draws(face, kind, rect, sign):
    """Whether this is the drawing of a control. A sign is that only when it fills it up to so much, and a
    tray only when it is about as large, as the field of the search: the others merely hold things."""
    return (menu.outside(face, rect) < 3 and (kind != 'G' or menu.outside(rect, face) < sign)
            or menu.outside(rect, face) < 3 and (kind != 'T' or menu.outside(face, rect) < 12))


def unseen(before, window, misplaced):
    """The rule itself: when a button loses its plate, the test has to say so."""
    plates = [face for face, kind in window.faces if kind == 'P']
    for rect, _, action in [control for control in window.controls if any(menu.near(control[0], face, 2) for face in plates)][-1:]:
        faces, window.faces = window.faces, [(face, kind) for face, kind in window.faces if kind != 'P' or menu.outside(face, rect) >= 3]
        if not any(text.startswith(f'control {action} is not drawn') for text in misplaced(before, window)):
            yield f'could lose the plate of control {action} unseen'
        window.faces = faces


def misplaced(before, window, sign=12):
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
    faces = [(face, kind) for face, kind in window.faces if kind in 'PATRGL']
    shared = [face for face, kind in window.faces if kind in 'CT']
    for name, rect in places.items():
        if menu.outside(rect, case) > 0:
            yield f'{name} leaves the case by {menu.outside(rect, case):.1f}'
        if name.startswith('control') and not any(draws(face, kind, rect, sign) for face, kind in faces) and not (name in CORNERS and any(menu.outside(rect, face) < 3 for face in shared)):
            yield f'{name} is not drawn where it is clicked: {rect}'
    # The buttons of the window wait while a number is asked for.
    for face, kind in window.faces if window.name != 'trade-quantity' else ():
        # The controller's focus is a button around a cell or a row as well.
        rects = [*places.values()]
        if kind == 'P' and not any(menu.near(rect, face, 2) for rect in rects) or kind == 'A' and not any(menu.outside(face, rect) < 1 for rect in rects):
            yield f'shows a button that cannot be clicked: {face}'
    # A thing for sale fills its place in the row, but is stretched beyond its own pixels only as far as in the
    # player's bag beside the list. The first two are painted anew, with twice the pixels, and never get less than
    # their former place, 60 by 77. The second is two cells high, the third four, the fourth three wide and two high.
    # Their middles stand above each other, one to a row.
    goods = [face for face, kind in window.faces if kind == 'S']
    cell = next((rect[2] / 10 for name, rect in places.items() if name.startswith(OWN_FIELD)), None)
    if goods and cell:
        density = int(window.screen.split(':')[0].split('x')[1]) / window.canvas[3]
        middles = [face[0] + face[2] / 2 for face in goods]
        rows = [face[1] + face[3] / 2 for face in goods]
        steps = [low - high for high, low in zip(rows, rows[1:])]
        if max(middles) - min(middles) > .3 or max(steps) - min(steps) > .3:
            yield f'shows things for sale out of their places: {goods}'
        for i, face in enumerate(goods):
            across, along = {1: (1, 2), 2: (1, 4), 3: (3, 2)}.get(i, (1, 1))
            most = max(cell, 64 / density, min(60 / across, 77 / along)) if i < 2 else max(cell, 32 / density)
            if face[2] > min(most * across, 68) + .1 or face[3] > min(most * along, max(77, steps[0] - 20), steps[0] - 4) + .1:
                yield f'shows a thing for sale too large: {face}, a cell is {cell:.1f}'
            if face[2] < min(most * across, 60) - .1 and face[3] < min(most * along, 77) - .1:
                yield f'shows a thing for sale smaller than it may be: {face}, a cell is {cell:.1f}'
    elif window.name.startswith(('trade', 'shop')) and not goods:
        yield 'shows nothing for sale'
    names = list(places)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            depth = menu.overlap(places[first], places[second])
            if depth > 1 and (first not in former or second not in former or menu.overlap(former[first], former[second]) <= 1):
                yield f'{first} and {second} overlap by {depth:.1f}'
    if window.name in COVERED:
        # Only the question how many has the tips over its veil. Those over the window are in nobody's way.
        rect, text = window.texts[-1]
        if window.name != 'trade-quantity' and text in BACK and rect[1] > window.canvas[3] / 2:
            yield 'has its tips over what covers the window'
        return
    texts = [(rect, text) for rect, text in window.texts if rect[2] > 1 and text.strip()]
    # Frames stand apart from each other or in one another, and letters clear of their brass.
    frames = [(face, kind) for face, kind in window.faces if kind in 'TRP']
    for i, (face, kind) in enumerate(frames):
        for other, second in frames[i + 1:]:
            if menu.overlap(face, other) > -1 and min(menu.outside(face, other), menu.outside(other, face)) > 1:
                yield f'has frames that touch: {kind} {face} and {second} {other}'
    for rect, text in texts:
        around = [(face[2] * face[3], face) for face, kind in frames if kind in 'TP' and menu.overlap(rect, face) > min(rect[2:]) / 2]
        if not around:
            continue
        # Large letters fill the one line of the search, as they did before.
        room = 4 if SEARCH in places and menu.near(places[SEARCH], min(around)[1], 2) else 7
        if (min(around)[1], 'T') in frames and menu.outside(rect, min(around)[1]) > -room:
            yield f'"{text}" is {-menu.outside(rect, min(around)[1]):.1f} from the edge of its frame'
    # A card with arrows shows at least three lines.
    controls = {action: rect for rect, _, action in window.controls}
    for up, down in (CARD_ARROWS[:2], CARD_ARROWS[2:]):
        if up in controls and down in controls:
            top, bottom, right = controls[up][1] - 6, controls[down][1] + controls[down][3] + 6, controls[up][0]
            lines = {round((rect[1] + rect[3] / 2) / 12) for rect, _ in texts if right - 400 < rect[0] < right and top < rect[1] + rect[3] / 2 < bottom}
            if len(lines) < 3:
                yield f'has a card with {len(lines)} lines beside its arrows'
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
    # Scaled as a picture, a thin line vanishes between the pixels of the screen.
    for source in (ROOT / 'source/src/ui').glob('*.inc'):
        assert not re.search(r'game_piece\w*\(PIECE_SEAM', source.read_text(encoding='utf-8')), f'{source.name} draws a line without game_seam()'
    with tempfile.TemporaryDirectory(prefix='arcanum-game-windows-') as temp:
        temp = Path(temp)
        probe = menu.build(temp, sdl, 'game_windows', {**HOOKS, **LAYERS})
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
            former, painted = draw(language, screens, SHEET, SLIP), draw(language, screens)
            said = []
            # Half of the pictures is as good as none.
            if draw(language, screens[:1], BOARD, SLIP) not in former:
                said.append(f'{language}: without {BOARD} the windows are not the former ones')
            (before, asked), (after, asked_too) = menu.windows(former), menu.windows(painted)
            for window in after:
                if any(name.endswith(CONTAINERS) for _, name in window.pictures) != SIGNED.get(window.name, False):
                    said.append(f'{language}, {window.screen}: {window.name} has the wrong sign of a container')
            # Without their sheet every container has the sign of the game, which probe.c asks for, and all else stays.
            for window, plain in zip(after, menu.windows(draw(language, screens[:1], CONTAINERS))[0]):
                if plain.pictures != [found for found in window.pictures if not found[1].endswith(CONTAINERS)]:
                    said.append(f'{language}, {window.screen}: {window.name} without {CONTAINERS} changes more than the sign')
            said += [f'{language}: {text}' for text in {**asked, **asked_too}]
            assert [(w.name, w.screen) for w in before] == [(w.name, w.screen) for w in after]
            for old, new in zip(before, after):
                faults = ['has pictures of the new look without its sheet'] if any('/game-' in name for _, name in old.pictures) else []
                faults += [*lost(old, new), *misplaced(old, new), *unseen(old, new, misplaced)]
                said += [f'{language}, {new.screen}: {new.name} {text}' for text in dict.fromkeys(faults)]
            return len(after), said

        jobs = [(language, SCREENS[i::4]) for language in ('English', 'French', 'long') for i in range(4)]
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
