#include <limits.h>

/* Run after the Classic oracle, using the same real D0, J and padded front. */
static bool fail_alloc;
static size_t alloc_bytes;
void *__real_SDL_malloc(size_t);
void *__wrap_SDL_malloc(size_t bytes)
{
    alloc_bytes = bytes;
    return fail_alloc ? NULL : __real_SDL_malloc(bytes);
}

static void test_targets(void)
{
    SDL_Surface *s = world.surface;
    const TigRect partial = {-1,-2,3,3}, outside = {INT_MAX,0,INT_MAX,2};
    CHECK(!hd_target_begin(s, NULL) && !hd_targets_bytes());
    hd_targets_configure(4096, 4096);
    CHECK(!hd_target_begin(s, &outside) && !hd_targets_bytes());
    const HdTarget *t = hd_target_begin(s, &partial);
    CHECK(t && t->w == WIDTH * 2 && t->h == HEIGHT * 2 && t->pitch == t->w * 4);
    CHECK(!t->clip.x && !t->clip.y && t->clip.w == 4 && t->clip.h == 2);
    size_t bytes = (size_t)t->pitch * t->h;
    CHECK(hd_targets_bytes() == bytes && alloc_bytes == bytes);
    uint64_t old = t->order, generation = t->generation;
    hd_target_finish(s, old, true);
    CHECK(!t->valid); /* dirty-only start */
    CHECK(SDL_SetSurfaceClipRect(s, &(SDL_Rect){1,2,4,2}));
    CHECK(hd_target_begin(s, NULL) == t && t->clip.x == 2 && t->clip.y == 4);
    CHECK(t->clip.w == 8 && t->clip.h == 4 && SDL_SetSurfaceClipRect(s, NULL));
    hd_target_finish(s, t->order, true);
    CHECK(!t->valid);
    CHECK(hd_target_begin(s, NULL) == t && hd_targets_bytes() == bytes);
    hd_target_finish(s, t->order, false);
    CHECK(!t->valid && hd_target_begin(s, NULL) == t);
    memset(t->pixels, 17, bytes);
    hd_target_finish(s, t->order, true);
    CHECK(t->valid);
    SDL_Surface *alias = s;
    CHECK(hd_target_begin(alias, &partial) == t && !t->valid);
    t->pixels[0] = 23;
    hd_target_finish(alias, t->order, false);
    CHECK(t->valid && t->pixels[0] == 23 && t->pixels[5] == 0x11111111);
    CHECK(!hd_target_begin(s, &outside) && t->valid);
    CHECK(SDL_SetSurfaceClipRect(s, &(SDL_Rect){1,2,1,1}));
    /* Raw access ignores the clip. Reading changes nothing; a written pixel
     * becomes the original, and HD keeps all others. */
    old = t->order;
    CHECK(!tig_video_buffer_lock(&world) && !tig_video_buffer_unlock(&world) && t->valid && t->order == old);
    alloc_bytes = 0;
    unsigned seen_color;
    CHECK(!tig_video_buffer_lock_read(&world) && !tig_video_buffer_unlock(&world));
    CHECK(!tig_video_buffer_get_pixel_color(&world, 0, 0, &seen_color) && !alloc_bytes && t->order == old);
    uint32_t* raw = (uint32_t*)s->pixels + WIDTH - 1;
    CHECK(!tig_video_buffer_lock(&world) && !tig_video_buffer_lock(&world));
    *raw ^= 0x123456;
    CHECK(!tig_video_buffer_unlock(&world) && t->order == old && !tig_video_buffer_unlock(&world));
    CHECK(t->valid && t->order > old && SDL_RectsEqual(&t->clip, &(SDL_Rect) { 2 * WIDTH - 2, 0, 2, 2 }));
    for (int i = 0; i < t->w * t->h; ++i)
        CHECK(t->pixels[i] == (i / t->w < 2 && i % t->w >= t->w - 2 ? *raw : i ? 0x11111111
                                                                               : 23));
    *raw ^= 0x123456;
    CHECK(SDL_SetSurfaceClipRect(s, NULL));
    CHECK(hd_target_begin(s, NULL));
    old = t->order;
    hd_target_release(s);
    CHECK(!hd_targets_bytes() && !hd_target_get(s));
    t = hd_target_begin(s, NULL);
    CHECK(t && t->generation != generation);
    hd_target_finish(s, old, true); /* stale completion after same-address reuse */
    CHECK(!t->valid);
    /* The renderer's copy needs every written region, once. */
    HdTargetUpdate update;
    SDL_Rect* changed = update.regions;
    CHECK(hd_target_take_update(s, &update) && update.count == 1 && SDL_RectsEqual(&changed[0], &(SDL_Rect) { 0, 0, t->w, t->h }));
    CHECK(hd_target_take_update(s, &update) && !update.count);
    CHECK(hd_target_begin(s, &(TigRect) { 0, 0, 1, 1 }) && hd_target_begin(s, &(TigRect) { WIDTH - 1, HEIGHT - 1, 1, 1 }));
    CHECK(hd_target_take_update(s, &update) && update.count == 2);
    CHECK(hd_target_begin(s, &(TigRect) { 0, 0, 1, 1 }) && hd_target_begin(s, &(TigRect) { 1, 0, 1, 1 }));
    CHECK(hd_target_take_update(s, &update) && update.count == 1 && SDL_RectsEqual(&changed[0], &(SDL_Rect) { 0, 0, 4, 2 }));
    bool seen[HEIGHT][WIDTH] = { 0 };
    for (int i = 0; i < 200; ++i) {
        int x = i * 7 % WIDTH, y = i * 5 % HEIGHT;
        if (i % 3 == 0) CHECK(hd_target_begin(s, &(TigRect) { x, y, 1, 1 }) && (seen[y][x] = true));
        if (i % 20 != 19) continue;
        CHECK(hd_target_take_update(s, &update));
        int count = update.count;
        CHECK(count > 0 && count <= HD_CHANGED_MAX);
        for (y = 0; y < HEIGHT; ++y)
            for (x = 0; x < WIDTH; ++x) {
                bool sent = false;
                for (int k = 0; k < count; ++k)
                    sent |= SDL_PointInRect(&(SDL_Point) { 2 * x + 1, 2 * y + 1 }, &changed[k]);
                CHECK(sent || !seen[y][x]);
                seen[y][x] = false;
            }
    }
    alias = SDL_CreateSurfaceFrom(s->w, s->h, s->format, s->pixels, s->pitch);
    CHECK(alias && !hd_target_begin(alias, NULL) && !hd_targets_bytes());
    CHECK(!hd_targets_exhausted());
    SDL_DestroySurface(alias);

    hd_targets_configure(bytes, 4096);
    CHECK(hd_target_begin(s, NULL) && hd_targets_bytes() == bytes);
    CHECK(!hd_target_begin(panel.surface, NULL) && !hd_targets_bytes() && !hd_target_get(s));
    hd_targets_configure(bytes-1, 4096);
    CHECK(!hd_target_begin(s, NULL) && !hd_targets_bytes() && hd_targets_exhausted());
    hd_targets_configure(bytes, 2*WIDTH-1);
    CHECK(!hd_target_begin(s, NULL) && !hd_targets_exhausted());
    hd_targets_configure(bytes, 4096);
    fail_alloc = true;
    CHECK(!hd_target_begin(s, NULL) && hd_targets_exhausted());
    fail_alloc = false;
    CHECK(!hd_targets_bytes() && !hd_target_begin(s, NULL)); /* suspended */

    /* The pool follows the screen: four doubled full-screen pictures. */
    const struct {
        int w, h;
        size_t bytes;
    } screens[] = {
        { 800, 600, HD_TARGETS_MIN },
        { 1280, 800, HD_TARGETS_MIN },
        { 1920, 1080, 4u * 3840 * 2160 * 4 },
        { 2560, 1440, 4u * 5120 * 2880 * 4 },
        { 3840, 2160, HD_TARGETS_MAX },
        { 8192, 8192, HD_TARGETS_MAX },
    };
    for (size_t i = 0; i < SDL_arraysize(screens); ++i) {
        SDL_Surface screen = { .w = screens[i].w, .h = screens[i].h };
        CHECK(hd_targets_budget(&screen) == screens[i].bytes);
    }
    CHECK(hd_targets_budget(NULL) == HD_TARGETS_MIN);

    SDL_Surface *tiny[17];
    hd_targets_configure(4096, 4096);
    for (int i = 0; i < 17; ++i) {
        tiny[i] = SDL_CreateSurface(1,1,SDL_PIXELFORMAT_XRGB8888);
        CHECK(tiny[i] && (hd_target_begin(tiny[i], NULL) != NULL) == (i < 16));
    }
    CHECK(!hd_targets_bytes() && hd_targets_exhausted());
    for (int i = 0; i < 17; ++i) SDL_DestroySurface(tiny[i]);

    hd_targets_configure(4096, 4096);
    work_test = true; /* no further golden output */
    TigVideoBuffer *scratch;
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=2,.height=1}, &scratch));
    CHECK(!tig_video_buffer_fill(scratch, NULL, 0) && !hd_targets_bytes());
    tig_window_ctx_flags = TIG_INITIALIZE_SCRATCH_BUFFER;
    windows[1].flags = TIG_WINDOW_TRANSPARENT;
    windows[1].secondary_video_buffer = scratch;
    panel.frame = (TigRect){0,0,2,1};
    SDL_Surface *front = tig_video_state.surface;
    uint32_t *row = (uint32_t *)((uint8_t *)front->pixels + 3*front->pitch);
    row[0] = 0;
    tig_window_dirty_rects = tig_rect_node_create();
    CHECK(tig_window_dirty_rects);
    tig_window_dirty_rects->rect = windows[1].frame;
    CHECK(!tig_window_display());
    const HdTarget *tmp = hd_target_get(scratch->surface), *dst = hd_target_get(front);
    CHECK(tmp && dst && tmp->order < dst->order && tmp->pixels != dst->pixels);
    CHECK(tmp->valid && !dst->valid && tmp->clip.y == 0 && dst->clip.y == 6);
    CHECK(!hd_target_get(s) && !hd_target_get(panel.surface)); /* no blanket mirroring */
    CHECK((row[0] & 0xffffff) == 0x802060 && row[WIDTH] == 0xabababab);
    CHECK(hd_targets_bytes() == bytes + (size_t)tmp->pitch * tmp->h);
    CHECK(!tig_video_buffer_destroy(scratch) && hd_targets_bytes() == bytes);
    CHECK(hd_target_begin(front, NULL) == dst);
    memset(dst->pixels, 0, bytes);
    hd_target_finish(front, dst->order, true);
    CHECK(!tig_window_display() && dst->valid); /* clean flip */
    old = dst->order;
    CHECK(SDL_SetSurfaceClipRect(front, &(SDL_Rect){4,3,2,1}));
    CHECK(!tig_video_fill(&(TigRect){1,3,1,1}, 0) && dst->valid && dst->order == old);
    CHECK((row[1] & 0xffffff) == 0x802060 && dst->clip.w == dst->w);
    CHECK(!tig_video_fill(&(TigRect){3,3,2,1}, 0x9876) && dst->valid && dst->order > old);
    CHECK((row[4] & 0xffffff) == 0x9876 && dst->clip.x == 8 && dst->clip.w == 2);
    CHECK(SDL_SetSurfaceClipRect(front, NULL) && !tig_video_fill(NULL, 0));
    CHECK(!tig_video_buffer_fill(&world, NULL, 0x1234));
    TigRect from = {0,0,4,1}, to = {-2,3,4,1};
    CHECK(!tig_video_blit(&world, &from, &to));
    for (int i = 0; i < WIDTH; ++i) CHECK((row[i] & 0xffffff) == (i < 4 ? 0x1234 : 0));
    CHECK(dst->clip.x == 0 && dst->clip.w == 8 && dst->clip.y == 6 && dst->clip.h == 2);
    CHECK(!tig_video_fill(NULL, 0));
    from.x = -1;
    CHECK(!tig_video_blit(&world, &from, &to) && dst->clip.x == 2 && dst->clip.w == 6);
    for (int i = 0; i < WIDTH; ++i) CHECK((row[i] & 0xffffff) == (i && i < 4 ? 0x1234 : 0));
    for (int x = 0; x < dst->w; ++x) CHECK(sample(dst,x,6) == (x >= 2 && x < 8 ? 0x1234 : 0));
    CHECK(tig_video_resize_logical(1,1) && hd_targets_bytes() == bytes);
    test_updates(front);
    test_ops(front);
    test_publish(front);
    CHECK(!tig_video_resize_logical(800,600) && !hd_targets_bytes());
    fputs("PASS: physical target lifetime, ordered scratch, clips, validity and byte limits\n", stderr);
}
