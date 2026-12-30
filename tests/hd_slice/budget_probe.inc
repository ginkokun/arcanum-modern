/* Large generated payloads exercise the live cache with a 128 MiB limit. */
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
    CHECK(hashes == warm + 2); /* PNG validation and load, not a second source hash */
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

static int sequence_budget_mixed(const char* mode)
{
    bool full = !strcmp(mode, "budget-queued");
    bool changed = !strcmp(mode, "budget-disappeared");
    CHECK(full || changed || !strcmp(mode, "budget-corrupt") || !strcmp(mode, "budget-too-few-victims"));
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

    HdGroup* held[6] = { 0 };
    for (unsigned i = 0; i < (full ? 6u : 5u); ++i)
        held[i] = budget_group(i + 1);
    if (!full) hd_group_release(budget_group(6)); /* sole cold victim once the visible group is leased */
    hd_group_release(budget_group(0));
    TigRect src = { 0, 0, 32, 24 }, left = { 64, 64, 32, 24 }, right = { 128, 96, 32, 24 };
    TigArtBlitInfo good = { .art_id = budget_art_id(0), .src_rect = &src, .dst_rect = &left, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    CHECK(!tig_window_vbid_get(window, &good.dst_video_buffer));
    TigArtBlitInfo incoming = good;
    incoming.art_id = budget_art_id(7);
    incoming.dst_rect = &right;
    CHECK(!tig_video_buffer_fill(good.dst_video_buffer, NULL, 0x204060));

    tig_art_hd_static_begin();
    tig_art_prepare_static(&good);
    if (changed) {
        remove_png_on_hash = SDL_getenv("ARC_HD_REMOVE_SELECTED_PNG");
        CHECK(remove_png_on_hash);
    }
    tig_art_prepare_static(&incoming);
    CHECK(!remove_png_on_hash && !hd_live_failed() && hd_live_bytes() <= limit);
    CHECK(!tig_art_blit(&good) && !tig_art_blit(&incoming));
    tig_art_hd_static_end();
    tig_video_hd_redrawn();
    tig_window_invalidate_rect(NULL);
    CHECK(!tig_window_display());
    HdPublication frame = tig_video_publication();
    CHECK(frame.reason == HD_READY && frame.hd);
    CHECK(store_frame && sequence_pixel(store_frame, 134, 134) == budget_sample(0));
    CHECK(sequence_pixel(store_frame, 262, 198) == 0x884422);
    SDL_DestroySurface(store_frame);
    store_frame = NULL;
    if (!full && !changed) {
        unsigned warm = hashes;
        hd_group_release(budget_group(6));
        CHECK(hashes == warm); /* deterministic corrupt input did not retire the cold group */
    }
    for (unsigned i = 0; i < SDL_arraysize(held); ++i) {
        if (held[i]) CHECK(hd_group_frame(held[i], 0, 0));
        hd_group_release(held[i]);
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
    CHECK(!hd_live_bytes());
    SDL_Quit();
    printf("PASS: %s: healthy queued pixels stay HD, adjacent unavailable art stays original\n", mode);
    return 0;
}

static int sequence_budget_retry(void)
{
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && hd_live_pack(true, 4096));

    HdGroup* held[7];
    for (unsigned i = 0; i < SDL_arraysize(held); ++i)
        held[i] = budget_group(i < 2 ? i : i + 1);
    TigFile* file = tig_file_fopen("art\\part2.art", "rb");
    HdStamp stamp;
    CHECK(file && hd_file_stamp(file, stamp));
    tig_file_fclose(file);
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    tig_art_prepare_actor(1, &actor);
    tig_art_select_actor(1);
    CHECK(!hd_action_frame("art\\part2.art", stamp, 0, 0, 0) && !hd_live_failed());
    for (unsigned i = 0; i < SDL_arraysize(held); ++i)
        CHECK(hd_group_frame(held[i], 0, 0));
    hd_group_release(held[6]);
    held[6] = NULL;

    tig_art_prepare_actor(1, &actor);
    tig_art_select_actor(1);
    CHECK(!hd_action_frame("art\\part2.art", stamp, 0, 0, 0) && !hd_live_failed());
    tig_art_prepare_actor(2, &actor);
    tig_art_select_actor(2);
    const HdImage* image = hd_action_frame("art\\part2.art", stamp, 0, 0, 0);
    CHECK(image && image->rgba[0] == 34 && !hd_live_failed());
    tig_art_select_actor(0);
    for (unsigned i = 0; i < SDL_arraysize(held); ++i)
        hd_group_release(held[i]);
    hd_live_pack(false, 0);
    CHECK(!hd_live_bytes());
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    puts("PASS: temporary pressure does not switch the same action, but a new actor can admit");
    return 0;
}

static int sequence_budget_metadata(const char* mode)
{
    bool valid = !strcmp(mode, "budget-metadata-valid");
    bool changed = !strcmp(mode, "budget-metadata-art-changed");
    bool static_retry = !strcmp(mode, "budget-metadata-static-retry");
    CHECK(valid || changed || static_retry || !strcmp(mode, "budget-metadata-corrupt"));
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && hd_live_pack(true, 4096));
    hd_group_release(budget_group(0));
    const size_t one = hd_live_bytes();
    CHECK(one > 16u * 1024 * 1024);
    hd_live_pack(false, 0);

    HdManifest pack;
    CHECK(hd_manifest_active(&pack, SDL_getenv("ARC_HD_STORE")));
    hd_groups_configure(&pack, 1, one + 1, 64u * 1024 * 1024, 4096);
    hd_group_release(budget_group(0)); /* intentionally leave only one byte for new source metadata */
    CHECK(hd_live_bytes() == one);
    if (changed) remove_png_on_hash = "art/part7.art"; /* remove verified ART during PNG validation */
    HdGroup* group;
    if (static_retry) {
        HdGroup* held = budget_group(0);
        unsigned before = hashes;
        CHECK(!tig_art_hd_begin(budget_art_id(7), 0));
        CHECK(hashes == before + 1);
        for (int i = 0; i < 3; ++i) {
            hd_group_release(budget_group(0)); /* transient borrow/release cannot free the held group */
            CHECK(!tig_art_hd_begin(budget_art_id(7), 0));
            CHECK(hashes == before + 1 && hd_live_bytes() == one);
        }
        hd_group_release(held);
        group = tig_art_hd_begin(budget_art_id(7), 0);
        CHECK(group && hashes > before + 1);
    } else {
        group = tig_art_hd_begin(budget_art_id(7), 0);
    }
    CHECK(!remove_png_on_hash && hd_live_failed() == changed && hd_live_bytes() <= one + 1);
    if (changed) {
        CHECK(!group && hd_live_bytes() == one); /* post-validation ART change is globally fatal and cannot reclaim */
    } else if (valid || static_retry) {
        const HdImage* image = hd_group_frame(group, 0, 0);
        CHECK(image && image->w == 2048 && image->h == 2046 && image->rgba[0] == 39);
    } else {
        CHECK(!group && hd_live_bytes() == one);
        unsigned warm = hashes;
        hd_group_release(budget_group(0));
        CHECK(hashes == warm); /* even source metadata did not evict before a good PNG existed */
    }
    hd_group_release(group);
    hd_groups_configure(NULL, 0, 0, 0, 0);
    hd_manifest_close(&pack);
    CHECK(!hd_live_bytes());
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    printf("PASS: %s: source metadata only displaces after the selected sequence verifies\n", mode);
    return 0;
}

