/* Verify pixels sampled from the native group, rather than a manifest declaration. */
static unsigned prepared_animation_pixels(HdGroup* group, int p)
{
    unsigned sampled = 0;
    for (int d = 0; d < 8; ++d) {
        for (int f = 0; f < 2; ++f) {
            const HdImage* image = hd_group_frame(group, d, f);
            CHECK(image && image->w == 2 * (3 + d % 2) && image->h == 2 * (2 + f));
            for (int y = 0; y < image->h; ++y) {
                for (int x = 0; x < image->w; ++x) {
                    const unsigned char* rgba = image->rgba + 4 * (y * image->w + x);
                    CHECK(rgba[0] == 1 + 16 * p + 2 * d + f && rgba[1] == x + 1
                        && rgba[2] == y + 3 && rgba[3] == (x + y == 0 ? 0 : 128 + x + y));
                }
            }
            ++sampled;
        }
    }
    return sampled;
}

/* Only the disposable authored source and private store made by prepared.py. */
static int prepared_probe(void)
{
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = resolve };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && hd_live_pack(true, 1024) && hd_actor_enabled());
    for (int p = 0; p <= 2; p += 2) {
        tig_art_id_t id = tig_art_id_palette_set((unsigned)TIG_ART_TYPE_CRITTER << 28, p);
        TigArtAnimData anim;
        CHECK(!tig_art_anim_data(id, &anim) && anim.num_frames == 2 && anim.fps == 13 && anim.action_frame == 2);
        HdGroup* group = tig_art_hd_begin(id, p);
        CHECK(group);
        CHECK(prepared_animation_pixels(group, p) == 16);
        hd_group_release(group);
    }
    CHECK(!hd_live_failed());
    hd_live_pack(false, 0);
    CHECK(!hd_live_bytes());
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    puts("prepared: native 32/32 RGBA frames");
    return 0;
}
