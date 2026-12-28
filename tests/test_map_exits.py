"""Town-map travel overlay, without opening a game, running scripts or locking a sector."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

src = Path(__file__).resolve().parents[1] / "source/src"
header = (src / "ui/wmap_ui.h").read_text(encoding="utf-8")
api = header[header.index("typedef struct ModernMapExits"):header.index("const char* modern_map_local_note")]
sector = (src / "game/sector_travel.inc").read_text(encoding="utf-8")
code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SECTOR_X(s) ((s)&0x3ffffff)
#define SECTOR_Y(s) (((s)>>26)&0x3ffffff)
#define SECTOR_MAKE(x,y) ((x)|((int64_t)(y)<<26))
#define LOCATION_MAKE(x,y) ((x)|((int64_t)(y)<<32))
#define TILE_MAKE(x,y) ((x)|((y)<<6))
enum {TOWNMAP_NONE,WMAP_UI_MODE_TOWN,WMAP_ROUTE_TYPE_TOWN};
typedef struct { uint32_t art_ids[4096]; } SectorTileList;
typedef struct { uint32_t mask[128]; } SectorBlockList;
typedef struct { uint32_t data[3]; } SectorSoundList;
typedef FILE TigFile;
#define tig_file_fread fread
#define tig_file_fseek fseek
static bool sector_tile_list_load(SectorTileList* t,FILE* f){return fread(t,sizeof(*t),1,f)==1;}
static bool sector_block_list_load(SectorBlockList* b,FILE* f){return fread(b,sizeof(*b),1,f)==1;}
""" + sector[:sector.index("static bool travel_read_base")] + api + r"""
static int calls;
static bool sector_travel_tiles(int64_t id,int* town,uint32_t* open){
    calls++;
    if(SECTOR_Y(id)!=1)return false;
    *town=SECTOR_X(id)==1?5:0;
    memset(open,255,512);
    open[0]&=~1u;
    return true;
}
static bool wmap_ui_created=true;
static int wmap_ui_mode=1,dword_66D87C=1,wmap_ui_townmap=5;
static int map_current_map(void){return 1;}
static struct {int map_width,map_height;} wmap_ui_mode_info[2]={{0},{10000,10000}};
static struct {int64_t loc;int width,height;float scale;} wmap_ui_tmi={LOCATION_MAKE(64,64),10000,10000,1};
typedef struct {int length;struct {int64_t loc;} waypoints[2];} WmapRoute;
static WmapRoute wmap_ui_routes[3];
static int64_t sector_id_from_loc(int64_t loc){return SECTOR_MAKE((loc&0xffffffff)/64,loc>>38);}
static int tile_id_from_loc(int64_t loc){return TILE_MAKE(loc&63,(loc>>32)&63);}
static void location_xy(int64_t loc,int64_t* x,int64_t* y){
    int64_t a=loc&0xffffffff,b=loc>>32;
    *x=40*(b-a-1);*y=20*(b+a);
}
static bool location_at(int64_t x,int64_t y,int64_t* loc){
    if(y<x/2 || y< -x/2)return false;
    *loc=LOCATION_MAKE((y-x/2)/40,(y+x/2)/40);return true;
}
#include "ui/modern_map_exits.inc"
int main(void){
    /* Native SEC including a light, roof, tile script, sector script and a blocked tile. */
    uint32_t raw[5000]={1};
    int roof=1+12+4096,ver=roof+1+256;
    raw[ver]=0xaa0004;raw[ver+1]=1;
    int town=ver+2+6+3;
    raw[town+6]=0x1234;
    FILE* f=tmpfile();assert(f);
    fwrite(raw,sizeof(raw),1,f);rewind(f);
    SectorTileList t;SectorBlockList b;int id=-1;
    assert(travel_read_sector(f,&id,&t,&b) && id==0 && b.mask[0]==0x1234);
    rewind(f);raw[town]=5;fwrite(raw,sizeof(raw),1,f);rewind(f);
    assert(travel_read_sector(f,&id,&t,&b) && id==5);
    rewind(f);raw[ver+1]=UINT32_MAX;fwrite(raw,sizeof(raw),1,f);rewind(f);
    assert(!travel_read_sector(f,&id,&t,&b));fclose(f);
    dword_66D87C=2;assert(!modern_map_exits_create());dword_66D87C=1;
    wmap_ui_mode=0;assert(!modern_map_exits_create());wmap_ui_mode=1;
    ModernMapExits* e=modern_map_exits_create();assert(e);
    assert(modern_map_zone(e,-1,0)==MAP_UNKNOWN && calls==0);
    assert(modern_map_zone(e,5040,5000)==MAP_TOWN);
    assert(modern_map_zone(e,2480,6280)==MAP_UNKNOWN); /* first tile blocked */
    assert(modern_map_zone(e,2480,6320)==MAP_EXIT);
    assert(modern_map_zone(e,2480,6320)==MAP_EXIT && calls==2);
    ModernMapEdge edge;int cursor=0;
    assert(modern_map_exit_edge(e,&cursor,&edge));
    assert(edge.x==2480 && edge.y==6280 && edge.dx==2560 && edge.dy==1280);
    assert(edge.open==UINT64_MAX-1 && !modern_map_exit_edge(e,&cursor,&edge));
    WmapRoute* route=&wmap_ui_routes[WMAP_ROUTE_TYPE_TOWN];
    assert(!modern_map_route_exits(e));
    route->length=2;route->waypoints[1].loc=LOCATION_MAKE(129,65);
    assert(modern_map_route_exits(e));
    route->waypoints[1].loc=LOCATION_MAKE(129,129);
    assert(!modern_map_route_exits(e));
    free(e);
    puts("PASS: travel sector metadata, map bounds, masking, edge projection and route endpoint");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "map-exits"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-I", str(src), "-x", "c", "-", "-o", str(exe)], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
