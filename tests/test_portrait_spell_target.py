#!/usr/bin/env python3
"""A party portrait clicked while targeting stands for its figure, the hero's too."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
party = (root / "source/src/ui/modern_party.inc").read_text(encoding="utf-8")
# The real portrait dispatch, without drawing or event handling.
module = party[party.index("static void party_control_portrait("):party.index("static int64_t party_button_object(")]
start = module.index("    if(action==1948){")
module = module[:start] + module[module.index("    if(action>=1940"):]

# The quote follows the portrait too: the real gate, choice and place of the preview.
combat = (root / "source/src/ui/modern_combat.inc").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}", start) + 2] + "\n"


aimed = function(party, "static int64_t party_aimed(void)")
gate = function(combat, "static bool tactical_preview_over_hud(void)")
tick = function(combat, "static void tactical_tick(void)")
choice = tick[tick.index("(tactical_aimed?"):]
choice = choice[:choice.index(";")]
settle = "    tactical_aimed=party_aimed();\n"
assert tick.index(settle) < tick.index("tactical_preview_over_hud()")
draw = function(combat, "static void draw_tactical_preview(void)")
assert "hud_panel" not in draw
# The panel describes the target, so its portrait does not open a second box.
subject = function((root / "source/src/ui/modern_portrait_target.inc").read_text(encoding="utf-8"), "int64_t modern_combat_subject(void)")
assert "pc!=tactical_aimed" in party and "obj!=tactical_aimed" in party and party.count("party_tip(detail,") == 2

# The engine's own dispatch, which must explain a refusal like a click on the figure.
intgame = (root / "source/src/ui/intgame.c").read_text(encoding="utf-8")
start = intgame.index("void sub_54EA80(TargetDescriptor* td)\n{")
dispatch = "static " + intgame[start:intgame.index("\n}\n", start) + 3]

# Confirm on a controller, whose pointer the right stick moves over the portraits.
pad = (root / "source/src/ui/modern_gamepad_ui.inc").read_text(encoding="utf-8")
confirm = function(pad, "static void pad_world_activate(void)")

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define OBJ_HANDLE_NULL 0
enum { HERO=1, ALLY, STRANGER, GONE };
enum { OBJ_F_LOCATION };
enum { INTGAME_MODE_MAIN, INTGAME_MODE_SPELL, INTGAME_MODE_SKILL, INTGAME_MODE_ITEM, INTGAME_MODE_DIALOG, INTGAME_MODE_QUANTITY };
typedef struct { int64_t obj,loc; bool is_loc; } TargetDescriptor;
static int64_t party_action_obj,input=HERO,hero=HERO,targeted,selected;
static bool turns,ready=true,refuse,dialog_refused;
static int mode,targets,selects,focused,shared;
static bool party_has_points(int64_t o){(void)o;return false;}
static void modern_follower_command(int64_t o,int c){(void)o;(void)c;assert(0);}
static void modern_party_set_grouped(int64_t o,bool g){(void)o;(void)g;assert(0);}
static bool modern_party_detached(int64_t o){(void)o;return false;}
static int party_page;
static int64_t player_get_local_pc_obj(void){return hero;}
static bool player_is_local_pc_obj(int64_t o){return o==HERO;}
static int64_t critter_pc_leader_get(int64_t o){return o==ALLY?HERO:0;}
static bool obj_handle_is_valid(int64_t o){return o>0 && o<GONE;}
static int64_t obj_field_int64_get(int64_t o,int f){(void)f;return o;}
static void location_origin_set(int64_t l){(void)l;}
static int64_t combat_input_actor(void){return input;}
static bool combat_input_ready(int64_t o){return ready && o==input;}
static bool tactical_active(void){return turns;}
static bool combat_panel_active(void){return turns;}
static int intgame_mode_get(void){return mode;}
static bool modern_party_select(int64_t o){
    selects++;
    if(mode==INTGAME_MODE_DIALOG){dialog_refused=true;return false;}
    if(o!=selected || !o)mode=INTGAME_MODE_MAIN; /* selecting drops the chosen spell */
    selected=o;return true;
}
static void combat_log_control(int64_t a,int64_t b,const char* s){(void)a;(void)b;(void)s;}
static bool combat_shared_turn_select(int64_t o){shared++;return o==ALLY;}
static void tactical_camera_focus(int64_t o,bool n){assert(o && !n);focused++;}
static void target_descriptor_set_obj(TargetDescriptor* td,int64_t o){td->obj=o;td->is_loc=false;}
/* The engine keeps the spell when it refuses the target. */
typedef struct { int64_t field_0,field_8; TargetDescriptor* td; } S4F2680;
static uint64_t rejection,last_rejection;static int healed;
static bool combat_turn_based_is_active(void){return turns;}
static int64_t combat_turn_based_whos_turn_get(void){return input;}
static uint64_t target_last_rejection_get(void){return last_rejection;}
static void target_last_rejection_clear(void){last_rejection=0;}
static void spell_ui_error_target_not_damaged(void){healed++;}
static bool sub_4F2680(S4F2680* a){
    assert(!a->td->is_loc && a->field_0==input && a->field_8==input);targeted=a->td->obj;targets++;
    if(refuse && rejection)last_rejection=rejection;
    return !refuse;
}
static void applied(int m){assert(mode==m);mode=INTGAME_MODE_MAIN;}
static void spell_ui_apply(TargetDescriptor* td){(void)td;applied(INTGAME_MODE_SPELL);}
static void skill_ui_apply(TargetDescriptor* td){(void)td;applied(INTGAME_MODE_SKILL);}
static void item_ui_apply(TargetDescriptor* td){(void)td;applied(INTGAME_MODE_ITEM);}
static void sub_54ED30(TargetDescriptor* td){(void)td;assert(0);}
typedef struct { float x,y,w,h; } SDL_FRect;
typedef struct { int64_t target; } ModernCombatPreview;
static struct { bool active; } gamepad;
static int64_t party_menu_obj,party_members[2]={ALLY,HERO};
static int party_count=1,over=-1;static bool pad_locked;
static float mouse_x,mouse_y;
static ModernCombatPreview tactical_preview;
static bool party_region(float x,float y){(void)x;(void)y;return over>=0;}
static bool hud_region(float x,float y){(void)x;(void)y;return over!=-1;}
#define tactical_region hud_region
static bool drawing; /* The list of buttons starts empty. */
static int hit(float x,float y){(void)x;(void)y;return drawing?-1:over;}
static bool pad_target_locked(void){return pad_locked;}
static int64_t modern_portrait_target(void){return OBJ_HANDLE_NULL;}
static int64_t combat_panel_held(void){return OBJ_HANDLE_NULL;}
static bool parked;static bool modern_gamepad_pointer_parked(void){return parked;}
static int64_t locked_on;static int64_t pad_locked_portrait(void){return locked_on;}
static bool pad_combat_preview(ModernCombatPreview* p){p->target=GONE;return true;}
static bool modern_combat_preview(ModernCombatPreview* p){p->target=STRANGER;return true;}
static bool portrait_target_preview(ModernCombatPreview* p){return modern_combat_preview(p);}
static bool modern_combat_preview_at(ModernCombatPreview* p,int x,int y,int64_t o){assert(!x && !y && o);p->target=o;return true;}
static SDL_FRect bottom_bar_rect(float x,float y,float w,float h){return (SDL_FRect){x,685+y,w,h};}
""" + dispatch + r"""
static bool combat_realtime_active(void){return false;}
static int64_t modern_party_selected(void){return 0;}
static bool modern_party_can_control(int64_t o){(void)o;return true;}
static void follow_walk_stop(void){}
static int party_companion_rows(void){return 6;}
static bool party_active(void){return true;}
""" + module + party[party.index("static int64_t party_button_object("):party.index("/* Whoever a click on the portrait")] + aimed + "static int64_t tactical_aimed;\n" + subject + gate + r"""
static int64_t tactical_pressed_actor;
static int pending_action=-1;static bool pad_cursor_mode=true;static int64_t pad_target;
static bool critter_is_active(int64_t o){return o==input;}
static bool pad_portrait_action(int action,bool look){assert(!look);return action>=1200 && action<1328;}
static bool pad_target_valid(int64_t actor){(void)actor;return false;}
static int64_t pad_front_target(int64_t actor){(void)actor;return 0;}
#define modern_map_route_cancel_tracking() ((void)0)
#define modern_pad_barrier(gamepad) ((void)0)
#define modern_pad_log(...) ((void)0)
#define modern_intgame_gamepad_point(...) assert(0)
""" + confirm + r"""
/* Whose price is shown, or nobody's. */
static int64_t quoted(int button)
{
    over=button;
""" + settle + r"""    drawing=true;bool hidden=tactical_preview_over_hud();drawing=false;
    assert(hidden==tactical_preview_over_hud());if(hidden)return 0;
    tactical_preview.target=0;return """ + choice + r"""?tactical_preview.target:0;
}
static void quotes(void)
{
    turns=true;
    party_menu_obj=0;
    for(mode=INTGAME_MODE_SPELL;mode<=INTGAME_MODE_ITEM;mode++) {
        assert(quoted(2730)==HERO && quoted(1800)==ALLY);
        assert(!quoted(1801) && !quoted(1930)); /* Not a member, or a page button. */
        assert(quoted(-1)==STRANGER && !quoted(-2)); /* The world, and the rest of the interface. */
        party_menu_obj=ALLY;assert(!quoted(1800) && !quoted(2730));party_menu_obj=0;
        /* A controller's pointer aims at portraits too, unless a target is locked. */
        gamepad.active=true;assert(quoted(1800)==ALLY && quoted(2730)==HERO && quoted(-1)==GONE);
        parked=pad_locked=true;assert(quoted(1800)==GONE);gamepad.active=parked=pad_locked=false;
    }
    /* Nothing is being aimed: portraits have no price. */
    mode=INTGAME_MODE_MAIN;assert(!quoted(2730) && !quoted(1800));
    /* The panel describes the same target as the price, during turns. */
    turns=true;tactical_aimed=HERO;assert(modern_combat_subject()==HERO);
    locked_on=GONE;assert(modern_combat_subject()==GONE);locked_on=0;
    turns=false;locked_on=GONE;assert(!modern_combat_subject());locked_on=0;tactical_aimed=0;
}
static void reset(int m,bool t){mode=m;turns=t;ready=true;refuse=dialog_refused=false;input=hero=HERO;selected=0;
    targets=selects=focused=shared=0;targeted=0;rejection=0;healed=0;}
static void click(int64_t o){party_action_obj=o==HERO?0:o;assert(party_action(o==HERO?2730:1800));}
int main(void)
{
    quotes();
    for(int t=0;t<2;t++)for(int m=INTGAME_MODE_SPELL;m<=INTGAME_MODE_ITEM;m++)for(int64_t o=HERO;o<=ALLY;o++) {
        reset(m,t);click(o);
        assert(targets==1 && targeted==o && !selects && !shared && !focused);
        /* A companion may be the one who is casting. */
        reset(m,t);input=ALLY;click(o);assert(targets==1 && targeted==o && !selects);
        /* A refused target leaves the choice open, as a click on the figure. */
        reset(m,t);refuse=true;click(o);assert(targets==1 && mode==m && !selects && !healed);
        /* "The target is already fully healed." */
        rejection=0x100000;click(o);assert(targets==2 && mode==m && healed==(m!=INTGAME_MODE_SKILL));
        /* An older refusal is not repeated for another reason. */
        rejection=0;healed=0;click(o);assert(targets==3 && !healed);
        reset(m,t);ready=false;click(o);assert(targets==!t && !selects && (!t || mode==m));
    }
    /* The same with a controller alone. */
    for(int t=0;t<2;t++)for(int m=INTGAME_MODE_SPELL;m<=INTGAME_MODE_ITEM;m++)for(int64_t o=HERO;o<=ALLY;o++) {
        reset(m,t);over=o==HERO?2730:1800;party_action_obj=0;pending_action=-1;
        pad_world_activate();assert(pending_action==over && party_action(pending_action));
        assert(targets==1 && targeted==o && !selects && !shared && !focused);
    }
    /* Without anything to target the portraits select and center as before. */
    reset(INTGAME_MODE_MAIN,false);click(HERO);assert(selects==1 && !targets);
    reset(INTGAME_MODE_MAIN,true);click(HERO);assert(shared==1 && focused==1 && !targets && !selects);
    reset(INTGAME_MODE_MAIN,false);click(ALLY);assert(selects==1 && selected==ALLY && !targets);
    reset(INTGAME_MODE_MAIN,true);click(ALLY);assert(shared==1 && !focused && !targets);
    for(int t=0;t<2;t++) {
        reset(INTGAME_MODE_DIALOG,t);click(HERO);assert(selects==1 && dialog_refused && !targets && mode==INTGAME_MODE_DIALOG);
        reset(INTGAME_MODE_DIALOG,t);click(ALLY);assert(!selects && !targets);
        reset(INTGAME_MODE_QUANTITY,t);click(HERO);assert(selects==1 && !targets);
    }
    reset(INTGAME_MODE_SPELL,false);hero=0;click(HERO);assert(!targets);
    reset(INTGAME_MODE_SPELL,false);click(STRANGER);assert(!targets && !selects);
    puts("PASS: hero and companion portraits as targets, their price, refusals, busy turns, selection and dialogue");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-portrait-spell-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-misleading-indentation", "-Wno-unused-function",
        str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
