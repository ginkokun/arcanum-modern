"""Modern frames and rules stay whole on displays below 900 lines.

Compiles the production drawing functions against a small rasterizer with
SDL's two ways of turning a scaled rectangle into pixels: GPU renderers light
the pixels whose centres it covers, the software renderer truncates position
and size. A side thinner than a pixel can vanish in both; one of 0.9999999
pixel always vanishes in the second.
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
    found = re.findall(r'^static (?:void|SDL_FPoint|SDL_Rect) ' + name + r'\([^;{]*\)\n\{.*?^\}\n', source, re.S | re.M)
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
typedef struct { int x, y, w, h; } SDL_Rect;
typedef struct { float x, y; } SDL_FPoint;
typedef int SDL_RendererLogicalPresentation;
typedef struct { Uint8 r, g, b, a; } SDL_Color;
typedef struct { int unused; } SDL_Renderer;
static SDL_Renderer* renderer;
static float density;
enum { W = 1600, H = 899 };
static Uint8 lit[H][W];
static int width, height, native_frames, native_lines;
static bool truncates;
static int canvas_w, canvas_h;
static SDL_FRect shown;
static SDL_Color drawn;
static bool SDL_SetRenderDrawColor(SDL_Renderer* unused, Uint8 r, Uint8 g, Uint8 b, Uint8 a)
{ (void)unused; drawn = (SDL_Color){r, g, b, a}; return true; }
static float scale_x(void) { return shown.w / canvas_w; }
static float scale_y(void) { return shown.h / canvas_h; }
static bool SDL_GetRenderLogicalPresentation(SDL_Renderer* unused, int* w, int* h, SDL_RendererLogicalPresentation* mode)
{ (void)unused; *w = canvas_w; *h = canvas_h; *mode = 0; return true; }
static bool SDL_GetRenderLogicalPresentationRect(SDL_Renderer* unused, SDL_FRect* rect)
{ (void)unused; *rect = shown; return true; }
static bool SDL_RenderFillRect(SDL_Renderer* unused, const SDL_FRect* r)
{
    (void)unused;
    assert(drawn.r == 1 && drawn.g == 2 && drawn.b == 3 && drawn.a == 4);
    float x = r->x * scale_x() + floorf(shown.x), y = r->y * scale_y() + floorf(shown.y), w = r->w * scale_x(), h = r->h * scale_y();
    int x0 = truncates ? (int)x : (int)ceilf(x - .5f), y0 = truncates ? (int)y : (int)ceilf(y - .5f);
    int x1 = truncates ? x0 + (int)w : (int)ceilf(x + w - .5f), y1 = truncates ? y0 + (int)h : (int)ceilf(y + h - .5f);
    for (int j = y0; j < y1; j++)
        for (int i = x0; i < x1; i++) if (i >= 0 && j >= 0 && i < width && j < height) lit[j][i]++;
    return true;
}
static bool SDL_RenderRect(SDL_Renderer* unused, const SDL_FRect* r)
{ (void)unused; (void)r; native_frames++; return true; }
static bool SDL_RenderLine(SDL_Renderer* unused, float x, float y, float x2, float y2)
{ (void)unused; (void)x; (void)y; (void)x2; (void)y2; native_lines++; return true; }
""" + ''.join(map(function, ('fill', 'canvas_scale', 'covered_pixels', 'pixel_bar', 'outline', 'rule'))) + r"""
/* As the UI does: a canvas 900 units high, cut to whole units and letterboxed
 * by SDL_SetRenderLogicalPresentation. */
static void display(int w, int h)
{
    width = w; height = h;
    density = h / 900.0f < .5f ? .5f : h / 900.0f;
    canvas_w = (int)(w / density); canvas_h = (int)(h / density);
    float wanted = (float)canvas_w / canvas_h, real = (float)w / h;
    shown = (SDL_FRect){0, 0, w, h};
    if (fabsf(wanted - real) < .0001f) return;
    if (wanted > real) { shown.h = floorf(canvas_h * ((float)w / canvas_w)); shown.y = (h - shown.h) / 2; }
    else { shown.w = floorf(canvas_w * ((float)h / canvas_h)); shown.x = (w - shown.w) / 2; }
}
/* An edge lies where a GPU renderer puts the edge of a filled rectangle. An
 * edge exactly between two pixels may round either way. The software renderer
 * truncates fills, so there only the distance is limited. */
static bool on_edge(int pixel, float edge)
{
    if (truncates) return fabsf(pixel - edge) < 1.01f;
    return pixel == (int)ceilf(edge - .49f) || pixel == (int)ceilf(edge - .51f);
}
/* Lit pixels are exactly the one-pixel border of the block a fill of r covers
 * (or, for a rule, one row): nothing missing, doubled, shifted, open at a
 * corner or drawn twice. */
static bool whole(SDL_FRect r, bool is_rule)
{
    r = (SDL_FRect){floorf(shown.x) + r.x * scale_x(), floorf(shown.y) + r.y * scale_y(), r.w * scale_x(), r.h * scale_y()};
    int x0 = W, y0 = H, x1 = -1, y1 = -1;
    int left = (int)(r.x) - 4, top = (int)(r.y) - 4;
    int right = left + (int)(r.w) + 10, bottom = top + (int)(r.h) + 10;
    if (left < 0) left = 0;
    if (top < 0) top = 0;
    if (right > width) right = width;
    if (bottom > height) bottom = height;
    for (int y = top; y < bottom; y++)
        for (int x = left; x < right; x++) {
            if (!lit[y][x]) continue;
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
        }
    if (x1 < 0 || (is_rule && y0 != y1)) return false;
    if (!on_edge(x0, r.x) || !on_edge(y0, r.y) || !on_edge(x1 + 1, r.x + r.w)) return false;
    if (!is_rule && !on_edge(y1 + 1, r.y + r.h)) return false;
    for (int y = y0; y <= y1; y++)
        for (int x = x0; x <= x1; x++)
            if (lit[y][x] != (x == x0 || x == x1 || y == y0 || y == y1)) return false;
    return true;
}

int main(void)
{
    static const int sizes[][2] = {{640, 450}, {640, 480}, {1024, 600}, {1138, 640}, {1280, 720}, {1024, 768},
        {1360, 768}, {1366, 768}, {1280, 800}, {1440, 810}, {1600, 850}, {1280, 854}, {1594, 897}, {1279, 899},
        {1280, 601}}; /* the last one has half-pixel margins */
    SDL_Color color = {1, 2, 3, 4};
    int broken = 0, drawings = 0;
    for (int i = 0; i < 30; i++) {
        display(sizes[i / 2][0], sizes[i / 2][1]);
        truncates = i % 2;
        int frames = 0, rules = 0;
        for (int n = 0; n < 120; n++) {
            /* Whole and fractional positions and sizes, across the screen. */
            float part = n % 2 ? 0 : (n * 37 % 100 + .37f) / 100;
            SDL_FRect r = {3 + n * 97 % (int)(width / density - 140) + part, 4 + n * 71 % (int)(height / density - 100) + part * .7f,
                24 + n * 7 % 90 + part * .3f, 22 + n * 11 % 60 + part * .9f};
            memset(lit, 0, sizeof(lit));
            outline(r, color);
            frames += !whole(r, false);
            memset(lit, 0, sizeof(lit));
            rule(r.x, r.y, r.w, color);
            rules += !whole((SDL_FRect){r.x, r.y, r.w, 1 / density}, true);
            drawings += 2;
        }
        if (frames || rules) printf("%dx%d %s: %d of 120 frames, %d of 120 rules are not whole\n", width, height,
            truncates ? "software" : "GPU", frames, rules);
        broken += frames + rules;
    }
    /* A frame of a few pixels is drawn once and stays inside itself. */
    display(1280, 720);
    for (int n = 0; n < 40; n++) {
        SDL_FRect r = {10, 10, n % 8 * .7f, n / 8 * .9f};
        memset(lit, 0, sizeof(lit));
        outline(r, color);
        for (int y = 0; y < 20; y++)
            for (int x = 0; x < 20; x++)
                assert(lit[y][x] <= (x >= 8 && y >= 8 && x + .5f < (r.x + r.w) * density + .01f && y + .5f < (r.y + r.h) * density + .01f));
    }
    /* From 900 lines on, SDL's own frame and line are used as before. */
    assert(!native_frames && !native_lines);
    for (int h = 900; h <= 1080; h += 180) {
        display(1600, h);
        outline((SDL_FRect){10, 10, 50, 40}, color);
        rule(10, 10, 50, color);
    }
    assert(native_frames == 2 && native_lines == 2);
    if (broken) return 1;
    printf("PASS: %d frames and rules stay whole\n", drawings);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-frame-sides-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
        str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
