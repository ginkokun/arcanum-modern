/* Fixture clock advances only at explicit steps. No game install, real window or system pointer. */
#include "game/anim_private.h"
#include "game/sector.h"
#include "tig/palette.h"
#include "tig/bench_trace.h"
#ifdef ARC_HD_SLICE
#include "hd_group.h"
/* The group probe exercises the real store. Isolate this in-memory ART cache. */
static bool have_pack, bad_group;
static unsigned pack_changes;
static HdImage *prop;
bool hd_static_enabled(void) { return prop != NULL; }
bool hd_ambient_enabled(void) { return false; }
static HdImage *actor_sample;
bool hd_actor_enabled(void) { return actor_sample != NULL; }
const HdImage *hd_action_frame(const char *path, const HdStamp stamp, int p, int d, int f) { return actor_sample; }
const HdImage* hd_static_frame(HdSource* s, int p, int d, int f) { return prop; }
bool hd_live_pack(bool enable, int axis)
{
    ++pack_changes;
    return enable && have_pack && axis >= 12;
}
void hd_live_hold(void) { ++pack_changes; }
bool hd_live_failed(void) { return bad_group; }
static bool withdrawn;
bool hd_live_dropped(void)
{
    bool was = withdrawn;
    withdrawn = false;
    return was;
}
size_t hd_live_bytes(void) { return 0; }
#endif
#include "hd_ops.h"
#include "classic_types.inc"
#include "rect.c"
#include "color.c"
#include <errno.h>
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%s:%d: %s (%s)\n", __FILE__, __LINE__, #x, SDL_GetError()); exit(1); } } while (0)
enum { WIDTH=6, HEIGHT=4, ACTOR=27, WALL=15 };
static TigVideoState tig_video_state;
static float tig_video_gamma = 1.0f;
static TigFadeState tig_fade_state = { true, {0, 0, 0, 128} };
static TigRect stru_610388 = {0,0,WIDTH,HEIGHT}, tig_window_screen_rect;
static bool tig_video_initialized=true, tig_window_initialized=true, tig_video_show_fps;
static bool tig_video_3d_initialized, tig_video_3d_scene_started, tig_art_mirroring_enabled=true;
static int tig_video_bpp=32, tig_art_bits_per_pixel=32, dword_604754, tig_window_ctx_flags;
static TigWindow windows[2];
static tig_window_handle_t tig_window_stack[] = {0,1};
static int tig_window_num_windows=2;
static TigRectListNode* tig_window_dirty_rects;
static TigArtCacheEntry tig_art_cache_entries[3];
static int sub_51AA90(tig_art_id_t id) { /* in-memory synthetic cache */
    return tig_art_type(id)==TIG_ART_TYPE_CRITTER ? 0 : 1+(int)((id >> TILE_ID_NUM1_SHIFT)&1u);
}
static TigVideoBuffer lit_ground_cache[2]; /* cached plain ground, only for lit_ground.inc */
static int art_get_video_buffer(int ix,tig_art_id_t id,TigVideoBuffer** out) {
    (void)id;
    if (ix > 0 && lit_ground_cache[ix - 1].surface) {
        *out = &lit_ground_cache[ix - 1];
        return TIG_OK;
    }
    abort(); /* original-palette draws use the indexed path */
}
static int frame;
static tig_art_id_t actor_id(void) { return tig_art_id_frame_set((unsigned)TIG_ART_TYPE_CRITTER << ART_ID_TYPE_SHIFT, frame); }
int obj_field_int32_get(int64_t obj, int field) {
    CHECK(obj==ACTOR || obj==WALL);
    if (field==OBJ_F_TYPE) return obj==ACTOR ? OBJ_TYPE_NPC : OBJ_TYPE_WALL;
    if (field==OBJ_F_CURRENT_AID) return obj==ACTOR ? (int)actor_id() : (int)((unsigned)TIG_ART_TYPE_WALL << ART_ID_TYPE_SHIFT);
    return field==OBJ_F_BLIT_SCALE ? 100 : 0;
}
void object_inc_current_aid(int64_t obj) { CHECK(obj==ACTOR); ++frame; }
static bool debug_allowed; /* a scaled draw may report that it was clipped */
void tig_debug_printf(const char* fmt, ...)
{
    (void)fmt;
    if (!debug_allowed)
        abort();
}
void tig_debug_println(const char* txt) { (void)txt; abort(); }
void anim_stats(void) { abort(); }
int tig_mouse_get_state(TigMouseState* m) { m->flags=TIG_MOUSE_STATE_HIDDEN; return TIG_OK; }
void tig_mouse_display(void) { abort(); } /* exactly one frozen, native cursor */
void tig_video_display_fps(void) {} /* fixed fixture clock, FPS overlay disabled */
static TigVideoBuffer world, panel;
static TigArtFrameData meta;
static void (*slide_overlay)(SDL_Renderer*), (*native_overlay)(SDL_Renderer*), (*cursor_overlay)(SDL_Renderer*);
static bool pixel_fault, pick_fault, object_editor, work_test;
static ViewOptions object_view_options={.type=VIEW_TYPE_ISOMETRIC};
static bool object_type_visibility[OBJ_TYPE_COUNT]={[OBJ_TYPE_WALL]=true,[OBJ_TYPE_NPC]=true};
static unsigned dword_5E2F88=OF_DESTROYED|OF_OFF;
static Sector sector;
static const TigRect wall_rect={1,1,3,2}, roof_rect={3,1,1,1};
void object_get_rect(int64_t obj,unsigned flags,TigRect* r) {
    CHECK(!flags); *r=obj==WALL ? wall_rect : (TigRect){1-meta.hot_x,2-meta.hot_y,meta.width,meta.height};
}
bool roof_hit_test(int x,int y) { return x==roof_rect.x && y==roof_rect.y; }
static int gamelib_renderlock_cnt=1, gamelib_window_rect_x, gamelib_window_rect_y;
static bool in_draw, gamelib_dirty, invalid_projection;
static TigRect gamelib_iso_content_rect, gamelib_iso_content_rect_ex;
static TigRectListNode *gamelib_dirty_rects_head, *gamelib_pending_dirty_rects_head;
static ViewOptions gamelib_view_options;
static void (*gamelib_draw_func)(GameDrawInfo*);
SectorListNode* sector_list_create(LocRect* r) { (void)r; return NULL; }
void sector_list_destroy(SectorListNode* n) { CHECK(!n); }
static GameInitInfo gamelib_init_info;
static bool fixture_tactical, fixture_graphics_blocked;
bool modern_graphics_recovery_safe(void) { return !fixture_graphics_blocked; }
bool modern_graphics_safe(void) { return !fixture_tactical && modern_graphics_recovery_safe(); }
bool location_screen_rect_to_loc_rect(TigRect* r,LocRect* l) { (void)r; *l=(LocRect){0}; return !invalid_projection; }
bool sector_rect_from_loc_rect(LocRect* l,SectorRect* s) {
    (void)l; *s=(SectorRect){.num_rows=1,.rows={{.num_cols=1,.num_hor_tiles={1},.num_vert_tiles=1}}}; return true;
}
bool sector_lock(int64_t id,Sector** s) { CHECK(!id); *s=&sector; return true; }
bool sector_unlock(int64_t id) { CHECK(!id); return true; }

