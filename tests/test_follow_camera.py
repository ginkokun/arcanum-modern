#!/usr/bin/env python3
"""Exercise the follow camera's ease, its limits, the map edge and the locked view."""
from pathlib import Path
import os,re,shlex,subprocess,tempfile
root=Path(__file__).resolve().parents[1]
ui=(root/'source/src/ui/modern_ui.c').read_text()
place=(root/'source/src/game/location.c').read_text()
scroll=(root/'source/src/game/scroll.c').read_text()
def function(source,name):
 return re.search(r'^(?:static )?[A-Za-z_0-9]+ \**'+name+r'\([^;{]*\)\n\{.*?^\}\n',source,re.M|re.S).group(0)
camera=ui[ui.index('typedef struct CameraMotion {'):ui.index('static void world_zoom_log(')]
location=''.join(function(place,n) for n in ('location_xy','location_at','location_calc_dist_from_screen_center',
 'location_origin_get','location_origin_scroll','location_origin_allowed','location_origin_reframe','location_limits_set'))
pictures=function(scroll,'scroll_view_by')
menu=(root/'source/src/ui/mainmenu_ui.c').read_text()
slides=(root/'source/src/ui/slide_ui.c').read_text()
opening=function(menu,'mainmenu_ui_start')+function(ui,'modern_ui_confirm')+function(menu,'mainmenu_ui_confirm')+function(menu,'mainmenu_ui_confirm_quit')+function(slides,'slide_ui_start')
context=ui[ui.index('static bool world_zoom_allowed(void)\n{'):ui.index('/* The selection accessor also rejects')]
code=r'''
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t Uint64;
/* The frame counters are compiled out of an ordinary build. */
#define BENCH_BEGIN(token,stage)
#define BENCH_END(token)
#define BENCH_DO(stage,call) call
enum {OBJ_F_LOCATION,OBJ_F_OFFSET_X,OBJ_F_OFFSET_Y,VIEW_TYPE_ISOMETRIC,VIEW_TYPE_TOP_DOWN};
typedef struct {int x,y,width,height;} TigRect;
typedef struct {int type,zoom;} ViewOptions;
#define LOCATION_GET_X(l) ((l) & 0xFFFFFFFF)
#define LOCATION_GET_Y(l) (((l) >> 32) & 0xFFFFFFFF)
#define LOCATION_MAKE(x, y) ((int64_t)(x) | (int64_t)(y) << 32)
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
static ViewOptions location_view_options={VIEW_TYPE_ISOMETRIC,0};
static TigRect location_iso_content_rect;
static int64_t location_origin_x,location_origin_y,location_limit_x,location_limit_y,qword_5FC2D8;
static int64_t location_screen_center_x,location_screen_center_y;
static bool location_editor;
@LOCATION@
static struct {bool active;} gamepad;
static int width,height,wholes,scrolls;
/* The ways out of Follow: Free, tactical mode, the menu, a slide, a dialogue and others. */
enum {FOLLOWING,FREE,TACTICAL,MENU,SUSPENDED,CONFIRMING,SLIDE,DIALOGUE,PANEL,JOURNAL,COMPACT,OUTSIDE};
enum {INTGAME_MODE_MAIN,INTGAME_MODE_SPELL,INTGAME_MODE_SKILL,INTGAME_MODE_ITEM,INTGAME_MODE_DIALOG};
static int out;
#define enabled true
#define in_game (out!=OUTSIDE)
#define visible() true
#define journal (out==JOURNAL)
#define follow_camera (out!=FREE)
#define menu_suspended (out==SUSPENDED)
#define confirming_menu (out==CONFIRMING)
static bool mainmenu_ui_is_active(void){return out==MENU;}
static bool slide_ui_is_active(void){return out==SLIDE;}
static bool tactical_active(void){return out==TACTICAL;}
static bool intgame_is_compact_interface(void){return out==COMPACT;}
static int native_panel(void){return out==PANEL?2:0;}
static int intgame_mode_get(void){return out==DIALOGUE?INTGAME_MODE_DIALOG:INTGAME_MODE_MAIN;}
@CONTEXT@
void modern_follow_camera_release(void);
static int64_t selected=1,tile[3],px[3],py[3];
static Uint64 ns;
static int64_t follow_control_actor(void){return selected;}
static bool obj_handle_is_valid(int64_t obj){return obj>0;}
static void object_get_rect(int64_t obj,int f,TigRect* r){(void)obj;(void)f;*r=(TigRect){0,0,40,80};}
/* The picture: how far it was shifted, and the strips that were uncovered. */
static int64_t shifted_x,shifted_y,overlay_x,overlay_y;static TigRect strips[4];static int strip_count;static bool shifting;
static void iso_invalidate_rect(TigRect* r){if(!r)wholes++;else if(shifting&&strip_count<4)strips[strip_count++]=*r;}
static TigRect scroll_iso_content_rect;static int64_t scroll_origin,listener;
static int redrawn;
static void iso_redraw(void){redrawn=wholes;}
static struct {bool editor;int iso_window_handle;void (*draw_func)(void);void (*invalidate_rect_func)(TigRect*);} scroll_init_info={false,0,iso_redraw,iso_invalidate_rect};
static void tig_window_scroll(int w,int x,int y){(void)w;assert(abs(x)<width&&abs(y)<height);shifted_x+=x;shifted_y+=y;}
static void tc_scroll(int x,int y){overlay_x+=x;overlay_y+=y;}
static void gsound_listener_set(int64_t loc){listener=loc;}
@PICTURES@
static int hrp_iso_window_width_get(void){return width;}
static int hrp_iso_window_height_get(void){return height;}
static Uint64 SDL_GetTicksNS(void){return ns;}
static Uint64 SDL_GetTicks(void){return ns/1000000;}
static void modern_pad_log(const char* e,int a,int b){(void)e;(void)a;(void)b;}
static int64_t obj_field_int64_get(int64_t obj,int f){(void)f;return tile[obj];}
static int obj_field_int32_get(int64_t obj,int f){return (int)(f==OBJ_F_OFFSET_X?px[obj]:py[obj]);}
static bool on_map; /* The actor stays on the map in this test. */
static void view_by(int64_t x,int64_t y,void (*move)(int64_t,int64_t)){
 scrolls++;shifted_x=shifted_y=overlay_x=overlay_y=strip_count=0;shifting=true;scroll_view_by(x,y,move);shifting=false;
 assert(shifted_x==x&&shifted_y==y&&overlay_x==x&&overlay_y==y&&strip_count==(x!=0)+(y!=0));int n=0;
 if(x){assert(strips[n].width==llabs(x)&&strips[n].height==height&&strips[n].x==(x>0?0:width+x)&&strips[n].y==0);n++;}
 if(y)assert(strips[n].height==llabs(y)&&strips[n].width==width&&strips[n].y==(y>0?0:height+y)&&strips[n].x==0);
 int64_t loc=0;if(on_map)assert(location_at(width/2,height/2,&loc)&&listener==loc);} /* The centre is on the map. */
#define scroll_view_by view_by
static bool modern_world_resize(int w,int h,float ax,float ay);
@CAMERA@
static unsigned left_by;
#define T FOLLOW_CAMERA_SMOOTHING
#define EASED (T>0)
static double limit;
static void size(int w,int h){
 width=w;height=h;scroll_iso_content_rect=location_iso_content_rect=(TigRect){0,0,w,h};location_screen_center_x=w/2;location_screen_center_y=h/2;limit=fmin(96,w*.08);}
/* Where the actor is drawn, and how far the view is from its raw position. */
static double drawn_x,drawn_y,gone;
static int64_t raw_x,raw_y;
static void look(void){
 int64_t x,y;int rx,ry;location_calc_dist_from_screen_center(tile[selected],&x,&y);x-=px[selected];y-=py[selected];
 modern_follow_actor_render_offset(selected,&rx,&ry);drawn_x=(double)(rx-x);drawn_y=(double)(ry-y);gone=hypot(drawn_x,drawn_y);raw_x=x;raw_y=y;}
/* The evenly spread step of the actor, which the drawn actor must keep. */
static CameraMotion pose;static double sx,sy,clip_x,clip_y;
/* Independent f13f758a locked camera: target + checked location_origin_scroll.
 * It runs alongside the new camera, with its own origin and motion history. */
static bool reference_active;static CameraMotion reference_motion;static int64_t reference_x,reference_y;
static void reference_frame(void){
 int64_t saved_x=location_origin_x,saved_y=location_origin_y,dx,dy;
 location_origin_x=reference_x;location_origin_y=reference_y;
 location_calc_dist_from_screen_center(tile[selected],&dx,&dy);dx-=px[selected];dy-=py[selected];
 double tx,ty;follow_camera_target(&reference_motion,ns,dx+reference_x-width/2,dy+reference_y-height/2,&tx,&ty);
 location_origin_scroll(llround(tx)+width/2-reference_x,llround(ty)+height/2-reference_y);
 reference_x=location_origin_x;reference_y=location_origin_y;location_origin_x=saved_x;location_origin_y=saved_y;
}
static void frame(double seconds){
 int64_t ox=location_origin_x,oy=location_origin_y;int all=wholes,some=scrolls;
 ns+=(Uint64)(seconds*1e9);if(reference_active)reference_frame();modern_follow_camera_tick();look();
 /* A view that moved without a scroll of the window is drawn anew. */
 assert((location_origin_x==ox&&location_origin_y==oy)||scrolls>some||wholes>all);
 if(!out)follow_camera_target(&pose,ns,raw_x+location_origin_x-width/2,raw_y+location_origin_y-height/2,&sx,&sy);else pose=(CameraMotion){0};
 /* A very fast actor outruns the 48 pixels of spreading, as it always has. */
 double x=(double)(raw_x+location_origin_x-width/2-llround(sx)),y=(double)(raw_y+location_origin_y-height/2-llround(sy));
 clip_x=SDL_clamp(x,-48,48)-x;clip_y=SDL_clamp(y,-48,48)-y;}
static void start_on(int w,int h,int map,int row,int column){
 out=1+left_by++%10;modern_follow_camera_tick();pose=(CameraMotion){0};out=0;selected=1;size(w,h);location_limits_set(map,map);if(!ns)ns=1000000000;
 for(int i=1;i<3;i++){tile[i]=LOCATION_MAKE(row,column);px[i]=py[i]=0;}
 int64_t x,y;location_calc_dist_from_screen_center(tile[1],&x,&y);location_origin_reframe(x,y);
 frame(1./60);frame(1./60);look();assert(gone==0);}
static void start_at(int w,int h,int map,int row){start_on(w,h,map,row,row);}
static void start(int w,int h,int map){start_at(w,h,map,map/2);}
/* An actor walks in poses: a pose is taken every 40 ms. */
static double walk_x,walk_y,clock_ms;
static void walk_reset(void){walk_x=walk_y=clock_ms=0;}
static void walk(double vx,double vy,double dt){
 clock_ms+=dt*1000;while(clock_ms>=40){clock_ms-=40;walk_x+=vx*.04;walk_y+=vy*.04;}
 px[selected]=llround(walk_x);py[selected]=llround(walk_y);frame(dt);}
static double fps(int i){return 1.0/(int[]){30,60,144}[i];}

static void open_ground(void){
 for(int r=0;r<3;r++)for(int size_=0;size_<2;size_++)for(int d=0;d<8;d++)for(int v=290;v<=870;v+=290){
  start(size_?1920:800,size_?1080:600,4096);walk_reset();int whole=wholes;
  double dt=fps(r),vx=v*cos(d*M_PI/4),vy=v*sin(d*M_PI/4),speed=0,max_change=0,far=0;
  int64_t ox=location_origin_x,oy=location_origin_y;
  for(double t=0;t<1.5;t+=dt){
   walk(vx,vy,dt);
   /* Locked: precisely the evenly spread step, and the actor at the centre. */
   if(!EASED)assert(location_origin_x-width/2==llround(sx)&&location_origin_y-height/2==llround(sy));
   assert(hypot(drawn_x-clip_x,drawn_y-clip_y)<=limit+1.5);if(gone>far)far=gone;
   /* The drawn actor follows its own spread step, not the view. */
   assert(drawn_x-clip_x==(double)(location_origin_x-width/2-llround(sx))&&drawn_y-clip_y==(double)(location_origin_y-height/2-llround(sy)));
   double now=hypot((double)(location_origin_x-ox),(double)(location_origin_y-oy))/dt;
   if(t<.3&&now-speed>max_change)max_change=now-speed;
   speed=now;ox=location_origin_x;oy=location_origin_y;
  }
  /* A soft start: at 60 frames the first frame has a small part of the speed. */
  if(EASED){assert(far>v*T*.6||far>limit*.9);if(r)assert(max_change<v*.75);}
  /* The stop: monotone, on time, and exactly on the actor. */
  walk_x=llround(walk_x);walk_y=llround(walk_y);double last=1e9,settled=-1,t=0;
  double pose_left=.12;
  for(;t<1.5;t+=dt){
   frame(dt);
   if(t>pose_left){assert(gone<=last+1e-9);last=gone;}
   if(gone<=1&&settled<0)settled=t;
   if(gone>1)settled=-1;
  }
  assert(gone==0&&raw_x==0&&raw_y==0&&wholes==whole);
  if(EASED)assert(settled>=0&&settled-pose_left<=(T<.15?.4:.6)+dt);
 }
}
static void full_stop(void){ /* From the whole limit, without a pose in progress. */
 if(!EASED)return;
 for(int r=0;r<3;r++)for(int sign=-1;sign<2;sign+=2){
  FollowEase e={.time=1000,.x=sign*96.0,.speed_x=-sign*4000.0};double t=0,last=96;Uint64 at=1000;
  while(fabs(e.x)>1){at+=(Uint64)(fps(r)*1e9);t+=fps(r);follow_camera_ease(&e,at,T,96);assert(e.x*sign>=0&&fabs(e.x)<=last);last=fabs(e.x);assert(t<2);}
  assert(t<=(T<.15?.4:.6));
 }
 /* Held at the limit, the view has the actor's speed and goes on from it. */
 FollowEase e={.time=1000};Uint64 at=1000;double x=0,y=0;
 for(int i=0;i<120;i++){at+=16666667;x+=40;y-=30;e.goal_x=x;e.goal_y=y;follow_camera_ease(&e,at,T,96);}
 assert(fabs(hypot(e.x-x,e.y-y)-96)<.01&&fabs(e.speed_x-2400)<1&&fabs(e.speed_y+1800)<1);
 /* After a hop the limit holds from the moment the view is within it. */
 e=(FollowEase){.time=at,.far=true,.goal_x=400};bool within=false;
 for(int i=0;i<200;i++){at+=16666667;if(within)e.goal_x+=60;follow_camera_ease(&e,at,T,96);
  if(fabs(e.x-e.goal_x)<=96)within=true;assert(!within||fabs(e.x-e.goal_x)<=96.01);}
}
static void turns(void){
 double end[3];
 for(int r=0;r<3;r++){
  start(1920,1080,4096);walk_reset();double dt=fps(r),speed=0,worst=0;int64_t ox=location_origin_x;
  for(int leg=0;leg<6;leg++){
   double limit_t=.6;for(double t=0;t<limit_t;t+=dt){
    walk(leg%2?-300:300,leg==3?300:0,dt);double now=(double)(location_origin_x-ox)/dt;ox=location_origin_x;
    if(fabs(now-speed)>worst)worst=fabs(now-speed);speed=now;assert(gone<=limit+1.5);
   }}
  if(EASED&&r==1)assert(worst<300); /* A locked view turns by 600 at once. */
  px[1]=1234;py[1]=567;for(double t=0;t<2;t+=dt)frame(dt);end[r]=(double)location_origin_x;assert(gone==0);
 }
 assert(end[0]==end[1]&&end[1]==end[2]);
 /* One long frame in the middle of a walk. */
 start(1920,1080,4096);walk_reset();for(int i=0;i<30;i++)walk(290,0,1./60);
 int64_t before=location_origin_x;walk(290,0,.2);assert(location_origin_x<before&&drawn_x>=0&&gone<=limit+60);
 for(int i=0;i<90;i++){frame(1./60);assert(drawn_x>=0);}assert(gone==0);
}
static bool fail_resize;
static bool modern_world_resize(int w,int h,float ax,float ay){
 if(fail_resize)return false;
 int64_t dx=(int)(w*ax)-(int)(width*ax),dy=(int)(h*ay)-(int)(height*ay);
 if(reference_active){reference_x+=dx;reference_y+=dy;}
 size(w,h);location_origin_reframe(dx,dy);return true;}
static void resize(int w,int h,float anchor){assert(follow_world_resize(w,h,anchor,anchor));}
static void zoom(void){
 /* The same walk with and without a zoom: the view keeps the same world point. */
 double view[3];
 for(int pass=0;pass<3;pass++){
  start(1280,800,4096);walk_reset();for(int i=0;i<20;i++)walk(290,0,1./60);
  for(int i=0;i<20;i++){if(pass)resize(1280+(i+1)*16,800+(i+1)*10,pass==1?.5f:.2f);walk(290,0,1./60);assert(fabs(drawn_y)<=1);}
  view[pass]=(double)(location_origin_x-width/2);
 }
 assert(fabs(view[0]-view[1])<=1&&fabs(view[0]-view[2])<=1);
}
static void placed(void){
 /* A short hop eases in; a viewport or more is immediate. */
 start(1280,800,4096);px[1]=600;frame(1./60);
 if(EASED){assert(gone>500);double last=gone;for(int i=0;i<90;i++){frame(1./60);assert(gone<=last);last=gone;}}
 assert(gone==0);
 int whole=wholes;px[1]=600+1400;frame(1./60);assert(gone==0&&wholes==whole+1);
 /* A companion near and far. */
 start(1280,800,4096);px[2]=300;selected=2;frame(1./60);if(EASED)assert(gone>200);
 for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 px[1]=-1500;selected=1;frame(1./60);assert(gone==0);
 /* The view was centred by Home, a dialogue or a portrait: nothing swings on. */
 start(1920,1080,4096);walk_reset();for(int i=0;i<40;i++)walk(600,0,1./60);
 int64_t x,y;location_calc_dist_from_screen_center(tile[1],&x,&y);location_origin_scroll(x-px[1],y-py[1]);
 int64_t ox=location_origin_x;frame(1./60);if(EASED)assert(llabs(location_origin_x-ox)<=3);
 for(int i=0;i<60;i++)frame(1./60);assert(gone==0&&llabs(location_origin_x-ox)<=48);
 /* The view was left far from the actor: it eases back from rest. */
 location_origin_scroll(500,0);ox=location_origin_x;frame(1./60);if(EASED)assert(llabs(location_origin_x-ox)<=26);
 for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 location_origin_scroll(0,300);int64_t oy=location_origin_y;frame(1./60);if(EASED)assert(llabs(location_origin_y-oy)<=16);
 for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 /* A hop straight down. */
 py[1]+=300;frame(1./60);if(EASED)assert(gone>250);for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 /* A menu, a slide or tactical mode in mid-walk clears the state. */
 start(1920,1080,4096);walk_reset();for(int i=0;i<40;i++)walk(600,0,1./60);
 out=1+left_by++%10;ox=location_origin_x;for(int i=0;i<30;i++)frame(1./60);assert(location_origin_x==ox);
 int rx,ry;modern_follow_actor_render_offset(1,&rx,&ry);assert(!rx&&!ry);
 out=0;frame(1./60);if(EASED)assert(location_origin_x==ox);
 frame(1./60);if(EASED)assert(llabs(location_origin_x-ox)<=limit*.1);
 for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
}
/* A small map. The engine refuses a view beyond the upper sides and corners;
 * in the lower half it lets the view leave the map, and the actor stays centred. */
static void edges(void){
 static const struct {int row,d;bool refused;} cases[]={{32,5,true},{32,6,true},{32,7,true},{20,0,true},{20,4,true},{20,5,true},{20,7,true},
  {32,1,false},{32,2,false},{32,3,false},{44,0,false},{44,4,false}};
 for(int n=0;n<(int)(sizeof(cases)/sizeof(*cases));n++){
  int d=cases[n].d;double room=n>=7?900:cases[n].row*72;
  double c=cos(d*M_PI/4),s=sin(d*M_PI/4)*.5;start_at(1280,800,64,cases[n].row);walk_reset();
  reference_x=location_origin_x;reference_y=location_origin_y;reference_motion=pose;reference_active=true;
  int still=0,moved_after=0;int64_t ox,oy;
  for(int i=0;i<900&&fabs(walk_x)+2*fabs(walk_y)<room;i++){
   ox=location_origin_x;oy=location_origin_y;walk(290*c,290*s,1./60);
   bool refused=location_origin_x-width/2!=llround(sx)&&ox==location_origin_x&&oy==location_origin_y;
   int rx,ry;modern_follow_actor_render_offset(1,&rx,&ry);
   if(EASED)assert(drawn_x==(double)(location_origin_x-width/2-llround(sx))&&drawn_y==(double)(location_origin_y-height/2-llround(sy)));
   else if(refused)assert(!rx);
   if(ox==location_origin_x&&oy==location_origin_y)still++;else if(still>30)moved_after++;
   /* Never backwards, so it cannot tremble. */
   assert((location_origin_x-ox)*c<=1e-9&&(location_origin_y-oy)*s<=1e-9);
  }
  if(!cases[n].refused){assert(gone<=limit);for(int i=0;i<90;i++)frame(1./60);assert(gone==0&&location_origin_x==reference_x&&location_origin_y==reference_y);reference_active=false;continue;}
  assert(still>30&&!moved_after&&gone>limit+100);
  /* It stays there when the actor stops. */
  for(int i=0;i<12;i++)frame(1./60);
  ox=location_origin_x;oy=location_origin_y;for(int i=0;i<120;i++){frame(1./60);assert(ox==location_origin_x&&oy==location_origin_y);}
  assert(ox==reference_x&&oy==reference_y);
  /* The way back starts at rest and ends on the actor. */
  double before=0;bool free_=false;
  for(int i=0;i<900&&hypot(walk_x,walk_y)>20;i++){
   ox=location_origin_x;oy=location_origin_y;walk(-290*c,-290*s,1./60);
   double step=hypot((double)(location_origin_x-ox),(double)(location_origin_y-oy));
   if(EASED&&step>0&&!free_){free_=true;assert(step<=gone*.1+1);}
   if(EASED)assert(step-before<=gone*.1+12);
   before=step;
  }
  for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
  assert(location_origin_x==reference_x&&location_origin_y==reference_y);reference_active=false;
 }
 /* The map frees the view while the actor is far beyond the limit, also when
  * the viewport changed meanwhile: it starts at rest and never jumps. */
 for(int zoomed=0;zoomed<2;zoomed++)for(int side=-1;side<2;side+=2){
  start_at(1280,800,64,20);walk_reset();while(fabs(walk_x)<1000)walk(290*side,0,1./60);
  double before=0,first=-1;
  for(int i=0;i<300;i++){
   if(zoomed)resize(1280+(i%2)*16,800+(i%2)*10,.5f);
   int64_t vx=location_origin_x-width/2,vy=location_origin_y-height/2;double away=gone;walk(0,290,1./60);
   double step=hypot((double)(location_origin_x-width/2-vx),(double)(location_origin_y-height/2-vy));
   if(first<0&&step>0){first=away;assert(away>limit*3);}
   if(EASED)assert(step<=before+gone*.1+3);
   before=step;
  }
  assert(first>0);for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 }
 /* Along an edge: reported for the comparison with a locked view. */
 for(int d=0;d<8;d++)for(int turn=-1;turn<2;turn+=2){
  double c=cos(d*M_PI/4),s=sin(d*M_PI/4)*.5;start(1280,800,64);walk_reset();
  for(int i=0;i<330;i++)walk(290*c,290*s,1./60);
  double a=(d+2*turn)*M_PI/4;printf("along");
  int flips=0,sign=0;
  for(int i=0;i<200;i++){int64_t ox=location_origin_x;walk(290*cos(a),145*sin(a),1./60);
   int now=(location_origin_x>ox)-(location_origin_x<ox);if(now&&sign&&now!=sign)flips++;if(now)sign=now;printf(" %.0f",gone);}
  assert(flips<=1);puts("");
 }
}
/* Another camera takes over in this frame: it starts at an allowed place, where a
 * locked view would be, or where the view is already. Then the frame goes on. */
static int handed_over;
static void hand_over_by(int);
static void hand_over(void){for(int way=FREE;way<=OUTSIDE;way++)hand_over_by(way);}
static void hand_over_by(int way){
 bool reference_was_active=reference_active;reference_active=false;
 FollowEase kept=follow_ease;int64_t x=location_origin_x,y=location_origin_y;int w=width,h=height,all=wholes;
 int64_t goal_x=llround(kept.goal_x)+w/2,goal_y=llround(kept.goal_y)+h/2;
 modern_follow_camera_release();assert(location_origin_x==x&&location_origin_y==y&&follow_ease.time); /* Still following. */
 bool fine=location_origin_allowed(0,0);out=way;
 modern_follow_camera_release();assert(location_origin_allowed(0,0)&&!follow_ease.time);
 /* Each scroll works as it does from a locked view at the same place. */
 for(int d=0;d<8;d++){
  int64_t ax=location_origin_x,ay=location_origin_y;int sx_=(int[]){0,-1,-1,-1,0,1,1,1}[d]*20,sy_=(int[]){1,1,0,-1,-1,-1,0,1}[d]*20;
  location_origin_scroll(sx_,sy_);int64_t bx=location_origin_x,by=location_origin_y;
  location_origin_x=fine?x:goal_x;location_origin_y=fine?y:goal_y;location_origin_scroll(sx_,sy_);
  assert(bx==location_origin_x&&by==location_origin_y);location_origin_x=ax;location_origin_y=ay;}
 if(fine)assert(location_origin_x==x&&location_origin_y==y&&wholes==all);
 else{assert(location_origin_x==goal_x&&location_origin_y==goal_y&&wholes==all+1);handed_over++;}
 /* Again: nothing is left to go back to. */
 x=location_origin_x;y=location_origin_y;location_origin_scroll(7,-5);int64_t mx=location_origin_x,my=location_origin_y;
 modern_follow_camera_release();assert(location_origin_x==mx&&location_origin_y==my);
 if(!fine){
  /* Home or a dialogue has placed the view before the change was seen. */
  follow_ease=kept;location_origin_x=goal_x;location_origin_y=goal_y;location_origin_scroll(3,2);
  int64_t px_=location_origin_x,py_=location_origin_y;modern_follow_camera_release();assert(location_origin_x==px_&&location_origin_y==py_);
  /* A zoom in the same frame carries the goal along. */
  follow_ease=kept;location_origin_x=llround(kept.x)+w/2;location_origin_y=llround(kept.y)+h/2;resize(w+32,h+20,.4f);
  bool still=location_origin_allowed(0,0);modern_follow_camera_release();
  if(!still)assert(location_origin_x==goal_x+(int)((w+32)*.4f)-(int)(w*.4f)&&location_origin_y==goal_y+(int)((h+20)*.4f)-(int)(h*.4f));
  size(w,h);
  /* A view that something else has placed is left alone, wherever it is. */
  follow_ease=kept;location_origin_x=llround(kept.x)+w/2+3;location_origin_y=llround(kept.y)+h/2;mx=location_origin_x;my=location_origin_y;
  modern_follow_camera_release();assert(location_origin_x==mx&&location_origin_y==my);
 }
 follow_ease=kept;location_origin_x=llround(kept.x)+w/2;location_origin_y=llround(kept.y)+h/2;out=0;wholes=all;reference_active=reference_was_active;
}
/* Walks of four legs over small and large maps, from the middle, the sides and the
 * corners. The map refuses some places on the straight way to an allowed one. The
 * view passes over them softly and still ends where a locked one does. */
static void wander(void){
 int passed=0,far=0;unsigned seed=1;
 static const int from[9][2]={{2,2},{1,2},{3,2},{2,1},{2,3},{1,1},{3,3},{1,3},{3,1}};
 for(int n=0;n<4500;n++){
  int m=(int[]){64,96,256}[n/3%3],near_=m==256?24:m/3;
  int at[2];for(int i=0;i<2;i++){int k=from[n/9%9][i];at[i]=k==2?m/2:k==1?near_:m-near_;}
  do{for(int i=0;i<2;i++)at[i]+=(at[i]<m/2)-(at[i]>m/2); /* A place that the map allows. */
   start_on((int[]){800,1280,1920}[n%3],(int[]){600,800,1080}[n%3],m,at[0],at[1]);}while(!location_origin_allowed(0,0)&&(at[0]!=m/2||at[1]!=m/2));
  walk_reset();assert(location_origin_allowed(0,0));
  reference_x=location_origin_x;reference_y=location_origin_y;reference_motion=pose;reference_active=true;
  bool zooms=n%5==4;double before=0;int w0=width,h0=height;
  for(int leg=0;leg<4;leg++){
   seed=seed*1103515245u+12345;double a=(seed>>16)%8*M_PI/4,vx=290*cos(a),vy=145*sin(a);int count=20+(seed>>20)%150;
   for(int i=0;i<count;i++){
    double x=(at[1]-at[0])*40+walk_x+vx*.06,y=(at[0]+at[1])*20+walk_y+vy*.06;
    if((y-x/2)/40<1||(y+x/2)/40<1||(y-x/2)/40>m-1||(y+x/2)/40>m-1)break;
    seed=seed*1103515245u+12345;bool zoomed=zooms&&(seed>>16)%12==0;
    if(zoomed){int k=(int)(seed>>22)%9;resize(w0+k*32,h0+k*20,(seed>>28)%2?.5f:.2f);}
    int64_t ox=location_origin_x,oy=location_origin_y,rx=raw_x,ry=raw_y;double away=gone;walk(vx,vy,1./60);
    double step=hypot((double)(location_origin_x-ox),(double)(location_origin_y-oy));
    /* A locked view would cover a whole viewport at once as well. */
    bool immediate=gone<=48&&(llabs(rx)>=width-60||llabs(ry)>=height-60);if(immediate)far++;
    if(EASED&&!zoomed&&!immediate&&step>before+away*.12+4){fprintf(stderr,"walk %d frame %d: step %.0f after %.0f, away %.0f\n",n,i,step,before,away);exit(1);}
    if(!zooms){
     if(!location_origin_allowed(0,0)){assert(EASED);passed++;}
     if(EASED&&n%4==0)hand_over();}
    before=zoomed?1e9:step;}
  }
  walk_x=llround(walk_x);walk_y=llround(walk_y);for(int i=0;i<90;i++)frame(1./60);
  if(!zooms)assert(location_origin_allowed(0,0));
  if(location_origin_x!=reference_x||location_origin_y!=reference_y){fprintf(stderr,"legacy mismatch walk %d: %lld %lld vs %lld %lld\n",n,(long long)location_origin_x,(long long)location_origin_y,(long long)reference_x,(long long)reference_y);abort();}
  reference_active=false;
  printf("rest %lld %lld\n",(long long)location_origin_x,(long long)location_origin_y);
 }
 fprintf(stderr,"T %.2f: refused frames %d, handed over %d, immediate %d\n",T,passed,handed_over,far);
 if(EASED)assert(passed>300&&handed_over>60);
}
/* The map holds the view while the actor goes on and stops. */
static void hold_at_edge(void){
 start_at(1280,800,64,32);walk_reset();while(walk_y>-900)walk(0,-290,1./60);
 for(int i=0;i<60;i++)frame(1./60);assert(gone>limit&&!location_origin_allowed(raw_x,raw_y));
}
/* The real openings of the menu, the quit question and a slide show, in every frame of a
 * passage. Their own loops do not tick the camera, so it must be done at once. */
typedef uint32_t tig_art_id_t;typedef int tig_window_handle_t,tig_sound_handle_t;
typedef struct {int flags;TigRect rect;int background_color;} TigWindowData;
typedef enum {MM_TYPE_DEFAULT,MM_TYPE_IN_PLAY,MM_TYPE_IN_PLAY_LOCKED,MM_TYPE_OPTIONS} MainMenuType;
enum {MM_WINDOW_0,MM_WINDOW_MAINMENU_IN_PLAY,MM_WINDOW_MAINMENU_IN_PLAY_LOCKED,MM_WINDOW_OPTIONS,OBJ_HANDLE_NULL=0,TIG_OK=0,
 SLIDE_UI_TYPE_DEATH,SLIDE_UI_TYPE_END_GAME,SLIDE_UI_TYPE_CREDITS,MES_FILE_HANDLE_INVALID=-1,TIG_WINDOW_ALWAYS_ON_TOP,GRAVITY_CENTER_HORIZONTAL=1,GRAVITY_CENTER_VERTICAL};
static int mainmenu_ui_num_windows,mainmenu_ui_window_type,opened;static bool mainmenu_ui_in_play,dword_5C4004;
static void intgame_hide(void){}
static void sub_45B320(void){}
static void tig_art_interface_id_create(int a,int b,int c,int d,tig_art_id_t* id){*id=(tig_art_id_t)(a+b+c+d);}
static void tig_mouse_cursor_set_art_id(tig_art_id_t id){(void)id;}
static void inven_ui_destroy(void){}
static void mainmenu_ui_open(void){out=MENU;}
static void object_hover_obj_set(int64_t obj){(void)obj;}
static int tig_mouse_hide(void){return TIG_OK;}
static int tig_mouse_show(void){return TIG_OK;}
static void tig_debug_printf(const char* s){(void)s;}
static void modern_graphics_cancel(void){}
static int slide_ui_type,slide_ui_queue_size,slide_ui_slide_mes_file=MES_FILE_HANDLE_INVALID,slide_ui_queue[1];
static void slide_ui_queue_clear(void){}
static void slide_ui_prepare(int type){(void)type;assert(!follow_ease.time&&location_origin_allowed(0,0));opened++;}
static void slide_ui_enqueue(int n){(void)n;}
static bool slide_ui_get_assets(int a,char* b,size_t c,char* d,size_t e){(void)a;(void)b;(void)c;(void)d;(void)e;return false;}
static bool modern_ui_credits(int* q,int n,bool (*f)(int,char*,size_t,char*,size_t)){(void)q;(void)n;(void)f;return false;}
static void slide_ui_fade_out(void){}
static void slide_ui_fade_in(void){}
static void hrp_apply(TigRect* r,int g){(void)r;(void)g;}
static int tig_window_create(TigWindowData* d,int* h){(void)d;(void)h;return 1;}
static int tig_window_destroy(int h){return h;}
static int tig_window_display(void){return 0;}
/* The quit question: its loop shows the world, so the picture must be drawn before it. */
typedef struct {int num;const char* str;} MesFileEntry;typedef struct {int type;} TigMessage;
typedef enum {TIG_WINDOW_MODAL_DIALOG_CHOICE_OK,TIG_WINDOW_MODAL_DIALOG_CHOICE_CANCEL} TigWindowModalDialogChoice;
typedef struct {int type,x,y;const char* text;char keys[2];void* process;void (*redraw)(void);} TigWindowModalDialogInfo;
enum {TIG_WINDOW_MODAL_DIALOG_TYPE_OK_CANCEL,TIG_MESSAGE_QUIT=1,TIG_MESSAGE_REDRAW};
static int mainmenu_ui_mainmenu_mes_file,confirmation_choice,pending_action,button_count,pressed_action,answer;
static bool click_captured;static char confirmation_text[8];
static TigWindowModalDialogChoice mainmenu_ui_confirm(int num);
static bool modern_ui_enabled(void){return enabled;}
static bool modern_ui_menu_suspend(bool s){(void)s;assert(!"the classic question");return false;}
static void tig_window_modal_dialog(TigWindowModalDialogInfo* i,TigWindowModalDialogChoice* c){(void)i;(void)c;assert(!"the classic question");}
static void hrp_center(int* x,int* y){(void)x;(void)y;}
static void gamelib_redraw(void){}
static void mes_get_msg(int f,MesFileEntry* e){(void)f;e->str="?";}
static void from_game(const char* a,char* b,size_t n){(void)a;(void)n;b[0]=0;}
static void tig_ping(void){
 assert(out==CONFIRMING&&!modern_follow_camera_active()&&!follow_ease.time&&location_origin_allowed(0,0)&&redrawn==wholes);
 pending_action=answer;opened++;}
static void pad_ui_tick(void){}
static int tig_message_dequeue(TigMessage* m){(void)m;return 1;}
static void SDL_Delay(int n){(void)n;}
static void gsound_stop_all(int n){(void)n;}
static int gsound_play_music_indefinitely(const char* s,int n){(void)s;return n;}
static int tig_sound_destroy(int h){return h;}
static bool slide_ui_do_slide(int w,int s){(void)w;(void)s;return true;}
#undef confirming_menu
#define confirming_menu *question()
#define mainmenu_ui_active (out==MENU)
#define slide_ui_active *slide_flag()
static bool asking,sliding;
static bool* question(void){return &asking;}
static bool* slide_flag(void){return &sliding;}
/* The flags reach the production check of the mode through the way out. */
static void opening_release(void){
 if(sliding)out=SLIDE;else if(asking)out=CONFIRMING;
 modern_follow_camera_release();
}
#define modern_follow_camera_release opening_release
@OPENING@
#undef modern_follow_camera_release
static void open_loops(void){
 FollowEase kept=follow_ease;int64_t x=location_origin_x,y=location_origin_y;int all=wholes;
 int64_t goal_x=llround(kept.goal_x)+width/2,goal_y=llround(kept.goal_y)+height/2;bool fine=location_origin_allowed(0,0);
 for(int way=0;way<7;way++){
  if(way<4)mainmenu_ui_start((MainMenuType)way);
  else if(way==4){
   redrawn=-1;answer=450+opened%2;bool quit=mainmenu_ui_confirm_quit()==TIG_WINDOW_MODAL_DIALOG_CHOICE_OK;assert(quit==(answer==450));}
  else slide_ui_start(way==5?SLIDE_UI_TYPE_DEATH:SLIDE_UI_TYPE_END_GAME);
  assert(out==(way<4?MENU:way==4?CONFIRMING:SLIDE)&&!follow_ease.time&&location_origin_allowed(0,0));
  assert(location_origin_x==(fine?x:goal_x)&&location_origin_y==(fine?y:goal_y)&&wholes==all+!fine);
  assert(!asking&&!sliding);
  follow_ease=kept;location_origin_x=x;location_origin_y=y;out=0;wholes=all;opened++;
 }
}
/* The part of the picture that lies outside the map, by clipping it to the map. */
static double outside(int m){
 double p[16][2]={{0,0},{width,0},{width,height},{0,height}};int n=4;
 for(int side=0;side<4;side++){
  double q[16][2];int k=0;
  for(int i=0;i<n;i++){
   double d[2];for(int e=0;e<2;e++){double* v=p[(i+e)%n];double x=(v[0]-location_origin_x)/2,y=v[1]-location_origin_y;
    d[e]=side==0?y-x:side==1?y+x:side==2?m*40-(y-x):m*40-(y+x);}
   if(d[0]>=0){q[k][0]=p[i][0];q[k++][1]=p[i][1];}
   if((d[0]>=0)!=(d[1]>=0)){double t=d[0]/(d[0]-d[1]);for(int c=0;c<2;c++)q[k][c]=p[i][c]+(p[(i+1)%n][c]-p[i][c])*t;k++;}
  }
  n=k;memcpy(p,q,sizeof(p));
 }
 double a=0;for(int i=0;i<n;i++)a+=p[i][0]*p[(i+1)%n][1]-p[(i+1)%n][0]*p[i][1];
 return 1-fabs(a)/2/width/height;}
/* Straight passages between the upper and the lower half, both ways, left and right:
 * no stop, no jump, no more of the outside than at the worse end, and out of every
 * frame Follow can end. The actor hops, so the way is straight. */
static void passages(void){
 int found[2][2]={{0}};unsigned seed=7;
 for(int n=0;n<60000;n++){
  int m=(int[]){64,96,256}[n%3];int c[2][2];
  for(int e=0;e<2;e++){ /* Near the left or the right corner of the map. */
   int away=0,along=0;seed=seed*1103515245u+12345;away=3+(seed>>16)%(m==256?30:m/3);seed=seed*1103515245u+12345;along=(int)((seed>>16)%25)-12;
   int a=away,b=m-1-away;a+=along;b+=along;if(a<0)a=0;if(b>=m)b=m-1;if(b<0)b=0;if(a>=m)a=m-1;
   bool swap=n%2;c[e][0]=swap?a:b;c[e][1]=swap?b:a;}
  int k=n/3%3;start_on((int[]){800,1280,1920}[k],(int[]){600,800,1080}[k],m,c[0][0],c[0][1]);
  if(!location_origin_allowed(0,0))continue;
  int64_t dx,dy;location_calc_dist_from_screen_center(LOCATION_MAKE(c[1][0],c[1][1]),&dx,&dy);
  if(llabs(dx)>=width||llabs(dy)>=height||!location_origin_allowed(dx,dy))continue;
  bool crosses=false;for(int i=1;i<40;i++)crosses|=!location_origin_allowed(dx*i/40,dy*i/40);
  if(!crosses)continue;
  double from=outside(m);location_origin_reframe(dx,dy);double worse=fmax(from,outside(m));location_origin_reframe(-dx,-dy);
  int64_t end_x=location_origin_x+dx,end_y=location_origin_y+dy;tile[1]=LOCATION_MAKE(c[1][0],c[1][1]);
  FollowEase model=follow_ease;model.goal_x=end_x-width/2;model.goal_y=end_y-height/2;model.far=true;double left=1e9;
  int i=0;for(;i<70;i++){
   frame(1./60);
   if(EASED){ /* Precisely the ease, without a stop, a restart or a pull. */
    follow_camera_ease(&model,ns,T,limit);
    assert(location_origin_x-width/2==llround(model.x)&&location_origin_y-height/2==llround(model.y));
    int64_t loc;assert(location_at(width/2,height/2,&loc)&&outside(m)<=worse+.005&&gone<=left);
    assert(gone<left||gone<=6);left=gone;hand_over();open_loops();}
  }
  assert(location_origin_x==end_x&&location_origin_y==end_y&&gone==0);
  found[dy<0][n%2]++;
  if(EASED&&found[0][0]>12&&found[0][1]>12&&found[1][0]>12&&found[1][1]>12)break;
 }
 fprintf(stderr,"passages down %d %d, up %d %d\n",found[1][0],found[1][1],found[0][0],found[0][1]);
 for(int i=0;i<4;i++)assert(found[i/2][i%2]>=5);
}
static void zoom_and_external_placement(void){
 if(!EASED)return;
 hold_at_edge();int64_t ox=location_origin_x,oy=location_origin_y;FollowEase before=follow_ease;
 fail_resize=true;assert(!follow_world_resize(1312,820,.2f,.2f));fail_resize=false;
 assert(width==1280&&height==800&&location_origin_x==ox&&location_origin_y==oy);
 assert(follow_ease.zoom_x==before.zoom_x&&follow_ease.zoom_y==before.zoom_y);
 for(int external=0;external<2;external++)for(int tick=0;tick<2;tick++){
  hold_at_edge();
  location_origin_reframe(0,200);follow_ease.y+=200;
  assert(!location_origin_allowed(0,0));
  int64_t expected_x=llround(follow_ease.goal_x)+width/2;
  int64_t expected_y=llround(follow_ease.goal_y)+height/2;
  resize(1312,820,.2f);
  expected_x+=(int)(1312*.2f)-(int)(1280*.2f);
  expected_y+=(int)(820*.2f)-(int)(800*.2f);
  if(external)location_origin_reframe(3,2);
  int64_t x=location_origin_x,y=location_origin_y;
  assert(!location_origin_allowed(0,0));
  if(tick){frame(1./60);if(external){assert(location_origin_x==x&&location_origin_y==y);assert(llround(follow_ease.goal_x)+width/2==x&&llround(follow_ease.goal_y)+height/2==y);}else expected_x=llround(follow_ease.goal_x)+width/2,expected_y=llround(follow_ease.goal_y)+height/2;}
  out=FREE;modern_follow_camera_release();
  assert(location_origin_x==(external?x:expected_x)&&location_origin_y==(external?y:expected_y));
 }
}
static void map_changed(void){
 if(!EASED)return;
 /* Nobody is controlled any more in the middle of a passage. */
 hold_at_edge();int64_t goal_y=location_origin_y;location_origin_reframe(0,200);assert(!location_origin_allowed(0,0));
 follow_ease.y+=200;selected=0;modern_follow_camera_tick();selected=1;assert(location_origin_y==goal_y&&!follow_ease.time);
 for(int changed=0;changed<2;changed++){
  hold_at_edge();
  /* A stale goal 40 pixels away; the new map has put the view at the same place. */
  follow_ease.x=llround(follow_ease.x);follow_ease.y=llround(follow_ease.y);
  follow_ease.goal_x=follow_ease.x+40;follow_ease.speed_x=follow_ease.speed_y=0;follow_ease.goal_y=follow_ease.y;
  int64_t ox=location_origin_x,oy=location_origin_y;
  if(changed)modern_follow_camera_map_changed();
  for(int i=0;i<60;i++)frame(1./60);assert(!location_origin_allowed(raw_x,raw_y));
  assert(location_origin_y==oy&&location_origin_x==(changed?ox:ox+40));
 }
 /* The viewport shrinks below the way that is left: the rest is immediate. */
 hold_at_edge();int64_t place=location_origin_y-height/2;location_origin_reframe(0,790);follow_ease.y+=790;
 resize(1270,780,.5f);frame(1./60);assert(!location_origin_allowed(raw_x,raw_y)&&location_origin_y-height/2==place);
 /* The actor hops a viewport away to where the map refuses. The view still glides to
  * its place, and then the picture is drawn anew as for a locked view. */
 start_at(1280,800,64,32);py[1]=-300;frame(1./60);py[1]=-1500;int whole=wholes,some=scrolls;frame(1./60);
 assert(!location_origin_allowed(raw_x,raw_y)&&gone>=height&&wholes==whole&&scrolls==some+1);
 for(int i=0;i<90;i++)frame(1./60);whole=wholes;some=scrolls;frame(1./60);assert(wholes==whole+1&&scrolls==some);
 /* The view was placed elsewhere while the map holds it: it stays there. */
 hold_at_edge();
 int64_t ox=location_origin_x,was=location_origin_y;location_origin_scroll(0,-40);assert(location_origin_allowed(0,0));int64_t oy=location_origin_y;
 bool held=!location_origin_allowed(raw_x,raw_y);for(int i=0;i<60;i++)frame(1./60);assert(held&&location_origin_x==ox&&location_origin_y==oy&&oy==was-40);
}
/* A zoom at the pointer, away from the center, while the map holds the view. */
static void zoom_at_edge(void){
 for(int pass=0;pass<3;pass++){
  start_at(1280,800,64,32);walk_reset();while(walk_y>-900)walk(0,-290,1./60);
  for(int i=0;i<60;i++)frame(1./60);assert(gone>limit);int kept=0;
  if(pass==2){ /* The same while a menu is open. */
   out=1+left_by++%10;frame(1./60);resize(1200,750,.2f);int64_t ox=location_origin_x,oy=location_origin_y;out=0;
   for(int i=0;i<30;i++)frame(1./60);assert(!location_origin_allowed(raw_x,raw_y)&&location_origin_x==ox&&location_origin_y==oy);continue;}
  for(int i=1;i<=10;i++){
   resize(1280+(pass?32:-32)*i,800+(pass?20:-20)*i,.2f);int64_t ox=location_origin_x,oy=location_origin_y;frame(1./60);
   if(!location_origin_allowed(raw_x,raw_y)){assert(location_origin_x==ox&&location_origin_y==oy);kept++;}}
  assert(kept>3);for(int i=0;i<60;i++)frame(1./60);
  printf("rest %lld %lld\n",(long long)location_origin_x,(long long)location_origin_y);
 }
}
/* Even at under four frames per second the view follows and arrives. */
static void slow_frames(void){
 start(1920,1080,4096);walk_reset();for(int i=0;i<60;i++){walk(290,0,.3);assert(gone<=limit+1.5);}
 for(int i=0;i<4;i++)frame(.3);assert(gone==0);
}
/* The main menu and modal windows run loops of their own, without this tick. */
static void paused(void){
 for(int v=290;v<=870;v+=580){
  start(1920,1080,4096);walk_reset();
  for(int again=0;again<2;again++){
   for(int i=0;i<60;i++)walk(v,0,1./60);
   double behind=gone;int64_t ox=location_origin_x;ns+=5000000000;frame(1./60);
   if(EASED)assert(behind>20&&location_origin_x!=ox&&llabs(location_origin_x-ox)<=(behind+48)*.3);
   ox=location_origin_x;frame(1./60);if(EASED)assert(llabs(location_origin_x-ox)<=(behind+48)*.3);
  }
  for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 }
}
/* A teleport centers the view in the same frame as a zoom. */
static void placed_in_zoom(void){
 for(int way=0;way<3;way++)for(int ms=16;ms<=300;ms+=284){
  start(1280,800,4096);walk_reset();for(int i=0;i<30;i++)walk(way==2?0:290,way==2?145:0,1./60);
  tile[1]=way==0?LOCATION_MAKE(1000,1000):way==1?LOCATION_MAKE(2008,2088):LOCATION_MAKE(2098,2098);px[1]=py[1]=0;resize(1296,810,.5f);
  int64_t x,y;location_calc_dist_from_screen_center(tile[1],&x,&y);location_origin_scroll(x,y);
  frame(ms*.001);assert(gone==0);frame(1./60);assert(gone==0);
 }
}
/* A fast run along an edge, where the map refuses the actor and accepts him again:
 * on the way back the limit never pulls the view, also after a small step. */
static void run_along_edge(void){
 int back=0,small=0;unsigned seed=3;
 for(int n=0;n<900;n++){
  int m=n%2?64:96;start_at((int[]){800,1280,1920}[n%3],(int[]){600,800,1080}[n%3],m,m/2-6);walk_reset();
  double v=(int[]){290,580,870,1100}[n/3%4];bool returning=false;
  /* Every other run goes to the edge first, and then along it, in and out. */
  bool along=n/12%2;if(along)for(int i=0;i<400&&location_origin_allowed(raw_x,raw_y);i++)walk(0,-290,1./60);
  for(int leg=0;leg<6;leg++){
   seed=seed*1103515245u+12345;double a=along?(leg%2?1:n/24%2?.25:.75)*M_PI+(leg%2?(n/24%2?.25:-.25)*M_PI:0)+((int)((seed>>16)%9)-4)*.03:(seed>>16)%16*M_PI/8,vx=v*cos(a),vy=v*.5*sin(a);int count=15+(seed>>20)%60;
   for(int i=0;i<count;i++){
    double x=walk_x+vx*.06,y=(m-12)*20+walk_y+vy*.06;if((y-x/2)/40<1||(y+x/2)/40<1||(y-x/2)/40>m-1||(y+x/2)/40>m-1)break;
    FollowEase kept=follow_ease;walk(vx,vy,1./60);
    /* Only a viewport or more is not eased. */
    if(fabs(follow_ease.goal_x-kept.x)>=width-1||fabs(follow_ease.goal_y-kept.y)>=height-1){assert(!EASED||gone<=48);returning=false;continue;}
    /* The same frame by the ease alone. */
    FollowEase pure=kept;pure.goal_x=follow_ease.goal_x;pure.goal_y=follow_ease.goal_y;pure.far=true;follow_camera_ease(&pure,ns,T,1e9);
    if(EASED&&kept.refused&&!follow_ease.refused){
     returning=true;back++;double hop=hypot(pure.goal_x-kept.goal_x,pure.goal_y-kept.goal_y);
     if(hop<=48&&hypot(pure.x-pure.goal_x,pure.y-pure.goal_y)>limit)small++;}
    if(hypot(pure.x-pure.goal_x,pure.y-pure.goal_y)<=limit)returning=false;
    if(EASED&&(returning||follow_ease.refused))
     assert(fabs(follow_ease.x-pure.x)<1e-6&&fabs(follow_ease.y-pure.y)<1e-6);
    if(EASED&&follow_ease.refused)returning=false;
   }
  }
 }
 fprintf(stderr,"way back %d, small steps from beyond the limit %d\n",back,small);
 if(EASED)assert(back>100&&small>5);
}
/* A viewport or more between the view and its place is immediate, less is not. */
static void hops(void){
 for(int down=0;down<2;down++){
  int64_t* p=down?py:px;int hop=down?700:1200;start(1280,800,4096);
  p[1]=hop;int whole=wholes;frame(1./60);assert(wholes==whole);if(EASED)assert(gone>hop*.8);double left=gone;
  /* On time: 0.6 and 1.0 seconds from beyond the limit. */
  int n=1;for(;gone>1;n++){assert(n<100);frame(1./60);assert(gone<=left);left=gone;}
  if(EASED)assert(n/60.<=(T<.15?.6:1.));
  for(int i=0;i<30;i++)frame(1./60);assert(gone==0);
  p[1]=2*hop;frame(1./60);p[1]=3*hop;whole=wholes;frame(1./60);
  if(EASED)assert(gone==0&&wholes==whole+1);
  for(int i=0;i<90;i++)frame(1./60);assert(gone==0);
 }
 /* An immediate move leaves no speed behind for a walk the other way. */
 start(1280,800,4096);walk_reset();for(int i=0;i<60;i++)walk(870,0,1./60);
 px[1]+=1500;frame(1./60);assert(gone<=48);
 px[1]-=300;for(int i=0;i<20;i++){int64_t ox=location_origin_x;frame(1./60);assert(location_origin_x>=ox);}
}
/* After a hop in a fast walk the limit is off until the ease has come within it.
 * It comes back without a jump, and then holds in a fast walk too. */
static void hop_in_fast_walk(void){
 start(800,600,4096);walk_reset();for(int i=0;i<60;i++)walk(890,0,1./60);
 walk_x+=200;double step=0;int64_t ox;
 for(int i=0;i<150;i++){ox=location_origin_x;walk(i<75?890:200,0,1./60);double now=(double)llabs(location_origin_x-ox);
  if(EASED&&i>1)assert(now<=step+16);step=now;}
 for(int i=0;i<60;i++){walk(890,0,1./60);assert(hypot(drawn_x-clip_x,drawn_y-clip_y)<=limit+1.5);}
}
int main(void){open_ground();full_stop();turns();zoom();placed();edges();on_map=true;wander();passages();on_map=false;zoom_and_external_placement();map_changed();zoom_at_edge();slow_frames();paused();placed_in_zoom();hops();run_along_edge();hop_in_fast_walk();return 0;}
'''.replace('@LOCATION@',location).replace('@CAMERA@',camera).replace('@CONTEXT@',context).replace('@OPENING@',opening).replace('@PICTURES@',pictures)
flags=['-std=gnu17','-Wall','-Wextra','-Wno-unused-function','-Wno-unused-variable']
with tempfile.TemporaryDirectory(prefix='arcanum-follow-camera-') as folder:
 path=Path(folder);(path/'test.c').write_text(code);out={};rest={}
 for ease in ('0.0','0.10','0.18'):
  subprocess.run([*shlex.split(os.environ.get('CC','cc')),*flags,f'-DFOLLOW_CAMERA_SMOOTHING={ease}',str(path/'test.c'),'-lm','-o',str(path/'test')],check=True)
  lines=subprocess.run([str(path/'test')],check=True,stdout=subprocess.PIPE,text=True).stdout.splitlines()
  out[ease]=[l.split()[1:] for l in lines if l.startswith('along')];rest[ease]=[l for l in lines if l.startswith('rest')]
 # The eased view rests exactly where the locked one does. Along a map edge it is never
 # further away by more than its ordinary trail, a step of the walk and rounding.
 for ease in ('0.10','0.18'):
  assert len(rest[ease])==4502 and rest[ease]==rest['0.0']
  for eased,locked in zip(out[ease],out['0.0'],strict=True):
   worst=max(float(a)-float(b) for a,b in zip(eased,locked,strict=True))
   assert worst<=290*float(ease)+12.6,(ease,worst)
