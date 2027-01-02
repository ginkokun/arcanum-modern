#!/usr/bin/env python3
"""Turns show points, targets, refusals and called shots in one place."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / "source/src/ui"


def read(name):
    return (ui / name).read_text(encoding="utf-8")


def function(text, signature):
    start = text.index("\n" + signature + "\n{") if signature.endswith(")") else text.index("\n" + signature)
    return text[start:text.index("\n}", start) + 2] + "\n"


panel, combat, intgame = read("modern_combat_panel.inc"), read("modern_combat.inc"), read("intgame.c")
held = read("modern_hit_target.inc")
code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
#define SDL_strlcpy(d,s,n) snprintf(d,n,"%s",s)
#define tr(fr,en) en
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
typedef int64_t ObjectID;
typedef struct {int type;struct {int scancode;} key;} SDL_Event;
enum {SDL_EVENT_KEY_DOWN=1,SDL_SCANCODE_ESCAPE,SDL_SCANCODE_A};
enum {HIT_LOC_TORSO,HIT_LOC_HEAD,HIT_LOC_ARM,HIT_LOC_LEG,ITEM_INV_LOC_WEAPON=0,TC_RANGE=0};
typedef struct {int64_t actor,target,location;int kind,cost,range,count,chance;bool reachable,resources,skill_blocked,in_range,blocked,affordable;} ModernCombatPreview;
static ModernCombatPreview tactical_preview;
static struct {int64_t actor;char text[64];unsigned long long time;} combat_refusal;
static unsigned long long SDL_GetTicks(void){return 10000;}
static struct {bool active;} gamepad;
static struct {int64_t object;SDL_FRect panel;} hover_hold;
static float canvas_w=1600,canvas_h=900,mouse_x,mouse_y;
static bool enabled=true,active=true,valid=true,journal,hud_hidden,native,tactical_has_preview;
static int64_t input=1,generation=7;
static int round_number=3,points=10,held=-1,tactical_count;
static unsigned long long tactical_preview_time;
static bool tactical_active(void){return active;}
static int64_t combat_input_actor(void){return input;}
static int combat_turn_based_turn_get(void){return round_number;}
static int combat_action_points_get(void){return points;}
static bool obj_handle_is_valid(int64_t o){return valid && o;}
static ObjectID obj_get_id(int64_t o){return o+generation;}
static bool objid_is_equal(ObjectID a,ObjectID b){return a==b;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static bool native_panel(void){return native;}
static bool native_menu(void){return false;}
enum {SDL_SCANCODE_COMMA=54,SDL_SCANCODE_PERIOD,SDL_SCANCODE_SLASH};
static bool tig_kb_is_key_pressed(int key){return held>=0 && key==SDL_SCANCODE_COMMA+held;}
static int64_t item_wield_get(int64_t a,int s){(void)a;(void)s;return 0;}
static bool intgame_firearms_requirement(int64_t a,int64_t w,char* t,size_t n){(void)a;(void)w;snprintf(t,n,"Firearms");return true;}
static void from_game(const char* s,char* t,size_t n){snprintf(t,n,"%s",s);}
static const char* tactical_text(int i){return i?"AP":"Out of range";}
static SDL_FRect bottom_bar_rect(int a,int b,int c,int d){(void)a;(void)b;(void)c;(void)d;return (SDL_FRect){300,700,1000,200};}
enum {GREEN,ORANGE,RED,GREY,EMPTY,KINDS};
static int cells[KINDS],outlined;
static void fill(SDL_FRect r,SDL_Color c);
static void outline(SDL_FRect r,SDL_Color c){(void)r;(void)c;outlined++;}
"""
code += r"""
typedef struct {float x,y;} SDL_FPoint;
static SDL_FRect combat_row_rect(void){return (SDL_FRect){0};} /* the painted keys: tests/world_panels */
enum {TC_AP=1};
static void *world_sheet,*slip_sheet;static int slips; /* the painted look */
static void hud_slip(SDL_FRect r){assert(r.w>0);slips++;}
static void world_thread(SDL_FRect r,SDL_Color c){assert(r.w>0 && c.a);}
static bool tires;static bool combat_tires(const ModernCombatPreview* p){(void)p;return tires;} /* tests/test_combat_spending.py */
static SDL_FRect tactical_quote_rect;static bool tactical_log_open,over_hud;static char label[900];
static bool hud_region(float x,float y){(void)x;(void)y;return over_hud;}
static bool pad_target_locked(void){return false;}
static SDL_FPoint tactical_point(int64_t l){(void)l;return (SDL_FPoint){0};}
static SDL_FRect button_text_bounds(int f,const char* t){(void)f;return (SDL_FRect){0,0,(float)strlen(t)*9,16};}
static SDL_FRect fight_log_rect(void){return (SDL_FRect){300,400,1000,250};}
static const char* modern_intgame_text(int n){assert(n==20);return "To Hit:";}
static const char* game_text(const char* t){return t;}
static void combat_text(int f,const char* t,SDL_FRect r,int align,SDL_Color c,float most){(void)f;(void)r;(void)align;(void)c;(void)most;snprintf(label,sizeof(label),"%s",t);}
"""
code += panel[panel.index("static const SDL_Color POINTS_LEFT"):panel.index("/* Empty outside turns.")]
code += re.search(r"static struct \{[^}]*\} combat_aim;\n", held)[0]
code += "static bool hover_panel_covers(float x,float y){return hover_hold.object && inside(hover_hold.panel,x,y);}\n"
for name in ["int modern_aim_choice(int64_t target)", "static void combat_aim_set(int64_t target,int location)",
             "static SDL_FRect combat_points_rect(void)", "static SDL_FRect combat_end_turn_rect(void)",
             "static bool combat_points_region(float x,float y)", "static int64_t combat_panel_held(void)",
             "static bool combat_panel_escape(const SDL_Event* event)", "static bool combat_refused(void)",
             "static bool combat_cost_known(void)", "static const char* combat_refusal_shown(int64_t actor)", "static const char* combat_reason(void)",
             "static void draw_combat_cells(SDL_FRect r,int points,int maximum,int cost,int left,bool refused,bool mine)",
             "static void draw_combat_cost(const ModernCombatPreview* p)"]:
    code += function(held if "\n" + name + "\n{" in held else panel, name)
