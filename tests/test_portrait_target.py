#!/usr/bin/env python3
"""Pointing at an opponent in the initiative bar shows them; one click acts on exactly them."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / "source/src/ui"
module = (ui / "modern_portrait_target.inc").read_text(encoding="utf-8")
combat = (ui / "modern_combat.inc").read_text(encoding="utf-8")
main = (ui / "modern_ui.c").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}", start) + 2] + "\n"


# Run the real portrait click, mouse button and pointer lines around the module.
click = combat[combat.index("    if(action>=1200 && action<1328){"):]
click = click[:click.index("\n    }\n") + 7]
handler = function(main, "static bool handle_ui_event(SDL_Event* event)")
buttons = handler[handler.index("    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {\n        mouse_x="):]
buttons = buttons[:buttons.index("\n    }\n") + 7]
outside = handler[handler.index("    if(event->type==SDL_EVENT_WINDOW_MOUSE_LEAVE)pointer_outside=true;"):]
outside = outside[:outside.index("pointer_outside=false;") + 23]
tick = function(combat, "static void tactical_tick(void)")
assert "portrait_target_reset();" in tick[:tick.index("enabled=true;")]
assert tick.index("tactical_count=combat_turn_order") < tick.index("tactical_page=i/10;") < tick.index("tactical_camera_tick();") < tick.index("portrait_target_tick();") < tick.index("SDL_GetTicks()-tactical_preview_time>=80")
preview = tick[tick.index("(tactical_aimed?"):]
preview = preview[:preview.index(";")]
over_hud = function(combat, "static bool tactical_preview_over_hud(void)")
draw = function(combat, "static void draw_tactical_preview(void)")
assert draw.index("draw_portrait_target();") < draw.index("if(!tactical_has_preview")
hud = function(combat, "static void draw_tactical_hud(void)")
assert "int64_t target=modern_portrait_target();" in hud and "if(obj==target){" in hud
pad = (ui / "modern_gamepad_ui.inc").read_text(encoding="utf-8")
assert "if(!target)target=pad_locked_portrait();" in hud
pad_tick = function(pad, "static void pad_ui_tick(void)")
assert pad_tick.index("pad_portrait_action(hit(mouse_x,mouse_y),true)") < pad_tick.index("modern_intgame_gamepad_combat();")
assert "if(!resizing && (pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))))pad_world_activate();" in pad_tick
intgame = (ui / "intgame.c").read_text(encoding="utf-8")
for name in ("void sub_551910(TigMessage* msg)", "void sub_553A70(TigMessage* msg)"):
    hover = function(intgame, name)
    assert hover.index("td.obj = chosen;") < hover.index("sub_57CCF0(") < hover.index("object_hover_obj_set(td.obj);")

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef struct { int x,y,width,height; } TigRect;
typedef struct { float x,y; } SDL_FPoint;
typedef struct { float x,y,w,h; } SDL_FRect;
typedef uint64_t Uint64; typedef uint32_t Uint32;
typedef struct { unsigned char r,g,b,a; } SDL_Color;
typedef struct { int value; } ObjectID;
typedef struct { int64_t obj,loc; bool is_loc; } TargetDescriptor;
typedef struct { int64_t target; } ModernCombatPreview;
typedef struct { int type; struct { float x,y; bool down; int button; } button; } SDL_Event;
enum { OBJ_HANDLE_NULL, HERO, ALLY, WOLF, BANDIT, GUARD, COUNT };
enum { OBJ_F_TYPE, OBJ_F_LOCATION, OBJ_F_OFFSET_X, OBJ_F_OFFSET_Y, OBJ_TYPE_PC=15, OBJ_TYPE_NPC=16 };
enum { INTGAME_MODE_MAIN, INTGAME_MODE_SPELL, INTGAME_MODE_SKILL, INTGAME_MODE_ITEM, INTGAME_MODE_DIALOG };
enum { SDL_BUTTON_LEFT=1, SDL_BUTTON_MIDDLE, SDL_BUTTON_RIGHT };
enum { SDL_EVENT_MOUSE_MOTION=1, SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_BUTTON_UP, SDL_EVENT_WINDOW_MOUSE_LEAVE,
    TIG_BUTTON_STATE_PRESSED=0, TIG_BUTTON_STATE_RELEASED };
typedef struct { bool invalid,dead,hidden,offscreen,surrendered,attacks,grudge; int64_t leader; int id; } Actor;
static Actor a[COUNT];
static struct { bool active; } gamepad;
static struct { bool moving; } tactical_camera;
static bool turns=true,ready=true,menu_open,hud=true,hud_hidden,journal,click_captured,pointer_outside,pad_cursor_mode,pad_radial;
static int panel_open,mode,orders,focused,shared,rings,outlines,logs;
static int64_t input=HERO,tactical_actor=HERO,tactical_pressed_actor=HERO,ordered,silhouette,looked;
static int64_t order[128]; static int tactical_count,tactical_page,ww=800,wh=600,pressed_action=-1,pressed_button,pending_action=-1;
static int maintained_pressed_id,maintained_page,maintained_count,maintained_ids[5]; static int64_t maintained_pressed_actor,maintained_actor;
static Uint64 now; static char logged[32];
static bool tactical_has_preview; static Uint64 tactical_preview_time;
static float mouse_x,mouse_y,canvas_w=1280,canvas_h=960; static void* renderer;
static bool obj_handle_is_valid(int64_t o){return o>0 && o<COUNT && !a[o].invalid;}
static int obj_field_int32_get(int64_t o,int f){assert(obj_handle_is_valid(o));return f==OBJ_F_TYPE?(o==HERO?OBJ_TYPE_PC:OBJ_TYPE_NPC):0;}
static int64_t obj_field_int64_get(int64_t o,int f){assert(obj_handle_is_valid(o) && f==OBJ_F_LOCATION);return o;}
static ObjectID obj_get_id(int64_t o){return (ObjectID){a[o].id};}
static bool objid_is_equal(ObjectID x,ObjectID y){return x.value==y.value;}
static bool critter_is_dead(int64_t o){return a[o].dead;}
static int64_t critter_pc_leader_get(int64_t o){return a[o].leader;}
static bool player_is_local_pc_obj(int64_t o){return o==HERO;}
static int64_t player_get_local_pc_obj(void){return HERO;}
static bool ai_surrendered(int64_t o,int64_t* s){assert(!s);return a[o].surrendered;}
static bool combat_attacks_party(int64_t o,int64_t who){assert(who && who==(input?input:HERO));return a[o].attacks;}
static bool ai_shitlist_has(int64_t o,int64_t pc){assert(pc==HERO);return a[o].grudge;}
static bool health_actor_revealed(int64_t o){return !a[o].hidden;}
static bool health_actor_visible(int64_t o,TigRect* r){*r=(TigRect){1,1,9,9};return !a[o].hidden && !a[o].offscreen;}
static bool tactical_active(void){return turns;}
static bool combat_panel_active(void){return turns;}
static bool mainmenu_ui_is_active(void){return menu_open;}
static int native_panel(void){return panel_open;}
static int64_t combat_input_actor(void){return input;}
static bool combat_input_ready(int64_t o){return ready && !tactical_camera.moving && o==input;}
static int intgame_mode_get(void){return mode;}
static bool tactical_region(float x,float y){(void)x;return y<76;}
static bool hud_region(float x,float y){return tactical_region(x,y);}
static int64_t combat_panel_held(void){return 0;} /* Covered by test_hit_target.py. */
static Uint32 world_buttons,hud_buttons;
#define SDL_BUTTON_MASK(b) (1u<<((b)-1))
static void combat_log_engagement(int64_t o,int64_t t,const char* s){assert(o==(input?input:HERO) && t);snprintf(logged,sizeof(logged),"%s",s);logs++;}
static void sub_54EA80(TargetDescriptor* t){assert(!t->is_loc);ordered=t->obj;orders++;}
static int64_t tactical_order_actor(int i){return i>=0 && i<tactical_count && obj_handle_is_valid(order[i])?order[i]:0;}
static Uint64 SDL_GetTicks(void){return now;}
static Uint32 held;
static Uint32 SDL_GetMouseState(float* x,float* y){assert(!x && !y);return held;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && y>=r.y && x<r.x+r.w && y<r.y+r.h;}
static int hotbar_offset(void){return 0;}
static void menu_button_sound(int x,int y){(void)x;(void)y;assert(0);}
static int64_t pad_target;
static ObjectID pad_target_id;
static int64_t pad_front_target(int64_t o){(void)o;return 0;}
static bool modern_gamepad_pointer_parked(void){return gamepad.active && (!pad_cursor_mode || pad_radial);}
""" + function(pad,"static bool pad_target_valid(int64_t actor)") + function(pad,"static bool pad_target_locked(void)") + function(pad,"static int64_t pad_locked_portrait(void)") + r"""
static bool combat_shared_turn_select(int64_t o){if(o!=ALLY)return false;shared++;return true;}
static void tactical_camera_focus(int64_t o,bool n){assert(o && !n);focused++;looked=o;tactical_camera.moving=true;}
static int hrp_iso_window_width_get(void){return 800;}
static int hrp_iso_window_height_get(void){return 600;}
static SDL_FPoint tactical_point(int64_t l){(void)l;return (SDL_FPoint){400,300};}
static void SDL_SetRenderDrawColor(void* r,int x,int y,int z,int w){(void)r;assert(x>200 && y<60 && z<60 && w==255);}
static void SDL_RenderLines(void* r,const SDL_FPoint* p,int n){(void)r;
 for(int i=0;i<n;i++)assert(fabsf(p[i].x-400)<=64 && fabsf(p[i].y-300)<=34);rings++;}
static void pad_draw_silhouette(int64_t o,TigRect r,float x,float y,SDL_Color c){(void)r;(void)x;(void)y;assert(c.r>200);silhouette=o;outlines++;}

static int64_t tactical_aimed; /* No party portrait here. */
static int64_t under=-1; /* -1: nothing a click would act on, 0: ground. */
static bool modern_combat_preview(ModernCombatPreview* p){p->target=under;return under>=0;}
static bool modern_combat_preview_at(ModernCombatPreview* p,int x,int y,int64_t t){(void)x;(void)y;p->target=t;return true;}
static void* world_sheet;
""" + function(combat, "static bool tactical_order_wide(void)") + function(combat, "static SDL_FRect tactical_order_rect(int column)") + module + over_hud + function(pad, "static bool pad_combat_preview(ModernCombatPreview* preview)") + r"""
/* The buttons as drawn: every fighter on the page, whoever they are. */
static int hit(float x,float y)
{
    for(int j=0;j<10;j++)if(tactical_order_actor(tactical_page*10+j) && inside(tactical_order_rect(j),x,y))return 1200+tactical_page*10+j;
    return -1;
}
static int64_t party_action_obj,party_menu_obj;
#define critter_is_active(actor) ((actor)==HERO)
#define party_region(x,y) false
#define party_button_object(x) 0
#define pad_front_target(actor) 0
#define follow_walk_stop() ((void)0)
#define modern_map_route_cancel_tracking() ((void)0)
#define modern_pad_barrier(gamepad) ((void)0)
#define modern_pad_log(...) ((void)0)
#define modern_intgame_gamepad_point(...) assert(0)
""" + function(pad,"static bool pad_portrait_action(int action,bool look)") + function(pad,"static void pad_world_activate(void)") + r"""
static bool click(int action)
{
""" + click + r"""
    return false;
}
static bool handle(SDL_Event* event)
{
    bool menu=false;
""" + outside + buttons + r"""
    return false;
}
static ModernCombatPreview tactical_preview;
/* One frame: the order is known, then the pending click runs. */
static void frame(void)
{
    now+=20;portrait_target_tick();
    if(pending_action>=0){int action=pending_action;pending_action=-1;assert(click(action));}
}
static void point(float x,float y){SDL_Event e={.type=SDL_EVENT_MOUSE_MOTION};handle(&e);mouse_x=x;mouse_y=y;frame();}
static float column(int j){SDL_FRect r=tactical_order_rect(j);return r.x+r.w/2;}
static void over(int j){point(column(j),40);}
static bool button(int which,bool down)
{
    SDL_Event e={down?SDL_EVENT_MOUSE_BUTTON_DOWN:SDL_EVENT_MOUSE_BUTTON_UP,{mouse_x*ww/canvas_w,mouse_y*wh/canvas_h,down,which}};
    held=down?held|1u<<which:held&~(1u<<which);
    return handle(&e);
}
static void press(int which){button(which,true);frame();}
static void release(int which){button(which,false);frame();}
static void tap(void){press(SDL_BUTTON_LEFT);release(SDL_BUTTON_LEFT);}
static void place(int64_t o){for(int i=0;i<tactical_count;i++)if(order[i]==o){over(i);return;}assert(0);}
static int64_t preview(void){tactical_preview.target=-9;bool ok=""" + preview + r""";return ok?tactical_preview.target:-1;}
static bool ring(void){int n=outlines;draw_portrait_target();return outlines>n;}
static void reset(void)
{
    memset(a,0,sizeof(a));for(int i=0;i<COUNT;i++)a[i].id=i;
    a[ALLY].leader=HERO;a[WOLF].attacks=a[BANDIT].grudge=true;
    turns=ready=hud=true;menu_open=hud_hidden=journal=gamepad.active=pointer_outside=tactical_camera.moving=pad_cursor_mode=pad_radial=false;pad_target=0;panel_open=mode=0;
    tactical_count=5;for(int i=0;i<5;i++)order[i]=i+1;tactical_page=0;
    input=tactical_actor=HERO;pressed_action=pending_action=-1;held=0;click_captured=false;under=-1;
    portrait_target_reset();point(640,500);now+=PORTRAIT_SETTLE;frame();
    orders=focused=shared=rings=outlines=logs=0;ordered=looked=0;
}
/* A left click that must not become an order, only show who was clicked. */
static void only_camera(int64_t o){int n=focused;tap();assert(!orders && focused==n+1 && looked==o);tactical_camera.moving=false;}
static void look(void)
{
    /* Pointing shows the opponent and moves nothing. */
    reset();assert(!modern_portrait_target() && !ring() && preview()==-1);
    place(WOLF);assert(modern_portrait_target()==WOLF && preview()==WOLF && !tactical_preview_over_hud());
    assert(ring() && rings==3 && silhouette==WOLF && !focused && !orders && !logs);
    /* It ends with the pointer, and the world takes over at once. */
    under=BANDIT;point(640,300);assert(!modern_portrait_target() && !ring() && preview()==BANDIT);
    under=0;assert(preview()==0);
    place(WOLF);over(6);assert(!modern_portrait_target() && tactical_preview_over_hud());
    point(column(2),12);assert(!modern_portrait_target());
    place(WOLF);tactical_has_preview=true;tactical_preview_time=now;place(BANDIT);
    assert(modern_portrait_target()==BANDIT && !tactical_has_preview && !tactical_preview_time);
    SDL_Event leave={.type=SDL_EVENT_WINDOW_MOUSE_LEAVE};handle(&leave);assert(!modern_portrait_target());
    place(BANDIT);assert(modern_portrait_target()==BANDIT);

    /* One click is one order on that character, without a camera move. */
    reset();place(WOLF);tap();assert(orders==1 && ordered==WOLF && !focused && !strcmp(logged,"portrait_order"));
    tap();assert(orders==2);place(BANDIT);tap();assert(orders==3 && ordered==BANDIT && !focused);
    for(int m=INTGAME_MODE_SPELL;m<=INTGAME_MODE_ITEM;m++){reset();mode=m;place(WOLF);tap();assert(orders==1 && ordered==WOLF);}
    reset();mode=INTGAME_MODE_DIALOG;place(WOLF);only_camera(WOLF);
    /* The pointer may leave between the release and the next frame. */
    reset();place(WOLF);press(SDL_BUTTON_LEFT);button(SDL_BUTTON_LEFT,false);mouse_y=300;frame();assert(orders==1 && ordered==WOLF);

    /* Off screen: described, then brought into view, then attacked. */
    reset();a[WOLF].offscreen=true;place(WOLF);assert(modern_portrait_target()==WOLF && preview()==WOLF && !ring() && !focused);
    only_camera(WOLF);assert(!strcmp(logged,"portrait_view"));a[WOLF].offscreen=false;tap();assert(orders==1 && ordered==WOLF);
    reset();a[WOLF].offscreen=true;place(WOLF);press(SDL_BUTTON_LEFT);a[WOLF].offscreen=false;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);a[WOLF].offscreen=true;release(SDL_BUTTON_LEFT);assert(!orders && looked==WOLF);
    /* Hidden from the party: nothing beyond what the bar shows. */
    reset();a[WOLF].hidden=true;place(WOLF);assert(!modern_portrait_target() && preview()==-1);only_camera(WOLF);

    /* No control: still described, never an order, not even a delayed one. */
    reset();ready=false;place(WOLF);assert(modern_portrait_target()==WOLF && ring());only_camera(WOLF);ready=true;frame();assert(!orders);
    reset();ready=false;place(WOLF);press(SDL_BUTTON_LEFT);ready=true;release(SDL_BUTTON_LEFT);assert(!orders && focused==1);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);ready=false;release(SDL_BUTTON_LEFT);assert(!orders && focused==1);
    reset();input=0;tactical_actor=WOLF;place(WOLF);assert(modern_portrait_target()==WOLF && ring());only_camera(WOLF);
    input=tactical_actor=HERO;frame();assert(!orders);tap();assert(orders==1);

    /* Press and release belong together: portrait, button, actor and mode. */
    reset();place(WOLF);press(SDL_BUTTON_LEFT);place(BANDIT);release(SDL_BUTTON_LEFT);assert(!orders && !focused);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);point(640,300);release(SDL_BUTTON_LEFT);assert(!orders && !focused);
    reset();point(640,300);assert(!button(SDL_BUTTON_LEFT,true));place(WOLF);release(SDL_BUTTON_LEFT);assert(!orders && !focused);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);input=tactical_actor=ALLY;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();mode=INTGAME_MODE_SPELL;place(WOLF);press(SDL_BUTTON_LEFT);mode=INTGAME_MODE_MAIN;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);order[2]=BANDIT;order[3]=WOLF;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);a[WOLF].id=99;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();tactical_count=15;for(int i=5;i<15;i++)order[i]=i==12?BANDIT:GUARD;
    place(WOLF);press(SDL_BUTTON_LEFT);tactical_page=1;release(SDL_BUTTON_LEFT);assert(!orders && !focused);
    reset();tactical_count=15;for(int i=5;i<15;i++)order[i]=i==12?BANDIT:GUARD;
    tactical_page=1;over(2);assert(modern_portrait_target()==BANDIT);now+=PORTRAIT_SETTLE;tap();assert(orders==1 && ordered==BANDIT);

    /* The bar moves under a still pointer: a repeated click spares the next one. */
    reset();place(WOLF);tap();assert(orders==1);
    order[2]=BANDIT;tactical_count=3;frame();assert(modern_portrait_target()==BANDIT);
    for(int i=0;i<20;i++){tap();now+=200;frame();}
    assert(orders==1 && !focused && !strcmp(logged,"portrait_ignored"));
    press(SDL_BUTTON_LEFT);for(int i=0;i<100;i++)frame();
    release(SDL_BUTTON_LEFT);assert(orders==1 && !focused);
    now+=PORTRAIT_SETTLE;tap();assert(orders==2 && ordered==BANDIT);
    /* Even while a camera move takes the clicks. */
    order[2]=WOLF;frame();for(int i=0;i<20;i++){held=1;frame();held=0;now+=200;frame();}
    tap();assert(orders==2);now+=PORTRAIT_SETTLE;tap();assert(orders==3 && ordered==WOLF);
    /* Pointing at another portrait is a choice: no wait. */
    reset();place(WOLF);order[2]=BANDIT;order[3]=WOLF;frame();over(3);tap();assert(orders==1 && ordered==WOLF);
    /* So does a fighter who joins, or combat that starts, under the pointer. */
    reset();tactical_count=2;over(2);tactical_count=5;frame();tap();assert(!orders && !focused);
    reset();portrait_target_reset();mouse_x=column(2);mouse_y=40;frame();tap();assert(!orders && !focused);

    /* The right button only looks, on a complete click, at opponents. */
    reset();mode=INTGAME_MODE_SPELL;place(WOLF);press(SDL_BUTTON_RIGHT);assert(!focused);release(SDL_BUTTON_RIGHT);
    assert(!orders && focused==1 && looked==WOLF && mode==INTGAME_MODE_SPELL);
    reset();place(ALLY);press(SDL_BUTTON_RIGHT);release(SDL_BUTTON_RIGHT);assert(!shared && !focused);
    reset();place(GUARD);press(SDL_BUTTON_RIGHT);release(SDL_BUTTON_RIGHT);assert(!focused);
    reset();place(WOLF);press(SDL_BUTTON_RIGHT);order[2]=ALLY;release(SDL_BUTTON_RIGHT);assert(!focused && !shared && !orders);
    reset();place(WOLF);press(SDL_BUTTON_MIDDLE);release(SDL_BUTTON_MIDDLE);assert(!focused && !orders);
    reset();place(WOLF);press(SDL_BUTTON_RIGHT);press(SDL_BUTTON_LEFT);release(SDL_BUTTON_RIGHT);assert(!orders && !focused);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);press(SDL_BUTTON_RIGHT);release(SDL_BUTTON_LEFT);assert(!orders);

    /* Party members, bystanders, the surrendered and the dead keep their portrait's use. */
    reset();place(HERO);assert(!modern_portrait_target());only_camera(HERO);
    place(ALLY);assert(!modern_portrait_target());tap();assert(!orders && shared==1);
    a[ALLY].grudge=true;tap();assert(!orders && shared==2 && !modern_portrait_target());
    place(GUARD);assert(!modern_portrait_target());only_camera(GUARD);
    reset();a[WOLF].surrendered=true;place(WOLF);assert(!modern_portrait_target());only_camera(WOLF);
    reset();a[WOLF].dead=true;place(WOLF);assert(!modern_portrait_target());only_camera(WOLF);
    reset();place(WOLF);press(SDL_BUTTON_LEFT);a[WOLF].surrendered=true;release(SDL_BUTTON_LEFT);assert(!orders);
    reset();place(WOLF);a[WOLF].invalid=true;assert(!modern_portrait_target() && !ring());

    /* No bar, no target. */
    reset();place(WOLF);turns=false;assert(!modern_portrait_target());turns=true;
    menu_open=true;assert(!modern_portrait_target());menu_open=false;panel_open=2;assert(!modern_portrait_target());panel_open=0;
    journal=true;assert(!modern_portrait_target());journal=false;hud_hidden=true;assert(!modern_portrait_target());hud_hidden=false;
    hud=false;assert(!modern_portrait_target());hud=true;assert(modern_portrait_target()==WOLF);
    /* A parked controller cursor must never displace a locked R3 target. */
    gamepad.active=true;pad_target=BANDIT;pad_target_id=obj_get_id(BANDIT);
    assert(!modern_portrait_target() && !ring() && preview()==BANDIT && pad_locked_portrait()==BANDIT);
    pad_world_activate();frame();assert(orders==1 && ordered==BANDIT);
    for(int m=INTGAME_MODE_MAIN;m<=INTGAME_MODE_ITEM;m++){
        reset();gamepad.active=pad_cursor_mode=true;mode=m;place(WOLF);
        pointer_outside=true; /* physical mouse outside, stick cursor still active */
        assert(modern_portrait_target()==WOLF && ring() && preview()==WOLF && !tactical_preview_over_hud());
        pad_world_activate();frame();assert(orders==1 && ordered==WOLF && !focused);
        assert(pad_portrait_action(hit(mouse_x,mouse_y),true));frame();
        assert(focused==1 && looked==WOLF && orders==1 && mode==m);
    }
    reset();gamepad.active=pad_cursor_mode=true;place(WOLF);a[WOLF].offscreen=true;
    pad_world_activate();frame();assert(!orders && focused==1 && looked==WOLF);
    reset();gamepad.active=pad_cursor_mode=true;place(WOLF);pad_world_activate();
    order[2]=BANDIT;order[3]=WOLF;frame();assert(!orders && !focused);
    pad_world_activate();frame();assert(!orders);
    now+=PORTRAIT_SETTLE;pad_world_activate();frame();assert(orders==1 && ordered==BANDIT);
    reset();gamepad.active=pad_cursor_mode=true;place(ALLY);assert(!pad_portrait_action(hit(mouse_x,mouse_y),true));
    pad_world_activate();frame();assert(shared==1 && !orders && !focused);
    reset();gamepad.active=pad_cursor_mode=true;place(WOLF);pad_radial=true;
    assert(!modern_portrait_target() && !ring());
    reset();place(WOLF);press(SDL_BUTTON_LEFT);gamepad.active=pad_cursor_mode=true;
    release(SDL_BUTTON_LEFT);assert(!orders && !focused);
}
int main(void)
{
    look();
    /* With the painted bar up to five fighters have wider seats. */
    world_sheet=&now;look();
    reset();assert(tactical_order_rect(1).w==150 && tactical_order_rect(4).x+150<(canvas_w+930)/2);
    tactical_count=6;order[1]=WOLF;order[2]=ALLY;order[5]=GUARD;frame();assert(tactical_order_rect(1).w==74);
    /* One of six goes: the seats grow under a still pointer, and a click meant for another counts for nothing. */
    over(3);now+=PORTRAIT_SETTLE;frame();assert(modern_portrait_target()==BANDIT);
    tactical_count=5;frame();assert(modern_portrait_target()==WOLF);tap();assert(!orders && !focused);
    now+=PORTRAIT_SETTLE;tap();assert(orders==1 && ordered==WOLF);
    puts("PASS: initiative bar targeting");
}
"""

with tempfile.TemporaryDirectory(prefix="arcanum-portrait-target-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable", "-Wno-unused-function",
                    "-Wno-misleading-indentation", "test.c", "-lm", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], cwd=path, check=True)