main=(root/'source/src/main.c').read_text()
loop=main[main.index('void main_loop(void)'):]
assert loop.index('gamelib_ping();')<loop.index('modern_follow_camera_tick()')<loop.index('iso_redraw();')
# The view is handed over before the tactical camera, a manual scroll or a new map can use it.
assert ui.index('modern_follow_camera_release();\n    tactical_tick();')>ui.index('\nvoid modern_ui_tick(void)')
for scroll in ('handle_keyboard_scroll','handle_mouse_scroll'):
 assert re.search(r'modern_follow_camera_release\(\);\n +'+scroll+r'\(\);',loop)
maps=(root/'source/src/game/map.c').read_text()
assert maps.index('location_limits_set(map_properties.width')<maps.index('modern_follow_camera_map_changed();')
assert '#define FOLLOW_CAMERA_SMOOTHING 0.18\n' in ui
# Nothing but the glide of Follow scrolls without the check at the map edge.
callers=[(path.name,line.strip()) for path in sorted((root/'source/src').rglob('*')) if path.suffix in ('.c','.inc')
 for line in path.read_text(errors='replace').splitlines() if 'scroll_view_by(' in line and not line.startswith('void ')]
assert callers==[('scroll.c','scroll_view_by(dx, dy, location_origin_scroll);'),('modern_ui.c','scroll_view_by(step_x, step_y, location_origin_reframe);')],callers
print('PASS: locked view unchanged; soft start, stop and turns within limits; frame rates, zoom, hops, companions, menus, pauses, map edges, passages, hand-overs and map changes')
