/* Synthetic live store, 2x software renderer. Independent arithmetic reference. */
static unsigned outdoor;

static bool test_outdoor(tig_art_id_t id, TigPaletteModifyInfo* m)
{
    m->flags = TIG_PALETTE_MODIFY_TINT;
    m->tint_color = outdoor;
    int type = tig_art_type(id);
    return type != TIG_ART_TYPE_INTERFACE && type != TIG_ART_TYPE_MISC;
}

static unsigned expect_sample(int actor, int frame, int x, int y, unsigned tint)
{
    if (actor && x < 2 && y < 2) return 0x204060; /* original actor mask */
    unsigned channels[] = { 211 - actor * 63, 23 + x * 31, 255 - actor * frame * 54 };
    unsigned alpha = (unsigned[]) { 0, 128, 255 }[y % 3];
    unsigned rgb = 0;
    for (int c = 0; c < 3; ++c) {
        int shift = 16 - 8 * c;
        unsigned bg = (0x204060 >> shift) & 255;
        unsigned lit = channels[c] * ((tint >> shift) & 255) / 255;
        rgb = (rgb << 8) | ((alpha * lit + (255 - alpha) * bg + 127) / 255);
    }
    return rgb;
}

/* Keep one verified action pinned and one latched to Original while the same
 * art and palette acquire a new outdoor tint. A third owner proves that a
 * slot is actually available without switching the latched action mid-way. */
static void ambient_mixed_cache(tig_window_handle_t win, TigVideoBuffer* vb)
{
    enum { PIN_COUNT = 64,
        FIRST_OWNER = 401,
        ORIGINAL_OWNER = 501,
        CONTROL_OWNER = 502 };
    TigRect area = { 0, 0, 3, 4 };
    TigRect dst[] = { { 320, 280, 3, 4 }, { 360, 280, 3, 4 }, { 400, 280, 3, 4 }, { 440, 280, 3, 4 } };
    TigArtBlitInfo tree = { .src_rect = &area, .dst_rect = &dst[0], .dst_video_buffer = vb, .flags = TIG_ART_BLT_SCRATCH_VALID };
    CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &tree.art_id));
    TigArtBlitInfo actor = tree;
    actor.art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28;
    const int owners[] = { FIRST_OWNER, ORIGINAL_OWNER, CONTROL_OWNER };
    SDL_Surface* logical = hd_art_surface(vb);
    SDL_Surface* baseline = NULL;
    unsigned warm_hashes = 0;
    size_t warm_bytes = 0;

    for (int pass = 0; pass < 4; ++pass) {
        bool lit = pass == 1 || pass == 2;
        if (pass != 2) {
            CHECK(SDL_SetEnvironmentVariable(SDL_GetEnvironment(), "ARC_HD_AMBIENT", lit ? "1" : "0", true));
            tig_video_hd_request(true);
            tig_video_hd_begin();
        }
        CHECK(hd_groups_enabled() && hd_ambient_enabled() == lit);
        const unsigned dim = 0x304050, cool = 0x4bbfee;
        outdoor = pass == 2 ? cool : dim;
        sub_5022D0();
        CHECK(!tig_video_buffer_fill(vb, NULL, 0x204060));
        if (pass == 1) {
            for (int i = 0; i < PIN_COUNT; ++i)
                tig_art_prepare_actor(FIRST_OWNER + i, &actor);
        } else if (pass == 2) {
            tig_art_prepare_actor(FIRST_OWNER + 1, NULL);
            tig_art_prepare_actor(FIRST_OWNER, &actor);
        }
        tig_art_prepare_actor(ORIGINAL_OWNER, &actor);
        if (pass == 2) tig_art_prepare_actor(CONTROL_OWNER, &actor);
        tig_art_hd_static_begin();
        tig_art_prepare_static(&tree);
        CHECK(!tig_window_blit_art(win, &tree));
        tig_art_hd_static_end();
        for (size_t i = 0; i < SDL_arraysize(owners); ++i) {
            actor.dst_rect = &dst[i + 1];
            tig_art_select_actor(owners[i]);
            CHECK(!tig_window_blit_art(win, &actor));
        }
        tig_art_select_actor(0);
        tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display() && store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        if (lit) CHECK(tig_video_publication().hd && !hd_live_failed() && !hd_targets_rejected());
        if (pass == 1) {
            warm_hashes = hashes;
            warm_bytes = hd_live_bytes();
            CHECK(warm_hashes && warm_bytes);
        } else if (pass == 2) {
            CHECK(hashes == warm_hashes && hd_live_bytes() == warm_bytes);
        }
        SDL_Surface* frame = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
        CHECK(frame);
        for (int y = 0; y < frame->h; ++y) {
            const Uint32* out = (Uint32*)frame->pixels + y * (frame->pitch / 4);
            const Uint32* src = (Uint32*)logical->pixels + (y / 2) * (logical->pitch / 4);
            for (int x = 0; x < frame->w; ++x) {
                unsigned expected = src[x / 2] & 0xffffff;
                if (lit) {
                    for (int k = 0; k < 4; ++k) {
                        if (k == 2 || (k == 3 && pass != 2)) continue; // held Original, never tinted twice
                        int u = x - 2 * dst[k].x, v = y - 2 * dst[k].y;
                        if (u >= 0 && u < 6 && v >= 0 && v < 8)
                            expected = expect_sample(k != 0, 0, u, v, outdoor);
                    }
                }
                CHECK((out[x] & 0xffffff) == expected);
            }
            if (pass == 3) {
                const Uint32* ref = (Uint32*)baseline->pixels + y * (baseline->pitch / 4);
                CHECK(!memcmp(out, ref, (size_t)frame->w * sizeof(*out)));
            }
        }
        if (pass == 0)
            baseline = frame;
        else
            SDL_DestroySurface(frame);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
    }
    SDL_DestroySurface(baseline);
}

