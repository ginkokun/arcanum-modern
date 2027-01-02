#!/usr/bin/env python3
"""The cells, the text and the route tell what the engine will really do with the points, for the
player's own character and for a companion the player leads."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / 'source/src'
engine = (source / 'game/combat.c').read_text(encoding='utf-8')
ui = (source / 'ui/modern_combat.inc').read_text(encoding='utf-8')
panel = (source / 'ui/modern_combat_panel.inc').read_text(encoding='utf-8')
header = (source / 'ui/modern_ui.h').read_text(encoding='utf-8')
intgame = (source / 'ui/intgame.c').read_text(encoding='utf-8')


def function(text, signature):
    start = text.index(signature + '\n{')
    return text[start:text.index('\n}\n', start) + 3]


def between(text, first, last):
    start = text.index(first)
    return text[start:text.index(last, start) + len(last)]


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define SDL_getenv getenv
#define OBJ_HANDLE_NULL 0
enum {HERO=1,COMPANION};
enum {DAMAGE_TYPE_FATIGUE,DAMAGES};
enum {OBJ_F_LOCATION,OBJ_F_CRITTER_FLAGS,OBJ_F_CRITTER_FLAGS2,OCF_FATIGUE_LIMITING=1,OCF2_FATIGUE_DRAINING=2};
typedef struct {int flags,dam[DAMAGES];int64_t actor;} CombatContext;
typedef struct {int64_t obj;} ObjectNode;
static ObjectNode turn;static ObjectNode* dword_5FC240=&turn;
static bool combat_turn_based_active=true,tactical_enabled,ended;
static int combat_action_points,combat_required_action_points,fatigue,flags;
static void points_shown(int points){(void)points;}
static struct {void (*field_C)(int);} combat_callbacks={points_shown};
static void tig_debug_printf(const char* text,...){(void)text;}
static int64_t obj_field_int64_get(int64_t obj,int field){(void)obj;(void)field;return 0;}
static int obj_field_int32_get(int64_t obj,int field){(void)obj;return field==OBJ_F_CRITTER_FLAGS?flags&OCF_FATIGUE_LIMITING:flags&OCF2_FATIGUE_DRAINING;}
static bool player_is_local_pc_obj(int64_t obj){return obj==HERO;}
static int critter_fatigue_current(int64_t obj){(void)obj;return fatigue;}
static bool combat_critter_is_combat_mode_active(int64_t obj){(void)obj;return true;}
static int combat_action_points_get(void){return combat_action_points;}
static void sub_4B2210(int64_t from,int64_t to,CombatContext* c){(void)from;memset(c,0,sizeof(*c));c->actor=to;}
static int tired; /* for points that were not there */
static void combat_dmg(CombatContext* c){tired++;fatigue-=c->dam[DAMAGE_TYPE_FATIGUE];}
static void modern_combat_rejected(int64_t actor,int64_t target,int reason,int required){(void)actor;(void)target;(void)reason;(void)required;}
static void combat_turn_based_next_subturn(void){ended=true;}
''' + between(header, 'typedef struct ModernCombatPreview {', '} ModernCombatPreview;\n') \
    + ''.join(function(engine, name) for name in (
        'int combat_run_fatigue_interval(int64_t obj)',
        'bool combat_plan_affordable(int64_t obj, int steps, int step_cost, int action_cost, bool* use_fatigue)',
        'bool combat_check_action_points(int64_t obj, int required_action_points)',
        'bool combat_consume_action_points(int64_t obj, int action_points)')) \
    + between(ui, 'typedef struct CombatSpending {', '} CombatSpending;\n') \
    + function(ui, 'static CombatSpending combat_spending(const ModernCombatPreview* p,bool refused)') \
    + function(panel, 'static bool combat_tires(const ModernCombatPreview* p)') + r'''
/* The preview's own answer whether the order can be paid. */
static bool quote(ModernCombatPreview* p)
{
''' + intgame[intgame.index('    int steps = p->count', intgame.index('bool modern_combat_preview_at(')):].split('\n}\n', 1)[0] + r'''
}
static int walked,rise; /* five for an order that makes one get up */
static bool acted;
/* The order as the engine carries it out: every tile is asked for and paid on its own. */
static int carried_out(int64_t actor,int kind,int route,int step_cost,int action)
{
    int ran=0;
    walked=0;acted=false;ended=false;tired=0;
    /* manual_attack_ready: an attack that cannot be paid does not even begin. */
    if((kind==1 || kind==2) && !combat_plan_affordable(actor,route,step_cost,action,NULL))return combat_action_points;
    if(rise) { /* AGbeginGetUpAnim; then the order begins anew and an attack is asked for again. */
        if(!combat_consume_action_points(actor,rise))return combat_action_points;
        if(kind==1 && !combat_plan_affordable(actor,route,step_cost,action,NULL))return combat_action_points;
    }
    while(walked<route) {
        if(!combat_check_action_points(actor,step_cost))return combat_action_points;
        /* Running tires. */
        if(step_cost==1 && ++ran>=combat_run_fatigue_interval(actor)){ran=0;fatigue--;}
        if(!combat_consume_action_points(actor,step_cost))return combat_action_points;
        walked++;
    }
    if(action)acted=combat_consume_action_points(actor,action);
    return combat_action_points;
}
static ModernCombatPreview order;
static CombatSpending told(int64_t actor,int kind,int points,int route,int step_cost,int action,int rested)
{
    turn.obj=actor;fatigue=rested;combat_action_points=points;
    ModernCombatPreview p={.actor=actor,.kind=kind,.cost=rise+route*step_cost+action,.rise=rise,.step_cost=step_cost,
        .count=route?route+1:0,.reachable=true,.resources=true};
    quote(&p);
    order=p;
    return combat_spending(&p,false);
}
static void is(CombatSpending s,int left,int taken,int missing,int steps,bool none)
{
    assert(s.left==left && s.taken==taken && s.missing==missing && s.steps==steps && s.none==none);
}
int main(void)
{
    const int rests[]={0,1,2,3,5,400};
    int checked=0;
    for(rise=0;rise<6;rise+=5)for(int64_t actor=HERO;actor<=COMPANION;actor++)for(flags=0;flags<4;flags++)for(unsigned r=0;r<sizeof(rests)/sizeof(*rests);r++)
    for(int kind=0;kind<4;kind++)for(int step_cost=1;step_cost<3;step_cost++)
    for(int points=0;points<=41;points++)for(int route=0;route<=24;route++)for(int action=kind?1:0;action<=(kind?9:0);action++) {
        /* A spell is cast from where one stands; who is exhausted cannot run, and who runs until then is not foretold. */
        if((!route && !action) || (kind==2 && route))continue;
        if(rise && kind==3 && !route)continue; /* within reach: taken while lying */
        if(step_cost==1 && route && rests[r]<=route/combat_run_fatigue_interval(actor))continue;
        CombatSpending s=told(actor,kind,points,route,step_cost,action,rests[r]);
        if(!rise)assert(s.none==(!order.affordable && (kind==1 || kind==2)));
        /* An order refused for another reason spends nothing. */
        CombatSpending refused=combat_spending(&order,true);
        assert(refused.left==points && !refused.taken && !refused.missing && !refused.steps && refused.none);
        bool tires=combat_tires(&order);
        int left=carried_out(actor,kind,route,step_cost,action);
        /* The words say so when only a part can be done and even that costs fatigue. */
        if(!order.affordable)assert(tires==(tired>0));
        /* What is promised is done, and nothing else. */
        assert(order.affordable==(walked==route && (!action || acted)));
        if(s.left!=left || s.steps!=walked)fprintf(stderr,"actor %d kind %d fatigue %d: %d points, %d tiles of %d and %d: told %d left after %d tiles, was %d after %d\n",
            (int)actor,kind,rests[r],points,route,step_cost,action,s.left,s.steps,left,walked);
        assert(s.left==left && s.steps==walked && s.taken==points-left);
        assert(s.missing==SDL_max(0,rise+route*step_cost+action-points));
        assert(!s.none || (!s.taken && !walked && !acted));
        checked++;
    }
    flags=0;rise=5;
    /* On the ground: five points, then the blow. With six the hero pays for it with fatigue, with five
     * or less one only gets up. A companion gets up and keeps the rest. */
    is(told(HERO,1,16,0,2,7,400),4,12,0,0,false);
    is(told(HERO,1,6,0,2,7,400),0,6,6,0,false);
    is(told(HERO,1,5,0,2,7,400),0,5,7,0,false);
    is(told(COMPANION,1,10,0,2,7,400),5,5,2,0,false);
    is(told(COMPANION,1,6,0,2,7,400),6,0,6,0,true);
    is(told(COMPANION,0,10,6,2,0,400),1,9,7,2,false);
    is(told(HERO,0,10,6,2,0,400),0,10,7,3,false);
    rise=0;
    is(told(HERO,1,16,0,2,7,400),9,7,0,0,false);
    /* Seven points, two a tile: the hero makes the fourth for fatigue, a companion stops with one point. */
    is(told(HERO,0,7,6,2,0,400),0,7,5,4,false);
    is(told(HERO,0,7,6,2,0,2),0,7,5,4,false);
    is(told(HERO,0,7,6,2,0,1),1,6,5,3,false);
    is(told(COMPANION,0,7,6,2,0,400),1,6,5,3,false);
    is(told(HERO,0,8,6,2,0,400),0,8,4,4,false);
    /* An attack is paid or refused as a whole, its approach too. */
    is(told(HERO,1,5,0,2,7,400),0,5,2,0,false);
    is(told(COMPANION,1,5,0,2,7,400),5,0,2,0,true);
    is(told(HERO,1,4,3,2,4,400),4,0,6,0,true);
    /* Running to an attack: two tiles of fatigue are gone before the last point. */
    is(told(HERO,1,12,10,1,4,4),0,12,2,10,false);
    is(told(HERO,1,12,10,1,4,3),12,0,2,0,true);
    /* A companion reaches the chest and loses the last point there; from one tile further it keeps it. */
    is(told(COMPANION,3,7,3,2,2,400),0,7,1,3,false);
    is(told(COMPANION,3,7,4,2,2,400),1,6,3,3,false);
    /* What is refused for another reason costs nothing. */
    combat_action_points=9;
    ModernCombatPreview wall={.actor=HERO,.kind=1,.cost=7,.step_cost=2};
    is(combat_spending(&wall,true),9,0,0,0,true);
    printf("PASS: %d orders spend what the player is told\n",checked);
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-spending-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-Wno-unused-variable',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)

# All three ask the same function.
route = function(ui, 'static void draw_tactical_preview(void)')
assert 'combat_spending(p,combat_refused()).steps' in route and 'i<=steps?green:red' in route
points = function(panel, 'static void draw_combat_points(int64_t actor,bool ready)')
assert 'combat_spending(&tactical_preview,refused)' in points and 'cost,spending.left,refused,mine);' in points and 'if(!spending.none)' in points
print('PASS: cells, text and route agree')
