#!/usr/bin/env python3
"""Authored draw-only Q4 trial: production interpolation and damage helpers.

The tiny raster fixture is not the engine's tile renderer; native Classic/HD
incremental/full pixel comparisons remain part of the trial acceptance.
"""
from pathlib import Path
import os, shlex, subprocess, tempfile
ROOT = Path(__file__).resolve().parents[1]
core = (ROOT / 'source/src/game/object_walk_smoothing.inc').read_text()
obj = (ROOT / 'source/src/game/object.c').read_text()
anim = (ROOT / 'source/src/game/anim.c').read_text()
main = (ROOT / 'source/src/main.c').read_text()
pad = (ROOT / 'source/src/ui/modern_gamepad_ui.inc').read_text()
ui = (ROOT / 'source/src/ui/modern_ui.c').read_text()
def body(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}', start) + 2]
ring = body(obj, 'static bool object_hover_draw_rect(TigRect* rect, tig_art_id_t art_id)')
follow_expand = body(ui, 'static TigRect follow_rect_expand(TigRect r, int pad)')
assert 'object_get_rect(pc, 0x7, &pre_rect);' in ui
assert 'object_get_rect(pc, 0x7, &post_rect);' in ui
assert 'pre_rect = follow_rect_expand(pre_rect, 56);' in ui
assert 'post_rect = follow_rect_expand(post_rect, 56);' in ui
assert 'iso_invalidate_rect(&shifted_last);' in ui
assert 'iso_invalidate_rect(&pre_rect);' in ui
assert 'iso_invalidate_rect(&post_rect);' in ui

assert 'object_get_rect(obj_node->obj, 0, &obj_rect);' in obj
assert 'object_get_draw_rect(obj_node->obj, 0, &eye_candy_rect);' in obj
assert obj.count('modern_follow_actor_render_offset(obj, &follow_dx, &follow_dy);') == 1
assert 'object_hover_draw_rect(&rect, object_hover_underlay_art_id)' in obj
assert 'object_hover_draw_rect(&rect, object_hover_overlay_art_id)' in obj
assert 'if (!sub_443880(rect, object_hover_underlay_art_id))' in obj
assert 'TigRect rect;object_get_rect(obj,0,&rect);' in pad
health = (ROOT / 'source/src/ui/modern_floating_health.inc').read_text()
assert 'object_get_rect(actor,0,rect);' in health
assert 'object_get_draw_rect(f->actor, 0, &rect);' in health
assert 'health_actor_visible(pad_target,&rect)' in pad
assert 'health_actor_visible(obj,&rect)' in pad
assert anim.count('{ WALK_TRIAL_MOVE, { AGDATA_SELF_OBJ, -1 }') == 3
assert 'bool continued = sub_4305D0(run_info);' in anim
assert 'modern_follow_camera_tick());\n#ifdef ARC_WALK_SMOOTHING_TRIAL\n        object_walk_tick();\n#endif\n        iso_redraw();' in main

