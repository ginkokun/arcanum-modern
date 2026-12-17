/* MRV-848: the production UI icon cache (extracted from modern_ui.c by
 * extract.py) on the pinned SDL3 software renderer, with synthetic TIG art.
 * Usage: check-ui-icon-cache MEDIA_DIR. Prints one JSON line; exit 0 only if
 * every scenario passes. Run it through tests/test_ui_icon_cache.py. */
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "ui/modern_portrait_image.inc"

/* ---- synthetic TIG ---------------------------------------------------- */
typedef uint32_t tig_art_id_t;
enum { TIG_OK = 0,
    TIG_ERR_GENERIC = 1 };
enum { TIG_ART_TYPE_INTERFACE = 1,
    TIG_ART_TYPE_ITEM = 2 };
enum { TIG_ART_ITEM_DISPOSITION_INVENTORY = 1 };
typedef enum ModernMediaKind { MODERN_MEDIA_PORTRAIT,
    MODERN_MEDIA_ICON,
    MODERN_MEDIA_MOVIE } ModernMediaKind;
typedef struct TigArtFrameData {
    int width, height, hot_x, hot_y, offset_x, offset_y;
} TigArtFrameData;
typedef struct TigRect {
    int x, y, width, height;
} TigRect;
typedef struct TigVideoBuffer {
    int width, height;
    Uint32* pixels;
} TigVideoBuffer;
typedef struct TigVideoBufferCreateInfo {
    unsigned flags;
    int width, height;
    unsigned background_color, color_key;
} TigVideoBufferCreateInfo;
typedef struct TigVideoBufferData {
    unsigned flags;
    int width, height, pitch, background_color, color_key, bpp;
    void* pixels;
} TigVideoBufferData;
typedef struct TigArtBlitInfo {
    unsigned flags;
    tig_art_id_t art_id;
    TigRect* src_rect;
    TigRect* dst_rect;
    TigVideoBuffer* dst_video_buffer;
} TigArtBlitInfo;

/* id = type << 28 | inventory << 27 | number. Number >= 60000 has no art. */
#define ID(type, inventory, number) (((tig_art_id_t)(type) << 28) | ((tig_art_id_t)(inventory) << 27) | (tig_art_id_t)(number))
#define CLASSIC(number) ID(TIG_ART_TYPE_INTERFACE, 0, number)
#define HD(number) ID(TIG_ART_TYPE_ITEM, 1, number)
static const char* media_dir;
static int tig_art_type(tig_art_id_t id) { return (int)(id >> 28); }
static int tig_art_item_id_disposition_get(tig_art_id_t id) { return (int)((id >> 27) & 1); }
static int tig_art_id_frame_get(tig_art_id_t id)
{
    (void)id;
    return 0;
}
static int tig_art_id_rotation_get(tig_art_id_t id)
{
    (void)id;
    return 0;
}
static int tig_art_id_palette_get(tig_art_id_t id)
{
    (void)id;
    return 0;
}
static int tig_art_num_get(tig_art_id_t id) { return (int)(id & 0xFFFFF); }
static unsigned tig_color_make(int r, int g, int b) { return (unsigned)(r << 16 | g << 8 | b); }
static int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* fd)
{
    if (tig_art_num_get(id) >= 60000) return TIG_ERR_GENERIC;
    *fd = (TigArtFrameData) { .width = 32, .height = 32 };
    return TIG_OK;
}
static int tig_video_buffer_create(TigVideoBufferCreateInfo* ci, TigVideoBuffer** out)
{
    TigVideoBuffer* vb = calloc(1, sizeof(*vb));
    if (!vb) return TIG_ERR_GENERIC;
    vb->width = ci->width;
    vb->height = ci->height;
    vb->pixels = calloc((size_t)ci->width * ci->height, 4);
    if (!vb->pixels) {
        free(vb);
        return TIG_ERR_GENERIC;
    }
    *out = vb;
    return TIG_OK;
}
static void tig_video_buffer_destroy(TigVideoBuffer* vb)
{
    free(vb->pixels);
    free(vb);
}
static void tig_video_buffer_lock(TigVideoBuffer* vb) { (void)vb; }
static void tig_video_buffer_unlock(TigVideoBuffer* vb) { (void)vb; }
static void tig_video_buffer_data(TigVideoBuffer* vb, TigVideoBufferData* bd)
{
    *bd = (TigVideoBufferData) { .width = vb->width, .height = vb->height, .pitch = vb->width * 4, .pixels = vb->pixels };
}
static int tig_art_blit(TigArtBlitInfo* bi)
{
    for (int i = 0; i < bi->dst_video_buffer->width * bi->dst_video_buffer->height; i++)
        bi->dst_video_buffer->pixels[i] = 0x102030u + (bi->art_id & 0xFF);
    return TIG_OK;
}
static int name_resolve_path(tig_art_id_t id, char* out, size_t size)
{
    SDL_snprintf(out, size, "art\\item\\icon%05d.art", tig_art_num_get(id));
    return TIG_OK;
}
static bool modern_media_path(ModernMediaKind kind, const char* name, int palette, char* path, size_t size)
{
    (void)palette;
    if (kind != MODERN_MEDIA_ICON) return false;
    SDL_snprintf(path, size, "%s/%.9s.png", media_dir, name);
    return SDL_GetPathInfo(path, NULL);
}
static void tig_debug_printf(const char* format, ...)
{
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
}