static int sequence_budget_actor_metadata(void)
{
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && hd_live_pack(true, 4096));
    hd_group_release(budget_group(0));
    const size_t one = hd_live_bytes();
    hd_live_pack(false, 0);

    HdManifest pack;
    CHECK(hd_manifest_active(&pack, SDL_getenv("ARC_HD_STORE")));
    hd_groups_configure(&pack, 1, one + 1, 64u * 1024 * 1024, 4096);
    HdGroup* held = budget_group(0); /* no room to admit the actor's metadata or reclaim this group */
    CHECK(hd_live_bytes() == one);
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    const unsigned before = hashes;
    tig_art_prepare_actor(1, &actor);
    const unsigned first = hashes;
    CHECK(first == before + 1 && !hd_live_failed() && hd_live_bytes() == one);
    for (unsigned i = 0; i < 3; ++i) {
        actor.art_id = tig_art_id_rotation_set(actor.art_id, i);
        tig_art_prepare_actor(1, &actor);
        CHECK(!hd_live_failed() && hd_live_bytes() == one);
    }
    printf("metadata-auth first=%u repeated=%u\n", first - before, hashes - first);
    CHECK(hashes == first); /* an original-only action must not read/hash the whole ART again */
    hd_group_release(held);

    tig_art_prepare_actor(1, &actor);
    CHECK(hashes == first && !hd_live_failed() && hd_live_bytes() == one); /* not an action boundary */
    tig_art_prepare_actor(2, &actor);
    TigFile* source = tig_file_fopen("art\\part2.art", "rb");
    HdStamp stamp;
    CHECK(source && hd_file_stamp(source, stamp));
    tig_file_fclose(source);
    tig_art_select_actor(1);
    CHECK(!hd_action_frame("art\\part2.art", stamp, 0, 0, 0) && !hd_live_failed());
    tig_art_select_actor(2);
    const HdImage* loaded = hd_action_frame("art\\part2.art", stamp, 0, 0, 0);
    CHECK(loaded && loaded->w == 2048 && loaded->h == 2046 && !hd_live_failed());
    tig_art_select_actor(0);

    FILE* changed = fopen("art/part2.art", "ab");
    CHECK(changed && fputc(0, changed) == 0 && !fclose(changed));
    tig_art_prepare_actor(1, &actor);
    CHECK(hd_live_failed()); /* detect the changed live winner even before native ART eviction */
    hd_groups_configure(NULL, 0, 0, 0, 0);
    hd_manifest_close(&pack);
    CHECK(!hd_live_bytes());
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    puts("PASS: original-only metadata phase does not retry, new owner can admit, verified source change fails closed");
    return 0;
}

