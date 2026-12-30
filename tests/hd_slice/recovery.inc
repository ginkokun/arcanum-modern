/* Drive the production gamelib_draw -> TIG display/present boundary, with
 * deterministic synthetic world drawing and a tactical-mode test double. */
static TigVideoBuffer f7_source;
static TigRect f7_patch = { 4, 0, 2, 2 };
static bool f7_unsupported;
static unsigned f7_rebuilds;
static HdImage f7_prop;
static Uint8 f7_rgba[] = { 0, 0xff, 0xff, 0xff, 0xff, 0, 0xff, 0xff };
static void draw_recovering_world(GameDrawInfo* draw)
{
    TigRect rect = (*draw->rects)->rect;
    bool full = rect.width == WIDTH && rect.height == HEIGHT;
    if (recovery.rebuilding) {
        ++f7_rebuilds;
        uint64_t serial = published.serial;
        CHECK(full && tig_video_flip() && published.serial == serial);
    }
    CHECK(!tig_video_buffer_fill(&world, full ? NULL : &f7_patch, 0x204060));
    if (f7_unsupported) {
        /* Classic copies this patch. A scaled copy alone no longer refuses HD,
         * so the refusal is that of a failed draw. */
        TigVideoBufferBlitInfo b = {
            .src_video_buffer = &f7_source,
            .src_rect = &f7_source.frame,
            .dst_video_buffer = &world,
            .dst_rect = &f7_patch,
            .flags = TIG_VIDEO_BUFFER_BLIT_SNAPSHOT | TIG_VIDEO_BUFFER_BLIT_SCALE_LINEAR,
        };
        CHECK(!tig_video_buffer_blit(&b));
        if (hd_targets_enabled()) hd_targets_reject();
    }
    sprite(TIG_ART_TYPE_SCENERY << ART_ID_TYPE_SHIFT, 1, 0, 3, 4);
}

static void f7_pixels(SDL_Surface* box, uint32_t* pixels, bool check)
{
    for (int y = 0; y < box->h; ++y) {
        const uint32_t* row = (const uint32_t*)((const Uint8*)box->pixels + y * box->pitch);
        for (int x = 0; x < box->w; ++x) {
            uint32_t rgb = row[x] & 0xffffff;
            if (check)
                CHECK(*pixels == rgb);
            else
                *pixels = rgb;
            ++pixels;
        }
    }
}

