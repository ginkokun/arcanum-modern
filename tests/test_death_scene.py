"""The living death screen: it fills the screen, moves by the clock, and holds what stands.

Compiles the production code against a recorder of SDL and feeds it the real pictures.
"""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]

slide = (root / 'source/src/ui/slide_ui.c').read_text(encoding='utf-8')
# One line decides that the grave lives; the still picture stays behind it for a missing file.
assert slide.count('modern_death_scene_load(') == 1
assert slide.index('slide_ui_native_moves = grave && modern_death_scene_ready();') < slide.index('SDL_LoadPNG("modern-ui/death-background.png")')
assert '(Uint64)elapsed) || slide_ui_native_moves) {' in slide and slide.count('modern_death_scene_release();') == 2
package = (root / 'tools/package-windows.py').read_text(encoding='utf-8')
# Nobody waits for it in the dark: the pictures are read from the death on, and the scene is
# loaded before the screen gets dark, for the default grave only. What nobody used is let go.
start = slide[slide.index('void slide_ui_start(int type)\n{'):slide.index('void slide_ui_prepare(int type)\n{')]
assert start.index('type == SLIDE_UI_TYPE_DEATH && slide_ui_queue_size > 0 && slide_ui_queue[0] == 0') < start.index('modern_death_scene_load(renderer);') < start.index('slide_ui_fade_out();') < start.index('modern_death_scene_release();')
show = slide[slide.index('bool slide_ui_do_slide(tig_window_handle_t window_handle, int slide)\n{'):]
assert show.index('tig_window_display();') < show.index('if (native) tig_video_set_slide_overlay(slide_ui_draw_native);') < show.index('slide_ui_fade_in();')
# Its fades keep their time on a computer that is slow to draw it; all others are as before.
assert slide.count('TIG_FADE_ON_TIME') == slide.count('slide_ui_native_moves ? TIG_FADE_ON_TIME : 0;') + slide.count('slide_ui_native_moves ? FADE_IN | TIG_FADE_ON_TIME : FADE_IN;') == 2
def ui(name):
    return (root / 'source/src/ui' / name).read_text(encoding='utf-8')
assert 'void end_death(void)\n{\n    modern_death_scene_prepare();\n' in ui('tb_ui.c')
load = ui('anim_ui.c')
assert 'modern_death_scene_release();' in load[load.index('bool anim_ui_load('):load.index('void anim_ui_event_add(')]
assert '{ "Slide-UI", NULL, modern_death_scene_release, slide_ui_mod_load, slide_ui_mod_unload, modern_death_scene_release,' in ui('gameuilib.c')
# The two functions that choose and draw the slide are compiled below.
native = slide[slide.index('static void slide_ui_draw_native('):slide.index('/**\n * Called when a module is being loaded.')]
for name in ('sky', 'leaves', 'scene', 'front'):
    assert f"'death-{name}.png'" in package, name

header = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDLCALL
#define SDL_min(a, b) (((a) < (b)) ? (a) : (b))
#define SDL_max(a, b) (((a) > (b)) ? (a) : (b))
#define SDL_clamp(x, a, b) (((x) < (a)) ? (a) : (((x) > (b)) ? (b) : (x)))
#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
#define SDL_zerop(p) memset((p), 0, sizeof(*(p)))
#define SDL_memcpy memcpy
#define SDL_qsort qsort
#define SDL_strcmp strcmp
#define SDL_Log(...) ((void)0)
#define SDL_SOFTWARE_RENDERER "software"
typedef uint8_t Uint8;
typedef uint64_t Uint64;
typedef struct { float x, y; } SDL_FPoint;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { int x, y, w, h; } SDL_Rect;
typedef struct { float r, g, b, a; } SDL_FColor;
typedef struct { SDL_FPoint position; SDL_FColor color; SDL_FPoint tex_coord; } SDL_Vertex;
typedef enum { SDL_BLENDMODE_NONE, SDL_BLENDMODE_BLEND, SDL_BLENDMODE_BLEND_PREMULTIPLIED, SDL_BLENDMODE_MOD } SDL_BlendMode;
typedef enum { SDL_SCALEMODE_NEAREST, SDL_SCALEMODE_LINEAR } SDL_ScaleMode;
typedef enum { SDL_PIXELFORMAT_RGBA32 = 1 } SDL_PixelFormat;
typedef enum { SDL_TEXTUREACCESS_STATIC, SDL_TEXTUREACCESS_STREAMING } SDL_TextureAccess;
typedef struct { int w, h, pitch; void* pixels; } SDL_Surface;
typedef struct { int w, h; SDL_BlendMode blend; SDL_ScaleMode scale; float light; } SDL_Texture;
typedef struct { int unused; } SDL_Renderer;
typedef struct SDL_Thread SDL_Thread;
typedef int (SDLCALL *SDL_ThreadFunction)(void* data);
SDL_Thread* SDL_CreateThread(SDL_ThreadFunction run, const char* name, void* data);
void SDL_WaitThread(SDL_Thread* thread, int* status);
typedef enum { SDL_LOGICAL_PRESENTATION_DISABLED, SDL_LOGICAL_PRESENTATION_LETTERBOX } SDL_RendererLogicalPresentation;
const char* SDL_GetError(void);
const char* SDL_GetRendererName(SDL_Renderer* renderer);
bool SDL_GetRenderOutputSize(SDL_Renderer* renderer, int* w, int* h);
bool SDL_GetRenderLogicalPresentation(SDL_Renderer* renderer, int* w, int* h, SDL_RendererLogicalPresentation* mode);
bool SDL_SetRenderLogicalPresentation(SDL_Renderer* renderer, int w, int h, SDL_RendererLogicalPresentation mode);
bool SDL_SetRenderDrawColor(SDL_Renderer* renderer, Uint8 r, Uint8 g, Uint8 b, Uint8 a);
bool SDL_RenderFillRect(SDL_Renderer* renderer, const SDL_FRect* rect);
SDL_Surface* SDL_LoadPNG(const char* path);
SDL_Surface* SDL_ConvertSurface(SDL_Surface* surface, SDL_PixelFormat format);
void SDL_DestroySurface(SDL_Surface* surface);
bool SDL_PremultiplySurfaceAlpha(SDL_Surface* surface, bool linear);
SDL_Texture* SDL_CreateTexture(SDL_Renderer* renderer, SDL_PixelFormat format, SDL_TextureAccess access, int w, int h);
SDL_Texture* SDL_CreateTextureFromSurface(SDL_Renderer* renderer, SDL_Surface* surface);
void SDL_DestroyTexture(SDL_Texture* texture);
bool SDL_UpdateTexture(SDL_Texture* texture, const SDL_Rect* rect, const void* pixels, int pitch);
bool SDL_SetTextureScaleMode(SDL_Texture* texture, SDL_ScaleMode mode);
bool SDL_SetTextureBlendMode(SDL_Texture* texture, SDL_BlendMode mode);
bool SDL_SetTextureColorModFloat(SDL_Texture* texture, float r, float g, float b);
bool SDL_GetRenderDrawBlendMode(SDL_Renderer* renderer, SDL_BlendMode* mode);
bool SDL_SetRenderDrawBlendMode(SDL_Renderer* renderer, SDL_BlendMode mode);
bool SDL_RenderTexture(SDL_Renderer* renderer, SDL_Texture* texture, const SDL_FRect* from, const SDL_FRect* to);
bool SDL_RenderGeometry(SDL_Renderer* renderer, SDL_Texture* texture, const SDL_Vertex* v, int count, const int* order, int used);
bool SDL_FlushRenderer(SDL_Renderer* renderer);
Uint64 SDL_GetTicks(void);
"""

code = r"""
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wunused-but-set-variable"
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#include <stb_image.h>
#pragma GCC diagnostic pop
#include "ui/modern_death_scene.c"

static SDL_Renderer screen;
static int threads, no_thread, surfaces, textures, created, fail_at, calls, flushed;
static const char *missing, *wrong, *driver = "opengl";
static int logical_w = 800, logical_h = 600, said, asked;
static SDL_RendererLogicalPresentation logical_mode = SDL_LOGICAL_PRESENTATION_LETTERBOX;
static Uint64 ticks;
static SDL_BlendMode draw_blend = SDL_BLENDMODE_BLEND;
/* What was drawn, in order. */
static struct { SDL_Texture* texture; SDL_FRect from, to; float light; bool shapes; } drawn[64];
static SDL_Vertex leaf_mesh[CORNERS], grass[MAX_VERTICES], sides[12];
static int grass_count;

