/* This tiny surface observes real rendered pixels, not just a NULL pin.
 * Classic and each authored palette have deliberately disjoint colors. */
static void resident_share_draw(TigArtBlitInfo* blit, SDL_Surface* surface, int64_t owner, int palette, int x, bool hd)
{
    const unsigned original = 0x581002 + 256 * palette;
    const unsigned replacement = ((palette * 16 + 5) << 16) | 0x7e92;
    TigRect dst = { x, 0, 1, 1 };
    blit->dst_rect = &dst;
    blit->art_id = tig_art_id_frame_set(tig_art_id_palette_set((unsigned)TIG_ART_TYPE_CRITTER << 28, palette), 5);
    TigArtFrameData frame;
    CHECK(!tig_art_frame_data(blit->art_id, &frame) && frame.width == 1 && frame.height == 1);
    tig_art_prepare_actor(owner, blit);
    unsigned before = hashes;
    tig_art_select_actor(owner);
    CHECK(!tig_art_blit(blit) && hashes == before && !hd_art_destination);
    tig_art_select_actor(0);
    const HdTarget* out = hd_target_get(surface);
    CHECK(out && out->valid && !hd_targets_rejected() && !hd_live_failed());
    CHECK((((uint32_t*)surface->pixels)[x] & 0xffffff) == original);
    for (int y = 0; y < 2; ++y) {
        for (int dx = 0; dx < 2; ++dx) {
            CHECK((out->pixels[y * (out->pitch / 4) + x * 2 + dx] & 0xffffff) == (hd ? replacement : original));
        }
    }
}

/* The complete synthetic ART has three non-duplicated native palettes, each
 * exactly 64 MiB charged with its source. Exercise the real cache budget,
 * Original draw route and actor lifetime via the ordinary prepare/blit calls. */
static int resident_share_probe(const char* root)
{
    const size_t share = 64u * 1024 * 1024;
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = resolve };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    tig_color_set_rgba_settings(0xff0000, 0xff00, 0xff, 0xff000000);
    CHECK(tig_file_repository_add("."));
    HdManifest pack;
    CHECK(hd_manifests_load(&pack, &root, 1) == 1);
    hd_groups_configure(&pack, 1, 2 * share, share, 4096);
    CHECK(hd_actor_enabled());
    hd_targets_configure(16384, 4096);
    TigRect pixel = { 0, 0, 1, 1 };
    TigArtBlitInfo blit = { .src_rect = &pixel, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo) { .width = 5, .height = 1 }, &blit.dst_video_buffer));
    SDL_Surface* surface = hd_art_surface(blit.dst_video_buffer);
    CHECK(!tig_video_buffer_fill(blit.dst_video_buffer, NULL, 0x204060));
    resident_share_draw(&blit, surface, 1, 0, 0, true);
    CHECK(hd_live_bytes() == share);
    resident_share_draw(&blit, surface, 2, 2, 1, true);
    CHECK(hd_live_bytes() > share && hd_live_bytes() <= 2 * share);
    size_t held = hd_live_bytes();
    resident_share_draw(&blit, surface, 3, 3, 2, false);
    CHECK(hd_live_bytes() == held);
    tig_art_prepare_actor(2, NULL); /* make its complete group evictable */
    resident_share_draw(&blit, surface, 3, 3, 3, false); /* same original-only action remains stable */
    CHECK(hd_live_bytes() == held);
    tig_art_prepare_actor(3, NULL);
    resident_share_draw(&blit, surface, 4, 3, 4, true); /* fresh action retries after pressure */
    CHECK(hd_live_bytes() == held);
    const HdTarget* out = hd_target_get(surface);
    CHECK(out->valid && (out->pixels[0] & 0xffffff) == 0x057e92
        && (out->pixels[2] & 0xffffff) == 0x257e92
        && (out->pixels[4] & 0xffffff) == 0x581302
        && (out->pixels[6] & 0xffffff) == 0x581302
        && (out->pixels[8] & 0xffffff) == 0x357e92);
    tig_art_prepare_actor(1, NULL);
    tig_art_prepare_actor(4, NULL);
    hd_targets_configure(0, 0);
    hd_groups_configure(NULL, 0, 0, 0, 0);
    hd_manifest_close(&pack);
    CHECK(!hd_live_bytes());
    tig_video_buffer_destroy(blit.dst_video_buffer);
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    printf("resident-share: exact %zu, held %zu, Original pixels on pressure, stable action then HD reload\n", share, held);
    return 0;
}
