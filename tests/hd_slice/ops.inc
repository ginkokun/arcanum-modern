static uint32_t sample(const HdTarget *t, int x, int y)
{
    CHECK(t && t->valid && x >= 0 && x < t->w && y >= 0 && y < t->h);
    return t->pixels[y*(t->pitch/4) + x] & 0xffffff;
}

static uint32_t checker(int x, int y)
{
    return (((x ^ y) & 1) ? 0x800000 : 0x008000) + 32*y + x;
}

/* The renderer's copy follows moves and changed regions only. Compare it with a
 * full copy of the screen after random draws, scrolls and compositions. */
static void test_updates(SDL_Surface* front)
{
    enum { W = 2 * WIDTH,
        H = 2 * HEIGHT };
    static uint32_t expected[H][W], sent[H][W], old[H][W];
    unsigned seed = 7, moves = 0, small = 0, held = 0, own = 0, cut = 0;
    bool separate = false;
#define PICK(n) ((int)((seed = seed * 1103515245u + 12345u) >> 16) % (n))
    hd_targets_configure(4096, 4096);
    hd_targets_window(true); /* only now do untracked surfaces get a target */
    CHECK(hd_ops_fill(world.surface, NULL, 0x112233) && hd_ops_fill(front, NULL, 0));
    hd_targets_window(false);
    for (int y = 0; y < H; ++y)
        for (int x = 0; x < W; ++x)
            expected[y][x] = 0;
    SDL_Rect dirty = { 0, 0, WIDTH, HEIGHT };
    for (int step = 0; step < 4000; ++step) {
        for (int n = PICK(3); n >= 0; --n) {
            SDL_Rect r = { PICK(WIDTH), PICK(HEIGHT), 1, 1 };
            r.w += PICK(WIDTH - r.x);
            r.h += PICK(HEIGHT - r.y);
            if (PICK(4) == 0) {
                int dx = PICK(3) - 1, dy = PICK(3) - 1;
                SDL_Rect from = { SDL_max(0, -dx), SDL_max(0, -dy), WIDTH - SDL_abs(dx), HEIGHT - SDL_abs(dy) };
                SDL_Rect to = { SDL_max(0, dx), SDL_max(0, dy), from.w, from.h };
                CHECK(hd_ops_blit(world.surface, &from, world.surface, &to, 0));
                r = (SDL_Rect) { 0, 0, WIDTH, HEIGHT };
            } else if (PICK(4) == 0) {
                /* Raw pixels: only the changed ones become the original. */
                const HdTarget* t = hd_target_get(world.surface);
                static uint32_t kept[H][W];
                static bool changed[HEIGHT][WIDTH];
                CHECK(t->valid && (size_t)t->pitch * t->h == sizeof(kept));
                memcpy(kept, t->pixels, sizeof(kept));
                memset(changed, 0, sizeof(changed));
                hd_original_begin(NULL, world.surface, PICK(2) ? &r : NULL);
                for (int y = r.y; y < r.y + r.h; ++y)
                    for (int x = r.x; x < r.x + r.w; ++x) {
                        uint32_t* p = (uint32_t*)((Uint8*)world.surface->pixels + y * world.surface->pitch) + x;
                        uint32_t value = PICK(3) ? *p : (uint32_t)PICK(0x7fff);
                        changed[y][x] = value != *p;
                        *p = value;
                    }
                hd_original_end(world.surface);
                CHECK(t->valid && !hd_targets_pending() && !hd_targets_rejections());
                for (int y = 0; y < H; ++y)
                    for (int x = 0; x < W; ++x)
                        CHECK(t->pixels[y * W + x] == (changed[y / 2][x / 2] ? ((uint32_t*)((Uint8*)world.surface->pixels + y / 2 * world.surface->pitch))[x / 2] : kept[y][x]));
            } else {
                const HdTarget* t = hd_target_begin(world.surface, &(TigRect) { r.x, r.y, r.w, r.h });
                CHECK(t);
                for (int y = t->clip.y; y < t->clip.y + t->clip.h; ++y)
                    for (int x = t->clip.x; x < t->clip.x + t->clip.w; ++x)
                        t->pixels[y * (t->pitch / 4) + x] = PICK(0x7fff);
                hd_target_finish(world.surface, t->order, false);
            }
            if (dirty.w)
                SDL_GetRectUnion(&dirty, &r, &dirty);
            else
                dirty = r;
        }
        HdTargetUpdate u;
        if (PICK(8) == 0) {
            /* A present between the draw and its composition shows the old picture. */
            CHECK(hd_target_take_update(front, &u));
            held += !u.count;
        } else {
            hd_targets_window(true);
            /* A clipped copy covers less than its rectangle says. */
            const SDL_Rect clip = { 1, 1, WIDTH - 2, HEIGHT - 1 };
            const bool clipped = separate && PICK(2);
            if (clipped) CHECK(SDL_SetSurfaceClipRect(front, &clip));
            CHECK(hd_ops_blit(world.surface, &dirty, front, &dirty, 0) && SDL_SetSurfaceClipRect(front, NULL));
            if (clipped && !SDL_GetRectIntersection(&dirty, &clip, &dirty)) dirty.w = 0;
            separate = clipped;
            const HdTarget* t = hd_target_get(world.surface);
            for (int y = 2 * dirty.y; y < 2 * (dirty.y + dirty.h); ++y)
                for (int x = 2 * dirty.x; x < 2 * (dirty.x + dirty.w); ++x)
                    expected[y][x] = t->pixels[y * (t->pitch / 4) + x];
            dirty = (SDL_Rect) { 0, 0, WIDTH, HEIGHT };
            if (clipped) {
                ++cut;
            } else if (PICK(10) == 0) {
                /* Something else on the screen: it needs its own pixels again. */
                CHECK(hd_ops_fill(front, &(SDL_Rect) { 1, 1, 2, 1 }, step));
                for (int y = 2; y < 4; ++y)
                    for (int x = 2; x < 6; ++x)
                        expected[y][x] = step;
                separate = true;
                ++own;
            } else if (PICK(3)) {
                dirty.w = 0;
            }
            hd_targets_window(false);
            CHECK(hd_target_get(front)->valid && hd_target_take_update(front, &u));
        }
        moves += u.moved.x || u.moved.y;
        small += u.count && u.regions[0].w * u.regions[0].h < W * H;
        SDL_memcpy(old, sent, sizeof(old));
        for (int y = 0; y < H; ++y)
            for (int x = 0; x < W; ++x)
                if (x - u.moved.x >= 0 && x - u.moved.x < W && y - u.moved.y >= 0 && y - u.moved.y < H) sent[y][x] = old[y - u.moved.y][x - u.moved.x];
        for (int i = 0; i < u.count; ++i)
            for (int y = u.regions[i].y; y < u.regions[i].y + u.regions[i].h; ++y)
                for (int x = u.regions[i].x; x < u.regions[i].x + u.regions[i].w; ++x)
                    sent[y][x] = u.pixels[y * W + x];
        CHECK(!SDL_memcmp(sent, expected, sizeof(sent)) && !hd_targets_rejections());
    }
#undef PICK
    CHECK(moves > 200 && small > 200 && held > 50 && own > 100 && cut > 50);
    fprintf(stderr, "PASS: 4000 updates equal the whole screen (%u moved, %u partial, %u held, %u with other windows)\n", moves, small, held, own);
}

