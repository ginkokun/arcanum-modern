/* The actual logical resize, game draw and TIG publish functions, with a
 * synthetic world and pack mount, on a memory-only SDL software renderer. */
static bool f9_nested_hold;

static void draw_resized_world(GameDrawInfo* draw)
{
    if (f9_nested_hold) {
        CHECK((*draw->rects)->rect.width == world.frame.width && (*draw->rects)->rect.height == world.frame.height);
        uint64_t serial = published.serial;
        CHECK(tig_video_flip() && published.serial == serial);
        f9_nested_hold = false;
    }
    CHECK(!tig_video_buffer_fill(&world, NULL, 0x203040));
    const HdTarget* target = hd_target_begin(world.surface, NULL);
    if (target) {
        for (int y = 0; y < target->h; ++y)
            SDL_memset4(target->pixels + y * (target->pitch / 4), 0x22bbcc, target->w);
        hd_target_finish(world.surface, target->order, true);
    }
}

static void resize_test_world(int w, int h)
{
    CHECK(!tig_video_resize_logical(w, h));
    if (world.surface) hd_target_release(world.surface);
    SDL_DestroySurface(world.surface);
    world = (TigVideoBuffer) { .surface = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_XRGB8888), .frame = { 0, 0, w, h } };
    CHECK(world.surface);
    tig_window_screen_rect = windows[0].frame = gamelib_iso_content_rect = gamelib_iso_content_rect_ex = world.frame;
    tig_window_invalidate_rect(NULL);
}

static void resized_frame(SDL_Surface* box, bool dirty, bool transition, int expected)
{
    if (dirty) gamelib_invalidate_rect(NULL);
    f9_nested_hold = transition;
    uint64_t serial = published.serial;
    CHECK(gamelib_draw() && !f9_nested_hold && !tig_window_display() && published.serial == serial + 1);
    CHECK((int)published.reason == expected && published.hd == (expected == HD_READY));
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(box, box->w / 2, box->h / 2, &r, &g, &b, &a));
    CHECK(((r << 16) | (g << 8) | b) == (expected == HD_READY ? 0x22bbcc : 0x203040));
}

static void test_tactical_resize(void)
{
    CHECK(!live.attempted && !tig_video_hd_pending() && !gamelib_dirty && SDL_Init(SDL_INIT_EVENTS));
    TigVideoState saved = tig_video_state;
    TigVideoBuffer old_world = world;
    bool old_work_test = work_test;
    work_test = true; // Real SDL upload and present, without Classic golden-output records.
    SDL_Surface* box = SDL_CreateSurface(1600, 1200, SDL_PIXELFORMAT_XRGB8888);
    CHECK(box);
    tig_video_state = (TigVideoState) { .renderer = SDL_CreateSoftwareRenderer(box) };
    CHECK(tig_video_state.renderer);
    hd_start_watch();
    world = (TigVideoBuffer) { 0 };
    windows[0] = (TigWindow) { .video_buffer = &world };
    tig_window_num_windows = 1;
    gamelib_init_info.iso_window_handle = 0;
    gamelib_draw_func = draw_resized_world;
    native_overlay = cursor_overlay = slide_overlay = NULL;
    tig_video_world_layers(NULL, NULL);
    resize_test_world(800, 600);

    /* A missing pack must not make the preference unrecoverable on resize. */
    unsigned changes = pack_changes;
    have_pack = false;
    tig_video_hd_request(true);
    resized_frame(box, false, true, HD_PACK);
    CHECK(tig_video_hd_desired() && !tig_video_hd_pending() && pack_changes == changes + 1);

    fixture_tactical = true;
    have_pack = true;
    resize_test_world(880, 600);
    CHECK(tig_video_hd_pending() && tig_video_hd_resize_pending() && pack_changes == changes + 2);
    fixture_graphics_blocked = true;
    resized_frame(box, true, false, HD_CLASSIC);
    CHECK(tig_video_hd_resize_pending() && pack_changes == changes + 2);
    fixture_graphics_blocked = false;
    gamelib_renderlock_cnt = 0;
    CHECK(!gamelib_draw() && tig_video_hd_resize_pending() && !gamelib_dirty);
    gamelib_renderlock_cnt = 1;
    invalid_projection = true;
    CHECK(!gamelib_draw() && tig_video_hd_resize_pending() && !gamelib_dirty);
    invalid_projection = false;
    resized_frame(box, false, true, HD_READY);
    CHECK(!tig_video_hd_pending() && !tig_video_hd_resize_pending() && pack_changes == changes + 3);

    /* Coalesce two geometry-only invalidations into one reload. */
    changes = pack_changes;
    resize_test_world(896, 600);
    resize_test_world(912, 600);
    CHECK(tig_video_hd_resize_pending() && pack_changes == changes + 1);
    resized_frame(box, false, true, HD_READY);
    CHECK(!tig_video_hd_pending() && pack_changes == changes + 2);

    /* Explicit choices may be queued before combat. They cannot inherit
     * the tactical exception from the resize they supersede. */
    changes = pack_changes;
    resize_test_world(928, 600);
    CHECK(tig_video_hd_resize_pending() && pack_changes == changes + 1);
    tig_video_hd_request(false);
    tig_video_hd_request(true);
    CHECK(tig_video_hd_pending() && !tig_video_hd_resize_pending());
    resized_frame(box, true, false, HD_CLASSIC);
    CHECK(tig_video_hd_pending() && pack_changes == changes + 1);
    fixture_tactical = false;
    resized_frame(box, false, true, HD_READY);
    CHECK(!tig_video_hd_pending() && pack_changes == changes + 2);

    /* The pool follows the screen: two 2x backings of a large window fit. */
    fixture_tactical = true;
    resize_test_world(2048, 1200);
    resized_frame(box, false, true, HD_READY);
    /* Above HD_TARGETS_MAX the second one is refused and Classic is shown. */
    resize_test_world(4096, 4096);
    resized_frame(box, false, true, HD_MEMORY);
    CHECK(tig_video_hd_desired() && !tig_video_hd_pending());
    resize_test_world(880, 600);
    resized_frame(box, false, true, HD_READY);
    fixture_tactical = false;
    tig_video_hd_request(false);
    resized_frame(box, false, true, HD_CLASSIC);
    CHECK(!tig_video_hd_pending() && !hd_targets_bytes());
    fprintf(stderr, "PASS: F9 resize-only tactical restore, failed-mount retry, capped backing fallback, ordinary switch and safety gates\n");

    hd_targets_configure(0, 0);
    SDL_RemoveEventWatch(hd_reset_watch, NULL);
    SDL_DestroyTexture(tig_video_state.texture);
    SDL_DestroySurface(tig_video_state.surface);
    SDL_DestroySurface(world.surface);
    SDL_DestroyRenderer(tig_video_state.renderer);
    SDL_DestroySurface(box);
    SDL_QuitSubSystem(SDL_INIT_EVENTS);
    tig_video_state = saved;
    world = old_world;
    work_test = old_work_test;
}
