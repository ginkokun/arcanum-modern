"""Replay uneven running poses and check follow-camera timing without game data."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
code = r'''
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t Uint64;
static unsigned logs;
static void modern_diagnostic_log_append(const char* path,const char* previous,const char* line)
{
    assert(!strcmp(path,"ArcanumModern/follow-camera.log"));
    assert(!strcmp(previous,"ArcanumModern/follow-camera.previous.log"));
    assert(strstr(line,"moving_frames=60 poses=20 held_frames=1 limited=1"));
    assert(strstr(line,"max_frame_ms=16.67 max_step_px=6"));
    logs++;
}
#include "modern_follow_camera.inc"

static void stride(int hz,int period_ms,bool diagonal,bool walking)
{
    /* Ground displacement varies with the foot touching the ground.
     * Sample the animation clock on render frames, including late poses. */
    const int run[]={30,20,12,10,14,28,20,12,12,12};
    const int walk[]={10,10,8,6,6};
    CameraMotion motion={0};
    int raw=0,pose=0,prev=0;
    double x,y,previous=0;
    int peak=0,held=0;
    for (int i=0;i<3*hz;i++) {
        int ms=i*1000/hz;
        if (ms>=200+pose*period_ms) {
            raw+=walking ? walk[pose%5] : run[pose%10];
            pose++;
        }
        follow_camera_target(&motion,1000000000ULL+i*1000000000ULL/hz,
            -raw,diagonal ? raw/2 : 0,false,&x,&y);
        assert(-x>=previous && -x<=raw && raw+x<=80);
        assert(fabs(y+(diagonal ? x/2 : 0))<0.001);
        int step=(int)llround(-x)-prev;
        if (ms>=650) {
            if (step==0) held++;
            if (step>peak) peak=step;
            if (hz==60 && period_ms==53) assert(step>=4 && step<=7);
        }
        prev=(int)llround(-x);
        previous=-x;
    }
    assert(!held && peak<=ceil((walking?8.0:17.0)*1000/period_ms/hz*1.6));
    for (int i=0;i<12;i++)
        follow_camera_target(&motion,4000000000ULL+i*16000000ULL,-raw,diagonal ? raw/2 : 0,false,&x,&y);
    assert(x==-raw && y==(diagonal ? raw/2 : 0));
}

int main(void)
{
    stride(60,53,false,false);
    stride(60,53,true,false);
    stride(120,53,true,false);
    stride(60,32,false,false);
    stride(60,80,true,true);
    CameraMotion m={0};
    double x,y;
    follow_camera_target(&m,1000000000,0,0,false,&x,&y);
    follow_camera_target(&m,1050000000,24,0,false,&x,&y);
    follow_camera_target(&m,1100000000,0,10,false,&x,&y);
    assert(x>0 && x<24 && y==0);
    double turn=x;
    follow_camera_target(&m,1120000000,0,10,false,&x,&y);
    assert(x<turn && x>=0 && y>0 && y<=10);
    follow_camera_target(&m,1130000000,200,40,false,&x,&y);
    assert(x==200 && y==40);
    follow_camera_target(&m,1150000000,210,40,false,&x,&y);
    follow_camera_target(&m,1600000000,215,42,false,&x,&y);
    assert(x==215 && y==42);
    for (Uint64 i=1;i<=120;i++)
        follow_camera_log(1000000000+i*1000000000/60,1000000000+(i-1)*1000000000/60,
            i%3==0,i%60==0 ? 0 : -6,0,8,0,i%60==0);
    assert(logs==2);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "follow-camera"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-I", str(root / "source/src/ui"), "-x", "c", "-", "-lm",
                    "-o", str(exe)], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print("PASS: follow-camera stride pacing, turns, stops, jumps and bounded diagnostics")

# Exercise the real edge rule, follow tick and scroll path together. The
# reference is the original location_origin_scroll before the shared predicate.
location = (root / "source/src/game/location.c").read_text()
scroll = (root / "source/src/game/scroll.c").read_text()
ui = (root / "source/src/ui/modern_ui.c").read_text()
edge_code = r'''
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t Uint64;
#define VIEW_TYPE_ISOMETRIC 0
#define LOCATION_MAKE(x,y) ((x)|((y)<<32))
#define OBJ_F_LOCATION 1
#define OBJ_F_OFFSET_X 2
#define OBJ_F_OFFSET_Y 3
#define SDL_clamp(x,lo,hi) ((x)<(lo)?(lo):((x)>(hi)?(hi):(x)))
typedef struct TigRect { int x,y,width,height; } TigRect;
static TigRect location_iso_content_rect={0,0,1280,720}, scroll_iso_content_rect={0,0,1280,720};
static struct { int type,zoom; } location_view_options={0,1};
static bool location_editor;
static int64_t location_origin_x=1760, location_origin_y=-900;
static int64_t location_screen_center_x=640, location_screen_center_y=360;
static int64_t location_limit_x=64, location_limit_y=64, qword_5FC2D8=1280;
static uint64_t map_gen=1, ticks=1000000000;
static int width=1280,height=720,active=1,actor_id=1;
static int64_t actor_x=1760,actor_y=-900;
static int draws,invalidates,shifts,notifications,listeners;
static struct { void (*draw_func)(void); void (*invalidate_rect_func)(TigRect*); int iso_window_handle; bool editor; } scroll_init_info;
static int64_t scroll_origin=-1;
static void draw(void){draws++;}
static void invalidate(TigRect* r){(void)r;invalidates++;}
static void iso_invalidate_rect(TigRect* r){(void)r;invalidates++;}
static void tig_window_scroll(int h,int x,int y){(void)h;(void)x;(void)y;shifts++;}
static void tc_scroll(int x,int y){(void)x;(void)y;notifications++;}
static void gsound_listener_set(int64_t loc){(void)loc;listeners++;}
static int hrp_iso_window_width_get(void){return width;}
static int hrp_iso_window_height_get(void){return height;}
static Uint64 SDL_GetTicksNS(void){return ticks;}
static Uint64 SDL_GetTicks(void){return ticks/1000000;}
static struct {bool active;} gamepad;
typedef struct { TigRect rect; } TigWindowData;
typedef struct { int window_handle; TigRect window_rect,content_rect; } GameResizeInfo;
typedef struct SDL_Renderer {int unused;} SDL_Renderer;
#define TIG_OK 0
#define PC_LENS_MODE_PASSTHROUGH 1
#define OBJ_HANDLE_NULL 0
static int dword_64C52C,intgame_pc_lens_mode;
static TigRect intgame_pc_lens_dst_rect;
static int tig_window_data(int h,TigWindowData* d){(void)h;d->rect=(TigRect){0,0,width,height};return TIG_OK;}
static int tig_window_resize_world(int h,int w,int ht){(void)h;width=w;height=ht;return TIG_OK;}
static void gamelib_resize(GameResizeInfo* r){
    location_iso_content_rect=scroll_iso_content_rect=r->content_rect;
    location_screen_center_x=width/2;location_screen_center_y=height/2;
}
static void target_resize(GameResizeInfo* r){(void)r;}
static void iso_resize(GameResizeInfo* r){(void)r;}
static void sub_558130(TigRect* r){(void)r;}
static void combat_ui_resize(GameResizeInfo* r){(void)r;}
static void follower_ui_resize(GameResizeInfo* r){(void)r;}
static bool tig_window_is_hidden(int h){(void)h;return false;}
static void follower_ui_hide(void){}
static void object_hover_obj_set(int64_t obj){(void)obj;}
static int tig_video_renderer_get(SDL_Renderer** r){(void)r;return -1;}
static void SDL_GetMouseState(float* x,float* y){*x=*y=0;}
static bool SDL_RenderCoordinatesFromWindow(SDL_Renderer* r,float x,float y,float* rx,float* ry){(void)r;*rx=x;*ry=y;return true;}
static void tig_mouse_set_position(int x,int y){(void)x;(void)y;}
static void modern_pad_log(const char* label,int x,int y){(void)label;(void)x;(void)y;}
static void modern_diagnostic_log_append(const char*a,const char*b,const char*c){(void)a;(void)b;(void)c;}
static bool modern_follow_camera_active(void){return active;}
static int64_t follow_control_actor(void){return actor_id;}
static bool obj_handle_is_valid(int64_t a){return a!=0;}
static void object_get_rect(int64_t a,int flags,TigRect* r){(void)a;(void)flags;*r=(TigRect){0};}
static int64_t obj_field_int64_get(int64_t a,int field){(void)a;(void)field;return 0;}
static int obj_field_int32_get(int64_t a,int field){(void)a;(void)field;return 0;}
static void location_calc_dist_from_screen_center(int64_t loc,int64_t* x,int64_t* y){
    (void)loc;*x=actor_x-640+width/2-location_origin_x;*y=actor_y-360+height/2-location_origin_y;
}
static void location_origin_get(int64_t* x,int64_t* y){*x=location_origin_x;*y=location_origin_y;}
static uint64_t location_map_generation_get(void){return map_gen;}
#define BENCH_BEGIN(name,stage) ((void)0)
#define BENCH_END(name) ((void)0)
#define BENCH_DO(stage,call) call
'''
edge_code += location[location.index("bool location_at("):location.index("// 0x4B8940")]
edge_code += location[location.index("bool location_origin_can_scroll("):location.index("// 0x4B8CE0")]
edge_code += scroll[scroll.index("static void scroll_by_impl("):scroll.index("/**\n * Shortens a step along one axis")]
edge_code += (root / "source/src/ui/modern_follow_camera.inc").read_text()
edge_code += ui[ui.index("typedef struct FollowEdgeState"):ui.index("static void world_zoom_log")]
intgame = (root / "source/src/ui/intgame.c").read_text()
edge_code += intgame[intgame.index("bool modern_world_resize("):intgame.index("/* Read-only previews:")]
edge_code += r'''
/* Frozen baseline edge check: it operates on the reference origin, independent
 * of the modified predicate and the rendered camera. */
static void reference_scroll(int64_t dx,int64_t dy)
{
    int64_t tmp;
    if (!location_editor && location_view_options.type == VIEW_TYPE_ISOMETRIC) {
        if (dx + location_origin_x > location_screen_center_x) {
            if (dy + location_origin_y + qword_5FC2D8 > location_screen_center_y) {
                if (!location_at(-dx, -dy, &tmp)) return;
                if (!location_at(-dx, location_iso_content_rect.height-dy, &tmp)) return;
            }
        } else {
            if (dy + location_origin_y + qword_5FC2D8 > location_screen_center_y) {
                if (!location_at(location_iso_content_rect.width-dx, -dy, &tmp)) return;
                if (!location_at(location_iso_content_rect.width-dx, location_iso_content_rect.height-dy, &tmp)) return;
            }
        }
    }
    location_origin_x += dx; location_origin_y += dy;
}
static void tick(void){modern_follow_camera_tick();ticks+=16000000;}
/* Where the hero is drawn on the ground, whatever the view does. */
static int64_t ground_x(void){return actor_x-follow_render_dx;}
static int64_t ground_y(void){return actor_y-follow_render_dy;}
static void reset(int64_t x,int64_t y){
    active=0;tick();active=1;map_gen++;actor_id++;
    location_origin_x=actor_x=x;location_origin_y=actor_y=y;
    width=1280;height=720;location_iso_content_rect=(TigRect){0,0,width,height};
    scroll_iso_content_rect=location_iso_content_rect;
    location_screen_center_x=width/2;location_screen_center_y=height/2;
    tick();
}
static void resize_world(int w,int h,int dx,int dy){
    int old_w=width,old_h=height;
    assert(modern_world_resize(w,h,0.25f,0.25f));
    assert(dx==(int)(w*0.25f)-(int)(old_w*0.25f));
    assert(dy==(int)(h*0.25f)-(int)(old_h*0.25f));
}
int main(void){
    scroll_init_info.draw_func=draw;scroll_init_info.invalidate_rect_func=invalidate;
    reset(1760,-900);
    int64_t ref_x=1760,ref_y=-900,prev_x=location_origin_x,prev_y=location_origin_y;
    const int64_t poses[][2]={{1760,-900},{1780,-900},{1800,-900},{1820,-900},{1840,-900},{1860,-910},{1880,-920}};
    /* Negative control: replay the same poses with the original motion and
       original scroll. The reference must actually demonstrate the defect. */
    CameraMotion old={0}; double bx,by; int64_t old_x=1760,old_y=-900,max_old=0;
    for (unsigned p=0;p<sizeof(poses)/sizeof(poses[0]);p++) {
        for (int i=0;i<16;i++) {
            Uint64 t=1000000000ULL+(p*16+i)*16000000ULL;
            follow_camera_target(&old,t,poses[p][0]-640,poses[p][1]-360,false,&bx,&by);
            location_origin_x=old_x;location_origin_y=old_y;
            reference_scroll(llround(bx)+640-old_x,llround(by)+360-old_y);
            int64_t distance=llabs(location_origin_x-old_x);
            if(distance>max_old)max_old=distance;
            old_x=location_origin_x;old_y=location_origin_y;
        }
    }
    assert(max_old>40 && max_old<1280);
    location_origin_x=prev_x;location_origin_y=prev_y;
    bool refused=false,glided=false,trailed=false;
    int64_t ground_px=ground_x(),ground_py=ground_y();
    for (unsigned p=0;p<sizeof(poses)/sizeof(poses[0]);p++) {
        actor_x=poses[p][0];actor_y=poses[p][1];
        int64_t actual_x=location_origin_x,actual_y=location_origin_y;
        location_origin_x=ref_x;location_origin_y=ref_y;
        reference_scroll(actor_x-ref_x,actor_y-ref_y);
        if (location_origin_x!=actor_x || location_origin_y!=actor_y) refused=true;
        ref_x=location_origin_x;ref_y=location_origin_y;
        location_origin_x=actual_x;location_origin_y=actual_y;
        for(int i=0;i<16;i++){
            tick();int64_t dx=location_origin_x-prev_x,dy=location_origin_y-prev_y;
            assert(llabs(dx)<20 && llabs(dy)<20);
            if (!location_origin_can_scroll(0,0)) glided=true;
            /* One pose is up to 20 pixels; the hero never adds a jump of his own. */
            assert(llabs(ground_x()-ground_px)<=24 && llabs(ground_y()-ground_py)<=24);
            ground_px=ground_x();ground_py=ground_y();
            if (refused && follow_render_dx) trailed=true;
            prev_x=location_origin_x;prev_y=location_origin_y;
        }
    }
    for(int i=0;i<30;i++)tick();
    assert(refused && glided && trailed && !follow_render_dx && !follow_render_dy);
    assert(location_origin_x==ref_x && location_origin_y==ref_y);
    assert(shifts && draws && invalidates && notifications && listeners);

    /* Both raw endpoints are accepted, but their interpolated path is not. */
    reset(1800,-900);
    assert(location_origin_can_scroll(40,-20));
    assert(!location_origin_can_scroll(7,-3));
    actor_x=1840;actor_y=-920;
    bool crossed=false;
    for(int i=0;i<30;i++) {
        int64_t x=location_origin_x,y=location_origin_y;tick();
        assert(llabs(location_origin_x-x)<20 && llabs(location_origin_y-y)<20);
        if (!location_origin_can_scroll(0,0)) crossed=true;
    }
    assert(crossed && location_origin_x==1840 && location_origin_y==-920);

    /* Refusal followed by a turn retains the last accepted target, without an
       artificial render offset for the hero. */
    reset(1760,-900); actor_x=1820;
    for(int i=0;i<20;i++)tick();
    assert(follow_edge.refused && follow_render_dx==0 && follow_render_dy==0);
    actor_x=1810; for(int i=0;i<20;i++)tick();
    assert(follow_edge.refused && follow_render_dx==0);

    /* An external view move and a map generation change discard old targets. */
    location_origin_reframe(-100,-100);actor_x=location_origin_x;actor_y=location_origin_y;tick();
    assert(follow_edge.goal_x==actor_x-width/2 && follow_edge.goal_y==actor_y-height/2);
    map_gen++; location_origin_x=actor_x=1760;location_origin_y=actor_y=-900;tick();
    assert(follow_edge.map_generation==map_gen);

    /* The same coordinates on another map, or another actor, are a new start. */
    for(int kind=0;kind<2;kind++) {
        reset(1760,-900);actor_x=1820;for(int i=0;i<20;i++)tick();
        assert(follow_edge.refused && follow_edge.goal_x!=actor_x-640);
        int64_t held_x=location_origin_x,held_y=location_origin_y;
        actor_x=1860;actor_y=-910;tick();
        for(int i=0;i<60 && location_origin_can_scroll(0,0);i++){actor_x=1880;actor_y=-920;tick();}
        assert(!location_origin_can_scroll(0,0));
        int64_t mid_x=location_origin_x,mid_y=location_origin_y;
        assert(mid_x!=held_x || mid_y!=held_y);
        if(kind==0){map_gen++;active=0;tick();}
        else {location_origin_reframe(3,0);mid_x+=3;active=0;tick();}
        /* Switching off after the view was replaced must not restore it. */
        assert(location_origin_x==mid_x && location_origin_y==mid_y);
    }
    for(int kind=0;kind<2;kind++) {
        reset(1760,-900);actor_x=1820;for(int i=0;i<20;i++)tick();
        int64_t refused_goal=follow_edge.goal_x;
        assert(follow_edge.refused);
        location_origin_reframe(kind?-5:0,0);
        if(!kind)map_gen++;
        tick();
        assert(follow_edge.refused && follow_edge.goal_x==refused_goal-(kind?5:0));
        assert(follow_edge.origin_x==location_origin_x && follow_edge.map_generation==map_gen);
    }

    /* A jump during the return is immediate. */
    reset(1760,-900);actor_x=1820;for(int i=0;i<20;i++)tick();
    actor_x=1860;actor_y=-910;tick();actor_x=1880;actor_y=-920;
    for(int i=0;i<60 && !follow_edge.recovering;i++)tick();
    assert(follow_edge.recovering);
    actor_x=2160;actor_y=-1000;tick();
    assert(!follow_edge.recovering && location_origin_x==2160 && location_origin_y==-1000);

    /* A different actor and an ordinary external scroll take ownership of the
       view; neither may resurrect the previous target. */
    actor_id++; actor_x=location_origin_x; actor_y=location_origin_y;tick();
    assert(follow_edge.actor==actor_id && follow_edge.goal_x==actor_x-width/2);
    int64_t before_manual=location_origin_x;
    scroll_by(8,0);assert(location_origin_x==before_manual+8);
    actor_x=location_origin_x;actor_y=location_origin_y;tick();
    assert(follow_edge.goal_x==actor_x-width/2);

    /* An ordinary large actor jump keeps the existing immediate behavior. */
    reset(1760,-920);actor_x=2160;actor_y=-1000;tick();
    assert(location_origin_x==2160 && location_origin_y==-1000);

    /* Resize follows the real anchor delta rather than assuming a centred zoom. */
    resize_world(1200,680,-20,-10);tick();
    assert(follow_edge.goal_x==actor_x-640 && follow_edge.goal_y==actor_y-360);
    assert(location_origin_x==actor_x-640+600 && location_origin_y==actor_y-360+340);
    /* An off-centre wheel notch recentres in the same tick, without a drift. */
    assert(modern_world_resize(1143,643,0.2f,0.8f));tick();
    for(int i=0;i<10;i++) {
        assert(location_origin_x==actor_x-640+1143/2 && location_origin_y==actor_y-360+643/2);
        assert(!follow_render_dx && !follow_render_dy);
        tick();
    }

    /* A notch while the view is refused keeps the anchored place, as the
       original camera did, whether or not the return had started. */
    for(int moving=0;moving<2;moving++) {
        reset(1760,-900);actor_x=moving?1790:1820;for(int i=0;i<(moving?2:40);i++)tick();
        assert(follow_edge.refused==!moving);
        assert(modern_world_resize(1400,787,0.0f,1.0f));
        int64_t goal_x=follow_edge.goal_x+width/2,goal_y=follow_edge.goal_y+height/2;
        assert(moving || (location_origin_x==goal_x && location_origin_y==goal_y));
        for(int i=0;i<40;i++) {
            int64_t x=location_origin_x,y=location_origin_y;tick();
            assert(follow_edge.refused);
            assert(llabs(location_origin_x-x)<=24 && llabs(location_origin_y-y)<=24);
            assert(moving || (location_origin_x==x && location_origin_y==y));
        }
        assert(location_origin_x==goal_x && location_origin_y==goal_y);
    }

    /* A notch that itself takes the view off a resting hero moves neither the
       view nor him, on whichever side the pointer is. */
    for(int side=0;side<2;side++) {
        reset(1760,-900);for(int i=0;i<10;i++)tick();
        assert(!follow_edge.refused && modern_world_resize(1434,807,side?0.9f:0.1f,0.5f));
        int64_t rest_x=location_origin_x,rest_y=location_origin_y;
        for(int i=0;i<30;i++) {
            tick();
            assert(follow_edge.refused && location_origin_x==rest_x && location_origin_y==rest_y);
            assert(ground_x()==actor_x && ground_y()==actor_y);
        }
    }

    /* Disable while on the refused stretch returns to the accepted place. */
    reset(1760,-900);actor_x=1820;for(int i=0;i<20;i++)tick();
    actor_x=1860;actor_y=-910;tick();
    actor_x=1880;actor_y=-920;
    for(int i=0;i<60 && location_origin_can_scroll(0,0);i++)tick();
    assert(!location_origin_can_scroll(0,0));
    active=0;tick();assert(location_origin_can_scroll(0,0));

    /* A real off-centre zoom may make the stored place fail the new rule.
       On exit retain the same zoom-adjusted place as the original camera. */
    reset(1760,-900);actor_x=1820;for(int i=0;i<20;i++)tick();
    actor_x=1860;actor_y=-910;tick();actor_x=1880;actor_y=-920;
    for(int i=0;i<60 && location_origin_can_scroll(0,0);i++)tick();
    assert(!location_origin_can_scroll(0,0));
    assert(modern_world_resize(800,400,0.0f,0.0f));
    int64_t end_x=follow_edge.goal_x+width/2,end_y=follow_edge.goal_y+height/2;
    assert(!location_origin_can_scroll(end_x-location_origin_x,end_y-location_origin_y));
    active=0;tick();assert(location_origin_x==end_x && location_origin_y==end_y);
    const int dirs[8][2]={{0,-8},{8,-8},{8,0},{8,8},{0,8},{-8,8},{-8,0},{-8,-8}};
    for(int i=0;i<8;i++) {
        location_origin_x=end_x;location_origin_y=end_y;
        reference_scroll(dirs[i][0],dirs[i][1]);
        int64_t want_x=location_origin_x,want_y=location_origin_y;
        location_origin_x=end_x;location_origin_y=end_y;
        scroll_by(dirs[i][0],dirs[i][1]);
        assert(location_origin_x==want_x && location_origin_y==want_y);
    }
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "follow-edge"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-x", "c", "-", "-lm", "-o", str(exe)],
                   input=edge_code, text=True, check=True)
    subprocess.run([exe], check=True)
print("PASS: follow edge return, baseline destination, scrolling effects and state changes")
