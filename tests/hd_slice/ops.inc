static uint32_t sample(const HdTarget *t, int x, int y)
{
    CHECK(t && t->valid && x >= 0 && x < t->w && y >= 0 && y < t->h);
    return t->pixels[y*(t->pitch/4) + x] & 0xffffff;
}

static uint32_t checker(int x, int y)
{
    return (((x ^ y) & 1) ? 0x800000 : 0x008000) + 32*y + x;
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
    CHECK(w && mid && dst && mid->pitch == 4*mid->w && w->pitch > 4*w->w);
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

    /* Stretched 3x2 at -3 can succeed with zero copied pixels. Never infer
     * ordinary coverage or allow a later fill to repair this candidate. */
    TigVideoBuffer *small;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=3,.height=2}, &small));
    op.src_video_buffer = small;
    from = (TigRect){0,0,3,2};
    to = (TigRect){-3,0,6,4};
    uint32_t original[HEIGHT][WIDTH];
    for (int j = 0; j < HEIGHT; ++j)
        memcpy(original[j], (Uint8 *)world.surface->pixels + j*world.surface->pitch, sizeof(original[j]));
    CHECK(!tig_video_buffer_blit(&op) && hd_targets_rejections() == 1 && !dst->valid);
    for (int j = 0; j < HEIGHT; ++j)
        CHECK(!memcmp(original[j], (Uint8 *)world.surface->pixels + j*world.surface->pitch, sizeof(original[j])));
    CHECK(!tig_video_fill(NULL, 0x778899) && !dst->valid && *(uint32_t *)front->pixels == 0x778899);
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
        CHECK(hd_targets_rejections() && !hd_target_get(front)->valid && !hd_target_get(world.surface)->valid);
    }
    CHECK(!tig_video_buffer_destroy(bridge) && !tig_video_buffer_destroy(scratch));
    fputs("PASS: ordered HD copies, clipped scratch reuse, source-over, self-scroll and fallback\n", stderr);
}
