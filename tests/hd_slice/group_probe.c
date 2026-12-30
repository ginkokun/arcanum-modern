#include "hd_group.h"
#include "hd_part.h"
#include "tig/tig.h"
static _Atomic unsigned hashes; /* character frames are hashed on several threads */
void __real_rw_sha256(const void *, size_t, uint8_t *);
static const char* remove_png_on_hash;
void __wrap_rw_sha256(const void* p, size_t n, uint8_t* d)
{
    ++hashes;
    __real_rw_sha256(p, n, d);
    if (remove_png_on_hash && n >= 8 && !memcmp(p, "\x89PNG\r\n\x1a\n", 8)) {
        const char* path = remove_png_on_hash;
        remove_png_on_hash = NULL;
        if (remove(path)) abort();
    }
}
/* Counts down to the allocation that returns no memory; zero fails none. */
static int refuse_calloc;
void* __real_calloc(size_t, size_t);
void* __wrap_calloc(size_t count, size_t size)
{
    return refuse_calloc && !--refuse_calloc ? NULL : __real_calloc(count, size);
}
static int resolve(tig_art_id_t id, char *path, size_t n) {
    SDL_strlcpy(path, tig_art_type(id)==TIG_ART_TYPE_ITEM ? "ART\\missing.art" : "ART\\unit.art", n); return TIG_OK;
}
static bool tint(tig_art_id_t id, TigPaletteModifyInfo *m) {
    *m = (TigPaletteModifyInfo){.flags = TIG_PALETTE_MODIFY_TINT};
    return tig_art_type(id) == TIG_ART_TYPE_ITEM && tig_art_item_id_disposition_get(id) == TIG_ART_ITEM_DISPOSITION_GROUND;
}
static int a3a_path(tig_art_id_t id, char* path, size_t size);
#include "static_probe.inc"
#include "store_probe.inc"
#include "actor_probe.inc"

/* The sequence fixture reuses the setup helpers above. */
#include "sequence_probe.inc"

#include "budget_probe.inc"
#include "resident_share_probe.inc"

#include "parts_probe.inc"

/* The prepared pack also uses CHECK from static_probe.inc. */
#include "prepared_probe.inc"

/* A3a reuses the prepared pixel oracle. */
#include "a3a_probe.inc"

