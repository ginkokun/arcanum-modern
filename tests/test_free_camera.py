#!/usr/bin/env python3
"""Exercise immediate edge advances, camera ownership and who may move the view."""
from pathlib import Path
import os,shlex,subprocess,tempfile
root=Path(__file__).resolve().parents[1]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>
#include <math.h>
typedef uint64_t Uint64;
enum {OBJ_F_LOCATION,OBJ_F_OFFSET_X,OBJ_F_OFFSET_Y};
static bool follow_camera,allowed=true,menu_suspended,slide,tactical,view_sliding,steered=true;
static int64_t selected=1,dx[3],dy[3],origin_x,origin_y;
static int width=1600,height=900,pans,invalidations;
static Uint64 now=1000;
static Uint64 SDL_GetTicks(void){return now;}
static int64_t follow_control_actor(void){return selected;}
static bool follow_walk_steered_by_stick(int64_t actor){assert(actor==selected);return steered;}
static bool obj_handle_is_valid(int64_t actor){return actor>0&&actor<3;}
static bool world_zoom_allowed(void){return allowed;}
static bool slide_ui_is_active(void){return slide;}
static bool tactical_active(void){return tactical;}
static int hrp_iso_window_width_get(void){return width;}
static int hrp_iso_window_height_get(void){return height;}
static int64_t obj_field_int64_get(int64_t actor,int field){(void)field;return actor;}
static int obj_field_int32_get(int64_t actor,int field){(void)actor;(void)field;return 0;}
static void location_calc_dist_from_screen_center(int64_t actor,int64_t* x,int64_t* y){*x=dx[actor];*y=dy[actor];}
static void location_origin_scroll(int64_t x,int64_t y){origin_x+=x;origin_y+=y;for(int i=1;i<3;i++){dx[i]-=x;dy[i]-=y;}pans++;}
static void scroll_by(int64_t x,int64_t y){location_origin_scroll(x,y);}
static void iso_invalidate_rect(void* rect){assert(!rect);invalidations++;}
''' +(root/'source/src/ui/modern_free_camera.inc').read_text()+r'''

int main(void){
 dx[1]=100;dy[1]=100;modern_free_camera_keep_visible(1);assert(!pans);
 dx[1]=700;dy[1]=-400;modern_free_camera_keep_visible(1);
 assert(pans==1&&origin_x==1020&&origin_y==-535);assert(dx[1]==-320&&dy[1]==135);
 for(int i=0;i<10;i++){now+=100;modern_free_camera_keep_visible(1);}assert(pans==1);
 selected=2;dx[2]=-800;dy[2]=400;
 modern_free_camera_keep_visible(1);assert(pans==1);
 modern_free_camera_keep_visible(2);assert(pans==2&&dx[2]==320&&dy[2]==-135);
 width=3840;height=2160;dx[2]=1700;dy[2]=-900;
 modern_free_camera_keep_visible(2);assert(dx[2]==-768&&dy[2]==324);
 width=800;height=600;dx[2]=-350;dy[2]=250;
 modern_free_camera_keep_visible(2);assert(dx[2]==160&&dy[2]==-90);
 width=1600;height=900;selected=1;dx[1]=700;dy[1]=200;
 int before=pans;modern_free_camera_keep_visible(1);assert(pans==before+1&&dx[1]==-320&&dy[1]==-135);
 /* Suppressed contexts must never schedule or apply a delayed translation. */
 for(int context=0;context<7;context++){
  dx[1]=700;
  if(context==0)follow_camera=true;
  if(context==1)allowed=false;
  if(context==2)menu_suspended=true;
  if(context==3)slide=true;
  if(context==4)tactical=true;
  if(context==5)steered=false;
  if(context==6)view_sliding=true;
  before=pans;modern_free_camera_keep_visible(1);assert(pans==before);
  follow_camera=false;allowed=true;menu_suspended=slide=tactical=view_sliding=false;steered=true;
 }
 FILE* f=fopen("ArcanumModern/free-camera.log","wb");assert(f);fseek(f,1024*1024-1,SEEK_SET);fputc('x',f);fclose(f);now+=2000;
 for(int i=0;i<100;i++){errno=EDOM;free_camera_log("jump",1,700,400,800,600,860,490,1,0);assert(errno==EDOM);}
 puts("PASS: immediate broad advances, no repeated edge nudges, diagonal lookahead, actor selection, zoom, context isolation and bounded diagnostics");
}

