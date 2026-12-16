/* Run against the disposable source and store made by store_smoke.py only. */
static SDL_Surface *store_frame;

static void store_readback(SDL_Renderer *renderer)
{
    CHECK(!store_frame);
    store_frame = SDL_RenderReadPixels(renderer, NULL);
    CHECK(store_frame);
}

static void store_read_only(tig_window_handle_t window)
{
    TigVideoBuffer* preview;
    TigVideoBufferCreateInfo info = { .width = 468, .height = 300 };
    CHECK(!tig_video_buffer_create(&info, &preview));
    TigRect src = { 0, 0, 800, 600 }, dst = { 0, 0, 468, 300 };
    TigWindowBlitInfo blit = { .type = TIG_WINDOW_BLT_WINDOW_TO_VIDEO_BUFFER,
        .src_window_handle = window,
        .dst_video_buffer = preview,
        .src_rect = &src,
        .dst_rect = &dst,
        .vb_blit_flags = TIG_VIDEO_BUFFER_BLIT_SCALE_LINEAR | TIG_VIDEO_BUFFER_BLIT_SNAPSHOT };
    uint64_t before = hd_targets_rejections();
    CHECK(!tig_window_blit(&blit) && hd_targets_rejections() == before);
    CHECK(!hd_target_get(hd_art_surface(preview)));
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(hd_art_surface(preview), 234, 150, &r, &g, &b, &a)
        && r == 0x88 && g == 0x44 && b == 0x22);
    CHECK(!tig_video_buffer_destroy(preview));

    TigInitInfo init = { 0 };
    TigVideoScreenshotSettings cfg = { .key = SDL_SCANCODE_F12 };
    CHECK(!tig_message_init(&init) && !tig_video_screenshot_set_settings(&cfg)
        && !tig_video_screenshot_make() && hd_targets_rejections() == before);
    SDL_Surface* bmp = SDL_LoadBMP("screen0000.bmp");
    CHECK(bmp && bmp->w == 800 && bmp->h == 600);
    CHECK(SDL_ReadSurfacePixel(bmp, 384, 288, &r, &g, &b, &a) && r == 0x88 && g == 0x44 && b == 0x22);
    SDL_DestroySurface(bmp);
    tig_message_exit();

    const unsigned long long serial = tig_video_publication().serial;
    CHECK(!tig_window_display());
    HdPublication frame = tig_video_publication();
    CHECK(frame.serial == serial + 1 && frame.reason == HD_READY && frame.hd && hd_targets_rejections() == before);
    CHECK(SDL_ReadSurfacePixel(store_frame, 768, 576, &r, &g, &b, &a) && r == 0 && g == 0xff && b == 0xff);
    SDL_DestroySurface(store_frame);
    store_frame = NULL;
}