harness=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned tig_art_id_t;
typedef struct {int x,y,width,height;} TigRect;
typedef struct {int offset_x,offset_y;} TigArtFrameData;
typedef struct ObjectWalkSample {
 int64_t obj,x,y;int map;tig_art_id_t aid;uint64_t started,epoch;bool valid;
} ObjectWalkSample;
enum {OBJ_F_TYPE,OBJ_F_FLAGS,OBJ_F_SPELL_FLAGS,OBJ_F_LOCATION,OBJ_F_OFFSET_X,OBJ_F_OFFSET_Y,OBJ_F_CURRENT_AID};
enum {OF_OFF=1,OF_DESTROYED=2,OF_EXTINCT=4,OF_DONTDRAW=8,OF_INVISIBLE=16, OSF_INVISIBLE=32};
enum { TIG_ART_ANIM_WALK=1, TIG_ART_ANIM_RUN=2, TIG_OK=0 };
typedef struct { bool live; int tx,ty,dx,dy,flags,spell; unsigned aid; } Actor;
static Actor actors[4];
static int64_t ox,oy,follow;
static int follow_x,follow_y;
static void location_xy(int64_t loc,int64_t* x,int64_t* y){
 int a=(int)(loc>>32), b=(int)(loc&0xffffffff);
 *x=ox+40*(b-a-1);*y=oy+20*(b+a);
}
static int64_t obj_field_int64_get(int64_t a,int key){
 assert(key==OBJ_F_LOCATION);
 return ((int64_t)actors[a].tx<<32) | (uint32_t)actors[a].ty;
}
static void modern_follow_actor_render_offset(int64_t obj,int* x,int* y){
 *x=obj==follow?follow_x:0; *y=obj==follow?follow_y:0;
}
static int64_t object_hover_obj=1;
static bool sub_443880(TigRect* r,tig_art_id_t aid){
 (void)aid;
 int64_t obj=object_hover_obj;
 if(!obj||!actors[obj].live||actors[obj].flags||actors[obj].spell){*r=(TigRect){0};return false;}
 int64_t x,y;location_xy(obj_field_int64_get(obj,OBJ_F_LOCATION),&x,&y);
 *r=(TigRect){(int)x+actors[obj].dx+30,(int)y+actors[obj].dy+35,40,9};
 return true;
}
static void object_get_rect(int64_t obj,unsigned flags,TigRect* r){
 if(!actors[obj].live || actors[obj].flags || actors[obj].spell){*r=(TigRect){0};return;}
 int64_t x,y;location_xy(obj_field_int64_get(obj,OBJ_F_LOCATION),&x,&y);
 int fx,fy;modern_follow_actor_render_offset(obj,&fx,&fy);
 *r=(TigRect){(int)x+actors[obj].dx+fx+40,(int)y+actors[obj].dy+fy+20,20,20};
 /* Model existing 0x7 union of baseline sprite and unshifted art ring. */
 TigRect ring;
 if(flags && obj==object_hover_obj && sub_443880(&ring,0)){
  int right=r->x+r->width>ring.x+ring.width?r->x+r->width:ring.x+ring.width;
  int bottom=r->y+r->height>ring.y+ring.height?r->y+r->height:ring.y+ring.height;
  if(ring.x<r->x)r->x=ring.x;
  if(ring.y<r->y)r->y=ring.y;
  r->width=right-r->x;r->height=bottom-r->y;
 }
}
#ifdef ARC_WALK_SMOOTHING_TRIAL
static int mapid=1;
static bool context=true,map_valid=true,fast;
static uint64_t now=1000;
static uint64_t SDL_GetTicks(void){return now;}
static int map_current_map(void){return mapid;}
static bool map_is_valid(void){return map_valid;}
static bool modern_walk_smoothing_allowed(void){return context;}
static bool modern_follow_actor_compensated(int64_t obj){return obj==follow;}
static bool sub_4B8040(int64_t obj){(void)obj;return fast;}
static bool gamelib_in_load(void){return false;}
static bool gamelib_in_reset(void){return false;}
static bool obj_handle_is_valid(int64_t obj){return obj>0&&obj<4&&actors[obj].live;}
static bool obj_type_is_critter(int x){return x==1;}
static int obj_field_int32_get(int64_t a,int key){
 switch(key){case OBJ_F_TYPE:return 1;case OBJ_F_FLAGS:return actors[a].flags;case OBJ_F_SPELL_FLAGS:return actors[a].spell;
 case OBJ_F_OFFSET_X:return actors[a].dx;case OBJ_F_OFFSET_Y:return actors[a].dy;case OBJ_F_CURRENT_AID:return actors[a].aid;default:abort();}
}
static void location_origin_get(int64_t* x,int64_t* y){*x=ox;*y=oy;}
static bool roof_is_covered_loc(int64_t loc,bool ignored){(void)loc;(void)ignored;return false;}
static int tig_art_id_anim_get(tig_art_id_t aid){return aid/100;}
static tig_art_id_t tig_art_id_frame_inc(tig_art_id_t aid){return aid+1;}
static int art_dx=8, art_dy=0;
static int tig_art_frame_data(tig_art_id_t aid,TigArtFrameData* d){(void)aid; *d=(TigArtFrameData){art_dx,art_dy};return TIG_OK;}
enum {W=512,H=384};
static unsigned char dirty[H][W], canvas[H][W], oracle[H][W];
static void invalidate(TigRect* r){
 for(int y=0;y<H;y++)for(int x=0;x<W;x++)
  if(x>=r->x&&x<r->x+r->width&&y>=r->y&&y<r->y+r->height)dirty[y][x]=1;
}
static void (*object_iso_invalidate_rect)(TigRect*)=invalidate;
#endif
''' +core+'\n'+ring+r'''
static void actor(int id,int a,int b,int x,int y,int aid){
 actors[id]=(Actor){true,a,b,x,y,0,0,(unsigned)aid};
}
static void same(TigRect a,TigRect b){assert(a.x==b.x&&a.y==b.y&&a.width==b.width&&a.height==b.height);}
static void ring_and_outline(int dx,int dy){
 TigRect raw,shown,outline,base;
 assert(sub_443880(&raw,0));
 assert(object_hover_draw_rect(&shown,0));
 raw.x+=dx;raw.y+=dy;same(raw,shown);
 object_get_rect(object_hover_obj,0,&base);object_get_draw_rect(object_hover_obj,0,&outline);
 #ifdef ARC_WALK_SMOOTHING_TRIAL
 if(object_hover_obj!=follow){base.x+=dx;base.y+=dy;}
 #endif
 same(base,outline);
}
static void base_and_draw(int obj,int shift_x,int shift_y){
 TigRect a,b,c;object_get_rect(obj,0,&a);object_get_draw_rect(obj,0,&b);object_get_rect(obj,0,&c);same(a,c);
 if(a.width&&a.height){a.x+=shift_x;a.y+=shift_y;}same(a,b);
 int dx,dy;object_draw_anchor_offset(obj,&dx,&dy);
 assert(dx==(obj==follow?follow_x:shift_x)&&dy==(obj==follow?follow_y:shift_y));
}
#ifdef ARC_WALK_SMOOTHING_TRIAL
''' +follow_expand+r'''
static void paint(unsigned char target[H][W]){
 memset(target,0,H*W);
 TigRect ring;
 if(object_hover_draw_rect(&ring,0)){
  for(int y=0;y<H;y++)for(int x=0;x<W;x++)
   if(x>=ring.x&&x<ring.x+ring.width&&y>=ring.y&&y<ring.y+ring.height)target[y][x]=3;
 }
 for(int obj=1;obj<=2;obj++){
  TigRect r;object_get_draw_rect(obj,0,&r);
  for(int y=0;y<H;y++)for(int x=0;x<W;x++)
   if(x>=r.x&&x<r.x+r.width&&y>=r.y&&y<r.y+r.height)target[y][x]=(unsigned char)obj;
 }
}
static void compare(void){
 paint(oracle);
 for(int y=0;y<H;y++)for(int x=0;x<W;x++)if(dirty[y][x])canvas[y][x]=oracle[y][x];
 assert(!memcmp(canvas,oracle,sizeof(canvas)));memset(dirty,0,sizeof(dirty));
}
static void tick(unsigned dt){now+=dt;object_walk_tick();compare();}
static void follow_ring_move(int dx,int dy){
 /* Existing Follow uses old/new 0x7 bounds plus 56px, enough for the
  * <=48px compensated ring even if it lies outside the sprite rectangle. */
 TigRect before,after,old_ring,new_ring;
 object_get_rect(follow,0x7,&before);
 assert(object_hover_draw_rect(&old_ring,0));
 before=follow_rect_expand(before,56);
 follow_x=dx;follow_y=dy;
 object_get_rect(follow,0x7,&after);
 assert(object_hover_draw_rect(&new_ring,0));
 after=follow_rect_expand(after,56);
 assert(old_ring.x>=before.x&&old_ring.y>=before.y&&old_ring.x+old_ring.width<=before.x+before.width&&old_ring.y+old_ring.height<=before.y+before.height);
 assert(new_ring.x>=after.x&&new_ring.y>=after.y&&new_ring.x+new_ring.width<=after.x+after.width&&new_ring.y+new_ring.height<=after.y+after.height);
 invalidate(&before);invalidate(&after);compare();ring_and_outline(dx,dy);base_and_draw(follow,0,0);
}