static int budget_saturation_path(tig_art_id_t id, char* path, size_t n)
{
    if (tig_art_type(id) != TIG_ART_TYPE_MONSTER) return family_path(id, path, n);
    SDL_strlcpy(path, "art\\part7.art", n);
    return TIG_OK;
}

static int sequence_budget_actor_saturated(const char* mode)
{
    bool changed_case = !strcmp(mode, "budget-metadata-saturated-pin-change");
    CHECK(changed_case || !strcmp(mode, "budget-metadata-saturated"));
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = budget_saturation_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add(".") && hd_live_pack(true, 4096));
    hd_group_release(budget_group(2));
    const size_t one = hd_live_bytes();
    hd_live_pack(false, 0);

    HdManifest pack;
    CHECK(hd_manifest_active(&pack, SDL_getenv("ARC_HD_STORE")));
    hd_groups_configure(&pack, 1, one + 1, 64u * 1024 * 1024, 4096);
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    /* Owners 1..64 pin one group; 65..320 fill the fallback memo; 321 overflows it. */
    for (int owner = 1; owner <= 321; ++owner)
        tig_art_prepare_actor(owner, &actor);
    CHECK(!hd_live_failed() && hd_live_bytes() == one);
    const unsigned warm = hashes;
    tig_art_prepare_actor(2, &actor);
    TigFile* source = tig_file_fopen("art\\part2.art", "rb");
    HdStamp stamp;
    CHECK(source && hd_file_stamp(source, stamp));
    tig_file_fclose(source);
    tig_art_select_actor(2);
    const HdImage* loaded = hd_action_frame("art\\part2.art", stamp, 0, 0, 0);
    CHECK(loaded && loaded->rgba[0] == 34 && hashes == warm && !hd_live_failed());
    tig_art_select_actor(0);

    if (changed_case) {
        FILE* changed = fopen("art/part2.art", "ab");
        CHECK(changed && fputc(0, changed) == 0 && !fclose(changed));
        tig_art_prepare_actor(400, &actor);
        CHECK(hd_live_failed() && hashes == warm && hd_live_bytes() == one);
    } else {
        TigArtBlitInfo cold = { .art_id = (unsigned)TIG_ART_TYPE_MONSTER << 28, .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
        for (int i = 0; i < 3; ++i)
            tig_art_prepare_actor(400, &cold);
        const unsigned pinned = hashes;
        CHECK(!hd_live_failed() && hd_live_bytes() == one);
        for (int owner = 1; owner <= 64; ++owner)
            tig_art_prepare_actor(owner, NULL);
        tig_art_prepare_actor(400, &cold);
        tig_art_prepare_actor(401, &cold); /* fresh owner remains untracked until a live reset */
        const unsigned released = hashes;
        printf("saturation-auth active=%u released=%u resident_before=%zu resident_after=%zu\n",
            pinned - warm, released - pinned, one, hd_live_bytes());
        CHECK(pinned == warm && released == pinned && hd_live_bytes() == one);

        /* The existing reset policy still permits this authentic cold source. */
        hd_groups_configure(&pack, 1, one + 1, 64u * 1024 * 1024, 4096);
        tig_art_prepare_actor(400, &cold);
        source = tig_file_fopen("art\\part7.art", "rb");
        CHECK(source && hd_file_stamp(source, stamp));
        tig_file_fclose(source);
        tig_art_select_actor(400);
        loaded = hd_action_frame("art\\part7.art", stamp, 0, 0, 0);
        CHECK(loaded && loaded->h == 2046 && loaded->rgba[0] == 39 && !hd_live_failed());
        tig_art_select_actor(0);
    }
    hd_groups_configure(NULL, 0, 0, 0, 0);
    hd_manifest_close(&pack);
    CHECK(!hd_live_bytes());
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    printf("PASS: %s: saturated actors avoid cold admission and preserve verified pin identity\n", mode);
    return 0;
}

