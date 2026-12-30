#!/usr/bin/env python3
"""Item menu actions: first option, giving, stacks, refusals and dropping."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / "source/src"
inven = (source / "ui/inven_ui.c").read_text(encoding="utf-8")
give = (source / "ui/modern_inventory_give.inc").read_text(encoding="utf-8")
header = (source / "ui/modern_ui.h").read_text(encoding="utf-8")
cannot = re.search(r"typedef enum ItemCannot \{.*?\} ItemCannot;", (source / "game/item.h").read_text(encoding="utf-8"), re.S)
actions = header[header.index("typedef enum ModernItemAction {"):header.index("ModernItemAction modern_inventory_item_action(")]

# The amount window asks the gift first, before the trade code that has no target here.
confirm = inven[inven.index("\nvoid sub_578B80(int a1)\n{"):]
assert confirm.index("inventory_give_amount(a1)") < confirm.index("MALLOC(")
# The classic right click is still there for trades, containers and stealing.
assert "item_use_on_obj(inven_ui_pc_obj, v1, inven_ui_pc_obj)" in inven

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
''' + cannot.group(0) + "\n" + actions + r'''
#define OBJ_HANDLE_NULL 0
#define IS_WEAR_INV_LOC(x) ((x)>=1000 && (x)<=1008)
#define IS_HOTKEY_INV_LOC(x) ((x)>=2000 && (x)<=2009)
enum {OBJ_F_TYPE,OBJ_F_FLAGS,OBJ_F_ITEM_FLAGS,OBJ_F_AMMO_TYPE,OBJ_F_SPELL_FLAGS,QUANTITY,PLACE,LEADER,WEIGHT,SLOT,FIELDS};
enum {OBJ_TYPE_WEAPON=1,OBJ_TYPE_ARMOR,OBJ_TYPE_AMMO,OBJ_TYPE_GOLD,OBJ_TYPE_FOOD,OBJ_TYPE_SCROLL,OBJ_TYPE_WRITTEN,OBJ_TYPE_GENERIC,OBJ_TYPE_KEY};
enum {OIF_NO_DROP=0x20,OIF_NEEDS_TARGET=0x100,OIF_CAN_USE_BOX=0x200,OIF_USE_IS_THROW=0x400};
enum {OF_OFF=1,OF_DESTROYED=2,OSF_SUMMONED=1,ITEM_SOUND_DROP=1};
enum {INVEN_UI_MODE_INVENTORY,INVEN_UI_MODE_BARTER,INVEN_UI_MODE_LOOT,INVEN_UI_MODE_STEAL};
enum {INTGAME_MODE_MAIN,INTGAME_MODE_INVEN,INTGAME_MODE_QUANTITY,ROTWIN_TYPE_QUANTITY};
enum {HERO=1,VIRGIL,MAGNUS,STRANGER,SWORD,MAIL,GOLD,ARROWS,NOTE,POTION,SCROLL,GRENADE,PICKS,KEY,JUNK,PILE,OBJECTS};
static int f[OBJECTS][FIELDS],capacity[OBJECTS];
static int64_t parent[OBJECTS];
static bool inven_ui_created=true,net,turns,realtime,script_refuses,no_room,scroll_refused;
static int inven_ui_mode,ui_mode=INTGAME_MODE_INVEN,dword_68111C[1],dword_739F80,dword_739F84,dword_739F60;
static int64_t inven_ui_pc_obj=HERO,inven_ui_drag_item_obj,qword_739F68,qword_739F70,qword_739F78,qword_681450,turn=HERO;
static int64_t used,used_on,equipped,dropped,refused_item,refused_for;
static int uses,moved,sounds,engine_refusals,ui_refusals,last_reason,refreshed,drop_flags,amount_windows;
static bool obj_handle_is_valid(int64_t o){return o>0 && o<OBJECTS;}
static int obj_field_int32_get(int64_t o,int field){assert(obj_handle_is_valid(o));return f[o][field];}
static void obj_field_int32_set(int64_t o,int field,int v){assert(obj_handle_is_valid(o));f[o][field]=v;}
static bool item_parent(int64_t i,int64_t* o){*o=parent[i];return parent[i]!=0;}
static int item_inventory_location_get(int64_t i){return f[i][PLACE];}
static int item_location_get(int64_t i){return f[i][SLOT]?f[i][SLOT]:-1;}
static bool tig_net_is_active(void){return net;}
static bool combat_turn_based_is_active(void){return turns;}
static bool combat_realtime_active(void){return realtime;}
static int64_t combat_turn_based_whos_turn_get(void){return turn;}
static int64_t player_get_local_pc_obj(void){return HERO;}
static int64_t critter_pc_leader_get(int64_t o){return f[o][LEADER];}
static bool critter_is_dead(int64_t o){return f[o][QUANTITY]==-1;}
static int sub_462C30(int64_t o,int64_t i){assert(o);return f[i][OBJ_F_ITEM_FLAGS]&OIF_CAN_USE_BOX?ITEM_CANNOT_OK:ITEM_CANNOT_NOT_USABLE;}
static int sub_462410(int64_t i,int* field){int t=f[i][OBJ_F_TYPE];if(t!=OBJ_TYPE_GOLD && t!=OBJ_TYPE_AMMO)return -1;*field=QUANTITY;return 0;}
static int weight(int64_t i){int t=f[i][OBJ_F_TYPE];return t==OBJ_TYPE_AMMO?f[i][QUANTITY]/4:t==OBJ_TYPE_GOLD?0:f[i][WEIGHT];}
static int load(int64_t o){int n=0;for(int i=SWORD;i<OBJECTS;i++)if(parent[i]==o)n+=weight(i);return n;}
static int item_check_remove(int64_t i){return f[i][OBJ_F_ITEM_FLAGS]&OIF_NO_DROP?ITEM_CANNOT_NOT_DROPPABLE:ITEM_CANNOT_OK;}
static int item_check_insert(int64_t i,int64_t o,int* l){assert(!l);
    return load(o)+weight(i)>capacity[o]?ITEM_CANNOT_TOO_HEAVY:no_room?ITEM_CANNOT_NO_ROOM:ITEM_CANNOT_OK;}
static bool item_transfer_ex(int64_t i,int64_t o,int l){assert(l==-1);if(script_refuses)return false;
    if(item_check_remove(i) || item_check_insert(i,o,NULL))return false;
    parent[i]=o;f[i][PLACE]=0;return true;}
static bool pile_transfer(int64_t from,int64_t to,int n,int64_t i){assert(parent[i]==from && n>0 && n<=f[i][QUANTITY]);
    if(n==f[i][QUANTITY]){parent[i]=to;return true;}
    f[i][QUANTITY]-=n;memcpy(f[PILE],f[i],sizeof(f[i]));f[PILE][QUANTITY]=n;parent[PILE]=to;return true;}
static bool item_gold_transfer(int64_t a,int64_t b,int n,int64_t i){assert(f[i][OBJ_F_TYPE]==OBJ_TYPE_GOLD);return pile_transfer(a,b,n,i);}
static bool item_ammo_transfer(int64_t a,int64_t b,int n,int t,int64_t i){assert(t==7 && f[i][OBJ_F_TYPE]==OBJ_TYPE_AMMO);return pile_transfer(a,b,n,i);}
static int dword_68346C;
static void sub_575770(void){assert(!dword_68346C);inven_ui_drag_item_obj=0;}
static void item_inventory_slots_get(int64_t o,int* s){assert(o==inven_ui_pc_obj && s);}
static void redraw_inven(bool full){(void)full;refreshed++;}
static void intgame_refresh_cursor(void){}
static int intgame_mode_get(void){return ui_mode;}
static bool intgame_mode_set(int m){ui_mode=m;if(m==INTGAME_MODE_QUANTITY)amount_windows++;return true;}
static void iso_interface_window_set(int w){assert(w==ROTWIN_TYPE_QUANTITY);}
static int sfx_item_sound(int64_t i,int64_t o,int64_t t,int k){assert(i && o && !t);return k;}
static void gsound_play_sfx(int s,int n){assert(s && n==1);sounds++;}
static void modern_ui_item_moved(void){moved++;}
static void modern_ui_item_refused(int64_t i,int64_t c,int r){assert(r<0);refused_item=i;refused_for=c;last_reason=r;ui_refusals++;}
static void inven_ui_refused(int64_t i,int64_t c,int r){assert(r>0);refused_item=i;refused_for=c;last_reason=r;engine_refusals++;}
static bool inven_ui_scroll_refused(int64_t i){assert(i);return scroll_refused;}
static void item_use_on_obj(int64_t o,int64_t i,int64_t t){assert(o==inven_ui_pc_obj);used=i;used_on=t;uses++;}
static bool modern_inventory_gamepad_equip(int64_t i){equipped=i;return true;}
/* The engine's own drop, throw and trade path. */
static void sub_5788C0(int64_t i,int64_t t,int l,int flags){assert(!t && l==-1 && qword_681450==inven_ui_pc_obj);
    dropped=i;drop_flags=flags;if(flags==2 && f[i][OBJ_F_TYPE]==OBJ_TYPE_GOLD){intgame_mode_set(INTGAME_MODE_QUANTITY);return;}
    if(flags==2 && !script_refuses)parent[i]=0;}
''' + give + r'''
static void item(int64_t o,int type,int flags,int slot,int w,int n)
{
    memset(f[o],0,sizeof(f[o]));f[o][OBJ_F_TYPE]=type;f[o][OBJ_F_ITEM_FLAGS]=flags;f[o][SLOT]=slot;f[o][WEIGHT]=w;f[o][QUANTITY]=n;
    f[o][OBJ_F_AMMO_TYPE]=7;parent[o]=HERO;
}
static void reset(void)
{
    memset(f,0,sizeof(f));memset(parent,0,sizeof(parent));
    for(int o=HERO;o<=STRANGER;o++)capacity[o]=100;
    f[VIRGIL][LEADER]=f[MAGNUS][LEADER]=HERO;
    item(SWORD,OBJ_TYPE_WEAPON,0,1004,10,0);item(MAIL,OBJ_TYPE_ARMOR,0,1006,95,0);
    item(GOLD,OBJ_TYPE_GOLD,0,0,0,50);item(ARROWS,OBJ_TYPE_AMMO,0,0,0,40);
    item(NOTE,OBJ_TYPE_WRITTEN,OIF_CAN_USE_BOX,0,1,0);item(POTION,OBJ_TYPE_FOOD,OIF_CAN_USE_BOX|OIF_NEEDS_TARGET,0,1,0);
    item(SCROLL,OBJ_TYPE_SCROLL,OIF_CAN_USE_BOX|OIF_NEEDS_TARGET,0,1,0);
    item(GRENADE,OBJ_TYPE_GENERIC,OIF_CAN_USE_BOX|OIF_USE_IS_THROW,0,1,0);
    item(PICKS,OBJ_TYPE_GENERIC,OIF_CAN_USE_BOX|OIF_NEEDS_TARGET,0,1,0);
    item(KEY,OBJ_TYPE_KEY,OIF_CAN_USE_BOX,0,0,0);item(JUNK,OBJ_TYPE_GENERIC,OIF_NO_DROP,0,1,0);
    capacity[HERO]=1000;inven_ui_pc_obj=turn=HERO;inven_ui_mode=INVEN_UI_MODE_INVENTORY;ui_mode=INTGAME_MODE_INVEN;
    inven_ui_created=true;net=turns=realtime=script_refuses=no_room=scroll_refused=false;inven_ui_drag_item_obj=0;
    used=used_on=equipped=dropped=refused_item=refused_for=0;dword_739F60=0;
    uses=moved=sounds=engine_refusals=ui_refusals=last_reason=refreshed=drop_flags=amount_windows=0;
}
/* The mode the engine leaves before it reports the amount. */
static bool confirm(int n){ui_mode=INTGAME_MODE_INVEN;return inventory_give_amount(n);}
static int total(int64_t i){int n=0;for(int o=GOLD;o<OBJECTS;o++)if(parent[o] && f[o][OBJ_F_TYPE]==f[i][OBJ_F_TYPE])n+=f[o][QUANTITY];return n;}

int main(void)
{
    /* First option of each kind of item. */
    reset();
    assert(modern_inventory_item_action(SWORD)==ITEM_ACTION_EQUIP && modern_inventory_item_action(MAIL)==ITEM_ACTION_EQUIP);
    f[SWORD][PLACE]=1004;assert(modern_inventory_item_action(SWORD)==ITEM_ACTION_TAKE_OFF);
    f[SWORD][PLACE]=2003;assert(modern_inventory_item_action(SWORD)==ITEM_ACTION_NONE);
    assert(modern_inventory_item_action(NOTE)==ITEM_ACTION_READ);
    assert(modern_inventory_item_action(POTION)==ITEM_ACTION_USE && modern_inventory_item_action(SCROLL)==ITEM_ACTION_USE
        && modern_inventory_item_action(GRENADE)==ITEM_ACTION_USE && modern_inventory_item_action(PICKS)==ITEM_ACTION_USE);
    assert(modern_inventory_item_action(GOLD)==ITEM_ACTION_NONE && modern_inventory_item_action(ARROWS)==ITEM_ACTION_NONE
        && modern_inventory_item_action(JUNK)==ITEM_ACTION_NONE);
    /* Nothing is offered in shared inventories, for another owner or in a network game. */
    for(int mode=INVEN_UI_MODE_BARTER;mode<=INVEN_UI_MODE_STEAL;mode++) {
        inven_ui_mode=mode;assert(!modern_inventory_item_action(NOTE) && modern_inventory_give_blocked(NOTE) && modern_inventory_drop_reason(NOTE));
        modern_inventory_give(NOTE,VIRGIL);modern_inventory_drop(NOTE);assert(parent[NOTE]==HERO);
    }
    reset();parent[NOTE]=VIRGIL;assert(!modern_inventory_item_action(NOTE) && modern_inventory_give_reason(NOTE,MAGNUS,1)==ITEM_GIVE_REFUSED);
    reset();net=true;assert(modern_inventory_give_reason(NOTE,VIRGIL,1)==ITEM_GIVE_REFUSED);

    /* Using: food and potions act on their owner, a scroll or picks ask for a target. */
    reset();
    modern_inventory_item_act(SWORD);assert(equipped==SWORD && !uses);
    modern_inventory_item_act(POTION);assert(used==POTION && used_on==HERO);
    modern_inventory_item_act(NOTE);assert(used==NOTE && used_on==HERO);
    modern_inventory_item_act(SCROLL);assert(used==SCROLL && !used_on);
    modern_inventory_item_act(PICKS);assert(used==PICKS && !used_on && uses==4);
    modern_inventory_item_act(GRENADE);assert(dropped==GRENADE && drop_flags==4 && uses==4);
    modern_inventory_item_act(JUNK);assert(uses==4);
    scroll_refused=true;modern_inventory_item_act(SCROLL);scroll_refused=false;
    turns=true;turn=VIRGIL;modern_inventory_item_act(POTION);assert(uses==4);
    turn=HERO;modern_inventory_item_act(POTION);assert(uses==5);

    /* Anyone gives to anyone: hero to companion, companion to companion, companion to hero. */
    reset();
    modern_inventory_give(SWORD,VIRGIL);assert(parent[SWORD]==VIRGIL && moved==1 && sounds==1 && refreshed);
    inven_ui_pc_obj=VIRGIL;modern_inventory_give(SWORD,MAGNUS);assert(parent[SWORD]==MAGNUS);
    inven_ui_pc_obj=MAGNUS;f[SWORD][PLACE]=1004;modern_inventory_give(SWORD,HERO);
    assert(parent[SWORD]==HERO && moved==3 && !engine_refusals && !ui_refusals);

    /* Refusals change nothing and say why. */
    reset();
    capacity[VIRGIL]=90;assert(modern_inventory_give_reason(MAIL,VIRGIL,1)==ITEM_CANNOT_TOO_HEAVY);
    modern_inventory_give(MAIL,VIRGIL);assert(parent[MAIL]==HERO && last_reason==ITEM_CANNOT_TOO_HEAVY && refused_for==VIRGIL && !moved);
    no_room=true;modern_inventory_give(SWORD,VIRGIL);assert(parent[SWORD]==HERO && last_reason==ITEM_CANNOT_NO_ROOM);no_room=false;
    modern_inventory_give(JUNK,VIRGIL);assert(parent[JUNK]==HERO && last_reason==ITEM_CANNOT_NOT_DROPPABLE && engine_refusals==3);
    script_refuses=true;modern_inventory_give(SWORD,VIRGIL);
    assert(parent[SWORD]==HERO && last_reason==ITEM_GIVE_REFUSED && ui_refusals==1 && !moved && !sounds);script_refuses=false;
    modern_inventory_give(SWORD,STRANGER);modern_inventory_give(SWORD,HERO);modern_inventory_give(SWORD,0);
    f[VIRGIL][OBJ_F_SPELL_FLAGS]=OSF_SUMMONED;modern_inventory_give(SWORD,VIRGIL);
    f[MAGNUS][QUANTITY]=-1;modern_inventory_give(SWORD,MAGNUS);assert(parent[SWORD]==HERO && ui_refusals==6);
    reset();turns=true;modern_inventory_give(SWORD,VIRGIL);assert(parent[SWORD]==HERO && last_reason==ITEM_GIVE_COMBAT);
    turns=false;realtime=true;assert(modern_inventory_give_blocked(SWORD)==ITEM_GIVE_COMBAT);
    assert(modern_inventory_drop_reason(SWORD)==ITEM_CANNOT_OK);
    reset();inven_ui_drag_item_obj=MAIL;modern_inventory_give(SWORD,VIRGIL);modern_inventory_drop(SWORD);assert(parent[SWORD]==HERO && !dropped);

    /* Stacks ask for the amount and remember who gets it. */
    reset();
    modern_inventory_give(GOLD,MAGNUS);assert(amount_windows==1 && parent[GOLD]==HERO && !moved);
    assert(confirm(20) && f[GOLD][QUANTITY]==30 && parent[PILE]==MAGNUS && f[PILE][QUANTITY]==20 && moved==1 && total(GOLD)==50);
    assert(!inventory_give_amount(5)); /* Only once, then the trade code runs again. */
    modern_inventory_give(GOLD,MAGNUS);assert(confirm(0) && f[GOLD][QUANTITY]==30 && moved==1);
    modern_inventory_give(GOLD,MAGNUS);assert(confirm(31) && f[GOLD][QUANTITY]==30 && last_reason==ITEM_GIVE_REFUSED);
    reset();f[GOLD][QUANTITY]=1;modern_inventory_give(GOLD,VIRGIL);assert(!amount_windows && parent[GOLD]==VIRGIL);
    /* The weight counts the chosen amount: 5 left, 20 arrows weigh 5. */
    reset();capacity[VIRGIL]=5;assert(modern_inventory_give_reason(ARROWS,VIRGIL,1)==ITEM_CANNOT_OK);
    modern_inventory_give(ARROWS,VIRGIL);assert(confirm(40) && parent[ARROWS]==HERO && f[ARROWS][QUANTITY]==40 && last_reason==ITEM_CANNOT_TOO_HEAVY);
    modern_inventory_give(ARROWS,VIRGIL);assert(confirm(20) && f[ARROWS][QUANTITY]==20 && f[PILE][QUANTITY]==20 && parent[PILE]==VIRGIL);
    /* Whatever changed while the window was open is checked again. */
    reset();modern_inventory_give(GOLD,VIRGIL);f[VIRGIL][LEADER]=0;assert(confirm(10) && f[GOLD][QUANTITY]==50 && last_reason==ITEM_GIVE_REFUSED);
    reset();modern_inventory_give(GOLD,VIRGIL);turns=true;assert(confirm(10) && f[GOLD][QUANTITY]==50 && last_reason==ITEM_GIVE_COMBAT);
    reset();modern_inventory_give(GOLD,VIRGIL);inven_ui_pc_obj=MAGNUS;assert(confirm(10) && f[GOLD][QUANTITY]==50 && !moved);
    reset();modern_inventory_give(GOLD,VIRGIL);inven_ui_created=false;assert(confirm(10) && f[GOLD][QUANTITY]==50 && !moved);

    /* Dragging onto a portrait: the item goes back to its place before the checks. */
    reset();dword_68346C=1;inven_ui_drag_item_obj=SWORD;f[SWORD][PLACE]=1004;
    modern_inventory_give_held(VIRGIL);assert(parent[SWORD]==VIRGIL && !inven_ui_drag_item_obj && moved==1);
    reset();capacity[VIRGIL]=0;inven_ui_drag_item_obj=SWORD;f[SWORD][PLACE]=1004;
    modern_inventory_give_held(VIRGIL);assert(parent[SWORD]==HERO && f[SWORD][PLACE]==1004 && !inven_ui_drag_item_obj && engine_refusals==1);
    inven_ui_drag_item_obj=SWORD;modern_inventory_give_held(HERO);assert(!inven_ui_drag_item_obj && !ui_refusals && engine_refusals==1);
    inven_ui_drag_item_obj=GOLD;modern_inventory_give_held(MAGNUS);assert(amount_windows==1 && confirm(9) && f[GOLD][QUANTITY]==41);
    reset();inven_ui_mode=INVEN_UI_MODE_LOOT;inven_ui_drag_item_obj=SWORD;modern_inventory_give_held(VIRGIL);assert(inven_ui_drag_item_obj==SWORD);

    /* Dropping. */
    reset();
    modern_inventory_drop(SWORD);assert(!parent[SWORD] && drop_flags==2 && !engine_refusals);
    modern_inventory_drop(JUNK);assert(parent[JUNK]==HERO && last_reason==ITEM_CANNOT_NOT_DROPPABLE && dropped==SWORD);
    script_refuses=true;modern_inventory_drop(MAIL);assert(parent[MAIL]==HERO && engine_refusals==2);script_refuses=false;
    modern_inventory_drop(GOLD);assert(ui_mode==INTGAME_MODE_QUANTITY && engine_refusals==2 && !confirm(5));
    puts("PASS: item actions, gifts between any two party members, stacks, refusals and drops");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-inventory-give-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