code += "static void combat_aim_clear(void)" + held.split("static void combat_aim_clear(void)")[1].split("\n")[0] + "\n"
code += function(combat, "static SDL_FRect tactical_order_frame(void)")
code += function(intgame, "static int intgame_called_shot(int64_t target)")
code += r"""
static void fill(SDL_FRect r,SDL_Color c)
{
    (void)r;const SDL_Color kinds[]={POINTS_LEFT,POINTS_SPENT,POINTS_MISSING,POINTS_WAITING,POINTS_EMPTY};
    for(int i=0;i<KINDS;i++)if(!memcmp(&c,&kinds[i],sizeof(c)))cells[i]++;
}
static void drawn(int have,int most,int cost,bool refused,bool mine,int green,int orange,int red,int grey,int empty,int lines)
{
    memset(cells,0,sizeof(cells));outlined=0;
    draw_combat_cells((SDL_FRect){0,0,400,16},have,most,cost,refused?have:SDL_max(0,have-cost),refused,mine);
    assert(cells[GREEN]==green && cells[ORANGE]==orange && cells[RED]==red && cells[GREY]==grey && cells[EMPTY]==empty && outlined==lines);
}
static ModernCombatPreview fine(void)
{
    return (ModernCombatPreview){.actor=1,.target=5,.kind=1,.cost=4,.range=1,.reachable=true,.resources=true,.in_range=true,.affordable=true};
}
static void reason(const char* expected)
{
    const char* text=combat_reason();
    assert(expected?text && !strcmp(text,expected):!text);
}
static void quoted(const char* expected)
{
    label[0]=0;tactical_quote_rect=(SDL_FRect){0};draw_combat_cost(&tactical_preview);assert(!strcmp(label,expected));
    SDL_FRect q=tactical_quote_rect;if(*expected)assert(q.x>=8 && q.y>=8 && q.x+q.w<=canvas_w-8 && q.y+q.h<=canvas_h-6);
}
int main(void)
{
    /* The choice belongs to one target, one acting character and one round. */
    assert(intgame_called_shot(5)==HIT_LOC_TORSO);
    combat_aim_set(5,HIT_LOC_HEAD);
    assert(intgame_called_shot(5)==HIT_LOC_HEAD && intgame_called_shot(6)==HIT_LOC_TORSO && intgame_called_shot(0)==HIT_LOC_TORSO);
    held=2;assert(intgame_called_shot(5)==HIT_LOC_LEG);held=-1;
    input=2;assert(!modern_aim_choice(5));input=1;
    round_number++;assert(!modern_aim_choice(5));round_number--;
    active=false;assert(!modern_aim_choice(5));active=true;
    gamepad.active=true;assert(modern_aim_choice(5)==HIT_LOC_HEAD);gamepad.active=false; /* Chosen with the stick and A. */
    enabled=false;assert(!modern_aim_choice(5));enabled=true;
    generation++;assert(!modern_aim_choice(5));generation--; /* The handle was given to somebody else. */
    valid=false;assert(!modern_aim_choice(5));valid=true;
    combat_aim_set(6,HIT_LOC_ARM);assert(modern_aim_choice(6)==HIT_LOC_ARM && !modern_aim_choice(5));
    combat_aim_set(6,HIT_LOC_TORSO);assert(!modern_aim_choice(6));
    combat_aim_set(6,HIT_LOC_LEG);combat_aim_clear();assert(!modern_aim_choice(6));

    /* Colours always add up to the points and the cost. */
    drawn(11,11,7,false,true,4,7,0,0,0,0);
    drawn(11,11,0,false,true,11,0,0,0,0,0);
    drawn(6,11,2,false,true,4,2,0,0,5,0);
    drawn(11,11,14,false,true,0,11,3,0,0,0);
    drawn(11,11,7,true,true,11,0,0,0,0,7);
    drawn(4,5,0,false,false,0,0,0,4,1,0);
    drawn(0,5,0,false,true,0,0,0,0,5,0);

    /* Each reason once, and only true ones. */
    tactical_preview=fine();reason(NULL);assert(!combat_refused() && combat_cost_known());
    tactical_preview.reachable=false;reason("No path");assert(combat_refused() && !combat_cost_known());
    tactical_preview.blocked=true;tactical_preview.range=10;reason("Line of sight blocked");assert(combat_refused() && combat_cost_known());
    tactical_preview.in_range=false;reason("Out of range (10)  ·  Line of sight blocked");
    tactical_preview.blocked=false;reason("Out of range (10)");
    tactical_preview=fine();tactical_preview.resources=false;reason("Insufficient fatigue");assert(combat_refused());
    tactical_preview=fine();tactical_preview.cost=12;reason("2 AP short, paid with Fatigue");assert(!combat_refused());
    tactical_preview.affordable=false;reason("2 AP short");tires=true;reason("2 AP short, still costs Fatigue");tires=false;
    tactical_preview.skill_blocked=true;reason("Firearms");assert(combat_refused() && !combat_cost_known());

    /* A refused order is said for a moment, and only to the character it was given to. */
    assert(!combat_refusal_shown(0));
    combat_refusal.actor=1;combat_refusal.time=9000;snprintf(combat_refusal.text,sizeof(combat_refusal.text),"2 AP > 0 AP");
    assert(combat_refusal_shown(1) && !combat_refusal_shown(2));
    combat_refusal.time=6000;assert(!combat_refusal_shown(1));

    /* At the pointer the cost alone. With the interface hidden nothing else shows the chance or a refusal. */
    mouse_x=700;mouse_y=880;tactical_preview=fine();tactical_preview.chance=65;
    quoted("4 AP");assert(tactical_quote_rect.y+tactical_quote_rect.h<combat_points_rect().y);
    hud_hidden=true;quoted("4 AP  ·  To Hit: 65%");
    tactical_preview.chance=-1;tactical_preview.count=3;quoted("~4 AP");
    tactical_preview.cost=12;quoted("~12 AP  ·  2 AP short, paid with Fatigue");
    tactical_preview.reachable=false;quoted("No path");
    hud_hidden=false;quoted("");
    tactical_preview=fine();over_hud=true;quoted("");over_hud=false;tactical_preview.cost=0;quoted("0 AP"); /* a thrown grenade */
    tactical_preview.kind=0;quoted("");

    /* The bar and the whole End turn button take their own clicks, only in turns. */
    SDL_FRect bar=combat_points_rect(),end=combat_end_turn_rect();
    assert(bar.y+bar.h<=702 && combat_points_region(bar.x+1,bar.y+1) && combat_points_region(bar.x+bar.w-1,bar.y+5));
    assert(combat_points_region(end.x,end.y) && combat_points_region(end.x+end.w,end.y+end.h));
    assert(!combat_points_region(bar.x-2,bar.y+5) && !combat_points_region(bar.x+50,bar.y-1));
    hud_hidden=true;assert(!combat_points_region(bar.x+1,bar.y+1));hud_hidden=false;
    active=false;assert(!combat_points_region(bar.x+1,bar.y+1));active=true;

    /* Escape gives the panel back once, then opens the menu as before. */
    SDL_Event escape={SDL_EVENT_KEY_DOWN,{SDL_SCANCODE_ESCAPE}},other={SDL_EVENT_KEY_DOWN,{SDL_SCANCODE_A}};
    hover_hold.object=5;hover_hold.panel=(SDL_FRect){500,750,400,100};
    mouse_x=100;assert(!combat_panel_held() && !combat_panel_escape(&escape));
    mouse_x=600;mouse_y=800;assert(combat_panel_held()==5 && !combat_panel_escape(&other));
    active=false;assert(!combat_panel_escape(&escape));active=true;
    native=true;assert(!combat_panel_escape(&escape));native=false;
    assert(combat_panel_escape(&escape) && !combat_panel_held() && !combat_panel_escape(&escape));

    /* As long as the fighters, starting at the same place, never past ten. */
    tactical_count=4;SDL_FRect four=tactical_order_frame();
    tactical_count=10;SDL_FRect ten=tactical_order_frame();
    tactical_count=23;SDL_FRect more=tactical_order_frame();
    assert(four.x==ten.x && four.w==150+4*78 && ten.w==930 && more.w==930);
    /* The painted board has one length. */
    world_sheet=&points;tactical_count=4;assert(tactical_order_frame().w==930);world_sheet=NULL;
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-combat-panel-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu17", "-Wall", "-Wextra", "-Werror",
                    "-Wno-misleading-indentation", "-Wno-format-truncation", "-Wno-unused-variable",
                    "test.c", "-lm", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], check=True)

# One panel: no other text over the fight than the cost at the pointer.
preview = function(combat, "static void draw_tactical_preview(void)")
assert "hud_panel" not in preview and "text_" not in preview and "draw_combat_cost(p);" in preview
assert "hud_panel" not in panel and panel.count("draw_hit_hint(") == 1
# The painted row stands instead of the former one, never beside it, and counts like it.
content = function(panel, "static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)")
assert "if(world_sheet)draw_combat_row(actor,ready);\n    else {\n        draw_combat_points(actor,ready);\n        draw_combat_toggles(content);\n    }" in content
row = read("modern_combat_scale.inc")
assert "combat_spending(p, refused)" in row and "SDL_max(5, stat_level_get(actor, STAT_SPEED))" in row and "SDL_max(5,stat_level_get(actor,STAT_SPEED))" in panel
assert "if(world_sheet)draw_combat_painted(details,reason,info);\n        else draw_combat_subject(details,reason,info);" in content
assert "if(world_sheet)draw_combat_painted_actor(" in content and "info,details->hit.shown);" in content and content.count("hover_panel_drawn(") == 1
# Outside fights the original description box stays.
assert "hover_hold" not in read("modern_bottom_bar.inc") and "bullseye" not in read("modern_bottom_bar.inc")
# Every order, the cursor and the chance use the same answer.
assert "intgame_called_shot()" not in intgame and intgame.count("intgame_called_shot(") == 5
aim = combat[combat.index("action>=COMBAT_AIM_ACTION"):]
assert aim.startswith("action>=COMBAT_AIM_ACTION && action<COMBAT_AIM_ACTION+4){combat_aim_set(combat_panel_held(),")
# A portrait aimed at and the explanation of a symbol end with the turns.
tick = function(combat, "static void tactical_tick(void)")
over = tick[tick.index("if(!active){"):tick.index("tactical_was_active=false;return;")]
assert "tactical_aimed=OBJ_HANDLE_NULL;hit_hint_visible=false;" in over and "combat_aim_clear();" in over
# The next turn starts without the refusals of the last one.
assert "if(combat_refusal.actor!=actor)combat_refusal.text[0]=0;" in tick[tick.index("if(actor!=tactical_actor){"):]
assert "combat_refusal.actor=actor;" in function(combat, "void modern_combat_rejected(int64_t actor,int64_t target,int reason,int required)")
print("PASS: points, panel, refusals, called shots and Escape during turns")