'''
animation=(root/'source/src/game/anim.c').read_text()
assert 'if (new_loc != loc) {\n                modern_free_camera_keep_visible(obj);' in animation
ui=(root/'source/src/ui/modern_ui.c').read_text()
assert 'modern_free_camera_tick' not in ui
with tempfile.TemporaryDirectory(prefix='arcanum-free-camera-') as folder:
 p=Path(folder);(p/'ArcanumModern').mkdir();(p/'test.c').write_text(code)
 subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(p/'test.c'),'-lm','-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],cwd=p,check=True)
 assert (p/'ArcanumModern/free-camera.previous.log').stat().st_size==1024*1024
 log=(p/'ArcanumModern/free-camera.log').read_text();assert len(log.splitlines())==20 and 'frames=1 duration_ms=0' in log

# Who may move the view: the real walk, map route and camera code on one grid.
source=(root/'source/src/ui/modern_ui.c').read_text()
def cut(begin,end):
 start=source.index(begin);return source[start:source.index(end,start)]
control=cut('static int64_t follow_control_actor(void)','\n}')+'\n}\n'
walk=cut('typedef struct FollowWalk','\nvoid modern_ui_tick(void)')
tick=cut('\nvoid modern_ui_tick(void)','\n}')
assert tick.index('modern_map_route_tick();')<tick.index('follow_walk_tick();')
route=(root/'source/src/ui/modern_map_travel.inc').read_text()
camera=(root/'source/src/ui/modern_free_camera.inc').read_text()
rule=' && follow_walk_steered_by_stick(actor);'
assert camera.count(rule)==1
owner=r"""
#include <assert.h>
#include <errno.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t Uint64;
#define OBJ_HANDLE_NULL 0
#define ROW 100000
#define TILE(x,y) ((int64_t)(y)*ROW+(x))
typedef struct {int slot,serial;} AnimID;
typedef struct {int curr,max,flags;int64_t field_E8,field_F0;unsigned char rotations[64];} AnimPath;
typedef struct {AnimID id;int flags,current_goal;int64_t anim_obj,extra_target_tile;struct {int type;struct {int64_t loc;} params[1];} goals[2];AnimPath path;} AnimRunInfo;
enum {AG_MOVE_TO_TILE,AG_RUN_TO_TILE,AG_ATTEMPT_MOVE,AGDATA_TARGET_TILE=0,OBJ_F_LOCATION=0,OBJ_F_OFFSET_X,OBJ_F_OFFSET_Y,PRIORITY_3=3,INTGAME_MODE_MAIN=0,SDL_SCANCODE_W=0,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D};
enum {WMAP_ROUTE_TYPE_TOWN,UI_MSG_TYPE_FEEDBACK};
typedef struct {int64_t loc;} WmapRouteWaypoint;
typedef struct {WmapRouteWaypoint waypoints[1000];int length;} WmapRoute;
typedef struct {int num;char* str;} MesFileEntry;
typedef struct {int type;char* str;} UiMessage;
typedef struct {float x,y,length;} ModernPadVector;
static struct {bool enabled,active,focused;ModernPadVector left;} gamepad={true,true,true,{0,0,0}};
static WmapRoute wmap_ui_routes[1];
static int wmap_ui_worldmap_mes_file;
static bool view_sliding,follow_camera,menu_suspended,pad_radial,keys[4];
static unsigned follow_walk_taps;
static int64_t selected,positions[3],origin_x,origin_y;
static int width=1920,height=1080,serial,advances;
static Uint64 now=1000;
static AnimRunInfo anim_run_info[3];
static bool follow_walk_steered_by_stick(int64_t actor);
void modern_map_route_cancel_tracking(void);
static Uint64 SDL_GetTicks(void){return now;}
static int64_t player_get_local_pc_obj(void){return 1;}
static int64_t modern_party_selected(void){return selected;}
static int64_t combat_input_actor(void){return selected?selected:1;}
static bool combat_turn_based_is_active(void){return false;}
static bool combat_critter_is_combat_mode_active(int64_t obj){(void)obj;return false;}
static void combat_log_control(int64_t from,int64_t to,const char* why){(void)from;(void)to;(void)why;}
static void mes_get_msg(int f,MesFileEntry* e){(void)f;(void)e;assert(false);}
static void intgame_message_window_display_msg(UiMessage* m){(void)m;assert(false);}
static int map_current_map(void){return 1;}
static void wmap_ui_close(void){}
static bool obj_handle_is_valid(int64_t obj){return obj==1||obj==2;}
static bool critter_is_active(int64_t obj){return obj_handle_is_valid(obj);}
static int critter_encumbrance_level_get(int64_t obj){(void)obj;return 0;}
static bool pad_world_ready(void){return true;}
static bool pad_aiming(void){return false;}
static bool tactical_active(void){return false;}
static bool world_zoom_allowed(void){return true;}
static bool slide_ui_is_active(void){return false;}
static void modern_pad_log(const char* event,int from,int to){(void)event;(void)from;(void)to;}
static bool modern_follow_camera_active(void){return follow_camera;}
static bool modern_camera_enabled(void){return true;}
static int intgame_mode_get(void){return INTGAME_MODE_MAIN;}
static bool modern_camera_key(int key){return keys[key];}
static bool tig_net_is_active(void){return false;}
static int hrp_iso_window_width_get(void){return width;}
static int hrp_iso_window_height_get(void){return height;}
static int64_t obj_field_int64_get(int64_t obj,int field){assert(field==OBJ_F_LOCATION);return positions[obj];}
static int obj_field_int32_get(int64_t obj,int field){(void)obj;(void)field;return 0;}
/* The engine's isometric layout: 80 by 40 pixel tiles. */
static void location_calc_dist_from_screen_center(int64_t loc,int64_t* x,int64_t* y){
 int64_t tx=loc%ROW,ty=loc/ROW;*x=width/2-(origin_x+40*(ty-tx));*y=height/2-(origin_y+20*(ty+tx));}
static void location_origin_scroll(int64_t x,int64_t y){origin_x+=x;origin_y+=y;advances++;}
static void scroll_by(int64_t x,int64_t y){location_origin_scroll(x,y);}
static void iso_invalidate_rect(void* rect){(void)rect;}
/* Movement: one run per actor, one tile per engine step. */
static const int step_x[8]={-1,-1,-1,0,1,1,1,0},step_y[8]={-1,0,1,1,1,0,-1,-1};
static int64_t moved_by(int64_t t,int dir,int n){return t+n*TILE(step_x[dir],step_y[dir]);}
static bool location_in_dir(int64_t t,int dir,int64_t* out){*out=moved_by(t,dir,1);return true;}
static bool location_in_range(int64_t t,int dir,int n,int64_t* out){*out=moved_by(t,dir,n);return true;}
static int location_dist(int64_t a,int64_t b){int dx=abs((int)(b%ROW-a%ROW)),dy=abs((int)(b/ROW-a/ROW));return dx>dy?dx:dy;}
static int heading(int64_t from,int64_t to){
 int dx=(int)(to%ROW-from%ROW),dy=(int)(to/ROW-from/ROW);dx=(dx>0)-(dx<0);dy=(dy>0)-(dy<0);
 for(int d=0;d<8;d++)if(step_x[d]==dx&&step_y[d]==dy)return d;
 return -1;}
/* An obstacle: no path enters a tile this far to the right of the start. */
static int64_t wall=1<<30;
static bool anim_preview_from_tile(int64_t obj,int64_t from,int64_t to,AnimPath* path){
 (void)obj;path->max=0;while(from!=to){int d=heading(from,to);assert(path->max<8);path->rotations[path->max++]=(unsigned char)d;from=moved_by(from,d,1);
  if(from/ROW-from%ROW>=wall)return false;}return true;}
static bool anim_preview_path(int64_t obj,int64_t to,bool flag,AnimPath* path){(void)flag;return anim_preview_from_tile(obj,positions[obj],to,path);}
static bool anim_preview_route_segment(int64_t obj,int64_t from,int64_t to){(void)obj;(void)from;(void)to;return true;}
static int anim_find_first(int64_t obj){return anim_run_info[obj].anim_obj==obj?(int)obj:-1;}
static int anim_find_next(int slot,int64_t obj){(void)slot;(void)obj;return -1;}
static bool anim_id_to_run_info(AnimID* id,AnimRunInfo** run){*run=&anim_run_info[id->slot];return (*run)->anim_obj&&(*run)->id.serial==id->serial;}
static bool anim_interrupt(AnimID* id,int priority){(void)priority;anim_run_info[id->slot].anim_obj=0;return true;}
static bool go(int64_t obj,int64_t to,int type){
 AnimRunInfo* r=&anim_run_info[obj];*r=(AnimRunInfo){.id={(int)obj,++serial},.flags=1,.anim_obj=obj};
 r->goals[0].type=type;r->goals[0].params[0].loc=to;return true;}
static bool anim_goal_move_to_tile(int64_t obj,int64_t to){return go(obj,to,AG_MOVE_TO_TILE);}
static bool anim_goal_walk_to_tile(int64_t obj,int64_t to){return go(obj,to,AG_MOVE_TO_TILE);}
static bool anim_goal_run_to_tile(int64_t obj,int64_t to){return go(obj,to,AG_RUN_TO_TILE);}
static bool sub_423300(int64_t obj,AnimID* id){(void)id;return anim_run_info[obj].anim_obj!=0;}
static bool anim_is_idle(int64_t obj){return !anim_run_info[obj].anim_obj;}
static void sub_436D20(int flags,int zero){assert(flags==0x80000&&!zero);}
"""+control+camera+walk+'\n'+route+r"""
static void engine(void){ /* anim.c: every tile entered reports to the camera. */
 now+=100;
 for(int64_t a=1;a<3;a++){
  AnimRunInfo* r=&anim_run_info[a];if(!r->anim_obj)continue;
  int d=heading(positions[a],r->goals[0].params[0].loc);
  if(d>=0){positions[a]=moved_by(positions[a],d,1);modern_free_camera_keep_visible(a);}
  if(positions[a]==r->goals[0].params[0].loc)r->anim_obj=0;
 }
}
static void ui(void){modern_map_route_tick();follow_walk_tick();}
static void frames(int n){for(int i=0;i<n;i++){ui();engine();}}
static void stick(float x,float y){gamepad.left=(ModernPadVector){x,y,hypotf(x,y)};}
static void center(int64_t a){int64_t x,y;location_calc_dist_from_screen_center(positions[a],&x,&y);origin_x+=x;origin_y+=y;}
static void reset(void){
 stick(0,0);memset(keys,0,sizeof(keys));follow_camera=false;selected=0;ui();ui();modern_map_route_cancel_tracking();
 memset(anim_run_info,0,sizeof(anim_run_info));positions[1]=positions[2]=TILE(5000,5000);center(1);advances=0;}
/* Put the actor one step from the margin: the next step to the right decides. */
static void at_edge(int64_t a){center(a);origin_x+=width*35/100;}
static int force(void){int before=advances;engine();return advances-before;}
static void stick_run(int64_t who){
 reset();selected=who==1?0:who;stick(1,0);
 for(int i=0;i<200;i++){int before=advances;ui();engine();if(advances>before)printf("advance step=%d origin=%lld,%lld\n",i,(long long)origin_x,(long long)origin_y);}
 assert(advances>10);stick(0,0);
}
/* Strides that take time: a tile is entered half-way and its centre reached later. */
static void half_stride(void){
 static bool entered;AnimRunInfo* r=&anim_run_info[1];if(!r->anim_obj)return;
 int64_t to=r->goals[0].params[0].loc;
 if(!(r->flags&0x10)||entered){
  r->flags&=~0x10;r->path.flags&=~2;entered=false;int d=heading(positions[1],to);if(d<0){r->anim_obj=0;return;}
  r->current_goal=1;r->goals[1].type=AG_ATTEMPT_MOVE;r->flags|=0x10;r->path.curr=0;r->path.max=1;r->path.rotations[0]=(unsigned char)d;
 }else{positions[1]=moved_by(positions[1],r->path.rotations[0],1);r->path.flags|=2;entered=true;modern_free_camera_keep_visible(1);}
}
/* The stick runs into an obstacle: also the last stride may move the view. */
static void wall_run(void){
 for(int ms=40;ms<=200;ms+=32)for(wall=4;wall<44;wall++){
  reset();stick(1,0);Uint64 next=now+ms;
  for(int i=0;i<900;i++){now+=16;ui();while(now>=next){half_stride();next+=ms;}}
  printf("wall ms=%d at=%d advances=%d tile=%lld origin=%lld,%lld\n",ms,(int)wall,advances,(long long)positions[1],(long long)origin_x,(long long)origin_y);
 }
 wall=1<<30;reset();
}
static void still(const char* name){if(advances){fprintf(stderr,"%s moved the view\n",name);exit(1);}}
int main(void){
 stick_run(1);stick_run(2);
 wall_run();
 stick_run(1);stick(-1,0);frames(200);puts("reverse");printf("origin=%lld,%lld\n",(long long)origin_x,(long long)origin_y);
#ifndef EVERY_MOVE
 FILE* log=fopen("ArcanumModern/free-camera.log","wb");assert(log);fclose(log);
 for(int64_t who=1;who<3;who++){
  /* A click, then a script: the same engine goal, no walk record. */
  for(int d=0;d<8;d++){reset();selected=who==1?0:who;int64_t x=origin_x,y=origin_y;
   anim_goal_move_to_tile(who,moved_by(positions[who],d,200));frames(200);
   assert(positions[who]==moved_by(TILE(5000,5000),d,200)&&origin_x==x&&origin_y==y);still("click");}
  /* A plotted route with many segments. */
  reset();selected=who==1?0:who;int64_t at=positions[who];wmap_ui_routes[0].length=20;
  for(int i=0;i<20;i++)wmap_ui_routes[0].waypoints[i].loc=at=moved_by(at,i%2?2:1,10);
  modern_town_route_start();assert(town_travel_actor==who);frames(260);
  assert(positions[who]==at&&!town_travel_actor);still("route");
  /* Home or a portrait recentres once; the walk then leaves the view alone. */
  reset();selected=who==1?0:who;anim_goal_move_to_tile(who,moved_by(positions[who],2,200));frames(60);
  center(who);int64_t x=origin_x,y=origin_y;frames(60);assert(origin_x==x&&origin_y==y);still("recentre");
 }
 /* A walking companion is not the controlled actor. */
 reset();anim_goal_move_to_tile(2,moved_by(positions[2],2,200));frames(200);still("companion");
 /* Keys in follow camera, then free camera with the keys still held. */
 reset();follow_camera=true;keys[SDL_SCANCODE_D]=true;frames(2);assert(follow_walk_animation()&&!follow_walk.stick);
 follow_camera=false;at_edge(1);assert(!force());frames(20);still("keys");
 /* The same with a tap instead of a held key. */
 reset();follow_camera=true;follow_walk_taps=8;ui();assert(follow_walk_animation()&&!follow_walk.stick);
 follow_camera=false;at_edge(1);assert(!force());still("tap");
 /* Stick in follow camera, then free camera with the stick still held. */
 reset();follow_camera=true;stick(1,0);frames(2);assert(follow_walk.stick);
 follow_camera=false;at_edge(1);assert(force()==1);
 /* The stick takes over a running key walk without starting a route of its own.
  * It keeps the route when it already steered that way, or when the route ends
  * on the very tile it would ask for. */
 for(int same=0;same<2;same++){
  reset();stick(same?1:0,same?0:1);frames(1);stick(0,0);frames(3);center(1);advances=0;
  follow_camera=true;keys[SDL_SCANCODE_D]=true;ui();if(!same){engine();engine();}
  assert(follow_walk_animation()&&!follow_walk.stick);
  assert(location_dist(positions[1],follow_walk.destination)==(same?8:6));
  stick(1,0);int before=serial;ui();assert(serial==before&&follow_walk.stick);
  follow_camera=false;at_edge(1);assert(force()==1);
 }
 /* Keys resume after the stick: they own the new walk. */
 reset();follow_camera=true;keys[SDL_SCANCODE_D]=true;stick(1,0);frames(2);assert(follow_walk.stick);
 stick(0,0);ui();assert(follow_walk_animation()&&!follow_walk.stick);follow_camera=false;at_edge(1);assert(!force());
 /* Every key route names its owner itself, also when it renews a running one. */
 reset();follow_camera=true;keys[SDL_SCANCODE_D]=true;ui();follow_walk.stick=true;
 {int before=serial;frames(8);assert(serial>before&&follow_walk_animation()&&!follow_walk.stick);}
 /* Releasing the stick: the step that is being finished has no owner. */
 reset();stick(1,0);frames(2);assert(follow_walk.stick);stick(0,0);ui();assert(!follow_walk.stick);
 at_edge(1);advances=0;assert(!force());frames(5);still("release");
 /* A click during or after a stick walk belongs to the pointer. */
 for(int held=0;held<2;held++){
  reset();stick(1,0);frames(2);if(!held){stick(0,0);ui();}
  anim_goal_move_to_tile(1,moved_by(positions[1],2,200));at_edge(1);assert(!force());
  if(!held){frames(150);still("click after stick");}
 }
 /* A click may also give the stick's own run another destination. */
 reset();stick(1,0);frames(2);assert(follow_walk_steered_by_stick(1));
 anim_run_info[1].goals[0].params[0].loc=moved_by(positions[1],2,200);assert(!follow_walk_steered_by_stick(1));at_edge(1);assert(!force());
 /* The stick after a click: the advance returns with the stick's own route. */
 reset();anim_goal_move_to_tile(1,moved_by(positions[1],2,200));frames(3);at_edge(1);assert(!force());
 stick(1,0);ui();at_edge(1);assert(force()==1);
 /* Follow camera never uses this advance. */
 reset();follow_camera=true;stick(1,0);frames(2);at_edge(1);assert(!force());
 /* The stick's walk of one actor gives no right over another. */
 reset();stick(1,0);frames(2);selected=2;assert(!follow_walk_steered_by_stick(2));at_edge(1);assert(!force());
 log=fopen("ArcanumModern/free-camera.log","rb");assert(log);
 int lines=0,c;while((c=fgetc(log))!=EOF)lines+=c=='\n';fclose(log);assert(lines==4); /* Only the four stick advances above. */
#endif
 modern_map_route_cancel_tracking();
}
"""
with tempfile.TemporaryDirectory(prefix='arcanum-free-camera-owner-') as folder:
 p=Path(folder);(p/'ArcanumModern').mkdir();out=[]
 # The same program with the former rule is the reference for the stick.
 for name,text in (('steered',owner),('every',owner.replace(rule,';'))):
  (p/f'{name}.c').write_text(text)
  subprocess.run([*shlex.split(os.environ.get('CC','cc')),*(['-DEVERY_MOVE'] if name=='every' else []),'-std=c17','-Wall','-Wextra','-Wno-unused-function',str(p/f'{name}.c'),'-lm','-o',str(p/name)],check=True)
  out.append(subprocess.run([str(p/name)],cwd=p,check=True,capture_output=True,text=True).stdout)
 assert out[0]==out[1] and out[0].count('advance ')>30 and out[0].count('wall ')==240 and ' advances=1 ' in out[0]
 print('PASS: clicks, map routes, scripts and key walks leave the view alone; the stick keeps every former advance')
