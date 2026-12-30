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

/* A mode that depends on the pixel below: each of the four planes of the HD
 * copy must come out as if the stock blitter had drawn on it alone. Returns
 * the texels that changed in the first plane. */
static unsigned effect_blend_check(TigArtBlitInfo* b)
{
    enum { N = EFFECT_W * EFFECT_H };
    static uint32_t before[4][N], want[4][N], classic[N];
    for (int p = 0; p < 4; ++p) {
        hd_targets_configure(0, 0);
        effect_background(0x203040u + 0x311307u * (uint32_t)p);
        for (int y = 0; y < EFFECT_H; ++y)
            memcpy(before[p] + y * EFFECT_W, effect_row(y), EFFECT_W * 4);
        CHECK(tig_art_blit(b) == TIG_OK);
        for (int y = 0; y < EFFECT_H; ++y)
            memcpy(want[p] + y * EFFECT_W, effect_row(y), EFFECT_W * 4);
    }
    effect_classic(b, 0x445566, classic);
    effect_background(0x445566);
    const HdTarget* t = effect_seed();
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x)
            *effect_hd(t, x, y) = before[y % 2 * 2 + x % 2][y / 2 * EFFECT_W + x / 2];
    uint64_t rejects = hd_targets_rejections();
    CHECK(tig_art_blit(b) == TIG_OK);
    CHECK(t->valid && !hd_targets_pending() && !hd_art_destination && hd_targets_rejections() == rejects);
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x)
            CHECK(*effect_hd(t, x, y) == want[y % 2 * 2 + x % 2][y / 2 * EFFECT_W + x / 2]);
    unsigned changed = 0;
    for (int i = 0; i < N; ++i) {
        CHECK(effect_row(i / EFFECT_W)[i % EFFECT_W] == classic[i]);
        changed += before[0][i] != want[0][i];
    }
    return changed;
}

/* An unsafe draw leaves the original art, doubled, and nothing else changes.
 * Over an unfinished HD copy the whole picture becomes the original. */
