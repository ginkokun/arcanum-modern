#include <sys/stat.h>

/* A3a: explicit synthetic roots only. This is not a production store selector. */
static int a3a_path(tig_art_id_t id, char* path, size_t size)
{
    SDL_strlcpy(path, tig_art_type(id) == TIG_ART_TYPE_SCENERY ? "art\\catalogue-static.art" : "art\\unit.art",
        size);
    return TIG_OK;
}

static int a3a_roots(const char* first, const char* second)
{
    const size_t budget = 64u * 1024 * 1024;
    TigInitInfo init = { .bpp = 32, .art_file_path_resolver = a3a_path };
    tig_memory_init(&init);
    tig_color_init(&init);
    tig_palette_init(&init);
    tig_art_init(&init);
    CHECK(tig_file_repository_add("."));

    HdManifest packs[2];
    const char* roots[] = { first, second };
    CHECK(hd_manifests_load(packs, roots, 2) == 2);
    hd_groups_configure(packs, 2, budget, budget, 1024);
    CHECK(hd_groups_enabled() && hd_static_enabled() && hd_actor_enabled());

    tig_art_id_t static_id;
    CHECK(!tig_art_scenery_id_create(0, 0, 0, 0, 0, &static_id));
    HdGroup* scenery = tig_art_hd_begin(static_id, 0);
    const HdImage* image = hd_group_frame(scenery, 0, 0);
    CHECK(image && image->w == 6 && image->h == 6);

    const tig_art_id_t actor = (unsigned)TIG_ART_TYPE_CRITTER << 28;
    HdGroup* walk[2] = {
        tig_art_hd_begin(tig_art_id_palette_set(actor, 0), 0),
        tig_art_hd_begin(tig_art_id_palette_set(actor, 2), 2),
    };
    CHECK(walk[0] && walk[1] && !hd_live_failed());
    unsigned animation = prepared_animation_pixels(walk[0], 0);
    animation += prepared_animation_pixels(walk[1], 2);

    /* All three pins still coexist. Count the first root only after sampling
       its real pixels while the second root's groups are also resident. */
    CHECK(hd_group_frame(scenery, 0, 0) == image);
    for (int xy = 0; xy < image->w * image->h; ++xy) {
        const unsigned char* rgba = image->rgba + 4 * xy;
        CHECK(rgba[0] == 31 && rgba[1] == 64 && rgba[2] == 201 && rgba[3] == 255);
    }
    const size_t resident = hd_live_bytes();
    CHECK(resident > 0 && resident <= budget && !hd_live_failed());
    hd_group_release(walk[1]);
    hd_group_release(walk[0]);
    hd_group_release(scenery);
    hd_groups_configure(NULL, 0, 0, 0, 0);
    CHECK(!hd_live_bytes());
    hd_manifest_close(&packs[1]);
    hd_manifest_close(&packs[0]);
    tig_art_exit();
    tig_file_exit();
    tig_palette_exit();
    tig_color_exit();
    tig_memory_exit();
    printf("{\"static_sampled\":1,\"animation_sampled\":%u,\"resident_bytes\":%zu}\n",
        animation, resident);
    return 0;
}

static int a3a_active(const char* store, const char* slot, const char* art)
{
    CHECK(strlen(slot) == 64 && strspn(slot, "0123456789abcdef") == 64);
    HdManifest pack;
    CHECK(hd_manifest_active(&pack, store));
    CHECK(json_object_size(pack.by_art) == 1 && json_object_get(pack.by_art, art));

    char* path = NULL;
    CHECK(SDL_asprintf(&path, "%s/%s", store, slot) > 0);
    struct stat expected, actual;
    CHECK(!stat(path, &expected) && !fstat(pack.root_fd, &actual));
    CHECK(S_ISDIR(expected.st_mode) && S_ISDIR(actual.st_mode));
    SDL_free(path);
    hd_manifest_close(&pack);
    if (actual.st_dev != expected.st_dev || actual.st_ino != expected.st_ino) {
        fputs("a3a-active: not the same directory as the expected slot\n", stderr);
        return 1;
    }
    puts("active-root-selected");
    return 0;
}
