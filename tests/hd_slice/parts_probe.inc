/* Draws from a set through the real ART path, one command per line of input.
 * Every answer ends with the failure flag, open parts, leases and the hashes
 * the command computed: sources, manifests and images. */
#include <sys/resource.h>
static HdStore parts_store;

static void parts_answer(const char* what, unsigned before)
{
    unsigned open = 0;
    for (size_t i = 0; i < HD_PARTS_OPEN; ++i)
        open += parts_store.open[i].table != NULL;
    printf("%s failed %d open %u leases %u hashes %u\n", what, hd_live_failed(), open, hd_store_leases(&parts_store), hashes - before);
    fflush(stdout);
}

/* The number of frames and a sum over every pixel, size and position. */
static void parts_group(char out[64], const HdGroup* group)
{
    uint64_t sum = UINT64_C(14695981039346656037);
    int frames = 0;
    for (int d = 0; d < 8; ++d) {
        const HdImage* image;
        for (int f = 0; (image = hd_group_frame(group, d, f)); ++f, ++frames) {
            int size[4] = { d, f, image->w, image->h };
            const unsigned char* bytes = (const unsigned char*)size;
            for (size_t i = 0; i < sizeof(size); ++i)
                sum = (sum ^ bytes[i]) * UINT64_C(1099511628211);
            for (size_t i = 0; i < (size_t)image->w * image->h * 4; ++i)
                sum = (sum ^ image->rgba[i]) * UINT64_C(1099511628211);
        }
    }
    snprintf(out, 64, "hd %d %016llx", frames, (unsigned long long)sum);
}

