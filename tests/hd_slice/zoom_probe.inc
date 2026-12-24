/* One logical resize with a mounted synthetic pack: the real window, video,
 * ART and pack code, driven in the order of modern_world_resize and
 * gamelib_draw. The counters are the bench build's own (bench_zoom.c); the
 * wrapped SHA-256 count is the independent witness for the reload. */
#include "tig/bench_zoom.h"
#ifdef ARC_BENCH
static tig_window_handle_t zoom_window;

/* Three drawn sources; the pack also declares part3, which is never drawn. */
static void zoom_draw(bool mount)
{
    TigVideoBuffer* world;
    CHECK(!tig_window_vbid_get(zoom_window, &world));
    BENCH_ZOOM_CLOCK(start);
    if (mount) tig_video_hd_begin();
    CHECK(!tig_video_buffer_fill(world, NULL, 0x204060));
    TigRect area = { 0, 0, 3, 4 };
    for (int i = 0; i < 3; ++i) {
        TigRect dst = { 380 + 40 * i, 300, 3, 4 };
        TigArtBlitInfo b = { .src_rect = &area, .dst_rect = &dst, .dst_video_buffer = world, .flags = TIG_ART_BLT_SCRATCH_VALID };
        if (i < 2) {
            CHECK(!tig_art_scenery_id_create(i, 0, 0, 0, 0, &b.art_id));
            tig_art_prepare_static(&b);
        } else {
            b.art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28;
            tig_art_prepare_actor(17, &b);
            tig_art_select_actor(17);
        }
        CHECK(!tig_window_blit_art(zoom_window, &b));
    }
    tig_art_select_actor(0);
    if (mount) tig_video_hd_redrawn();
    bench_zoom_redrawn(start);
}

static void zoom_show(int reason)
{
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && store_frame);
    HdPublication shown = tig_video_publication();
    if ((int)shown.reason != reason) fprintf(stderr, "reason=%d expected=%d\n", shown.reason, reason);
    CHECK((int)shown.reason == reason && shown.hd == (reason == HD_READY));
    SDL_Surface* frame = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
    CHECK(frame);
    Uint32 crc = 0;
    for (int y = 0; y < frame->h; ++y)
        crc = SDL_crc32(crc, (Uint8*)frame->pixels + y * frame->pitch, 4 * (size_t)frame->w);
    printf("frame %d %08x\n", reason, (unsigned)crc);
    SDL_DestroySurface(frame);
    SDL_DestroySurface(store_frame);
    store_frame = NULL;
}

static bool zoom_resize(int wheels, int width, int height)
{
    for (int i = 0; i < wheels; ++i)
        bench_zoom_wheel(1.5f);
    bench_zoom_resize(width, height);
    bool ok = bench_zoom_resized(tig_window_resize_world(zoom_window, width, height) == TIG_OK);
    if (ok) bench_zoom_modules();
    bench_zoom_synced();
    return ok;
}

static int zoom_probe(const char* mode)
{
    bool classic = !strcmp(mode, "classic");
    int ready = classic ? HD_CLASSIC : !strcmp(mode, "missing") ? HD_PACK
                                                                : HD_READY;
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
    TigWindowData data = { .rect = { 0, 0, 800, 600 }, .background_color = 0x204060 };
    CHECK(!tig_window_create(&data, &zoom_window));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback, NULL);

    /* The first mount and a warm frame are outside every step. */
    tig_video_hd_request(!classic);
    zoom_draw(!classic);
    zoom_show(ready);
    unsigned cold = hashes;
    zoom_draw(false);
    zoom_show(ready);
    CHECK(hashes == cold);

    if (!strcmp(mode, "steps") || classic || !strcmp(mode, "missing") || !strcmp(mode, "bare")) {
        for (int i = 1; i <= 10; ++i) {
            unsigned before = hashes;
            CHECK(zoom_resize(1, 800 + 16 * i, 600 + 12 * i));
            CHECK(tig_video_hd_pending() == !classic && tig_video_hd_resize_pending() == !classic);
            zoom_draw(!classic);
            zoom_show(ready);
            printf("hashes %u\n", hashes - before);
        }
        unsigned before = hashes;
        zoom_draw(false); /* a frame without a resize belongs to no step */
        zoom_show(ready);
        CHECK(hashes == before);
    } else if (!strcmp(mode, "deferred")) {
        /* The mount waits for a safe moment: one Classic frame in between. */
        CHECK(zoom_resize(3, 816, 612));
        zoom_draw(false);
        zoom_show(HD_CLASSIC);
        zoom_draw(true);
        zoom_show(HD_READY);
    } else if (!strcmp(mode, "coalesced")) {
        CHECK(zoom_resize(1, 816, 612) && zoom_resize(0, 832, 624));
        zoom_draw(true);
        zoom_show(HD_READY);
    } else if (!strcmp(mode, "refused")) {
        CHECK(!zoom_resize(1, 799, 600) && !tig_video_hd_pending() && hd_groups_enabled());
        zoom_draw(false);
        zoom_show(HD_READY);
    } else if (!strcmp(mode, "texture") || !strcmp(mode, "output")) {
        /* One refusal by the renderer after a good redraw: the next present
         * retries it, without a new draw, mount or load. */
        bool texture = !strcmp(mode, "texture");
        SDL_Renderer* renderer;
        CHECK(!tig_video_renderer_get(&renderer));
        SDL_PropertiesID props = SDL_GetRendererProperties(renderer);
        Sint64 limit = SDL_GetNumberProperty(props, SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 0);
        CHECK(zoom_resize(1, 816, 612));
        zoom_draw(true);
        unsigned loaded = hashes;
        CHECK(texture ? SDL_SetNumberProperty(props, SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 1)
                      : SDL_SetRenderScale(renderer, 2, 2));
        zoom_show(texture ? HD_TEXTURE : HD_OUTPUT);
        CHECK(texture ? SDL_SetNumberProperty(props, SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, limit)
                      : SDL_SetRenderScale(renderer, 1, 1));
        zoom_show(HD_READY);
        CHECK(hashes == loaded);
    } else if (!strcmp(mode, "memory")) {
        CHECK(zoom_resize(1, 2048, 1200));
        zoom_draw(true);
        zoom_show(HD_MEMORY);
    } else {
        CHECK(!strcmp(mode, "unfinished") && zoom_resize(1, 816, 612));
    }
    CHECK(!hd_live_failed());
    tig_video_hd_request(false);
    if (tig_video_hd_pending()) tig_video_hd_begin();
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
    puts("done");
    return 0;
}
#else
static int zoom_probe(const char* mode)
{
    fprintf(stderr, "zoom %s needs an ARC_BENCH and ARC_HD_SLICE build\n", mode);
    return 1;
}
#endif