/* ---- ledger: real SDL calls plus liveness and frame checks ----------- */
#define LEDGER 4096
typedef struct Ledger {
    SDL_Texture* texture;
    int w, h;
    bool png;
    Uint64 drawn;
} Ledger;
static Ledger ledger[LEDGER];
static int live, created, destroyed, loads, decodes, failures;
static Uint64 test_frame = 1;
static SDL_Texture* last_drawn;
#define FAIL(...)                              \
    do {                                       \
        failures++;                            \
        fprintf(stderr, "FAIL: " __VA_ARGS__); \
        fputc('\n', stderr);                   \
    } while (0)
static Ledger* find(SDL_Texture* t)
{
    for (int i = 0; t && i < LEDGER; i++)
        if (ledger[i].texture == t) return &ledger[i];
    return NULL;
}
static SDL_Texture* track(SDL_Texture* t, bool png)
{
    if (!t) return NULL;
    Ledger* slot = NULL;
    for (int i = 0; i < LEDGER && !slot; i++)
        if (!ledger[i].texture) slot = &ledger[i];
    if (!slot) {
        FAIL("ledger full");
        return t;
    }
    float w, h;
    SDL_GetTextureSize(t, &w, &h);
    *slot = (Ledger) { .texture = t, .w = (int)w, .h = (int)h, .png = png };
    live++;
    created++;
    return t;
}
static SDL_Texture* t_create(SDL_Renderer* r, SDL_PixelFormat f, SDL_TextureAccess a, int w, int h)
{
    return track(SDL_CreateTexture(r, f, a, w, h), false);
}
static SDL_Texture* t_from_surface(SDL_Renderer* r, SDL_Surface* s) { return track(SDL_CreateTextureFromSurface(r, s), true); }
static void t_destroy(SDL_Texture* t)
{
    if (!t) return;
    Ledger* entry = find(t);
    if (!entry) {
        FAIL("destroy of an unknown or destroyed texture");
        return;
    }
    if (entry->drawn == test_frame) FAIL("texture drawn in the current frame %llu destroyed", (unsigned long long)test_frame);
    *entry = (Ledger) { 0 };
    live--;
    destroyed++;
    SDL_DestroyTexture(t);
}
static bool t_render(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* src, const SDL_FRect* dst)
{
    Ledger* entry = find(t);
    if (!entry) {
        FAIL("render of a destroyed texture");
        return false;
    }
    entry->drawn = test_frame;
    last_drawn = t;
    if (!SDL_RenderTexture(r, t, src, dst)) {
        FAIL("SDL_RenderTexture: %s", SDL_GetError());
        return false;
    }
    return true;
}
static void* t_load_file(const char* path, size_t* size)
{
    loads++;
    return SDL_LoadFile(path, size);
}
static unsigned char* t_decode(const unsigned char* bytes, int size, int* w, int* h, int* channels, int wanted)
{
    decodes++;
    return stbi_load_from_memory(bytes, size, w, h, channels, wanted);
}
#define SDL_CreateTexture t_create
#define SDL_CreateTextureFromSurface t_from_surface
#define SDL_DestroyTexture t_destroy
#define SDL_RenderTexture t_render
#define SDL_LoadFile t_load_file
#define stbi_load_from_memory t_decode

static SDL_Renderer* renderer;
static SDL_Texture* skill_icons_texture;

#include "ui_icon_cache.inc"

