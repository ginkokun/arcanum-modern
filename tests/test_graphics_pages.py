"""The Graphics tab has two pages: display, movement and reading first, replacement files second.

Compiles the production page functions against a recorder at every text size.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text(encoding='utf-8')


def function(name):
    found = re.findall(r'^static (?:void|float|bool) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
    assert len(found) == 1, name
    return found[0]


actions = re.search(r'^enum\s*\{\s*OPTIONS_GAME_HELP_FOOTER\b[^{}]*\};', source, re.M).group()
menu = function('draw_menu')
assert 'else if (graphics_page && !pending) {\n        draw_graphics_files_page(ox, y, ow);' in menu
assert 'draw_graphics_pages(ox, y + h - 72, ow);' in menu
# The first page no longer holds the rows of the second one.
assert ',446,' not in menu and ' 425,' not in menu
# The first page's sections move up over them, and the footer stays in place.
files_page = function('draw_graphics_files_page')
assert '"Manage files\u2026"' in files_page and '"Improved graphics"' in files_page
assert 'manage_hd_files();' in source.split('case 446:', 1)[1].split('break;', 1)[0]
assert 'h = options ? 830 : 660;' in menu
assert sum(int(sign + value) for sign, value in re.findall(r'^        y ([+-])= (\d+);$', menu, re.M)) == 0
assert re.search(r'if \(graphics_page == 0\) \{\s*option_button\([^;]*, 414,', menu)
# The page arrows come before the Key bindings tab, which uses the same numbers.
tick = source[source.index('void modern_ui_menu_tick(void)\n{'):]
tick = tick[:tick.index('\n}\n')]
assert tick.index('graphics_page_action(action)) return;') < tick.index('key_options_action(action))return;')
opened = tick[tick.index('if (type != menu_previous_type)'):tick.index('menu_previous_type=type;')]
assert 'graphics_page = 0;' in opened and 'graphics_page_focus_pending = false;' in opened
assert 'graphics_page = 0;' in tick[tick.index('case 407:'):tick.index('case 408:')]
for action in ('425', '446'):
    assert f'case {action}:' in tick
pad = (root / 'source/src/ui/modern_gamepad_ui.inc').read_text(encoding='utf-8')
assert 'int page = step > 0 ? GRAPHICS_NEXT_PAGE_ACTION : GRAPHICS_PREVIOUS_PAGE_ACTION;' in pad
assert pad.index('if (graphics_page_focus_pending && pad_graphics()') < pad.index('    graphics_page_focus_pending = false;')

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { unsigned char r, g, b, a; } SDL_Color;
static const SDL_Color GOLD = {210, 178, 105, 255}, MUTED = {163, 145, 111, 255};
static struct { unsigned deadline; char status[8]; } modern_graphics = { 0, "old" };
static int options_tab = -1, graphics_page, pressed_action, count, actions[8];
static bool graphics_page_focus_pending, click_captured, key_gamepad, french, enabled[8], media = true;
static int button_count, scale;
static SDL_FRect rects[8];
static float ruled;
static const char* shown;
static float text_size(void) { return 20 * scale / 100.f; }
static float text_line_height(void) { return text_size() + 5; }
static const char* tr(const char* fr, const char* en) { return french ? fr : en; }
static bool modern_media_enabled(void) { return media; }
static void rule(float x, float y, float w, SDL_Color c) { (void)x; (void)w; (void)c; assert(y > ruled); ruled = y; }
static void option_section(float x, float y, float w, const char* title) { (void)x; (void)w; (void)title; ruled = y + 31; }
static bool button_label(int font, const char* text, SDL_FRect r, bool center, SDL_Color color)
{ (void)font; (void)center; (void)color; assert(r.w > 0 && r.h > 0); shown = text; return false; }
static void button(SDL_FRect r, int action, const char* label, int icon, bool selected, bool available)
{ (void)label; (void)icon; (void)selected; assert(count < 8); rects[count] = r; enabled[count] = available; actions[count++] = action; }
static void option_button(SDL_FRect r, int action, const char* label, bool selected, bool available)
{ if (action == 425) shown = label; button(r, action, label, -1, selected, available); }
/* A deliberately wide average letter, so that translations have room as well. */
static int menu_paragraph(const char* text, SDL_FRect r, int offset, SDL_Color color)
{
    (void)offset; (void)color;
    int rows = (int)ceilf(strlen(text) * text_size() * .6f / r.w);
    if (r.h > 0) assert(r.y > ruled && r.y >= rects[count - 1].y + rects[count - 1].h && rows * text_line_height() <= r.h + .01f);
    return rows;
}
""" + actions + '\n' + ''.join(map(function, ('option_label_width', 'draw_graphics_file_row',
    'draw_graphics_files_page', 'draw_graphics_pages', 'graphics_page_action'))) + r"""
int main(void)
{
    for (int language = 0; language < 2; language++) for (scale = 75; scale <= 150; scale += 25) for (float w = 700; w <= 882; w += 182) {
        french = language;
        count = 0;
        draw_graphics_files_page(64, 0, w);
        assert(count == 2 && actions[0] == 425 && actions[1] == 446 && enabled[0] && enabled[1]);
        assert(rects[1].y > rects[0].y + rects[0].h);
        /* The status line starts at 722, below the last explanation. */
        assert(ruled < 714);

        count = 0;
        graphics_page = 0;
        draw_graphics_pages(64, 758, w);
        assert(count == 2 && !enabled[0] && enabled[1]);
        assert(rects[0].x > 64 + OPTIONS_BACK_WIDTH && rects[1].x + rects[1].w < 64 + w - 310);
        assert(rects[0].x + rects[0].w < rects[1].x);
    }

    /* Page turns: once per arrow, never while display settings wait for an answer. */
    graphics_page = 0;
    assert(graphics_page_action(GRAPHICS_PREVIOUS_PAGE_ACTION) && graphics_page == 0 && !graphics_page_focus_pending);
    modern_graphics.deadline = 1;
    assert(graphics_page_action(GRAPHICS_NEXT_PAGE_ACTION) && graphics_page == 0 && *modern_graphics.status);
    modern_graphics.deadline = 0;
    button_count = 5;
    assert(graphics_page_action(GRAPHICS_NEXT_PAGE_ACTION) && graphics_page == 1);
    assert(graphics_page_focus_pending && button_count == 0 && pressed_action == -1 && !*modern_graphics.status);
    count = 0;
    draw_graphics_pages(64, 758, 882);
    assert(enabled[0] && !enabled[1]);
    assert(graphics_page_action(GRAPHICS_PREVIOUS_PAGE_ACTION) && graphics_page == 0);
    assert(!graphics_page_action(425));

    /* The Game and Key bindings tabs use the same numbers for their own controls. */
    options_tab = 0;
    assert(!graphics_page_action(GRAPHICS_PREVIOUS_PAGE_ACTION));
    options_tab = 3;
    assert(!graphics_page_action(GRAPHICS_NEXT_PAGE_ACTION) && graphics_page == 0);
    (void)shown;
    puts("PASS: both Graphics pages fit and turn");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-graphics-pages-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
