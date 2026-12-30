/* MRV-942: ground near a local light, drawn as tile_draw_iso draws it. That
 * blend needs the indexed art path, which locks the world surface. The draw is
 * mirrored into the HD copy, so its lock and unlock must not reject HD. */
enum {
    GROUND_PLAIN,
    GROUND_CONST,
    GROUND_LERP,
    GROUND_MIRRORED, /* no light */
};
enum { LIT_PIXELS = (WIDTH * 2 + 2) * HEIGHT * 2 };
static int lit_mode;
static unsigned lit_rebuilds;
static uint64_t lit_blit_rejects;
static bool lit_watch, lit_unsupported, lit_ground_only;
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
        if (lit_mode == GROUND_MIRRORED) b.art_id = tig_art_id_flags_set(b.art_id | (1u << TILE_ID_FLIPPABLE1_SHIFT) | (1u << TILE_ID_FLIPPABLE2_SHIFT), 1);
        if (lit_mode == GROUND_CONST) {
            b.flags = TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL;
            b.color = 0x808080;
        } else if (lit_mode == GROUND_LERP) {
            b.flags = TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL;
            b.field_14 = corners;
            b.field_18 = &whole;
        }
        /* A raw write to the locked surface: HD cannot follow it. */
        if (lit_unsupported) CHECK(!tig_video_buffer_lock(&world) && !tig_video_buffer_unlock(&world));
        uint64_t rejects = hd_targets_rejections();
        legacy_watch = lit_watch;
        CHECK(tig_art_blit(&b) == TIG_OK);
        legacy_watch = false;
        lit_blit_rejects += hd_targets_rejections() - rejects;
    }
    if (!lit_ground_only) sprite(TIG_ART_TYPE_SCENERY << ART_ID_TYPE_SHIFT, 1, 0, 3, 4);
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

    /* Ground alone: each published HD frame is the Classic frame, byte for byte,
     * after a full and a partial redraw over the previous light. */
    static uint32_t ground[4][LIT_PIXELS];
    lit_ground_only = true;
    for (lit_mode = GROUND_PLAIN; lit_mode <= GROUND_MIRRORED; ++lit_mode) {
        gamelib_invalidate_rect(NULL);
        lit_present(box, HD_CLASSIC, ground[lit_mode], false);
    }
    CHECK(memcmp(ground[GROUND_CONST], ground[GROUND_LERP], sizeof(ground[0])));
    CHECK(memcmp(ground[GROUND_PLAIN], ground[GROUND_MIRRORED], sizeof(ground[0])));
    lit_start(box, GROUND_PLAIN, hd[GROUND_PLAIN]);
    CHECK(!memcmp(hd[GROUND_PLAIN], ground[GROUND_PLAIN], sizeof(ground[0])));
    const int order[] = { GROUND_CONST, GROUND_MIRRORED, GROUND_LERP, GROUND_PLAIN, GROUND_MIRRORED, GROUND_LERP, GROUND_CONST, GROUND_PLAIN };
    for (size_t i = 0; i < SDL_arraysize(order); ++i) {
        lit_mode = order[i];
        gamelib_invalidate_rect(NULL);
        lit_present(box, HD_READY, ground[lit_mode], true);
        gamelib_invalidate_rect(&lit_patch);
        lit_present(box, HD_READY, ground[lit_mode], true);
    }
    lit_ground_only = false;
    lit_mode = GROUND_PLAIN;
    tig_video_hd_request(false);
    lit_present(box, HD_CLASSIC, classic[GROUND_PLAIN], true);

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

        /* 3. A good HD frame of lit ground. All frames from here to step 7 are counted. */
        world_counts = (struct HdWorldCounts) { 0 };
        uint64_t serial = published.serial;
        lit_start(box, mode, hd[mode]);

        /* 4. Its first redraw. One tile is drawn: the real blit locks and unlocks
         * the world surface once each, and neither rejects HD. */
        rejects = hd_targets_rejections();
        lit_blit_rejects = legacy_count = 0;
        gamelib_invalidate_rect(&lit_patch);
        lit_watch = true;
        lit_present(box, HD_READY, hd[mode], true);
        lit_watch = false;
        CHECK(legacy_count == 2 && !lit_blit_rejects);
        CHECK(!strcmp(legacy_calls[0].from, "tig_video_buffer_lock") && !legacy_calls[0].rejected);
        CHECK(!strcmp(legacy_calls[1].from, "tig_video_buffer_unlock") && !legacy_calls[1].rejected);

        /* 5. HD holds while the lit ground is redrawn again and again. */
        unsigned before = lit_rebuilds;
        for (int i = 0; i < 600; ++i) {
            gamelib_invalidate_rect(i % 3 ? &lit_patch : NULL);
            lit_present(box, HD_READY, hd[mode], true);
        }
        CHECK(lit_rebuilds == before && hd_targets_rejections() == rejects);

        /* 6. The light goes away: plain HD ground in the same frame. */
        lit_mode = GROUND_PLAIN;
        gamelib_invalidate_rect(NULL);
        lit_present(box, HD_READY, hd[GROUND_PLAIN], true);
        CHECK(hd_targets_rejections() == rejects);

        /* 7. A raw write still falls back. Recovery then rebuilds over lit ground. */
        lit_mode = mode;
        lit_unsupported = true;
        gamelib_invalidate_rect(&lit_patch);
        lit_publish();
        CHECK(published.reason == HD_REJECTED && !published.hd);
        lit_unsupported = false;
        gamelib_invalidate_rect(NULL);
        unsigned presents = 0;
        do {
            lit_publish();
            CHECK(++presents <= HD_RETRY_MAX + 1);
            CHECK(published.reason == (published.hd ? HD_READY : HD_REJECTED));
            f7_pixels(box, published.hd ? hd[mode] : classic[mode], true);
        } while (!published.hd);
        CHECK(lit_rebuilds > before && !hd_targets_paused());

        /* Every counted frame was published, and by exactly one reason. */
        unsigned total = 1 + 1 + 600 + 1 + 1 + presents;
        CHECK(published.serial == serial + total && world_counts.requested == total);
        CHECK(world_counts.count[HD_READY] == 604 && world_counts.count[HD_REJECTED] == total - 604);
        fprintf(stderr, "PASS: lit ground %s: 601 of 601 redraws HD, 0 rejected at lock or unlock, 0 rebuilds; plain ground HD at once; HD back %u frames after a raw write\n",
            name, presents);
        lit_mode = GROUND_PLAIN;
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
