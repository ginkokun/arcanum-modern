#!/usr/bin/env python3
"""Check real wheel routing, bounds and resize transitions with a simulated display."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text()
start = source.index('static int zoom_base_width,zoom_base_height;')
state_end = source.index('bool modern_follow_camera_active(void)', start)
sync_start = source.index('static float world_zoom_clamp(float zoom)', state_end)
end = source.index('void modern_ui_menu_tick(void)', start)
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define SDL_EVENT_MOUSE_WHEEL 1
#define SDL_MOUSEWHEEL_FLIPPED 1
#define SDL_BUTTON_LMASK 1
#define SDL_BUTTON_RMASK 2
#define SDL_BUTTON_MMASK 4
#define INTGAME_MODE_MAIN 0
#define INTGAME_MODE_SPELL 1
#define INTGAME_MODE_SKILL 2
#define INTGAME_MODE_ITEM 3
#define SDL_Log(...) ((void)0)
#define world_zoom_log(...) ((void)0)
typedef struct {int type;struct {float mouse_x,mouse_y,y;int direction;} wheel;} SDL_Event;
static bool enabled=true,in_game=true,journal,menu,compact,fail_resize;
static int panel;
static int mode,buttons,logical_w=1920,logical_h=1080,window_w=1920,window_h=1080,resizes,resize_attempts;
static float canvas_w=1600,canvas_h=900,origin_x,origin_y;
static void *window=(void*)1,*renderer;
static bool visible(void){return enabled && in_game;}
static bool mainmenu_ui_is_active(void){return menu;}
static int native_panel(void){return panel;}
static bool intgame_is_compact_interface(void){return compact;}
static int intgame_mode_get(void){return mode;}
static int hrp_iso_window_width_get(void){return logical_w;}
static int hrp_iso_window_height_get(void){return logical_h;}
static bool SDL_GetWindowSize(void* win,int* w,int* h){(void)win;*w=window_w;*h=window_h;return true;}
static bool SDL_GetRenderOutputSize(void* r,int* w,int* h){return SDL_GetWindowSize(r,w,h);}
static unsigned SDL_GetMouseState(float* x,float* y){(void)x;(void)y;return buttons;}
static bool SDL_RenderCoordinatesFromWindow(void* r,float x,float y,float* rx,float* ry){
    (void)r;float scale=fminf((float)window_w/logical_w,(float)window_h/logical_h);
    *rx=(x-(window_w-logical_w*scale)/2)/scale;
    *ry=(y-(window_h-logical_h*scale)/2)/scale;return true;
}
static bool hud_region(float x,float y){(void)x;return y<70 || y>770;}
static int settles;
static void tig_video_hd_settle(void){++settles;}
static bool modern_world_resize(int w,int h,float ax,float ay){
    resize_attempts++;
    if(fail_resize)return false;
    assert(w>=800 && h>=600 && w<=4096 && h<=4096);
    origin_x+=(int)((w-logical_w)*ax);origin_y+=(int)((h-logical_h)*ay);
    logical_w=w;logical_h=h;resizes++;return true;
}
''' + source[start:state_end] + source[sync_start:end] + r'''
static void reset_zoom(int w,int h){
    window_w=w;window_h=h;zoom_factor=1;zoom_started=false;zoom_pending=false;
    zoom_failed_width=zoom_failed_height=0;
    world_zoom_sync();
}

static void test_display_roundtrips(void){
    const int displays[][3]={
        {1920,1080,1280}, {2560,1440,1280}, {2560,1600,1152},
        {3840,2160,1280}, {3440,1440,1720}, {1920,1200,1152},
    };
    for(unsigned i=0;i<sizeof displays/sizeof displays[0];i++){
        const int w=displays[i][0],h=displays[i][1];
        for(int steps=-2;steps<=2;steps+=2){
            reset_zoom(w,h);
            assert(logical_w==displays[i][2] && logical_h==720);
            SDL_Event e={.type=1,.wheel={w/2.0f,h/2.0f,steps>0?1:-1,0}};
            for(int j=0;j<abs(steps);j++){
                assert(world_zoom_event(&e));
                world_zoom_sync();
            }
            const float selected=zoom_factor, before=world_zoom;
            const int bw=logical_w,bh=logical_h;
            assert(steps==0 ? selected==1 : (steps<0 ? selected<1 : selected>1));
            window_w=1280;window_h=720;world_zoom_sync();
            assert(zoom_factor==selected && world_zoom<=1.2f && logical_h>=600);
            window_w=w;window_h=h;world_zoom_sync();
            assert(zoom_factor==selected && world_zoom==before && logical_w==bw && logical_h==bh);
        }
    }

    reset_zoom(1280,720);
    assert(logical_w==1280 && logical_h==720 && world_zoom==1);
    settles=0;
    window_w=3440;window_h=1440;world_zoom_sync();
    assert(!settles); /* Only the player's own zoom waits for HD. */
    assert(logical_w==1720 && logical_h==720 && world_zoom==2 && zoom_factor==1);

    /* At the smaller output the .5x minimum is stricter in relative terms.
     * Wheel input starts at that visible clamp, not at the latent preference. */
    SDL_Event e={.type=1,.wheel={1720,720,-7,0}};
    assert(world_zoom_event(&e));world_zoom_sync();
#ifdef ARC_HD_SLICE
    assert(settles==1);
#endif
    float selected=zoom_factor;
    assert(selected>.42f && selected<.5f);
    window_w=1280;window_h=720;world_zoom_sync();
    assert(world_zoom==.5f && zoom_factor==selected);
    e.wheel.mouse_x=640;e.wheel.mouse_y=360;e.wheel.y=-1;
    assert(world_zoom_event(&e));world_zoom_sync();
    assert(world_zoom==.5f && zoom_factor==selected);
    e.wheel.y=1;
    assert(world_zoom_event(&e));world_zoom_sync();
    assert(fabsf(world_zoom-.5f*1.12f)<.00001f);
    window_w=3440;window_h=1440;world_zoom_sync();
    assert(fabsf(world_zoom-2.0f*.5f*1.12f)<.00001f);

    /* A failed display-driven allocation keeps the preference and reports
     * the visible raster. Repeated syncs must not retry the same allocation. */
    reset_zoom(3440,1440);
    fail_resize=true;window_w=1280;window_h=720;
    int calls=resize_attempts;
    world_zoom_sync();world_zoom_sync();
    assert(zoom_factor==1 && logical_w==1720 && logical_h==720 && resize_attempts==calls+1);
    fail_resize=false;window_w=3440;window_h=1440;world_zoom_sync();
    assert(world_zoom==2 && zoom_factor==1 && logical_w==1720 && logical_h==720);
    puts("PASS: six dock/undock roundtrips with default and wheel zoom, visible clamp, and failed preview");
}
static void test_failed_aspect_wheel(void){
    /* 1280x720 retained on 3440x1440 is letterboxed at 2x, not 2.6875x. */
    reset_zoom(1920,1080);
    fail_resize=true;window_w=3440;window_h=1440;world_zoom_sync();
    assert(world_zoom==2 && zoom_factor==1 && logical_w==1280 && logical_h==720);
    SDL_Event e={.type=1,.wheel={1720,720,0,0}};
    int calls=resize_attempts;
    assert(world_zoom_event(&e) && !zoom_pending);
    world_zoom_sync();
    assert(world_zoom==2 && zoom_factor==1 && resize_attempts==calls);
    fail_resize=false;e.wheel.y=-1;
    assert(world_zoom_event(&e));world_zoom_sync();
    assert(fabsf(world_zoom-2.0f/1.12f)<.00001f && logical_w==1926 && logical_h==806);

    /* A real allowed raster can be retained below the new minimum. */
    reset_zoom(3440,1440);
    e.wheel.y=-6;assert(world_zoom_event(&e));world_zoom_sync();
    const float selected=zoom_factor;
    const int rw=logical_w,rh=logical_h;
    fail_resize=true;window_w=1280;window_h=720;world_zoom_sync();
    const float fit=fminf(1280.0f/rw,720.0f/rh);
    assert(fit<.5f && world_zoom==fit && zoom_factor==selected);
    e.wheel.mouse_x=640;e.wheel.mouse_y=360;e.wheel.y=-1;
    calls=resize_attempts;
    assert(world_zoom_event(&e) && !zoom_pending);
    world_zoom_sync();
    assert(world_zoom==fit && zoom_factor==selected && resize_attempts==calls);
    fail_resize=false;e.wheel.y=1;
    assert(world_zoom_event(&e));world_zoom_sync();
    assert(world_zoom==.5f && logical_w==2560 && logical_h==1440);

    /* Inject a retained raster below today's minimum dimensions to exercise
     * the symmetric case: the visible zoom is above the allowed maximum. */
    reset_zoom(1920,1080);
    logical_w=800;logical_h=500;
    fail_resize=true;window_w=1280;window_h=720;world_zoom_sync();
    assert(world_zoom==1.44f && zoom_factor==1);
    calls=resize_attempts;
    assert(world_zoom_event(&e) && !zoom_pending);
    world_zoom_sync();
    assert(world_zoom==1.44f && zoom_factor==1 && resize_attempts==calls);
    fail_resize=false;e.wheel.y=-1;
    assert(world_zoom_event(&e));world_zoom_sync();
    assert(world_zoom==1.2f && logical_w==1067 && logical_h==600);
    puts("PASS: failed cross-aspect resize fits both axes; wheel directions and zero delta do not reverse or retry");
}
int main(void){
    in_game=false;world_zoom_sync();assert(resizes==0 && !zoom_started);
    in_game=true;world_zoom_sync();assert(resizes==1 && logical_w==1280 && logical_h==720);
    assert(world_zoom==1.5f && !zoom_pending);
    origin_x=origin_y=0;
    SDL_Event e={.type=1,.wheel={1200,650,-1,0}};
    assert(world_zoom_event(&e));assert(zoom_pending && fabsf(world_zoom-1.5f/1.12f)<.001);
    assert(fabsf(zoom_anchor_x-1200.0f/1920)<.001);
    int before_w=logical_w,before_h=logical_h;
    world_zoom_sync();assert(resizes==2 && logical_w>before_w && logical_h>before_h);
    /* Cursor anchor stays on the same world pixel, within integer rounding. */
    assert(fabsf((logical_w-before_w)*zoom_anchor_x-origin_x)<=1);
    assert(fabsf((logical_h-before_h)*zoom_anchor_y-origin_y)<=1);
    for(int i=0;i<40;i++)world_zoom_event(&e);
    world_zoom_sync();assert(logical_w==3840 && logical_h==2160 && world_zoom==.5f);
    int calls=resizes;world_zoom_sync();assert(resizes==calls);
    /* Modal windows block wheel input without changing the camera scale.
     * Their first exposed world frame must match all subsequent frames. */
    menu=true;assert(!world_zoom_event(&e));world_zoom_sync();assert(logical_w==3840&&resizes==calls);
    menu=false;world_zoom_sync();assert(logical_w==3840&&resizes==calls);
    for(panel=1;panel<=9;panel++) {
        assert(!world_zoom_event(&e));world_zoom_sync();assert(logical_w==3840&&resizes==calls);
    }
    panel=0;journal=true;assert(!world_zoom_event(&e));world_zoom_sync();
    assert(logical_w==3840&&resizes==calls);journal=false;
    mode=20;assert(!world_zoom_event(&e));world_zoom_sync(); /* Dialogue or another modal mode. */
    assert(logical_w==3840&&resizes==calls);mode=INTGAME_MODE_MAIN;
    for(int frame=0;frame<3;frame++){world_zoom_sync();assert(logical_w==3840&&resizes==calls);}
    /* Opening a native selector, then targeting a skill/spell/item retains zoom. */
    calls=resizes;panel=5;world_zoom_sync();
    assert(logical_w==3840&&resizes==calls&&!world_zoom_event(&e));
    panel=0;
    for(mode=INTGAME_MODE_SPELL;mode<=INTGAME_MODE_ITEM;mode++){
        world_zoom_sync();assert(logical_w==3840&&resizes==calls);
        assert(world_zoom_event(&e));world_zoom_sync();assert(logical_w==3840);
    }
    mode=INTGAME_MODE_MAIN;world_zoom_sync();assert(logical_w==3840);
    enabled=false;world_zoom_sync();assert(logical_w==1920 && !world_zoom_event(&e));
    enabled=true;world_zoom_sync();assert(logical_w==3840);
    compact=true;world_zoom_sync();assert(logical_w==1920&&!world_zoom_event(&e));
    compact=false;world_zoom_sync();assert(logical_w==3840);
    e.wheel.y=1;
    for(int i=0;i<40;i++)world_zoom_event(&e);
    world_zoom_sync();assert(logical_h==600 && fabsf(world_zoom-1.8f)<.001);
    calls=resizes;menu=true;world_zoom_sync();menu=false;world_zoom_sync();
    assert(logical_h==600&&resizes==calls); /* The same guarantee while zoomed in. */
    float saved=world_zoom;e.wheel.mouse_y=1040;world_zoom_event(&e);assert(world_zoom==saved);
    e.wheel.mouse_y=650;buttons=1;world_zoom_event(&e);assert(world_zoom==saved);buttons=0;
    e.wheel.direction=1;world_zoom_event(&e);assert(world_zoom<saved);world_zoom_sync();
    saved=world_zoom;e.wheel.direction=0;e.wheel.y=-.25f;world_zoom_event(&e);
    assert(world_zoom<saved && world_zoom>saved/1.12f);world_zoom_sync();
    /* Pillarboxing: derive anchors from the actual world viewport. */
    window_w=2560;window_h=1080;e.wheel.mouse_x=640;e.wheel.mouse_y=540;
    world_zoom_event(&e);assert(fabsf(zoom_anchor_x-1.0f/6)<.002);
    world_zoom_sync();saved=world_zoom;e.wheel.mouse_x=20;world_zoom_event(&e);assert(world_zoom<saved);
    /* Failed allocation keeps the current world, rather than a false zoom state. */
    e.wheel.mouse_x=1280;world_zoom_event(&e);fail_resize=true;world_zoom_sync();
    assert(fabsf(world_zoom-(float)zoom_base_width/logical_w)<.001 && !zoom_pending);
    puts("PASS: wheel direction, fractional steps, limits, cursor anchor, letterboxing, modal/F9 restore and allocation failure");
    fail_resize=false;
    test_display_roundtrips();
    test_failed_aspect_wheel();
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-zoom-test-') as directory:
    c = Path(directory) / 'test.c'
    exe = Path(directory) / 'test'
    c.write_text(code)
    for flags in ([], ['-DARC_HD_SLICE']):
        subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra',
                        *flags, str(c), '-lm', '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
