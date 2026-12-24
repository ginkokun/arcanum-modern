
static int sequence_actor_path(tig_art_id_t id, char* path, size_t n)
{
    if (tig_art_type(id) != TIG_ART_TYPE_CRITTER) return family_path(id, path, n);
    SDL_snprintf(path, n, "art\\actor\\part2.art");
    return TIG_OK;
}

/* Native two-palette fixture with actual TIG presentation and RGB readback. */
static unsigned sequence_pixel(SDL_Surface* pixels, int x, int y)
{
    Uint8 r, g, b, a;
    CHECK(SDL_ReadSurfacePixel(pixels, x, y, &r, &g, &b, &a));
    return ((unsigned)r << 16) | ((unsigned)g << 8) | b;
}

static void sequence_pinned_source_changed(HdManifest* pack)
{
    FILE* file = fopen("art/part2.art", "rb");
    CHECK(file && !fseek(file, 0, SEEK_END));
    long original_size = ftell(file);
    CHECK(original_size > 0 && !fclose(file));
    hd_groups_configure(pack, 1, 1000000, (size_t)original_size + 8, 1024);
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    HdGroup* valid = tig_art_hd_begin(actor.art_id, 0);
    CHECK(valid && hd_group_frame(valid, 0, 2));
    hd_group_release(valid);
    tig_art_prepare_actor(1, &actor);
    CHECK(!hd_live_failed());
    file = fopen("art/part2.art", "ab");
    unsigned char trailing[32] = { 0 };
    CHECK(file && fwrite(trailing, 1, sizeof(trailing), file) == sizeof(trailing) && !fclose(file));
    tig_art_flush();
    TigArtAnimData anim;
    CHECK(!tig_art_anim_data(actor.art_id, &anim) && anim.num_frames == 3);
    tig_art_prepare_actor(1, &actor); /* too large to stage but changed under a verified pin */
    CHECK(hd_live_failed());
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
    if (!strcmp(mode, "pinned-oversize")) {
        sequence_pinned_source_changed(&pack);
    } else {
        hd_groups_configure(&pack, 1, 1000000, 1000000, 1024);
        tig_art_id_t id;
        CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &id));
        if (!strcmp(mode, "source-changed") || !strcmp(mode, "source-short")) {
            /* The empty-file case reaches the verified source boundary
             * directly; the ART loader may substitute a Classic placeholder. */
            if (!strcmp(mode, "source-short")) {
                TigFile* stream = tig_file_fopen("art\\part0.art", "rb");
                HdStamp stamp;
                CHECK(stream && hd_file_stamp(stream, stamp));
                tig_file_fclose(stream);
                size_t wait = 0;
                unsigned before = hashes;
                CHECK(!hd_source_prepare("art\\part0.art", stamp, 0, &wait) && !wait && !hd_live_failed() && hashes == before + 1);
                CHECK(!hd_source_prepare("art\\part0.art", stamp, 1, &wait) && !wait && !hd_live_failed() && hashes == before + 1);
                /* Restoring the matching synthetic source does not clear
                 * its refusal until the next configuration/toggle. */
                FILE* original = fopen("art/part1.art", "rb");
                FILE* restored = fopen("art/part0.art", "wb");
                unsigned char data[4096];
                CHECK(original && restored);
                size_t bytes = fread(data, 1, sizeof(data), original);
                CHECK(bytes > 132 && feof(original) && !ferror(original));
                CHECK(fwrite(data, 1, bytes, restored) == bytes && !fclose(restored) && !fclose(original));
                stream = tig_file_fopen("art\\part0.art", "rb");
                CHECK(stream && hd_file_stamp(stream, stamp));
                tig_file_fclose(stream);
                CHECK(!hd_source_prepare("art\\part0.art", stamp, 0, &wait) && !wait && !hd_live_failed() && hashes == before + 1);
                hd_groups_configure(&pack, 1, 1000000, 1000000, 1024);
                HdGroup* recovered = tig_art_hd_begin(id, 0);
                CHECK(recovered && hd_group_frame(recovered, 0, 0) && !hd_live_failed());
                hd_group_release(recovered);
            } else {
                CHECK(!tig_art_hd_begin(id, 0) && !hd_live_failed());
                unsigned before = hashes;
                CHECK(!tig_art_hd_begin(id, 1));
                tig_art_flush(); /* a new ART cache entry must not re-hash */
                CHECK(!tig_art_hd_begin(id, 0) && !hd_live_failed() && hashes == before);
            }
            CHECK(!tig_art_scenery_id_create(1, 0, 0, 0, 0, &id));
            HdGroup* good = tig_art_hd_begin(id, 0);
            CHECK(good && hd_group_frame(good, 0, 0) && !hd_live_failed());
            hd_group_release(good);
        } else {
            HdGroup* good = tig_art_hd_begin(id, 0);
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
    if (!strcmp(mode, "budget") || !strcmp(mode, "source-changed")
        || !strcmp(mode, "source-short") || !strcmp(mode, "pinned-oversize")) return sequence_budget(mode);
    bool saturated = !strcmp(mode, "saturated");
    bool pins = !strcmp(mode, "pins") || saturated;
    bool full = !strcmp(mode, "both") || pins;
    CHECK(full || !strcmp(mode, "missing") || !strcmp(mode, "corrupt"));
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    TigInitInfo init = { .bpp = 32, .width = 1600, .height = 1200, .flags = TIG_INITIALIZE_WINDOWED, .art_file_path_resolver = pins && !saturated ? sequence_actor_path : family_path };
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
    int off = pins && !saturated ? 8 : 6;
    for (int pass = 0; pass <= off + 1; ++pass) {
        bool hd = pass >= 2 && pass != off;
        bool pair = pass == 1 || pass == 3 || pass == 4 || (pins && (pass == 5 || pass == off + 1))
            || (pins && !saturated && (pass == 6 || pass == 7));
        if (pass == 2 || pass == off || pass == off + 1) {
            tig_video_hd_request(hd);
            tig_video_hd_begin();
        }
        bool placeholder = pins && !saturated && pass == 4;
        if (pass == 4) tig_art_flush(); /* repeat the miss after the ART cache entry was evicted */
        if (placeholder) CHECK(!rename("art/actor", "art/actor-hidden"));
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer, NULL, 0x204060));
        if (pair && pass == 4 && !pins) {
            tig_art_prepare_static(&second);
            CHECK(!tig_art_blit(&second)); /* also exercise the opposite draw order */
        }
        tig_art_prepare_static(&b);
        CHECK(!tig_art_blit(&b));
        if (pair && (pass != 4 || pins)) {
            if (pins && hd) {
                int owner = 65;
                second.art_id = tig_art_id_frame_set(second.art_id, pass == 4 ? 1 : pass == 5 ? 2
                                                                                              : 0);
                if (pass == 3) {
                    HdGroup* group = tig_art_hd_begin(second.art_id, 1);
                    CHECK(group && hd_group_frame(group, 0, 2));
                    hd_group_release(group);
                    size_t used = hd_live_bytes();
                    int count = saturated ? 321 : 65;
                    for (int n = 1; n <= count; ++n) {
                        tig_art_prepare_actor(n, &second);
                        CHECK(!hd_live_failed() && hd_live_bytes() == used);
                    }
                    if (saturated) owner = 321; /* beyond the original-only tracking bound */
                } else if (pass == 4 && saturated) {
                    owner = 2; /* a retained HD owner is unaffected by saturation */
                } else if (pass == 5 && saturated) {
                    tig_art_prepare_actor(65, NULL); /* reuse a known token without switching untracked owners */
                } else if (pass == 6 && !saturated) {
                    second.art_id = tig_art_id_palette_set(second.art_id, 0); /* action boundary */
                } else if (pass == 7 && !saturated) {
                    tig_art_prepare_actor(65, NULL);
                    second.art_id = tig_art_id_palette_set(second.art_id, 1); /* reused owner, new action */
                }
                tig_art_prepare_actor(owner, &second);
                tig_art_select_actor(owner);
            } else {
                tig_art_prepare_static(&second);
            }
            CHECK(!tig_art_blit(&second));
            tig_art_select_actor(0);
            if (pins && pass == 3) tig_art_prepare_actor(1, NULL); /* free a real HD slot mid-action */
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
        bool replacement = full && (!pins || pass == off + 1 || (saturated && pass == 4) || (!saturated && (pass == 6 || pass == 7)));
        unsigned second_rgb = pair ? (hd && replacement
                                      ? (pins && !saturated && pass == 6 ? 0x00ffff : 0xffff00)
                                      : 0x226688)
                                   : 0x204060;
        CHECK(sequence_pixel(store_frame, 134, 134) == (placeholder ? 0x662266 : second_rgb));
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
        if (placeholder) {
            CHECK(!rename("art/actor-hidden", "art/actor"));
            tig_art_flush();
        }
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
    printf("PASS: %s: %d software presents, verified and original neighbors intact\n", mode, off + 2);
    return 0;
}
