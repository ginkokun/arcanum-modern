"""The controller's focus and a selected plaque never draw a line over the brass.

Compiles the production drawing functions against a recorder: a focused plaque
gets a glow and its whole texture once more, so that the wood brightens evenly
from edge to edge. The renderer's clip, blend modes and the plaque's texture are
left as they were.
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
    found = re.findall(r'^static void ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
    assert len(found) == 1, name
    return found[0]


code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
typedef unsigned char Uint8;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { Uint8 r, g, b, a; } SDL_Color;
typedef int SDL_BlendMode;
enum { SDL_BLENDMODE_NONE, SDL_BLENDMODE_BLEND, SDL_BLENDMODE_ADD, GLOW_SIZE = 48 };
typedef struct { SDL_BlendMode blend; } SDL_Texture;
typedef struct { int unused; } SDL_Renderer;
static SDL_Renderer* renderer;
static SDL_Texture glow, menu, window_plaques, atlas, sheet, *glow_texture, *main_menu_texture, *menu_plaques, *hud_atlas, *game_sheet;
enum { PIECE_BUTTON = 7 };
typedef enum { BRASS_NONE, BRASS_MENU, BRASS_WINDOW, BRASS_MAIN_MENU, BRASS_HUD, BRASS_GAME } Brass;
static bool whole_plaque;
static const SDL_Color GOLD = {210, 178, 105, 255};
static SDL_BlendMode draw_blend;
static int lines, fills, glows, plaques; static SDL_FRect filled, spread, lit;
static bool SDL_GetTextureBlendMode(SDL_Texture* t, SDL_BlendMode* b) { *b = t->blend; return true; }
static bool SDL_SetTextureBlendMode(SDL_Texture* t, SDL_BlendMode b) { t->blend = b; return true; }
static bool SDL_GetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode* b) { (void)r; *b = draw_blend; return true; }
static bool SDL_SetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode b) { (void)r; draw_blend = b; return true; }
static void outline(SDL_FRect r, SDL_Color c) { (void)r; (void)c; lines++; }
static void fill(SDL_FRect r, SDL_Color c) { assert(draw_blend == SDL_BLENDMODE_BLEND && c.a < 255); filled = r; fills++; }
static void texture_frame(SDL_Texture* t, SDL_FRect src, SDL_FRect dst, float sx, float sy, float edge)
{ (void)src; (void)sx; (void)sy; (void)edge; assert(t == glow_texture); spread = dst; glows++; }
static void plaque(SDL_Texture* t, SDL_FRect r) { assert(t->blend == SDL_BLENDMODE_ADD); lit = r; plaques++; }
static void menu_plaque_texture(SDL_FRect r, bool whole) { whole_plaque = whole; plaque(main_menu_texture, r); }
static void menu_window_plaque(SDL_FRect r, bool light) { assert(!light); plaque(menu_plaques ? menu_plaques : main_menu_texture, r); }
static void hud_button_texture(SDL_FRect r) { plaque(hud_atlas, r); }
static void game_piece_light(int piece, SDL_FRect r, Uint8 strength) { assert(piece == PIECE_BUTTON && strength); lit = r; plaques++; }
""" + ''.join(map(function, ('redden_wood', 'brighten_plaque', 'focus_glow'))) + r"""
static void reset(void)
{ lines = fills = glows = plaques = 0; draw_blend = SDL_BLENDMODE_NONE; menu.blend = window_plaques.blend = atlas.blend = SDL_BLENDMODE_BLEND; }
int main(void)
{
    SDL_FRect r = {100, 50, 180, 36};
    glow_texture = &glow; main_menu_texture = &menu; menu_plaques = &window_plaques; hud_atlas = &atlas; game_sheet = &sheet;

    reset(); redden_wood(r, 5);
    assert(fills == 1 && !lines && draw_blend == SDL_BLENDMODE_NONE);
    assert(filled.x == 105 && filled.y == 55 && filled.w == 170 && filled.h == 26);

    for (Brass brass = BRASS_MENU; brass <= BRASS_GAME; brass++) {
        reset(); whole_plaque = false; focus_glow(r, brass);
        assert(whole_plaque == (brass == BRASS_MAIN_MENU));
        assert(glows == 1 && plaques == 1 && !lines);
        /* All of the plaque, or the darker middle shows as a rectangle. */
        assert(lit.x == r.x && lit.y == r.y && lit.w == r.w && lit.h == r.h);
        assert(spread.x < r.x && spread.y < r.y && spread.x + spread.w > r.x + r.w && spread.y + spread.h > r.y + r.h);
        assert(menu.blend == SDL_BLENDMODE_BLEND && window_plaques.blend == SDL_BLENDMODE_BLEND && atlas.blend == SDL_BLENDMODE_BLEND);
    }
    /* Without its own plaques a window of the menu takes those of the main menu. */
    menu_plaques = NULL; reset(); focus_glow(r, BRASS_WINDOW);
    assert(glows == 1 && plaques == 1 && menu.blend == SDL_BLENDMODE_BLEND);
    /* A control without a plaque only gets the light round it. */
    reset(); focus_glow(r, BRASS_NONE); assert(glows == 1 && !plaques && !lines);
    /* Without the texture the focus must still be visible. */
    glow_texture = NULL; reset(); focus_glow(r, BRASS_MENU); assert(lines == 1 && !glows && !plaques);
    puts("PASS: focus lights the whole plaque evenly, without a line over the brass");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-focus-glow-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
