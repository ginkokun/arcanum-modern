"""The controller's focus and a selected plaque never draw a line over the brass.

Compiles the production drawing functions against a recorder: a focused plaque
gets a glow and its own border once more, clipped to that border, and the
renderer's clip, blend modes and the plaque's texture are left as they were.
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
typedef struct { int x, y, w, h; } SDL_Rect;
typedef struct { Uint8 r, g, b, a; } SDL_Color;
typedef int SDL_BlendMode;
enum { SDL_BLENDMODE_NONE, SDL_BLENDMODE_BLEND, SDL_BLENDMODE_ADD, GLOW_SIZE = 48 };
typedef struct { SDL_BlendMode blend; } SDL_Texture;
typedef struct { int unused; } SDL_Renderer;
static SDL_Renderer* renderer;
static SDL_Texture glow, menu, atlas, *glow_texture, *main_menu_texture, *hud_atlas;
typedef enum { BRASS_NONE, BRASS_MENU, BRASS_MAIN_MENU, BRASS_HUD } Brass;
static bool whole_plaque;
static const SDL_Color GOLD = {210, 178, 105, 255};
static bool clipped; static SDL_Rect clip;
static SDL_BlendMode draw_blend;
static int lines, fills, glows, plaques; static SDL_FRect filled, spread; static SDL_Rect border[8];
static bool SDL_RenderClipEnabled(SDL_Renderer* r) { (void)r; return clipped; }
static bool SDL_GetRenderClipRect(SDL_Renderer* r, SDL_Rect* c) { (void)r; *c = clip; return true; }
static bool SDL_SetRenderClipRect(SDL_Renderer* r, const SDL_Rect* c) { (void)r; clipped = c != NULL; clip = c ? *c : (SDL_Rect){0}; return true; }
static bool SDL_GetTextureBlendMode(SDL_Texture* t, SDL_BlendMode* b) { *b = t->blend; return true; }
static bool SDL_SetTextureBlendMode(SDL_Texture* t, SDL_BlendMode b) { t->blend = b; return true; }
static bool SDL_GetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode* b) { (void)r; *b = draw_blend; return true; }
static bool SDL_SetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode b) { (void)r; draw_blend = b; return true; }
static bool SDL_GetRectIntersection(const SDL_Rect* a, const SDL_Rect* b, SDL_Rect* out)
{
    int l = a->x > b->x ? a->x : b->x, t = a->y > b->y ? a->y : b->y;
    int r = a->x + a->w < b->x + b->w ? a->x + a->w : b->x + b->w, d = a->y + a->h < b->y + b->h ? a->y + a->h : b->y + b->h;
    *out = (SDL_Rect){l, t, r - l, d - t};
    return r > l && d > t;
}
static void outline(SDL_FRect r, SDL_Color c) { (void)r; (void)c; lines++; }
static void fill(SDL_FRect r, SDL_Color c) { assert(draw_blend == SDL_BLENDMODE_BLEND && c.a < 255); filled = r; fills++; }
static void texture_frame(SDL_Texture* t, SDL_FRect src, SDL_FRect dst, float sx, float sy, float edge)
{ (void)src; (void)sx; (void)sy; (void)edge; assert(t == glow_texture); spread = dst; glows++; }
static void plaque(SDL_Texture* t) { assert(t->blend == SDL_BLENDMODE_ADD && clipped); border[plaques++] = clip; }
static void menu_plaque_texture(SDL_FRect r, bool whole) { (void)r; whole_plaque = whole; plaque(main_menu_texture); }
static void hud_button_texture(SDL_FRect r) { (void)r; plaque(hud_atlas); }
""" + ''.join(map(function, ('redden_wood', 'focus_glow'))) + r"""
static void reset(void)
{ lines = fills = glows = plaques = 0; clipped = false; draw_blend = SDL_BLENDMODE_NONE; menu.blend = atlas.blend = SDL_BLENDMODE_BLEND; }
static bool middle_free(SDL_FRect r)
{
    for (int i = 0; i < plaques; i++) {
        SDL_Rect overlap, middle = {(int)(r.x + r.w / 2), (int)(r.y + r.h / 2), 1, 1};
        if (SDL_GetRectIntersection(&border[i], &middle, &overlap)) return false;
    }
    return true;
}
int main(void)
{
    SDL_FRect r = {100, 50, 180, 36};
    glow_texture = &glow; main_menu_texture = &menu; hud_atlas = &atlas;

    reset(); redden_wood(r, 5);
    assert(fills == 1 && !lines && draw_blend == SDL_BLENDMODE_NONE);
    assert(filled.x == 105 && filled.y == 55 && filled.w == 170 && filled.h == 26);

    for (Brass brass = BRASS_MENU; brass <= BRASS_HUD; brass++) {
        reset(); whole_plaque = false; focus_glow(r, brass);
        assert(whole_plaque == (brass == BRASS_MAIN_MENU));
        assert(glows == 1 && plaques == 4 && !lines && middle_free(r));
        assert(spread.x < r.x && spread.y < r.y && spread.x + spread.w > r.x + r.w && spread.y + spread.h > r.y + r.h);
        assert(!clipped && menu.blend == SDL_BLENDMODE_BLEND && atlas.blend == SDL_BLENDMODE_BLEND);
    }
    /* Half scrolled out of a list: the light stays inside the list. */
    reset(); clipped = true; clip = (SDL_Rect){0, 0, 1000, 60}; focus_glow(r, BRASS_HUD);
    assert(plaques == 3 && clipped && clip.w == 1000 && clip.h == 60);
    for (int i = 0; i < plaques; i++) assert(border[i].y + border[i].h <= 60);

    /* A control without a plaque only gets the light round it. */
    reset(); focus_glow(r, BRASS_NONE); assert(glows == 1 && !plaques && !lines);
    /* Without the texture the focus must still be visible. */
    glow_texture = NULL; reset(); focus_glow(r, BRASS_MENU); assert(lines == 1 && !glows && !plaques);
    puts("PASS: focus lights the brass without drawing over it");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-focus-glow-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
