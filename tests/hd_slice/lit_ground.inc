/* MRV-942: ground near a local light, drawn as tile_draw_iso draws it. That
 * blend needs the indexed art path, which locks the world surface. This test
 * records today's behaviour: that lock and its unlock each reject HD once the
 * world has an HD copy. If a later change keeps HD here, update steps 4 to 6 on purpose. */
enum {
    GROUND_PLAIN,
    GROUND_CONST,
    GROUND_LERP,
};
enum { LIT_PIXELS = (WIDTH * 2 + 2) * HEIGHT * 2 };
static int lit_mode;
static unsigned lit_rebuilds;
static uint64_t lit_blit_rejects;
static bool lit_watch;
static TigRect lit_patch = { 0, 0, 2, 3 };

static void lit_draw(GameDrawInfo* draw)
{
    TigRect view = (*draw->rects)->rect;
    if (recovery.rebuilding) {
        ++lit_rebuilds;
        CHECK(view.width == WIDTH && view.height == HEIGHT);
    }
    for (int i = 0; i < 2; ++i) {
        TigRect tile = { 3 * i, 0, 3, 4 }, dst;
        if (tig_rect_intersection(&tile, &view, &dst) != TIG_OK) continue;
        TigRect src = { dst.x - tile.x, dst.y - tile.y, dst.width, dst.height };
        TigRect whole = { 0, 0, 3, 4 };
        uint32_t corners[4] = { 0xffffff, 0x808080, 0x404040, 0xc0c0c0 };
        TigArtBlitInfo b = {
            .art_id = ((unsigned)TIG_ART_TYPE_TILE << ART_ID_TYPE_SHIFT) | ((unsigned)i << TILE_ID_NUM1_SHIFT),
            .src_rect = &src,
            .dst_rect = &dst,
            .dst_video_buffer = &world,
        };
        if (lit_mode == GROUND_CONST) {
            b.flags = TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL;
            b.color = 0x808080;
        } else if (lit_mode == GROUND_LERP) {
            b.flags = TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL;
            b.field_14 = corners;
            b.field_18 = &whole;
        }
        uint64_t rejects = hd_targets_rejections();
        legacy_watch = lit_watch;
        CHECK(tig_art_blit(&b) == TIG_OK);
        legacy_watch = false;
        lit_blit_rejects += hd_targets_rejections() - rejects;
    }
    sprite(TIG_ART_TYPE_SCENERY << ART_ID_TYPE_SHIFT, 1, 0, 3, 4);
}

/* One new frame must reach the renderer. A held, failed or skipped present keeps the serial. */
static void lit_publish(void)
{
    uint64_t serial = published.serial;
    CHECK(gamelib_draw() || !tig_video_hd_recovery_pending());
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && published.serial == serial + 1);
}

static void lit_present(SDL_Surface* box, int reason, uint32_t* pixels, bool compare)
{
    lit_publish();
    if (published.reason != reason) fprintf(stderr, "lit ground: reason %d, expected %d\n", published.reason, reason);
    CHECK(published.reason == reason && published.hd == (reason == HD_READY));
    f7_pixels(box, pixels, compare);
}

static void lit_start(SDL_Surface* box, int mode, uint32_t* hd)
{
    lit_mode = mode;
    tig_video_hd_request(true);
    uint64_t rejects = hd_targets_rejections();
    lit_present(box, HD_READY, hd, false);
    CHECK(hd_targets_rejections() == rejects);
}

