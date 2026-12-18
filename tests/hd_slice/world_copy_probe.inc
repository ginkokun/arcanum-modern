/* Non-HD oracle mode "worldcopy": the real tig_video_flip and
 * tig_video_resize_logical on SDL's software renderer, 1670x940 logical on a
 * 1920x1080 output (#28). Faults come from world_copy_faults.inc. */
enum { WC_OUT_W = 1920,
    WC_OUT_H = 1080,
    WC_W = 1670,
    WC_H = 940 };
static SDL_Surface* wc_output;
static int wc_overlays;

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
        uint32_t* p = (uint32_t*)((Uint8*)s->pixels + y * s->pitch);
        for (int x = 0; x < s->w; ++x)
            p[x] = 0xff000000u | ((x * 5 + 1) & 0xff) << 16 | ((y * 3 + 1) & 0xff) << 8 | 0x40;
    }
}

typedef struct {
    int rc, presents, overlays;
    uint32_t* pixels;
} WcFrame;

static WcFrame wc_frame(void)
{
    int presents = present_count, overlays = wc_overlays;
    WcFrame f = { tig_video_flip(), present_count - presents, wc_overlays - overlays, NULL };
    CHECK(SDL_FlushRenderer(tig_video_state.renderer));
    size_t bytes = (size_t)WC_OUT_W * WC_OUT_H * 4;
    f.pixels = malloc(bytes);
    CHECK(f.pixels);
    for (int y = 0; y < WC_OUT_H; ++y)
        memcpy(f.pixels + y * WC_OUT_W, (Uint8*)wc_output->pixels + y * wc_output->pitch, WC_OUT_W * 4);
    return f;
}

static bool wc_same(const WcFrame* a, const WcFrame* b)
{
    return !memcmp(a->pixels, b->pixels, (size_t)WC_OUT_W * WC_OUT_H * 4);
}

/* #28: the clear colour shows on the last output column or row. */
static bool wc_stripe(const WcFrame* f)
{
    for (int y = 0; y < WC_OUT_H; ++y)
        if (!(f->pixels[y * WC_OUT_W + WC_OUT_W - 1] & 0xffffff)) return true;
    for (int x = 0; x < WC_OUT_W; ++x)
        if (!(f->pixels[(WC_OUT_H - 1) * WC_OUT_W + x] & 0xffffff)) return true;
    return false;
}

static void wc_shown(const WcFrame* f) { CHECK(f->rc == TIG_OK && f->presents == 1 && f->overlays == 1); }
static void wc_withheld(const WcFrame* f) { CHECK(f->rc == TIG_ERR_GENERIC && !f->presents && !f->overlays); }

static void wc_intact(void)
{
    int w, h;
    SDL_RendererLogicalPresentation m;
    CHECK(SDL_GetRenderLogicalPresentation(tig_video_state.renderer, &w, &h, &m));
    CHECK(w == WC_W && h == WC_H && m == SDL_LOGICAL_PRESENTATION_STRETCH);
}

/* One withheld frame, then the logical copy (== logical), then pixels (== pixel). */
static void wc_recovers(const WcFrame* pixel, const WcFrame* logical)
{
    WcFrame a = wc_frame(), b = wc_frame();
    wc_shown(&a);
    wc_shown(&b);
    wc_intact();
    CHECK(wc_same(&a, logical) && wc_same(&b, pixel) && !wc_stripe(&b));
    free(a.pixels);
    free(b.pixels);
}

/* Restore refused, then the window is resized with the same aspect before the
 * next frame: the re-assert must accept the new output (dummy video driver). */
