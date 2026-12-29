#include <math.h>

/* Exercise the active world branch of modern_ui.c on the actual software
 * output. No SDL window: the menu size path must not supply a default. */
static bool enabled = true, in_game = true, window = true;
static int zoom_base_width, zoom_base_height, zoom_failed_width, zoom_failed_height;
static float world_zoom, zoom_factor, zoom_anchor_x, zoom_anchor_y;
static bool zoom_started, zoom_pending;
static SDL_Renderer* renderer;
static bool intgame_is_compact_interface(void) { return false; }
static int hrp_iso_window_width_get(void) { return 800; }
static int hrp_iso_window_height_get(void) { return 600; }
static bool modern_world_resize(int w, int h, float x, float y)
{
    CHECK(x == .5f && y == .5f);
    return SDL_SetRenderLogicalPresentation(renderer, w, h, SDL_LOGICAL_PRESENTATION_LETTERBOX);
}
/* Upstream diagnostic only; the oracle writes no log file. */
static void world_zoom_log(int w, int h, bool resized)
{
    (void)w;
    (void)h;
    (void)resized;
}
#define SDL_GetWindowSize(...) false
#include "classic_zoom.inc"
#undef SDL_GetWindowSize

/* Exercise the same SDL mouse-motion conversion and integer cast as message.c. */
static SDL_Point edge_pick(SDL_Renderer* renderer, int x, int y)
{
    float u, v;
    CHECK(SDL_RenderCoordinatesFromWindow(renderer, (float)x, (float)y, &u, &v));
    return (SDL_Point){ (int)u, (int)v };
}

static void test_world_scale(int w, int h, int width, int height, SDL_ScaleMode expected, bool startup)
{
    TigVideoState saved = tig_video_state;
    SDL_Surface* box = SDL_CreateSurface(width, height, SDL_PIXELFORMAT_XRGB8888);
    SDL_Renderer* r = SDL_CreateSoftwareRenderer(box);
    CHECK(box && r);
    if (startup) {
        renderer = r;
        world_zoom = zoom_factor = 1;
        zoom_failed_width = zoom_failed_height = 0;
        zoom_started = zoom_pending = false;
        world_zoom_sync();
        renderer = NULL;
        int logical_w, logical_h;
        SDL_RendererLogicalPresentation mode;
        CHECK(zoom_started && world_zoom == (float)height / 720);
        CHECK(SDL_GetRenderLogicalPresentation(r, &logical_w, &logical_h, &mode)
            && mode == SDL_LOGICAL_PRESENTATION_LETTERBOX && logical_w == w && logical_h == h);
    } else {
        CHECK(SDL_SetRenderLogicalPresentation(r, w, h, SDL_LOGICAL_PRESENTATION_LETTERBOX));
    }
    SDL_Surface* front = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_XRGB8888);
    CHECK(front);
    tig_video_state.renderer = r;
    tig_video_state.surface = front;
    tig_video_state.texture = SDL_CreateTexture(r, front->format, SDL_TEXTUREACCESS_STREAMING, w, h);
    CHECK(tig_video_state.texture && SDL_SetTextureScaleMode(tig_video_state.texture, SDL_SCALEMODE_NEAREST));
    hd_targets_configure(0, 0);
    CHECK(SDL_FillSurfaceRect(front, NULL, 0x123456) && !tig_video_flip() && published.reason == HD_CLASSIC);
    SDL_Surface* classic = SDL_DuplicateSurface(box);
    CHECK(classic && classic->pitch == box->pitch);
    size_t bytes = (size_t)box->pitch * height;
    SDL_Point edges[] = { { 0, height / 2 }, { width - 1, height / 2 }, { width / 2, 0 }, { width / 2, height - 1 } };
    SDL_Point picks[SDL_arraysize(edges)];
    for (size_t i = 0; i < SDL_arraysize(edges); ++i)
        picks[i] = edge_pick(r, edges[i].x, edges[i].y);
    if (width == 1920 && height == 1080) {
        CHECK(picks[0].x == 0 && picks[1].x == 1279 && picks[2].y == 0 && picks[3].y == 719);
    }

    hd_targets_configure(64u * 1024 * 1024, 4096);
    const HdTarget* t = hd_target_begin(front, NULL);
    CHECK(t);
    for (int y = 0; y < t->h; ++y) {
        uint32_t* row = t->pixels + y * (t->pitch / 4);
        for (int x = 0; x < t->w; ++x)
            row[x] = ((x ^ y) & 1) ? 0xff0000 : 0x0000ff;
    }
    hd_target_finish(front, t->order, true);

    /* Independent full-output reference. At exact 2x this is the original
     * nearest streaming upload, without the new mode chooser. */
    SDL_Texture* reference = SDL_CreateTexture(r, front->format, SDL_TEXTUREACCESS_STREAMING, t->w, t->h);
    CHECK(reference && SDL_SetTextureScaleMode(reference, expected)
        && SDL_SetRenderDrawColor(r, 0, 0, 0, SDL_ALPHA_OPAQUE)
        && SDL_UpdateTexture(reference, NULL, t->pixels, t->pitch)
        && SDL_RenderClear(r) && SDL_RenderTexture(r, reference, NULL, NULL) && SDL_RenderPresent(r));
    SDL_Surface* oracle = SDL_DuplicateSurface(box);
    CHECK(oracle && oracle->pitch == box->pitch && memcmp(oracle->pixels, classic->pixels, bytes));
    SDL_DestroyTexture(reference);

    for (int pass = 0; pass < 2; ++pass) {
        /* A cached streaming texture can carry the filter from another output. */
        if (pass) CHECK(SDL_SetTextureScaleMode(physical, expected == SDL_SCALEMODE_LINEAR ? SDL_SCALEMODE_NEAREST : SDL_SCALEMODE_LINEAR));
        /* An overlay's last colour must not reach the letterbox margins. */
        CHECK(SDL_SetRenderDrawColor(r, 83, 113, 213, 255));
        CHECK(SDL_FillSurfaceRect(box, NULL, 0) && !tig_video_flip());
        if (startup && pass == 0) {
            HdPublication result = tig_video_publication();
            fprintf(stderr, "S4 world output=%dx%d zoom=%.6f logical=%dx%d reason=%s code=%d\n",
                width, height, world_zoom, w, h, result.hd && result.reason == HD_READY ? "HD" : "fallback", result.reason);
        }
        CHECK(published.hd && published.reason == HD_READY);
        SDL_ScaleMode mode;
        CHECK(SDL_GetTextureScaleMode(physical, &mode) && mode == expected);
        CHECK(!memcmp(box->pixels, oracle->pixels, bytes));
        for (size_t i = 0; i < SDL_arraysize(edges); ++i) {
            SDL_Point pick = edge_pick(r, edges[i].x, edges[i].y);
            CHECK(pick.x == picks[i].x && pick.y == picks[i].y);
        }
    }

    hd_targets_configure(0, 0);
    CHECK(SDL_SetRenderDrawColor(r, 83, 113, 213, 255));
    CHECK(!tig_video_flip() && published.reason == HD_CLASSIC && !memcmp(box->pixels, classic->pixels, bytes));
    SDL_DestroySurface(classic);
    SDL_DestroySurface(oracle);
    SDL_DestroyRenderer(r);
    SDL_DestroySurface(front);
    SDL_DestroySurface(box);
    tig_video_state = saved;
}