static void reset(void){
 object_walk_reset();memset(actors,0,sizeof(actors));ox=oy=100;follow=0;follow_x=follow_y=0;context=map_valid=true;fast=false;mapid=1;now+=2000;
 actor(1,1,1,19,0,100);actor(2,2,6,0,0,200);paint(canvas);memset(dirty,0,sizeof(dirty));
}
static void step(int id,bool normalise,int duration){
 ObjectWalkSample sample=object_walk_sample_begin(id);
 TigRect prior;object_get_rect(id,0x7,&prior);
 if(id==follow)prior=follow_rect_expand(prior,56);
 invalidate(&prior);
 actors[id].aid++;actors[id].dx+=art_dx;actors[id].dy+=art_dy;
 if(normalise){actors[id].ty++;actors[id].dx-=40;actors[id].dy-=20;}
 TigRect next;object_get_rect(id,0x7,&next);
 if(id==follow)next=follow_rect_expand(next,56);
 invalidate(&next);
 object_walk_sample_end(sample,duration,true);
}
int main(void){
 reset();step(1,true,100);tick(0);base_and_draw(1,-8,0);ring_and_outline(-8,0);tick(50);base_and_draw(1,-4,0);ring_and_outline(-4,0);tick(50);base_and_draw(1,0,0);ring_and_outline(0,0);
 reset();step(2,false,30);tick(0);base_and_draw(2,-8,0);tick(15);base_and_draw(2,-4,0);tick(15);base_and_draw(2,0,0);
 reset();follow=1;follow_x=6;follow_y=-4;paint(canvas);step(1,true,100);tick(0);base_and_draw(1,0,0);ring_and_outline(6,-4);
 follow_ring_move(48,-48);follow_ring_move(-48,48);follow_ring_move(0,0);
 reset();step(1,true,100);tick(0);follow=1;tick(1);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);walk_destroyed(1);actors[1].live=false;tick(1);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);step(1,false,100);tick(1);base_and_draw(1,0,0);assert(walk_exclusions[WALK_OVERLAP]>0);
 reset();step(1,true,100);tick(99);step(1,false,100);tick(0);base_and_draw(1,-8,0);
 reset();step(1,true,100);tick(0);context=false;tick(1);base_and_draw(1,0,0);context=true;tick(100);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);fast=true;tick(1);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);mapid++;tick(1);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);actors[1].flags=OF_INVISIBLE;tick(1);base_and_draw(1,0,0);
 reset();step(1,true,801);tick(0);base_and_draw(1,0,0);
 reset();ObjectWalkSample stale=object_walk_sample_begin(1);object_walk_reset();actors[1].aid++;actors[1].dx+=8;
 memset(dirty,1,sizeof(dirty));object_walk_sample_end(stale,100,true);tick(0);base_and_draw(1,0,0);
 reset();step(1,true,100);tick(0);actors[1].aid=300;tick(1);base_and_draw(1,0,0);
 reset();art_dx=80;step(1,false,100);tick(0);base_and_draw(1,0,0);art_dx=8;
 reset();step(1,true,100);tick(0);TigRect r;object_get_rect(1,0,&r);walk_pick_log(1,r.x,r.y,&r);walk_report();
 puts("PASS: actual Q4 offset/damage functions; authored incremental raster parity, normalized step, exclusions and Follow exclusivity");
 return 0;
}
#else
int main(void){
 actor(1,1,1,19,0,100);base_and_draw(1,0,0);ring_and_outline(0,0);follow=1;follow_x=6;follow_y=-4;base_and_draw(1,0,0);ring_and_outline(0,0);
 puts("PASS: build option off; draw anchor/rect retain baseline Follow values");return 0;
}
#endif
'''
with tempfile.TemporaryDirectory(prefix='arcanum-walk-trial-') as tmp:
    p=Path(tmp);(p/'walk.c').write_text(harness)
    cc=shlex.split(os.environ.get('CC','cc'))
    for enabled in (False,True):
        out=p/'walk'
        subprocess.run([*cc,'-std=c17','-Wall','-Wextra','-Werror',*(['-DARC_WALK_SMOOTHING_TRIAL'] if enabled else []),str(p/'walk.c'),'-o',str(out)],check=True)
        subprocess.run([str(out)],check=True)
