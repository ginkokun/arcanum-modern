#!/usr/bin/env python3
"""Exercise turn-based attack validation, its preview and the UI budget with engine functions."""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / 'source/src'
anim = (root / 'game/anim.c').read_text()
combat = (root / 'game/combat.c').read_text()
ui = (root / 'ui/intgame.c').read_text()


def function(source, name):
    match = re.search(r'^(?:static )?(?:bool|void|int) ' + name + r'\([^\n]*\)\n\{', source, re.M)
    assert match, name
    return source[match.start():source.index('\n}', match.end()) + 2] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define ASSERT assert
enum {OBJ_HANDLE_NULL, OBJ_F_LOCATION, OBJ_F_FLAGS, OBJ_F_CRITTER_FLAGS, OBJ_F_CRITTER_FLAGS2,
      OBJ_F_TYPE, OBJ_F_SPELL_FLAGS, AGDATA_SCRATCH_VAL6, AGDATA_RANGE_DATA, AGDATA_TARGET_TILE};
enum {OF_OFF=1, OF_DESTROYED=2, OSF_BODY_OF_AIR=4, OCF2_ELEMENTAL=8,
      OCF_FATIGUE_LIMITING=16, OCF2_FATIGUE_DRAINING=32, PATH_FLAG_0x0001=1};
