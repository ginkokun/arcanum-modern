/* Large generated payloads exercise the actual live 128 MiB cache. */
static tig_art_id_t budget_art_id(unsigned number)
{
    tig_art_id_t id;
    CHECK(!tig_art_scenery_id_create(number, 0, 0, 0, 0, &id));
    return id;
}

static unsigned budget_sample(unsigned number)
{
    return ((32 + number) << 16) | 0x7e92;
}

static HdGroup* budget_group(unsigned number)
{
    HdGroup* group = tig_art_hd_begin(budget_art_id(number), 0);
    const HdImage* image = hd_group_frame(group, 0, 0);
    CHECK(image && image->w == 2048 && image->h == 2048);
    CHECK(((unsigned)image->rgba[0] << 16 | (unsigned)image->rgba[1] << 8 | image->rgba[2]) == budget_sample(number));
    return group;
}

static int sequence_live_budget(void)
{
    const size_t limit = 128u * 1024 * 1024;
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
    tig_video_hd_request(true);
    tig_video_hd_begin();
    TigRect src = { 0, 0, 32, 24 }, tile_dst = { 384, 288, 32, 24 }, neighbor_dst = { 256, 192, 32, 24 },
            actor_dst = { 64, 64, 32, 24 }, original_dst = { 128, 96, 32, 24 };
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28, .src_rect = &src, .dst_rect = &actor_dst, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    CHECK(!tig_window_vbid_get(window, &actor.dst_video_buffer));
    for (int owner = 1; owner <= 65; ++owner)
        tig_art_prepare_actor(owner, &actor);
    CHECK(!hd_live_failed());
    HdGroup* held = budget_group(0); /* a separate live caller reference also rules out eviction */
    for (unsigned i = 1; i < 7; ++i)
        hd_group_release(budget_group(i));
    CHECK(hd_live_bytes() < limit);
    hd_group_release(budget_group(1)); /* group 3 is now the oldest eligible eviction */
    hd_group_release(budget_group(7));
    unsigned warm = hashes;
    hd_group_release(budget_group(1));
    hd_group_release(budget_group(2));
    CHECK(hashes == warm); /* recently-used and actor-pinned assets did not reload */
    CHECK(hd_group_frame(held, 0, 0));
    hd_group_release(budget_group(3));
    CHECK(hashes == warm + 1); /* eviction dropped the group, not its verified ART identity */
    tig_art_prepare_actor(1, NULL); /* an original-only action must not take the new slot */
    TigArtBlitInfo tile = actor, neighbor = actor, original = actor;
    tile.dst_rect = &tile_dst;
    neighbor.dst_rect = &neighbor_dst;
    original.dst_rect = &original_dst;
    size_t max_seen = hd_live_bytes();
    for (unsigned i = 0; i < 10; ++i) {
        tile.art_id = budget_art_id(i);
        unsigned adjacent = (i + 1) % 10;
        neighbor.art_id = budget_art_id(adjacent);
        CHECK(!tig_video_buffer_fill(actor.dst_video_buffer, NULL, 0x204060));
        tig_art_prepare_static(&tile);
        tig_art_prepare_static(&neighbor);
        tig_art_prepare_actor(2, &actor);
        tig_art_prepare_actor(65, &original);
        CHECK(!tig_art_blit(&tile) && !tig_art_blit(&neighbor));
        tig_art_select_actor(2);
        CHECK(!tig_art_blit(&actor));
        tig_art_select_actor(65);
        CHECK(!tig_art_blit(&original));
        tig_art_select_actor(0);
        CHECK(!hd_live_failed() && hd_live_bytes() <= limit);
        max_seen = SDL_max(max_seen, hd_live_bytes());
        tig_video_hd_redrawn();
        tig_window_invalidate_rect(NULL);
        CHECK(!tig_window_display());
        HdPublication frame = tig_video_publication();
        CHECK(frame.serial == i + 1 && frame.reason == HD_READY && frame.hd);
        CHECK(store_frame && store_frame->w == 1600 && store_frame->h == 1200);
        CHECK(sequence_pixel(store_frame, 774, 582) == budget_sample(i));
        CHECK(sequence_pixel(store_frame, 518, 390) == budget_sample(adjacent));
        CHECK(sequence_pixel(store_frame, 134, 134) == budget_sample(2));
        CHECK(sequence_pixel(store_frame, 262, 198) == 0x884422);
        SDL_DestroySurface(store_frame);
        store_frame = NULL;
    }
    CHECK(hd_group_frame(held, 0, 0));
    hd_group_release(held);

    FILE* changed = fopen("art/part2.art", "ab");
    CHECK(changed && fputc(0, changed) == 0 && !fclose(changed));
    tig_art_flush();
    tig_art_prepare_actor(2, &actor);
    CHECK(hd_live_failed());
    tig_video_hd_redrawn();
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display());
    HdPublication frame = tig_video_publication();
    CHECK(frame.serial == 11 && frame.reason == HD_PACK && !frame.hd);
    SDL_DestroySurface(store_frame);
    store_frame = NULL;
    tig_window_exit();
    tig_mouse_exit();
    tig_rect_exit();
    tig_video_exit();
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    CHECK(!hd_live_bytes());
    SDL_Quit();
    printf("PASS: live 128 MiB: 10 HD software presents, LRU and stable original-only action, changed pin falls back; %zu tested resident bytes\n", max_seen);
    return 0;
}
