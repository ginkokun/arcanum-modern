#!/usr/bin/env python3
"""Places on the open town map: constant-size icons, names beside them, hover and clicks."""
from pathlib import Path
import os, shlex, subprocess, tempfile

root=Path(__file__).resolve().parents[1]
panel=(root/'source/src/ui/modern_panels.inc').read_text()
header=(root/'source/src/ui/wmap_ui.h').read_text()
types=header[header.index('typedef struct ModernMapLabel'):header.index('int modern_map_travel_markers(')]
labels=panel.index('static void draw_travel_labels(')
places=panel[panel.index('/* Travel labels are UI text'):panel.index('\n}',labels)+3]

# The party's crosses stay above the places, and the route below their names.
draw=panel[panel.index('static void draw_map(void)\n'):]
steps=[draw.index(step) for step in ('if(local)draw_travel_markers(','if(map_texture)SDL_RenderTexture(',
    'modern_map_local_point(i,&point_x','if(travel || local)draw_travel_labels(','draw_map_memos(&map,dest')]
assert steps==sorted(steps)

code=r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof(*(a)))
#define PLAYER_NOTE_LIMIT 250
typedef uint32_t tig_art_id_t;
typedef uint64_t Uint64;
static Uint64 SDL_GetTicks(void){return 5000;}
static int label_logs;
static void modern_world_map_log(const char* line){(void)line;label_logs++;}
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
typedef struct {int offset_x,offset_y,width,height;} ModernMap;
'''+types+r'''
static bool map_camera_travel,map_camera_local=true;
static struct {float x,y,width,height,scale;} map_camera;
static SDL_FRect map_destination;
static float mouse_x,mouse_y;
static struct {float size;} fonts[1]={{20}};
static void* renderer;
static ModernMapMarker town_markers[240];
static ModernMapLabel town_labels[200];
static int marker_count,label_count,route_count,route_x[8],route_y[8],drawn;
static SDL_FRect drawn_rects[240];
int modern_map_travel_markers(ModernMapMarker* m,int n){assert(marker_count<=n);memcpy(m,town_markers,marker_count*sizeof(*m));return marker_count;}
int modern_map_local_markers(ModernMapMarker* m,int n){ /* Every mark of the town, at its native size. */
 assert(marker_count<=n);
 for(int i=0;i<marker_count;i++){m[i]=town_markers[i];m[i].selectable=false;m[i].width=m[i].height=16;}
 return marker_count;
}
int modern_map_travel_labels(ModernMapLabel* l,int n){assert(label_count<=n);memcpy(l,town_labels,label_count*sizeof(*l));return label_count;}
static bool modern_map_local_point(int i,int* x,int* y){if(i<0 || i>route_count)return false;*x=route_x[i];*y=route_y[i];return true;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static void draw_art_id(tig_art_id_t id,SDL_FRect r,bool fit){(void)id;assert(fit==!map_camera_local);drawn_rects[drawn++]=r;}
static const char* game_text(const char* t){return t;}
static const char* modern_ui_player_text(const char* t,int limit,char* out,size_t size){(void)limit;assert(size>=3*250);strcpy(out,t);return out;}
static float text_measure(int font,const char* t){(void)font;return strlen(t)*10.0f;}
static void text_compact(const char* t,float x,float y,float w,bool c,SDL_Color k){(void)t;(void)x;(void)y;(void)w;(void)c;(void)k;}
static void SDL_SetRenderDrawColor(void* r,int a,int b,int c,int d){(void)r;(void)a;(void)b;(void)c;(void)d;}
static void SDL_RenderLine(void* r,float a,float b,float c,float d){(void)r;(void)a;(void)b;(void)c;(void)d;}
'''+places+r'''
static char names[200][64];
static void place(int x,int y,const char* name){
 char* text=strcpy(names[label_count],name);
 town_labels[label_count++]=(ModernMapLabel){.x=x,.y=y,.text=text,.typed=true};
 town_markers[marker_count++]=(ModernMapMarker){x,y,143,true};
}
static ModernMap view(float x,float y,float scale){
 map_camera.x=x;map_camera.y=y;map_camera.scale=scale;map_destination=(SDL_FRect){50,150,1000,520};
 return (ModernMap){(int)x,(int)y,(int)(1000/scale),(int)(520/scale)};
}
static void draw(ModernMap map){
 drawn=0;if(map_camera_local)draw_local_markers(&map,map_destination,map_camera.scale);
 draw_travel_markers(&map,map_destination,map_camera.scale);draw_travel_labels(&map,map_destination,map_camera.scale);
}
static void check_labels(void){
 for(int i=0;i<map_label_count;i++){
  SDL_FRect r=map_label_rects[i];
  assert(r.x>=map_destination.x && r.x+r.w<=map_destination.x+map_destination.w && r.w<=440);
  assert(r.y>=map_destination.y && r.y+r.h<=map_destination.y+map_destination.h);
  float px=map_destination.x+(map_label_x[i]-(int)map_camera.x)*map_camera.scale;
  float py=map_destination.y+(map_label_y[i]-(int)map_camera.y)*map_camera.scale;
  assert(fabsf(r.x-px-14)<0.01f || fabsf(r.x+r.w-px+14)<0.01f);assert(fabsf(r.y+r.h/2-py)<=80); /* beside its own icon */
  for(int j=0;j<map_marker_count;j++){SDL_FRect m=map_marker_rects[j];
   assert(r.x>=m.x+m.w || r.x+r.w<=m.x || r.y>=m.y+m.h || r.y+r.h<=m.y);}
  for(int j=0;j<i;j++){SDL_FRect o=map_label_rects[j];
   assert(r.x>=o.x+o.w || r.x+r.w<=o.x || r.y>=o.y+o.h || r.y+r.h<=o.y);}
 }
}
static void at(float x,float y){mouse_x=x;mouse_y=y;}
static bool target(int want_x,int want_y){int x=-7,y=-7;map_label_target(&x,&y);return x==want_x && y==want_y;}
int main(void){
 place(400,300,"Smithy");place(3600,1500,"General store");
 place(3000,2000,"A very long translated name that cannot fit beside its icon");
 town_markers[marker_count++]=(ModernMapMarker){410,300,204,false}; /* the party */

 /* The same 16-pixel icon at its exact place, at every zoom and pan. */
 float scales[]={0.25f,1,4};
 for(int s=0;s<3;s++)for(int i=0;i<3;i++){
  float half_w=500/scales[s],half_h=260/scales[s];
  ModernMap map=view(fmaxf(0,town_markers[i].x-half_w*0.6f),fmaxf(0,town_markers[i].y-half_h*0.7f),scales[s]);draw(map);
  bool found=false;
  for(int j=0;j<drawn;j++){
   assert(drawn_rects[j].w==16 && drawn_rects[j].h==16);
   if(drawn_rects[j].x+8==50+(town_markers[i].x-map.offset_x)*scales[s]
    && drawn_rects[j].y+8==150+(town_markers[i].y-map.offset_y)*scales[s])found=true;
  }
  assert(found);check_labels();
 }
 draw(view(0,0,0.25f));assert(drawn==4 && map_marker_count==4 && map_label_count==3); /* the party too, each mark once */

 /* Icon and name lead to the place; its full name shows on the icon or a shortened name. */
 int x,y;
 for(int i=0;i<3;i++){
  SDL_FRect icon=map_marker_rects[i],name=map_label_rects[i];
  at(icon.x+17,icon.y+8);assert(target(town_markers[i].x,town_markers[i].y));
  assert(map_place_hover(&x,&y) && x==town_markers[i].x && y==town_markers[i].y);
  at(name.x+name.w/2,name.y+name.h/2);assert(target(town_markers[i].x,town_markers[i].y));
  assert(map_place_hover(&x,&y)==(i==2));
 }
 at(80,600);assert(target(-7,-7) && !map_place_hover(&x,&y));
 at(map_marker_rects[3].x+8,map_marker_rects[3].y-30);assert(target(-7,-7)); /* the party is not a destination */

 /* A closer waypoint stays selectable next to a place, and over a name. */
 route_count=2;route_x[1]=3640;route_y[1]=1500;route_x[2]=3700;route_y[2]=1500;
 SDL_FRect icon=map_marker_rects[1];
 at(icon.x+8+9,icon.y+8);assert(target(3640,1500));
 at(icon.x+8+3,icon.y+8);assert(target(3600,1500));
 at(icon.x+8+27,icon.y+8);assert(target(3700,1500));
 route_count=0;
 map_camera_local=false;at(icon.x+8,icon.y+8);assert(target(-7,-7));map_camera_local=true;

 /* A crowded town: every icon, only the names that fit, and all of them within reach. */
 marker_count=label_count=0;
 for(int i=0;i<200;i++)place(100+i%20*190,100+i/20*200,"Tarant shop with a name");
 draw(view(0,0,0.25f));assert(drawn==200 && map_label_count>0 && map_label_count<200);check_labels();
 int far=map_label_count;
 for(int i=0;i<200;i++){at(map_marker_rects[i].x+8,map_marker_rects[i].y+8);
  assert(map_place_hover(&x,&y) && x==town_labels[i].x && y==town_labels[i].y);}
 draw(view(0,0,2));assert(drawn==map_marker_count && drawn && map_label_count==drawn && far<200);check_labels();

 /* Edges, corners and two places at once. */
 marker_count=label_count=0;
 place(0,0,"Corner");place(999,0,"Right edge");place(0,519,"Bottom");place(999,519,"Last");place(500,250,"First");place(500,250,"Second");
 draw(view(0,0,1));assert(drawn==6 && map_label_count==6);check_labels();
 at(550,400);assert(map_place_hover(&x,&y) && x==500 && y==250);

 /* A neighbour on the right puts the name on the left of its icon. */
 marker_count=label_count=0;place(500,250,"Smithy");place(540,250,"Inn");draw(view(0,0,1));
 assert(map_label_count==2 && map_label_rects[0].x+map_label_rects[0].w==550-14 && map_label_rects[1].x==590+14);

 /* The world map keeps its own layout and its fixed position marker. */
 map_camera_local=false;map_camera_travel=true;
 marker_count=label_count=0;for(int i=0;i<12;i++)place(500,250,"Village");
 town_markers[marker_count++]=(ModernMapMarker){700,250,204,false};
 draw(view(0,0,1));assert(drawn==13 && map_label_count==12);
 route_count=1;route_x[1]=510;route_y[1]=250;at(560,400);assert(target(500,250));
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-map-places-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers',str(path/'test.c'),'-lm','-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
print('PASS: town places at every zoom and pan, constant icons, bounded names, full-name hover, clicks, waypoints, crowded towns and unchanged world map')