static void test_world_copy_resize(void)
{
    CHECK(SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy") && SDL_InitSubSystem(SDL_INIT_VIDEO));
    SDL_Window* window = SDL_CreateWindow("world copy", 1920, 1080, SDL_WINDOW_RESIZABLE);
    CHECK(window);
    SDL_Renderer* r = SDL_CreateRenderer(window, "software");
    CHECK(r);
    SDL_Renderer* old = tig_video_state.renderer;
    tig_video_state.renderer = r;
    CHECK(tig_video_resize_logical(1280, 720) == TIG_OK);
    wc_fill();
    unsigned long long pixels = world_copy_state.pixel, failed = world_copy_state.failed;
    WcFrame f = wc_frame();
    wc_shown(&f);
    CHECK(world_copy_state.pixel == pixels + 1);
    free(f.pixels);
    wcf.fail_restore = 1;
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    CHECK(SDL_SetWindowSize(window, 2560, 1440) && SDL_SyncWindow(window));
    SDL_PumpEvents();
    int w, h;
    CHECK(SDL_GetCurrentRenderOutputSize(r, &w, &h) && w == 2560 && h == 1440);
    /* N11, stale view: the cached rectangle and current size still say 1920x1080
     * although the backend reports 2560x1440. Withheld, nothing drawn. */
    wcf.stale = true;
    wcf.stale_w = 1920;
    wcf.stale_h = 1080;
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    CHECK(world_copy_state.restore_pending && world_copy_state.failed == failed + 2);
    wcf.stale = false;
    f = wc_frame();
    wc_shown(&f);
    CHECK(!world_copy_state.restore_pending && world_copy_state.failed == failed + 2);
    free(f.pixels);
    f = wc_frame();
    wc_shown(&f);
    CHECK(world_copy_state.pixel == pixels + 2);
    free(f.pixels);
    SDL_FRect rect;
    CHECK(SDL_GetRenderLogicalPresentationRect(r, &rect) && rect.w == 2560 && rect.h == 1440);
    SDL_DestroyTexture(tig_video_state.texture);
    tig_video_state.texture = NULL;
    SDL_DestroyRenderer(r);
    SDL_DestroyWindow(window);
    tig_video_state.renderer = old;
}

static void test_world_copy(void)
{
    work_test = true; /* No transcript rows. */
    slide_overlay = cursor_overlay = NULL;
    native_overlay = wc_overlay;
    wc_output = SDL_CreateSurface(WC_OUT_W, WC_OUT_H, SDL_PIXELFORMAT_XRGB8888);
    CHECK(wc_output);
    tig_video_state.renderer = SDL_CreateSoftwareRenderer(wc_output);
    CHECK(tig_video_state.renderer);
    tig_video_state.texture = NULL;
    CHECK(tig_video_resize_logical(WC_W, WC_H) == TIG_OK);
    wc_fill();

    /* N1 and references: the pixel path has no stripe; the logical copy is the #28 frame. */
    WcFrame pixel = wc_frame();
    wc_shown(&pixel);
    CHECK(!wc_stripe(&pixel) && world_copy_state.pixel == 1);
    world_copy_state.latched = true;
    WcFrame logical = wc_frame();
    wc_shown(&logical);
    CHECK(wc_stripe(&logical) && !wc_same(&pixel, &logical));
    world_copy_rearm();

    /* N5': restore refused, false result. */
    wcf.fail_restore = 1;
    WcFrame f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    CHECK(world_copy_state.failed == 1);
    wc_recovers(&pixel, &logical);

    /* N5': restore reports success, getter returns another mode. */
    wcf.lie_restore = 1;
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    CHECK(world_copy_state.failed == 2);
    wc_recovers(&pixel, &logical);

    /* N6': the output-pixel draw fails; the mode is restored before returning. */
    wcf.fail_draw = 1;
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    wc_intact();
    CHECK(world_copy_state.failed == 3 && !world_copy_state.restore_pending);
    wc_recovers(&pixel, &logical);

    /* N11: the re-assert fails too: withheld and counted, nothing drawn. */
    wcf.fail_restore = 2;
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    f = wc_frame();
    wc_withheld(&f);
    free(f.pixels);
    CHECK(world_copy_state.failed == 5 && !wcf.fail_restore);
    wc_recovers(&pixel, &logical);

    /* Disable refused, original mode verified: shown through the logical copy. */
    wcf.fail_disable = 1;
    f = wc_frame();
    wc_shown(&f);
    CHECK(wc_same(&f, &logical) && world_copy_state.refused == 1);
    free(f.pixels);
    f = wc_frame();
    wc_shown(&f);
    CHECK(wc_same(&f, &pixel));
    free(f.pixels);

    /* N10: persistent fault: exactly three withheld frames, then the logical copy until a resize. */
    unsigned long long failed = world_copy_state.failed;
    wcf.draw_always = true;
    int withheld = 0;
    for (int i = 0; i < 12; ++i) {
        f = wc_frame();
        if (f.rc != TIG_OK) {
            wc_withheld(&f);
            ++withheld;
        } else {
            wc_shown(&f);
            if (withheld == 3) CHECK(wc_same(&f, &logical));
        }
        free(f.pixels);
    }
    CHECK(withheld == 3 && world_copy_state.latched && world_copy_state.failed == failed + 3);
    wcf.draw_always = false;
    f = wc_frame();
    wc_shown(&f);
    CHECK(wc_same(&f, &logical));
    free(f.pixels);
    unsigned long long pixels = world_copy_state.pixel;
    CHECK(tig_video_resize_logical(WC_W, WC_H) == TIG_OK);
    wc_fill();
    f = wc_frame();
    wc_shown(&f);
    CHECK(wc_same(&f, &pixel) && world_copy_state.pixel == pixels + 1);
    free(f.pixels);

    /* N4a: viewport, clip or scale left set: logical copy, shown, counted as a skip. */
    SDL_Renderer* r = tig_video_state.renderer;
    for (int k = 0; k < 3; ++k) {
        unsigned long long skipped = world_copy_state.skipped;
        SDL_Rect area = { 0, 0, 100, 100 };
        if (k == 0)
            CHECK(SDL_SetRenderViewport(r, &area));
        else if (k == 1)
            CHECK(SDL_SetRenderClipRect(r, &area));
        else
            CHECK(SDL_SetRenderScale(r, 2, 2));
        f = wc_frame();
        wc_shown(&f);
        free(f.pixels);
        CHECK(world_copy_state.skipped == skipped + 1);
        CHECK(SDL_SetRenderViewport(r, NULL) && SDL_SetRenderClipRect(r, NULL) && SDL_SetRenderScale(r, 1, 1));
    }

    /* N4b: a texture target left active: logical copy, TIG_OK as in fork 2127cba. */
    SDL_Texture* target = SDL_CreateTexture(r, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_TARGET, 8, 8);
    CHECK(target && SDL_SetRenderTarget(r, target));
    unsigned long long skipped = world_copy_state.skipped;
    f = wc_frame();
    /* One Present attempt, refused by SDL; the caller's target is left as it was. */
    CHECK(f.rc == TIG_OK && f.overlays == 1 && f.presents == 1 && !last_present_ok);
    CHECK(SDL_GetRenderTarget(r) == target && world_copy_state.skipped == skipped + 1);
    free(f.pixels);
    CHECK(SDL_SetRenderTarget(r, NULL));
    SDL_DestroyTexture(target);
    f = wc_frame();
    wc_shown(&f);
    CHECK(wc_same(&f, &pixel));
    free(f.pixels);

    free(pixel.pixels);
    free(logical.pixels);
    test_world_copy_resize();
    printf("PASS: world copy N1, N4a, N4b, N5' (both forms), N6', N10, N11 and refusal on the real flip;"
           " pixel=%llu skipped=%llu refused=%llu failed=%llu\n",
        world_copy_state.pixel,
        world_copy_state.skipped, world_copy_state.refused, world_copy_state.failed);
}
