"""Isolate the campaign recovery and the equipment script's removal action."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

game = Path(__file__).resolve().parents[1] / "source/src/game"
items = (game / "item.c").read_text(encoding="utf-8")
script = (game / "script.c").read_text(encoding="utf-8")
repair = items[items.index("static bool item_virgil_has_possible_dexterity_source"):items.index("// 0x465530")]
remove = script[script.index("    case SAT_REMOVE_EFFECT:"):script.index("    case SAT_ACTION_USE_ITEM:")]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "game/descriptions.h"
enum { FIRST_WEAR_INV_LOC=1000, LAST_WEAR_INV_LOC=1008, OBJ_F_ITEM_SPELL_1,
       OBJ_F_DESCRIPTION, OBJ_F_SCRIPTS_IDX, SAP_WIELD_ON, SAP_DIALOG, STAT_DEXTERITY,
       EFFECT_CAUSE_ITEM, SAT_REMOVE_EFFECT, NEXT };
typedef struct {struct {unsigned counters;} hdr; int num;} Script;
typedef struct Node {int64_t obj; struct Node* next;} ObjectNode;
typedef struct {ObjectNode* head;} ObjectList;
static ObjectNode follower={2,NULL};
static Script dialog={.num=1324},wear;
static bool campaign=true,native=true;
static int desc=31073,gear,spell=10000,items,other,logs,locks;
static bool modern_campaign_combat(void){return campaign;}
static bool effect_is_single_stat_adjustment(int e,int s,int n){
    assert(e==118 && s==STAT_DEXTERITY && n==1);return native;
}
static int player_get_local_pc_obj(void){return 1;}
static void object_list_followers(int pc,ObjectList* l){assert(pc==1);l->head=&follower;locks++;}
static void object_list_destroy(ObjectList* l){assert(l->head==&follower);locks--;}
static int obj_field_int32_get(int obj,int f){
    if(f==OBJ_F_DESCRIPTION){assert(obj==2);return desc;}
    assert(obj==3 && f==OBJ_F_ITEM_SPELL_1);return spell;
}
static void obj_arrayfield_script_get(int obj,int f,int slot,Script* out){
    assert(f==OBJ_F_SCRIPTS_IDX);
    if(slot==SAP_DIALOG){assert(obj==2);*out=dialog;}
    else {assert(slot==SAP_WIELD_ON && obj==3);*out=wear;}
}
static int64_t item_wield_get(int obj,int slot){assert(obj==2);return gear && slot==1002?3:0;}
static int sub_49B290(int obj){assert(obj==3);return gear;}
static int effect_count_effects_of_type(int obj,int e){assert(obj==2 && e==118);return items+other;}
static bool effect_remove_one_with_cause(int obj,int e,int cause){
    assert(obj==2 && e==118 && cause==EFFECT_CAUSE_ITEM);
    if(!items)return false;
    items--;return true;
}
static void gamelib_save_log(const char* event,const char* detail){
    assert(!strcmp(event,"load_finalize_recovery") && !strcmp(detail,"orphan_item_dexterity"));logs++;
}
''' + repair + r'''
static void effect_remove_one_typed(int obj,int e){assert(obj==2 && e==118);other--;}
#define script_resolve_focus_obj(a,b,c,d,e) 1
#define script_get_value(a,b,c) 118
#define sub_44B8F0(a,b) ((void)0)
static int unequip(int number) {
    Script running={.num=number};
    struct Invocation {int attachment_point; Script* script;} call={SAP_WIELD_ON,&running};
    struct State {struct Invocation* invocation;} current={&call},*state=&current;
    int64_t handles[]={2};
    switch(SAT_REMOVE_EFFECT){
''' + remove + r'''
    }
    return -1; /* A fallthrough must fail the NEXT assertions below. */
}
int main(void){
    items=1;
    campaign=false;item_repair_virgil_dexterity();campaign=true;
    desc++;item_repair_virgil_dexterity();desc--;
    dialog.num++;item_repair_virgil_dexterity();dialog.num--;
    native=false;item_repair_virgil_dexterity();native=true;
    gear=BP_CHARGED_RING;item_repair_virgil_dexterity();
    gear=BP_MEDALLION;wear.num=999;item_repair_virgil_dexterity();
    wear.num=28012;wear.hdr.counters=0x760101;item_repair_virgil_dexterity();
    wear.num=0;spell=1;item_repair_virgil_dexterity();spell=10000;
    assert(items==1 && logs==0);
    other=1;item_repair_virgil_dexterity();assert(items==1 && other==1);
    items=0;item_repair_virgil_dexterity();assert(other==1 && !logs);
    items=1;other=0;wear.num=30013;
    item_repair_virgil_dexterity();item_repair_virgil_dexterity();
    assert(!items && logs==1 && !locks);
    items=1;other=1;
    assert(unequip(28012)==NEXT && !items && other==1);
    assert(unequip(28012)==NEXT && !items && other==1);
    assert(unequip(42)==NEXT && !other);
    puts("PASS: orphaned DX, equipped rings, custom gear, ambiguous stacks and independent causes");
}
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    (path / "test.c").write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-I", str(game.parent), "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], check=True)