/* The sample through a tinted palette and then a light, in that order. */
static unsigned lit_twice(int frame, int x, int y, unsigned tint, unsigned light)
{
    unsigned channels[] = { 211 - (frame >= 0) * 63, 23 + x * 31, 255 - SDL_max(frame, 0) * 54 };
    unsigned alpha = (unsigned[]) { 0, 128, 255 }[y % 3], rgb = 0;
    for (int c = 0; c < 3; ++c) {
        int shift = 16 - 8 * c;
        unsigned lit = channels[c] * ((tint >> shift) & 255) / 255 * ((light >> shift) & 255) / 255;
        rgb = (rgb << 8) | ((alpha * lit + (255 - alpha) * ((0x204060 >> shift) & 255) + 127) / 255);
    }
    return rgb;
}

/* The brightest tint that gives the original art this colour: what a changed
 * palette stands for. */
static unsigned tint_of(unsigned lit)
{
    unsigned tint = 0;
    for (int shift = 0; shift < 24; shift += 8)
        for (unsigned c = 0; c < 256; ++c)
            if (((tig_color_mul(0x884422, c << shift) ^ lit) >> shift & 255) == 0) tint = (tint & ~(0xffu << shift)) | c << shift;
    return tint;
}

static unsigned lit_added(int frame, int x, int y, unsigned light)
{
    unsigned channels[] = { 211 - (frame >= 0) * 63, 23 + x * 31, 255 - SDL_max(frame, 0) * 54 };
    unsigned alpha = (unsigned[]) { 0, 128, 255 }[y % 3], rgb = 0;
    for (int c = 0; c < 3; ++c) {
        int shift = 16 - 8 * c;
        unsigned lit = channels[c] * ((light >> shift) & 255) / 255;
        rgb = (rgb << 8) | SDL_min(255, ((0x204060 >> shift) & 255) + (lit * alpha + 127) / 255);
    }
    return rgb;
}

/* Ground as tile_draw_iso draws it: plain, mirrored, in one light and between
 * four lights, whole and clipped. The HD tile takes the tint or the light of its
 * original texel, and Classic gets the stock result. */
