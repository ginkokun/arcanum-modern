/* Real request paths and SDL/PNG rendering, with asset-free stand-ins for
 * archived ART, BMP, and the blocking movie backend. No game or display. */
#undef NDEBUG
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <SDL3/SDL.h>
#include "../movie_test_subtitles.inc"

#include "ui/modern_media.h"
#include "ui/modern_portrait_image.inc"

enum {
    TIG_OK = 0,
    TIG_ART_TYPE_ITEM = 1,
    TIG_ART_TYPE_INTERFACE = 5,
    TIG_ART_ITEM_DISPOSITION_INVENTORY = 2,
    TIG_MAX_PATH = 260,
    GAME_MOVIE_FADE_IN = 1,
    GAME_MOVIE_FADE_OUT = 2,
    GAME_MOVIE_IGNORE_KEYBOARD = 4,
    GAME_MOVIE_NO_FINAL_FLIP = 8,
    TIG_MOVIE_FADE_IN = 1,
    TIG_MOVIE_FADE_OUT = 2,
    TIG_MOVIE_IGNORE_KEYBOARD = 4,
    TIG_MOVIE_NO_FINAL_FLIP = 8,
};
typedef unsigned GameMovieFlags;
typedef int tig_art_id_t;
typedef struct ArtTexture {
    tig_art_id_t id;
    SDL_Texture* texture;
    int width, height;
    size_t png_bytes;
    Uint64 used;
    size_t png_retry;
} ArtTexture;
typedef struct HdPortrait {
    int number, width, height;
    SDL_Texture* texture;
    Uint64 age;
} HdPortrait;
typedef struct TigArtFrameData {
    int width, height;
} TigArtFrameData;
typedef struct TigRect {
    int x, y, w, h;
} TigRect;
typedef struct TigVideoBufferCreateInfo {
    int width, height;
    Uint32 background_color;
} TigVideoBufferCreateInfo;
typedef struct TigVideoBufferData {
    void* pixels;
    int pitch;
} TigVideoBufferData;
typedef Uint32 TigVideoBuffer;
typedef struct TigArtBlitInfo {
    tig_art_id_t art_id;
    TigRect* src_rect;
    TigRect* dst_rect;
    TigVideoBuffer* dst_video_buffer;
} TigArtBlitInfo;

static SDL_Renderer* renderer;
static ArtTexture arts[8];
static int art_count;
static size_t art_png_bytes;
static Uint64 art_frame = 1;
static size_t art_png_staging_bytes;
static unsigned art_png_texture_failures;
static unsigned art_reclaim_logs;
static HdPortrait hd_portraits[8];
static Uint64 hd_portrait_clock;
static SDL_Texture* portrait_texture;
static int portrait_number = -1;
static int portrait_width, portrait_height;
static unsigned red;
static Uint32 last_rgba, media_rgba[4];
static int movie_original, movie_replacement, sound_locks, movie_prepare_calls;
static char movie_prepared_path[TIG_MAX_PATH];

static int name_resolve_path(tig_art_id_t id, char* path, size_t size)
{
    SDL_snprintf(path, size, "art\\item\\%s.art", id == 1 ? "ICON" : "missing");
    return TIG_OK;
}
static void portrait_path(int id, char* path, size_t size, int width)
{
    assert(width == 64 || width == 128);
    SDL_snprintf(path, size, "art\\portrait\\%s.bmp", id == 1 ? "face" : "missing");
}
static int tig_art_type(tig_art_id_t id) { return id == 3 ? 0 : TIG_ART_TYPE_ITEM; }
static int tig_art_num_get(tig_art_id_t id) { return id; }
static int tig_art_item_id_disposition_get(tig_art_id_t id)
{
    (void)id;
    return TIG_ART_ITEM_DISPOSITION_INVENTORY;
}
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
static int tig_art_id_palette_get(tig_art_id_t id) { return id == 1 ? 2 : 0; }
static int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data)
{
    (void)id;
    *data = (TigArtFrameData) { 1, 1 };
    return TIG_OK;
}
static Uint32 tig_color_make(unsigned r, unsigned g, unsigned b) { return (r << 16) | (g << 8) | b; }
static int tig_video_buffer_create(TigVideoBufferCreateInfo* ci, TigVideoBuffer** buffer)
{
    assert(ci->width == 1 && ci->height == 1);
    *buffer = malloc(sizeof(**buffer));
    assert(*buffer);
    **buffer = 0xFFA30000;
    return TIG_OK;
}
static void tig_video_buffer_destroy(TigVideoBuffer* buffer) { free(buffer); }
static void tig_video_buffer_lock(TigVideoBuffer* buffer) { (void)buffer; }
static void tig_video_buffer_unlock(TigVideoBuffer* buffer) { (void)buffer; }
static void tig_video_buffer_data(TigVideoBuffer* buffer, TigVideoBufferData* data) { *data = (TigVideoBufferData) { buffer, 4 }; }
static int tig_art_blit(TigArtBlitInfo* bi)
{
    (void)bi;
    return TIG_OK;
}
static int tig_video_buffer_load_from_bmp(const char* path, TigVideoBuffer** buffer, int flags)
{
    (void)path;
    assert(flags == 1);
    TigVideoBufferCreateInfo ci = { 1, 1, 0 };
    return tig_video_buffer_create(&ci, buffer);
}
static SDL_Texture* rgba_texture(int w, int h, Uint32* pixels);
static SDL_Texture* texture_from_buffer(TigVideoBuffer* buffer, int* width, int* height)
{
    *width = *height = 1;
    return rgba_texture(1, 1, buffer);
}
static void fill(SDL_FRect rect, SDL_Color color)
{
    (void)rect;
    (void)color;
}
static void outline(SDL_FRect rect, SDL_Color color)
{
    (void)rect;
    (void)color;
}
static const SDL_Color GOLD = { 0 };
#define tig_debug_printf(...) ((void)0)

