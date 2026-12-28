#!/usr/bin/env python3
from pathlib import Path
import os, shlex, subprocess, tempfile
root=Path(__file__).resolve().parents[1]
source=(root/'source/src/ui/wmap_ui.c').read_text()
header=(root/'source/src/ui/wmap_ui.h').read_text()
def function(start):
    begin=source.index(start)
    return source[begin:source.index('\n}',begin)+2]
note=function('const char* modern_map_local_note(')
begin=source.index('static WmapInfo* modern_map_noted_info(')
places=source[begin:source.index('#include "modern_map_coordinates.inc"',begin)]
types=header[header.index('typedef struct ModernMapLabel'):header.index('int modern_map_travel_markers(')]
# The native window's note loop, drawn for the classic interface only.
town=source.index('void wmap_town_refresh_rect(TigRect* rect)\n{')
begin=source.index('    if (modern_map_hd) {',town)
native=source[begin:source.index('sub_566A80(',begin)]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint32_t tig_art_id_t;
enum {WMAP_UI_MODE_WORLD,WMAP_UI_MODE_CONTINENT,WMAP_UI_MODE_TOWN};
enum {WMAP_NOTE_TYPE_NOTE,WMAP_NOTE_TYPE_QUEST,WMAP_NOTE_TYPE_CROSS,WMAP_NOTE_TYPE_LOC,
 WMAP_NOTE_TYPE_WAYPOINT,WMAP_NOTE_TYPE_NEW_LOC,WMAP_NOTE_TYPE_COUNT};
enum {WMAP_ROUTE_TYPE_WORLD,WMAP_ROUTE_TYPE_TOWN,AREA_UNKNOWN=0,TIG_OK=0};
typedef struct { int x,y; } WmapCoords;
typedef struct { int x,y,width,height; } TigRect;
typedef struct { unsigned flags; tig_art_id_t art_id; TigRect *src_rect,*dst_rect; void* dst_video_buffer; } TigArtBlitInfo;
typedef struct {int id,type; WmapCoords coords; char str[250];} WmapNote;
typedef struct {int map_width,map_height,field_34,field_38; WmapCoords field_3C; WmapNote* notes; int* num_notes;} WmapInfo;
typedef struct {int length; struct {WmapCoords coords;} waypoints[4];} WmapRoute;
static bool wmap_ui_created=true,modern_map_hd;
static int wmap_ui_mode=WMAP_UI_MODE_TOWN,dword_66D878=101,wmap_ui_townmap=101,wmap_ui_num_town_notes=3,world_count=1;
static WmapNote notes[200]={{1,WMAP_NOTE_TYPE_QUEST,{100,200},"Prison haute s\xe9" "curit\xe9 de Caladon"},
 {2,WMAP_NOTE_TYPE_NOTE,{5000,4000},"English landmark"},{3,WMAP_NOTE_TYPE_LOC,{900,700},"Area"}};
static WmapNote world[1]={{1,WMAP_NOTE_TYPE_LOC,{40,50},"Tarant"}};
static WmapInfo wmap_ui_mode_info[3]={[WMAP_UI_MODE_WORLD]={2000,2000,0,0,{7,8},world,&world_count},
 [WMAP_UI_MODE_TOWN]={6000,5000,60,150,{310,320},notes,&wmap_ui_num_town_notes}};
static WmapRoute wmap_ui_routes[2]={[WMAP_ROUTE_TYPE_WORLD]={1,{{{60,70}}}},[WMAP_ROUTE_TYPE_TOWN]={1,{{{1,2}}}}};
static struct {bool enabled;int width,height;tig_art_id_t art_id;}wmap_note_type_info[WMAP_NOTE_TYPE_COUNT]={
 {true,12,20,142},{true,24,16,143},{true,12,12,204},{true,12,12,205},{true,8,8,206},{true,8,8,814}};
