from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text()
start = source.index('static float world_zoom_clamp(float zoom)')
end = source.index('\nstatic bool world_zoom_event', start)
code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include "game/highres_config.h"
#define world_zoom_log(...) ((void)0)
static int zoom_base_width, zoom_base_height, zoom_failed_width, zoom_failed_height, actual_w=800, actual_h=600;
static int output_w=1728, output_h=1084, calls;
static float world_zoom=1, zoom_factor=1, zoom_anchor_x=.5f, zoom_anchor_y=.5f;
static bool zoom_pending, zoom_started, enabled=true, in_game=true;
static void *window=(void*)1, *renderer=(void*)2;
static int density=1;
static bool SDL_GetWindowSize(void* w,int* x,int* y){*x=output_w/density;*y=output_h/density;return true;}
static bool SDL_GetRenderOutputSize(void* r,int* x,int* y){*x=output_w;*y=output_h;return true;}
#define SDL_Log(...) ((void)0)
#define world_zoom_log(...) ((void)0)
static int hrp_iso_window_width_get(void){return actual_w;}
static int hrp_iso_window_height_get(void){return actual_h;}
static bool intgame_is_compact_interface(void){return false;}
static bool modern_world_resize(int w,int h,float x,float y){
    assert(w>=800 && h>=600 && w<=4096 && h<=4096);
    actual_w=w;actual_h=h;calls++;return true;
}
''' + source[start:end] + r'''
int main(void){
    FILE* f=fopen("modern-ui/graphics.ini","w");
    fputs("Mode=0\nWidth=1728\nHeight=1084\n",f);fclose(f);
    highres_config_load();
    const HighResConfig* c=highres_config_get();
    assert(c->loaded && c->width==1728 && c->height==1084 && c->windowed);
    f=fopen("HighRes/config.ini","w");fputs("Width=800\nHeight=600\n",f);fclose(f);
    highres_config_load();assert(c->width==1728 && c->height==1084);
    remove("modern-ui/graphics.ini");highres_config_load();assert(!c->loaded);
    world_zoom_sync();assert(actual_w==1148 && actual_h==720);
    world_zoom_sync();assert(calls==1);
    zoom_factor=.8f/(1084.0f/720.0f);world_zoom_sync();assert(actual_w==2160 && actual_h==1355);
    /* Preserve world height (1355), not the old effective zoom (.8). */
    output_w=1920;output_h=1080;world_zoom_sync();assert(actual_w==2409 && actual_h==1355);
    enabled=false;world_zoom_sync();assert(actual_w==1920 && actual_h==1080);
    output_w=800;output_h=500;world_zoom_sync();assert(actual_w==960 && actual_h==600);
    output_w=0;output_h=0;world_zoom_sync();assert(actual_w==960 && actual_h==600);
    output_w=7680;output_h=4320;enabled=true;zoom_factor=.1f;world_zoom_sync();
    assert(actual_w==4096 && actual_h==2304);
    /* Simulate a fresh process for every display. The menu and an unusable
     * drawable must not consume the one-time world default. */
    const int displays[][3] = {
        {1920,1080,1280}, {2560,1440,1280}, {2560,1600,1152},
        {3840,2160,1280}, {3440,1440,1720}, {1920,1200,1152},
    };
    for (unsigned i=0;i<sizeof(displays)/sizeof(displays[0]);++i) {
        zoom_started=false;zoom_factor=1;
        in_game=false;world_zoom_sync();assert(!zoom_started);
        output_w=output_h=0;
        in_game=true;world_zoom_sync();assert(!zoom_started);
        output_w=displays[i][0];output_h=displays[i][1];
        density=output_h==2160 ? 2 : 1;
        world_zoom_sync();
        assert(world_zoom==(float)output_h/720 && actual_h==720 && actual_w==displays[i][2]);
        int start_calls=calls;
        world_zoom_sync();assert(calls==start_calls);
        enabled=false;world_zoom_sync();
        assert(actual_h==output_h/density);
        enabled=true;world_zoom_sync();
        assert(actual_h==720 && actual_w==displays[i][2]);
        printf("PASS: %dx%d zoom=%.6f logical=%dx%d\n",output_w,output_h,world_zoom,actual_w,actual_h);
    }
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-display-') as directory:
    work = Path(directory)
    (work / 'modern-ui').mkdir()
    (work / 'HighRes').mkdir()
    (work / 'SDL3').mkdir()
    (work / 'SDL3/SDL_stdinc.h').write_text('#include <strings.h>\n#define SDL_strcasecmp strcasecmp\n')
    (work / 'test.c').write_text(code)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-I', str(work),
                    '-I', str(root / 'source/src'), str(work / 'test.c'),
                    str(root / 'source/src/game/highres_config.c'), '-lm', '-o', str(work / 'test')], check=True)
    subprocess.run([str(work / 'test')], cwd=work, check=True)
print('PASS: graphics.ini alone, HighRes ignored, automatic aspect ratio, resize and zoom limits')