static void ambient_ground(TigVideoBuffer* vb)
{
    enum { PLAIN,
        CONST,
        LERP,
        ADJUSTED, /* a light over an already tinted palette */
        STIPPLE_ART,
        STIPPLE_SCREEN, /* a see-through wall, lit by columns */
        COLUMNS,
        CORNERS_ONLY, /* four corners win over a stipple */
        ADD,
        ADD_CHANGED, /* added with a palette of its own */
        KINDS };
    CHECK(SDL_SetEnvironmentVariable(SDL_GetEnvironment(), "ARC_HD_AMBIENT", "1", true));
    tig_video_hd_request(true);
    tig_video_hd_begin();
    CHECK(hd_ambient_enabled());
    outdoor = 0x4bbfee;
    sub_5022D0();
    tig_art_flush();
    SDL_Surface* s = hd_art_surface(vb);
    TigVideoBuffer *light, *stock;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo) { .width = 3, .height = 4 }, &light));
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo) { .width = 4, .height = 4 }, &stock));
    TigPalette white;
    memset(&white, 0xff, sizeof(white));
    TigPalette changed;
    for (int i = 0; i < 256; ++i)
        changed.colors[i] = tig_color_mul(0x884422, 0x80c0ff);
    const unsigned change = tint_of(changed.colors[2]);
    tig_color_t corners[] = { 0xffffff, 0x806040, 0x204060, 0xc0a0ff };
    TigRect whole = { 0, 0, 3, 4 };
    const tig_art_id_t tile = 0, turned = 0xc1; /* flippable on both sides, and flipped */
    tig_art_id_t shadowed;
    CHECK(!tig_art_eye_candy_id_create(0, 1, 0, 0, 0, 0, 0, &shadowed) && tig_art_id_frame_get(shadowed) == 1);
    tig_art_id_t scenery;
    CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &scenery));
    /* An odd rotation without the mirror flag that belongs to it. */
    const tig_art_id_t oblique = tig_art_id_rotation_set((tig_art_id_t)TIG_ART_TYPE_PORTAL << 28, 3) & ~1u;
    CHECK(tig_art_id_rotation_get(oblique) == 3 && !tig_art_id_flags_get(oblique));
    const struct {
        tig_art_id_t id;
        bool mirrored;
        int frame; /* of the two-frame art, or -1 */
        bool turns; /* only the plain draw is mirrored */
    } arts[] = {
        { tile, false, -1 },
        { scenery, false, -1 },
        { oblique, false, -1, true },
        { turned, true, -1 },
        { (tig_art_id_t)TIG_ART_TYPE_WALL << 28, false, -1 },
        { ((tig_art_id_t)TIG_ART_TYPE_WALL << 28) | 1, true, -1 },
        { ((tig_art_id_t)TIG_ART_TYPE_PORTAL << 28) | 1, true, -1 },
        { (tig_art_id_t)TIG_ART_TYPE_ITEM << 28, false, -1 },
        { (tig_art_id_t)TIG_ART_TYPE_CONTAINER << 28, false, -1 },
        { (tig_art_id_t)TIG_ART_TYPE_FACADE << 28, false, -1 },
        { ((tig_art_id_t)TIG_ART_TYPE_ROOF << 28) | 1, true, 0 },
        { shadowed, false, 1 },
    };
    CHECK(tig_art_type(tile) == TIG_ART_TYPE_TILE && tig_art_type(turned) == TIG_ART_TYPE_TILE);
    CHECK(tig_art_tile_id_flippable_get(turned) && tig_art_id_flags_get(turned) == 1);
    const unsigned flags[KINDS] = {
        [CONST] = TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL,
        [LERP] = TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL,
        [ADJUSTED] = TIG_ART_BLT_BLEND_COLOR_CONST,
        [STIPPLE_ART] = TIG_ART_BLT_BLEND_ALPHA_STIPPLE_S,
        [STIPPLE_SCREEN] = TIG_ART_BLT_BLEND_ALPHA_STIPPLE_D | TIG_ART_BLT_BLEND_COLOR_ARRAY | TIG_ART_BLT_PALETTE_ORIGINAL,
        [COLUMNS] = TIG_ART_BLT_BLEND_COLOR_ARRAY | TIG_ART_BLT_PALETTE_ORIGINAL,
        [CORNERS_ONLY] = TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_BLEND_ALPHA_STIPPLE_D,
        [ADD] = TIG_ART_BLT_BLEND_ADD | TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL,
        [ADD_CHANGED] = TIG_ART_BLT_BLEND_ADD | TIG_ART_BLT_PALETTE_OVERRIDE,
    };
    unsigned varied = 0;
    for (int n = 0; n < KINDS * 2 * (int)SDL_arraysize(arts); ++n) {
        const int kind = n / 2 % KINDS, frame = arts[n / 2 / KINDS].frame;
        const bool mirrored = arts[n / 2 / KINDS].mirrored || (arts[n / 2 / KINDS].turns && kind == PLAIN), clipped = n & 1;
        TigRect src = clipped ? (TigRect) { 1, 1, 2, 2 } : whole;
        TigRect dst = { 381 + src.x, 300 + src.y, src.width, src.height };
        TigArtBlitInfo b = {
            .art_id = arts[n / 2 / KINDS].id,
            .flags = flags[kind],
            .palette = &changed,
            .color = 0x6080a0,
            .field_14 = corners,
            .field_18 = &whole,
            .src_rect = &src,
            .dst_rect = &dst,
            .dst_video_buffer = vb,
        };
        tig_art_flush(); /* each kind loads its own HD tile */
        CHECK(!tig_video_buffer_fill(vb, NULL, 0x204060));
        /* References in buffers that HD does not follow. */
        TigArtBlitInfo ref = b;
        TigRect beside = { src.x + 1, src.y, src.width, src.height }; /* the same half of the checkerboard as at 381, 300 */
        ref.dst_rect = &beside;
        ref.dst_video_buffer = stock;
        CHECK(!tig_video_buffer_fill(stock, NULL, 0x204060) && !tig_art_blit(&ref));
        ref.dst_rect = &src;
        ref.dst_video_buffer = light;
        ref.flags = (b.flags & TIG_ART_BLT_BLEND_COLOR_ANY) | TIG_ART_BLT_PALETTE_OVERRIDE;
        ref.palette = &white;
        CHECK(!tig_video_buffer_fill(light, NULL, 0) && !tig_art_blit(&ref));

        tig_art_hd_static_begin();
        tig_art_prepare_static(&b);
        CHECK(!tig_art_blit(&b) && !hd_art_destination && !hd_targets_rejected() && !hd_live_failed());
        tig_art_hd_static_end();
        const HdTarget* out = hd_target_get(s);
        CHECK(out && out->valid);
        const uint32_t *classic = (uint32_t*)hd_art_surface(stock)->pixels, *lit = (uint32_t*)hd_art_surface(light)->pixels;
        for (int y = -2; y < 10; ++y)
            for (int x = -2; x < 8; ++x) {
                const int cx = x >> 1, cy = y >> 1;
                const bool inside = cx >= src.x && cx < src.x + src.width && cy >= src.y && cy < src.y + src.height;
                const uint32_t one = ((uint32_t*)s->pixels)[(300 + cy) * (s->pitch / 4) + 381 + cx] & 0xffffff;
                unsigned want = 0x204060, was = 0x204060;
                if (inside) {
                    const unsigned color = lit[cy * (hd_art_surface(light)->pitch / 4) + cx] & 0xffffff;
                    was = classic[cy * (hd_art_surface(stock)->pitch / 4) + cx + 1] & 0xffffff;
                    if (kind == LERP || kind == COLUMNS) varied |= color ^ corners[0];
                    const int u = mirrored ? 5 - x : x;
                    /* The two-frame art has no pixel in its first column of the first row. */
                    const bool hole = frame >= 0 && u < 2 && y < 2;
                    if (!hole && kind == CONST) CHECK(color == 0x6080a0);
                    const bool palette = kind == PLAIN || kind == STIPPLE_ART;
                    const unsigned tint = palette ? outdoor : color;
                    want = expect_sample(frame >= 0, SDL_max(frame, 0), u, y, tint);
                    if (kind == ADJUSTED && !hole) want = lit_twice(frame, u, y, outdoor, color);
                    if (kind == ADD && !hole) want = lit_added(frame, u, y, color);
                    if (kind == ADD_CHANGED && !hole) want = lit_added(frame, u, y, change);
                    if (kind == STIPPLE_ART && !((cx ^ cy) & 1)) want = 0x204060;
                    if (kind == STIPPLE_SCREEN && !(((381 + cx) ^ (300 + cy)) & 1)) want = 0x204060;
                    /* HD leaves alone what the stock blitter leaves alone. */
                    CHECK(was != 0x204060 || want == 0x204060);
                }
                const unsigned got = out->pixels[(600 + y) * (out->pitch / 4) + 762 + x] & 0xffffff;
                if (got != want || one != was) fprintf(stderr, "ground n=%d x=%d y=%d got=%x want=%x classic=%x was=%x\n", n, x, y, got, want, one, was);
                CHECK(got == want && one == was);
            }
    }
    CHECK(varied);
    CHECK(!tig_video_buffer_destroy(light) && !tig_video_buffer_destroy(stock));
}

