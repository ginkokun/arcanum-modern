#!/usr/bin/env python3
"""Compare first-hover predictions with real inventory rolls, without game assets."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

game = Path(__file__).resolve().parents[1] / 'source/src/game'
item = (game / 'item.c').read_text()
rng = (game / 'random.c').read_text().replace('#include "game/random.h"', '')
source = r'''
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int GameInitInfo;
void random_seed(unsigned);
unsigned random_seed_generate(void);
int random_rand(void);
int random_between_state(unsigned*, int, int);
''' + rng + r'''
typedef struct { int num; } Script;
typedef struct { int min_coins, max_coins, cnt, rate[3], basic_prototype[3]; } InvenSourceSet;
enum { OBJ_HANDLE_NULL, OBJ_TYPE_CONTAINER, OBJ_TYPE_NPC, OBJ_F_TYPE,
    OBJ_F_CONTAINER_FLAGS, OBJ_F_CONTAINER_INVENTORY_SOURCE, OBJ_F_CRITTER_INVENTORY_SOURCE,
    OBJ_F_CONTAINER_INVENTORY_NUM, OBJ_F_LOCATION, OBJ_F_SCRIPTS_IDX, SAP_USE, STAT_RACE, STAT_GENDER };
#define OCOF_INVEN_SPAWN_ONCE 0x0200
static bool item_editor, network;
static int flags, source, count, script, clears;
static int64_t tile;
static InvenSourceSet loot;
#define tig_net_is_active() network
#define tig_net_is_host() true
#define sub_4EFBA0(o) assert(false)
#define obj_type_is_critter(type) false
#define obj_field_int64_get(o,f) tile
#define obj_arrayfield_script_get(o,f,i,s) ((s)->num=script)
#define player_get_local_pc_obj() 1
#define stat_level_get(o,s) ((s)==STAT_RACE?2:1)
#define background_get(o) 3
#define object_examine_bounded(o,p,b,n) snprintf(b,n,"Ada")
#define item_inventory_source(o) obj_field_int32_get(o, OBJ_F_CONTAINER_INVENTORY_SOURCE)
#define sub_4EFAE0(o,n) (clears++,count=0)
#define invensource_get_id_list(i,s) (*(s)=loot)
#define item_gold_transfer(a,b,q,c) (count++)
#define mp_object_create(p,l,i) ((*(i)=1),true)
#define item_transfer(i,o) ((void)(i),count++,true)
#define object_destroy(i) assert(false)
#define item_wield_best_all(o,h) assert(false)
static int obj_field_int32_get(int64_t o,int f) {
    assert(o==1);
    switch(f){
    case OBJ_F_TYPE:return OBJ_TYPE_CONTAINER;
    case OBJ_F_CONTAINER_FLAGS:return flags;
    case OBJ_F_CONTAINER_INVENTORY_NUM:return count;
    case OBJ_F_CONTAINER_INVENTORY_SOURCE:return source;
    default:assert(false);
    }
}
static void obj_field_int32_set(int64_t o,int f,int v) {
    assert(o==1);
    if(f==OBJ_F_CONTAINER_FLAGS)flags=v;
    else {assert(f==OBJ_F_CONTAINER_INVENTORY_SOURCE);source=v;}
}
''' + item[item.index('static unsigned int container_loot_seed('):item.index('static void item_restock_log(')] + r'''
int main(void) {
    assert(item_container_is_empty(1));
    count=1;assert(!item_container_is_empty(1));
    count=0;script=123;assert(!item_container_is_empty(1));script=0;
    source=1;flags=1;assert(item_container_is_empty(1) && !clears && source==1);
    flags|=OCOF_INVEN_SPAWN_ONCE;
    network=true;assert(!item_container_is_empty(1));network=false;
    item_editor=true;assert(!item_container_is_empty(1));item_editor=false;
    int empty=0;
    for(tile=0;tile<1000;tile++){
        loot=(InvenSourceSet){.min_coins=tile%2?-20:0,.max_coins=tile%2?10:0,.cnt=3,.rate={0,20,35}};
        int initial=flags=OCOF_INVEN_SPAWN_ONCE|(tile&1);
        source=1;count=clears=0;
        assert(container_loot_seed(tile)==(unsigned)tile+7+'A'*'d');
        random_seed(1234);
        bool predicted=item_container_is_empty(1);
        assert(item_container_is_empty(1)==predicted);
        assert(!count && !clears && flags==initial && source==1);
        assert(random_rand()==(int)(((1664525u*1234u+1013904223u)>>8)&0x7fff));
        sub_463E20(1);
        assert(clears==1 && !source && flags==(tile&1));
        assert(predicted==(!count) && item_container_is_empty(1)==predicted);
        empty+=predicted;
    }
    assert(empty>0 && empty<1000);
    puts("PASS: 1000 container previews match opening, no inventory or global RNG changes");
}
'''
with tempfile.TemporaryDirectory() as work:
    exe = Path(work) / 'preview'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-Werror', '-x', 'c', '-', '-o', str(exe)], input=source, text=True, check=True)
    subprocess.run([exe], check=True)
