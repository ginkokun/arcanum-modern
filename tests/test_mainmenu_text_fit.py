#!/usr/bin/env python3
"""Check that long single player menu entries stay inside the Classic panel.

The production measuring and drawing code runs against a font with authored
widths. Pass --source FILE to check another revision of mainmenu_ui.c.
"""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=root / 'source/src/ui/mainmenu_ui.c')
source = parser.parse_args().source.read_text(encoding='utf-8')
header = (root / 'source/first_party/tig/include/tig/font.h').read_text(encoding='utf-8')


def function(name):
    match = re.search(r'^(?:static )?\w+ ' + name + r'\([^;{]*\)\n\{', source, re.M)
    return source[match.start():source.index('\n}', match.start()) + 2] if match else ''


# The part of the window setup that measures, places and first draws one entry.
create = function('mainmenu_ui_create_window_func')
start = create.index('            tig_font_push(font);\n            ')
end = create.index('            mes_file_entry.num += 10;', start)
setup = create[start:end]
limit = re.search(r'^#define MM_SINGLE_PLAYER_TEXT_WIDTH .*$', source, re.M)

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uintptr_t tig_font_handle_t;
typedef uint32_t tig_art_id_t, tig_color_t;
typedef int tig_window_handle_t;
typedef struct TigRect { int x, y, width, height; } TigRect;
typedef struct TigVideoBuffer TigVideoBuffer;
typedef struct TigInitInfo TigInitInfo;
#define TIG_OK 0
''' + header.replace('#include "tig/types.h"', '') + r'''
enum { MM_WINDOW_MAINMENU = 1, MM_WINDOW_SINGLE_PLAYER = 2 };
typedef struct { int unused; } TigArtAnimData;
typedef struct { unsigned flags; tig_art_id_t art_id; TigRect *src_rect, *dst_rect; } TigArtBlitInfo;
typedef struct { int background_art_num, refresh_text_flags, field_30, field_34; } MainMenuWindowInfo;
typedef struct { int x, y; TigRect rect; } MainMenuButtonInfo;
typedef struct { const char* str; } MesFileEntry;

#define LINE_HEIGHT 33
static TigFont* stack[8];
static int depth = -1, live, writes;
static TigFont used[3];
static TigRect ink[3], erased;
static bool bitmap;
static MainMenuWindowInfo info = { 331, 0xD, 0, 0 };
static MainMenuWindowInfo* main_menu_window_info[] = { &info, &info, &info };
static int mainmenu_ui_window_type;
static tig_window_handle_t mainmenu_ui_window_handle;
static TigFont faces[2][3];
static tig_font_handle_t dword_64C210[2], dword_64C0CC[2][3], dword_64C228[2][3];
static int dword_5C4070[3] = { -1, 2, -1 };

/* Text is a list of glyph advances, so every width is known in advance. */
static int text_width(const char* str, const TigFont* font)
{
    int width = 0;
    for (; *str; str++) {
        int advance = *str == ' ' ? 9 : *str - 'a' + 1;
        width += (font->flags & TIG_FONT_SCALE) ? (int)((float)advance * font->scale) : advance;
    }
    return width;
}
void tig_font_create(TigFont* font, tig_font_handle_t* handle)
{
    TigFont* copy = malloc(sizeof(*copy));
    *copy = *font;
    live++;
    *handle = (tig_font_handle_t)copy;
}
void tig_font_destroy(tig_font_handle_t handle) { free((void*)handle); live--; }
int tig_font_push(tig_font_handle_t handle) { assert(depth < 7); stack[++depth] = (TigFont*)handle; return TIG_OK; }
void tig_font_pop(void) { assert(depth >= 0); depth--; }
void tig_font_measure(TigFont* font)
{
    const char* str = font->str;
    int width = font->width;
    *font = *stack[depth];
    font->str = str;
    font->width = width ? width : text_width(str, font);
    font->height = LINE_HEIGHT;
    if (font->flags & TIG_FONT_SCALE) font->height = (int)(LINE_HEIGHT * font->scale);
}
static int tig_window_text_write(tig_window_handle_t window, const char* str, TigRect* rect)
{
    TigFont full = *stack[depth];
    (void)window;
    /* The bitmap writer wraps by the advances before scaling. */
    full.flags &= ~TIG_FONT_SCALE;
    if (bitmap) assert(text_width(str, &full) <= rect->width);
    assert(text_width(str, stack[depth]) <= rect->width && rect->height >= LINE_HEIGHT);
    used[writes] = *stack[depth];
    ink[writes++] = (TigRect){ rect->x, rect->y, text_width(str, stack[depth]), LINE_HEIGHT };
    return TIG_OK;
}
#define tig_debug_printf(...) assert(!"unexpected error path")
static int tig_art_interface_id_create(int num, int a, int b, int c, tig_art_id_t* id) { (void)a; (void)b; (void)c; *id = (tig_art_id_t)num; return TIG_OK; }
static int tig_art_anim_data(tig_art_id_t id, TigArtAnimData* data) { (void)id; (void)data; return TIG_OK; }
static int tig_window_blit_art(tig_window_handle_t window, TigArtBlitInfo* blit) { (void)window; erased = *blit->dst_rect; return TIG_OK; }
static int mainmenu_ui_fit_text(const char* str, TigFont* font);
static void mainmenu_ui_refresh_text(tig_window_handle_t window_handle, const char* str, TigRect* rect, unsigned int flags);
''' + (limit.group(0) if limit else '') + '\n' + function('mainmenu_ui_fit_text') + '\n' \
    + function('mainmenu_ui_refresh_text') + r'''