#include "live_probe.inc"
#ifdef ARC_HD_SLICE
#include "ambient_probe.inc"
#endif
int main(int argc, char** argv)
{
    if (argc == 4 && !strcmp(argv[1], "parts")) return parts_probe(argv[2], argv[3]);
    if (argc == 4 && !strcmp(argv[1], "a3a-roots"))
        return a3a_roots(argv[2], argv[3]);
    if (argc == 5 && !strcmp(argv[1], "a3a-active"))
        return a3a_active(argv[2], argv[3], argv[4]);
    if (argc == 2 && !strcmp(argv[1], "live")) return live_probe();
    if (argc == 2 && !strcmp(argv[1], "prepared"))
        return prepared_probe();
#ifdef ARC_HD_SLICE
    if (argc == 2 && !strcmp(argv[1], "ambient")) return ambient_test();
#endif
    if (argc == 2) return family(argv[1]);
    if (argc == 3 && !strcmp(argv[1], "resident-share")) return resident_share_probe(argv[2]);
    if (argc == 3 && !strcmp(argv[1],"store")) return store_smoke(argv[2]);
    if (argc == 3 && !strcmp(argv[1], "sequence")) {
        hd_live_limit = 128u * 1024 * 1024; /* the size these fixtures fill */
        if (!strcmp(argv[2], "budget-live")) return sequence_live_budget();
        if (!strcmp(argv[2], "budget-stand-walk"))
            return sequence_budget_stand_walk(false);
        if (!strcmp(argv[2], "budget-stand-walk-full"))
            return sequence_budget_stand_walk(true);
        if (!strcmp(argv[2], "budget-retry")) return sequence_budget_retry();
        if (!strcmp(argv[2], "budget-metadata-actor-retry")) return sequence_budget_actor_metadata();
        if (!strncmp(argv[2], "budget-metadata-saturated", 25)) return sequence_budget_actor_saturated(argv[2]);
        if (!strncmp(argv[2], "budget-metadata-", 16)) return sequence_budget_metadata(argv[2]);
        if (!strncmp(argv[2], "budget-", 7)) return sequence_budget_mixed(argv[2]);
        return sequence_probe(argv[2]);
    }
    if (argc == 3) return actor(argv[2]);
    if (argc != 6) return 1;
    TigInitInfo init = {.bpp = 32, .art_file_path_resolver = resolve};
    tig_memory_init(&init); tig_color_init(&init); tig_palette_init(&init); tig_art_init(&init);
    if (!tig_file_repository_add(".")) return 2;
    if (SDL_GetPathInfo("sample.dat",NULL)) tig_file_repository_add("sample.dat");
    const char *roots[] = {"first", "second"};
    HdManifest packs[2];
    size_t n = hd_manifests_load(packs, roots, 2);
    if (SDL_GetPathInfo("art/badart.art",NULL)) {
        tig_color_set_rgba_settings(0xff0000,0xff00,0xff,0xff000000);
        sub_5022B0(tint);
        for (int pass=0; pass<4; ++pass) { /* both orders with roots off and on */
            hd_groups_configure(packs, pass<2 ? 0 : n, 1000000, 1000000, 1024);
            for (int i=0; i<3; ++i) {
                TigArtAnimData d;
                int inventory=(pass+i)%2;
                tig_art_id_t id=tig_art_item_id_disposition_set(TIG_ART_TYPE_ITEM<<28,inventory);
                if (tig_art_anim_data(id,&d) || d.palette1->colors[2] != (inventory ? 0xffcc8844 : 0xff000000)) return 7;
                if (i==2 && !inventory && tig_art_hd_begin(id,0)) return 8;
            }
        }
    }
    hd_groups_configure(packs, n, strtoul(argv[2], NULL, 10), strtoul(argv[3], NULL, 10), atoi(argv[4]));
    tig_art_id_t actor = (unsigned)TIG_ART_TYPE_CRITTER << 28;
    TigRect pixel = {0,0,1,1};
    TigArtBlitInfo b = {.art_id=actor, .flags=TIG_ART_BLT_PALETTE_ORIGINAL, .src_rect=&pixel, .dst_rect=&pixel};
    if (tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=1,.height=1}, &b.dst_video_buffer)
        || tig_art_blit(&b) || hashes) return 5; /* A real cold blit must not hash. */
    tig_video_buffer_destroy(b.dst_video_buffer);
    if (SDL_GetPathInfo("next.art",NULL) && rename("next.art","art/unit.art")) return 6;
    HdGroup *g=tig_art_hd_begin(actor,atoi(argv[1]));
    unsigned cold=hashes;
    HdGroup *again=tig_art_hd_begin(actor,atoi(argv[1]));
    if (again!=g || hashes!=cold || (g && !cold)) return 3;
    hd_group_release(again);
    hd_groups_configure(NULL, 0, 0, 0, 0); /* old action survives invalidation and closed roots */
    for (size_t i = 0; i < n; ++i) hd_manifest_close(&packs[i]);
    if (!g) puts("original");
    else for (int i = 0; i < atoi(argv[5])*3; ++i) {
        const HdImage *im = hd_group_frame(g,i/3,i%3);
        if (!im || im->w != 4 || im->h != 2 || im->rgba[3] != 128) return 4;
        printf("%d ", im->rgba[0]);
    }
    if (g && SDL_getenv("ARC_TEST_LIVE")) {
        if (!hd_live_pack(true, 4096) || hd_group_frame(g,0,0)) return 9;
        char image[96];
        snprintf(image,sizeof(image),"%064d/images/0_0_0.png",0);
        if (rename(image, "held.png") || tig_art_hd_begin(actor, 0) || hd_live_failed()) return 12;
        if (rename("held.png",image) || tig_art_hd_begin(actor,0) || !hd_live_pack(true, 4096)) return 13;
        HdGroup *fresh = tig_art_hd_begin(actor,0);
        if (!hd_group_frame(fresh,0,0) || hd_live_failed()) return 10;
        if (hd_live_pack(false,0) || hd_group_frame(fresh,0,0)) return 11;
        hd_group_release(fresh);
    }
    hd_group_release(g); tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    return 0;
}