static int budget_walk_path(tig_art_id_t id, char* path, size_t n)
{
    if (tig_art_type(id) != TIG_ART_TYPE_CRITTER)
        return family_path(id, path, n);
    SDL_strlcpy(
        path, tig_art_id_anim_get(id) == 1 ? "art\\part7.art" : "art\\part2.art",
        n);
    return TIG_OK;
}

static const HdImage* budget_walk_frame(int owner, const char* path)
{
    HdStamp stamp;
    TigFile* source = tig_file_fopen(path, "rb");
    CHECK(source && hd_file_stamp(source, stamp));
    tig_file_fclose(source);
    tig_art_select_actor(owner);
    const HdImage* frame = hd_action_frame(path, stamp, 0, 0, 0);
    tig_art_select_actor(0);
    return frame;
}

/* Route observability is not a clearance for HD actor action transitions.
 * Keep another owner's stand pinned while switching under both table limits
 * and resident pressure; reload the Classic ART before the actual walk blit. */
static int sequence_budget_stand_walk(bool full)
{
    const size_t limit = 128u * 1024 * 1024;
    CHECK(SDL_Init(SDL_INIT_VIDEO) && !strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    TigInitInfo init = { .bpp = 32,
        .width = 1600,
        .height = 1200,
        .flags = TIG_INITIALIZE_WINDOWED,
        .art_file_path_resolver = budget_walk_path };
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
    tig_video_hd_request(true);
    tig_video_hd_begin();

    TigRect src = { 0, 0, 32, 24 }, dst = { 64, 64, 32, 24 };
    TigArtBlitInfo actor = { .art_id = (unsigned)TIG_ART_TYPE_CRITTER << 28,
        .src_rect = &src,
        .dst_rect = &dst,
        .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
    CHECK(!tig_window_vbid_get(window, &actor.dst_video_buffer));
    const tig_art_id_t stand = actor.art_id, walk = tig_art_id_anim_set(stand, 1);
    const char* stand_path = "art\\part2.art";
    const char* walk_path = "art\\part7.art";
    CHECK(stand != walk);
    const int owners = full ? 321 : 64;
    for (int owner = 1; owner <= owners; ++owner)
        tig_art_prepare_actor(owner, &actor);
    const HdImage* frame = budget_walk_frame(2, stand_path);
    CHECK(frame && frame->rgba[0] == 34 && !budget_walk_frame(321, stand_path));

    TigArtBlitInfo scenery = actor;
    scenery.art_id = budget_art_id(0);
    tig_art_hd_static_begin();
    tig_art_prepare_static(&scenery);
    for (unsigned i = 1; i < 7; ++i)
        hd_group_release(budget_group(i));
    CHECK(hd_live_bytes() > 112u * 1024 * 1024 && hd_live_bytes() < limit);

    actor.art_id = walk;
    if (full) {
        tig_art_prepare_actor(321, &actor);
        CHECK(!budget_walk_frame(321, walk_path));
    }
    tig_art_prepare_actor(1, &actor);
    tig_art_flush();
    TigArtAnimData reloaded;
    CHECK(!tig_art_anim_data(walk, &reloaded));
    frame = budget_walk_frame(1, walk_path);
    CHECK(full ? frame == NULL : frame && frame->rgba[0] == 39);
    frame = budget_walk_frame(2, stand_path);
    CHECK(frame && frame->rgba[0] == 34);
    CHECK(!tig_art_blit(&scenery));
    tig_art_select_actor(1);
    CHECK(!tig_art_blit(&actor));
    tig_art_select_actor(0);
    actor.art_id = stand;
    tig_art_prepare_actor(1, &actor);
    frame = budget_walk_frame(1, stand_path);
    CHECK(full ? frame == NULL : frame && frame->rgba[0] == 34);
    CHECK(!hd_live_failed() && hd_live_bytes() <= limit);
    frame = budget_walk_frame(2, stand_path);
    CHECK(frame && frame->rgba[0] == 34);
    tig_art_hd_static_end();
    for (int owner = 1; owner <= owners; ++owner)
        tig_art_prepare_actor(owner, NULL);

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
    puts("PASS: native stand/walk/stand under resident pressure, open batch, "
         "full tables and ART reload");
    return 0;
}
