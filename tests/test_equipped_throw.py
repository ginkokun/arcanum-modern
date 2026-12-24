#!/usr/bin/env python3
"""Exercise the equipped throw queue and release callbacks without game data."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

anim = (Path(__file__).resolve().parents[1]/'source/src/game/anim.c').read_text()

def function(name):
    match = re.search(r'^(?:static )?bool '+name+r'\([^\n;]*\)\n\{.*?^\}',anim,re.M|re.S)
    assert match, name
    return match.group()+'\n'

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#define OBJ_HANDLE_NULL 0
#define ASSERT assert
enum {AGDATA_TARGET_TILE,AGDATA_TARGET_OBJ,AGDATA_SCRATCH_OBJ,AGDATA_SCRATCH_VAL3,AGDATA_SCRATCH_VAL6,
      AG_THROW_ITEM,OBJ_F_FLAGS,OBJ_F_TYPE,OBJ_F_LOCATION,OBJ_F_SPELL_FLAGS,OBJ_F_CRITTER_FLAGS2,
      ITEM_INV_LOC_WEAPON,ITEM_CANNOT_OK,HIT_LOC_TORSO,HIT_LOC_HEAD};
enum {OF_OFF=1,OF_DESTROYED=2,OSF_BODY_OF_AIR=4,OCF2_ELEMENTAL=8,THROW_EQUIPPED=2};
typedef union {int64_t obj,loc;int data;} Param;
typedef struct {int type; Param params[5];} AnimGoalData;
typedef struct {Param params[2];AnimGoalData* cur_stack_data;} AnimRunInfo;
static AnimGoalData queued;
static int ap=5,owner=1,turn=1,range=4,launches,scripts;
static bool stale,veto,reject,transfer,locked;
#define obj_handle_is_valid(o) ((o)!=0 && ((o)!=3 || !stale))
#define obj_field_int32_get(o,f) 0
#define obj_field_int64_get(o,f) 200
#define obj_type_is_critter(t) true
#define critter_is_dead(t) false
#define critter_is_active(t) true
#define item_wield_get(a,s) 2
#define modern_equipped_throw(w) ((w)==2)
#define item_find_first_matching_prototype(a,w) 0
static bool item_parent(int64_t w,int64_t* p){assert(w==2);*p=owner;return true;}
#define item_check_remove(w) (locked ? -1 : ITEM_CANNOT_OK)
#define combat_turn_based_is_active() true
#define combat_turn_based_whos_turn_get() turn
#define combat_weapon_cost(a,w) 5
#define combat_plan_affordable(a,b,c,cost,d) (ap>=cost)
#define object_dist(a,t) 4
#define item_throwing_distance(w,a) range
#define sub_4348E0(a,c) ((a)==1)
#define sub_44D500(goal,a,t) (*(goal)=(AnimGoalData){.type=t},true)
#define sub_44E6F0(a,g) false
#define sub_424070(a,b,c,d) true
#define anim_goal_add(g,id) (reject ? false : (queued=*(g),true))
#define expert_ai_throw_safe(a,w,t) true
#define combat_throw(a,w,t,l,h) assert(false)
static bool check_script(void){
    assert(owner==1 && ap==5);
    scripts++;
    if(transfer)owner=4;
    return !veto;
}
#define object_script_execute(a,w,t,s,v) check_script()
#define combat_consume_action_points(a,c) ((ap-=c)>=0)
static void combat_release_dagger(int64_t actor,int64_t dagger,int64_t target,int hit){
    assert(actor==1 && dagger==2 && target==3 && hit==HIT_LOC_HEAD && owner==actor && ap==0);
    launches++;
    owner=0;
}
'''
for name in ['equipped_throw_goal','dagger_ready','queue_throw','anim_goal_throw_dagger','sub_42AB90']:
    code += function(name)
code += r'''
int main(void){
    reject=true; assert(!anim_goal_throw_dagger(1,3,HIT_LOC_HEAD));reject=false;
    locked=true; assert(!anim_goal_throw_dagger(1,3,HIT_LOC_HEAD));locked=false;
    range=3;assert(!anim_goal_throw_dagger(1,3,HIT_LOC_HEAD));range=4;
    assert(anim_goal_throw_dagger(1,3,HIT_LOC_HEAD));
    assert(queued.params[AGDATA_TARGET_TILE].loc==200 && owner==1 && ap==5);
    AnimRunInfo run={.params={{.obj=1},queued.params[AGDATA_SCRATCH_OBJ]},.cur_stack_data=&queued};
    stale=true;assert(!sub_42AB90(&run));stale=false;
    ap=4;assert(!sub_42AB90(&run));ap=5;
    turn=4;assert(!sub_42AB90(&run));turn=1;
    assert(!scripts && !launches && owner==1);
    veto=true;assert(!sub_42AB90(&run));veto=false;
    assert(owner==1 && ap==5 && !launches);
    transfer=true;assert(!sub_42AB90(&run));transfer=false;
    assert(owner==4 && ap==5 && !launches);
    owner=1;
    assert(sub_42AB90(&run));
    assert(scripts==3 && launches==1 && !ap && !owner && !queued.params[AGDATA_SCRATCH_OBJ].obj);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    exe = Path(d)/'throw'
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-std=c17','-Wall','-Wextra','-Werror',
                    '-x','c','-','-o',exe],input=code,text=True,check=True)
    subprocess.run([exe],check=True)
    print('PASS equipped dagger target, aim, queue rejection, script veto, ownership and AP')