static int parts_probe(const char* path, const char* root)
{
    /* What the offline builder made has other names than the family of parts. */
    bool built = SDL_GetPathInfo("art/catalogue-static.art", NULL);
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = built ? a3a_path : family_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add("."));
    HdManifest pack = { .root_fd = -1 };
    bool v1 = *root != 0;
    size_t resident = 1000000;
    if (v1)
        CHECK(hd_manifest_load(&pack, root) == HD_READ_OK);
    else {
        hd_store_open(&parts_store, path);
        CHECK(parts_store.kind == HD_STORE_SET && !parts_store.reason);
    }
    /* One small world buffer with a target, as the game paints scenery. */
    TigRect area = { 0, 0, 3, 4 };
    TigArtBlitInfo scene = { .src_rect = &area, .dst_rect = &area, .flags = TIG_ART_BLT_SCRATCH_VALID };
    tig_color_set_rgba_settings(0xff0000, 0xff00, 0xff, 0xff000000);
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo) { .width = 3, .height = 4 }, &scene.dst_video_buffer));
    char line[64], word[16], text[64];
    while (fgets(line, sizeof(line), stdin)) {
        int a = 0, b = 0, c = 0;
        unsigned before = hashes;
        CHECK(sscanf(line, "%15s %d %d %d", word, &a, &b, &c) >= 1);
        SDL_strlcpy(text, word, sizeof(text));
        if (!strcmp(word, "configure")) { /* the boundary of a toggle or a resize */
            if (a) resident = (size_t)a;
            if (v1)
                hd_groups_configure(&pack, 1, resident, 1000000, 1024);
            else
                hd_groups_configure_set(&parts_store, resident, 1000000, 1024);
        } else if (!strcmp(word, "classic")) {
            hd_groups_configure(NULL, 0, 0, 0, 0);
        } else if (!strcmp(word, "load")) {
            SDL_strlcpy(text, hd_store_list(&parts_store) == HD_READ_OK ? "listed" : "unlisted", sizeof(text));
        } else if (!strcmp(word, "flush")) {
            tig_art_flush();
        } else if (!strcmp(word, "budget")) {
            parts_store.budget = parts_store.set->bytes + (size_t)a;
        } else if (!strcmp(word, "memory")) { /* the a-th allocation of the next draws fails */
            refuse_calloc = a;
        } else if (!strcmp(word, "bytes")) {
            snprintf(text, sizeof(text), "%zu", hd_live_bytes());
        } else if (!strcmp(word, "begin")) {
            tig_art_hd_static_begin();
        } else if (!strcmp(word, "end")) {
            tig_art_hd_static_end();
        } else if (!strcmp(word, "ready") || !strcmp(word, "paint")) { /* scenery number */
            CHECK(!tig_art_scenery_id_create(a, 0, 0, 0, 0, &scene.art_id));
            if (!strcmp(word, "ready")) {
                tig_art_prepare_static(&scene);
            } else {
                hd_targets_configure(16384, 1024);
                CHECK(!tig_video_buffer_fill(scene.dst_video_buffer, NULL, 0) && !tig_art_blit(&scene));
                SDL_Surface* s = hd_art_surface(scene.dst_video_buffer);
                const HdTarget* target = hd_target_get(s);
                snprintf(text, sizeof(text), "%s %06x", target ? "hd" : "original",
                    (target ? target->pixels[0] : ((uint32_t*)s->pixels)[0]) & 0xffffff);
                hd_targets_configure(0, 0);
            }
        } else if (!strcmp(word, "files")) { /* 0: no new descriptor can be opened */
            struct rlimit files;
            CHECK(!getrlimit(RLIMIT_NOFILE, &files));
            files.rlim_cur = a ? files.rlim_max : 3;
            CHECK(!setrlimit(RLIMIT_NOFILE, &files));
        } else if (!strcmp(word, "hold")) { /* a lease of another caller */
            HdPartLease lease;
            CHECK(hd_part_lease(&parts_store, (uint32_t)a, &lease) == HD_PART_OPEN);
        } else if (!strcmp(word, "drop")) {
            hd_part_return(&parts_store, (uint32_t)a);
        } else if (!strcmp(word, "draw") || !strcmp(word, "unit")) { /* scenery number, or any for the actor's art; palette */
            tig_art_id_t id = tig_art_id_palette_set((unsigned)TIG_ART_TYPE_CRITTER << 28, b);
            if (*word == 'd') CHECK(!tig_art_scenery_id_create(a, 0, 0, 0, 0, &id));
            HdGroup* group = tig_art_hd_begin(id, b);
            if (group)
                parts_group(text, group);
            else
                SDL_strlcpy(text, "original", sizeof(text));
            hd_group_release(group);
        } else if (!strcmp(word, "act")) { /* owner, palette: the actor's art is part2 */
            TigArtBlitInfo info = { .art_id = tig_art_id_palette_set((unsigned)TIG_ART_TYPE_CRITTER << 28, b), .flags = TIG_ART_BLT_PALETTE_ORIGINAL };
            tig_art_prepare_actor(a, &info);
            tig_art_select_actor(a);
            TigFile* stream = tig_file_fopen("art\\part2.art", "rb");
            HdStamp stamp;
            CHECK(stream && hd_file_stamp(stream, stamp));
            tig_file_fclose(stream);
            const HdImage* image = hd_action_frame("art\\part2.art", stamp, b, 0, 0);
            if (image)
                snprintf(text, sizeof(text), "hd %02x%02x%02x", image->rgba[0], image->rgba[1], image->rgba[2]);
            else
                SDL_strlcpy(text, "original", sizeof(text));
            tig_art_select_actor(0);
        } else if (!strcmp(word, "still")) { /* the owner's next action is another one */
            tig_art_prepare_actor(a, NULL);
        } else {
            CHECK(!"known command");
        }
        parts_answer(text, before);
    }
    tig_video_buffer_destroy(scene.dst_video_buffer);
    hd_groups_configure(NULL, 0, 0, 0, 0);
    CHECK(!hd_live_bytes());
    if (v1)
        hd_manifest_close(&pack);
    else
        hd_store_close(&parts_store);
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    return 0;
}
