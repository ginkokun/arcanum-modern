#!/usr/bin/env python3
"""MRV-848: the native UI icon cache must keep drawing new icons after 512
distinct keys and must reclaim the 16 MiB HD icon budget without destroying a
texture drawn in the current frame.

The cache functions are extracted verbatim from source/src/ui/modern_ui.c and
compiled against the real SDL3 software renderer and stb_image. Only the TIG
art/media lookups are synthetic. Requires SDL3 headers and library: set
ARC_TEST_SDL3_PREFIX, or provide pkg-config sdl3 or Homebrew sdl3.
Optional: ARC_TEST_SANITIZE=1 builds with ASan and UBSan.
"""
from pathlib import Path
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text()


def function(name):
    match = re.search(r'^static [^\n;=]*\b' + name + r'\([^\n;]*\)\n\{', source, re.M)
    if not match:
        return None
    end = match.end()
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return match.start(), source[match.start():end]


def sdl_flags():
    prefix = os.environ.get('ARC_TEST_SDL3_PREFIX')
    if not prefix and shutil.which('pkg-config'):
        probe = subprocess.run(['pkg-config', '--cflags', '--libs', 'sdl3'], capture_output=True, text=True)
        if probe.returncode == 0:
            return probe.stdout.split()
    if not prefix and shutil.which('brew'):
        probe = subprocess.run(['brew', '--prefix', 'sdl3'], capture_output=True, text=True)
        if probe.returncode == 0:
            prefix = probe.stdout.strip()
    if not prefix or not (Path(prefix) / 'include/SDL3/SDL.h').exists():
        sys.exit('SDL3 not found: set ARC_TEST_SDL3_PREFIX to an SDL3 install prefix')
    return [f'-I{prefix}/include', f'-L{prefix}/lib', f'-Wl,-rpath,{prefix}/lib', '-lSDL3']


def png(path, size, seed):
    rows = b''.join(b'\0' + b''.join(bytes((seed, x & 255, y & 255, 255)) for x in range(size))
                    for y in range(size))
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


# Real cache code, in source order.
names = ['rgba_texture', 'art_frame_begin', 'art_evict', 'art_png_room', 'art_inventory_png', 'art_get',
         'draw_art_id', 'refresh_media_art']
parts = sorted(filter(None, (function(name) for name in names)))
code_under_test = '\n'.join(text for _, text in parts)
for required in ['rgba_texture', 'art_inventory_png', 'art_get', 'draw_art_id', 'refresh_media_art']:
    assert re.search(r'\b' + required + r'\(', code_under_test), required
declarations = [
    re.search(r'typedef struct ArtTexture \{.*?\} ArtTexture;', source, re.S)[0],
    re.search(r'typedef struct HdPortrait \{.*?\} HdPortrait;', source, re.S)[0],
] + re.findall(r'^static (?:ArtTexture arts\[|int art_count|size_t art_png_bytes|(?:Uint64|unsigned) art_\w+'
               r'|HdPortrait hd_portraits\[|Uint64 hd_portrait_clock)[^\n]*;$', source, re.M)
has_frame = 'art_frame_begin' in code_under_test
if has_frame:
    # The live renderer must open each frame before it draws any icon.
    overlay = function('render_overlay')[1]
    assert re.match(r'static void render_overlay\(SDL_Renderer\* target\)\n\{\n\s*art_frame_begin\(\);',
                    overlay), 'render_overlay must call art_frame_begin() first'

