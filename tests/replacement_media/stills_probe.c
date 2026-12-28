/* Production slide and world map paths on the real SDL software renderer, with
 * stand-ins for game data. No game files or display. */
#undef NDEBUG
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "ui/modern_media.h"
#include "ui/modern_portrait_image.inc"

enum { TIG_OK = 0,
    TIG_MAX_PATH = 260,
    SLIDE_UI_TYPE_DEATH = 1,
    WIDTH = 64,
    HEIGHT = 32,
    MAP = 4 };
typedef struct TigRect {
    int x, y, width, height;
} TigRect;
typedef struct TigVideoBuffer {
    int width, height;
    Uint32 pixels[MAP * MAP];
} TigVideoBuffer;
typedef struct TigVideoBufferData {
    int width, height, pitch;
    void* pixels;
} TigVideoBufferData;
typedef struct TigVideoBufferBlitInfo {
    unsigned flags;
    TigVideoBuffer *src_video_buffer, *dst_video_buffer;
    TigRect *src_rect, *dst_rect;
} TigVideoBufferBlitInfo;
typedef struct TigArtBlitInfo {
    unsigned flags;
    TigRect *src_rect, *dst_rect;
} TigArtBlitInfo;
typedef struct ModernTravelMap {
    int width, height, x, y;
} ModernTravelMap;
typedef struct WmapTile {
    TigVideoBuffer* video_buffer;
    TigRect rect;
} WmapTile;
typedef struct WmapNote {
    int id;
} WmapNote;
typedef struct WmapInfo {
    TigRect rect;
    int field_34, field_38, tile_width, tile_height, num_hor_tiles, num_vert_tiles;
    char field_68[TIG_MAX_PATH];
    WmapTile* tiles;
} WmapInfo;

static SDL_Renderer* renderer;
static const char* module = "Arcanum";
static int slide_ui_type;
static void (*overlay)(SDL_Renderer*);
static int terrain_blits;
static int world_logs;
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line)
{
    assert(!strcmp(path, "ArcanumModern/world-map.log"));
    assert(!strcmp(previous, "ArcanumModern/world-map.previous.log"));
    assert(strstr(line, "event=tiles"));
    world_logs++;
}
static bool modern_map_terrain_hidden;
static int modern_map_render_pass;
static TigVideoBuffer window = { MAP, MAP, { 0 } };
static TigVideoBuffer* wmap_ui_window = &window;
static TigVideoBuffer tile = { MAP, MAP, { 0 } };
static WmapTile tiles[] = { { &tile, { 0, 0, MAP, MAP } } };
static WmapInfo wmap_ui_mode_info[] = {
    { { 0, 0, MAP, MAP }, 0, 0, MAP, MAP, 1, 1, "Chunks", tiles },
};
static const int wmap_ui_mode = 0;

static const char* gamelib_current_module_name_get(void) { return module; }
static int tig_video_renderer_get(SDL_Renderer** result)
{
    *result = renderer;
    return TIG_OK;
}
static void tig_video_set_slide_overlay(void (*draw)(SDL_Renderer*)) { overlay = draw; }
static const char* modern_map_world_name(ModernTravelMap* state)
{
    *state = (ModernTravelMap) { MAP, MAP, 0, 0 };
    return wmap_ui_mode_info[0].field_68;
}
static Uint32 tig_color_make(int r, int g, int b) { return (Uint32)(r << 16 | g << 8 | b); }
static int tig_video_buffer_lock(TigVideoBuffer* buffer)
{
    (void)buffer;
    return TIG_OK;
}
static void tig_video_buffer_unlock(TigVideoBuffer* buffer) { (void)buffer; }
static int tig_video_buffer_data(TigVideoBuffer* buffer, TigVideoBufferData* data)
{
    *data = (TigVideoBufferData) { buffer->width, buffer->height, buffer->width * 4, buffer->pixels };
    return TIG_OK;
}
static void tig_window_fill(TigVideoBuffer* buffer, const TigRect* rect, Uint32 color)
{
    for (int y = rect->y; y < rect->y + rect->height; y++)
        for (int x = rect->x; x < rect->x + rect->width; x++)
            buffer->pixels[y * MAP + x] = color;
}
static int tig_window_vbid_get(TigVideoBuffer* buffer, TigVideoBuffer** result)
{
    *result = buffer;
    return TIG_OK;
}
static int tig_rect_intersection(const TigRect* a, const TigRect* b, TigRect* out)
{
    (void)a;
    *out = *b;
    return TIG_OK;
}
static bool wmTileArtLock(int index) { return index == 0; }
static void wmTileArtUnlock(int index) { (void)index; }
static int tig_video_buffer_blit(TigVideoBufferBlitInfo* info)
{
    terrain_blits++;
    memcpy(info->dst_video_buffer->pixels, info->src_video_buffer->pixels, sizeof(window.pixels));
    return TIG_OK;
}
static void modern_continent_marks(WmapInfo* info, TigRect* rect)
{
    (void)info;
    (void)rect;
    window.pixels[0] = tig_color_make(0, 255, 0);
}
#define tig_debug_printf(...) ((void)0)