SDL_Surface* SDL_LoadPNG(const char* path)
{
    char full[1024];
    int channels;
    assert(!strncmp(path, "modern-ui/death-", 16));
    if (missing && strstr(path, missing)) return NULL;
    snprintf(full, sizeof(full), GAME "/%s", path);
    SDL_Surface* surface = calloc(1, sizeof(*surface));
    surface->pixels = stbi_load(full, &surface->w, &surface->h, &channels, 4);
    assert(surface->pixels);
    surface->pitch = surface->w * 4;
    if (wrong && strstr(path, wrong)) surface->h--;
    surfaces++;
    return surface;
}
SDL_Surface* SDL_ConvertSurface(SDL_Surface* from, SDL_PixelFormat format)
{
    assert(format == SDL_PIXELFORMAT_RGBA32);
    SDL_Surface* surface = malloc(sizeof(*surface));
    *surface = *from;
    surface->pixels = malloc((size_t)from->pitch * from->h);
    memcpy(surface->pixels, from->pixels, (size_t)from->pitch * from->h);
    surfaces++;
    return surface;
}
void SDL_DestroySurface(SDL_Surface* s) { if (s) { surfaces--; free(s->pixels); free(s); } }
bool SDL_PremultiplySurfaceAlpha(SDL_Surface* s, bool linear)
{
    Uint8* p = s->pixels;
    assert(!linear);
    for (int i = 0; i < s->w * s->h; i++) for (int c = 0; c < 3; c++) p[i * 4 + c] = p[i * 4 + c] * p[i * 4 + 3] / 255;
    return true;
}
SDL_Texture* SDL_CreateTexture(SDL_Renderer* r, SDL_PixelFormat format, SDL_TextureAccess access, int w, int h)
{
    (void)access; assert(r == &screen && format == SDL_PIXELFORMAT_RGBA32 && w > 0 && h > 0);
    if (++created == fail_at) return NULL;
    SDL_Texture* t = calloc(1, sizeof(*t));
    t->w = w; t->h = h; t->light = 1; textures++;
    return t;
}
SDL_Texture* SDL_CreateTextureFromSurface(SDL_Renderer* r, SDL_Surface* s) { return SDL_CreateTexture(r, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, s->w, s->h); }
void SDL_DestroyTexture(SDL_Texture* t) { if (t) { textures--; free(t); } }
bool SDL_UpdateTexture(SDL_Texture* t, const SDL_Rect* rect, const void* pixels, int pitch)
{
    const Uint8* p = pixels;
    assert(t && !rect && pitch == t->w * 4);
    /* A colour multiplied by its cover is never above it. */
    for (int i = 0; i < t->w * t->h; i++) for (int c = 0; c < 3; c++) assert(p[i * 4 + c] <= p[i * 4 + 3]);
    return true;
}
bool SDL_SetTextureScaleMode(SDL_Texture* t, SDL_ScaleMode m) { t->scale = m; return true; }
bool SDL_SetTextureBlendMode(SDL_Texture* t, SDL_BlendMode m) { t->blend = m; return true; }
bool SDL_SetTextureColorModFloat(SDL_Texture* t, float r, float g, float b) { assert(r >= 0 && r <= 1 && r == g && g == b); t->light = r; return true; }
bool SDL_GetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode* m) { (void)r; *m = draw_blend; return true; }
bool SDL_SetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode m) { (void)r; draw_blend = m; return true; }
Uint64 SDL_GetTicks(void) { return ticks; }
/* The work is done as late as a real thread may do it, so using it before the wait would show. */
struct SDL_Thread { SDL_ThreadFunction run; void* data; };
SDL_Thread* SDL_CreateThread(SDL_ThreadFunction run, const char* name, void* data)
{
    assert(name);
    if (no_thread) return NULL;
    SDL_Thread* thread = malloc(sizeof(*thread));
    thread->run = run; thread->data = data; threads++;
    return thread;
}
void SDL_WaitThread(SDL_Thread* thread, int* status)
{
    int result = -1;
    if (thread) { result = thread->run(thread->data); free(thread); threads--; }
    if (status) *status = result;
}
const char* SDL_GetError(void) { return "no memory"; }
const char* SDL_GetRendererName(SDL_Renderer* r) { assert(r == &screen); return driver; }
bool SDL_GetRenderOutputSize(SDL_Renderer* r, int* w, int* h) { (void)r; *w = 2560; *h = 1080; return true; }
bool SDL_GetRenderLogicalPresentation(SDL_Renderer* r, int* w, int* h, SDL_RendererLogicalPresentation* m) { (void)r; *w = logical_w; *h = logical_h; *m = logical_mode; return true; }
bool SDL_SetRenderLogicalPresentation(SDL_Renderer* r, int w, int h, SDL_RendererLogicalPresentation m) { (void)r; logical_w = w; logical_h = h; logical_mode = m; return true; }
bool SDL_SetRenderDrawColor(SDL_Renderer* r, Uint8 red, Uint8 g, Uint8 b, Uint8 a) { (void)r; assert(!red && !g && !b && a == 255); return true; }
bool SDL_RenderFillRect(SDL_Renderer* r, const SDL_FRect* rect) { (void)r; assert(!rect && !calls); return true; }
bool SDL_RenderTexture(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* from, const SDL_FRect* to)
{
    assert(r == &screen && t && to && t->scale == SDL_SCALEMODE_LINEAR && calls < 64);
    if (from) assert(from->x >= 0 && from->y >= 0 && from->x + from->w <= t->w && from->y + from->h <= t->h);
    drawn[calls].texture = t; drawn[calls].from = from ? *from : (SDL_FRect) { 0, 0, t->w, t->h };
    drawn[calls].to = *to; drawn[calls].light = t->light; drawn[calls++].shapes = false;
    return true;
}
bool SDL_RenderGeometry(SDL_Renderer* r, SDL_Texture* t, const SDL_Vertex* v, int count, const int* order, int used)
{
    assert(r == &screen && count > 0 && used > 0 && used % 3 == 0 && calls < 64);
    if (!t) assert(draw_blend == SDL_BLENDMODE_BLEND);
    for (int i = 0; i < used; i++) assert(order[i] >= 0 && order[i] < count);
    for (int i = 0; i < count; i++) {
        SDL_FColor c = v[i].color;
        assert(isfinite(v[i].position.x) && isfinite(v[i].position.y));
        assert(c.r >= 0 && c.r <= 1 && c.g >= 0 && c.g <= 1 && c.b >= 0 && c.b <= 1 && c.a >= 0 && c.a <= 1);
        assert(v[i].tex_coord.x >= 0 && v[i].tex_coord.x <= 1 && v[i].tex_coord.y >= 0 && v[i].tex_coord.y <= 1);
    }
    if (t == leaves) { assert(count == CORNERS); memcpy(leaf_mesh, v, sizeof(leaf_mesh)); }
    if (t == profile) { assert(grass_count + count <= MAX_VERTICES); memcpy(grass + grass_count, v, count * sizeof(*v)); grass_count += count; }
    if (!t) { assert(count == 12); memcpy(sides, v, sizeof(sides)); }
    drawn[calls].texture = t; drawn[calls++].shapes = true;
    return true;
}
bool SDL_FlushRenderer(SDL_Renderer* r) { assert(r == &screen); flushed = calls; return true; }

