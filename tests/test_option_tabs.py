"""The open Options tab is a brighter plaque, and a numeric option keeps its bar off the row's line.

Compiles the production drawing functions against a recorder at both row heights.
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
    found = re.findall(r'^static (?:void|float) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
    assert len(found) == 1, name
    return found[0]


code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { unsigned char r, g, b, a; } SDL_Color;
typedef enum { BRASS_MENU = 1 } Brass;
typedef struct { const char *label, *text; int value, maximum; bool enabled, numeric; } ModernOption;
enum { MENU_BUTTON_FONT = 5 };
static const SDL_Color GOLD = {210, 178, 105, 255}, MUTED = {163, 145, 111, 255}, TAB_GOLD = {255, 214, 120, 255};
static int options_tab, brightened, plain, button_count, fill_count;
static bool key_gamepad, active[4], available[4];
static SDL_FRect buttons[4], fills[4], value_box;
static void* main_menu_texture = &brightened;
static float text_size(void) { return 20; }
static void option_row(float x, float y, float w, const char* label, bool enabled) { (void)x; (void)y; (void)w; (void)label; (void)enabled; }
static void option_button(SDL_FRect r, int action, const char* label, bool open, bool on) { (void)r; (void)action; (void)label; (void)open; (void)on; plain++; }
static void button(SDL_FRect r, int action, const char* label, int icon, bool selected, bool on)
{ (void)action; (void)label; (void)icon; assert(button_count < 4); active[button_count] = selected; available[button_count] = on; buttons[button_count++] = r; }
static void brighten_plaque(SDL_FRect r, Brass brass) { (void)r; assert(brass == BRASS_MENU); brightened++; }
static bool button_label(int font, const char* text, SDL_FRect r, bool center, SDL_Color color)
{ (void)font; (void)center; (void)color; if (*text) value_box = r; return false; }
static void fill(SDL_FRect r, SDL_Color c) { (void)c; assert(fill_count < 4); fills[fill_count++] = r; }
""" + ''.join(map(function, ('option_tab', 'option_label_width', 'option_stepper', 'option_choice', 'option_level'))) + r"""
int main(void)
{
    option_tab((SDL_FRect){0, 0, 150, 44}, 406, "Game", true, true);
    assert(brightened == 1 && !plain && button_count == 1 && !active[0] && available[0]);
    option_tab((SDL_FRect){160, 0, 150, 44}, 407, "Video", false, true);
    assert(brightened == 1 && plain == 1);
    /* Without the texture the open tab still has to look different. */
    main_menu_texture = NULL;
    option_tab((SDL_FRect){0, 0, 150, 44}, 406, "Game", true, true);
    assert(brightened == 1 && plain == 2);

    for (options_tab = 0; options_tab < 2; options_tab++) for (int value = 0; value <= 10; value += 5) {
        float height = options_tab == 0 ? 32 : 42;
        button_count = fill_count = 0;
        option_level(64, 200, 640, "Text Duration", "5 / 10",
            &(ModernOption){.value = value, .maximum = 10, .enabled = true, .numeric = true}, 432, 433);
        assert(button_count == 2 && fill_count == 2 && available[0] == (value > 0) && available[1] == (value < 10));
        assert(fabsf(fills[1].w - fills[0].w * value / 10) < .01f);
        /* The value stands above the bar; both stay between the arrows and inside the row. */
        assert(value_box.y >= 200 && value_box.y + value_box.h <= fills[0].y + .01f);
        assert(fills[0].x > buttons[0].x + buttons[0].w && fills[0].x + fills[0].w < buttons[1].x);
        assert(fills[0].y + fills[0].h <= buttons[0].y + buttons[0].h && fills[0].y + fills[0].h <= 200 + height - 7);
    }
    puts("PASS: the open tab is a brighter plaque and value bars stay clear of the row's line");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-option-tabs-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
