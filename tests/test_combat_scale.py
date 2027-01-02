#!/usr/bin/env python3
"""The scale of the points tells what the engine will really do, for the hero and for a companion led by the player."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / 'source/src'
ui, combat = source / 'ui', (source / 'game/combat.c').read_text(encoding='utf-8')
scale = (ui / 'modern_combat_scale.inc').read_text(encoding='utf-8')
panel = (ui / 'modern_combat_panel.inc').read_text(encoding='utf-8')
header = (ui / 'modern_ui.h').read_text(encoding='utf-8')


def function(text, signature):
    start = text.index(signature + '\n{')
    return text[start:text.index('\n}\n', start) + 3]


def between(text, first, last):
    start = text.index(first)
    return text[start:text.index(last, start) + len(last)]


code = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_getenv getenv
#define OBJ_HANDLE_NULL 0
enum {HERO=1,COMPANION};
enum {DAMAGE_TYPE_FATIGUE,DAMAGES};enum {OBJ_F_LOCATION};
typedef struct {int flags,dam[DAMAGES];int64_t actor;} CombatContext;
typedef struct {int64_t obj;} ObjectNode;
static ObjectNode turn;static ObjectNode* dword_5FC240=&turn;
static bool combat_turn_based_active=true,tactical_enabled,ended;
static int combat_action_points,combat_required_action_points,fatigue;
static void points_shown(int points){(void)points;}
static struct {void (*field_C)(int);} combat_callbacks={points_shown};
static void tig_debug_printf(const char* text,...){(void)text;}
static int64_t obj_field_int64_get(int64_t obj,int field){(void)obj;(void)field;return 0;}
static bool player_is_local_pc_obj(int64_t obj){return obj==HERO;}
static int critter_fatigue_current(int64_t obj){(void)obj;return fatigue;}
static int combat_run_fatigue_interval(int64_t obj){(void)obj;return 4;}
static bool combat_critter_is_combat_mode_active(int64_t obj){(void)obj;return true;}
static int combat_action_points_get(void){return combat_action_points;}
static void sub_4B2210(int64_t from,int64_t to,CombatContext* c){(void)from;memset(c,0,sizeof(*c));c->actor=to;}
static void combat_dmg(CombatContext* c){fatigue-=c->dam[DAMAGE_TYPE_FATIGUE];}
static void modern_combat_rejected(int64_t actor,int64_t target,int reason,int required){(void)actor;(void)target;(void)reason;(void)required;}
static void combat_turn_based_next_subturn(void){ended=true;}
''' + between(header, 'typedef struct ModernCombatPreview {', '} ModernCombatPreview;\n') \
    + ''.join(function(combat, name) for name in (
        'bool combat_plan_affordable(int64_t obj, int steps, int step_cost, int action_cost, bool* use_fatigue)',
        'bool combat_check_action_points(int64_t obj, int required_action_points)',
        'bool combat_consume_action_points(int64_t obj, int action_points)')) \
    + between(scale, 'typedef struct CombatSpending {', '} CombatSpending;\n') \
    + function(scale, 'static CombatSpending combat_spending(const ModernCombatPreview* p, int points, bool refused, bool fatigue)') + r'''
/* The order as the engine carries it out: each tile is asked for and paid on its own. */
static int carried_out(int64_t actor,int kind,int steps,int step_cost,int action)
{
    /* An attack or a spell of a character who cannot pay for all of it does not even begin. */
    if((kind==1 || kind==2) && !combat_plan_affordable(actor,steps,step_cost,action,NULL))return combat_action_points;
    for(int i=0;i<steps;i++) {
        if(!combat_check_action_points(actor,step_cost))return combat_action_points;
        if(!combat_consume_action_points(actor,step_cost))return combat_action_points;
    }
    if(action)combat_consume_action_points(actor,action);
    return combat_action_points;
}
int main(void)
{
    int checked=0;
    for(int64_t actor=HERO;actor<=COMPANION;actor++)for(int tired=0;tired<2;tired++)
    for(int kind=0;kind<4;kind++)for(int step_cost=1;step_cost<3;step_cost++)
    for(int points=0;points<=41;points++)for(int steps=0;steps<=24;steps++)for(int action=kind?1:0;action<=(kind?9:0);action++) {
        int cost=steps*step_cost+action;
        if(!cost || (kind==2 && steps))continue; /* A spell is cast from where one stands. */
        turn.obj=actor;ended=false;fatigue=tired?1:400;combat_action_points=points;
        ModernCombatPreview p={.actor=actor,.kind=kind,.cost=cost,.step_cost=step_cost,.count=steps?steps+1:0,.reachable=true,.resources=true};
        p.affordable=combat_plan_affordable(actor,steps,step_cost,action,&p.fatigue);
        CombatSpending told=combat_spending(&p,points,false,actor==HERO && fatigue>1);
        int left=carried_out(actor,kind,steps,step_cost,action);
        if(told.left!=left)fprintf(stderr,"actor %d kind %d: %d points, %d steps of %d and %d: told %d, left %d\n",(int)actor,kind,points,steps,step_cost,action,told.left,left);
        assert(told.left==left && told.taken==points-left && told.missing==SDL_max(0,cost-points));
        assert(told.none==(!p.affordable && (kind==1 || kind==2)));
        /* Nothing is spent by an order that is refused for another reason. */
        told=combat_spending(&p,points,true,true);
        assert(told.left==points && !told.taken && !told.missing && told.none);
        checked++;
    }
    /* The cases of the accepted drawing. */
    ModernCombatPreview hit={.kind=1,.cost=7,.step_cost=2,.affordable=true},walk={.cost=12,.step_cost=2};
    CombatSpending s=combat_spending(&hit,16,false,true);assert(s.left==9 && s.taken==7 && !s.missing && !s.none);
    s=combat_spending(&walk,8,false,true);assert(!s.left && s.taken==8 && s.missing==4 && !s.none);
    s=combat_spending(&walk,7,false,false);assert(s.left==1 && s.taken==6 && s.missing==5); /* A companion stops with one point. */
    s=combat_spending(&walk,7,false,true);assert(!s.left && s.taken==7 && s.missing==5); /* The hero takes one more step for fatigue. */
    s=combat_spending(&hit,5,false,true);assert(!s.left && s.taken==5 && s.missing==2 && !s.none);
    hit.affordable=false;s=combat_spending(&hit,4,false,false);assert(s.left==4 && !s.taken && s.missing==3 && s.none);
    /* A companion on the way to a chest four tiles off keeps the last point; one tile nearer it is lost at the chest. */
    ModernCombatPreview chest={.kind=3,.cost=10,.step_cost=2,.count=5};
    s=combat_spending(&chest,7,false,false);assert(s.left==1 && s.taken==6 && s.missing==3);
    chest.cost=8;chest.count=4;s=combat_spending(&chest,7,false,false);assert(!s.left && s.taken==7 && s.missing==1);
    printf("PASS: %d orders leave what the scale tells\n",checked);
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-scale-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-Wno-unused-variable',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)

# The painted row is drawn instead of the former one, never beside it, and only when there is a picture for it.
content = function(panel, 'static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)')
assert 'if(world_sheet)draw_combat_row(actor,ready);\n    else {\n        draw_combat_points(actor,ready);\n        draw_combat_toggles(content);\n    }' in content
row = function(scale, 'static void draw_combat_row(int64_t actor, bool ready)')
assert 'player_is_local_pc_obj(actor) && critter_fatigue_current(actor) > 1' in row
# The maximum is the one of the former cells.
assert 'SDL_max(5, stat_level_get(actor, STAT_SPEED))' in row and 'SDL_max(5,stat_level_get(actor,STAT_SPEED))' in panel
print('PASS: one row of points at a time')