static void test_hd_recovery(SDL_Surface* box)
{
    CHECK(!live.attempted && !tig_video_hd_pending());
    hd_targets_configure(0, 0);
    CHECK(SDL_SetRenderLogicalPresentation(tig_video_state.renderer, WIDTH, HEIGHT, SDL_LOGICAL_PRESENTATION_LETTERBOX));
    CHECK(box->w == WIDTH * 2 + 2 && box->h == HEIGHT * 2);
    tig_window_num_windows = 1;
    native_overlay = cursor_overlay = slide_overlay = NULL;
    tig_video_world_layers(NULL, NULL);
    gamelib_iso_content_rect = gamelib_iso_content_rect_ex = world.frame;
    gamelib_init_info.iso_window_handle = 0;
    gamelib_draw_func = draw_recovering_world;
    f7_source = (TigVideoBuffer) { .surface = SDL_CreateSurface(1, 1, SDL_PIXELFORMAT_XRGB8888), .frame = { 0, 0, 1, 1 } };
    CHECK(f7_source.surface && !tig_video_buffer_fill(&f7_source, NULL, 0x862419));
    uint32_t classic[(WIDTH * 2 + 2) * HEIGHT * 2], hd[(WIDTH * 2 + 2) * HEIGHT * 2];
    f7_unsupported = true;
    gamelib_invalidate_rect(NULL);
    CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_CLASSIC);
    f7_pixels(box, classic, false);

    Uint8 rgba[6 * 8 * 4];
    for (size_t i = 0; i < sizeof(rgba); i += sizeof(f7_rgba))
        memcpy(rgba + i, f7_rgba, sizeof(f7_rgba));
    f7_prop = (HdImage) { 6, 8, rgba };
    prop = &f7_prop;
    f7_unsupported = false;
    have_pack = true;
    tig_video_hd_request(true);
    CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_READY);
    f7_pixels(box, hd, false);
    CHECK(hd[3] == 0x00ffff && hd[4] == 0xff00ff);
    /* A withdrawn picture changes everywhere in the next frame, and only then. */
    uint32_t changed[(WIDTH * 2 + 2) * HEIGHT * 2];
    CHECK(!gamelib_dirty && !gamelib_draw());
    for (size_t i = 0; i < sizeof(rgba); i += 4)
        rgba[i] ^= 0x80;
    withdrawn = true;
    CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_READY);
    f7_pixels(box, changed, false);
    CHECK(memcmp(changed, hd, sizeof(hd)) && !gamelib_draw());
    gamelib_invalidate_rect(NULL);
    CHECK(gamelib_draw() && !tig_window_display());
    f7_pixels(box, changed, true);
    for (size_t i = 0; i < sizeof(rgba); i += 4)
        rgba[i] ^= 0x80;
    gamelib_invalidate_rect(NULL);
    CHECK(gamelib_draw() && !tig_window_display());
    f7_pixels(box, hd, true);
    unsigned pack = pack_changes;
    uint64_t generation = live.generation;
    fixture_tactical = true;
    f7_unsupported = true;
    gamelib_invalidate_rect(&f7_patch);
    CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_REJECTED);
    f7_pixels(box, classic, true);

    /* No dirty rectangle, settings change, zoom, map change, or pack reload. */
    f7_unsupported = false;
    uint64_t serial = published.serial;
    CHECK(tig_video_hd_recovery_pending() && !gamelib_dirty && gamelib_draw());
    CHECK(!tig_window_display() && published.serial == serial + 1 && published.reason == HD_READY);
    CHECK(f7_rebuilds == 1 && pack_changes == pack && live.generation == generation);
    f7_pixels(box, hd, true);

    /* Even an already queued user mode change is not consumed in tactical. */
    tig_video_hd_request(false);
    CHECK(!gamelib_draw() && tig_video_hd_pending() && live.attempted);
    tig_video_hd_request(true);
    CHECK(!tig_video_hd_pending());

    unsigned before = f7_rebuilds, paused_presents = 0;
    f7_unsupported = true;
    for (int i = 0; i < 600; ++i) {
        bool paused = hd_targets_paused() && !tig_video_hd_recovery_pending();
        uint64_t rejects = hd_targets_rejections();
        gamelib_invalidate_rect(&f7_patch);
        CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_REJECTED && !published.hd);
        if (paused && hd_targets_paused()) {
            CHECK(hd_targets_rejections() == rejects);
            ++paused_presents;
        }
        f7_pixels(box, classic, true);
    }
    unsigned rebuilt = f7_rebuilds - before;
    CHECK(rebuilt >= 6 && rebuilt <= 12 && paused_presents >= 580);
    CHECK(pack_changes == pack && live.generation == generation);

    f7_unsupported = false;
    int delay = 0;
    do {
        gamelib_invalidate_rect(&f7_patch);
        CHECK(gamelib_draw() && !tig_window_display() && ++delay <= 121);
    } while (!published.hd);
    CHECK(published.reason == HD_READY && !hd_targets_paused() && pack_changes == pack);
    f7_pixels(box, hd, true);
    fprintf(stderr, "PASS: F7 Classic byte oracle, tactical recovery in one frame, 600 Classic presents, %u bounded rebuilds, recovered after %d presents without reopening the pack\n", rebuilt, delay);

    fixture_tactical = false;
    tig_video_hd_request(false);
    CHECK(gamelib_draw() && !tig_window_display() && published.reason == HD_CLASSIC);
    prop = NULL;
    SDL_DestroySurface(f7_source.surface);
}
