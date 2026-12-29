"""Modern frames keep all four sides on displays below 900 lines.

Compiles the production fill() and outline() against a small rasterizer. Like
SDL's renderers it lights a pixel when the pixel's centre lies inside the
scaled rectangle, so a side thinner than a pixel can miss every centre.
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
#include <stdio.h>
#include <string.h>
typedef unsigned char Uint8;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { Uint8 r, g, b, a; } SDL_Color;
typedef struct { int unused; } SDL_Renderer;
static SDL_Renderer* renderer;
static float density;
enum { W = 260, H = 200 };
static Uint8 lit[H][W];
static int native_frames;
static SDL_Color drawn;
static bool SDL_SetRenderDrawColor(SDL_Renderer* unused, Uint8 r, Uint8 g, Uint8 b, Uint8 a)
{ (void)unused; drawn = (SDL_Color){r, g, b, a}; return true; }
static bool SDL_RenderFillRect(SDL_Renderer* unused, const SDL_FRect* r)
{
    (void)unused;
    assert(drawn.r == 1 && drawn.g == 2 && drawn.b == 3 && drawn.a == 4);
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            float cx = (x + .5f) / density, cy = (y + .5f) / density;
            if (cx >= r->x && cx < r->x + r->w && cy >= r->y && cy < r->y + r->h) lit[y][x]++;
        }
    return true;
}
/* SDL draws one-unit sides, the right and bottom ones inside the rectangle. */
static bool SDL_RenderRect(SDL_Renderer* unused, const SDL_FRect* r)
{
    native_frames++;
    SDL_FRect sides[] = {{r->x, r->y, r->w, 1}, {r->x, r->y + r->h - 1, r->w, 1},
        {r->x, r->y + 1, 1, r->h - 2}, {r->x + r->w - 1, r->y + 1, 1, r->h - 2}};
    for (int i = 0; i < 4; i++) SDL_RenderFillRect(unused, &sides[i]);
    return true;
}
""" + function('fill') + function('outline') + r"""
/* The lit pixels are exactly the border, one pixel wide, of the block of
 * pixels the frame covers: no side missing, doubled, open at a corner or
 * outside the frame. */
static bool whole(SDL_FRect r)
{
    int x0 = W, y0 = H, x1 = -1, y1 = -1;
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            float cx = (x + .5f) / density, cy = (y + .5f) / density;
            if (cx < r.x || cx >= r.x + r.w || cy < r.y || cy >= r.y + r.h) continue;
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
        }
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            bool inside = x >= x0 && x <= x1 && y >= y0 && y <= y1;
            bool border = inside && (x == x0 || x == x1 || y == y0 || y == y1);
            if (lit[y][x] != border) return false;
        }
    return true;
}

int main(void)
{
    static const int lines[] = {450, 600, 720, 768, 800, 899, 900};
    SDL_Color color = {1, 2, 3, 4};
    int broken = 0, frames = 0;
    for (int i = 0; i < 7; i++) {
        density = lines[i] / 900.0f;
        int lost = 0;
        for (int n = 0; n < 240; n++) {
            /* Whole and fractional positions and sizes. */
            float part = n % 2 ? 0 : (n * 37 % 100 + .37f) / 100;
            SDL_FRect r = {3 + n % 23 + part, 4 + n % 19 + part * .7f,
                24 + n * 7 % 130 + part * .3f, 22 + n * 11 % 90 + part * .9f};
            memset(lit, 0, sizeof(lit));
            outline(r, color);
            lost += !whole(r);
            frames++;
        }
        if (lost) printf("%d lines: %d of 240 frames are not whole\n", lines[i], lost);
        broken += lost;
    }
    /* From 900 lines on, SDL's own frame is used as before. */
    assert(native_frames == 240);
    density = 1.2f;
    outline((SDL_FRect){10, 10, 50, 40}, color);
    assert(native_frames == 241);
    /* A frame smaller than two sides stays inside itself. */
    density = .5f;
    memset(lit, 0, sizeof(lit));
    outline((SDL_FRect){10, 10, 20, 2}, color);
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) assert(!lit[y][x] || (y == 5 && x >= 5 && x < 15));
    if (broken) return 1;
    printf("PASS: %d frames keep four one-pixel sides\n", frames);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-frame-sides-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
        str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