/* What slide_ui.c needs from the rest of the game. */
enum { TIG_OK, SLIDE_UI_TYPE_DEATH, SLIDE_UI_TYPE_END_GAME };
typedef struct ModernSubtitles ModernSubtitles;
static ModernSubtitles* slide_ui_subtitles;
static int slide_ui_type, slide_ui_native_width, slide_ui_native_height;
static SDL_Texture* slide_ui_native_texture;
static bool slide_ui_native_moves;
static int tig_video_renderer_get(SDL_Renderer** r) { *r = &screen; return TIG_OK; }
static const char* gamelib_loaded_module_name_get(void) { return "Arcanum"; }
static SDL_Surface* modern_hd_slide_load(const char* module, const char* path, int w, int h) { (void)module; (void)path; (void)w; (void)h; asked++; return NULL; }
static void modern_subtitles_draw(ModernSubtitles* subtitles, SDL_Renderer* r) { (void)subtitles; (void)r; assert(logical_w == 800 && logical_h == 600 && logical_mode == SDL_LOGICAL_PRESENTATION_LETTERBOX); said++; }
@@NATIVE@@
static void draw(int width, int height)
{
    calls = grass_count = 0;
    modern_death_scene_draw(&screen, width, height);
    assert(!vertex_count && !index_count && textures == 8);
}
static bool covers(SDL_FRect r, float width, float height)
{
    return r.x <= .01f && r.y <= .01f && r.x + r.w >= width - .01f && r.y + r.h >= height - .01f;
}
static bool load(void)
{
    created = calls = grass_count = flushed = 0;
    modern_death_scene_load(&screen);
    /* The renderer has drawn everything once. */
    assert(!modern_death_scene_ready() || (flushed == calls && calls > 9));
    assert(!surfaces && !threads && textures == (modern_death_scene_ready() ? 8 : 0));
    return modern_death_scene_ready();
}
static void check_absent(void)
{
    assert(!load());
    calls = 0; modern_death_scene_draw(&screen, 1280, 800); assert(!calls);
    modern_death_scene_release();
}

