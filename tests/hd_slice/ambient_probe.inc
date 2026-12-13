/* Synthetic live store, 2x software renderer. Independent arithmetic reference. */
static unsigned outdoor;

static bool test_outdoor(tig_art_id_t id, TigPaletteModifyInfo *m)
{
    m->flags = TIG_PALETTE_MODIFY_TINT;
    m->tint_color = outdoor;
    return tig_art_type(id) == TIG_ART_TYPE_CRITTER || tig_art_type(id) == TIG_ART_TYPE_SCENERY;
}

static unsigned expect_sample(int actor, int frame, int x, int y, unsigned tint)
{
    if (actor && x < 2 && y < 2) return 0x204060; /* original actor mask */
    unsigned channels[] = {211-actor*63, 23+x*31, 255-actor*frame*54};
    unsigned alpha = (unsigned[]){0,128,255}[y%3];
    unsigned rgb = 0;
    for (int c = 0; c < 3; ++c) {
        int shift = 16-8*c;
        unsigned bg = (0x204060 >> shift) & 255;
        unsigned lit = channels[c] * ((tint >> shift) & 255) / 255;
        rgb = (rgb << 8) | ((alpha*lit + (255-alpha)*bg + 127)/255);
    }
    return rgb;
}

static int ambient_test(void)
{
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(),"dummy"));
    TigInitInfo init = {.bpp=32, .width=1600, .height=1200, .flags=TIG_INITIALIZE_WINDOWED,
        .art_file_path_resolver=family_path};
    tig_memory_init(&init); tig_color_init(&init); tig_palette_init(&init); tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && !tig_video_init(&init));
    init.width = 800; init.height = 600;
    CHECK(!tig_video_resize_logical(init.width, init.height));
    CHECK(!tig_rect_init(&init) && !tig_window_init(&init) && !tig_mouse_init(&init) && !tig_mouse_hide());
    tig_window_handle_t win;
    TigWindowData data = {.rect={0,0,800,600}, .background_color=0x204060};
    CHECK(!tig_window_create(&data,&win));
    tig_video_set_overlay(store_readback);
    tig_video_world_layers(store_readback,NULL);
    tig_art_register_outdoor(test_outdoor);
    TigVideoBuffer *vb;
    CHECK(!tig_window_vbid_get(win,&vb));
    SDL_Surface *logical = hd_art_surface(vb), *reference = NULL;
    const unsigned dim = 0x304050;
    /* All 256 Classic entries collide for these two tints, but HD red differs. */
    const unsigned alias = 0x2f4050;
    CHECK(tig_color_mul(0x884422,dim)==tig_color_mul(0x884422,alias));
    CHECK(expect_sample(0,0,2,2,dim)!=expect_sample(0,0,2,2,alias));
    const unsigned lights[] = {dim,dim,0x4bbfee,dim,0xffffff,dim,dim,alias,dim};
    for (int pass=0; pass<9; ++pass) {
        bool hd = pass>0 && pass<8;
        bool original = pass==3;
        bool mixed = pass==5 || pass==6;
        int frame = pass==2 || pass==4;
        if (pass==1 || pass==8) {
            tig_video_hd_request(hd);
            tig_video_hd_begin();
        }
        CHECK(hd_groups_enabled()==hd);
        outdoor = lights[pass];
        sub_5022D0();
        CHECK(!tig_video_buffer_fill(vb,NULL,0x204060));
        TigRect area = {0,0,3,4}, a = {380,300,3,4}, b = {420,300,3,4};
        TigArtBlitInfo tree = {.src_rect=&area,.dst_rect=&a,.dst_video_buffer=vb,
            .flags=TIG_ART_BLT_SCRATCH_VALID | (original ? TIG_ART_BLT_PALETTE_ORIGINAL : 0)};
        CHECK(!tig_art_scenery_id_create(0,0,0,0,0,&tree.art_id));
        TigArtBlitInfo actor = tree;
        actor.art_id = tig_art_id_frame_set((unsigned)TIG_ART_TYPE_CRITTER<<28,frame);
        actor.dst_rect = &b;
        tig_art_prepare_static(&tree);
        tig_art_prepare_actor(17,&actor);
        unsigned before = hashes;
        CHECK(!tig_window_blit_art(win,&tree));
        tig_art_select_actor(17);
        CHECK(!tig_window_blit_art(win,&actor));
        tig_art_select_actor(0);
        CHECK(hashes==before && !hd_live_failed());
        unsigned tint = original ? 0xffffff : outdoor;
        for (int k=0; k<2; ++k) {
            int x = k ? b.x : a.x;
            Uint32 *row = (Uint32 *)logical->pixels + 301*(logical->pitch/4);
            CHECK((row[x+1]&0xffffff) == (tig_color_mul(0x884422,tint)&0xffffff));
            if (hd) {
                const HdTarget *out = hd_target_get(logical);
                CHECK(out && out->valid && !hd_targets_rejected());
                unsigned got = out->pixels[602*(out->pitch/4)+2*x+2]&0xffffff;
                if (got != expect_sample(k,frame,2,2,tint)) fprintf(stderr,"pass=%d k=%d got=%x want=%x\n",pass,k,got,expect_sample(k,frame,2,2,tint));
                CHECK(got == expect_sample(k,frame,2,2,tint));
            }
        }
        if (mixed || !hd) {
            /* A later unsupported draw on the same target, away from both details. */
            TigRect aside = {480,300,3,4};
            TigPalette override = {.colors={[2]=0x000000}};
            tree.dst_rect = &aside;
            tree.flags = pass==6 ? TIG_ART_BLT_BLEND_COLOR_CONST : TIG_ART_BLT_PALETTE_OVERRIDE;
            tree.color = 0;
            tree.palette = &override;
            CHECK(!tig_window_blit_art(win,&tree) && hd_targets_rejected()==mixed);
            CHECK(!(((Uint32 *)logical->pixels)[301*(logical->pitch/4)+481]&0xffffff));
        }
        if (pass==1 || pass==8) tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication pub = tig_video_publication();
        CHECK(pub.serial==(uint64_t)pass+1 && pub.hd==(hd && !mixed));
        CHECK(pub.reason==(!hd ? HD_CLASSIC : mixed ? HD_REJECTED : HD_READY));
        CHECK(store_frame && store_frame->w==1600 && store_frame->h==1200);
        SDL_Surface *pixels = SDL_ConvertSurface(store_frame,SDL_PIXELFORMAT_XRGB8888);
        CHECK(pixels);
        for (int y=0; y<1200; ++y) {
            const Uint32 *row = (Uint32 *)pixels->pixels + y*(pixels->pitch/4);
            for (int x=0; x<1600; ++x) {
                if (pub.hd) {
                    unsigned want = 0x204060;
                    for (int k=0; k<2; ++k) {
                        int u=x-(k ? 840 : 760), v=y-600;
                        if (u>=0 && u<6 && v>=0 && v<8) want=expect_sample(k,frame,u,v,tint);
                    }
                    CHECK((row[x]&0xffffff)==want);
                } else if (pass) {
                    const Uint32 *ref = (Uint32 *)reference->pixels + y*(reference->pitch/4);
                    CHECK((row[x]&0xffffff)==(ref[x]&0xffffff));
                }
            }
        }
        if (!pass) reference=pixels;
        else SDL_DestroySurface(pixels);
        SDL_DestroySurface(store_frame);
        store_frame=NULL;
        if (pass==7) {
            TigArtAnimData d;
            CHECK(!tig_art_anim_data(tree.art_id,&d));
            d.palette1->colors[255] ^= 1;
            CHECK(!tig_art_hd_begin(tree.art_id,0)); /* mismatched unused slot */
            sub_5022D0();
            sub_5022B0(test_outdoor);
            CHECK(!tig_art_hd_begin(tree.art_id,0)); /* stale witness */
            sub_5022D0();
            CHECK(!tig_art_hd_begin(tree.art_id,0)); /* identical but untrusted */
        }
    }
    SDL_DestroySurface(reference);
    tig_window_exit(); tig_mouse_exit(); tig_rect_exit(); tig_video_exit();
    tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    SDL_Quit();
    puts("classic,ambient,cool,original,white,override-fallback,blend-fallback,recovered,classic");
    return 0;
}