static void create_entry(MainMenuButtonInfo* button, const char* str)
{
    MainMenuWindowInfo* window = &info;
    MesFileEntry mes_file_entry = { str };
    TigFont font_desc;
    TigRect text_rect;
    tig_font_handle_t font = dword_64C228[0][0];
    int window_handle = 0;
''' + setup + r'''
}
static void check(int type, const char* str, bool shrinks)
{
    MainMenuButtonInfo button = { 410, 243, { 0, 0, 0, 0 } };
    int full;
    mainmenu_ui_window_type = type;
    info.refresh_text_flags = 0xD;
    writes = 0;
    create_entry(&button, str);
    info.refresh_text_flags |= 0x20;
    full = text_width(str, &faces[0][0]);
    /* First draw, then the hover and leave redraws. */
    for (int state = 0; state < 3; state++) {
        if (state) {
            TigRect rect = button.rect;
            rect.x = button.x;
            rect.y = button.y;
            writes = 0;
            mainmenu_ui_refresh_text(0, str, &rect, (unsigned)info.refresh_text_flags | (state == 1 ? 2u : 0u));
        }
        assert(writes == 3);
        for (int pass = 0; pass < 3; pass++) {
            assert(used[pass].color == faces[state == 1][pass].color);
            assert((used[pass].flags & TIG_FONT_BLEND_ADD) == (pass == 1 ? TIG_FONT_BLEND_ADD : 0));
            if (type == MM_WINDOW_SINGLE_PLAYER) {
                assert(ink[pass].x >= 285 && ink[pass].x + ink[pass].width <= 535);
            }
            assert(((used[pass].flags & TIG_FONT_SCALE) != 0) == shrinks);
        }
        /* Redrawing has to clear all of the text. */
        assert(ink[2].x >= erased.x && ink[1].x + ink[1].width <= erased.x + erased.width);
        if (!shrinks) {
            assert(ink[2].x == 410 - full / 2 && ink[2].y == 243 && ink[2].width == full);
            assert(button.rect.width == full);
        } else {
            assert(ink[2].width > 200 && ink[2].width < full && ink[2].y >= 243);
        }
        assert(button.rect.height == LINE_HEIGHT);
    }
    assert(live == 0 && depth == -1);
}
int main(void)
{
    for (int i = 0; i < 2; i++) for (int pass = 0; pass < 3; pass++) {
        faces[i][pass].color = (tig_color_t)(1 + i * 3 + pass);
        faces[i][pass].flags = pass == 1 ? TIG_FONT_BLEND_ADD : 0;
        dword_64C228[i][pass] = dword_64C0CC[i][pass] = (tig_font_handle_t)&faces[i][pass];
    }
    for (int i = 0; i < 2; i++) {
        bitmap = i != 0;
        check(MM_WINDOW_SINGLE_PLAYER, "ooooooooo oooooooooo", true);        /* 294 */
        check(MM_WINDOW_SINGLE_PLAYER, "oooo oooo", false);                  /* 129, English */
        check(MM_WINDOW_SINGLE_PLAYER, "ooooooo oooooooj", false);           /* 229 */
        check(MM_WINDOW_SINGLE_PLAYER, "oooooooo ooooooog", false);          /* 241 */
        check(MM_WINDOW_SINGLE_PLAYER, "nnnnnn nnnnnnnnnnn", true);          /* 247 */
        check(MM_WINDOW_MAINMENU, "ooooooooo oooooooooo", false);            /* other menus */
    }
    puts("PASS main menu text fit");
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.c'
    path.write_text(code, encoding='utf-8')
    exe = Path(tmp) / 'test'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-function', '-Wno-unused-but-set-variable',
                    *shlex.split(os.environ.get('CFLAGS', '')), str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