static int ambient_test(void)
{
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    TigInitInfo init = { .bpp = 32, .width = 1600, .height = 1200, .flags = TIG_INITIALIZE_WINDOWED, .art_file_path_resolver = family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && !tig_video_init(&init));
    init.width = 800;
    init.height = 600;
    CHECK(!tig_video_resize_logical(init.width, init.height));
    CHECK(!tig_rect_init(&init) && !tig_window_init(&init) && !tig_mouse_init(&init) && !tig_mouse_hide());
    tig_window_handle_t win;
    TigWindowData data = { .rect = { 0, 0, 800, 600 }, .background_color = 0x204060 };
    CHECK(!tig_window_create(&data, &win));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback, NULL);
    tig_art_register_outdoor(test_outdoor);
    TigVideoBuffer* vb;
    CHECK(!tig_window_vbid_get(win, &vb));
    SDL_Surface *logical = hd_art_surface(vb), *reference = NULL;
    const unsigned dim = 0x304050;
    /* All 256 Classic entries collide for these two tints, but HD red differs. */
    const unsigned alias = 0x2f4050;
    CHECK(tig_color_mul(0x884422, dim) == tig_color_mul(0x884422, alias));
    CHECK(expect_sample(0, 0, 2, 2, dim) != expect_sample(0, 0, 2, 2, alias));
    /* The brightest light that leaves this art black: what an override palette
     * of zeros stands for. */
    unsigned darkest = 0;
    for (int shift = 0; shift < 24; shift += 8)
        for (unsigned c = 0; c < 256 && !(tig_color_mul(0x884422, c << shift) & 0xffffff); ++c)
            darkest = (darkest & ~(0xffu << shift)) | c << shift;
    enum { START,
        MARKED,
        PREFIX,
        DIM,
        COOL,
        RAW,
        WHITE,
        LATE,
        BLEND,
        DAMAGED,
        STALE,
        UNKNOWN,
        RECOVERED,
        LAST };
    for (int pass = START; pass <= LAST; ++pass) {
        bool hd = pass > MARKED && pass < LAST;
        bool original = pass == RAW;
        /* The actor then shows its original art; the rest of the frame stays HD. */
        bool invalidated = pass >= DAMAGED && pass <= UNKNOWN;
        bool late = pass == LATE || pass == BLEND;
        bool black = pass == PREFIX || late; /* a marker drawn in black light */
        int frame = pass == COOL || pass == WHITE;
        if (pass == PREFIX || pass == LAST) {
            tig_video_hd_request(hd);
            tig_video_hd_begin();
        }
        CHECK(hd_groups_enabled() == hd);
        if (pass == UNKNOWN || pass == RECOVERED) tig_art_register_outdoor(test_outdoor);
        outdoor = pass == COOL ? 0x4bbfee : pass == WHITE ? 0xffffff
            : pass == RECOVERED                           ? alias
                                                          : dim;
        sub_5022D0();
        CHECK(!tig_video_buffer_fill(vb, NULL, 0x204060));
        TigRect area = { 0, 0, 3, 4 }, a = { 380, 300, 3, 4 }, b = { 420, 300, 3, 4 };
        TigArtBlitInfo tree = { .src_rect = &area, .dst_rect = &a, .dst_video_buffer = vb, .flags = TIG_ART_BLT_SCRATCH_VALID | (original ? TIG_ART_BLT_PALETTE_ORIGINAL : 0) };
        CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &tree.art_id));
        TigArtBlitInfo actor = tree;
        actor.art_id = tig_art_id_frame_set((unsigned)TIG_ART_TYPE_CRITTER << 28, frame);
        actor.dst_rect = &b;
        TigRect aside = { 480, 300, 3, 4 };
        TigPalette override = { .colors = { [2] = 0 } };
        TigArtBlitInfo marker = tree;
        marker.dst_rect = &aside;
        marker.flags = pass == BLEND ? TIG_ART_BLT_BLEND_COLOR_CONST : TIG_ART_BLT_PALETTE_OVERRIDE;
        marker.palette = &override;
        /* Scenery that is always lit still gets its HD group. */
        if (pass == PREFIX) tig_art_flush();
        tig_art_prepare_static(pass == PREFIX ? &marker : &tree);
        tig_art_prepare_actor(17, &actor);
        unsigned before = hashes;
        if (pass == PREFIX) {
            /* The first draw of the frame may be an override: it starts the HD world. */
            CHECK(!hd_target_get(logical) && !hd_targets_rejected());
            CHECK(!tig_window_blit_art(win, &marker) && !hd_targets_rejected());
        }
        CHECK(!tig_window_blit_art(win, &tree));
        if (invalidated) {
            /* Both groups preflighted. Break the actor witness only at dispatch. */
            const HdTarget* out = hd_target_get(logical);
            CHECK(out && out->valid && !hd_targets_rejected());
            CHECK((out->pixels[602 * (out->pitch / 4) + 762] & 0xffffff) == expect_sample(0, 0, 2, 2, dim));
            if (pass == DAMAGED) {
                TigArtAnimData d;
                CHECK(!tig_art_anim_data(actor.art_id, &d));
                d.palette1->colors[255] ^= 1;
            } else {
                sub_5022B0(test_outdoor);
                if (pass == UNKNOWN) sub_5022D0();
            }
        }
        tig_art_select_actor(17);
        CHECK(!tig_window_blit_art(win, &actor));
        tig_art_select_actor(0);
        CHECK(hashes == before && !hd_live_failed());
        CHECK(!hd_targets_rejected());
        unsigned tint = original ? 0xffffff : outdoor;
        for (int k = 0; k < 2; ++k) {
            int x = k ? b.x : a.x;
            Uint32* row = (Uint32*)logical->pixels + 301 * (logical->pitch / 4);
            CHECK((row[x + 1] & 0xffffff) == (tig_color_mul(0x884422, tint) & 0xffffff));
            if (hd && !(k && invalidated)) {
                const HdTarget* out = hd_target_get(logical);
                CHECK(out && out->valid && !hd_targets_rejected());
                unsigned got = out->pixels[602 * (out->pitch / 4) + 2 * x + 2] & 0xffffff;
                if (got != expect_sample(k, frame, 2, 2, tint)) fprintf(stderr, "pass=%d k=%d got=%x want=%x\n", pass, k, got, expect_sample(k, frame, 2, 2, tint));
                CHECK(got == expect_sample(k, frame, 2, 2, tint));
            }
        }
        if (late || pass == MARKED) CHECK(!tig_window_blit_art(win, &marker) && !hd_targets_rejected());
        if (late || pass == PREFIX || pass == MARKED)
            CHECK(!(((Uint32*)logical->pixels)[301 * (logical->pitch / 4) + 481] & 0xffffff));
        if (pass == PREFIX || pass == LAST) tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication pub = tig_video_publication();
        CHECK(pub.serial == (uint64_t)pass + 1 && pub.hd == hd);
        CHECK(pub.reason == (hd ? HD_READY : HD_CLASSIC));
        CHECK(store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        SDL_Surface* pixels = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
        CHECK(pixels);
        for (int y = 0; y < 1200; ++y) {
            const Uint32* row = (Uint32*)pixels->pixels + y * (pixels->pitch / 4);
            for (int x = 0; x < 1600; ++x) {
                if (pub.hd) {
                    unsigned want = 0x204060;
                    for (int k = 0; k < 2; ++k) {
                        int u = x - (k ? 840 : 760), v = y - 600;
                        if (u < 0 || u >= 6 || v < 0 || v >= 8) continue;
                        want = k && invalidated ? ((const Uint32*)logical->pixels)[(size_t)(y / 2) * (logical->pitch / 4) + x / 2] & 0xffffff
                                                : expect_sample(k, frame, u, v, tint);
                    }
                    /* An override and a constant light are both a tint of the HD sprite. */
                    if (black && x >= 960 && x < 966 && y >= 600 && y < 608)
                        want = expect_sample(0, 0, x - 960, y - 600, pass == BLEND ? 0 : darkest);
                    CHECK((row[x] & 0xffffff) == want);
                } else if (pass > MARKED) {
                    const Uint32* ref = (Uint32*)reference->pixels + y * (reference->pitch / 4);
                    if ((row[x] & 0xffffff) != (ref[x] & 0xffffff))
                        fprintf(stderr, "pass=%d x=%d y=%d got=%x ref=%x\n", pass, x, y, row[x], ref[x]);
                    CHECK((row[x] & 0xffffff) == (ref[x] & 0xffffff));
                }
            }
        }
        if (pass == START)
            reference = pixels;
        else
            SDL_DestroySurface(pixels);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
        if (pass == RECOVERED) {
            TigArtAnimData d;
            CHECK(!tig_art_anim_data(tree.art_id, &d));
            d.palette1->colors[255] ^= 1;
            CHECK(!tig_art_hd_begin(tree.art_id, 0)); /* mismatched unused slot */
            sub_5022D0();
            sub_5022B0(test_outdoor);
            CHECK(!tig_art_hd_begin(tree.art_id, 0)); /* stale witness */
            sub_5022D0();
            CHECK(!tig_art_hd_begin(tree.art_id, 0)); /* identical but untrusted */
        }
    }
    /* Same HD store and families, changing ONLY tint at full generation
     * boundaries. Classic must leave the requested option intact. */
    tig_art_register_outdoor(test_outdoor);
    SDL_Environment* env = SDL_GetEnvironment();
    const char* settings[] = { NULL, "0", "1", "1", "1", "0", "invalid" };
    SDL_Surface* baseline = NULL;
    for (unsigned i = 0; i < SDL_arraysize(settings); ++i) {
        const bool hd = i != 3;
        const bool lit = i == 2 || i == 4;
        if (i != 3 && i != 4) {
            if (settings[i])
                CHECK(SDL_SetEnvironmentVariable(env, "ARC_HD_AMBIENT", settings[i], true));
            else
                CHECK(SDL_UnsetEnvironmentVariable(env, "ARC_HD_AMBIENT"));
        }
        tig_video_hd_request(hd);
        tig_video_hd_begin();
        CHECK(hd_groups_enabled() == hd && hd_ambient_enabled() == lit);
        outdoor = dim;
        sub_5022D0();
        CHECK(!tig_video_buffer_fill(vb, NULL, 0x204060));
        TigRect area = { 0, 0, 3, 4 }, a = { 380, 300, 3, 4 }, b = { 420, 300, 3, 4 };
        TigArtBlitInfo tree = { .src_rect = &area, .dst_rect = &a, .dst_video_buffer = vb, .flags = TIG_ART_BLT_SCRATCH_VALID };
        CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &tree.art_id));
        TigArtBlitInfo actor = tree;
        actor.art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28;
        actor.dst_rect = &b;
        tig_art_prepare_static(&tree);
        tig_art_prepare_actor(17, &actor);
        CHECK(!tig_window_blit_art(win, &tree));
        tig_art_select_actor(17);
        CHECK(!tig_window_blit_art(win, &actor));
        tig_art_select_actor(0);
        tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display() && store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        SDL_Surface* pixels = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
        CHECK(pixels);
        if (!baseline) baseline = pixels;
        unsigned changed[2] = { 0, 0 };
        for (int y = 0; y < 1200; ++y) {
            const Uint32* row = (Uint32*)pixels->pixels + y * (pixels->pitch / 4);
            const Uint32* ref = (Uint32*)baseline->pixels + y * (baseline->pitch / 4);
            const Uint32* classic = (Uint32*)reference->pixels + y * (reference->pitch / 4);
            if (!lit) {
                if (hd) {
                    CHECK(!memcmp(row, ref, 1600 * sizeof(*ref)));
                    /* Pre-tint HD expands the Classic indexed surface by nearest. */
                    const Uint32* src = (Uint32*)logical->pixels + (y / 2) * (logical->pitch / 4);
                    for (int x = 0; x < 1600; ++x)
                        CHECK(((row[x] ^ src[x / 2]) & 0xffffff) == 0);
                } else
                    CHECK(!memcmp(row, classic, 1600 * sizeof(*classic)));
            } else {
                CHECK(tig_video_publication().hd);
                for (int x = 0; x < 1600; ++x) {
                    if (row[x] == ref[x]) continue;
                    int k = x >= 840, u = x - (k ? 840 : 760), v = y - 600;
                    CHECK(u >= 0 && u < 6 && v >= 0 && v < 8);
                    CHECK((row[x] & 0xffffff) == expect_sample(k, 0, u, v, dim));
                    ++changed[k];
                }
            }
        }
        CHECK(!lit || (changed[0] && changed[1]));
        if (pixels != baseline) SDL_DestroySurface(pixels);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
    }
    ambient_mixed_cache(win, vb);
    ambient_ground(vb);
    SDL_DestroySurface(baseline);
    SDL_DestroySurface(reference);
    tig_window_exit();
    tig_mouse_exit();
    tig_rect_exit();
    tig_video_exit();
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    SDL_Quit();
    puts("classic,classic-marker,prefix,ambient,cool,original,white,override,blend-original,mutated-fallback,stale-fallback,untrusted-fallback,recovered,classic,absent,off,on,bypass,restored,off-again,malformed,mixed-off,mixed-full,mixed-refresh,mixed-off-again");
    return 0;
}
