/* The set through the real start, mode switch, resize and frame of the video
 * module, one command per line of input. Dummy display, synthetic files. */
static int live_path(tig_art_id_t id, char* path, size_t size)
{
    return SDL_GetPathInfo("art/catalogue-static.art", NULL) ? a3a_path(id, path, size) : family_path(id, path, size);
}

/* Draws the first sceneries side by side, presents the world once and names what
 * was shown: the publication, then the middle pixel of each picture. */
static void live_frame(tig_window_handle_t window, int sceneries)
{
    bool switching = tig_video_hd_pending();
    if (switching) tig_video_hd_begin();
    TigVideoBuffer* world;
    CHECK(!tig_window_vbid_get(window, &world) && !tig_video_buffer_fill(world, NULL, 0x204060));
    for (int i = 0; i < sceneries; ++i) {
        TigRect area = { 0, 0, 3, 3 }, at = { 16 + 16 * i, 32, 3, 3 }; /* both fixtures have it */
        TigArtBlitInfo blit = { .src_rect = &area, .dst_rect = &at, .dst_video_buffer = world, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
        CHECK(!tig_art_scenery_id_create(i, 0, 0, 0, 0, &blit.art_id));
        tig_art_prepare_static(&blit);
        CHECK(!tig_art_blit(&blit));
    }
    if (switching) tig_video_hd_redrawn();
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display() && store_frame);
    HdPublication shown = tig_video_publication();
    printf("%s %d", shown.hd ? "hd" : "classic", shown.reason);
    for (int i = 0; i < sceneries; ++i) {
        Uint8 r, g, b, a;
        CHECK(SDL_ReadSurfacePixel(store_frame, 2 * (16 + 16 * i) + 3, 2 * 32 + 3, &r, &g, &b, &a));
        printf(" %02x%02x%02x", r, g, b);
    }
    SDL_DestroySurface(store_frame);
    store_frame = NULL;
}

static int live_probe(void)
{
    static const char* const kinds[] = { "none", "v1", "refused", "set" };
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    TigInitInfo init = { .bpp = 32, .width = 1600, .height = 1200, .flags = TIG_INITIALIZE_WINDOWED, .art_file_path_resolver = live_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && !tig_video_init(&init));
    /* The video start opened the store. This only returns it. */
    HdStore* store = hd_store_start(NULL);
    init.width = 800;
    init.height = 600;
    CHECK(!tig_video_resize_logical(800, 600));
    CHECK(!tig_rect_init(&init) && !tig_window_init(&init) && !tig_mouse_init(&init) && !tig_mouse_hide());
    tig_window_handle_t window;
    CHECK(!tig_window_create(&(TigWindowData) { .rect = { 0, 0, 800, 600 }, .background_color = 0x204060 }, &window));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback, NULL);
    char line[64], word[16];
    unsigned before = 0;
    while (fgets(line, sizeof(line), stdin)) {
        int count = 0;
        CHECK(sscanf(line, "%15s %d", word, &count) >= 1);
        if (!strcmp(word, "frame")) {
            live_frame(window, count);
        } else {
            fputs(word, stdout);
            if (!strcmp(word, "hd") || !strcmp(word, "classic"))
                tig_video_hd_request(*word == 'h');
            else if (!strcmp(word, "resize"))
                CHECK(!tig_video_resize_logical(1200, 900) && !tig_video_resize_logical(800, 600));
            else if (!strcmp(word, "load"))
                tig_video_hd_map_loaded();
            else
                CHECK(!strcmp(word, "state"));
        }
        unsigned open = 0;
        for (size_t i = 0; i < HD_PARTS_OPEN; ++i)
            open += store->open[i].table != NULL;
        printf(" | %s listings %u open %u leases %u hashes %u failed %d redraw %d\n", kinds[store->kind], store->listings, open,
            hd_store_leases(store), hashes - before, hd_live_failed(), tig_video_hd_dropped());
        fflush(stdout);
        before = hashes;
    }
    HdStoreKind kind = store->kind;
    tig_window_exit();
    tig_mouse_exit();
    tig_rect_exit();
    tig_video_exit();
    CHECK(store->kind == kind && !hd_live_bytes()); /* the window is not the owner of the set */
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    SDL_Quit();
    return 0;
}