static unsigned texture_red(SDL_Texture* texture)
{
    assert(texture && SDL_RenderTexture(renderer, texture, NULL, NULL));
    SDL_Surface* readback = SDL_RenderReadPixels(renderer, NULL);
    assert(readback);
    Uint8 r, g, b, a;
    assert(SDL_ReadSurfacePixel(readback, 0, 0, &r, &g, &b, &a));
    SDL_DestroySurface(readback);
    last_rgba = ((Uint32)r << 24) | ((Uint32)g << 16) | ((Uint32)b << 8) | a;
    return r;
}
static void fitted_texture(SDL_Texture* texture, int w, int h, SDL_FRect rect)
{
    (void)w;
    (void)h;
    (void)rect;
    red = texture_red(texture);
}

static bool tig_file_extract(const char* resource, char* path)
{
    assert(SDL_strncmp(resource, "movies\\", 7) == 0);
    SDL_strlcpy(path, "synthetic-archive-movie", TIG_MAX_PATH);
    return true;
}
static void gsound_lock(void) { sound_locks++; }
static void gsound_unlock(void) { sound_locks--; }
// Name mapping performs no I/O. Model the preparation handover before sound
// is locked; check-replacement-movie tests the real native worker and deadline.
static bool modern_movie_prepare_at(const char* path, int track, uint64_t deadline)
{
    (void)deadline;
    assert(track == 0 && !sound_locks && !movie_prepared_path[0]);
    ++movie_prepare_calls;
    assert(strcmp(path, "modern-ui/hd-movies/Logo.bik") == 0 || strcmp(path, "modern-ui/hd-movies/Missing.bik") == 0);
    FILE* file = fopen(path, "rb");
    if (!file)
        return false;
    int marker = fgetc(file);
    fclose(file);
    if (marker != 'V')
        return false;
    SDL_strlcpy(movie_prepared_path, path, sizeof(movie_prepared_path));
    return true;
}
static void modern_movie_cancel(void) { movie_prepared_path[0] = 0; }
static int tig_movie_play(const char* path, unsigned flags, int track)
{
    assert(flags == TIG_MOVIE_NO_FINAL_FLIP && track == 0 && sound_locks == 1);
    ModernSubtitles* captions = modern_subtitles_take_movie();
    assert(captions && captions->track == track);
    modern_subtitles_close(captions);
    if (strcmp(path, "synthetic-archive-movie") == 0) {
        assert(!movie_prepared_path[0]);
        movie_original++;
        return TIG_OK;
    }
    assert(strcmp(path, "modern-ui/hd-movies/Logo.bik") == 0 || strcmp(path, "modern-ui/hd-movies/Missing.bik") == 0);
    assert(movie_prepared_path[0] && strcmp(path, movie_prepared_path) == 0);
    modern_movie_cancel();
    movie_replacement++;
    return TIG_OK;
}

#include "replacement_paths.inc"