static int logs,blits,wmap_ui_window;
static void* dword_64E7F4;
static char* wmap_note_text(WmapNote* note){return note->str;}
static void town_notes_log(const char* e,int p,int s,int c,const char* o){(void)e;(void)p;(void)s;(void)c;(void)o;logs++;}
static bool sub_565CF0(WmapNote* note){(void)note;return true;}
static int area_count(void){return 90;}
static void area_get_wm_offset(int area,int* x,int* y){(void)area;*x=30;*y=-9;}
static int64_t player_get_local_pc_obj(void){return 1;}
static int area_get_last_known_area(int64_t pc){(void)pc;return AREA_UNKNOWN;}
static int64_t area_get_location(int area){return area;}
static void sub_561490(int64_t location,WmapCoords* coords){(void)location;*coords=(WmapCoords){0,0};}
static int tig_rect_intersection(TigRect* a,TigRect* b,TigRect* r){
 int x=a->x>b->x?a->x:b->x,y=a->y>b->y?a->y:b->y;
 int right=a->x+a->width<b->x+b->width?a->x+a->width:b->x+b->width;
 int bottom=a->y+a->height<b->y+b->height?a->y+a->height:b->y+b->height;
 if(right<=x || bottom<=y)return 1;
 *r=(TigRect){x,y,right-x,bottom-y};return TIG_OK;
}
static void tig_window_blit_art(int window,TigArtBlitInfo* info){(void)window;assert(info->art_id==143);blits++;}
'''+types+note+'\n'+places+r'''
static void draw_native_notes(void){
 int note,offset_x,offset_y;
 TigRect bounds={0,0,501,365},dirty_rect=bounds,vb_dst_rect,art_src_rect,art_dst_rect;
 TigArtBlitInfo art_blit_info;
'''+native+r'''
}
int main(void){
 WmapNote before[200];memcpy(before,notes,sizeof(notes));
 for(int i=0;i<1000;i++)assert(modern_map_local_note(100,200)==notes[0].str);
 assert(logs==1);
 assert(modern_map_local_note(5000,4000)==notes[1].str);
 assert(!modern_map_local_note(101,200) && !modern_map_local_note(-1,-1));
 dword_66D878=205;assert(!modern_map_local_note(100,200));dword_66D878=101;
 wmap_ui_mode=WMAP_UI_MODE_WORLD;assert(!modern_map_local_note(100,200));wmap_ui_mode=WMAP_UI_MODE_TOWN;
 wmap_ui_created=false;assert(!modern_map_local_note(100,200));wmap_ui_created=true;

 /* Every place of the open town, however far from the native viewport. */
 ModernMapMarker markers[240];ModernMapLabel labels[200];
 assert(modern_map_travel_markers(markers,240)==4);
 for(int i=0;i<3;i++)assert(markers[i].x==notes[i].coords.x && markers[i].y==notes[i].coords.y
  && markers[i].selectable && markers[i].art_id==143);
 assert(!markers[3].selectable && markers[3].x==310 && markers[3].y==320); /* the party, no world route */
 assert(modern_map_travel_labels(labels,200)==3);
 for(int i=0;i<3;i++)assert(labels[i].text==notes[i].str && labels[i].x==notes[i].coords.x
  && !labels[i].offset_x && !labels[i].offset_y); /* note IDs are not world areas here */
 assert(labels[0].typed && labels[1].typed && !labels[2].typed);
 assert(modern_map_travel_markers(markers,2)==2 && modern_map_travel_labels(labels,1)==1);

 /* Another town's notes, a closed map and the continent show nothing. */
 dword_66D878=205;assert(!modern_map_travel_markers(markers,240) && !modern_map_travel_labels(labels,200));dword_66D878=101;
 wmap_ui_created=false;assert(!modern_map_travel_markers(markers,240) && !modern_map_travel_labels(labels,200));wmap_ui_created=true;
 wmap_ui_mode=WMAP_UI_MODE_CONTINENT;assert(!modern_map_travel_markers(markers,240) && !modern_map_travel_labels(labels,200));

 /* The world map is unchanged. */
 wmap_ui_mode=WMAP_UI_MODE_WORLD;assert(modern_map_travel_markers(markers,240)==3);
 assert(markers[0].art_id==205 && markers[1].art_id==206 && markers[1].x==60 && markers[2].art_id==204 && !markers[2].selectable);
 assert(modern_map_travel_labels(labels,200)==1 && labels[0].offset_x==30 && labels[0].offset_y==-9 && !labels[0].typed);
 wmap_ui_mode=WMAP_UI_MODE_TOWN;

 /* The native window keeps its notes for the classic interface, without a second icon in the modern one. */
 draw_native_notes();assert(blits==1); /* only the first is inside its viewport */
 modern_map_hd=true;draw_native_notes();assert(blits==1);
 modern_map_hd=false;dword_66D878=205;draw_native_notes();assert(blits==1);dword_66D878=101;
 assert(!memcmp(before,notes,sizeof(notes))); /* pure reads, no saved annotation changes */

 /* Unnamed and unusable notes, a disabled type, the same place twice, the full 200. */
 notes[1].coords=notes[0].coords;assert(modern_map_local_note(100,200)==notes[1].str);
 notes[1].str[0]=0;assert(modern_map_local_note(100,200)==notes[0].str);
 assert(modern_map_travel_markers(markers,240)==4 && modern_map_travel_labels(labels,200)==2);
 notes[1].type=99;assert(modern_map_local_note(100,200)==notes[0].str && modern_map_travel_markers(markers,240)==3);
 notes[1].type=-1;assert(modern_map_travel_markers(markers,240)==3 && modern_map_travel_labels(labels,200)==2);
 wmap_note_type_info[WMAP_NOTE_TYPE_QUEST].enabled=false;
 assert(!modern_map_local_note(100,200) && modern_map_travel_markers(markers,240)==2);
 wmap_note_type_info[WMAP_NOTE_TYPE_QUEST].enabled=true;
 wmap_ui_num_town_notes=200;for(int i=0;i<200;i++)notes[i]=(WmapNote){i,WMAP_NOTE_TYPE_QUEST,{i*20,i},"Shop"};
 assert(modern_map_travel_markers(markers,240)==201 && modern_map_travel_labels(labels,200)==200);
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-native-notes-') as folder:
 p=Path(folder);(p/'test.c').write_text(code)
 subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('PASS: every place of the open town, city ownership, no doubled icons, unchanged world map, disabled/empty/overlapping notes, read-only and deduplicated diagnostics')