harness = r'''
#include <SDL3/SDL.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#include "stb_image.h"

/* ---- synthetic TIG ---------------------------------------------------- */
typedef uint32_t tig_art_id_t;
enum { TIG_OK = 0, TIG_ERR_GENERIC = 1 };
enum { TIG_ART_TYPE_INTERFACE = 1, TIG_ART_TYPE_ITEM = 2 };
enum { TIG_ART_ITEM_DISPOSITION_GROUND = 0, TIG_ART_ITEM_DISPOSITION_INVENTORY = 1 };
typedef enum ModernMediaKind { MODERN_MEDIA_PORTRAIT, MODERN_MEDIA_ICON, MODERN_MEDIA_MOVIE } ModernMediaKind;
typedef struct TigArtFrameData { int width, height, hot_x, hot_y, offset_x, offset_y; } TigArtFrameData;
typedef struct TigRect { int x, y, width, height; } TigRect;
typedef struct TigVideoBuffer { int width, height; Uint32* pixels; } TigVideoBuffer;
typedef struct TigVideoBufferCreateInfo { unsigned flags; int width, height; unsigned background_color, color_key; } TigVideoBufferCreateInfo;
typedef struct TigVideoBufferData { unsigned flags; int width, height, pitch, background_color, color_key, bpp; void* pixels; } TigVideoBufferData;
typedef struct TigArtBlitInfo { unsigned flags; tig_art_id_t art_id; TigRect* src_rect; TigRect* dst_rect; TigVideoBuffer* dst_video_buffer; } TigArtBlitInfo;

/* id = type << 28 | inventory << 27 | number. Number >= 60000: no art. */
#define ID(type, inventory, number) (((tig_art_id_t)(type) << 28) | ((tig_art_id_t)(inventory) << 27) | (number))
static const char* media_dir;
static int classic_size = 32;
static int tig_art_type(tig_art_id_t id) { return (int)(id >> 28); }
static int tig_art_item_id_disposition_get(tig_art_id_t id) { return (int)((id >> 27) & 1); }
static int tig_art_id_frame_get(tig_art_id_t id) { (void)id; return 0; }
static int tig_art_id_rotation_get(tig_art_id_t id) { (void)id; return 0; }
static int tig_art_id_palette_get(tig_art_id_t id) { (void)id; return 0; }
static int tig_art_num_get(tig_art_id_t id) { return (int)(id & 0xFFFFF); }
static unsigned tig_color_make(int r, int g, int b) { return (unsigned)(r << 16 | g << 8 | b); }
static int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* fd)
{
    if (tig_art_num_get(id) >= 60000) return TIG_ERR_GENERIC;
    *fd = (TigArtFrameData){.width = classic_size, .height = classic_size};
    return TIG_OK;
}
static int tig_video_buffer_create(TigVideoBufferCreateInfo* ci, TigVideoBuffer** out)
{
    TigVideoBuffer* vb = calloc(1, sizeof(*vb));
    vb->width = ci->width; vb->height = ci->height;
    vb->pixels = calloc((size_t)ci->width * ci->height, 4);
    *out = vb;
    return TIG_OK;
}
static void tig_video_buffer_destroy(TigVideoBuffer* vb) { free(vb->pixels); free(vb); }
static void tig_video_buffer_lock(TigVideoBuffer* vb) { (void)vb; }
static void tig_video_buffer_unlock(TigVideoBuffer* vb) { (void)vb; }
static void tig_video_buffer_data(TigVideoBuffer* vb, TigVideoBufferData* bd)
{
    *bd = (TigVideoBufferData){.width = vb->width, .height = vb->height, .pitch = vb->width * 4, .pixels = vb->pixels};
}
static int tig_art_blit(TigArtBlitInfo* bi)
{
    for (int i = 0; i < bi->dst_video_buffer->width * bi->dst_video_buffer->height; i++)
        bi->dst_video_buffer->pixels[i] = 0x102030u + (bi->art_id & 0xFF);
    return TIG_OK;
}
static int name_resolve_path(tig_art_id_t id, char* out, size_t size)
{
    snprintf(out, size, "art\\item\\icon%05d.art", tig_art_num_get(id));
    return TIG_OK;
}
static bool modern_media_path(ModernMediaKind kind, const char* name, int palette, char* path, size_t size)
{
    (void)palette;
    if (kind != MODERN_MEDIA_ICON) return false;
    snprintf(path, size, "%s/%.9s.png", media_dir, name);
    return SDL_GetPathInfo(path, NULL);
}
static void tig_debug_printf(const char* format, ...)
{
    va_list args; va_start(args, format); vfprintf(stderr, format, args); va_end(args);
}

/* ---- SDL texture ledger: real SDL calls, plus liveness checks ---------- */
#define LEDGER 4096
typedef struct Ledger { SDL_Texture* texture; int w, h; bool png; Uint64 drawn; } Ledger;
static Ledger ledger[LEDGER];
static int live, created, destroyed, failures;
static Uint64 test_frame = 1;
static SDL_Texture* last_drawn;
static Ledger* find(SDL_Texture* t)
{
    for (int i = 0; t && i < LEDGER; i++) if (ledger[i].texture == t) return &ledger[i];
    return NULL;
}
static SDL_Texture* track(SDL_Texture* t, bool png)
{
    if (!t) return NULL;
    Ledger* slot = NULL;
    for (int i = 0; i < LEDGER && !slot; i++) if (!ledger[i].texture) slot = &ledger[i];
    float w, h; SDL_GetTextureSize(t, &w, &h);
    *slot = (Ledger){.texture = t, .w = (int)w, .h = (int)h, .png = png};
    live++; created++;
    return t;
}
#define FAIL(...) do { failures++; fprintf(stderr, "FAIL: " __VA_ARGS__); fputc('\n', stderr); } while (0)
static SDL_Texture* t_create(SDL_Renderer* r, SDL_PixelFormat f, SDL_TextureAccess a, int w, int h)
{ return track(SDL_CreateTexture(r, f, a, w, h), false); }
static SDL_Texture* t_from_surface(SDL_Renderer* r, SDL_Surface* s)
{ return track(SDL_CreateTextureFromSurface(r, s), true); }
static void t_destroy(SDL_Texture* t)
{
    if (!t) return;
    Ledger* entry = find(t);
    if (!entry) { FAIL("destroy of unknown or already destroyed texture"); return; }
    if (entry->drawn == test_frame) FAIL("texture drawn in the current frame %llu destroyed", (unsigned long long)test_frame);
    *entry = (Ledger){0};
    live--; destroyed++;
    SDL_DestroyTexture(t);
}
static bool t_render(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* src, const SDL_FRect* dst)
{
    Ledger* entry = find(t);
    if (!entry) { FAIL("render of a destroyed texture"); return false; }
    entry->drawn = test_frame;
    last_drawn = t;
    if (!SDL_RenderTexture(r, t, src, dst)) { FAIL("SDL_RenderTexture: %s", SDL_GetError()); return false; }
    return true;
}
#define SDL_CreateTexture t_create
#define SDL_CreateTextureFromSurface t_from_surface
#define SDL_DestroyTexture t_destroy
#define SDL_RenderTexture t_render

static SDL_Renderer* renderer;
static SDL_Texture* skill_icons_texture;
''' + '\n'.join(declarations) + '\n' + ('' if has_frame else 'static void art_frame_begin(void) {}\n') + code_under_test + r'''

/* ---- scenarios -------------------------------------------------------- */
static void frame(void) { test_frame++; art_frame_begin(); }
/* Returns 0 not drawn, 1 Classic, 2 HD. */
static int draw(tig_art_id_t id)
{
    last_drawn = NULL;
    draw_art_id(id, (SDL_FRect){0, 0, 48, 48}, true);
    if (!last_drawn) return 0;
    return find(last_drawn)->png ? 2 : 1;
}
static void check_accounting(const char* where)
{
    size_t png = 0; int textures = 0;
    for (int i = 0; i < LEDGER; i++) if (ledger[i].texture) {
        textures++;
        if (ledger[i].png) png += (size_t)ledger[i].w * ledger[i].h * 4;
    }
    int cached = 0;
    for (int i = 0; i < art_count; i++) if (arts[i].texture) cached++;
    if (art_count > 512) FAIL("%s: art_count %d exceeds 512", where, art_count);
    if (cached != textures) FAIL("%s: %d cached textures, %d live", where, cached, textures);
    if (png != art_png_bytes) FAIL("%s: art_png_bytes %zu, live HD %zu", where, art_png_bytes, png);
    if (art_png_bytes > 16u * 1024 * 1024) FAIL("%s: HD bytes %zu exceed 16 MiB", where, art_png_bytes);
}
static void reset(void)
{
    frame();
    for (int i = 0; i < art_count; i++) SDL_DestroyTexture(arts[i].texture);  /* modern_ui_exit */
    art_count = 0; art_png_bytes = 0;
    if (live) FAIL("reset: %d textures leaked", live);
    frame();
}

static int classic_513(void)
{
    int before = failures;
    /* One new Classic key per frame, then the first key again. */
    for (int i = 0; i < 513; i++) {
        frame();
        if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, i)) != 1) FAIL("classic key %d (#%d) not drawn", i, i + 1);
    }
    frame();
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 0)) != 1) FAIL("first classic key not drawn after 513 keys");
    check_accounting("classic_513");
    printf("classic_513: art_count=%d live=%d created=%d destroyed=%d\n", art_count, live, created, destroyed);
    reset();
    return failures == before;
}

static int classic_current_frame_full(void)
{
    int before = failures;
    frame();
    for (int i = 0; i < 512; i++) if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 1000 + i)) != 1) FAIL("fill %d", i);
    int destroyed_before = destroyed;
    /* All 512 entries are in use this frame: the 513th is skipped, nothing is destroyed. */
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 2000)) != 0) FAIL("513th key drawn while every entry is in use");
    if (destroyed != destroyed_before) FAIL("an entry used this frame was released");
    for (int i = 0; i < 512; i++) if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 1000 + i)) != 1) FAIL("redraw %d", i);
    frame();
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 2000)) != 1) FAIL("513th key not drawn in the next frame");
    /* Two new icons of one widget in one frame: the second must not reclaim the first. */
    frame();
    int a = draw(ID(TIG_ART_TYPE_INTERFACE, 0, 3000));
    SDL_Texture* first = last_drawn;
    int b = draw(ID(TIG_ART_TYPE_INTERFACE, 0, 3001));
    if (a != 1 || b != 1 || !find(first)) FAIL("widget pair: %d %d live=%d", a, b, find(first) != NULL);
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 3000)) != 1 || last_drawn != first) FAIL("widget pair: first icon reloaded");
    check_accounting("classic_current_frame_full");
    reset();
    return failures == before;
}

static int hd_65(int* hd_shown)
{
    int before = failures;
    *hd_shown = 0;
    for (int i = 0; i < 65; i++) {
        frame();
        int shown = draw(ID(TIG_ART_TYPE_ITEM, 1, i));
        if (shown == 0) FAIL("HD key %d (#%d) disappeared", i, i + 1);
        if (shown == 2) (*hd_shown)++;
        else if (shown == 1) FAIL("HD key %d (#%d) shown as Classic fallback", i, i + 1);
        check_accounting("hd_65 step");
    }
    frame();
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 0)) != 2) FAIL("first HD key not HD after 65 keys");
    check_accounting("hd_65");
    printf("hd_65: hd=%d/65 art_png_bytes=%zu live=%d\n", *hd_shown, art_png_bytes, live);
    reset();
    return failures == before;
}

static int hd_current_frame_full(void)
{
    int before = failures;
    frame();
    for (int i = 0; i < 64; i++) if (draw(ID(TIG_ART_TYPE_ITEM, 1, 100 + i)) != 2) FAIL("HD fill %d", i);
    int destroyed_before = destroyed;
    /* Budget full of icons drawn this frame: Classic fallback, no release. */
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 200)) != 1) FAIL("65th HD key in a full frame not shown as Classic");
    if (destroyed != destroyed_before) FAIL("HD texture used this frame was released");
    check_accounting("hd_full_frame");
    frame();
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 200)) != 2) FAIL("65th HD key not HD in the next frame");
    check_accounting("hd_next_frame");
    reset();
    return failures == before;
}

static int hd_over_budget_steady(void)
{
    int before = failures;
    /* 70 HD icons visible every frame: 64 HD, 6 Classic stand-ins, and no
     * per-frame texture churn once the cache is warm. */
    int hd = 0, classic = 0;
    for (int f = 0; f < 5; f++) {
        frame();
        int created_before = created;
        hd = classic = 0;
        for (int i = 0; i < 70; i++) {
            int shown = draw(ID(TIG_ART_TYPE_ITEM, 1, 100 + i));
            hd += shown == 2; classic += shown == 1;
        }
        if (f > 0 && created != created_before) FAIL("steady frame %d created %d textures", f, created - created_before);
        check_accounting("hd_over_budget_steady");
    }
    if (hd != 64 || classic != 6) FAIL("steady over-budget frame: hd=%d classic=%d", hd, classic);
    reset();
    return failures == before;
}

static int fallback_and_release(void)
{
    int before = failures;
    frame();
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 900)) != 1) FAIL("broken PNG: no Classic fallback");
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 901)) != 1) FAIL("missing PNG: no Classic fallback");
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 902)) != 1) FAIL("oversized PNG: no Classic fallback");
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 60001)) != 0) FAIL("missing art drawn");
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 1)) != 2) FAIL("valid HD next to broken art");
    check_accounting("fallback");
    /* Saturate with Classic keys, then verify broken art still falls back. */
    for (int i = 0; i < 520; i++) { frame(); draw(ID(TIG_ART_TYPE_INTERFACE, 0, 4000 + i)); }
    frame();
    if (draw(ID(TIG_ART_TYPE_ITEM, 1, 900)) != 1) FAIL("broken PNG after saturation");
    if (draw(ID(TIG_ART_TYPE_INTERFACE, 0, 60001)) != 0) FAIL("missing art after saturation");
    check_accounting("saturated fallback");
    frame();
    refresh_media_art();
    check_accounting("refresh_media_art");
    if (art_png_bytes) FAIL("refresh kept %zu HD bytes", art_png_bytes);
    reset();
    return failures == before;
}

int main(int argc, char** argv)
{
    media_dir = argv[1];
    (void)argc;
    SDL_Surface* target = SDL_CreateSurface(64, 64, SDL_PIXELFORMAT_RGBA32);
    renderer = SDL_CreateSoftwareRenderer(target);
    if (!renderer) { fprintf(stderr, "renderer: %s\n", SDL_GetError()); return 2; }
    int hd = 0;
    int classic = classic_513();
    int classic_full = classic_current_frame_full();
    int hd_ok = hd_65(&hd);
    int hd_full = hd_current_frame_full();
    int steady = hd_over_budget_steady();
    int fallback = fallback_and_release();
    printf("RESULT classic_513=%s classic_current_frame_full=%s hd_65=%s(hd %d/65) "
           "hd_current_frame_full=%s hd_over_budget_steady=%s fallback_release=%s\n",
           classic ? "pass" : "FAIL", classic_full ? "pass" : "FAIL", hd_ok ? "pass" : "FAIL", hd,
           hd_full ? "pass" : "FAIL", steady ? "pass" : "FAIL", fallback ? "pass" : "FAIL");
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(target);
    return failures ? 1 : 0;
}
'''

with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    media = directory / 'media'
    media.mkdir()
    for number in list(range(0, 65)) + list(range(100, 170)) + [200]:
        png(media / f'icon{number:05d}.png', 256, number & 255)
    (media / 'icon00900.png').write_bytes(b'\x89PNG\r\n\x1a\nbroken')
    png(media / 'icon00902.png', 257, 7)
    (directory / 'test.c').write_text(harness)
    flags = ['-std=c11', '-g', '-O1', '-Wall', '-Wno-unused-function', '-Wno-unused-variable',
             f'-I{root}/source/third_party/stb']
    if os.environ.get('ARC_TEST_SANITIZE') == '1':
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=undefined', '-fno-omit-frame-pointer']
    compiler = os.environ.get('CC', 'cc')
    subprocess.run([compiler, *flags, str(directory / 'test.c'), '-o', str(directory / 'test'), *sdl_flags()],
                   check=True)
    result = subprocess.run([str(directory / 'test'), str(media)])
    sys.exit(result.returncode)
