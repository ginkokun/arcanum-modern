"""The Graphics and the Game tab have two pages: settings first, files and party rules second.

Compiles the production page functions against a recorder. tests/menu_windows
measures the pages themselves.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text(encoding='utf-8')
windows = (root / 'source/src/ui/modern_menu_windows.inc').read_text(encoding='utf-8')


def function(name, text=source):
    found = re.findall(r'^static (?:void|float|bool) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', text, re.S | re.M)
    assert len(found) == 1, name
    return found[0]


actions = re.search(r'^enum\s*\{\s*OPTIONS_PREVIOUS_PAGE_ACTION\b[^{}]*\};', source, re.M).group()
menu = function('draw_options_menu')
pager = 'menu_pager(canvas_w / 2, m.foot, OPTIONS_PREVIOUS_PAGE_ACTION, OPTIONS_NEXT_PAGE_ACTION, options_page, 2);'
assert f'if (options_paged()) {pager}' in menu
assert 'else if (options_tab == 0 && options_page) draw_game_files_page(' in menu
assert 'else if (options_page && !pending) draw_graphics_files_page(' in menu
assert re.search(r'if \(options_page == 0\)\s*option_button\([^;]*, 414,', menu)
# Every setting is on one page only.
pages = [function(name) for name in ('draw_graphics_options', 'draw_graphics_files_page', 'draw_option_list', 'draw_game_files_page')]
for page, own in enumerate((('410', '412', '429', 'EDGE_SCROLL_LESS_ACTION', '426', '474', '428'), ('425', '446', 'DIALOGUE_BACKGROUND_ACTION'),
                            ('684', '476', '478', '449'), ('447', '448', '417', '419'))):
    for action in own:
        assert [bool(re.search(r'[ ,(]' + action + r'\b', text)) for text in pages] == [other == page for other in range(4)], action
assert '"Manage files\u2026"' in pages[1] and '"Improved graphics"' in pages[1]
assert 'modern_dialogue_transparent() ? tr("Transparent", "Transparent") : tr("Bois", "Wood")' in pages[1]
assert 'manage_hd_files();' in source.split('case 446:', 1)[1].split('break;', 1)[0]
# The page arrows come before the Key bindings tab, which uses the same numbers.
tick = source[source.index('void modern_ui_menu_tick(void)\n{'):]
tick = tick[:tick.index('\n}\n')]
assert tick.index('options_page_action(action)) return;') < tick.index('key_options_action(action))return;')
opened = tick[tick.index('if (type != menu_previous_type)'):tick.index('menu_previous_type=type;')]
assert 'options_page = 0;' in opened and 'options_page_focus_pending = false;' in opened
# A tab opens on its first page.
assert 'options_page=0;' in tick[tick.index('case 406:'):tick.index('case 407:')]
assert 'options_page = 0;' in tick[tick.index('case 407:'):tick.index('case 408:')]
for action in ('417', '419', '425', '446', '447', '448', '449', 'DIALOGUE_BACKGROUND_ACTION'):
    assert re.search(rf'case {action}:|action=={action}\)', tick), action
pad = (root / 'source/src/ui/modern_gamepad_ui.inc').read_text(encoding='utf-8')
assert 'action==DIALOGUE_BACKGROUND_ACTION' in pad
assert 'int page = step > 0 ? OPTIONS_NEXT_PAGE_ACTION : OPTIONS_PREVIOUS_PAGE_ACTION;' in pad
assert pad.index('if (options_page_focus_pending && pad_options()') < pad.index('    options_page_focus_pending = false;')

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { unsigned char r, g, b, a; } SDL_Color;
enum { MENU_BUTTON = 44 };
static const SDL_Color GOLD = {210, 178, 105, 255};
static struct { unsigned deadline; char status[8]; } modern_graphics = { 0, "old" };
static int options_tab = -1, options_page, pressed_action, button_count, count, actions[2];
static bool options_page_focus_pending, click_captured, enabled[2];
static SDL_FRect rects[2], label;
static char shown[32];
static bool button_label(int font, const char* text, SDL_FRect r, bool center, SDL_Color color)
{ (void)font; (void)color; assert(center); strcpy(shown, text); label = r; return false; }
static void button(SDL_FRect r, int action, const char* text, int icon, bool selected, bool available)
{ (void)text; (void)icon; (void)selected; assert(count < 2); rects[count] = r; enabled[count] = available; actions[count++] = action; }
""" + actions + '\n' + function('menu_pager', windows) + function('options_paged') + function('options_page_action') + r"""
static void pager(bool less, bool more, const char* text)
{
    const float canvas_w = 1440;
    struct { float foot; } m = { 795 };
    count = 0;
    """ + pager + r"""
    assert(count == 2 && actions[0] == OPTIONS_PREVIOUS_PAGE_ACTION && actions[1] == OPTIONS_NEXT_PAGE_ACTION);
    assert(enabled[0] == less && enabled[1] == more && !strcmp(shown, text));
    assert(rects[0].x + rects[0].w <= label.x && label.x + label.w <= rects[1].x && label.x + label.w / 2 == 720);
}

int main(void)
{
    /* Page turns: once per arrow, never while display settings wait for an answer. */
    for (options_tab = -1; options_tab <= 0; options_tab++) {
        options_page = 0;
        options_page_focus_pending = false;
        strcpy(modern_graphics.status, "old");
        assert(options_paged());
        pager(false, true, "1 / 2");
        assert(options_page_action(OPTIONS_PREVIOUS_PAGE_ACTION) && options_page == 0 && !options_page_focus_pending);
        modern_graphics.deadline = 1;
        assert(!options_paged() && options_page_action(OPTIONS_NEXT_PAGE_ACTION) && options_page == 0 && *modern_graphics.status);
        modern_graphics.deadline = 0;
        button_count = 5;
        assert(options_page_action(OPTIONS_NEXT_PAGE_ACTION) && options_page == 1);
        assert(options_page_focus_pending && button_count == 0 && pressed_action == -1 && !*modern_graphics.status);
        pager(true, false, "2 / 2");
        assert(options_page_action(OPTIONS_PREVIOUS_PAGE_ACTION) && options_page == 0);
        assert(!options_page_action(425));
    }
    /* The other tabs have one page, or use the same numbers for their own controls. */
    for (options_tab = 1; options_tab <= 3; options_tab++)
        assert(!options_paged() && !options_page_action(OPTIONS_PREVIOUS_PAGE_ACTION) && !options_page_action(OPTIONS_NEXT_PAGE_ACTION));
    assert(options_page == 0);
    puts("PASS: both pages of the Graphics and the Game tab turn");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-options-pages-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
