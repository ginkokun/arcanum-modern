#!/usr/bin/env python3
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
source=(root/'source/src/ui/modern_map_bitmap.inc').read_text()
code=r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int x,y,w,h;} SDL_Rect;
typedef struct {int r,g,b,a;} SDL_Color;
typedef struct {int id;} SDL_Texture;
typedef struct {float x,y;} Point;
typedef struct {float r,g,b,a;} Color;
typedef struct {Point position;Color color;Point tex_coord;} SDL_Vertex;
typedef int SDL_BlendMode;
enum {SDL_BLENDMODE_BLEND};
typedef int TigVideoBuffer;
typedef unsigned Uint32;typedef unsigned long long Uint64;
typedef struct {int width,height,pitch;void* pixels;} TigVideoBufferData;
enum {TIG_OK};
typedef struct {int flags,lerp_colors[4];} TigVideoBufferBlitInfo;
typedef struct {int townmap,width,height,offset_x,offset_y;} ModernMap;
static struct {int columns,rows,width,height;} map_local={3,1,300,100};
static void* renderer;
static int known[3]={1,1,0},loads[3],renders,geometry,destroyed;
static bool waitable;
static bool clip_on;
static SDL_Rect standing_clip,tiles_clip;
static int clip_changes;
static bool SDL_RenderClipEnabled(void* r){return clip_on;}
static void SDL_GetRenderClipRect(void* r,SDL_Rect* rect){*rect=standing_clip;}
/* First the clip of the tiles is set, then the one before is put back. */
static void SDL_SetRenderClipRect(void* r,SDL_Rect* rect){
    if(clip_changes++%2==0){assert(rect);tiles_clip=*rect;return;}
    assert(clip_on?rect && !memcmp(rect,&standing_clip,sizeof(*rect)):!rect);
}
static bool SDL_GetRectIntersection(const SDL_Rect* a,const SDL_Rect* b,SDL_Rect* rect){
    int x=a->x>b->x?a->x:b->x,y=a->y>b->y?a->y:b->y;
    int right=a->x+a->w<b->x+b->w?a->x+a->w:b->x+b->w,bottom=a->y+a->h<b->y+b->h?a->y+a->h:b->y+b->h;
    *rect=(SDL_Rect){x,y,right-x,bottom-y};
    return rect->w>0 && rect->h>0;
}
static void SDL_GetRenderDrawBlendMode(void* r,SDL_BlendMode* b){*b=0;}
static void SDL_SetRenderDrawBlendMode(void* r,SDL_BlendMode b){}
static void fill(SDL_FRect r,SDL_Color c){assert(c.r==0 && c.g==0 && c.b==0 && c.a==255);}
static bool townmap_is_waitable(int id){return waitable;}
static bool townmap_tile_blit_info(int id,int index,TigVideoBufferBlitInfo* fog){
    assert(index>=0 && index<3);
    if(index==1)*fog=(TigVideoBufferBlitInfo){.flags=1,.lerp_colors={255,128,0,64}};
    return known[index];
}
static TigVideoBuffer* modern_map_local_tile(int index){
    assert(waitable || known[index]);loads[index]++;static int buffer;buffer=index;return &buffer;
}
static void modern_map_local_tile_release(int index){}
static Uint32 tile_pixels[4*4];
static int tig_video_buffer_lock(TigVideoBuffer* b){return TIG_OK;}
static void tig_video_buffer_unlock(TigVideoBuffer* b){}
static int tig_video_buffer_data(TigVideoBuffer* b,TigVideoBufferData* d){
    *d=(TigVideoBufferData){4,4,4*sizeof(Uint32),tile_pixels};return TIG_OK;
}
static SDL_Texture* rgba_texture(int w,int h,Uint32* pixels){
    assert(w==4 && h==4);SDL_Texture* t=malloc(sizeof(*t));t->id=w;return t;
}
static Uint64 SDL_GetTicksNS(void){return 0;}
static Uint64 SDL_GetTicks(void){return 0;}
static int fail_at,allocations,errors;
static void* tile_calloc(size_t count,size_t size){
    if(++allocations==fail_at)return NULL;
    return calloc(count,size);
}
#define calloc tile_calloc
static void modern_diagnostic_log_append(const char* path,const char* previous,const char* line){
    if(strstr(line,"event=allocation_failed"))errors++;
}
static void SDL_DestroyTexture(SDL_Texture* texture){if(texture){destroyed++;free(texture);}}
static SDL_FRect map_pixel_rect(SDL_FRect r){return r;}
static void SDL_RenderTexture(void* r,SDL_Texture* t,void* src,SDL_FRect* dst){renders++;}
static int tig_color_get_red(int color){return color;}
static void SDL_RenderGeometry(void* r,void* t,SDL_Vertex* vertices,int n,const int* indexes,int count){
    assert(n==4 && count==6);assert(vertices[0].color.a==0);assert(vertices[2].color.a==1);geometry++;
}
''' + source + r'''
int main(void){
    ModernMap map={.townmap=1,.width=300,.height=100};SDL_FRect dest={0,0,600,200};
    for(fail_at=1;fail_at<=3;fail_at++){
        allocations=0;
        assert(!map_bitmap_draw(&map,dest,2));
        assert(!map_bitmap_count && !map_bitmap_tiles && !map_bitmap_small && !map_bitmap_used);
        assert(map_bitmap_id==-1 && !destroyed && !renders);
    }
    assert(errors==1);
    fail_at=0;
    assert(map_bitmap_draw(&map,dest,2));assert(renders==2 && geometry==1 && !loads[2]);
    map_bitmap_draw(&map,dest,2);assert(loads[0]==1 && loads[1]==1 && !loads[2]);
    known[2]=1;map_bitmap_draw(&map,dest,2);assert(loads[2]==1);
    map_bitmap_clear();assert(destroyed==3 && !map_bitmap_count && !map_bitmap_tiles);
    known[2]=0;waitable=true;geometry=0;map_bitmap_draw(&map,dest,2);
    assert(loads[2]==2 && !geometry);
    /* A map a little larger than its frame is drawn up to the frame on every side, whatever
     * parts of a unit its own edges have, and a smaller one up to its own edge. */
    SDL_Rect frame={114,126,1372,589};
    for(int i=0;i<40;i++) {
        float over=i*.1f;
        SDL_FRect wide={frame.x-over/2,frame.y-over/2,frame.w+over,frame.h+over};
        standing_clip=frame;clip_on=true;map_bitmap_draw(&map,wide,2);
        assert(!memcmp(&tiles_clip,&frame,sizeof(frame)));
        SDL_FRect narrow={300.3f+over,200.7f+over,400.9f,300.8f};
        map_bitmap_draw(&map,narrow,2);
        assert(tiles_clip.x+tiles_clip.w>=narrow.x+narrow.w && tiles_clip.y+tiles_clip.h>=narrow.y+narrow.h);
        /* The former window has no clip of its own, and its tiles end where they did. */
        clip_on=false;map_bitmap_draw(&map,wide,2);
        assert(tiles_clip.x==(int)wide.x && tiles_clip.w==(int)wide.w && tiles_clip.h==(int)wide.h);
    }
    map_bitmap_clear();
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-map-fog-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(path/'test.c'),'-lm','-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
print('PASS: native map fallback recovers from partial allocation, hides unknown tiles, preserves partial fog, caches textures, releases them and reaches its frame')