static void rgb(const char* tag, SDL_Surface* s) {
    for (int y=0; y<s->h; ++y) {
        printf("%s %d",tag,y);
        for (int x=0; x<s->w; ++x) {
            Uint8 r,g,b,a; CHECK(SDL_ReadSurfacePixel(s,x,y,&r,&g,&b,&a)); printf(" %02x%02x%02x",r,g,b);
        }
        putchar('\n');
    }
}
static int fail_uploads, present_count;
static bool upload(SDL_Texture* texture, const SDL_Rect* rect, const void* pixels, int pitch)
{
    if (fail_uploads) { --fail_uploads; return false; }
    if (work_test) return SDL_UpdateTexture(texture, rect, pixels, pitch);
    /* A region points into the whole picture, which the oracle prints. */
    const Uint8* whole = (const Uint8*)pixels - (rect ? (size_t)rect->y * pitch + (size_t)rect->x * 4 : 0);
    SDL_Surface* base = SDL_CreateSurfaceFrom(WIDTH, HEIGHT, SDL_PIXELFORMAT_XRGB8888, (void*)whole, pitch);
    CHECK(base); rgb("D0",base); SDL_DestroySurface(base);
    return SDL_UpdateTexture(texture,rect,pixels,pitch);
}
static bool last_present_ok;
static bool present(SDL_Renderer* renderer) {
    ++present_count;
    if (work_test) return last_present_ok = SDL_RenderPresent(renderer);
    SDL_Surface* s=SDL_RenderReadPixels(renderer,NULL); CHECK(s);
    rgb("F",s); SDL_DestroySurface(s); return SDL_RenderPresent(renderer);
}
static void cursor(SDL_Renderer* r) {
    CHECK(SDL_SetRenderDrawColor(r,255,255,255,255)); CHECK(SDL_RenderPoint(r,9,6));
    if (pixel_fault) CHECK(SDL_RenderPoint(r,0,0));
}
static void fill(SDL_Surface* s,TigRect r,uint32_t color) {
    SDL_Rect rect={r.x,r.y,r.width,r.height}; CHECK(SDL_FillSurfaceRect(s,&rect,color));
}
static void sprite(tig_art_id_t id,int x,int y,int w,int h) {
    TigRect src={0,0,w,h}, dst={x,y,w,h};
    TigArtBlitInfo blit={.art_id=id,.flags=TIG_ART_BLT_PALETTE_ORIGINAL,.src_rect=&src,.dst_rect=&dst,.dst_video_buffer=&world};
    CHECK(tig_art_blit(&blit)==TIG_OK);
}
static void tile_draw(GameDrawInfo* d) {
    (void)d;
    for (unsigned i=0;i<2;++i) sprite((TIG_ART_TYPE_TILE << ART_ID_TYPE_SHIFT)|(i << TILE_ID_NUM1_SHIFT),3*i,0,3,4);
}
void sub_43C690(GameDrawInfo* d) { (void)d; fill(world.surface,wall_rect,0xa04020); }
void object_draw(GameDrawInfo* d) { (void)d; sprite(actor_id(),1-meta.hot_x,2-meta.hot_y,meta.width,meta.height); }
static void roof_draw(GameDrawInfo* d) { (void)d; fill(world.surface,roof_rect,0x2040a0); }
void light_draw(GameDrawInfo* d) { (void)d; }
#define tb_draw light_draw
#define tf_draw light_draw
#define tc_draw light_draw
#define SDL_UpdateTexture upload
#define SDL_RenderPresent present
#include "hd_publish.inc"
#ifdef ARC_HD_SLICE
#include "hd_static.inc"
/* The real art_blit, or a failure injected into the n-th call from now. */
static int art_blit(int index, TigArtBlitInfo* b);
static int effect_fail;
static int effect_art_blit(int index, TigArtBlitInfo* b)
{
    return effect_fail && !--effect_fail ? TIG_ERR_GENERIC : art_blit(index, b);
}
#define art_blit effect_art_blit
#include "hd_effect.inc"
#undef art_blit
#endif
/* Minimal NPC turn: only the successful debit path is expected. */
#include "game/combat.h"
static int combat_turn_based_active=1, combat_action_points;
static bool tactical_enabled;
static ObjectNode npc={ACTOR,NULL}, *dword_5FC240=&npc;
static CombatCallbacks combat_callbacks;
bool player_is_local_pc_obj(int64_t obj) { return false; }
int64_t obj_field_int64_get(int64_t obj,int field) { abort(); }
int critter_fatigue_current(int64_t obj) { abort(); }
void sub_4B2210(int64_t a,int64_t b,CombatContext* c) { abort(); }
void combat_dmg(CombatContext* c) { abort(); }
void modern_combat_rejected(int64_t a,int64_t b,int r,int n) { abort(); }
void combat_turn_based_next_subturn(void) { abort(); }
#ifdef ARC_HD_SLICE
/* Counts the raw writes around the engine functions below, and the refusals
 * that they caused. The engine text itself is unchanged. */