typedef struct {int8_t rotations[200]; int flags,max,curr,field_CC,maxPathLength,absMaxPathLength,baseRot; int64_t field_E8,field_F0;} AnimPath;
typedef union {int64_t obj,loc,data;} Param;
typedef struct {Param params[12];} Goal;
typedef struct {Param params[2];Goal* cur_stack_data;int flags,current_goal,path_attached_to_stack_index;AnimPath path;} AnimRunInfo;
typedef struct {int64_t obj,from,to;int max_rotations;int8_t* rotations;unsigned flags;} PathCreateInfo;
static bool combat_turn_based_active=true,manual=true,wall,blocked,dead;
static int combat_action_points,advanced,rejected,logged,reason,required,stamina=30,weapon_range=1,steps,drain,limit;
static int64_t distance;
static int cover; /* Sum of what shields the target without stopping the shot. */
static struct {int64_t obj;} active,*dword_5FC240=&active;
static bool combat_turn_based_is_active(void){return combat_turn_based_active;}
static bool combat_player_controls(int64_t obj){return obj==1 || (manual && obj==2);}
static int64_t combat_input_actor(void){return combat_player_controls(active.obj)?active.obj:0;}
static bool player_is_local_pc_obj(int64_t obj){return obj==1;}
#define player_is_pc_obj player_is_local_pc_obj
static int combat_action_points_get(void){return combat_action_points;}
static int critter_fatigue_current(int64_t obj){assert(obj==active.obj);return stamina;}
static void combat_turn_based_next_subturn(void){advanced++;}
static void modern_combat_rejected(int64_t a,int64_t t,int why,int cost){
    assert(a==active.obj && (t==9 || !t)); rejected++;reason=why;required=cost;
}
static void combat_log_engagement(int64_t a,int64_t t,const char* detail){
    assert(a==active.obj && t==9 && strstr(detail,"attack_rejected reason="));
    assert(strstr(detail,"turn_preserved=1"));logged++;
}
static int obj_field_int32_get(int64_t obj,int f){
    (void)obj;return f==OBJ_F_CRITTER_FLAGS?limit:f==OBJ_F_CRITTER_FLAGS2?drain:0;
}
static int64_t obj_field_int64_get(int64_t obj,int f){assert(f==OBJ_F_LOCATION);return obj==9?100+distance:100;}
#define obj_type_is_critter(t) true
#define critter_is_active(o) true
#define combat_critter_is_combat_mode_active(o) true
#define critter_is_dead(o) dead
#define attack_still_valid(a,t) false
#define combat_critter_weapon(a) 10
static bool weapon_blocked;
#define modern_weapon_usable(a,w) (!weapon_blocked)
#define modern_weapon_choice_interrupts(a,t) false
#define item_weapon_range(w,a) weapon_range
#define item_throwing_distance(w,a) weapon_range
#define combat_attack_cost(a) 4
typedef struct {int flags,dam[1];} CombatContext;
#define DAMAGE_TYPE_FATIGUE 0
#define tactical_enabled false
#define SDL_getenv(key) false
#define tig_debug_printf(...) ((void)0)
#define sub_4B2210(src,dst,ctx) memset(ctx,0,sizeof(*ctx))
static void combat_dmg(CombatContext* hit){assert(hit->dam[0]==2);stamina-=hit->dam[0];}
static void ap_updated(int ap){assert(ap==combat_action_points);}
static struct {void (*field_C)(int);} combat_callbacks={ap_updated};
#define location_dist(a,b) ((b)-(a))
#define tig_net_is_active() false
#define tig_net_is_host() true
#define sub_44EBF0(r) ((void)0)
#define anim_has_interaction_path(t) false
#define anim_move_to_interaction(r,n) false
#define sub_426320(p,f,t,a) 200
#define sub_425BF0(p,m) true
#define path_make(p) (wall ? 0 : steps)
static int expert_ai_line(int64_t a,int64_t from,int64_t to,int64_t* out){
    (void)a;*out=wall||(blocked && from==100)?8:0;assert(to==100+distance);return *out?100:cover;
}
#define sub_4ADE00(a,t,b) expert_ai_line(a,100,t,b)
#define sub_426500(a,t,p,f) (!wall)
static bool anim_preview_full_path(int64_t a,int64_t t,int64_t target,AnimPath* p){
    assert(a==active.obj && t==100+distance && target==9);
    p->max=steps;memset(p->rotations,0,sizeof(p->rotations));return !wall && steps>0;
}
'''
code += function(combat, 'combat_turn_based_end_critter_turn')
for name in ['combat_run_fatigue_interval', 'combat_plan_affordable', 'combat_consume_action_points']:
    code += function(combat, name)
for name in ['sub_4294F0', 'attack_in_range', 'manual_attack_rejected', 'attack_approach_failed',
             'manual_attack_ready', 'sub_4294A0', 'sub_4280D0']:
    code += function(anim, name)

# Shift-click goes directly to the attack animation. Stop after the debit.
begin = function(anim, 'AGbeginAnimAttack')
code += 'static bool strike(int64_t source_obj,int64_t target_obj){int action_points;\n'
code += '#define anim_interrupt(id,priority) ((void)0)\n'
code += begin[begin.index('    if (!modern_weapon_usable('):begin.index('    if (!combat_consume_action_points(')]
code += 'return combat_consume_action_points(source_obj, action_points); }\n'

# Exercise the exact end of the preview, including its movement/action split.
code += r'''
typedef struct {int64_t actor;int kind,cost,step_cost,count,rise;bool reachable,resources,affordable,fatigue;} Quote;
static bool quote(Quote* p){
'''
start = ui.index('    int steps = p->count', ui.index('bool modern_combat_preview_at('))
code += ui[start:ui.index('\n}', start)+2]
code += r'''
/* The preview's own decision for an attack, up to the search for a route. */
typedef struct {int64_t actor,target,location;int range,chance,cost;bool in_range,blocked,reachable;} Decision;
typedef struct {int64_t source,target,item;int skill,hit_loc;unsigned flags;} SkillInvocation;
enum {HIT_LOC_TORSO,SKILL_THROWING=3,SKILL_INVOCATION_AIM=1,SKILL_INVOCATION_BLOCKED_SHOT=2};
static bool scenery;
#define skill_invocation_init(si) memset(si,0,sizeof(*(si)))
#define sub_4440E0(o,out) (*(out)=(o))
#define item_weapon_skill(w) 1
#define intgame_called_shot(...) HIT_LOC_TORSO
static bool grenade,shift;
#define SDL_KMOD_SHIFT 1
#define tig_kb_get_modifier(m) (shift)
#undef SDL_max
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#undef SDL_min
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define intgame_weapon_aims(weapon) (!grenade)
#define IS_TECH_SKILL(s) false
#define GET_TECH_SKILL(s) (s)
#define GET_BASIC_SKILL(s) (s)
#define tech_skill_effectiveness(a,s,t) 0
#define basic_skill_effectiveness(a,s,t) 80
#define sub_461620(w,a,t) 0
static int skill_invocation_difficulty(SkillInvocation* si){
    int64_t blocking;int cost=sub_4ADE00(si->source,100+distance,&blocking);
    if(blocking)si->flags|=SKILL_INVOCATION_BLOCKED_SHOT;
    return cost;
}
#undef obj_type_is_critter
#define obj_type_is_critter(t) (!scenery)
static bool decide(Decision* p,bool* route){
    bool needs_path=false;int64_t from=100,weapon=10;int target_type=0;(void)target_type;
'''
start = ui.index('        bool thrown = !intgame_weapon_aims(weapon);', ui.index('bool modern_combat_preview_at('))
code += ui[start:ui.index('    } else if (p->target) {\n', start)]
code += r'''    *route=needs_path;return p->reachable;
}
static Goal goal;
static AnimRunInfo run;
static void setup(int actor,int ap,int tiles){
    active.obj=actor; combat_action_points=ap; advanced=rejected=logged=reason=required=0;
    cover=0;scenery=false;steps=tiles;distance=tiles+1;wall=blocked=dead=false;manual=true;weapon_range=1;
    goal=(Goal){0};goal.params[AGDATA_RANGE_DATA].data=1;
    run=(AnimRunInfo){.cur_stack_data=&goal,.flags=0x40};
    run.params[0].obj=actor;run.params[1].obj=9;
}
static void check_quote(int actor,int ap,int tiles,int step,int action,bool ok,bool fatigue){
    setup(actor,ap,tiles);
    Quote q={.actor=actor,.kind=action?1:0,.cost=tiles*step+action,.count=tiles?tiles+1:0,
             .step_cost=step,.reachable=true,.resources=true};
    assert(quote(&q) && q.affordable==ok && q.fatigue==fatigue);
    q.reachable=false;
    assert(quote(&q) && !q.affordable && !q.fatigue);
    assert(combat_action_points==ap && !advanced && !logged && !rejected);
}
/* Whatever is in the way, the preview offers an attack exactly when the click starts it. */
static void agree(void){
    int accepted=0,refusals=0;
    for(int range=1;range<=8;range+=7)for(int tiles=0;tiles<=9;tiles+=3)for(int c=0;c<=60;c+=5)for(int way=0;way<6;way++){
        setup(1,30,tiles);stamina=30;weapon_range=range;cover=c;blocked=way%3==1;wall=way%3==2;scenery=way>=3;
        Decision d={.actor=1,.target=9,.location=100+distance,.chance=-1};bool route=false;
        bool offered=decide(&d,&route);
        if(route)continue; /* The route itself decides, as in the click. */
        assert(sub_4294A0(&run)==offered);
        if(!offered && !scenery)assert(d.chance==0);
        if(offered)accepted++;else refusals++;
    }
    assert(accepted && refusals);
    /* With Shift the click asks only whether the target is within reach now: nobody walks up to it. */
    shift=true;accepted=refusals=0;
    for(int actor=1;actor<=2;actor++)for(int range=-1;range<=8;range++)for(int tiles=0;tiles<=9;tiles++)
    for(int c=0;c<=60;c+=20)for(int way=0;way<6;way++){
        if(!range)continue;
        setup(actor,30,tiles);weapon_range=range;cover=c;blocked=way%3==1;wall=way%3==2;scenery=way>=3;
        Decision d={.actor=actor,.target=9,.location=100+distance,.chance=-1,.cost=4};bool route=false;
        bool offered=decide(&d,&route);
        assert(!route && d.cost==4 && offered==attack_in_range(actor,9));
        assert(d.in_range==(distance<=SDL_max(1,range)) && d.range==SDL_max(1,range));
        if(!offered && !scenery)assert(d.chance==0);
        if(offered)accepted++;else refusals++;
    }
    assert(accepted && refusals);
    /* In real time it still does. */
    setup(1,30,3);combat_turn_based_active=false;
    Decision walk={.actor=1,.target=9,.location=100+distance};bool way=false;decide(&walk,&way);
    assert(way && walk.in_range);
    combat_turn_based_active=true;shift=false;
    setup(1,30,3);weapon_range=8;cover=30;
    Decision d={.actor=1,.target=9,.location=100+distance};bool route;assert(!decide(&d,&route) && d.blocked && d.in_range);
    /* Nothing stops a grenade: the click throws it without asking for the points or the way. */
    grenade=true;
    for(int actor=1;actor<=2;actor++)for(int ap=1;ap<4;ap++){
        setup(actor,ap,9);weapon_range=actor==1?1:5;wall=true;
        d=(Decision){.actor=actor,.target=9,.location=100+distance,.cost=7};
        assert(decide(&d,&route) && !route && d.cost==(actor==1?0:SDL_min(2,ap)));
        assert(!d.in_range && !d.chance); /* but it says why nobody will be hit */
        /* Cover that refuses a blow says nothing about a throw. */
        setup(actor,ap,9);weapon_range=12;wall=false;cover=60;
        d=(Decision){.actor=actor,.target=9,.location=100+distance,.cost=7};
        assert(decide(&d,&route) && d.in_range && !d.blocked);
    }
    grenade=false;wall=false;
    cover=0;weapon_range=1;
}
static void refused(bool result,int ap,int why){
    assert(!result && !advanced && combat_action_points==ap);
    assert(rejected==1 && logged==1 && reason==why);
}
int main(int argc,char** argv){
    if(argc>1 && !strcmp(argv[1],"budget")){
        // Compare the estimate to actual debits for each tile and the final blow.
        for(int actor=1;actor<=2;actor++) for(int ap=0;ap<=20;ap++)
        for(int tiles=0;tiles<=20;tiles++) for(int step=1;step<=2;step++)
        for(int action=0;action<=8;action++){
            setup(actor,ap,tiles);
            stamina=30;
            bool use_fatigue=false;
            bool predicted=combat_plan_affordable(actor,tiles,step,action,&use_fatigue);
            bool paid=true;
            for(int i=0;i<tiles && paid;i++) paid=combat_consume_action_points(actor,step);
            if(paid && action) paid=combat_consume_action_points(actor,action);
            assert(predicted==paid && use_fatigue==(paid && stamina<30));
        }
        stamina=30;
        check_quote(1,12,20,1,0,false,false);
        check_quote(1,12,7,2,0,false,false);
        check_quote(1,11,6,2,0,true,true);
        check_quote(2,11,6,2,0,false,false);
        check_quote(1,12,12,1,0,true,false);
        check_quote(1,4,4,1,4,false,false);
        check_quote(1,5,4,1,4,true,true);
        check_quote(1,0,0,2,4,false,false);
        check_quote(1,1,0,2,4,true,true);
        stamina=1; check_quote(1,1,0,2,4,false,false);
        stamina=2; check_quote(1,6,5,1,4,false,false);
        limit=OCF_FATIGUE_LIMITING; check_quote(1,6,5,1,4,true,true);
        limit=0;drain=OCF2_FATIGUE_DRAINING; check_quote(1,2,1,1,4,false,false);
        puts("PASS: per-step AP, final charge, running fatigue and unavailable previews");
        return 0;
    }
    agree();
    for(int actor=1;actor<=2;actor++){
        setup(actor,12,5);weapon_blocked=true;assert(!strike(actor,9));
        assert(!sub_4294A0(&run) && combat_action_points==12 && !advanced);
        weapon_blocked=false;
        setup(actor,12,5);wall=true;refused(sub_4294A0(&run),12,2);
        setup(actor,12,5);wall=true;refused(sub_4280D0(&run),12,2);
        setup(actor,12,5);wall=true;run.flags|=0x4000;refused(sub_4280D0(&run),12,2);
        setup(actor,12,19);refused(sub_4294A0(&run),12,0);assert(required==23);
        setup(actor,12,7);run.flags=0;refused(sub_4294A0(&run),12,0);assert(required==18);
        setup(actor,12,6);weapon_range=5;refused(sub_4294A0(&run),12,1);
        setup(actor,12,3);weapon_range=5;blocked=true;refused(sub_4294A0(&run),12,2);
        setup(actor,12,8);blocked=true;assert(sub_4294A0(&run));
        assert(combat_action_points==12 && !advanced && !logged && !rejected);
        setup(actor,12,0);assert(sub_4294A0(&run));
        setup(actor,12,7);weapon_range=8;assert(sub_4294A0(&run));
    }
    setup(1,1,0);assert(strike(1,9) && !combat_action_points && stamina==28 && !advanced);
    setup(2,3,0);refused(strike(2,9),3,0);
    setup(2,4,0);assert(strike(2,9) && combat_action_points==0);
    setup(1,5,4);assert(sub_4294A0(&run));
    setup(2,5,4);refused(sub_4294A0(&run),5,0);
    setup(2,12,5);manual=false;wall=true;
    assert(!sub_4294A0(&run) && advanced==1 && !combat_action_points && !rejected);
    setup(3,12,5);wall=true;
    assert(!sub_4280D0(&run) && advanced==1 && !combat_action_points && !rejected);
    setup(1,12,5);combat_turn_based_active=false;wall=true;
    assert(!sub_4294A0(&run) && !advanced && !logged && !rejected);
    puts("PASS: rejected attacks preserve player turns, previews agree with clicks, valid approaches, AI and real-time behavior");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-attack-') as folder:
    path = Path(folder)
    (path/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-Werror', str(path/'test.c'), '-o', str(path/'test')], check=True)
    results = [subprocess.run([str(path/'test'), case], cwd=path) for case in ('attack', 'budget')]
    for result in results:
        result.check_returncode()