int main(void)
{
    /* A picture is missing or has another size, or there is no memory for a texture: the caller
     * shows the still picture and nothing is left behind. */
    static const char* names[] = { "sky", "leaves", "scene", "front" };
    for (int i = 0; i < 4; i++) {
        missing = names[i]; check_absent(); missing = NULL;
        wrong = names[i]; check_absent(); wrong = NULL;
    }
    for (fail_at = 1; fail_at <= 8; fail_at++) check_absent();
    fail_at = 0;
    driver = SDL_SOFTWARE_RENDERER; check_absent(); driver = "opengl";
    /* Without a thread the scene is set up at once. */
    no_thread = 1;
    modern_death_scene_prepare();
    assert(load());
    modern_death_scene_release();
    no_thread = 0;
    /* Prepared, but not shown: the software renderer, or a death that was undone by loading a game. */
    modern_death_scene_prepare();
    driver = SDL_SOFTWARE_RENDERER; check_absent(); driver = "opengl";
    modern_death_scene_prepare();
    modern_death_scene_prepare();
    assert(threads == 1 && !surfaces);
    modern_death_scene_release();
    assert(!threads && !surfaces && !textures && !modern_death_scene_ready());

    /* The slide: without one of the pictures the still one, whole and in the middle, as before. */
    slide_ui_type = SLIDE_UI_TYPE_DEATH;
    missing = "scene";
    assert(!load() && slide_ui_load_native(0, "grave.bmp", 800, 600) && !slide_ui_native_moves && textures == 1 && !surfaces);
    calls = 0; slide_ui_draw_native(&screen);
    assert(calls == 1 && said == 1 && drawn[0].texture == slide_ui_native_texture);
    assert(fabsf(drawn[0].to.h - 1080) < .01f && fabsf(drawn[0].to.x + drawn[0].to.w / 2 - 1280) < .01f);
    SDL_DestroyTexture(slide_ui_native_texture); slide_ui_native_texture = NULL; missing = NULL;
    /* With all of them the scene, under the subtitles. */
    assert(load() && slide_ui_load_native(0, "grave.bmp", 800, 600) && slide_ui_native_moves && !slide_ui_native_texture && textures == 8 && !asked);
    calls = grass_count = 0; slide_ui_draw_native(&screen);
    assert(calls > 9 && said == 2 && drawn[0].texture == sky);
    modern_death_scene_release(); slide_ui_native_moves = false;
    /* Any other slide never. */
    assert(!slide_ui_load_native(7, "story.bmp", 800, 600) && asked == 1);
    slide_ui_type = SLIDE_UI_TYPE_END_GAME;
    assert(!slide_ui_load_native(0, "end.bmp", 800, 600) && asked == 2 && !slide_ui_native_moves && !textures);

    /* The game may have run for weeks. */
    ticks = 40 * 86400000ULL + 12345;
    modern_death_scene_prepare();
    assert(threads == 1 && load());
    /* The wind has blown before, and waits while the screen gets dark: the first frame has little to catch up. */
    double before = moved;
    assert(before > 60);
    ticks += 1200;
    draw(1280, 800);
    assert(fabs(moved - before) < .001 && fabs(started + ticks / 1000.0 - before) < .001);
    assert(branch_count == 89 && branch_count <= MAX_BRANCHES && stalk_count == MAX_STALKS);
    assert(blade_count > 2000 && blade_count < MAX_BLADES && leaf_index_count > 10000);
    for (int i = 0; i < branch_count; i++) assert(branches[i].parent < i && isfinite(branches[i].x[JOINTS - 1]));
    for (int i = 1; i < blade_count; i++) assert(blades[i].y >= blades[i - 1].y);
    for (int i = 1; i < stalk_count; i++) assert(stalks[i].y[0] >= stalks[i - 1].y[0]);

    /* Layers from far to near, and nothing the renderer had is changed. */
    SDL_Texture* order[] = { sky, clouds, leaves, scene, far_mist, front, near_mist, front, front };
    draw_blend = SDL_BLENDMODE_NONE;
    draw(1920, 1080);
    for (int i = 0; i < (int)SDL_arraysize(order); i++) assert(drawn[i].texture == order[i]);
    assert(sky->blend == SDL_BLENDMODE_NONE && clouds->blend == SDL_BLENDMODE_MOD && leaves->blend == SDL_BLENDMODE_BLEND_PREMULTIPLIED);
    assert(!drawn[5].shapes && !drawn[7].shapes && drawn[8].shapes && drawn[5].light == drawn[3].light && drawn[7].light == drawn[3].light);
    assert(draw_blend == SDL_BLENDMODE_NONE);
    /* The parts drawn again over the mist lie exactly on the scene. */
    for (int i = 5; i <= 7; i += 2) {
        float s = drawn[3].to.w / SCENE_W, y = i == 5 ? 200 : 290;
        assert(fabsf(drawn[i].to.x - drawn[3].to.x) < .01f && fabsf(drawn[i].to.w - drawn[3].to.w) < .01f);
        assert(fabsf(drawn[i].to.y - drawn[3].to.y - y * s) < .01f && fabsf(drawn[i].to.h - drawn[i].from.h * s) < .01f);
    }

    /* No bars from 4:3 to 21:9, the grave in the middle; on wider screens black on both sides. */
    static const int sizes[][2] = { { 800, 600 }, { 1280, 800 }, { 1920, 1080 }, { 2560, 1080 }, { 3440, 1440 }, { 3840, 2160 }, { 600, 1200 }, { 1, 1 } };
    for (int i = 0; i < (int)SDL_arraysize(sizes); i++) {
        float w = sizes[i][0], h = sizes[i][1];
        draw(sizes[i][0], sizes[i][1]);
        assert(covers(drawn[3].to, w, h) && drawn[calls - 1].texture != NULL);
        assert(fabsf(drawn[3].to.x + drawn[3].to.w / 2 - w / 2) < .01f);
        assert(fabsf(drawn[3].to.w / drawn[3].to.h - (float)SCENE_W / SCENE_H) < .001f && drawn[3].to.h <= h * 1.0601f);
    }
    draw(5120, 1440);
    assert(!drawn[calls - 1].texture && drawn[3].to.x > 0 && draw_blend == SDL_BLENDMODE_NONE);
    assert(sides[0].position.x < 0 && fabsf(sides[2].position.x - drawn[3].to.x) < .01f && sides[4].position.x > sides[2].position.x);
    assert(sides[6].position.x > 5120 && fabsf(sides[8].position.x - drawn[3].to.x - drawn[3].to.w) < .01f);
    for (int i = 0; i < 12; i++) assert(sides[i].color.a == (i % 6 < 4 ? 1 : 0) && sides[i].color.r == 0);
    calls = 0; modern_death_scene_draw(&screen, 0, 0); assert(!calls);

    /* What stands is held: beside a trunk, the spade and the board no leaf moves. The rest
     * moves visibly but never far, and every blade stays on its root. */
    static SDL_Vertex first_leaves[CORNERS], first_grass[MAX_VERTICES];
    static float reach[CORNERS];
    draw(SCENE_W, SCENE_H);
    memcpy(first_leaves, leaf_mesh, sizeof(first_leaves)); memcpy(first_grass, grass, sizeof(first_grass));
    float tips = 0;
    for (int frame = 0; frame < 240; frame++) {
        ticks += 50;
        draw(SCENE_W, SCENE_H);
        assert(grass_count == blade_count * (BLADE_PARTS + 1) * 2);
        for (int i = 0; i < CORNERS; i++) {
            SDL_FPoint p = leaf_mesh[i].position;
            float away = hypotf(p.x - (corners[i].x - SCENE_LEFT), p.y - corners[i].y);
            assert(corners[i].loose > 0 ? away < 45 : away < .001f);
            reach[i] = SDL_max(reach[i], hypotf(p.x - first_leaves[i].position.x, p.y - first_leaves[i].position.y));
        }
        for (int i = 0; i < blade_count; i++) {
            const SDL_Vertex *a = &grass[i * (BLADE_PARTS + 1) * 2], *b = &first_grass[i * (BLADE_PARTS + 1) * 2], *tip = a + BLADE_PARTS * 2;
            assert(hypotf((a[0].position.x + a[1].position.x) / 2 - blades[i].x + SCENE_LEFT, (a[0].position.y + a[1].position.y) / 2 - blades[i].y) < .01f);
            assert(hypotf(tip->position.x - a->position.x, tip->position.y - a->position.y) < blades[i].length + 8);
            tips = SDL_max(tips, hypotf(tip->position.x - b[BLADE_PARTS * 2].position.x, tip->position.y - b[BLADE_PARTS * 2].position.y));
        }
    }
    int moving = 0, held = 0;
    for (int i = 0; i < CORNERS; i++) { moving += reach[i] > 1; held += corners[i].loose == 0; }
    assert(moving > CORNERS / 8 && held > CORNERS / 10 && tips > 5);

    /* The wind goes by the clock: 60 pictures a second or 20, the branches are at the same place. */
    static float smooth_run[MAX_BRANCHES], slow_run[MAX_BRANCHES];
    double begin = started + ticks / 1000.0;
    for (int run = 0; run < 2; run++) {
        moved = -1e9;
        for (int i = 0; i <= (run ? 100 : 300); i++) advance(begin + i / (run ? 20. : 60.));
        for (int i = 0; i < branch_count; i++) (run ? slow_run : smooth_run)[i] = branches[i].spring.angle;
    }
    for (int i = 0; i < branch_count; i++) assert(fabsf(smooth_run[i] - slow_run[i]) < .002f);

    /* After a long pause everything goes on, and leaves lie on the ground at any time. */
    for (int i = 0; i < 20; i++) {
        ticks += 1700 + i * 1000;
        draw(1280, 800);
        assert(drawn[8].texture == front && drawn[8].shapes);
    }
    modern_death_scene_release();
    assert(!textures && !surfaces && !scene);
    modern_death_scene_release();
    /* The next death. */
    assert(load() && branch_count == 89 && stalk_count == MAX_STALKS);
    draw(1280, 800);
    modern_death_scene_release();
    assert(!textures && !surfaces);
    puts("PASS: the death screen fills the screen, moves by the clock, and holds what stands");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-death-scene-') as temp:
    temp = Path(temp)
    (temp / 'SDL3').mkdir()
    (temp / 'SDL3/SDL.h').write_text('#pragma once\n' + header, encoding='utf-8')
    (temp / 'test.c').write_text(code.replace('@@NATIVE@@', native), encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Werror',
                    f'-DGAME="{(root / "game").as_posix()}"', '-I', str(temp), '-I', str(root / 'source/src'),
                    '-isystem', str(root / 'source/third_party/stb'), str(temp / 'test.c'), '-lm', '-o', str(temp / 'test')], check=True)
    subprocess.run([str(temp / 'test')], check=True)
