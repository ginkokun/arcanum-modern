#include "hd_target.h"
#include "hd_ops.h"
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"static:%d: %s\n",__LINE__,#x); exit(1); } } while (0)
static int family_path(tig_art_id_t id, char *path, size_t n)
{
    int type = tig_art_type(id);
    int part = 0;
    if (type == TIG_ART_TYPE_SCENERY) part = tig_art_num_get(id);
    if (type == TIG_ART_TYPE_CRITTER || type == TIG_ART_TYPE_ROOF || type == TIG_ART_TYPE_EYE_CANDY) part = 2;
    SDL_snprintf(path,n,"art\\part%d.art",part);
    return TIG_OK;
}

static int family(const char *mode)
{
    bool changed = !strcmp(mode,"changed"), detail = !strcmp(mode,"detail"), key = !strcmp(mode,"key");
    bool paired = changed || key || detail || !strcmp(mode, "nearest");
    TigInitInfo init = {.bpp=32,.art_file_path_resolver=family_path};
    tig_memory_init(&init); tig_color_init(&init); tig_palette_init(&init); tig_art_init(&init);
    tig_color_set_rgba_settings(0xff0000,0xff00,0xff,0xff000000);
    CHECK(tig_file_repository_add("."));
    HdManifest pack;
    CHECK(hd_manifests_load(&pack,(const char*[]){"first"},1));
    hd_groups_configure(&pack,strcmp(mode,"classic")!=0,1000000,1000000,1024);
    if (hd_groups_enabled()) hd_targets_configure(16384,1024);
    TigRect src = {0,0,3,4}, dst = src;
    TigArtBlitInfo b = {.src_rect=&src,.dst_rect=&dst};
    CHECK(!tig_video_buffer_create(&(TigVideoBufferCreateInfo){.width=6,.height=4},&b.dst_video_buffer));
    SDL_Surface *s = hd_art_surface(b.dst_video_buffer);
    SDL_Surface *front = SDL_CreateSurface(6,4,SDL_PIXELFORMAT_XRGB8888);
    CHECK(front);
    for (int flip=0; flip<2; ++flip) for (int pan=-2; pan<=3; ++pan) {
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer,NULL,0x204060));
        for (int i=0; i<2; ++i) {
            CHECK(!tig_art_scenery_id_create(i,0,0,0,0,&b.art_id));
            b.flags = TIG_ART_BLT_SCRATCH_VALID | (flip ? TIG_ART_BLT_FLIP_X : 0);
            tig_art_prepare_static(&b);
            TigArtFrameData a;
            CHECK(!tig_art_frame_data(b.art_id,&a) && a.hot_x==-1 && a.hot_y==1 && a.offset_x==-2);
            dst = (TigRect){pan+3*(i^flip)-1-a.hot_x,1-a.hot_y,a.width,a.height};
            unsigned before = hashes;
            CHECK(!tig_art_blit(&b) && hashes==before && !hd_art_destination);
            CHECK(!sub_502FD0(b.art_id,0,0));
            if (!i && !changed) CHECK((hd_target_get(s) != NULL) == paired);
            if (changed) {
                CHECK(!hd_live_failed());
                if (i) CHECK(hd_target_get(s) && hd_target_get(s)->valid); /* part 1 is still HD */
            }
        }
        for (int k=0; k<=2; ++k) {
            if (k) {
                src = (TigRect){0,0,1,1}; dst = (TigRect){1+k,2,1,1};
                b.art_id = (unsigned)(k==1 ? TIG_ART_TYPE_CRITTER : TIG_ART_TYPE_ROOF)<<28;
                b.flags = k==1 ? 0 : TIG_ART_BLT_PALETTE_ORIGINAL;
                CHECK(!tig_art_blit(&b));
                src = (TigRect){0,0,3,4};
            }
            CHECK(hd_ops_blit(s,NULL,front,NULL,0));
            const HdTarget *out = hd_target_get(front);
            CHECK(!hd_targets_rejections() && !hd_live_failed() && (!paired || (out && out->valid)));
            for (int y=0;y<8;++y) for (int x=0;x<12;++x) {
                int u = flip ? 11-x+2*pan : x-2*pan;
                bool covered = y/2==2 && x/2>=2 && x/2<2+k;
                unsigned base = covered ? 0x551122 : u<0 || u>=12 ? 0x204060 : u<6 ? 0x884422 : 0x448822;
                if (key && !covered && u>=0 && u<6) base = flip ? 0x00ff00 : 0x204060;
                CHECK((((uint32_t*)front->pixels)[y/2*(front->pitch/4)+x/2]&0xffffff)==base);
                if (!paired) continue;
                unsigned want = key && !covered && u==6 ? 0x00ff00 : base;
                if ((detail || (changed && u >= 6)) && !covered && u >= 0 && u < 12)
                    want = y ? ((u+1)<<16) | ((y+1)<<8) | (y==u/2+1 ? 255 : 7) : ((u+33)/2<<16) | 0x2033;
                CHECK((out->pixels[y*(out->pitch/4)+x]&0xffffff)==want);
            }
        }
    }
    if (paired && !changed) {
        /* Source clipping advances the left destination edge before scaling. */
        CHECK(!tig_art_scenery_id_create(0,0,0,0,0,&b.art_id));
        src = (TigRect){-1,1,3,2}; dst = (TigRect){0,0,3,2};
        b.flags = TIG_ART_BLT_PALETTE_ORIGINAL;
        CHECK(!tig_art_blit(&b) && hd_target_get(s)->valid);
        unsigned sample = hd_target_get(s)->pixels[2]&0xffffff;
        CHECK(sample == (detail ? 0x010307 : key ? 0x00ff00 : 0x884422));
        src = (TigRect){0,0,3,4}; dst = src;
        TigPalette custom = {.colors={[2]=0x123456}};
        b.palette = &custom;
        b.flags = TIG_ART_BLT_PALETTE_OVERRIDE;
        /* Without the ambient switch: the original sprite in its override colours. */
        CHECK(!tig_art_blit(&b) && !hd_targets_rejected() && hd_target_get(s)->valid);
        const HdTarget* out = hd_target_get(s);
        CHECK((out->pixels[2 * (out->pitch / 4) + 2] & 0xffffff) == 0x123456);
        CHECK(!tig_video_buffer_fill(b.dst_video_buffer,NULL,0) && hd_target_get(s)->valid);
        b.flags = TIG_ART_BLT_PALETTE_ORIGINAL;
        b.art_id = 0xc1; /* unusual flippable tile: not a scenery replacement */
        CHECK(!tig_art_blit(&b) && !hd_targets_rejected() && hd_target_get(s)->valid);
    }
    hd_targets_configure(0,0); hd_groups_configure(NULL,0,0,0,0); hd_manifest_close(&pack);
    SDL_DestroySurface(front); tig_video_buffer_destroy(b.dst_video_buffer);
    tig_art_exit(); tig_file_exit(); tig_palette_exit(); tig_color_exit(); tig_memory_exit();
    return 0;
}
