/* Equivalence of effect draws: what the stock blitter wrote must reach the HD
 * copy as 2x2 blocks, and nothing else may change. The written texels are
 * found without the mask code under test: drawn over two backgrounds, they are
 * the ones that come out equal. */
enum { EFFECT_W = 12,
    EFFECT_H = 9,
    EFFECT_ART_W = 8,
    EFFECT_ART_H = 6 };
static TigVideoBuffer effect_vb;

static uint32_t* effect_row(int y)
{
    return (uint32_t*)((Uint8*)effect_vb.surface->pixels + y * effect_vb.surface->pitch);
}

static void effect_background(uint32_t salt)
{
    for (int y = 0; y < EFFECT_H; ++y)
        for (int x = 0; x < EFFECT_W; ++x)
            effect_row(y)[x] = 0xff000000u | (salt + 0x030507u * (uint32_t)(y * EFFECT_W + x));
}

static uint32_t* effect_hd(const HdTarget* t, int x, int y)
{
    return t->pixels + y * (t->pitch / 4) + x;
}

static const HdTarget* effect_seed(void)
{
    hd_targets_configure(64 * 1024, 4096);
    CHECK(hd_target_seed_original(effect_vb.surface));
    return hd_target_get(effect_vb.surface);
}

static void effect_classic(TigArtBlitInfo* b, uint32_t salt, uint32_t* out)
{
    hd_targets_configure(0, 0);
    effect_background(salt);
    CHECK(tig_art_blit(b) == TIG_OK);
    for (int y = 0; y < EFFECT_H; ++y)
        memcpy(out + y * EFFECT_W, effect_row(y), EFFECT_W * 4);
}

/* One supported draw over a copy full of sentinels. Returns the texels written.
 */
static unsigned effect_check(TigArtBlitInfo* b)
{
    static uint32_t one[EFFECT_W * EFFECT_H], two[EFFECT_W * EFFECT_H];
    effect_classic(b, 0x112233, two);
    effect_classic(b, 0x445566, one);
    effect_background(0x445566);
    const HdTarget* t = effect_seed();
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x)
            *effect_hd(t, x, y) = 0xa5000000u + (uint32_t)(y * t->w + x);
    uint64_t rejects = hd_targets_rejections();
    CHECK(tig_art_blit(b) == TIG_OK);
    CHECK(t->valid && !hd_targets_pending() && !hd_art_destination && hd_targets_rejections() == rejects);
    unsigned written = 0;
    for (int y = 0; y < EFFECT_H; ++y)
        for (int x = 0; x < EFFECT_W; ++x) {
            int i = y * EFFECT_W + x;
            bool wrote = one[i] == two[i];
            CHECK(effect_row(y)[x] == one[i]); /* Classic pixels do not depend on HD */
            for (int k = 0; k < 4; ++k) {
                int u = 2 * x + k % 2, v = 2 * y + k / 2;
                CHECK(*effect_hd(t, u, v) == (wrote ? one[i] : 0xa5000000u + (uint32_t)(v * t->w + u)));
            }
            written += wrote;
        }
    return written;
}

/* An unsupported or unsafe draw must keep today's fallback. */
static void effect_refused(TigArtBlitInfo* b, bool valid, const SDL_Rect* clip)
{
    static uint32_t classic[EFFECT_W * EFFECT_H];
    effect_classic(b, 0x445566, classic);
    effect_background(0x445566);
    const HdTarget* t = effect_seed();
    if (!valid)
        CHECK(hd_target_begin(effect_vb.surface, NULL)); /* unfinished write */
    CHECK(SDL_SetSurfaceClipRect(effect_vb.surface, clip));
    uint64_t rejects = hd_targets_rejections();
    CHECK(tig_art_blit(b) == TIG_OK && !hd_art_destination);
    CHECK(hd_targets_rejected() && !t->valid && hd_targets_rejections() > rejects);
    for (int y = 0; y < EFFECT_H; ++y)
        CHECK(!memcmp(classic + y * EFFECT_W, effect_row(y), EFFECT_W * 4));
}