/* Count decoder entries, not just eventual failures after allocation. */
static int png_decodes;
static SDL_Surface* tracked_png_decode(SDL_IOStream* input, bool close)
{
    png_decodes++;
    return SDL_LoadPNG_IO(input, close);
}
#define SDL_LoadPNG_IO tracked_png_decode
#include "replacement_stills.inc"
#undef SDL_LoadPNG_IO

static Uint32 pixel(int x, int y)
{
    SDL_Surface* image = SDL_RenderReadPixels(renderer, NULL);
    Uint8 r, g, b;
    assert(image && SDL_ReadSurfacePixel(image, x, y, &r, &g, &b, NULL));
    SDL_DestroySurface(image);
    return tig_color_make(r, g, b);
}

static bool slide_shown(void)
{
    overlay = NULL;
    if (!slide_ui_load_native(7, "slide\\Tale.BMP", 8, 6)) {
        assert(!overlay && !slide_ui_native_texture);
        return false;
    }
    assert(overlay);
    SDL_SetRenderDrawColor(renderer, 9, 9, 9, 255);
    SDL_RenderClear(renderer);
    overlay(renderer);
    /* 4:3 in a wide window: the picture in the middle, black beside it. */
    assert(pixel(WIDTH / 2, HEIGHT / 2) == 0x112233 && pixel(1, HEIGHT / 2) == 0);
    SDL_DestroyTexture(slide_ui_native_texture);
    slide_ui_native_texture = NULL;
    return true;
}

static bool portrait_found(void)
{
    char path[TIG_MAX_PATH];
    return modern_media_path(MODERN_MEDIA_PORTRAIT, "face.bmp", 0, path, sizeof(path));
}

static void expect(bool slides, bool map, bool portraits)
{
    assert(slide_shown() == slides && world_map_ready() == map && portrait_found() == portraits);
}

static void replace(const char* from, const char* to)
{
    assert(SDL_CopyFile(from, to));
    world_map_clear();
}

static void check_terrain(void)
{
    const Uint32 key = tig_color_make(255, 0, 255), mark = tig_color_make(0, 255, 0), land = 0x777777;
    for (int i = 0; i < MAP * MAP; i++)
        tile.pixels[i] = land;
    /* The classic map (pass 0) keeps its terrain whatever the modern view asked for. */
    const struct {
        int pass;
        bool hidden;
        Uint32 ground;
    } cases[] = { { 0, false, land }, { 0, true, land }, { 1, false, land }, { 1, true, key }, { 2, false, land }, { 2, true, key } };
    for (size_t i = 0; i < SDL_arraysize(cases); i++) {
        terrain_blits = 0;
        modern_map_render_pass = cases[i].pass;
        modern_map_terrain_hidden = cases[i].hidden;
        wmap_world_refresh_rect(NULL);
        assert(terrain_blits == (cases[i].ground == land));
        assert(window.pixels[5] == cases[i].ground);
        assert(window.pixels[0] == (cases[i].pass == 2 ? mark : cases[i].ground));
    }

    assert(world_logs > 0);

    /* The last case is what the modern continent view composes: the picture
     * where the terrain was, and the game's own mark on top of it. */
    assert(world_map_ready());
    SDL_Texture* marks = map_overlay_texture(&window);
    const SDL_FRect whole = { 0, 0, MAP, MAP }, dest = { 0, 0, 32, 32 };
    assert(marks);
    SDL_SetTextureScaleMode(marks, SDL_SCALEMODE_NEAREST);
    world_map_draw(whole, dest);
    SDL_RenderTexture(renderer, marks, NULL, &dest);
    assert(pixel(2, 2) == mark && pixel(12, 12) == 0x0000ff);
    SDL_DestroyTexture(marks);

    /* The picture has two pixels per map pixel. The town at map pixel 2,1 has a
     * colour of its own and must fill the view of exactly that pixel. */
    world_map_draw((SDL_FRect) { 2, 1, 1, 1 }, dest);
    assert(world_map_scale == 2 && pixel(16, 16) == 0xff0000);
    world_map_draw((SDL_FRect) { 1, 1, 1, 1 }, dest);
    assert(pixel(8, 16) == 0x0000ff);
}

