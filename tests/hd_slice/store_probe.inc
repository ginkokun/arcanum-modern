/* Run against the disposable source and store made by store_smoke.py only. */
static SDL_Surface *store_frame;

static void store_readback(SDL_Renderer *renderer)
{
    CHECK(!store_frame);
    store_frame = SDL_RenderReadPixels(renderer, NULL);
    CHECK(store_frame);
}

#ifdef ARC_HD_ROUTE
static bool store_light(tig_art_id_t id, TigPaletteModifyInfo *m)
{
    *m = (TigPaletteModifyInfo){.flags=TIG_PALETTE_MODIFY_TINT, .tint_color=0x304050};
    return tig_art_type(id) == TIG_ART_TYPE_SCENERY || tig_art_type(id) == TIG_ART_TYPE_CRITTER;
}

static void probe_window(tig_window_handle_t window, TigArtBlitInfo *b, bool owner)
{
    tig_route_begin(b, owner);
    int rc = tig_window_blit_art(window, b);
    tig_route_end(rc);
    CHECK(!rc);
}

static void probe_lighting(tig_window_handle_t window, TigArtBlitInfo b)
{
    /* A sparse palette isn't a witness: 0x304050 and 0x304051 both make
     * 0x884422 -> 0x19110a but disagree for a new blue=255 HD detail. */
    unsigned base = tig_color_make(136,68,34);
    CHECK(tig_color_mul(base,0x304050) == tig_color_mul(base,0x304051));
    CHECK(tig_color_mul(255,0x304050) != tig_color_mul(255,0x304051));
    for (unsigned v = 0; v < 256; ++v)
        for (unsigned t = 0; t < 256; ++t)
            CHECK((tig_color_mul(tig_color_make(v,v,v),tig_color_make(t,t,t)) & 0xffffff)
                == 0x010101u * (v*t/255));
    SDL_Surface *s = hd_art_surface(b.dst_video_buffer);
    Uint32 *center = (Uint32 *)s->pixels + 300*(s->pitch/4) + 400;
    b.flags = TIG_ART_BLT_SCRATCH_VALID;
    sub_5022B0(store_light);
    sub_5022D0();
    probe_window(window,&b,false); /* unregistered callback, identical pixels */
    tig_art_register_outdoor(store_light);
    sub_5022D0();
    probe_window(window,&b,false);
    CHECK((*center&0xffffff)==0x19110a && !tig_art_hd_begin(b.art_id,0));
    TigArtAnimData d;
    CHECK(!tig_art_anim_data(b.art_id,&d));
    d.palette1->colors[255] ^= 1;
    probe_window(window,&b,false); /* corrupt unused palette slot */
    sub_5022D0();
    TigRect smaller = {384,288,16,12};
    TigArtBlitInfo scaled = b;
    scaled.dst_rect = &smaller;
    probe_window(window,&scaled,false);
    b.flags |= TIG_ART_BLT_PALETTE_ORIGINAL;
    probe_window(window,&b,false);
    CHECK((*center&0xffffff)==0x884422); /* no double tint */
    b.flags = TIG_ART_BLT_SCRATCH_VALID;
    b.art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28;
    probe_window(window,&b,false); /* missing actor owner */
    probe_window(window,&b,true); /* generated on a cold load */
    sub_5022B0(NULL);
    probe_window(window,&b,true); /* stale generation */
    sub_5022D0();
}
#endif

static int store_smoke(const char *control)
{
    bool corrupt = !strcmp(control, "corrupt");
    bool classic = !strcmp(control, "classic");
    bool mixed = !strcmp(control, "mixed");
    CHECK(corrupt || classic || mixed || !strcmp(control, "valid"));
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
    SDL_Surface *reference = NULL;
    for (int pass = 0; pass < 3; ++pass) {
        bool request = pass == 1 && !classic;
        bool hd = request && !corrupt && !mixed;
        if (pass) {
            tig_video_hd_request(request);
            tig_video_hd_begin();
        }
        CHECK(hd_groups_enabled() == request);
        TigRect area = {0,0,32,24}, dst = {384,288,32,24};
        TigArtBlitInfo b = {.src_rect=&area, .dst_rect=&dst, .flags=TIG_ART_BLT_PALETTE_ORIGINAL};
        CHECK(!tig_window_vbid_get(window, &b.dst_video_buffer));
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x204060));
        CHECK(!tig_art_scenery_id_create(0,0,0,0,0,&b.art_id));
        tig_art_prepare_static(&b);
#ifdef ARC_HD_ROUTE
        if (classic) {
            probe_lighting(window,b);
            TigPalette override = {0};
            b.flags = TIG_ART_BLT_PALETTE_OVERRIDE | TIG_ART_BLT_SCRATCH_VALID;
            b.palette = &override;
            probe_window(window,&b,false);
            b.flags = TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_SCRATCH_VALID;
            b.palette = NULL;
            CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x204060));
        }
        tig_route_begin(&b, false);
#endif
        CHECK(!tig_window_blit_art(window, &b));
#ifdef ARC_HD_ROUTE
        tig_route_end(TIG_OK);
        if (mixed && request) {
            /* The first patch really sampled HD. A disjoint logical write on
             * the same target must reject the entire presentation. */
            TigRect aside = {480,288,32,24};
            TigPalette override = {.colors={[2]=0x204060}};
            b.dst_rect = &aside;
            b.flags = TIG_ART_BLT_PALETTE_OVERRIDE | TIG_ART_BLT_SCRATCH_VALID;
            b.palette = &override;
            probe_window(window,&b,false);
            CHECK(hd_targets_rejected());
        }
#endif
        CHECK(hd_live_failed() == (pass == 1 && corrupt));
        if (pass) tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication frame = tig_video_publication();
        CHECK(frame.serial == (uint64_t)pass+1 && frame.hd == hd);
        CHECK(frame.reason == (!request ? HD_CLASSIC : corrupt ? HD_PACK : mixed ? HD_REJECTED : HD_READY));
        CHECK(store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        SDL_Surface *pixels = SDL_ConvertSurface(store_frame, SDL_PIXELFORMAT_XRGB8888);
        CHECK(pixels);
        for (int y=0; y<pixels->h; ++y) {
            const uint32_t *p = (const uint32_t *)((const Uint8 *)pixels->pixels + y*pixels->pitch);
            for (int x=0; x<pixels->w; ++x) {
                unsigned rgb = p[x]&0xffffff;
                int u = x-768, v = y-576;
                if (hd) {
                    unsigned expected = 0x204060;
                    if (u>=0 && v>=0 && u<64 && v<48)
                        expected = (u+v)%8 < 4 ? 0x00ffff : 0xff00ff;
                    CHECK(rgb == expected);
                } else {
                    /* The scaled Classic texture may filter the outermost edge. */
                    if (u>=1 && v>=1 && u<63 && v<47) CHECK(rgb == 0x884422);
                    if (u<-1 || v<-1 || u>64 || v>48) CHECK(rgb == 0x204060);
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
    }
    SDL_DestroySurface(reference);
    tig_window_exit(); tig_mouse_exit(); tig_rect_exit(); tig_video_exit();
    tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    SDL_Quit();
    puts(mixed ? "classic,rejected,classic" : classic ? "classic,classic,classic" : corrupt ? "classic,pack-fallback,classic" : "classic,detail,classic");
    return 0;
}