static void test_effect_exact(void)
{
    /* Asymmetric in both axes, with holes at the edges and inside. */
    static uint8_t mask[EFFECT_ART_W * EFFECT_ART_H] = {
        0, 0, 1, 2, 3, 0, 0, 0, 0, 4, 5, 6, 0, 1, 2, 0, 3, 4, 0, 5, 6, 1, 2, 3,
        4, 5, 6, 1, 0, 0, 3, 4, 0, 5, 6, 1, 2, 3, 0, 0, 0, 0, 0, 4, 5, 6, 0, 0
    };
    /* A second facade frame of another size and shape. */
    static uint8_t second[5 * 7] = {
        1, 0, 2, 3, 0, 0, 4, 5, 0, 6, 1, 2, 0, 0, 3, 0, 0, 4,
        5, 6, 1, 2, 3, 0, 0, 0, 4, 0, 5, 6, 1, 0, 0, 2, 0
    };
    static uint8_t* pixels[] = { mask, second };
    static TigArtFileFrameData shape[] = {
        { .width = EFFECT_ART_W, .height = EFFECT_ART_H },
        { .width = 5, .height = 7 },
    };
    TigArtCacheEntry saved[2] = { tig_art_cache_entries[1],
        tig_art_cache_entries[2] };
    for (int i = 1; i < 3; ++i) {
        tig_art_cache_entries[i].hdr.frames_tbl[0] = shape;
        tig_art_cache_entries[i].pixels_tbl[0] = pixels;
    }
    effect_vb = (TigVideoBuffer) { .surface = SDL_CreateSurface(EFFECT_W, EFFECT_H,
                                       SDL_PIXELFORMAT_XRGB8888),
        .frame = { 0, 0, EFFECT_W, EFFECT_H } };
    CHECK(effect_vb.surface);
    CHECK(!tig_color_init(NULL) && !tig_color_set_rgba_settings(0xff0000, 0xff00, 0xff, 0xff000000));

    const tig_art_id_t tile = (tig_art_id_t)TIG_ART_TYPE_TILE
        << ART_ID_TYPE_SHIFT;
    const tig_art_id_t ids[] = {
        tile,
        tig_art_id_flags_set(tile, 1), /* mirrored by art_blit itself */
        tig_art_id_flags_set(tile | (1u << TILE_ID_FLIPPABLE1_SHIFT) | (1u << TILE_ID_FLIPPABLE2_SHIFT),
            1),
        (tig_art_id_t)TIG_ART_TYPE_FACADE << ART_ID_TYPE_SHIFT,
        ((tig_art_id_t)TIG_ART_TYPE_FACADE << ART_ID_TYPE_SHIFT) | (1u << FACADE_ID_FRAME_SHIFT),
    };
    CHECK(tig_art_id_frame_get(ids[3]) == 0 && tig_art_id_frame_get(ids[4]) == 1);
    CHECK(tig_art_id_flags_get(ids[1]) == 1 && !tig_art_tile_id_flippable_get(ids[1]));
    CHECK(tig_art_id_flags_get(ids[2]) == 1 && tig_art_tile_id_flippable_get(ids[2]));
    /* The last one is a mirrored tile without a light. */
    const unsigned modes[] = { TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL,
        TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL, 0 };
    /* The whole tile, its four quadrants as tile_draw_iso cuts them, a middle
     * part and an oversized request. */
    const TigRect parts[] = { { 0, 0, 8, 6 }, { 0, 0, 4, 3 }, { 4, 0, 4, 3 },
        { 0, 3, 4, 3 }, { 4, 3, 4, 3 }, { 3, 1, 2, 4 },
        { -2, -1, 12, 9 } };
    /* Four corners; COLOR_ARRAY reads one colour per column. */
    uint32_t corners[EFFECT_ART_W] = { 0xffffff, 0x806040, 0x204080, 0xc0f010 };
    TigRect src, dst, area;
    TigArtBlitInfo b = { .src_rect = &src,
        .dst_rect = &dst,
        .dst_video_buffer = &effect_vb,
        .color = 0x906030,
        .field_14 = corners,
        .field_18 = &area };
    unsigned draws = 0, empty = 0, full = 0, filled = 0;
    for (size_t i = 0; i < SDL_arraysize(mask); ++i)
        filled += mask[i] != 0;
    /* The plain tile is also drawn with a buffer frame smaller than its surface. */
    const TigRect frames[] = { effect_vb.frame, { 0, 0, EFFECT_W - 3, EFFECT_H - 3 } };
    for (size_t id = 0; id < SDL_arraysize(ids) * 2; ++id)
        for (size_t mode = 0; mode < SDL_arraysize(modes); ++mode)
            for (unsigned flip = 0; flip < 2; ++flip) {
                if (id % 2 && id / 2) continue;
                /* ids[2] is already mirrored; facades have no mirrored form. */
                if (!modes[mode] && (id / 2 > 2 || flip == (id / 2 == 2))) continue;
                for (size_t part = 0; part < SDL_arraysize(parts); ++part)
                    for (int y = -7; y <= EFFECT_H + 1; y += 2)
                        for (int x = -9; x <= EFFECT_W + 1; x += 2) {
                            src = area = parts[part];
                            dst = (TigRect) { x + src.x, y + src.y, src.width, src.height };
                            b.art_id = ids[id / 2];
                            effect_vb.frame = frames[id % 2];
                            b.flags = modes[mode] | (flip ? TIG_ART_BLT_FLIP_X : 0);
                            unsigned written = effect_check(&b);
                            ++draws;
                            empty += !written;
                            full += id < 8 && part == 0 && written == filled;
                        }
            }
    CHECK(empty && full && draws == (SDL_arraysize(ids) * 2 * 2 + 3 + 2 * 2 + 1) * SDL_arraysize(parts) * 9 * 12);

    effect_vb.frame = frames[0];

    /* Repeated overlapping writes on one copy, with plain ground between them. */
    TigVideoBuffer plain = { .surface = SDL_CreateSurface(EFFECT_ART_W, EFFECT_ART_H,
                                 SDL_PIXELFORMAT_XRGB8888),
        .frame = { 0, 0, EFFECT_ART_W, EFFECT_ART_H } };
    CHECK(plain.surface && SDL_FillSurfaceRect(plain.surface, NULL, 0x336699));
    effect_background(0x445566);
    const HdTarget* t = effect_seed();
    uint64_t rejects = hd_targets_rejections();
    for (int i = 0; i < 200; ++i) {
        src = area = parts[i % 6];
        dst = (TigRect) { i * 7 % 21 - 5 + src.x, i * 5 % 15 - 3 + src.y, src.width,
            src.height };
        b.art_id = ids[i % 5];
        b.flags = modes[i / 3 % 2] | (i % 7 < 3 ? TIG_ART_BLT_FLIP_X : 0);
        b.color = 0x010203u * (unsigned)(i % 80 + 1);
        if (i % 11 == 10) {
            b.art_id = ids[2];
            b.flags = 0;
        }
        if (i % 7 == 6) {
            TigVideoBufferBlitInfo copy = { .src_video_buffer = &plain,
                .src_rect = &src,
                .dst_video_buffer = &effect_vb,
                .dst_rect = &dst };
            CHECK(!tig_video_buffer_blit(&copy));
        } else {
            CHECK(tig_art_blit(&b) == TIG_OK);
        }
        CHECK(t->valid && hd_targets_rejections() == rejects);
        for (int y = 0; y < t->h; ++y)
            for (int x = 0; x < t->w; ++x)
                CHECK(*effect_hd(t, x, y) == effect_row(y / 2)[x / 2]);
    }
    SDL_DestroySurface(plain.surface);

    /* No copy yet: Classic only, no copy is made and nothing is rejected. */
    src = area = parts[0];
    dst = (TigRect) { 2, 2, 8, 6 };
    b.art_id = tile;
    b.flags = TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL;
    hd_targets_configure(64 * 1024, 4096);
    CHECK(tig_art_blit(&b) == TIG_OK && !hd_target_get(effect_vb.surface) && !hd_targets_rejections());

    /* Outside the agreed scope. */
    const unsigned supported = b.flags;
    effect_refused(&b, false, NULL);
    effect_refused(&b, true, &(SDL_Rect) { 1, 1, EFFECT_W - 2, EFFECT_H - 2 });
    CHECK(SDL_SetSurfaceClipRect(effect_vb.surface, NULL));
    const unsigned more[] = { TIG_ART_BLT_BLEND_ADD, TIG_ART_BLT_BLEND_SUB,
        TIG_ART_BLT_BLEND_ALPHA_CONST,
        TIG_ART_BLT_BLEND_ALPHA_STIPPLE_S,
        TIG_ART_BLT_FLIP_Y };
    for (size_t i = 0; i < SDL_arraysize(more); ++i) {
        b.flags = supported | more[i];
        effect_refused(&b, true, NULL);
    }
    b.flags = TIG_ART_BLT_BLEND_COLOR_ARRAY | TIG_ART_BLT_PALETTE_ORIGINAL;
    effect_refused(&b, true, NULL);
    b.flags = TIG_ART_BLT_BLEND_COLOR_CONST;
    effect_refused(&b, true, NULL);
    b.flags = supported;
    dst.width = 12;
    effect_refused(&b, true, NULL);
    dst.width = 8;
    dst.height = 9;
    effect_refused(&b, true, NULL);
    dst.height = 6;
    b.art_id = (tig_art_id_t)TIG_ART_TYPE_WALL << ART_ID_TYPE_SHIFT;
    effect_refused(&b, true, NULL);

    /* Only a tile may be mirrored without a light. */
    b.art_id = ids[3];
    b.flags = TIG_ART_BLT_FLIP_X;
    effect_refused(&b, true, NULL);
    /* And only with no other flag. */
    b.art_id = tile;
    const unsigned beside_flip[] = { TIG_ART_BLT_FLIP_Y, TIG_ART_BLT_PALETTE_ORIGINAL, TIG_ART_BLT_BLEND_ADD };
    for (size_t i = 0; i < SDL_arraysize(beside_flip); ++i) {
        b.flags = TIG_ART_BLT_FLIP_X | beside_flip[i];
        effect_refused(&b, true, NULL);
    }
    b.flags = supported;

    /* Unsafe surfaces, a nested draw and other depths are declined untouched. */
    b.art_id = tile;
    t = effect_seed();
    int rc = -1;
    CHECK(SDL_LockSurface(effect_vb.surface) && !hd_effect_art(1, &b, &rc));
    SDL_UnlockSurface(effect_vb.surface);
    effect_vb.surface->flags |= SDL_SURFACE_LOCK_NEEDED;
    CHECK(!hd_effect_art(1, &b, &rc));
    effect_vb.surface->flags &= ~SDL_SURFACE_LOCK_NEEDED;
    hd_art_destination = effect_vb.surface;
    CHECK(!hd_effect_art(1, &b, &rc) && hd_art_destination == effect_vb.surface);
    hd_art_destination = NULL;
    tig_art_bits_per_pixel = 16;
    CHECK(!hd_effect_art(1, &b, &rc));
    tig_art_bits_per_pixel = 32;
    CHECK(rc == -1 && t->valid && !hd_targets_pending());

    /* A failed draw rejects the frame and clears the marker. */
    b.art_id = tile;
    effect_background(0x445566);
    t = effect_seed();
    effect_fail = true;
    CHECK(tig_art_blit(&b) == TIG_ERR_GENERIC);
    effect_fail = false;
    CHECK(!hd_art_destination && hd_targets_rejected() && !t->valid && !hd_targets_pending());

    fprintf(stderr,
        "PASS: effect draws: %u single draws (%u outside) and 200 "
        "overlapping ones reach HD as exact 2x2 blocks; 16 unsupported cases "
        "and a failed draw reject HD\n",
        draws, empty);
    hd_target_release(effect_vb.surface);
    hd_targets_configure(0, 0);
    tig_color_exit();
    SDL_DestroySurface(effect_vb.surface);
    tig_art_cache_entries[1] = saved[0];
    tig_art_cache_entries[2] = saved[1];
}