/* ---- scenarios -------------------------------------------------------- */
static void frame(void)
{
    test_frame++;
    art_frame_begin();
}
/* 0: not drawn, 1: Classic, 2: HD. */
static int draw(tig_art_id_t id)
{
    last_drawn = NULL;
    draw_art_id(id, (SDL_FRect) { 0, 0, 48, 48 }, true);
    if (!last_drawn) return 0;
    return find(last_drawn)->png ? 2 : 1;
}
static void check_accounting(const char* where)
{
    size_t png = 0;
    int textures = 0, cached = 0;
    for (int i = 0; i < LEDGER; i++)
        if (ledger[i].texture) {
            textures++;
            if (ledger[i].png) png += (size_t)ledger[i].w * ledger[i].h * 4;
        }
    for (int i = 0; i < art_count; i++)
        if (arts[i].texture) cached++;
    if (art_count > 512) FAIL("%s: art_count %d exceeds 512", where, art_count);
    if (cached != textures) FAIL("%s: %d cached textures, %d live", where, cached, textures);
    if (png != art_png_bytes) FAIL("%s: art_png_bytes %zu, live HD %zu", where, art_png_bytes, png);
    if (art_png_bytes > 16u * 1024 * 1024) FAIL("%s: HD bytes %zu exceed 16 MiB", where, art_png_bytes);
}
static void reset(void)
{
    frame();
    for (int i = 0; i < art_count; i++)
        SDL_DestroyTexture(arts[i].texture); /* as modern_ui_exit */
    art_count = 0;
    art_png_bytes = 0;
    if (live) FAIL("reset: %d textures leaked", live);
    frame();
}
typedef struct Pass {
    int hd, classic, missing, loads, decodes, created, destroyed;
} Pass;
static Pass pass(int first, int count, int step)
{
    Pass p = { 0 };
    int l = loads, d = decodes, c = created, x = destroyed;
    for (int i = 0; i < count; i++) {
        int shown = draw(HD(first + i * step));
        p.hd += shown == 2;
        p.classic += shown == 1;
        p.missing += shown == 0;
    }
    p.loads = loads - l;
    p.decodes = decodes - d;
    p.created = created - c;
    p.destroyed = destroyed - x;
    return p;
}
#define EXPECT_PASS(name, p, HD_, CL_, LO_, DE_, CR_, DS_)                                                         \
    do {                                                                                                           \
        Pass q = (p);                                                                                              \
        if (q.hd != HD_ || q.classic != CL_ || q.missing || q.loads != LO_ || q.decodes != DE_ || q.created != CR_ \
            || q.destroyed != DS_)                                                                                 \
            FAIL("%s: hd=%d classic=%d missing=%d loads=%d decodes=%d created=%d destroyed=%d", name, q.hd,        \
                q.classic, q.missing, q.loads, q.decodes, q.created, q.destroyed);                                 \
    } while (0)

static bool classic_513(void)
{
    int before = failures;
    for (int i = 0; i < 513; i++) {
        frame();
        if (draw(CLASSIC(i)) != 1) FAIL("classic key %d (#%d) not drawn", i, i + 1);
    }
    frame();
    if (draw(CLASSIC(0)) != 1) FAIL("first classic key not drawn after 513 keys");
    check_accounting("classic_513");
    reset();
    return failures == before;
}

static bool classic_current_frame_full(void)
{
    int before = failures;
    frame();
    for (int i = 0; i < 512; i++)
        if (draw(CLASSIC(1000 + i)) != 1) FAIL("fill %d", i);
    int destroyed_before = destroyed;
    if (draw(CLASSIC(2000)) != 0) FAIL("513th key drawn while every entry is in use");
    if (destroyed != destroyed_before) FAIL("an entry used this frame was released");
    for (int i = 0; i < 512; i++)
        if (draw(CLASSIC(1000 + i)) != 1) FAIL("redraw %d", i);
    frame();
    if (draw(CLASSIC(2000)) != 1) FAIL("513th key not drawn in the next frame");
    /* Two new icons of one widget: the second must not release the first. */
    frame();
    int a = draw(CLASSIC(3000));
    SDL_Texture* first = last_drawn;
    int b = draw(CLASSIC(3001));
    if (a != 1 || b != 1 || !find(first)) FAIL("widget pair: %d %d", a, b);
    if (draw(CLASSIC(3000)) != 1 || last_drawn != first) FAIL("widget pair: first icon reloaded");
    check_accounting("classic_current_frame_full");
    reset();
    return failures == before;
}

static bool hd_65(int* shown_hd)
{
    int before = failures;
    *shown_hd = 0;
    for (int i = 0; i < 65; i++) {
        frame();
        int shown = draw(HD(i));
        if (shown == 0) FAIL("HD key %d (#%d) disappeared", i, i + 1);
        if (shown == 1) FAIL("HD key %d (#%d) shown as Classic fallback", i, i + 1);
        *shown_hd += shown == 2;
        check_accounting("hd_65 step");
    }
    frame();
    if (draw(HD(0)) != 2) FAIL("first HD key not HD after 65 keys");
    check_accounting("hd_65");
    reset();
    return failures == before;
}