static void test_lit_ground(SDL_Surface* box)
{
    static uint32_t classic[3][LIT_PIXELS], hd[3][LIT_PIXELS];
    static uint32_t colors[2] = { 0x806040, 0x408020 };
    CHECK(!live.attempted && box->w * box->h == LIT_PIXELS);
    for (int i = 0; i < 2; ++i) {
        lit_ground_cache[i] = (TigVideoBuffer) { .surface = SDL_CreateSurface(3, 4, SDL_PIXELFORMAT_XRGB8888), .frame = { 0, 0, 3, 4 } };
        CHECK(lit_ground_cache[i].surface);
        for (int y = 0; y < 4; ++y)
            for (int x = 0; x < 3; ++x) {
                /* Same pixels as the indexed tiles in main(). */
                bool seam = i ? y == 3 && !x : y == 3 && x == 2;
                CHECK(!tig_video_buffer_fill(&lit_ground_cache[i], &(TigRect) { x, y, 1, 1 }, seam ? 0xd08020 : colors[i]));
            }
    }
    CHECK(!tig_color_init(NULL) && !tig_color_set_rgba_settings(0xff0000, 0xff00, 0xff, 0xff000000));
    hd_targets_configure(0, 0);
    have_pack = true;
    gamelib_draw_func = lit_draw;

    /* Classic reference for each kind of ground. The light must be visible. */
    for (lit_mode = GROUND_PLAIN; lit_mode <= GROUND_LERP; ++lit_mode) {
        gamelib_invalidate_rect(NULL);
        lit_present(box, HD_CLASSIC, classic[lit_mode], false);
        CHECK(!lit_mode || memcmp(classic[lit_mode], classic[GROUND_PLAIN], sizeof(classic[0])));
    }

    Uint8 rgba[6 * 8 * 4];
    for (size_t i = 0; i < sizeof(rgba); i += sizeof(f7_rgba))
        memcpy(rgba + i, f7_rgba, sizeof(f7_rgba));
    HdImage detail = { 6, 8, rgba };
    prop = &detail;

    for (int mode = GROUND_CONST; mode <= GROUND_LERP; ++mode) {
        const char* name = mode == GROUND_CONST ? "COLOR_CONST" : "COLOR_LERP";
        /* 1. Lit ground before any HD copy exists. */
        lit_start(box, mode, hd[mode]);
        CHECK(memcmp(hd[mode], classic[mode], sizeof(hd[0])));
        tig_video_hd_request(false);
        lit_present(box, HD_CLASSIC, classic[mode], true);

        /* 2. Plain ground redrawn over the HD copy. */
        lit_start(box, GROUND_PLAIN, hd[GROUND_PLAIN]);
        uint64_t rejects = hd_targets_rejections();
        gamelib_invalidate_rect(&lit_patch);
        lit_present(box, HD_READY, hd[GROUND_PLAIN], true);
        CHECK(hd_targets_rejections() == rejects);
        tig_video_hd_request(false);
        lit_mode = GROUND_PLAIN;
        lit_present(box, HD_CLASSIC, classic[GROUND_PLAIN], true);

        /* 3. A good HD frame of lit ground. All frames from here to step 6 are counted. */
        world_counts = (struct HdWorldCounts) { 0 };
        uint64_t serial = published.serial;
        lit_start(box, mode, hd[mode]);

        /* 4. Its first redraw. One tile is drawn: its lock and its unlock reject once each,
         * measured inside the real blit. Later writes of the same frame add the rest. */
        rejects = hd_targets_rejections();
        lit_blit_rejects = legacy_count = 0;
        gamelib_invalidate_rect(&lit_patch);
        lit_watch = true;
        lit_present(box, HD_REJECTED, classic[mode], true);
        lit_watch = false;
        unsigned added = (unsigned)(hd_targets_rejections() - rejects);
        for (unsigned i = 0; i < legacy_count; ++i)
            fprintf(stderr, "lit ground: %s rejected %u\n", legacy_calls[i].from, (unsigned)legacy_calls[i].rejected);
        CHECK(legacy_count == 2 && lit_blit_rejects == 2 && added >= 2);
        CHECK(!strcmp(legacy_calls[0].from, "tig_video_buffer_lock") && legacy_calls[0].rejected == 1);
        CHECK(!strcmp(legacy_calls[1].from, "tig_video_buffer_unlock") && legacy_calls[1].rejected == 1);

        /* 5. Nothing else changes: each recovery redraws the same lit ground. */
        unsigned before = lit_rebuilds, largest = 0;
        for (int i = 0; i < 600; ++i) {
            lit_present(box, HD_REJECTED, classic[mode], true);
            largest = SDL_max(largest, recovery.backoff);
        }
        unsigned rebuilt = lit_rebuilds - before;
        CHECK(rebuilt >= 6 && rebuilt <= 12 && largest == HD_RETRY_MAX);

        /* 6. The light goes away. */
        lit_mode = GROUND_PLAIN;
        gamelib_invalidate_rect(NULL);
        unsigned presents = 0;
        do {
            lit_publish();
            CHECK(++presents <= HD_RETRY_MAX + 1);
            CHECK(published.reason == (published.hd ? HD_READY : HD_REJECTED));
            f7_pixels(box, published.hd ? hd[GROUND_PLAIN] : classic[GROUND_PLAIN], true);
        } while (!published.hd);
        CHECK(!hd_targets_paused());

        /* Every counted frame was published, and by exactly one reason. */
        unsigned total = 1 + 1 + 600 + presents;
        CHECK(published.serial == serial + total && world_counts.requested == total);
        CHECK(world_counts.count[HD_READY] == 2 && world_counts.count[HD_REJECTED] == total - 2);
        fprintf(stderr, "PASS: lit ground %s: %u frames published, 2 HD and %u rejected; first lit redraw rejected %u writes, 1 at lock and 1 at unlock; 0 of 600 HD in %u rebuilds; HD back at frame %u after the light left\n",
            name, total, total - 2, added, rebuilt, presents);
        tig_video_hd_request(false);
        lit_present(box, HD_CLASSIC, classic[GROUND_PLAIN], true);
    }

    prop = NULL;
    tig_color_exit();
    for (int i = 0; i < 2; ++i) {
        SDL_DestroySurface(lit_ground_cache[i].surface);
        lit_ground_cache[i] = (TigVideoBuffer) { 0 };
    }
}