static void effect_original(TigArtBlitInfo* b, bool valid, const SDL_Rect* clip)
{
    static uint32_t classic[EFFECT_W * EFFECT_H];
    effect_classic(b, 0x445566, classic);
    effect_background(0x445566);
    static uint32_t ground[EFFECT_W * EFFECT_H];
    for (int y = 0; y < EFFECT_H; ++y)
        memcpy(ground + y * EFFECT_W, effect_row(y), EFFECT_W * 4);
    const HdTarget* t = effect_seed();
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x)
            *effect_hd(t, x, y) = 0xa5000000u + (uint32_t)(y * t->w + x);
    if (!valid)
        CHECK(hd_target_begin(effect_vb.surface, NULL)); /* unfinished write */
    CHECK(SDL_SetSurfaceClipRect(effect_vb.surface, clip));
    uint64_t rejects = hd_targets_rejections();
    CHECK(tig_art_blit(b) == TIG_OK && !hd_art_destination);
    CHECK(!hd_targets_rejected() && t->valid && hd_targets_rejections() == rejects);
    for (int y = 0; y < EFFECT_H; ++y)
        CHECK(!memcmp(classic + y * EFFECT_W, effect_row(y), EFFECT_W * 4));
    for (int y = 0; y < t->h; ++y)
        for (int x = 0; x < t->w; ++x) {
            int i = y / 2 * EFFECT_W + x / 2;
            CHECK(*effect_hd(t, x, y) == (valid && classic[i] == ground[i] ? 0xa5000000u + (uint32_t)(y * t->w + x) : classic[i]));
        }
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
    effect_original(&b, false, NULL);
    effect_original(&b, true, &(SDL_Rect) { 1, 1, EFFECT_W - 2, EFFECT_H - 2 });
    CHECK(SDL_SetSurfaceClipRect(effect_vb.surface, NULL));
    b.flags = supported;

    /* Other opaque draws of any art: an object or a wall near a light. */
    TigPalette lit;
    for (int i = 0; i < 256; ++i)
        lit.colors[i] = 0x010305u * (unsigned)(i % 64 + 1);
    b.palette = &lit;
    uint32_t columns[EFFECT_ART_W];
    for (int i = 0; i < EFFECT_ART_W; ++i)
        columns[i] = 0x1f1b17u * (unsigned)(i + 1);
    const int kinds[] = { TIG_ART_TYPE_TILE, TIG_ART_TYPE_WALL, TIG_ART_TYPE_FACADE };
    const unsigned opaque[] = { TIG_ART_BLT_PALETTE_OVERRIDE, TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_FLIP_X,
        TIG_ART_BLT_BLEND_COLOR_CONST, TIG_ART_BLT_BLEND_COLOR_ARRAY | TIG_ART_BLT_PALETTE_ORIGINAL };
    const unsigned blended[] = {
        TIG_ART_BLT_BLEND_SUB | TIG_ART_BLT_BLEND_COLOR_CONST, /* shadow */
        TIG_ART_BLT_BLEND_ADD | TIG_ART_BLT_BLEND_COLOR_CONST, /* selection ring */
        TIG_ART_BLT_BLEND_ADD | TIG_ART_BLT_PALETTE_ORIGINAL,
        TIG_ART_BLT_BLEND_SUB,
        TIG_ART_BLT_BLEND_MUL | TIG_ART_BLT_PALETTE_ORIGINAL,
        TIG_ART_BLT_BLEND_ALPHA_CONST,
        TIG_ART_BLT_BLEND_ALPHA_CONST | TIG_ART_BLT_PALETTE_OVERRIDE,
        TIG_ART_BLT_BLEND_ALPHA_AVG,
        TIG_ART_BLT_BLEND_ALPHA_LERP_X,
        TIG_ART_BLT_BLEND_ALPHA_LERP_Y,
        TIG_ART_BLT_BLEND_ALPHA_LERP_BOTH,
        TIG_ART_BLT_BLEND_ALPHA_SRC,
        TIG_ART_BLT_BLEND_ALPHA_STIPPLE_S, /* see-through wall */
        TIG_ART_BLT_BLEND_ALPHA_STIPPLE_D, /* fading roof */
        TIG_ART_BLT_BLEND_ALPHA_STIPPLE_D | TIG_ART_BLT_PALETTE_OVERRIDE,
    };
    b.alpha[0] = 90;
    b.alpha[1] = 200;
    b.alpha[2] = 40;
    b.alpha[3] = 150;
    unsigned lit_draws = 0, blend_draws = 0;
    for (size_t kind = 0; kind < SDL_arraysize(kinds); ++kind) {
        b.art_id = (tig_art_id_t)kinds[kind] << ART_ID_TYPE_SHIFT;
        for (int flip = 0; flip < 2; ++flip)
            for (int x = -9; x <= EFFECT_W + 1; x += 5)
                for (int y = -7; y <= EFFECT_H + 1; y += 4) {
                    src = area = parts[0];
                    dst = (TigRect) { x, y, src.width, src.height };
                    bool inside = x >= 0 && y >= 0 && x + src.width <= EFFECT_W && y + src.height <= EFFECT_H;
                    b.field_14 = columns;
                    for (size_t i = 0; i < SDL_arraysize(opaque); ++i) {
                        b.flags = opaque[i] ^ (flip ? TIG_ART_BLT_FLIP_X : 0);
                        unsigned written = effect_check(&b);
                        CHECK(!inside || written >= filled);
                        ++lit_draws;
                    }
                    for (size_t i = 0; i < SDL_arraysize(blended); ++i) {
                        b.flags = blended[i] | (flip ? TIG_ART_BLT_FLIP_X : 0);
                        CHECK(effect_blend_check(&b) || !inside);
                        ++blend_draws;
                    }
                    /* The stock blitter handles only complete frames upside down. */
                    if (inside) {
                        b.flags = TIG_ART_BLT_FLIP_Y | TIG_ART_BLT_PALETTE_ORIGINAL | (flip ? TIG_ART_BLT_FLIP_X : 0);
                        CHECK(effect_blend_check(&b));
                        ++blend_draws;
                    }
                    /* Scaled shadows and overlays, larger and smaller. */
                    debug_allowed = true;
                    for (int scale = 0; scale < 2; ++scale) {
                        dst.width = scale ? 5 : 11;
                        dst.height = scale ? 4 : 9;
                        for (size_t i = 0; i < 3; ++i) {
                            b.flags = (i < 2 ? blended[i] : TIG_ART_BLT_PALETTE_ORIGINAL) | (flip ? TIG_ART_BLT_FLIP_X : 0);
                            effect_blend_check(&b);
                            ++blend_draws;
                        }
                    }
                    debug_allowed = false;
                }
    }
    b.palette = NULL;
    b.field_14 = corners;
    src = area = parts[0];
    dst = (TigRect) { 2, 2, 8, 6 };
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

    /* A failed draw rejects the frame and clears the marker: the only one of a
     * copy, and each of the four planes and the Classic one of a blend. */
    b.art_id = tile;
    for (int call = 0; call <= 5; ++call) {
        b.flags = call ? TIG_ART_BLT_BLEND_SUB | TIG_ART_BLT_BLEND_COLOR_CONST : supported;
        effect_background(0x445566);
        t = effect_seed();
        effect_fail = SDL_max(call, 1);
        CHECK(tig_art_blit(&b) == TIG_ERR_GENERIC);
        CHECK(!effect_fail);
        CHECK(!hd_art_destination && hd_targets_rejected() && !t->valid && !hd_targets_pending());
        for (int y = 0; y < EFFECT_H; ++y)
            for (int x = 0; x < EFFECT_W; ++x)
                CHECK(effect_row(y)[x] == (0xff000000u | (0x445566 + 0x030507u * (uint32_t)(y * EFFECT_W + x))));
    }

    fprintf(stderr,
        "PASS: effect draws: %u single draws (%u outside) and 200 "
        "overlapping ones reach HD as exact 2x2 blocks; %u lit objects too; %u "
        "blended or scaled draws match the stock blitter on each HD plane; 2 "
        "unsafe cases show the original art, and a failed draw rejects HD\n",
        draws, empty, lit_draws, blend_draws);
    hd_target_release(effect_vb.surface);
    hd_targets_configure(0, 0);
    tig_color_exit();
    SDL_DestroySurface(effect_vb.surface);
    tig_art_cache_entries[1] = saved[0];
    tig_art_cache_entries[2] = saved[1];
}