static int store_smoke(const char *control)
{
    bool corrupt = !strcmp(control, "corrupt");
    bool override_draw = !strcmp(control, "override");
    bool pair = override_draw || !strcmp(control, "pair");
    bool reads = !strcmp(control, "reads");
    CHECK(corrupt || pair || reads || !strcmp(control, "valid"));
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    TigInitInfo init = {.bpp=32, .width=1600, .height=1200, .flags=TIG_INITIALIZE_WINDOWED,
        .art_file_path_resolver=family_path};
    tig_memory_init(&init); tig_color_init(&init); tig_palette_init(&init); tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && !tig_video_init(&init));
    init.width = 800; init.height = 600;
    CHECK(!tig_video_resize_logical(init.width, init.height));
    CHECK(!tig_rect_init(&init) && !tig_window_init(&init) && !tig_mouse_init(&init) && !tig_mouse_hide());
    tig_window_handle_t window;
    TigWindowData data = {.rect={0,0,800,600}, .background_color=0x204060};
    CHECK(!tig_window_create(&data, &window));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback, NULL);
    TigVideoBuffer *scratch = NULL;
    if (pair) {
        TigVideoBufferCreateInfo info = {.width=800, .height=600,
            .flags=TIG_VIDEO_BUFFER_CREATE_SYSTEM_MEMORY | TIG_VIDEO_BUFFER_CREATE_COLOR_KEY,
            .color_key=0x00ff00, .background_color=0x00ff00};
        CHECK(!tig_video_buffer_create(&info, &scratch));
    }
    SDL_Surface *reference = NULL;
    for (int pass = 0; pass < 3; ++pass) {
        bool hd = pass == 1 && !override_draw;
        if (pass) {
            tig_video_hd_request(pass == 1);
            tig_video_hd_begin();
        }
        CHECK(hd_groups_enabled() == (pass == 1));
        TigRect area = {0,0,32,24}, dst = {384,288,32,24};
        TigArtBlitInfo b = {.src_rect=&area, .dst_rect=&dst, .flags=TIG_ART_BLT_PALETTE_ORIGINAL};
        CHECK(!tig_window_vbid_get(window, &b.dst_video_buffer));
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x204060));
        CHECK(!tig_art_scenery_id_create(0,0,0,0,0,&b.art_id));
        TigRect other = {64,64,32,24};
        TigPalette palette = {0};
        TigArtBlitInfo second;
        if (pair) {
            /* Match the queued world draws; change only the palette selection. */
            b.flags |= TIG_ART_BLT_SCRATCH_VALID;
            b.scratch_video_buffer = scratch;
            second = b;
            second.dst_rect = &other;
            if (override_draw) {
                palette.colors[2] = 0x226688;
                second.flags = TIG_ART_BLT_SCRATCH_VALID | TIG_ART_BLT_PALETTE_OVERRIDE;
                second.palette = &palette;
            }
        }
        tig_art_prepare_static(&b);
        if (pair) tig_art_prepare_static(&second);
        CHECK(!(pair ? tig_window_blit_art(window, &b) : tig_art_blit(&b)));
        if (pair) {
            SDL_Surface *world = hd_art_surface(b.dst_video_buffer);
            if (pass == 1) {
                /* Prove the paired target holds actual detail before the second draw. */
                const HdTarget *t = hd_target_get(world);
                CHECK(t && t->valid && !hd_targets_rejected());
                CHECK(t->pixels && t->w == 1600 && t->h == 1200 && t->pitch >= 1600*4);
                const uint32_t *row = t->pixels + 576*(t->pitch/4);
                CHECK((row[768]&0xffffff) == 0x00ffff && (row[772]&0xffffff) == 0xff00ff);
            }
            /* Same tracked surface, disjoint rectangle: no occlusion of the detail. */
            CHECK(!tig_window_blit_art(window, &second));
            if (pass == 1) {
                const HdTarget *t = hd_target_get(world);
                CHECK(hd_targets_rejected() == override_draw && t && t->valid == !override_draw);
            }
        }
        CHECK(!hd_live_failed());
        if (pass) tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication frame = tig_video_publication();
        CHECK(frame.serial == (uint64_t)pass + 1 + (reads && pass == 2) && frame.hd == hd);
        CHECK(frame.reason == (pass != 1 ? HD_CLASSIC : override_draw ? HD_REJECTED
                                                                      : HD_READY));
        CHECK(store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        SDL_Surface *pixels = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
        CHECK(pixels);
        for (int y=0; y<pixels->h; ++y) {
            const uint32_t *p = (const uint32_t *)((const Uint8 *)pixels->pixels + y*pixels->pitch);
            for (int x=0; x<pixels->w; ++x) {
                unsigned rgb = p[x]&0xffffff;
                int u = x-768, v = y-576;
                if (hd && !corrupt) {
                    unsigned expected = 0x204060;
                    if (u>=0 && v>=0 && u<64 && v<48)
                        expected = (u+v)%8 < 4 ? 0x00ffff : 0xff00ff;
                    if (pair && x>=128 && y>=128 && x<192 && y<176)
                        expected = (x+y)%8 < 4 ? 0x00ffff : 0xff00ff;
                    CHECK(rgb == expected);
                } else if (hd) {
                    /* Stock art participates in the HD world; exact 2x nearest
                     * publication need not match filtered Classic edges. */
                    CHECK(rgb == (u >= 0 && v >= 0 && u < 64 && v < 48 ? 0x884422 : 0x204060));
                } else {
                    /* The scaled Classic texture may filter the outermost edge. */
                    if (u>=1 && v>=1 && u<63 && v<47) CHECK(rgb == 0x884422);
                    if (pair && x>=127 && x<=192 && y>=127 && y<=176) {
                        if (x>=129 && x<191 && y>=129 && y<175) CHECK(rgb == (override_draw ? 0x226688 : 0x884422));
                    } else if (u<-1 || v<-1 || u>64 || v>48) CHECK(rgb == 0x204060);
                    if (pass) {
                        const uint32_t *row = (uint32_t *)((Uint8 *)reference->pixels + y*reference->pitch);
                        CHECK(rgb == (row[x]&0xffffff));
                    }
                }
            }
        }
        if (!pass) reference = pixels;
        else SDL_DestroySurface(pixels);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
        if (reads && pass == 1) store_read_only(window);
    }
    SDL_DestroySurface(reference);
    if (scratch) tig_video_buffer_destroy(scratch);
    tig_window_exit(); tig_mouse_exit(); tig_rect_exit(); tig_video_exit();
    tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    SDL_Quit();
    puts(reads ? "classic,detail,reads-preserve-detail,classic" : corrupt ? "classic,original-sequence,classic"
            : override_draw                                               ? "classic,override-fallback,classic"
                                                                          : "classic,detail,classic");
    return 0;
}
