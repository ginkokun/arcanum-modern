#include <math.h>
/* Non-HD "worldcopy": real flip on SDL's software renderer, with edge,
 * presentation and overlay controls. */
static int wc_overlays, wc_index;
static void wc_overlay(SDL_Renderer* r)
{
    ++wc_overlays;
    SDL_FRect box = { 10, 10, 20, 20 };
    CHECK(SDL_SetRenderDrawColor(r, 255, 255, 255, 255) && SDL_RenderFillRect(r, &box));
}
static void wc_fill(void)
{
    SDL_Surface* s = tig_video_state.surface;
    for (int y = 0; y < s->h; ++y) {
        uint32_t* row = (uint32_t*)((Uint8*)s->pixels + y * s->pitch);
        for (int x = 0; x < s->w; ++x)
            row[x] = 0xff000000u | ((x * 5 + 1) & 0xff) << 16 | ((y * 3 + 1) & 0xff) << 8 | 0x40;
    }
}
static bool wc_black(SDL_Surface* output, int x, int y)
{
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(output, x, y, &r, &g, &b, &a));
    return !(r || g || b);
}
static bool wc_stripe(SDL_Surface* output)
{
    for (int y = 0; y < output->h; ++y)
        if (wc_black(output, 0, y) || wc_black(output, output->w - 1, y)) return true;
    for (int x = 0; x < output->w; ++x)
        if (wc_black(output, x, 0) || wc_black(output, x, output->h - 1)) return true;
    return false;
}
static void wc_check(SDL_Surface* output, int logical_w, int logical_h)
{
    int w, h;
    SDL_RendererLogicalPresentation mode;
    CHECK(SDL_GetRenderLogicalPresentation(tig_video_state.renderer, &w, &h,
        &mode));
    CHECK(w == logical_w && h == logical_h && mode == SDL_LOGICAL_PRESENTATION_STRETCH);
    CHECK(!wc_stripe(output));
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(output, 20 * output->w / logical_w,
        20 * output->h / logical_h, &r, &g, &b, &a));
    CHECK(r == 255 && g == 255 && b == 255);
    ++wc_index;
}
static void wc_run_surface(int output_w, int output_h, int logical_w,
    int logical_h, bool old_control)
{
    SDL_Surface* output = SDL_CreateSurface(output_w, output_h, SDL_PIXELFORMAT_XRGB8888);
    CHECK(output);
    SDL_Renderer* renderer = SDL_CreateSoftwareRenderer(output);
    CHECK(renderer);
    tig_video_state.renderer = renderer;
    tig_video_state.surface = NULL;
    tig_video_state.texture = NULL;
    CHECK(tig_video_resize_logical(logical_w, logical_h) == TIG_OK);
    wc_fill();
    int overlays = wc_overlays, presents = present_count;
    CHECK(tig_video_flip() == TIG_OK);
    CHECK(wc_overlays == overlays + 1 && present_count == presents + 1);
    CHECK(SDL_FlushRenderer(renderer));
    wc_check(output, logical_w, logical_h);
    if (old_control) {
        CHECK(SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255) && SDL_RenderClear(renderer));
        CHECK(SDL_RenderTexture(renderer, tig_video_state.texture, NULL, NULL));
        CHECK(SDL_FlushRenderer(renderer));
        CHECK(wc_stripe(output));
    }
    SDL_DestroyTexture(tig_video_state.texture);
    SDL_DestroySurface(tig_video_state.surface);
    tig_video_state.texture = NULL;
    tig_video_state.surface = NULL;
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(output);
}
static void wc_run_resize(void)
{
    CHECK(SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy") && SDL_InitSubSystem(SDL_INIT_VIDEO));
    SDL_Window* window = SDL_CreateWindow("world copy", 1920, 1080, SDL_WINDOW_RESIZABLE);
    CHECK(window);
    SDL_Renderer* renderer = SDL_CreateRenderer(window, "software");
    CHECK(renderer);
    tig_video_state.renderer = renderer;
    tig_video_state.surface = NULL;
    tig_video_state.texture = NULL;
    CHECK(tig_video_resize_logical(1280, 720) == TIG_OK);
    wc_fill();
    for (int step = 0; step < 2; ++step) {
        if (step) {
            CHECK(SDL_SetWindowSize(window, 2560, 1440) && SDL_SyncWindow(window));
            SDL_PumpEvents();
        }
        int overlays = wc_overlays, presents = present_count;
        CHECK(tig_video_flip() == TIG_OK && wc_overlays == overlays + 1 && present_count == presents + 1);
        SDL_Surface* output = SDL_RenderReadPixels(renderer, NULL);
        CHECK(output);
        CHECK(output->w == (step ? 2560 : 1920) && output->h == (step ? 1440 : 1080));
        wc_check(output, 1280, 720);
        SDL_DestroySurface(output);
    }
    SDL_DestroyTexture(tig_video_state.texture);
    SDL_DestroySurface(tig_video_state.surface);
    tig_video_state.texture = NULL;
    tig_video_state.surface = NULL;
    SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window);
    SDL_QuitSubSystem(SDL_INIT_VIDEO);
}
static void test_world_copy(void)
{
    work_test = true;
    slide_overlay = cursor_overlay = NULL;
    native_overlay = wc_overlay;
    tig_fade_state.enabled = false;
    wc_run_surface(1920, 1080, 1670, 940, true);
    const int sizes[][2] = { { 1920, 1080 }, { 1280, 800 }, { 1365, 767 } };
    for (size_t i = 0; i < SDL_arraysize(sizes); ++i) {
        int w = sizes[i][0], h = sizes[i][1];
        float scale = fmaxf(1, fmaxf(800.0f / w, 600.0f / h));
        int bw = (int)lroundf(w * scale), bh = (int)lroundf(h * scale);
        for (int z = 55; z <= 165; z += 10) {
            float zoom = fmaxf(fmaxf(.5f, fmaxf(bw / 4096.0f, bh / 4096.0f)),
                fminf(fminf(bw / 800.0f, bh / 600.0f), z / 100.0f));
            wc_run_surface(w, h, (int)lroundf(bw / zoom), (int)lroundf(bh / zoom),
                false);
        }
    }
    wc_run_resize();
    printf("PASS: worldcopy edges, presentation, overlay and resize; %d frames\n",
        wc_index);
}
