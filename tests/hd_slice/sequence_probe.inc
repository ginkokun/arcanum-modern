
/* Native two-palette fixture with actual TIG presentation and RGB readback. */
static unsigned sequence_pixel(SDL_Surface* pixels, int x, int y)
{
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(pixels, x, y, &r, &g, &b, &a));
    return ((unsigned)r << 16) | ((unsigned)g << 8) | b;
}

static int sequence_budget(const char* mode)
{
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add("."));
    HdManifest pack;
    CHECK(hd_manifest_active(&pack, SDL_getenv("ARC_HD_STORE")));
    hd_groups_configure(&pack, 1, 1000000, 1000000, 1024);
    tig_art_id_t id;
    CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &id));
    HdGroup* good = tig_art_hd_begin(id, 0);
    if (!strcmp(mode, "source-changed")) {
        CHECK(!good && hd_live_failed()); /* not a sequence miss */
    } else {
        CHECK(good && hd_group_frame(good, 0, 0) && !hd_live_failed());
        hd_group_release(good);
        size_t one_sequence = hd_live_bytes();
        CHECK(one_sequence > 0);
        hd_groups_configure(&pack, 1, one_sequence, 1000000, 1024);
        good = tig_art_hd_begin(id, 0);
        CHECK(good && hd_group_frame(good, 0, 0) && hd_live_bytes() == one_sequence);
        CHECK(!tig_art_hd_begin(id, 1) && !hd_live_failed() && hd_live_bytes() == one_sequence);
        CHECK(hd_group_frame(good, 0, 0));
        CHECK(!tig_art_hd_begin(id, 1)); /* same budget miss only logs once */
        hd_group_release(good);
    }
    hd_groups_configure(NULL, 0, 0, 0, 0);
    CHECK(!hd_live_bytes());
    hd_manifest_close(&pack);
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    printf("PASS: %s: bounded residency or fatal source identity as expected\n", mode);
    return 0;
}

static int sequence_probe(const char* mode)
{
    if (!strcmp(mode, "budget") || !strcmp(mode, "source-changed")) return sequence_budget(mode);
    bool pins = !strcmp(mode, "pins");
    bool full = !strcmp(mode, "both") || pins;
    CHECK(full || !strcmp(mode, "missing") || !strcmp(mode, "corrupt"));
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
    tig_window_handle_t window;
    TigWindowData data = { .rect = { 0, 0, 800, 600 }, .background_color = 0x204060 };
    CHECK(!tig_window_create(&data, &window));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback, NULL);
    TigRect area = { 0, 0, 32, 24 }, dst = { 384, 288, 32, 24 }, other = { 64, 64, 32, 24 };
    TigArtBlitInfo b = { .src_rect = &area, .dst_rect = &dst, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    CHECK(!tig_window_vbid_get(window, &b.dst_video_buffer));
    CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &b.art_id));
    TigArtBlitInfo second = b;
    second.art_id = tig_art_id_palette_set(pins ? (unsigned)TIG_ART_TYPE_CRITTER << 28 : b.art_id, 1);
    second.dst_rect = &other;
    for (int pass = 0; pass < 8; ++pass) {
        bool hd = pass >= 2 && pass != 6;
        bool pair = pass == 1 || pass == 3 || pass == 4;
        if (pass == 2 || pass == 6 || pass == 7) {
            tig_video_hd_request(hd);
            tig_video_hd_begin();
        }
        if (pass == 4) tig_art_flush(); /* repeat the miss after the ART cache entry was evicted */
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x204060));
        if (pair && pass == 4 && !pins) {
            tig_art_prepare_static(&second);
            CHECK(!tig_art_blit(&second)); /* also exercise the opposite draw order */
        }
        tig_art_prepare_static(&b);
        CHECK(!tig_art_blit(&b));
        if (pair && (pass != 4 || pins)) {
            if (pins && hd) {
                HdGroup* group = tig_art_hd_begin(second.art_id, 1);
                CHECK(group && hd_group_frame(group, 0, 0));
                hd_group_release(group);
                size_t used = hd_live_bytes();
                for (int n = 1; n <= 65; ++n) {
                    tig_art_prepare_actor(n, &second);
                    CHECK(!hd_live_failed() && hd_live_bytes() == used);
                }
                tig_art_select_actor(65);
            } else {
                tig_art_prepare_static(&second);
            }
            CHECK(!tig_art_blit(&second));
            tig_art_select_actor(0);
        }
        CHECK(!hd_live_failed());
        if (pass >= 2) tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication frame = tig_video_publication();
        CHECK(frame.serial == (uint64_t)pass + 1 && frame.hd == hd);
        CHECK(frame.reason == (hd ? HD_READY : HD_CLASSIC));
        CHECK(store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        CHECK(sequence_pixel(store_frame, 774, 582) == (hd ? 0x00ffff : 0x884422));
        unsigned second_rgb = pair ? (hd && full && !pins ? 0xffff00 : 0x226688) : 0x204060;
        CHECK(sequence_pixel(store_frame, 134, 134) == second_rgb);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
    }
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
    printf("PASS: %s: 8 software presents, verified and original neighbors intact\n", mode);
    return 0;
}
