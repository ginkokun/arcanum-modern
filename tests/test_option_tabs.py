"""The open Options tab is the lit plaque, and a numeric option has its bar and number between its arrows.

Compiles the production drawing functions against a recorder.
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
    found = re.findall(r'^static (?:void|float|SDL_FRect) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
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
typedef struct { const char *label, *text; int value, maximum; bool enabled, numeric; } ModernOption;
enum { MENU_BUTTON_FONT = 5, MENU_ROW = 40, MENU_CONTROL = 34, MENU_LABEL = 448, MENU_VALUE = 448 };
static const SDL_Color GOLD = {210, 178, 105, 255}, MUTED = {163, 145, 111, 255}, MENU_IVORY = {230, 215, 180, 255}, MENU_ROW_LINE = {104, 78, 48, 90};
static int options_tab, button_count, grooves;
static bool key_gamepad, active[4], available[4];
static SDL_FRect buttons[4], groove, value_box;
static float filled, line_y;
static float text_size(void) { return 20; }
static void rule(float x, float y, float w, SDL_Color c) { (void)x; (void)w; (void)c; line_y = y; }
static SDL_Color menu_control_color(SDL_FRect r, bool selected, bool on) { (void)r; (void)selected; (void)on; return GOLD; }
static void button(SDL_FRect r, int action, const char* label, int icon, bool selected, bool on)
{ (void)action; (void)label; (void)icon; assert(button_count < 4); active[button_count] = selected; available[button_count] = on; buttons[button_count++] = r; }
static bool button_label(int font, const char* text, SDL_FRect r, bool center, SDL_Color color)
{ (void)font; (void)center; (void)color; if (*text) value_box = r; return false; }
static void menu_groove(SDL_FRect r, float start, float length) { assert(!start); groove = r; filled = length; grooves++; }
""" + ''.join(map(function, ('option_button', 'option_tab', 'option_label_width', 'option_control', 'option_row', 'option_choice', 'option_level'))) + r"""
int main(void)
{
    option_tab((SDL_FRect){0, 0, 150, 36}, 406, "Game", true, true);
    option_tab((SDL_FRect){160, 0, 150, 36}, 407, "Video", false, true);
    assert(button_count == 2 && active[0] && !active[1] && available[0] && available[1]);

    for (int value = 0; value <= 10; value += 5) {
        button_count = grooves = 0;
        option_level(64, 200, 896, "Text Duration", "5 / 10",
            &(ModernOption){.value = value, .maximum = 10, .enabled = true, .numeric = true}, 432, 433);
        assert(button_count == 2 && grooves == 1 && available[0] == (value > 0) && available[1] == (value < 10));
        assert(fabsf(filled - value / 10.f) < .001f && line_y == 200 + MENU_ROW);
        /* The bar and the number stand beside each other on the line of the label. */
        assert(groove.x > buttons[0].x + buttons[0].w && groove.x + groove.w < value_box.x && value_box.x + value_box.w < buttons[1].x);
        assert(groove.y + groove.h / 2 == 200 + MENU_ROW / 2.f && value_box.y + value_box.h / 2 == 200 + MENU_ROW / 2.f);
        assert(buttons[0].y > 200 && buttons[0].y + buttons[0].h < line_y);
    }
    puts("PASS: the open tab is the lit plaque, and value bars and numbers stand between the arrows");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-option-tabs-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
