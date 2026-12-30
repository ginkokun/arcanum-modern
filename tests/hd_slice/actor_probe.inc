static int actor_path(tig_art_id_t id, char *path, size_t n)
{
    SDL_snprintf(path,n,"art\\actor%d.art",tig_art_id_anim_get(id));
    return TIG_OK;
}

static int actor(const char *mode)
{
    TigInitInfo init = {.bpp=32,.art_file_path_resolver=actor_path};
    tig_memory_init(&init); tig_color_init(&init); tig_palette_init(&init); tig_art_init(&init);
    tig_color_set_rgba_settings(0xff0000,0xff00,0xff,0xff000000);
    CHECK(tig_file_repository_add("."));
    HdManifest pack;
    CHECK(hd_manifests_load(&pack,(const char*[]){"first"},1));
    hd_groups_configure(&pack,strcmp(mode,"classic")!=0,1000000,1000000,1024);
    if (hd_groups_enabled()) hd_targets_configure(16384,1024);
    bool lit = !strcmp(mode, "lit"); /* ARC_HD_AMBIENT */
    bool detail = lit || !strcmp(mode, "both") || !strcmp(mode, "actor");
    TigRect src, dst;
    TigArtBlitInfo b = {.src_rect=&src,.dst_rect=&dst};
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=10,.height=4},&b.dst_video_buffer));
    SDL_Surface *s = hd_art_surface(b.dst_video_buffer);
    int types[] = {TIG_ART_TYPE_CRITTER,TIG_ART_TYPE_MONSTER,TIG_ART_TYPE_UNIQUE_NPC};
    for (int mirror=1; mirror>=0; --mirror) for (int k=0; k<3; ++k)
    for (int action=0; action<2; ++action) for (int p=0; p<3; ++p) {
        tig_art_mirroring_set(mirror);
        int palette = p==1;
        tig_art_id_t id = tig_art_id_palette_set(tig_art_id_anim_set((unsigned)types[k]<<28,action),p);
        TigArtAnimData anim;
        CHECK(!tig_art_anim_data(id,&anim) && anim.num_frames==3 && anim.fps==13 && anim.action_frame==2);
        for (int step=0; step<24; ++step) {
            int f=step%3, angle=step%8;
            bool reversed=mirror && angle>0 && angle<4, extra=step>=12;
            int d = action ? 0 : reversed ? 8-angle : angle;
            b.art_id = tig_art_id_rotation_set(id,angle);
            CHECK(tig_art_id_frame_get(b.art_id)==f);
            b.flags = TIG_ART_BLT_SCRATCH_VALID | (extra ? TIG_ART_BLT_FLIP_X : 0)
                | (step%2 ? TIG_ART_BLT_PALETTE_ORIGINAL : 0);
            TigArtFrameData a;
            CHECK(!tig_art_frame_data(b.art_id,&a) && a.hot_x==(reversed?3:-1)
                  && a.offset_x==(reversed?2:-2) && a.hot_y==3 && a.offset_y==1);
            int crop = step%5==1, left = 4-a.hot_x;
            src = (TigRect){crop,0,3-crop,4}; dst = (TigRect){left+crop,3-a.hot_y,3-crop,4};
            CHECK(!tig_video_buffer_fill(b.dst_video_buffer,NULL,0x203040));
            tig_art_prepare_actor(27,&b);
            if (detail && !k && mirror && !action && !p && step==1) {
                /* Evict before dispatch, then turn and loop without the pack on disk. */
                CHECK(!rename("first/images/0-0-7-1.png","held"));
                tig_art_flush();
            }
            if (detail && step==2) {
                TigArtBlitInfo other = b;
                other.art_id = tig_art_id_anim_set(id,!action);
                tig_art_prepare_actor(28,&other); /* different actor, prepared last */
            }
            unsigned before = hashes;
            tig_art_select_actor(27);
            CHECK(!tig_art_blit(&b) && hashes==before && !hd_art_destination);
            tig_art_select_actor(0);
            const HdTarget *out = hd_target_get(s);
            CHECK((out!=NULL)==detail);
            if (!strcmp(mode,"incomplete")) {
                CHECK(!hd_live_failed());
                goto done;
            }
            CHECK(!hd_targets_rejected() && !hd_live_failed() && (!detail || out->valid));
            for (int i=0; i<3; ++i)
                CHECK((sub_502FD0(b.art_id,reversed?2-i:i,0)==TIG_OK)==(i==2));
            const int mask[] = {0,1,2, 2,3,0, 0,3,0, 2,3,2};
            for (int y=0; y<8; ++y) for (int x=0; x<20; ++x) {
                int u=x-2*left, v=(reversed!=extra)?5-u:u;
                int index = u<2*crop || u>=6 ? 0 : mask[(y/2)*3+v/2];
                unsigned base = index ? 0x581000 + palette*256 + index : 0x203040;
                unsigned red = 1+action*80+palette*32+d*3+f;
                unsigned want = index ? (red<<16) | ((v+1)<<8) | (y+1) : base;
                CHECK((((uint32_t*)s->pixels)[y/2*(s->pitch/4)+x/2]&0xffffff)==base);
                if (detail) CHECK((out->pixels[y*(out->pitch/4)+x]&0xffffff)==want);
            }
            if (detail && !k && mirror && !action && !p && step==23)
                CHECK(!rename("held","first/images/0-0-7-1.png"));
            id = tig_art_id_frame_inc(id);
        }
    }
    /* In plain light, into a lamp's light, a new action there, one palette entry
     * that no tint gives, and another actor that was never in plain light. */
    if (lit)
        for (int step = 0; step < 5; ++step) {
            tig_art_flush();
            src = (TigRect) { 0, 0, 3, 4 };
            dst = (TigRect) { 5, 0, 3, 4 };
            CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x203040));
            int action = step >= 2 && step < 4;
            b.art_id = tig_art_id_anim_set((unsigned)TIG_ART_TYPE_CRITTER << 28, action);
            TigArtAnimData anim;
            CHECK(!tig_art_anim_data(b.art_id, &anim));
            TigPalette lamp;
            for (int i = 0; i < 256; ++i)
                lamp.colors[i] = tig_color_mul(anim.palette2->colors[i],
                    step ? 0xc0a080 : 0xffffff);
            if (step == 3)
                lamp.colors[1] ^= 4;
            b.palette = &lamp;
            b.flags = TIG_ART_BLT_SCRATCH_VALID | (step ? TIG_ART_BLT_PALETTE_OVERRIDE : 0);
            int64_t owner = step == 4 ? 30 : 27;
            tig_art_prepare_actor(owner, &b);
            tig_art_select_actor(owner);
            CHECK(!tig_art_blit(&b) && !hd_live_failed() && !hd_targets_rejected());
            tig_art_select_actor(0);
            const HdTarget* out = hd_target_get(s);
            CHECK(out && out->valid);
            const int mask[] = { 0, 1, 2, 2, 3, 0, 0, 3, 0, 2, 3, 2 };
            for (int y = 0; y < 8; ++y)
                for (int x = 0; x < 6; ++x) {
                    int index = mask[y / 2 * 3 + x / 2];
                    unsigned hd = (unsigned)(1 + action * 80) << 16 | (unsigned)(x + 1) << 8 | (unsigned)(y + 1);
                    unsigned want = !index ? 0x203040
                        : step == 3
                        ? lamp.colors[index]
                        : tig_color_mul(hd, step ? 0xc0a080 : 0xffffff);
                    unsigned got = out->pixels[y * (out->pitch / 4) + 10 + x];
                    /* This dark palette fits several tints; the brightest is up to one
                     * level off. */
                    int slack = index && step && step != 3;
                    for (int shift = 0; shift < 24; shift += 8)
                        CHECK(abs((int)(got >> shift & 255) - (int)(want >> shift & 255)) <= slack);
                }
        }
    if (detail) {
        tig_art_flush();
        src = (TigRect){0,0,1,1}; dst = (TigRect){6,3,1,1};
        b.art_id = (unsigned)TIG_ART_TYPE_ROOF<<28;
        b.flags = TIG_ART_BLT_PALETTE_ORIGINAL;
        src.x=2;
        CHECK(!tig_art_blit(&b) && !hd_targets_rejected());
        const HdTarget *out = hd_target_get(s);
        CHECK(out->valid && (out->pixels[6*(out->pitch/4)+12]&0xffffff)==0x581002);
        tig_art_flush();
        b.art_id = (unsigned)TIG_ART_TYPE_CRITTER<<28;
        b.flags = TIG_ART_BLT_PALETTE_OVERRIDE;
        b.palette = &(TigPalette){.colors={[2]=0x123456}};
        tig_art_prepare_actor(27,&b);
        /* Not a tint: the original sprite in its override colours, in the HD frame. */
        CHECK(!tig_art_blit(&b) && !hd_targets_rejected());
        out = hd_target_get(s);
        CHECK(out->valid && (out->pixels[6 * (out->pitch / 4) + 12] & 0xffffff) == 0x123456);
        b.flags = TIG_ART_BLT_PALETTE_ORIGINAL;
        tig_art_prepare_actor(27,&b);
        tig_art_flush();
        FILE *changed = fopen("art/actor0.art","ab");
        CHECK(changed && fputc(0,changed)!=EOF && !fclose(changed));
        tig_art_select_actor(27);
        CHECK(!tig_art_blit(&b) && hd_live_failed()); /* changed after preflight */
        tig_art_select_actor(0);
    }
done:
    hd_targets_configure(0,0); hd_groups_configure(NULL,0,0,0,0); hd_manifest_close(&pack);
    CHECK(!hd_live_bytes());
    tig_video_buffer_destroy(b.dst_video_buffer);
    tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    return 0;
}
