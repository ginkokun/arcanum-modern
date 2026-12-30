"""The menu's table fills any screen, and the plaques stay on the board.

Compiles the production layout and drawing against a recorder for 4:3, 16:10,
16:9, 21:9 and 32:9, one still wider screen and an installation that lacks a
picture. The files may have any resolution, but must keep the scene's proportions.
"""
from pathlib import Path
import os
import re
import shlex
import struct
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text(encoding='utf-8')
scene = (root / 'source/src/ui/modern_menu_scene.inc').read_text(encoding='utf-8')
assert scene.count('#include "modern_menu_motion.inc"\n') == 1
scene = scene.replace('#include "modern_menu_motion.inc"\n', '')  # tests/test_menu_motion.py


def function(name):
    found = re.findall(r'^static (?:void|SDL_FRect) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
    assert len(found) == 1, name
    return found[0]


for name, width in (('menu-scene', 3346), ('menu-board', 720), ('menu-board-plain', 720)):
    header = (root / f'game/modern-ui/{name}.png').read_bytes()[:26]
    size = struct.unpack('>II', header[16:24])
    assert size[0] * 941 == size[1] * width, (name, size)
    assert header[25] == 6, f'{name} needs an alpha channel'
header = (root / 'game/modern-ui/menu-board-shade.png').read_bytes()[:26]
size = struct.unpack('>II', header[16:24])
assert abs(size[0] * 362 - size[1] * 3346) <= size[1], size

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef unsigned char Uint8;
typedef struct { float x, y; } SDL_FPoint;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { Uint8 r, g, b, a; } SDL_Color;
typedef struct { float r, g, b, a; } SDL_FColor;
typedef struct { SDL_FPoint position; SDL_FColor color; SDL_FPoint tex_coord; } SDL_Vertex;
typedef struct { int kind; } SDL_Texture;
typedef struct { int kind; } SDL_Surface;
typedef struct { int unused; } SDL_Renderer;
typedef enum { SDL_SCALEMODE_NEAREST, SDL_SCALEMODE_LINEAR } SDL_ScaleMode;
typedef enum { SDL_BLENDMODE_BLEND, SDL_BLENDMODE_MOD } SDL_BlendMode;
static SDL_Renderer* renderer;
static float canvas_w, canvas_h, menu_background_width = 1672, menu_background_height = 941;
static SDL_Texture old_background = { 9 }, *menu_background = &old_background;

enum { SCENE = 1, BOARD, PLAIN, SHADE };
static SDL_Texture textures[5];
static SDL_Surface surfaces[5];
static int missing, broken, alive, surfaces_alive, drawn[8], count, black, shades, multiplied;
static SDL_FRect at[8];
static float shade_from, shade_to;
static SDL_Surface* SDL_LoadPNG(const char* path)
{
    int kind = strstr(path, "scene") ? SCENE : strstr(path, "plain") ? PLAIN : strstr(path, "shade") ? SHADE : BOARD;
    assert(!strncmp(path, "modern-ui/menu-", 15));
    if (kind == missing) return NULL;
    surfaces_alive++; surfaces[kind].kind = kind; return &surfaces[kind];
}
static SDL_Texture* SDL_CreateTextureFromSurface(SDL_Renderer* r, SDL_Surface* s)
{ (void)r; if (s->kind == broken) return NULL; alive++; textures[s->kind].kind = s->kind; return &textures[s->kind]; }
static void SDL_DestroySurface(SDL_Surface* s) { assert(s); surfaces_alive--; }
static void SDL_DestroyTexture(SDL_Texture* t) { if (t) alive--; }
static bool SDL_SetTextureScaleMode(SDL_Texture* t, SDL_ScaleMode m) { (void)t; assert(m == SDL_SCALEMODE_LINEAR); return true; }
static bool SDL_SetTextureBlendMode(SDL_Texture* t, SDL_BlendMode m)
{ assert(t->kind == SHADE && m == SDL_BLENDMODE_MOD); multiplied++; return true; }
static bool SDL_RenderTexture(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* from, const SDL_FRect* to)
{ (void)r; assert(!from && count < 8); drawn[count] = t->kind; at[count++] = *to; return true; }
static bool SDL_RenderGeometry(SDL_Renderer* r, SDL_Texture* t, const SDL_Vertex* v, int n, const int* order, int orders)
{
    (void)r; assert(!t && n == 4 && orders == 6);
    for (int i = 0; i < 6; i++) assert(order[i] >= 0 && order[i] < 4);
    /* Black at the end of the table, clear inside it. */
    assert(v[0].color.a == 1 && v[1].color.a == 1 && v[2].color.a == 0 && v[3].color.a == 0);
    if (!shades++) { shade_from = v[0].position.x; shade_to = v[2].position.x; }
    else assert(v[0].position.x == at[0].x + at[0].w && v[2].position.x < v[0].position.x);
    return true;
}
static void fill(SDL_FRect r, SDL_Color c)
{ assert(!count && !r.x && !r.y && r.w == canvas_w && r.h == canvas_h && !c.r && !c.g && !c.b && c.a == 255); black++; }
static int moving, moved;
static void menu_motion_load(void) { moving++; }
static void menu_motion_release(void) { moving = 0; }
/* On the table, under the board and under the shade at its ends. */
static void draw_menu_motion(SDL_FRect scene) { assert(count == 1 && !shades && scene.x == at[0].x && scene.w == at[0].w); moved++; }
""" + scene + ''.join(map(function, ('draw_menu_background', 'main_menu_bounds', 'main_menu_plaque'))) + r"""
static bool near(float a, float b) { return fabsf(a - b) < .01f; }
static bool within(SDL_FRect r, SDL_FRect o)
{ return r.x >= o.x && r.y >= o.y && r.x + r.w <= o.x + o.w && r.y + r.h <= o.y + o.h; }
static void screen(float w, float h) { canvas_h = 900; canvas_w = w * 900 / h; count = black = shades = moved = 0; }

int main(void)
{
    static const float shapes[][2] = { { 1024, 768 }, { 1280, 800 }, { 1920, 1080 }, { 2560, 1080 }, { 3440, 1440 }, { 3840, 1080 } };
    const int total = sizeof(shapes) / sizeof(*shapes);
    menu_scene_load();
    assert(menu_scene && menu_board && menu_board_plain && menu_board_shade && alive == 4 && !surfaces_alive && multiplied == 1 && moving == 1);
    for (int i = 0; i < total; i++) for (int plain = 0; plain < 2; plain++) {
        screen(shapes[i][0], shapes[i][1]);
        assert(draw_menu_scene(plain ? menu_board_plain : menu_board));
        assert(black == 1 && count == 3 && drawn[0] == SCENE && drawn[1] == SHADE && drawn[2] == (plain ? PLAIN : BOARD) && !shades && moved == 1);
        /* No black bars, and nothing stretched. */
        assert(at[0].x <= .01f && at[0].x + at[0].w >= canvas_w - .01f && !at[0].y && at[0].h == canvas_h);
        assert(near(at[0].w / at[0].h, 3346 / 941.f) && near(at[2].w / at[2].h, 720 / 941.f));
        assert(near(at[0].x + at[0].w / 2, canvas_w / 2) && near(at[2].x + at[2].w / 2, canvas_w / 2));
        /* The shadow of the board lies on the rows of the table, from edge to edge. */
        assert(at[1].x == at[0].x && at[1].w == at[0].w && near(at[1].y, canvas_h * 579 / 941) && near(at[1].y + at[1].h, canvas_h));
        SDL_FRect bounds = main_menu_bounds(), all = { 0, 0, canvas_w, canvas_h };
        for (int row = 0; row < 4; row++) {
            SDL_FRect plaque = main_menu_plaque(bounds, row);
            assert(within(plaque, at[2]) && within(plaque, all));
        }
        /* From 16:9 on the board and the plaques are exactly where they were. */
        float scale = fminf(canvas_w / 1672, canvas_h / 941);
        if (canvas_w * 941 >= canvas_h * 1672)
            assert(near(bounds.x, (canvas_w - 1672 * scale) / 2) && near(bounds.y, 0) && near(bounds.w, 1672 * scale));
        else assert(bounds.h == canvas_h && bounds.w > 1672 * scale);
    }
    /* Menus without the board show the table alone, and no shadow of a board. */
    screen(1920, 1080); draw_menu_background();
    assert(count == 1 && drawn[0] == SCENE);
    /* Wider than the picture: the table fades to black on both sides. */
    screen(5120, 1080); assert(draw_menu_scene(menu_board));
    assert(shades == 2 && at[0].x > 0 && near(at[0].x + at[0].w / 2, canvas_w / 2));
    assert(shade_from == at[0].x && shade_to > shade_from && shade_to < at[2].x);
    menu_scene_release();
    assert(!alive && !moving && !menu_scene && !menu_board && !menu_board_plain && !menu_board_shade);

    /* One picture missing or unusable: nothing leaks and every menu is as before. */
    for (int kind = SCENE; kind <= SHADE; kind++) for (int unusable = 0; unusable < 2; unusable++) {
        missing = unusable ? 0 : kind; broken = unusable ? kind : 0;
        menu_scene_load();
        assert(!menu_scene && !menu_board && !menu_board_plain && !menu_board_shade && !alive && !surfaces_alive && !moving);
        screen(1280, 800); assert(!draw_menu_scene(menu_board) && !count && !black && !moved);
        draw_menu_background();
        SDL_FRect bounds = main_menu_bounds();
        assert(black == 1 && count == 1 && drawn[0] == 9 && near(at[0].w, canvas_w) && at[0].y > 0);
        assert(near(bounds.x, at[0].x) && near(bounds.y, at[0].y) && near(bounds.w, at[0].w) && near(bounds.h, at[0].h));
    }
    puts("PASS: the table fills every screen, and a missing picture brings back the old menu");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-menu-scene-') as temp:
    c = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    c.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-lm', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