int main(void)
{
    SDL_Surface* surface = SDL_CreateSurface(WIDTH, HEIGHT, SDL_PIXELFORMAT_RGBA32);
    renderer = SDL_CreateSoftwareRenderer(surface);
    assert(renderer);
    const char* slide = "modern-ui/hd-slides/arcanum-tale.png";
    const char* map = "modern-ui/hd-worldmap/arcanum-chunks.png";

    expect(false, false, true);
    replace("slide.png", slide);
    expect(true, false, true);
    replace("map.png", map);
    expect(true, true, true);
    check_terrain();

    /* Each switch moves only its own kind. */
    assert(modern_media_slides_set(false));
    expect(false, true, true);
    assert(modern_media_world_map_set(false));
    expect(false, false, true);
    assert(modern_media_slides_set(true) && modern_media_portraits_set(false));
    expect(true, false, false);
    assert(modern_media_world_map_set(true) && modern_media_portraits_set(true));
    expect(true, true, true);
    assert(modern_visual_maps_set(false) && modern_media_movies_set(false) && modern_media_set(false));
    expect(true, true, true);

    /* The master hides everything and keeps the choices. */
    assert(modern_visual_improvements_set(false));
    expect(false, false, false);
    assert(modern_media_slides_enabled() && modern_media_world_map_enabled());
    assert(modern_visual_improvements_set(true));
    expect(true, true, true);

    /* Another module has its own pictures under the same names. */
    module = "Vormantown";
    expect(false, false, true);
    module = "Arcanum";
    expect(true, true, true);

    replace("broken.png", slide);
    expect(false, true, true);
    replace("wide.png", slide);
    int decoded = png_decodes;
    expect(false, true, true);
    assert(png_decodes == decoded); /* oversized dimension never enters decoder */
    replace("giant.png", slide);
    expect(false, true, true);
    assert(png_decodes == decoded);
    replace("map.png", slide);
    expect(false, true, true);
    assert(png_decodes == decoded);
    SDL_Surface* original = SDL_CreateSurface(8, 6, SDL_PIXELFORMAT_RGBA32);
    assert(original);
    size_t budget = 16 * 12 * 4;
    CreditPage wrong = { 0 }, hd = { 0 }, fallback = { 0 };
    credit_load_page_image(&wrong, "slide\\Tale.BMP", original, &budget);
    assert(wrong.image && wrong.scale_x == 1 && wrong.scale_y == 1);
    assert(png_decodes == decoded && budget == 16 * 12 * 4);
    replace("slide.png", slide);
    credit_load_page_image(&hd, "slide\\Tale.BMP", original, &budget);
    assert(hd.image && hd.scale_x == 2 && hd.scale_y == 2);
    assert(png_decodes == decoded + 1 && budget == 0);
    credit_load_page_image(&fallback, "slide\\Tale.BMP", original, &budget);
    assert(fallback.image && fallback.scale_x == 1 && fallback.scale_y == 1);
    assert(png_decodes == decoded + 1 && budget == 0);
    SDL_DestroyTexture(wrong.image);
    SDL_DestroyTexture(hd.image);
    SDL_DestroyTexture(fallback.image);
    SDL_DestroySurface(original);
    replace("broken.png", map);
    expect(true, false, true);
    replace("wide.png", map);
    expect(true, false, true);
    replace("slide.png", map); /* Not the shape of this map. */
    expect(true, false, true);
    replace("map.png", map);
    expect(true, true, true);

    world_map_clear();
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
    puts("{\"slides\":\"ok\",\"world_map\":\"ok\",\"independent\":true,\"fallback\":\"original\",\"pixel_renderer\":\"SDL software\"}");
    return 0;
}