static void check_movie(bool replacement)
{
    movie_original = movie_replacement = movie_prepare_calls = 0;
    bool prepare = modern_visual_improvements_enabled() && modern_media_movies_enabled();
    gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
    assert(!test_captions.open && !pending_captions);
    assert(movie_original == !replacement && movie_replacement == replacement && !sound_locks);
    assert(movie_prepare_calls == (int)prepare && !movie_prepared_path[0]);
    gmovie_play_path("movies\\Missing.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
    assert(!test_captions.open && !pending_captions);
    assert(movie_original == !replacement + 1 && movie_replacement == replacement);
    assert(movie_prepare_calls == 2 * (int)prepare && !movie_prepared_path[0] && !sound_locks);
}

static void check_media(bool icons, bool portraits, bool movies)
{
    assert(texture_red(art_get(1)->texture) == (icons ? 0x42 : 0xA3));
    media_rgba[0] = last_rgba;
    assert(texture_red(art_get(2)->texture) == 0xA3);
    media_rgba[1] = last_rgba;
    draw_portrait(1, (SDL_FRect) { 0, 0, 64, 64 });
    assert(red == (portraits ? 0x55 : 0xA3));
    media_rgba[2] = last_rgba;
    draw_portrait(2, (SDL_FRect) { 0, 0, 64, 64 });
    assert(red == 0xA3);
    media_rgba[3] = last_rgba;
    check_movie(movies);
}

static void install(const char* icon, const char* portrait, const char* movie)
{
    assert(SDL_RenamePath(icon, "modern-ui/hd-icons/icon.p2.png"));
    assert(SDL_RenamePath(portrait, "modern-ui/hd-portraits/face.png"));
    assert(SDL_RenamePath(movie, "modern-ui/hd-movies/Logo.bik"));
}

int main(int argc, char** argv)
{
    if (argc == 2 && strcmp(argv[1], "startup-off") == 0) {
        // This exercises the very first movie request, without creating SDL/UI.
        check_movie(false);
        assert(!modern_media_enabled() && !modern_media_movies_enabled() && modern_media_portraits_enabled());
        puts("{\"startup_movie\":\"original\",\"ui_initialized\":false}");
        return 0;
    }
    if (argc == 2 && strcmp(argv[1], "startup-master-off") == 0) {
        assert(!modern_visual_improvements_enabled() && modern_media_movies_enabled());
        check_movie(false);
        puts("{\"startup_movie\":\"original\",\"master_off\":true,\"ui_initialized\":false}");
        return 0;
    }
    SDL_Surface* surface = SDL_CreateSurface(1, 1, SDL_PIXELFORMAT_RGBA32);
    renderer = SDL_CreateSoftwareRenderer(surface);
    assert(renderer && modern_media_enabled());
    refresh_media_portraits();
    check_media(false, false, false);
    assert(art_get(3) != NULL); // A non-media cache entry must survive toggles.
    SDL_Texture* untouched = art_get(3)->texture;

    install("ok-icon.png", "ok-portrait.png", "ok-movie.bik");
    refresh_media_portraits(); // New synthetic file replaces the cached miss.
    check_media(false, true, true);
    SDL_Texture* retained_portrait = hd_portrait(1)->texture;
    assert(modern_media_set(false));
    refresh_media_art();
    check_media(false, true, true);
    assert(hd_portrait(1)->texture == retained_portrait);
    assert(modern_media_portraits_set(false));
    refresh_media_portraits();
    check_media(false, false, true);
    assert(modern_media_movies_set(false));
    check_media(false, false, false);
    Uint32 all_rows_off[SDL_arraysize(media_rgba)];
    memcpy(all_rows_off, media_rgba, sizeof(all_rows_off));
    assert(modern_media_set(true));
    refresh_media_art();
    check_media(true, false, false);
    SDL_Texture* retained_icon = art_get(1)->texture;
    assert(modern_media_portraits_set(true));
    refresh_media_portraits();
    check_media(true, true, false);
    assert(art_get(1)->texture == retained_icon);
    assert(modern_media_movies_set(true));
    check_media(true, true, true);
    assert(art_get(1)->texture == retained_icon);
    assert(art_get(3)->texture == untouched);

    // The master must select the very same asset/renderer fallbacks as all rows off.
    assert(modern_visual_improvements_set(false));
    refresh_media_art();
    refresh_media_portraits();
    assert(modern_media_enabled() && modern_media_portraits_enabled() && modern_media_movies_enabled());
    check_media(false, false, false);
    assert(memcmp(all_rows_off, media_rgba, sizeof(all_rows_off)) == 0);
    assert(art_get(3)->texture == untouched);
    assert(modern_visual_improvements_set(true));
    refresh_media_art();
    refresh_media_portraits();
    check_media(true, true, true);

    assert(modern_media_set(true));
    install("broken-icon.png", "broken-portrait.png", "broken-movie.bik");
    refresh_media_art();
    refresh_media_portraits();
    check_media(false, false, false);
    install("large-icon.png", "large-portrait.png", "large-movie.bik");
    refresh_media_art();
    refresh_media_portraits();
    check_media(false, false, false);
    assert(modern_media_movie_size(3840, 2160) && !modern_media_movie_size(4096, 4096));
    assert(!modern_media_movie_size(0, 100));

    assert(modern_media_set(false));
    assert(modern_media_movies_set(false));
    refresh_media_art();
    refresh_media_portraits();
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
    puts("{\"no_files\":\"original\",\"off\":\"original\",\"on\":\"replacement_where_available\","
         "\"off_again\":\"original\",\"broken\":\"original\",\"oversized\":\"original\","
         "\"movie_backend\":\"test_double\",\"pixel_renderer\":\"SDL software\",\"master_off_rgba_identical\":true}");
    return 0;
}
