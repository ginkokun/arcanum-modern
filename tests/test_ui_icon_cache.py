#!/usr/bin/env python3
"""Exercise the interface art cache past its slot and HD byte limits."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


SOURCE = (Path(__file__).resolve().parents[1] / "source/src/ui/modern_ui.c").read_text()


def between(start, end):
    first = SOURCE.index(start)
    return SOURCE[first:SOURCE.index(end, first)]


struct = between("enum { ART_SHAPE =", "typedef struct Button {")
state = between("static ArtTexture arts[", "static SDL_Texture *wood_texture")
cache = between("static bool art_can_use_inventory_png(", "typedef enum {\n    ART_DRAW_SUBMITTED")
leaving = between("void modern_ui_exit(void)\n{", "    SDL_DestroyTexture(wood_texture)")
shutdown = leaving[leaving.index("    for(int i=0;i<art_count;i++)"):]
overlay = re.search(r"^static void render_overlay\([^\n;]*\)\n\{.*?^\}", SOURCE, re.M | re.S).group(0)
# The production frame boundary; without it nothing counts as off screen.
frame_start = "art_frame++;" if "art_frame++;" in overlay else ""

code = r'''
#include <assert.h>
#include <ctype.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t Uint64;
typedef uint32_t Uint32;
typedef uint8_t Uint8;
typedef unsigned tig_art_id_t;
typedef struct SDL_Texture { int w, h; bool hd, queued; Uint32 mark; } SDL_Texture;
typedef struct { int w, h; Uint32 mark; } SDL_Surface;
typedef struct { int type; Uint64 size; } SDL_PathInfo;
typedef struct { int width, height; } TigArtFrameData;
typedef struct { int width, height; unsigned background_color; } TigVideoBufferCreateInfo;
typedef struct { int width, height; Uint32* pixels; } TigVideoBuffer;
typedef struct { void* pixels; int pitch; } TigVideoBufferData;
typedef struct { int x, y, width, height; } TigRect;
typedef struct { tig_art_id_t art_id; TigRect *src_rect, *dst_rect; TigVideoBuffer* dst_video_buffer; } TigArtBlitInfo;
enum { TIG_OK, TIG_ART_TYPE_INTERFACE = 1, TIG_ART_TYPE_ITEM = 5, TIG_ART_ITEM_DISPOSITION_INVENTORY = 1 };
enum { SDL_PATHTYPE_FILE = 1, SDL_PIXELFORMAT_RGBA32, SDL_BLENDMODE_BLEND, SDL_SCALEMODE_LINEAR };
#define SDL_arraysize(a) (sizeof(a) / sizeof(a[0]))
#define SDL_strrchr strrchr
#define SDL_strchr strchr
#define SDL_strlen strlen
#define SDL_strcasecmp strcasecmp
#define SDL_snprintf snprintf
#define SDL_tolower tolower
#define SDL_memcmp memcmp
#define SDL_free free
#define SDL_max(a, b) ((a) > (b) ? (a) : (b))
int strcasecmp(const char*, const char*);

/* Item icons are INVENTORY + n; plain interface art is n. */
enum { INVENTORY = 0x50000000, CORRUPT = 900, SMALL = 1000 };
enum { BUDGET = 16 * 1024 * 1024 };
static void* renderer;
static bool media = true;
static int live, decodes, flushes;
static size_t live_hd, peak_hd;
static SDL_Texture* queue[2048];
static int queued;

static unsigned tig_art_num_get(tig_art_id_t id) { return id; }
static int tig_art_type(tig_art_id_t id) { return id >= INVENTORY ? TIG_ART_TYPE_ITEM : 1; }
static int tig_art_item_id_disposition_get(tig_art_id_t id) { (void)id; return TIG_ART_ITEM_DISPOSITION_INVENTORY; }
static int tig_art_id_frame_get(tig_art_id_t id) { (void)id; return 0; }
static int tig_art_id_rotation_get(tig_art_id_t id) { (void)id; return 0; }
static int tig_art_id_palette_get(tig_art_id_t id) { (void)id; return 0; }
static bool modern_media_enabled(void) { return media; }
static int name_resolve_path(tig_art_id_t id, char* path, size_t size)
{
    snprintf(path, size, "art\\item\\Icon%u.art", id - INVENTORY);
    return TIG_OK;
}

/* A synthetic file: PNG signature followed by the icon number. */
static bool SDL_GetPathInfo(const char* path, SDL_PathInfo* info)
{
    assert(strncmp(path, "modern-ui/hd-icons/icon", 23) == 0);
    *info = (SDL_PathInfo){SDL_PATHTYPE_FILE, 12};
    return true;
}
static void* SDL_LoadFile(const char* path, size_t* size)
{
    static const unsigned char signature[] = {137, 'P', 'N', 'G', 13, 10, 26, 10};
    Uint32 number = (Uint32)strtoul(path + 23, NULL, 10);
    unsigned char* bytes = malloc(*size = 12);
    assert(bytes);
    memcpy(bytes, signature, 8);
    memcpy(bytes + 8, &number, 4);
    return bytes;
}
static bool stbi_info_from_memory(const void* bytes, int size, int* w, int* h, int* channels)
{
    Uint32 number;
    assert(size == 12);
    memcpy(&number, (const char*)bytes + 8, 4);
    *w = *h = number >= SMALL ? 128 : 256;
    *channels = 4;
    return true;
}
static unsigned char* stbi_load_from_memory(const void* bytes, int size, int* w, int* h, int* channels, int wanted)
{
    Uint32 number;
    stbi_info_from_memory(bytes, size, w, h, channels);
    memcpy(&number, (const char*)bytes + 8, 4);
    decodes++;
    if (number == CORRUPT) return NULL;
    Uint32* pixels = calloc((size_t)*w * *h, wanted);
    assert(pixels);
    pixels[0] = INVENTORY + number;
    return (unsigned char*)pixels;
}
static void stbi_image_free(void* pixels) { free(pixels); }

static void flush(void)
{
    /* Reads every queued texture: a destroyed one is a sanitizer error. */
    for (int i = 0; i < queued; i++) {
        assert(queue[i]->mark);
        queue[i]->queued = false;
    }
    queued = 0;
}
static SDL_Texture* texture_create(int w, int h, bool hd, Uint32 mark)
{
    SDL_Texture* texture = malloc(sizeof(*texture));
    assert(texture);
    *texture = (SDL_Texture){w, h, hd, false, mark};
    live++;
    if (hd) live_hd += (size_t)w * h * 4;
    if (live_hd > peak_hd) peak_hd = live_hd;
    return texture;
}
/* SDL submits pending draws before destroying a texture they use, and reports
 * an error for a null one. */
static void SDL_DestroyTexture(SDL_Texture* texture)
{
    assert(texture);
    if (texture->queued) {
        flushes++;
        flush();
    }
    live--;
    if (texture->hd) live_hd -= (size_t)texture->w * texture->h * 4;
    free(texture);
}
static SDL_Surface* SDL_CreateSurfaceFrom(int w, int h, int format, void* pixels, int pitch)
{
    (void)format;
    assert(pitch == w * 4);
    SDL_Surface* surface = malloc(sizeof(*surface));
    assert(surface);
    *surface = (SDL_Surface){w, h, *(Uint32*)pixels};
    return surface;
}
static SDL_Texture* SDL_CreateTextureFromSurface(void* r, SDL_Surface* surface)
{
    (void)r;
    return texture_create(surface->w, surface->h, true, surface->mark);
}
static void SDL_DestroySurface(SDL_Surface* surface) { free(surface); }
static void SDL_SetTextureBlendMode(SDL_Texture* texture, int mode) { (void)texture; (void)mode; }
static void SDL_SetTextureScaleMode(SDL_Texture* texture, int mode) { (void)texture; (void)mode; }

static int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data)
{
    (void)id;
    *data = (TigArtFrameData){4, 4};
    return TIG_OK;
}
static unsigned tig_color_make(int r, int g, int b) { return (unsigned)(r << 16 | g << 8 | b); }
static int tig_video_buffer_create(TigVideoBufferCreateInfo* info, TigVideoBuffer** buffer)
{
    *buffer = malloc(sizeof(**buffer));
    assert(*buffer);
    **buffer = (TigVideoBuffer){info->width, info->height, calloc((size_t)info->width * info->height, 4)};
    assert((*buffer)->pixels);
    return TIG_OK;
}
static void tig_video_buffer_destroy(TigVideoBuffer* buffer) { free(buffer->pixels); free(buffer); }
static void tig_video_buffer_lock(TigVideoBuffer* buffer) { (void)buffer; }
static void tig_video_buffer_unlock(TigVideoBuffer* buffer) { (void)buffer; }
static void tig_video_buffer_data(TigVideoBuffer* buffer, TigVideoBufferData* data)
{
    *data = (TigVideoBufferData){buffer->pixels, buffer->width * 4};
}
static int tig_art_blit(TigArtBlitInfo* info)
{
    info->dst_video_buffer->pixels[0] = info->art_id;
    return TIG_OK;
}
static void item_auras_release(void) { }
static SDL_Texture* rgba_texture(int w, int h, Uint32* pixels)
{
    return texture_create(w, h, false, pixels[0] & 0xFFFFFF);
}
''' + struct + state + cache + r'''
static void frame_begin(void)
{
    /* Presenting submits everything the previous frame queued. */
    flush();
    ''' + frame_start + r'''
}
/* Draw one icon, check it is the requested artwork, and report HD. */
static bool draw(tig_art_id_t id)
{
    ArtTexture* art = art_get(id);
    assert(art && art->texture && art->id == id);
    assert(art->width == art->texture->w && art->height == art->texture->h);
    assert((art->texture->mark & 0xFFFFFF) == (id & 0xFFFFFF));
    /* The outline belongs to this very picture: the first corner is fully covered in the original art only. */
    assert(art->shape[0] == (id < INVENTORY ? 0 : !art->texture->hd ? 255 : art->width == 256 ? 0x50 / 25 : 0x50 / 4));
    art->texture->queued = true;
    queue[queued++] = art->texture;
    assert(live <= 512 && live_hd <= BUDGET && live_hd == art_png_bytes);
    return art->texture->hd;
}
static int draw_range(int first, int count)
{
    int hd = 0;
    for (int i = 0; i < count; i++) hd += draw(INVENTORY + first + i);
    return hd;
}

static void classic_slots(void)
{
    frame_begin();
    for (int i = 1; i <= 513; i++) assert(!draw(i));
    assert(!draw(1));
    frame_begin();
    for (int i = 513; i >= 1; i--) assert(!draw(i));
    media = false;
    frame_begin();
    assert(draw_range(1, 513) == 0 && !draw(INVENTORY + 1));
    assert(decodes == 0);
}
static void hd_budget(void)
{
    frame_begin();
    assert(draw_range(1, 64) == 64 && live_hd == BUDGET);
    /* Other pages: new icons, then ones released earlier. */
    for (int page = 0; page < 40; page++) {
        for (int i = 0; i < 3; i++) {
            frame_begin();
            int hd = draw_range(1 + page % 4 * 20, 20);
            if (i == 2) assert(hd == 20);
        }
    }
    frame_begin();
    frame_begin();
    assert(draw(INVENTORY + 65));
    assert(draw(INVENTORY + 1));
    assert(peak_hd == BUDGET && flushes == 0);
}
static void hd_visible(void)
{
    /* More than the budget on screen: no visible icon is released, and the
     * remainder is stable Classic art rather than a reload every frame. */
    frame_begin();
    assert(draw_range(1, 70) == 64);
    int decoded = decodes;
    for (int i = 0; i < 5; i++) {
        frame_begin();
        /* A stand-in drawn first must not displace icons shown last frame. */
        assert(!draw(INVENTORY + 70) && draw_range(1, 70) == 64);
    }
    assert(decodes == decoded);
    /* The same stand-ins become HD once the others leave the screen. */
    for (int i = 0; i < 3; i++) {
        frame_begin();
        int hd = draw_range(65, 6);
        if (i == 2) assert(hd == 6);
    }
    assert(flushes == 0);
}
static void hd_invalid(void)
{
    frame_begin();
    assert(draw_range(1, 64) == 64);
    frame_begin();
    frame_begin();
    /* A damaged image keeps the Classic icon and releases nothing. */
    int textures = live;
    assert(!draw(INVENTORY + CORRUPT) && live == textures + 1 && live_hd == BUDGET);
    int decoded = decodes;
    frame_begin();
    assert(!draw(INVENTORY + CORRUPT) && decodes == decoded);
    assert(draw_range(1, 64) == 64 && decodes == decoded);
    /* A smaller image releases the least recent entry only. */
    frame_begin();
    frame_begin();
    int entries = art_count;
    assert(draw(INVENTORY + SMALL) && art_count == entries && live_hd == BUDGET - 256 * 256 * 4 + 128 * 128 * 4);
    decoded = decodes;
    assert(draw_range(2, 63) == 63 && decodes == decoded);
}
static void hd_vacant(void)
{
    /* All 512 slots in use: a released icon leaves the slot for the new one. */
    frame_begin();
    assert(draw_range(1, 64) == 64);
    for (int i = 1; i <= 448; i++) assert(!draw(i));
    assert(art_count == 512 && live == 512);
    frame_begin();
    frame_begin();
    assert(draw(INVENTORY + 65) && art_count == 512 && live == 512);
    for (int i = 1; i <= 448; i++) assert(!draw(i));
    assert(draw_range(2, 63) == 63 && live == 512);

    /* One large icon releases four small ones; the spare slots take the next
     * icons without evicting anything. */
    refresh_inventory_media();
    assert(art_count == 448 && live == 448);
    frame_begin();
    for (int i = 0; i < 60; i++) assert(draw(INVENTORY + 1 + i));
    for (int i = 0; i < 4; i++) assert(draw(INVENTORY + SMALL + i));
    assert(art_count == 512);
    for (int i = 4; i < 16; i++) assert(draw(INVENTORY + SMALL + i));
    frame_begin();
    draw_range(1, 60);
    frame_begin();
    draw_range(1, 60);
    int textures = live;
    assert(draw(INVENTORY + 65));
    assert(live == textures - 3 && art_count == 512);
    for (int i = 0; i < 3; i++) assert(!draw(600 + i));
    assert(live == textures && art_count == 512);

    /* Refresh drops vacant slots; shutdown skips them. */
    frame_begin();
    frame_begin();
    assert(draw(INVENTORY + 66));
    media = false;
    refresh_inventory_media();
    assert(art_count == live && art_png_bytes == 0 && live_hd == 0);
    media = true;
    refresh_inventory_media();
    frame_begin();
    for (int i = 0; i < 256; i++) draw(INVENTORY + SMALL + i);
    frame_begin();
    frame_begin();
    assert(draw(INVENTORY + 67) && live < art_count);
}
static void hd_toggle(void)
{
    frame_begin();
    assert(!draw(7) && draw_range(1, 70) == 64);
    frame_begin();
    media = false;
    refresh_inventory_media();
    assert(live == 1 && live_hd == 0 && art_png_bytes == 0);
    assert(draw_range(1, 70) == 0 && !draw(7));
    frame_begin();
    media = true;
    refresh_inventory_media();
    assert(live == 1);
    assert(draw_range(65, 6) == 6 && draw_range(1, 58) == 58);
}
int main(int argc, char** argv)
{
    assert(argc == 2);
    assert(equipment_cover_pixel(0x000102)==0 && equipment_cover_pixel(0x2e333c)==0);
    assert(equipment_cover_pixel(0x50545b)==0xff292a2b && equipment_cover_pixel(0x292a2b)==0xff292a2b);
    assert(equipment_cover_pixel(0x171819)==0xff171819);
    if (strcmp(argv[1], "classic_slots") == 0) classic_slots();
    else if (strcmp(argv[1], "hd_budget") == 0) hd_budget();
    else if (strcmp(argv[1], "hd_visible") == 0) hd_visible();
    else if (strcmp(argv[1], "hd_invalid") == 0) hd_invalid();
    else if (strcmp(argv[1], "hd_vacant") == 0) hd_vacant();
    else if (strcmp(argv[1], "hd_toggle") == 0) hd_toggle();
    else assert(false);
    flush();
    ''' + shutdown + r'''
    assert(art_count == 0 && art_png_bytes == 0 && live == 0 && live_hd == 0);
    printf("PASS: interface art cache %s\n", argv[1]);
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-ui-icon-cache-") as directory:
    source = Path(directory) / "test.c"
    executable = Path(directory) / "test"
    source.write_text(code)
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", str(source), "-o", str(executable)], check=True)
    failed = [case for case in ("classic_slots", "hd_budget", "hd_visible", "hd_invalid", "hd_vacant", "hd_toggle")
        if subprocess.run([str(executable), case]).returncode]
    assert not failed, failed