static void test_ops(SDL_Surface *front)
{
    TigVideoBuffer *bridge, *scratch;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=8,.height=4}, &bridge));
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=2,.height=1}, &scratch));
    hd_targets_configure(4096, 4096);
    hd_targets_window(true);
    CHECK(!tig_video_fill(NULL, 0) && !tig_video_buffer_fill(bridge, NULL, 0));
    CHECK(!tig_video_buffer_fill(&world, NULL, 0x102030));
    hd_targets_window(false);
    const HdTarget *dst = hd_target_get(front), *mid = hd_target_get(bridge->surface);
    SDL_Rect at = {1,0,2,1}, covered[] = {{1,0,WIDTH-1,HEIGHT}, {0,0,2,1}, {0,0,WIDTH,HEIGHT}, at};
    for (int i = 0; i < 4; ++i) {
        CHECK(!tig_video_fill(NULL, 0) && SDL_SetSurfaceClipRect(front, i == 3 ? &at : NULL));
        uint64_t order = dst->order;
        CHECK(hd_ops_blit(world.surface, i == 1 ? &at : NULL, front, i == 0 ? &at : NULL, 0));
        CHECK(dst->order > order && !hd_targets_rejections());
        for (int y = 0; y < HEIGHT; ++y) for (int x = 0; x < WIDTH; ++x) {
            uint32_t expected = SDL_PointInRect(&(SDL_Point){x,y}, &covered[i]) ? 0x102030 : 0;
            CHECK((((uint32_t *)((Uint8 *)front->pixels + y*front->pitch))[x] & 0xffffff) == expected);
            for (int k = 0; k < 4; ++k) CHECK(sample(dst,2*x + k%2,2*y + k/2) == expected);
        }
    }
    CHECK(SDL_SetSurfaceClipRect(front, NULL));
    const HdTarget *w = hd_target_begin(world.surface, NULL);
    CHECK(w && mid && dst && mid->pitch == 4 * mid->w && w->pitch == 4 * w->w);
    for (int y = 0; y < w->h; ++y)
        for (int x = 0; x < w->w; ++x)
            w->pixels[y*(w->pitch/4)+x] = checker(x,y);
    hd_target_finish(world.surface, w->order, true);

    TigRect from = {-1,0,7,4}, to = {0,0,7,4};
    TigVideoBufferBlitInfo op = {.src_video_buffer=&world, .src_rect=&from, .dst_video_buffer=bridge, .dst_rect=&to};
    CHECK(SDL_SetSurfaceClipRect(bridge->surface, &(SDL_Rect){2,0,4,4}));
    CHECK(!tig_video_buffer_blit(&op) && mid->clip.x == 4 && mid->clip.w == 8);
    CHECK(SDL_SetSurfaceClipRect(bridge->surface, NULL));
    CHECK(!tig_video_buffer_fill(&world, NULL, 0));
    from = (TigRect){1,0,6,4};
    to = world.frame;
    op.src_video_buffer = bridge;
    op.dst_video_buffer = &world;
    CHECK(!tig_video_buffer_blit(&op));
    for (int y = 0; y < w->h; ++y)
        for (int x = 0; x < w->w; ++x)
            CHECK(sample(w,x,y) == (x >= 2 && x < 10 ? checker(x,y) : 0));

    /* Real nested D0: bridge -> world -> transparent window scratch -> padded
     * front. Reuse scratch, reversing which original pixel hides the detail. */
    windows[1].frame.x = 1;
    windows[1].secondary_video_buffer = scratch;
    CHECK(SDL_SetSurfaceColorKey(panel.surface, true, 0));
    for (int i = 0; i < 2; ++i) {
        CHECK(!tig_video_buffer_fill(&panel, NULL, 0));
        CHECK(!tig_video_buffer_fill(&panel, &(TigRect){i,0,1,1}, 0x445566));
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display() && !hd_targets_rejections());
        const HdTarget *tmp = hd_target_get(scratch->surface);
        CHECK(tmp && tmp->order < dst->order && tmp->order > w->order);
        for (int y = 0; y < 2; ++y)
            for (int x = 0; x < 4; ++x) {
                uint32_t expected = x/2 == i ? 0x445566 : checker(2+x,6+y);
                CHECK(sample(tmp,x,y) == expected && sample(dst,2+x,6+y) == expected);
            }
        uint32_t *p = (uint32_t *)((Uint8 *)front->pixels + 3*front->pitch);
        CHECK(p[1+i] == 0x445566 && p[2-i] == 0x102030 && p[WIDTH] == 0xabababab);
    }

    tig_window_num_windows = 1;
    windows[0].bounds = world.frame;
    int moves[][2] = {{1,0}, {-1,0}, {1,1}, {-1,-1}};
    for (int n = 0; n < 4; ++n) {
        uint32_t before[2*HEIGHT][2*WIDTH];
        int dx = moves[n][0], dy = moves[n][1];
        for (int y = 0; y < w->h; ++y)
            for (int x = 0; x < w->w; ++x) before[y][x] = sample(w,x,y);
        CHECK(!tig_window_scroll(0, dx, dy) && !tig_window_display());
        hd_target_unshare(front); /* read the screen's own pixels below */
        for (int y = 0; y < w->h; ++y)
            for (int x = 0; x < w->w; ++x) {
                int a = x - 2*dx, b = y - 2*dy;
                bool inside = a >= 0 && a < w->w && b >= 0 && b < w->h;
                CHECK(sample(dst,x,y) == (inside ? before[b][a] : before[y][x]));
            }
    }

    CHECK(!tig_video_buffer_fill(&world, &(TigRect){-1,-1,3,5}, 0x103050));
    CHECK(!tig_video_buffer_fill(&world, &(TigRect){2,0,5,4}, 0xa06020));
    CHECK(SDL_SetSurfaceColorKey(panel.surface, false, 0));
    CHECK(SDL_SetSurfaceBlendMode(panel.surface, SDL_BLENDMODE_BLEND));
    CHECK(SDL_SetSurfaceAlphaMod(panel.surface, 128));
    for (int i = 0; i < 2; ++i) {
        if (i) CHECK(hd_target_begin(panel.surface, NULL));
        CHECK(!tig_video_buffer_fill(&panel, NULL, 0x905070));
        CHECK(!tig_video_blit(&world, &world.frame, &world.frame));
        CHECK(!tig_video_blit(&panel, &panel.frame, &(TigRect){1,0,2,1}));
        for (int x = 0; x < dst->w; ++x) {
            uint32_t pixel = ((uint32_t *)front->pixels)[x/2] & 0xffffff;
            CHECK(sample(dst,x,0) == pixel && sample(dst,x,1) == pixel);
            CHECK(sample(dst,x,2) == (x < 4 ? 0x103050 : 0xa06020));
        }
    }

    /* Per-pixel source-over: fully transparent, fractional and opaque. */
    uint32_t rgba[] = {0x00550011, 0x7f226699, 0xff993311};
    SDL_Surface *layer = SDL_CreateSurfaceFrom(3,1,SDL_PIXELFORMAT_ARGB8888,rgba,12);
    SDL_Rect strip = {0,0,3,1};
    CHECK(layer && hd_ops_blit(layer, &strip, front, &(SDL_Rect){2,2,3,1}, 0));
    CHECK(sample(dst,4,4) == 0xa06020 && sample(dst,9,5) == 0x993311);
    uint32_t mixed = ((uint32_t *)((Uint8 *)front->pixels + 2*front->pitch))[3] & 0xffffff;
    CHECK(mixed != 0xa06020 && sample(dst,6,4) == mixed && sample(dst,7,5) == mixed);
    SDL_DestroySurface(layer);

    /* Floating text: a keyed copy flagged ALPHA_CONST. Classic ignores the
     * opacity, so the text is solid and HD detail survives under the key. */
    TigVideoBuffer* text;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo) {
                                       .flags = TIG_VIDEO_BUFFER_CREATE_COLOR_KEY, .width = 2, .height = 1, .color_key = 0x00ff00 },
        &text));
    CHECK(!tig_video_buffer_fill(text, NULL, 0x00ff00));
    CHECK(!tig_video_buffer_fill(text, &(TigRect) { 1, 0, 1, 1 }, 0xe0d0c0));
    const HdTarget* detail = hd_target_begin(world.surface, &(TigRect) { 1, 1, 2, 1 });
    CHECK(detail);
    for (int y = 0; y < 2; ++y)
        for (int x = 0; x < 4; ++x)
            detail->pixels[(2 + y) * (detail->pitch / 4) + 2 + x] = checker(2 + x, 2 + y);
    hd_target_finish(world.surface, detail->order, true);
    for (int opacity = 0; opacity < 256; opacity += 85) {
        CHECK(!tig_video_buffer_blit(&(TigVideoBufferBlitInfo) { .flags = TIG_VIDEO_BUFFER_BLIT_BLEND_ALPHA_CONST,
            .src_video_buffer = text,
            .src_rect = &text->frame,
            .dst_video_buffer = &world,
            .dst_rect = &(TigRect) { 1, 1, 2, 1 },
            .alpha = { opacity } }));
        CHECK(!hd_targets_rejections());
        CHECK((((uint32_t*)((Uint8*)world.surface->pixels + world.surface->pitch))[2] & 0xffffff) == 0xe0d0c0);
        for (int y = 0; y < 2; ++y)
            for (int x = 0; x < 4; ++x)
                CHECK(sample(detail, 2 + x, 2 + y) == (x < 2 ? checker(2 + x, 2 + y) : 0xe0d0c0));
    }
    CHECK(!tig_video_buffer_destroy(text));

    /* Stretched 3x2 at -3 can succeed with zero copied pixels: HD keeps its
     * own. Never infer ordinary coverage. */
    TigVideoBuffer *small;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=3,.height=2}, &small));
    op.src_video_buffer = small;
    from = (TigRect){0,0,3,2};
    to = (TigRect){-3,0,6,4};
    uint32_t original[HEIGHT][WIDTH];
    for (int j = 0; j < HEIGHT; ++j)
        memcpy(original[j], (Uint8 *)world.surface->pixels + j*world.surface->pitch, sizeof(original[j]));
    static uint32_t kept[4 * HEIGHT * WIDTH];
    CHECK((size_t)dst->pitch * dst->h == sizeof(kept));
    memcpy(kept, dst->pixels, sizeof(kept));
    CHECK(!tig_video_buffer_blit(&op) && !hd_targets_rejections() && dst->valid && !memcmp(kept, dst->pixels, sizeof(kept)));
    for (int j = 0; j < HEIGHT; ++j)
        CHECK(!memcmp(original[j], (Uint8 *)world.surface->pixels + j*world.surface->pitch, sizeof(original[j])));
    CHECK(!tig_video_fill(NULL, 0x778899) && dst->valid && *(uint32_t*)front->pixels == 0x778899);
    CHECK(!tig_video_buffer_destroy(small));
    op.src_video_buffer = bridge;
    for (int fault = 0; fault < 4; ++fault) {
        hd_targets_configure(4096, 4096);
        hd_targets_window(true);
        CHECK(!tig_video_fill(NULL, 0) && !tig_video_buffer_fill(&world, NULL, 123));
        hd_targets_window(false);
        from = to = (TigRect){0,0,1,1};
        if (fault == 0) {
            unsigned pixel;
            CHECK(!tig_video_buffer_get_pixel_color(&world, 0, 0, &pixel) && pixel == 123);
        } else {
            if (fault == 1) CHECK(hd_target_begin(bridge->surface, &from)); /* unknown contents */
            if (fault == 2) op.flags = TIG_VIDEO_BUFFER_BLIT_FLIP_Y;
            if (fault == 3) {
                op.flags = 0;
                CHECK(SDL_SetSurfaceBlendMode(bridge->surface, SDL_BLENDMODE_ADD));
            }
            CHECK(!tig_video_buffer_blit(&op));
        }
        const HdTarget* out = hd_target_get(world.surface);
        CHECK(!hd_targets_rejections() && hd_target_get(front)->valid && out->valid);
        for (int y = 0; y < out->h; ++y)
            for (int x = 0; x < out->w; ++x)
                CHECK(sample(out, x, y) == (((uint32_t*)((Uint8*)world.surface->pixels + y / 2 * world.surface->pitch))[x / 2] & 0xffffff));
    }
    CHECK(!tig_video_buffer_destroy(bridge) && !tig_video_buffer_destroy(scratch));
    fputs("PASS: ordered HD copies, clipped scratch reuse, source-over, self-scroll and fallback\n", stderr);
}