static unsigned original_begins, original_ends;
static uint64_t original_rejects;
static void original_begin(SDL_Surface* src, SDL_Surface* dst, const SDL_Rect* rect)
{
    uint64_t before = hd_targets_rejections();
    hd_original_begin(src, dst, rect);
    ++original_begins;
    original_rejects += hd_targets_rejections() - before;
}
static void original_end(SDL_Surface* dst)
{
    uint64_t before = hd_targets_rejections();
    hd_original_end(dst);
    ++original_ends;
    original_rejects += hd_targets_rejections() - before;
}
#define hd_original_begin original_begin
#define hd_original_end original_end
#endif
static bool classic_pick_exclude(int64_t obj, int64_t viewer)
{
    (void)obj;
    CHECK(viewer == ACTOR);
    return false;
}

#include "classic_steps.inc"
#ifdef ARC_HD_SLICE
#undef hd_original_begin
#undef hd_original_end
#endif
#undef SDL_RenderPresent
#undef SDL_UpdateTexture
#ifdef ARC_HD_SLICE
#include "ops.inc"
#include "publish.inc"
#include "tactical_resize.inc"
#include "target.inc"
#else
#include "world_copy_probe.inc"
#endif

int main(int argc, char** argv) {
    if (argc == 2 && !strcmp(argv[1], "worldcopy")) {
#ifdef ARC_HD_SLICE
        puts("SKIP: world copy is not compiled into HD builds");
#else
        test_world_copy();
#endif
        return 0;
    }
    work_test=argc==2 && !strcmp(argv[1],"work");
    pixel_fault=argc==2 && !strcmp(argv[1],"pixel"); pick_fault=argc==2 && !strcmp(argv[1],"pick");
    static uint32_t padded[HEIGHT][WIDTH+2];
    static uint8_t mask[]={0,2,3,1,3,0}, *pixels[]={mask,mask,mask};
    static TigArtFileFrameData frames[3];
    static TigPalette palette={.colors={0,0x404040,0xc08040,0x60c0a0,0x806040,0x408020,0xd08020}};
    for (int i=0;i<3;i++) frames[i]=(TigArtFileFrameData){.width=3,.height=2,.hot_x=-1,.hot_y=1,.offset_x=-2,.offset_y=1};
    TigArtCacheEntry* e=tig_art_cache_entries;
    e->hdr.frames_tbl[0]=frames; e->pixels_tbl[0]=pixels; e->hdr.num_frames=3; e->hdr.action_frame=2;
    e->hdr.palette_tbl[0]=e->palette_tbl[0]=&palette;
    static uint8_t tiles[2][12]={{4,4,4,4,4,4,4,4,4,4,4,6},{5,5,5,5,5,5,5,5,5,6,5,5}};
    static uint8_t* tile_pixels[]={tiles[0],tiles[1]};
    static TigArtFileFrameData tile_frame={.width=3,.height=4};
    for (int i=0;i<2;i++) {
        e=&tig_art_cache_entries[i+1]; e->hdr.frames_tbl[0]=&tile_frame; e->pixels_tbl[0]=&tile_pixels[i];
        e->hdr.palette_tbl[0]=e->palette_tbl[0]=&palette;
    }
    CHECK(tig_art_frame_data(actor_id(),&meta)==TIG_OK);
    CHECK(meta.hot_x==-1 && meta.hot_y==1 && meta.offset_x==-2 && meta.offset_y==1);
    world.surface=SDL_CreateSurface(WIDTH,HEIGHT,SDL_PIXELFORMAT_XRGB8888); CHECK(world.surface);
    world.frame=stru_610388; panel.surface=SDL_CreateSurface(2,1,SDL_PIXELFORMAT_XRGB8888); CHECK(panel.surface);
    fill(panel.surface,(TigRect){0,0,2,1},0x802060);
    tig_video_state.surface=SDL_CreateSurfaceFrom(WIDTH,HEIGHT,SDL_PIXELFORMAT_XRGB8888,padded,sizeof(padded[0]));
    CHECK(tig_video_state.surface);
    memset(padded,0xab,sizeof(padded));
    SDL_Surface* output=SDL_CreateSurface(2*WIDTH,2*HEIGHT,SDL_PIXELFORMAT_XRGB8888); CHECK(output);
    SDL_Renderer* r=tig_video_state.renderer=SDL_CreateSoftwareRenderer(output); CHECK(r);
    tig_video_state.texture=SDL_CreateTexture(r,SDL_PIXELFORMAT_XRGB8888,SDL_TEXTUREACCESS_STREAMING,WIDTH,HEIGHT);
    CHECK(tig_video_state.texture && SDL_SetTextureScaleMode(tig_video_state.texture,SDL_SCALEMODE_NEAREST));
    tig_window_screen_rect=stru_610388;
    windows[0]=(TigWindow){.frame=stru_610388,.video_buffer=&world};
    windows[1]=(TigWindow){.frame={0,3,2,1},.video_buffer=&panel};
    tig_window_dirty_rects=tig_rect_node_create(); CHECK(tig_window_dirty_rects); tig_window_dirty_rects->rect=stru_610388;
    bench_start(WIDTH,HEIGHT,0); bench_loop();
    cursor_overlay=cursor;
    GameDrawInfo draw={0}; gamelib_draw_game(&draw); rgb("W",world.surface);
    CHECK(tig_window_display()==TIG_OK);
    if (work_test) {
        SDL_Surface* saved = tig_video_state.surface;
        SDL_Texture* texture = tig_video_state.texture;
        CHECK(tig_window_display()==TIG_OK); // clean, still a full padded upload
        for (int scale=1; scale<=2; ++scale) {
            tig_video_state.surface = SDL_CreateSurface(1720*scale,720*scale,SDL_PIXELFORMAT_XRGB8888);
            tig_video_state.texture = SDL_CreateTexture(r,SDL_PIXELFORMAT_XRGB8888,SDL_TEXTUREACCESS_STREAMING,1720*scale,720*scale);
            CHECK(tig_video_state.surface && tig_video_state.texture);
            CHECK(tig_window_display()==TIG_OK);
            SDL_DestroyTexture(tig_video_state.texture);
            tig_video_state.texture = NULL;
            if (scale==2) CHECK(tig_window_display()==TIG_OK); // real SDL failure, legacy return unchanged
            SDL_DestroySurface(tig_video_state.surface);
        }
        tig_video_state.surface = saved; tig_video_state.texture = texture;
    }
    bench_leave_loop(); bench_stop();
    ObjectNode actor={ACTOR,NULL},wall={WALL,&actor}; sector.objects.heads[0]=&wall;
    static const int points[][2]={{2,1},{2,2},{3,2},{5,0},{3,1}};
    for (int i=0;i<5;i++) {
        int64_t id=OBJ_HANDLE_NULL;
        bool hit = object_pick_at(points[i][0] + (pick_fault && i == 1), points[i][1], &id, 0, classic_pick_exclude, ACTOR);
        CHECK(hit==(id!=OBJ_HANDLE_NULL)); printf("P %d %d\n",i,(int)id);
    }
    AnimRunInfo run={0}; run.params[0].obj=ACTOR; run.flags=0x10;
    for (int tick=0;tick<3;tick++) {
        int before=run.flags;
        bool continuing=sub_42CC80(&run); printf("E %d %d %d %d\n",tick,frame,run.flags,continuing);
        if ((run.flags & ~before) & 4) printf("A %d %d %d\n",tick,ACTOR,4);
    }
    for(int y=0;y<HEIGHT;y++) CHECK(padded[y][WIDTH]==0xabababab && padded[y][WIDTH+1]==0xabababab);
#ifdef ARC_HD_SLICE
    if (!work_test && !pixel_fault && !pick_fault) {
        test_targets();
        test_tactical_resize();
    }
#endif
    tig_rect_exit(); SDL_DestroyTexture(tig_video_state.texture); SDL_DestroyRenderer(r);
    SDL_DestroySurface(output); SDL_DestroySurface(tig_video_state.surface); SDL_DestroySurface(panel.surface);
    SDL_DestroySurface(world.surface); return 0;
}
