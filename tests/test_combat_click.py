"""Exercise click routing and the final dialogue dispatch after walking."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/src/ui/intgame.c").read_text(encoding="utf-8")
mode = source.index("static bool intgame_attack_mode(int64_t actor)\n{")
click = source.index("void sub_54ED30(TargetDescriptor* td)\n{")
dispatch = source.index("if (!sub_44D500(&goal_data, pc_obj, anim))", click)

def function(file, signature):
    text = (root / "source/src/game" / file).read_text(encoding="utf-8")
    start = text.index("\n" + signature + "\n{")
    return text[start:text.index("\n}", start)+2] + "\n"

hover = source.index("void sub_557370(int64_t source_obj, int64_t target_obj)\n{")
preview_rule = source[source.index("    } else if (p->target && ((obj_type_is_critter(target_type)"):]
preview_rule = preview_rule[len("    } else "):preview_rule.index(" {\n")]

hostility = function("combat.c", "bool combat_attacks_party(int64_t target, int64_t actor)")
talk = function("anim.c", "bool sub_42AF00(AnimRunInfo* run_info)")

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef struct { struct { int64_t obj; } params[2]; } AnimRunInfo;
typedef struct { bool is_loc; int64_t obj; } TargetDescriptor;
typedef int AnimGoalData, AnimID;
typedef struct { int num, type; char *str; } MesFileEntry, UiMessage;
enum { OBJ_HANDLE_NULL, OBJ_TYPE_PC, OBJ_TYPE_NPC, OBJ_TYPE_TRAP, OBJ_TYPE_PORTAL,
       OBJ_TYPE_CONTAINER, OBJ_TYPE_SCENERY, OBJ_TYPE_WALL, OBJ_TYPE_WEAPON,
       OBJ_TYPE_AMMO, OBJ_TYPE_ARMOR, OBJ_TYPE_GOLD, OBJ_TYPE_FOOD, OBJ_TYPE_SCROLL,
       OBJ_TYPE_KEY, OBJ_TYPE_KEY_RING, OBJ_TYPE_WRITTEN, OBJ_TYPE_GENERIC };
enum { OBJ_F_TYPE, OBJ_F_FLAGS, OBJ_F_SPELL_FLAGS, OBJ_F_CRITTER_FLAGS, OBJ_F_CURRENT_AID };
enum { OF_DESTROYED=1, OF_OFF=2, SDL_KMOD_SHIFT=1, SDL_KMOD_LALT=2, SDL_KMOD_RALT=256,
       SDL_KMOD_ALT=SDL_KMOD_LALT|SDL_KMOD_RALT, OSF_POLYMORPHED=4,
       OSF_STONED=8, OCF_PARALYZED=16, OCF_STUNNED=32, OSF_BODY_OF_AIR=64,
       OSF_SPOKEN_WITH_DEAD=128, UI_MSG_TYPE_FEEDBACK=1 };
enum { NONE, AG_TALK, AG_ATTACK, AG_ATTEMPT_ATTACK, AG_THROW_ITEM, AG_USE_OBJECT,
       AG_USE_CONTAINER, AG_PICKUP_ITEM, AG_MOVE_TO_TILE };
static int target_type_id=OBJ_TYPE_NPC, modifiers, goal, logged, flags;
static bool armed, incoming, blocked, failed, lost_turn, invalid, realtime, dragging;
static bool surrendered, fighting, dead;
enum { SDL_SCANCODE_LALT, SDL_SCANCODE_RALT, SDL_SCANCODE_COUNT };
enum { INTGAME_MODE_MAIN, INTGAME_MODE_SPELL, INTGAME_MODE_SKILL };
enum { CHECK_NONE, CHECK_ATTACK, CHECK_USE, CHECK_PICK };
static bool keys[SDL_SCANCODE_COUNT];
static int spells, checked, object_attacks;
static struct { bool combat_mode, alt_modifier, left_alt, right_alt; } object_attack;
static void combat_log_object_attack(int64_t actor, int64_t target, bool combat_mode,
    bool alt_modifier, bool left_alt, bool right_alt) {
    assert(actor==1 && target==2);
    object_attacks++;
    object_attack.combat_mode=combat_mode; object_attack.alt_modifier=alt_modifier;
    object_attack.left_alt=left_alt; object_attack.right_alt=right_alt;
}
static int npc_focus, dialogs;
static int64_t combat_input_actor(void) { return armed && lost_turn ? 3 : 1; }
static bool obj_handle_is_valid(int64_t obj) { return obj==1 || obj==3 || obj==4 || (obj==2 && !(armed && invalid)); }
static int obj_field_int32_get(int64_t obj, int field) {
    assert(obj_handle_is_valid(obj));
    return field==OBJ_F_TYPE ? target_type_id : field==OBJ_F_FLAGS ? flags : field==OBJ_F_SPELL_FLAGS ? spells : 0;
}
static void combat_critter_activate_combat_mode(int64_t obj) {
    assert(obj==1 && (incoming || fighting) && !armed);
    armed=!failed;
    incoming=false;
    blocked=true; /* Camera focus blocks subsequent clicks. */
}
static void combat_log_engagement(int64_t actor, int64_t target, const char* outcome) {
    assert(actor==1 && target==2);
    logged=!strcmp(outcome,"attack") ? 1 : !strcmp(outcome,"dialog_interrupted") ? 2 : -1;
}
#define ASSERT assert
#define ai_surrendered(obj,out) (surrendered)
#define ai_is_fighting(obj) (fighting)
#define obj_field_handle_get(obj,field) (npc_focus)
#define critter_party_same(a,b) ((a)==3 && (b)==1)
#define tig_net_is_active() false
#define tig_net_is_host() true
#define sub_460410(a,b) (dialogs++)
#define combat_critter_is_combat_mode_active(obj) (armed)
#define combat_turn_based_is_active() (armed && !realtime)
#define combat_realtime_active() (armed && realtime)
#define combat_player_controls(obj) ((obj)==1)
#define combat_input_ready(obj) (!blocked)
#define anim_is_attacking(obj,id,actor) (incoming)
#define obj_type_is_critter(t) ((t)==OBJ_TYPE_NPC || (t)==OBJ_TYPE_PC)
#define critter_is_active(obj) true
#define critter_is_dead(obj) (dead)
#define player_is_pc_obj(obj) false
#define player_is_local_pc_obj(obj) false
#define tig_kb_get_modifier(m) (modifiers & (m))
#define tig_kb_is_key_pressed(key) (keys[key])
#define intgame_mode_get() INTGAME_MODE_MAIN
#define critter_pc_leader_get(obj) 0
#define combat_check_attack(a,b) (checked=CHECK_ATTACK)
#define combat_check_use_obj(a,b) (checked=CHECK_USE)
#define combat_check_pick_item(a,b) (checked=CHECK_PICK)
#define combat_check_move_to(a,b) ((void)0)
#define combat_check_cast_spell(a) ((void)0)
#define combat_check_use_skill(a) ((void)0)
#define inven_ui_drag_item_obj_get() (dragging ? 4 : 0)
#define hotkey_ui_is_dragging() false
#define hotkey_ui_cancel_drag() ((void)0)
#define sub_573740(obj,flag) ((void)0)
#define sub_573840() ((void)0)
#define intgame_refresh_cursor() ((void)0)
#define obj_field_int64_get(obj,f) 0
#define mes_get_msg(file,msg) ((msg)->str=NULL)
#define intgame_message_window_display_msg(msg) ((void)0)
#define sub_4445A0(actor,obj) ((void)0)
''' + hostility + talk + source[mode:source.index("/* Original held-key targeting", mode)] + source[click:dispatch] + r'''
    goal=anim;
}
''' + source[hover:source.index("\n}", hover)+2] + r'''
typedef struct { int64_t actor, target; } Preview;
static bool previews_attack(int target_type) {
    Preview value={1,2}, *p=&value;
    ''' + preview_rule + r''' return true;
    return false;
}
/* Clicks, hover action points and the attack preview must agree. */
static void check_object(int type, bool combat, int modifier, int expected) {
    TargetDescriptor target={false,2};
    bool attack=expected==AG_ATTACK || expected==AG_ATTEMPT_ATTACK;
    target_type_id=type; armed=combat; modifiers=modifier; blocked=incoming=false;
    keys[SDL_SCANCODE_LALT]=(modifier & SDL_KMOD_LALT)!=0;
    keys[SDL_SCANCODE_RALT]=(modifier & SDL_KMOD_RALT)!=0;
    goal=NONE; logged=object_attacks=0;
    sub_54ED30(&target);
    assert(goal==expected && logged==0 && object_attacks==attack);
    if (attack) assert(object_attack.combat_mode && object_attack.alt_modifier
        && object_attack.left_alt==keys[SDL_SCANCODE_LALT]
        && object_attack.right_alt==keys[SDL_SCANCODE_RALT]);
    checked=CHECK_NONE;
    sub_557370(1,2);
    assert(checked==(attack ? CHECK_ATTACK : CHECK_USE));
    assert(previews_attack(type)==attack);
    modifiers=0; memset(keys,0,sizeof(keys));
}
static void check(bool combat, bool attacking, int expected, int engagement) {
    TargetDescriptor target={false,2};
    armed=combat; incoming=attacking; blocked=false; logged=0; goal=NONE;
    sub_54ED30(&target);
    assert(goal==expected && logged==engagement);
}
int main(void) {
    AnimRunInfo run={0};
    run.params[0].obj=1;
    run.params[1].obj=2;
    check(false,false,AG_TALK,0);
    sub_42AF00(&run);
    assert(dialogs==1 && logged==0);
    /* A distant neutral target attacks before the player reaches it. */
    check(false,false,AG_TALK,0);
    incoming=true;
    sub_42AF00(&run);
    assert(dialogs==1 && logged==2);
    /* The attack animation can be interrupted between turns. */
    incoming=false; fighting=true; npc_focus=3; logged=0;
    sub_42AF00(&run);
    assert(dialogs==1 && logged==2);
    npc_focus=1; check(false,false,AG_ATTACK,1);
    npc_focus=4; check(false,false,AG_TALK,0);
    sub_42AF00(&run);
    assert(dialogs==2 && logged==0);
    npc_focus=1; surrendered=true;
    sub_42AF00(&run);
    assert(dialogs==3);
    surrendered=false; dead=true;
    sub_42AF00(&run);
    assert(dialogs==4);
    dead=false; fighting=false; npc_focus=0;
    check(false,true,AG_ATTACK,1);
    check(true,true,AG_ATTACK,0);
    modifiers=SDL_KMOD_SHIFT; check(false,true,AG_ATTEMPT_ATTACK,1); modifiers=0;
    realtime=true; check(false,true,AG_ATTACK,1); realtime=false;
    failed=true; check(false,true,NONE,-1); failed=false;
    lost_turn=true; check(false,true,NONE,-1); lost_turn=false;
    invalid=true; check(false,true,NONE,-1); invalid=false;
    flags=OF_DESTROYED; check(false,true,NONE,-1); flags=0;
    dragging=true; check(false,true,AG_THROW_ITEM,0); dragging=false;
    const int objects[][2]={{OBJ_TYPE_PORTAL,AG_USE_OBJECT},{OBJ_TYPE_CONTAINER,AG_USE_CONTAINER},
        {OBJ_TYPE_SCENERY,AG_USE_OBJECT},{OBJ_TYPE_WALL,NONE}};
    for (int i=0;i<4;i++) {
        int type=objects[i][0], use=objects[i][1];
        for (int combat=0;combat<2;combat++) check_object(type,combat,0,use);
        /* Alt also highlights objects, so outside combat it must not attack them. */
        check_object(type,false,SDL_KMOD_LALT,use);
        check_object(type,false,SDL_KMOD_RALT,use);
        check_object(type,false,SDL_KMOD_LALT|SDL_KMOD_SHIFT,use);
        for (int mode=0;mode<2;mode++) {
            realtime=mode;
            check_object(type,true,SDL_KMOD_LALT,AG_ATTACK);
            check_object(type,true,SDL_KMOD_RALT,AG_ATTACK);
            check_object(type,true,SDL_KMOD_LALT|SDL_KMOD_SHIFT,AG_ATTEMPT_ATTACK);
        }
        realtime=false;
        /* The log separates a stale modifier from a key that is down. */
        target_type_id=type; modifiers=SDL_KMOD_LALT; object_attacks=0;
        check(true,false,AG_ATTACK,0);
        assert(object_attacks==1 && object_attack.alt_modifier
            && !object_attack.left_alt && !object_attack.right_alt);
        /* An attack refused by the actor's form is not logged. */
        spells=OSF_BODY_OF_AIR; object_attacks=0;
        check(true,false,NONE,0); assert(!object_attacks);
        spells=0; modifiers=0;
    }
    /* Alt keeps its other meanings, and critter attacks are not object attacks. */
    object_attacks=0;
    target_type_id=OBJ_TYPE_NPC; modifiers=SDL_KMOD_ALT;
    check(false,false,AG_TALK,0); check(true,false,AG_ATTACK,0);
    assert(previews_attack(OBJ_TYPE_NPC));
    dead=true;
    check(false,false,NONE,0); check(true,false,AG_USE_CONTAINER,0);
    assert(!previews_attack(OBJ_TYPE_NPC));
    dead=false; target_type_id=OBJ_TYPE_WEAPON;
    check(false,false,NONE,0); check(true,false,AG_PICKUP_ITEM,0);
    assert(!previews_attack(OBJ_TYPE_WEAPON) && !object_attacks);
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-click-") as directory:
    path = Path(directory)
    (path / "click.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", str(path / "click.c"), "-o", str(path / "click")], check=True)
    subprocess.run([str(path / "click")], check=True)
