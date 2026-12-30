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
enum { TIG_ART_ITEM_DISPOSITION_GROUND = 0 };
typedef enum ModernMediaKind { MODERN_MEDIA_PORTRAIT,
    MODERN_MEDIA_ICON,
    MODERN_MEDIA_MOVIE,
    MODERN_MEDIA_INTERFACE } ModernMediaKind;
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
static bool modern_visual_improvements_enabled(void)
{
    return true;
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
static int fail_png_textures; /* simulated SDL texture failures for decoded replacements */
static SDL_Texture* t_from_surface(SDL_Renderer* r, SDL_Surface* s)
{
    /* Live HD textures, including the one being created, stay within 16 MiB. */
    size_t live_png = (size_t)s->w * s->h * 4;
    for (int i = 0; i < LEDGER; i++)
        if (ledger[i].texture && ledger[i].png) live_png += (size_t)ledger[i].w * ledger[i].h * 4;
    if (live_png > 16u * 1024 * 1024) FAIL("HD texture creation at %zu live bytes exceeds 16 MiB", live_png);
    if (fail_png_textures > 0) {
        fail_png_textures--;
        return NULL;
    }
    return track(SDL_CreateTextureFromSurface(r, s), true);
}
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
/* Top-bar clock: interface art 207 is the time strip, 208-215 the moons. */
typedef struct DateTime {
    int64_t seconds;
} DateTime;
static int64_t datetime_seconds_since_reference_date(DateTime* time) { return time->seconds; }
static int tig_art_interface_id_create(int number, int a, int b, int c, tig_art_id_t* id)
{
    (void)a, (void)b, (void)c;
    *id = CLASSIC(number);
    return TIG_OK;
}
static void fill(SDL_FRect rect, SDL_Color color) { (void)rect, (void)color; }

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

/* HD residents: their textures in arts[] order-independent form. */
typedef struct Residents {
    int count;
    size_t bytes;
    SDL_Texture* textures[600];
} Residents;
static Residents residents(void)
{
    Residents r = { 0 };
    for (int i = 0; i < art_count; i++)
        if (arts[i].png_bytes) r.textures[r.count++] = arts[i].texture;
    r.bytes = art_png_bytes;
    return r;
}
static bool same_residents(const Residents* a, const Residents* b)
{
    if (a->count != b->count || a->bytes != b->bytes) return false;
    for (int i = 0; i < a->count; i++) {
        bool found = false;
        for (int j = 0; j < b->count && !found; j++)
            found = a->textures[i] == b->textures[j];
        if (!found) return false;
    }
    return true;
}
static void check_staging(const char* where)
{
#ifdef ART_PNG_STAGING
    if (art_png_staging_bytes) FAIL("%s: %zu staging bytes left", where, art_png_staging_bytes);
#else
    (void)where;
#endif
}

/* A replacement that fails to load at a full budget, with every resident
 * releasable, must leave the residents and the budget untouched. */
static bool hd_failed_admission(void)
{
    int before = failures;
    frame(); /* A: 64 x 256x256 = 16 MiB */
    EXPECT_PASS("fill", pass(100, 64, 1), 64, 0, 64, 64, 64, 0);
    frame();
    frame(); /* C: residents unused in B and C, so releasable */
    EXPECT_PASS("C queued", pass(100, 4, 1), 4, 0, 0, 0, 0, 0);
    Residents start = residents();
    int x = destroyed, d = decodes;
    if (draw(HD(950)) != 1) FAIL("undecodable replacement: no Classic fallback");
    check_staging("undecodable");
    if (decodes - d != 1) FAIL("undecodable replacement: %d decodes", decodes - d);
    Residents end = residents();
    if (!same_residents(&start, &end))
        FAIL("undecodable replacement changed residents: %d/%zu -> %d/%zu", start.count, start.bytes, end.count,
            end.bytes);
    if (destroyed != x) FAIL("undecodable replacement destroyed %d textures", destroyed - x);
    check_accounting("hd_failed_admission undecodable");
    /* SDL fails after the one required release: Classic, a distinct failure,
     * no other resident released. */
#ifdef ART_PNG_TEXTURE_FAILURES
    unsigned texture_failures = art_png_texture_failures;
#endif
    fail_png_textures = 1;
    if (draw(HD(170)) != 1) FAIL("texture failure: no Classic fallback");
    if (fail_png_textures) FAIL("texture failure: texture not attempted");
    fail_png_textures = 0;
    check_staging("texture failure");
    end = residents();
    if (end.count < start.count - 1 || end.bytes < start.bytes - 256u * 256 * 4)
        FAIL("texture failure released more than needed: %d/%zu -> %d/%zu", start.count, start.bytes, end.count,
            end.bytes);
#ifdef ART_PNG_TEXTURE_FAILURES
    if (art_png_texture_failures != texture_failures + 1) FAIL("texture failure not reported");
#else
    FAIL("no art_png_texture_failures counter");
#endif
    check_accounting("hd_failed_admission");
    /* The same frame can still admit a valid replacement by releasing one
     * resident that is not queued. */
    if (draw(HD(171)) != 2) FAIL("valid replacement after failures not HD");
    check_staging("valid replacement");
    check_accounting("hd_failed_admission admitted");
    reset();
    return failures == before;
}

/* Retry with the icon's own validated charge, not the 256x256 upper bound. */
static bool hd_mixed_sizes(void)
{
    int before = failures;
    frame(); /* A: budget full of 256x256 icons; 64x64 T waits as Classic. */
    EXPECT_PASS("A fill", pass(100, 64, 1), 64, 0, 64, 64, 64, 0);
    EXPECT_PASS("A small", pass(400, 1, 1), 0, 1, 1, 0, 1, 0);
    frame(); /* B: 100 was visible in A: nothing to release. */
    EXPECT_PASS("B", pass(101, 63, 1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("B small", pass(400, 1, 1), 0, 1, 0, 0, 0, 0);
    frame(); /* C: 128x128 Q releases 100; T then fits in the 192 KiB left. */
    EXPECT_PASS("C medium", pass(300, 1, 1), 1, 0, 1, 1, 1, 1);
    EXPECT_PASS("C", pass(101, 63, 1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("C small", pass(400, 1, 1), 1, 0, 1, 1, 1, 1);
    size_t expected = 63u * 256 * 256 * 4 + 128 * 128 * 4 + 64 * 64 * 4;
    if (art_png_bytes != expected) FAIL("C bytes %zu, expected %zu", art_png_bytes, expected);
    /* A 256x256 icon does not fit in the 176 KiB left: Classic, no decode. */
    EXPECT_PASS("C large", pass(170, 1, 1), 0, 1, 1, 0, 1, 0);
    check_accounting("hd_mixed_sizes C");
    frame(); /* D: same icons, reversed order: no churn. */
    EXPECT_PASS("D large", pass(170, 1, 1), 0, 1, 0, 0, 0, 0);
    EXPECT_PASS("D small", pass(400, 1, 1), 1, 0, 0, 0, 0, 0);
    EXPECT_PASS("D", pass(163, 63, -1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("D medium", pass(300, 1, 1), 1, 0, 0, 0, 0, 0);
    check_staging("hd_mixed_sizes");
    check_accounting("hd_mixed_sizes");
    reset();
    return failures == before;
}

/* Full budget, only 32 KiB releasable: a 256 KiB icon stays Classic and
 * releases nothing. */
static bool hd_insufficient_reclaim(void)
{
    int before = failures;
    frame(); /* A: 63 x 256x256 + 16 x 64x64 = 16 MiB */
    EXPECT_PASS("A large", pass(100, 63, 1), 63, 0, 63, 63, 63, 0);
    EXPECT_PASS("A small", pass(400, 16, 1), 16, 0, 16, 16, 16, 0);
    if (art_png_bytes != 16u * 1024 * 1024) FAIL("A: %zu HD bytes", art_png_bytes);
    frame(); /* B: 400 and 401 leave the screen. */
    EXPECT_PASS("B large", pass(100, 63, 1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("B small", pass(402, 14, 1), 14, 0, 0, 0, 0, 0);
    frame(); /* C */
    EXPECT_PASS("C large", pass(100, 63, 1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("C small", pass(402, 14, 1), 14, 0, 0, 0, 0, 0);
    Residents start = residents();
    EXPECT_PASS("C incoming", pass(170, 1, 1), 0, 1, 1, 0, 1, 0);
    Residents end = residents();
    if (!same_residents(&start, &end)) FAIL("insufficient reclaim released HD residents");
    frame(); /* D: still insufficient, no retry work. */
    EXPECT_PASS("D large", pass(100, 63, 1), 63, 0, 0, 0, 0, 0);
    EXPECT_PASS("D small", pass(402, 14, 1), 14, 0, 0, 0, 0, 0);
    EXPECT_PASS("D incoming", pass(170, 1, 1), 0, 1, 0, 0, 0, 0);
    check_staging("hd_insufficient_reclaim");
    check_accounting("hd_insufficient_reclaim");
    reset();
    return failures == before;
}

/* A full table takes a stale Classic slot before an older HD resident. */
static bool slot_prefers_classic(void)
{
    int before = failures;
    frame(); /* A: 64 HD */
    EXPECT_PASS("A", pass(100, 64, 1), 64, 0, 64, 64, 64, 0);
    frame(); /* B: 448 Classic fill the table. */
    for (int i = 0; i < 448; i++)
        if (draw(CLASSIC(5000 + i)) != 1) FAIL("fill %d", i);
    if (art_count != 512) FAIL("table %d entries", art_count);
    frame(); /* C */
    Residents start = residents();
    if (draw(CLASSIC(6000)) != 1) FAIL("new Classic key not drawn");
    Residents end = residents();
    if (!same_residents(&start, &end)) FAIL("Classic slot released an HD resident: %d -> %d", start.count, end.count);
    check_accounting("slot_prefers_classic");
    reset();
    return failures == before;
}

static SDL_Texture* cached_texture(tig_art_id_t id)
{
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) return arts[i].texture;
    return NULL;
}
/* The clock draws two cached strips; looking up the moon must not change the
 * time strip it already holds when the full table releases an entry. */
static bool clock_full_table(void)
{
    int before = failures;
    frame(); /* A: 511 stale entries */
    for (int i = 0; i < 511; i++)
        if (draw(CLASSIC(5000 + i)) != 1) FAIL("fill %d", i);
    frame(); /* B: the time strip is the last entry of a full table. */
    if (draw(CLASSIC(207)) != 1 || art_count != 512 || arts[511].id != CLASSIC(207)) FAIL("time strip not last");
    frame(); /* C: the moon is not cached. */
    top_bar_clock((SDL_FRect) { 0, 0, 128, 30 }, (DateTime) { 0 });
    SDL_Texture* strip = cached_texture(CLASSIC(207));
    SDL_Texture* moon = cached_texture(CLASSIC(208));
    if (!strip || !find(strip) || find(strip)->drawn != test_frame) FAIL("clock did not draw the time strip");
    if (!moon || !find(moon) || find(moon)->drawn != test_frame) FAIL("clock did not draw the moon strip");
    check_accounting("clock_full_table");
    reset();
    return failures == before;
}

/* The Classic slot covers lose their black backing and grid lines. */
static bool equipment_cover(void)
{
    int before = failures;
    static const Uint32 pixels[][2] = {
        { 0x000102, 0 },
        { 0x2e333c, 0 },
        { 0x50545b, 0xff292a2b },
        { 0x292a2b, 0xff292a2b },
        { 0x171819, 0xff171819 },
    };
    for (size_t i = 0; i < SDL_arraysize(pixels); i++)
        if (equipment_cover_pixel(pixels[i][0]) != pixels[i][1]) FAIL("cover pixel %06x", (unsigned)pixels[i][0]);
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
    struct {
        const char* name;
        bool pass;
    } results[] = {
        { "classic_513", classic_513() },
        { "classic_current_frame_full", classic_current_frame_full() },
        { "hd_65", hd_65(&hd) },
        { "hd_full_frame_70", hd_full_frame_70() },
        { "hd_current_frame_full", hd_current_frame_full() },
        { "hd_failed_admission", hd_failed_admission() },
        { "hd_mixed_sizes", hd_mixed_sizes() },
        { "hd_insufficient_reclaim", hd_insufficient_reclaim() },
        { "slot_prefers_classic", slot_prefers_classic() },
        { "fallback_release", fallback_and_release() },
        { "clock_full_table", clock_full_table() },
        { "equipment_cover", equipment_cover() },
    };
    printf("{\"sdl_compiled\":\"%d.%d.%d\",\"sdl_linked\":\"%d.%d.%d\",\"renderer\":\"%s\",\"hd_65_shown\":%d",
        SDL_MAJOR_VERSION, SDL_MINOR_VERSION, SDL_MICRO_VERSION, SDL_VERSIONNUM_MAJOR(linked),
        SDL_VERSIONNUM_MINOR(linked), SDL_VERSIONNUM_MICRO(linked), SDL_GetRendererName(renderer), hd);
    for (size_t i = 0; i < SDL_arraysize(results); i++)
        printf(",\"%s\":%s", results[i].name, results[i].pass ? "true" : "false");
    printf(",\"failures\":%d}\n", failures);
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(target);
    SDL_Quit();
    return failures ? 1 : 0;
}