/* 70 HD icons (100..169) on screen with a 64-icon budget. */
static bool hd_full_frame_70(void)
{
    int before = failures;
    frame(); /* A */
    EXPECT_PASS("A first pass", pass(100, 70, 1), 64, 6, 70, 64, 70, 0);
    EXPECT_PASS("A second pass, same frame", pass(100, 70, 1), 64, 6, 0, 0, 0, 0);
    frame(); /* B: reversed order, all still visible: no cascade. */
    EXPECT_PASS("B reversed", pass(169, 70, -1), 64, 6, 0, 0, 0, 0);
    frame(); /* C: 100..105 leave; they were visible in B. */
    EXPECT_PASS("C", pass(106, 64, 1), 58, 6, 0, 0, 0, 0);
    frame(); /* D: 100..105 unused for a frame: the stand-ins get HD. */
    EXPECT_PASS("D", pass(106, 64, 1), 64, 0, 6, 6, 6, 12);
    check_accounting("hd_full_frame_70 D");
    frame(); /* E: steady. */
    EXPECT_PASS("E", pass(106, 64, 1), 64, 0, 0, 0, 0, 0);
    check_accounting("hd_full_frame_70");
    reset();
    return failures == before;
}

/* Budget full of icons drawn this frame, then only the 65th on screen. */
static bool hd_current_frame_full(void)
{
    int before = failures;
    frame(); /* N */
    EXPECT_PASS("N", pass(100, 65, 1), 64, 1, 65, 64, 65, 0);
    frame(); /* N+1: the 64 HD icons were visible in N. */
    EXPECT_PASS("N+1", pass(164, 1, 1), 0, 1, 0, 0, 0, 0);
    frame(); /* N+2 */
    EXPECT_PASS("N+2", pass(164, 1, 1), 1, 0, 1, 1, 1, 2);
    check_accounting("hd_current_frame_full");
    reset();
    return failures == before;
}

static bool fallback_and_release(void)
{
    int before = failures;
    frame();
    if (draw(HD(900)) != 1) FAIL("broken PNG: no Classic fallback");
    if (draw(HD(901)) != 1) FAIL("missing PNG: no Classic fallback");
    if (draw(HD(902)) != 1) FAIL("oversized PNG: no Classic fallback");
    if (draw(CLASSIC(60001)) != 0) FAIL("missing art drawn");
    if (draw(HD(1)) != 2) FAIL("valid HD next to broken art");
    check_accounting("fallback");
    for (int i = 0; i < 520; i++) {
        frame();
        draw(CLASSIC(4000 + i));
    }
    frame();
    if (draw(HD(900)) != 1) FAIL("broken PNG after saturation");
    if (draw(CLASSIC(60001)) != 0) FAIL("missing art after saturation");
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
    if (argc != 2) {
        fprintf(stderr, "usage: check-ui-icon-cache MEDIA_DIR\n");
        return 2;
    }
    media_dir = argv[1];
    SDL_Surface* target = SDL_CreateSurface(64, 64, SDL_PIXELFORMAT_RGBA32);
    renderer = target ? SDL_CreateSoftwareRenderer(target) : NULL;
    if (!renderer) {
        fprintf(stderr, "renderer: %s\n", SDL_GetError());
        return 2;
    }
    int linked = SDL_GetVersion(), hd = 0;
    bool results[] = { classic_513(), classic_current_frame_full(), hd_65(&hd), hd_full_frame_70(),
        hd_current_frame_full(), fallback_and_release() };
    printf("{\"sdl_compiled\":\"%d.%d.%d\",\"sdl_linked\":\"%d.%d.%d\",\"renderer\":\"%s\",\"hd_65_shown\":%d,"
           "\"classic_513\":%s,\"classic_current_frame_full\":%s,\"hd_65\":%s,\"hd_full_frame_70\":%s,"
           "\"hd_current_frame_full\":%s,\"fallback_release\":%s,\"failures\":%d}\n",
        SDL_MAJOR_VERSION, SDL_MINOR_VERSION, SDL_MICRO_VERSION, SDL_VERSIONNUM_MAJOR(linked),
        SDL_VERSIONNUM_MINOR(linked), SDL_VERSIONNUM_MICRO(linked), SDL_GetRendererName(renderer), hd,
        results[0] ? "true" : "false", results[1] ? "true" : "false", results[2] ? "true" : "false",
        results[3] ? "true" : "false", results[4] ? "true" : "false", results[5] ? "true" : "false", failures);
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(target);
    SDL_Quit();
    return failures ? 1 : 0;
}
