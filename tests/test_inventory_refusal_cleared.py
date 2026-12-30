#!/usr/bin/env python3
"""A refusal goes away with the next successful transfer, equip or drop."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
inven = (root / "source/src/ui/inven_ui.c").read_text(encoding="utf-8")


def function(name):
    match = re.search(r"^\w[\w ]*[ *]" + name + r"\([^;{]*\)\n\{", inven, re.M)
    assert match, name
    return inven[match.start():inven.index("\n}", match.end()) + 2] + "\n"


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define MALLOC malloc
#define FREE free
#define IS_WEAR_INV_LOC(x) ((x)>=1000 && (x)<2000)
#define IS_HOTKEY_INV_LOC(x) ((x)>=2000)
enum {OID_TYPE_NULL,OID_TYPE_GUID};
enum {OBJ_F_TYPE,OBJ_F_LOCATION,OBJ_F_AMMO_TYPE,OBJ_F_ITEM_FLAGS};
enum {OBJ_TYPE_GOLD=1,OBJ_TYPE_AMMO,OBJ_TYPE_WEAPON};
enum {ITEM_CANNOT_OK,ITEM_CANNOT_NO_ROOM};
enum {ITEM_SOUND_PICKUP,ITEM_SOUND_DROP};
enum {ITEM_INV_LOC_RING1=1001,ITEM_INV_LOC_RING2,ITEM_INV_LOC_WEAPON=1004,OIF_IDENTIFIED=1};
enum {INVEN_UI_MODE_INVENTORY,INVEN_UI_MODE_BARTER,INVEN_UI_MODE_LOOT};
enum {INTGAME_MODE_INVEN,INTGAME_MODE_QUANTITY,ROTWIN_TYPE_QUANTITY};
typedef struct {int type;int64_t obj;} ObjectID;
typedef struct {int type,field_8,field_58,field_5C,field_60;int64_t field_68;
    ObjectID field_10,field_28,field_40,field_70,field_88,field_A0;} Packet81;
enum {HERO=1,CHEST,SWORD,OLD,GOLD};
static int64_t parent[8];static int place[8];
static int check_remove,check_insert,moved,refused;static bool room=true,works=true;
static int64_t inven_ui_pc_obj=HERO,qword_681450,qword_682C78,qword_6813A8=CHEST,qword_739F70,qword_739F78,qword_739F68,inven_ui_drag_item_obj;
static int dword_739F80,dword_681440,dword_739F84,dword_739F60,dword_739F58,dword_6810FC,dword_68346C;
static int dword_68111C[1],dword_681518[1],inven_ui_mode=INVEN_UI_MODE_LOOT;static bool inven_ui_created=true,filter_sales;
static char byte_68241C[8],byte_682804[8],byte_682BEC[8],byte_6812FC[8],byte_6813C0[8],byte_681468[8];
static void modern_ui_item_moved(void){moved++;}
static void inven_ui_refused(int64_t i,int64_t c,int r){assert(i&&c&&r);refused++;}
static int64_t player_get_local_pc_obj(void){return HERO;}
static bool player_is_local_pc_obj(int64_t o){return o==HERO;}
static void sub_4A51C0(int64_t p,int64_t i){assert(p&&i);}
static int item_check_remove(int64_t i){assert(i);return check_remove;}
static bool item_parent(int64_t i,int64_t* o){if(o)*o=parent[i];return parent[i]!=0;}
static int item_inventory_location_get(int64_t i){return place[i];}
static int item_location_get(int64_t i){assert(i);return ITEM_INV_LOC_WEAPON;}
static void item_inventory_slots_set(int64_t i,int l,int* s,int v){assert(i&&l>=0&&s&&!v);}
static bool item_inventory_slots_has_room_for(int64_t i,int64_t o,int l,int* s){assert(i&&o&&l>=0&&s);return room;}
static void item_inventory_slots_get(int64_t o,int* s){assert(o&&s);}
static void critter_encumbrance_recalc_feedback_disable(void){}
static void critter_encumbrance_recalc_feedback_enable(void){}
static void item_remove(int64_t i){parent[i]=0;}
static int item_check_insert(int64_t i,int64_t o,int* l){assert(i&&o&&!l);return check_insert;}
static void item_insert(int64_t i,int64_t o,int l){parent[i]=o;place[i]=l;}
static bool item_transfer_ex(int64_t i,int64_t o,int l){if(works)item_insert(i,o,l);return works;}
static bool item_drop(int64_t i){if(works)parent[i]=0;return works;}
static bool item_wield_set(int64_t i,int l){if(works)place[i]=l;return works;}
static int64_t item_wield_get(int64_t o,int l){assert(o&&l);return 0;}
static bool sub_464C80(int64_t i){if(works)place[i]=0;return works;}
static int sub_464D20(int64_t i,int l,int64_t o){assert(i&&l&&o);return check_insert;}
static int sfx_item_sound(int64_t i,int64_t o,int64_t t,int k){(void)i;(void)o;(void)t;return k;}
static void gsound_play_sfx(int s,int n){assert(s>=0&&n);}
static void sub_4EED00(int64_t o,int s){assert(o&&s>=0);}
static int obj_field_int32_get(int64_t o,int f){return f==OBJ_F_TYPE?(o==GOLD?OBJ_TYPE_GOLD:OBJ_TYPE_WEAPON):f==OBJ_F_AMMO_TYPE;}
static void obj_field_int32_set(int64_t o,int f,unsigned v){assert(o&&f&&v);}
static int64_t obj_field_int64_get(int64_t o,int f){return o+f;}
static void sub_575770(void){}
static void sub_462410(int64_t i,int* f){assert(i);*f=OBJ_F_AMMO_TYPE;}
static int intgame_mode_get(void){return INTGAME_MODE_INVEN;}
static void intgame_mode_set(int m){assert(m);}
static void iso_interface_window_set(int m){assert(m);}
static void intgame_refresh_cursor(void){}
static ObjectID obj_get_id(int64_t o){return (ObjectID){OID_TYPE_GUID,o};}
static int64_t obj_pool_perm_lookup(ObjectID id){return id.type==OID_TYPE_NULL?0:id.obj;}
static int64_t sub_529520(void){return 0;}
static bool tig_net_is_active(void){return false;}
static bool tig_net_is_host(void){return false;}
static void tig_net_send_app_all(void* p,size_t n){assert(p&&n);}
static void tig_debug_printf(const char* t,...){assert(t);}
static void object_examine(int64_t a,int64_t b,char* t){assert(a&&b&&t);}
static void objid_id_to_str(char* t,ObjectID id){assert(t&&id.type);}
static int item_cost(int64_t i,int64_t a,int64_t b,bool c){assert(i&&a&&b);return c;}
static int item_worth(int64_t i){assert(i);return 1;}
static int item_gold_get(int64_t o){assert(o);return 0;}
static bool item_gold_transfer(int64_t a,int64_t b,int n,int64_t g){(void)a;(void)b;assert(n);(void)g;return works;}
static bool item_ammo_transfer(int64_t a,int64_t b,int n,int t,int64_t g){(void)a;(void)b;(void)t;(void)g;assert(n);return works;}
static int64_t item_gold_create(int n,int64_t l){assert(n&&l);return GOLD;}
static int64_t item_ammo_create(int n,int t,int64_t l){(void)t;assert(n&&l);return GOLD;}
static void object_pickup(int64_t i,int64_t o){parent[i]=o;}
static void sub_466E50(int64_t i,int64_t l){assert(l);parent[i]=0;}
static void sub_573630(int64_t i){assert(i);}
static void sub_4C11D0(int64_t a,int64_t b,int n){(void)a;(void)b;(void)n;}
static void dialog_copy_npc_gamble_msg(int64_t a,int64_t b,int n,char* t){(void)a;(void)b;(void)n;*t=0;}
static void dialog_copy_npc_not_enough_money_msg(int64_t a,int64_t b,char* t){(void)a;(void)b;*t=0;}
static void redraw_inven(bool full){(void)full;}
static void inventory_refresh_sales(void){}
static void modern_pad_log(const char* e,int a,int b){(void)a;(void)b;assert(e);}
static bool inventory_give_amount(int n){assert(n>=0);return false;}
static void sub_578B80(int a1);
static bool sub_578EA0(Packet81* pkt);
''' + "".join(map(function, ("sub_5788C0", "sub_578B80", "sub_578EA0", "modern_inventory_gamepad_equip"))) + r'''
static void move(int64_t item,int64_t from,int64_t to,int slot,int flags)
{
    parent[item]=from;place[item]=0;qword_681450=from;dword_681440=0;moved=refused=0;
    sub_5788C0(item,to,slot,flags);
}
int main(void)
{
    /* One item, one of "Transfer all" (0x20), one worn at once, one dropped. */
    move(SWORD,HERO,CHEST,3,1);assert(parent[SWORD]==CHEST && moved==1);
    move(SWORD,CHEST,HERO,3,0x21);assert(parent[SWORD]==HERO && moved==1);
    move(SWORD,CHEST,HERO,ITEM_INV_LOC_WEAPON,1);assert(place[SWORD]==ITEM_INV_LOC_WEAPON && moved==1);
    move(SWORD,HERO,0,-1,2);assert(!parent[SWORD] && moved==1);
    move(GOLD,CHEST,HERO,3,0x21);assert(moved==1);
    /* Worn from the same inventory. */
    move(SWORD,HERO,HERO,ITEM_INV_LOC_WEAPON,1);assert(place[SWORD]==ITEM_INV_LOC_WEAPON && moved==1);
    /* What did not move leaves the refusal in place. */
    check_insert=ITEM_CANNOT_NO_ROOM;move(SWORD,HERO,HERO,ITEM_INV_LOC_WEAPON,1);assert(!place[SWORD] && !moved);check_insert=0;
    room=false;move(SWORD,HERO,HERO,3,1);assert(!moved);room=true;
    check_remove=1;move(SWORD,HERO,HERO,3,1);assert(!moved && refused==1);check_remove=0;
    works=false;
    move(SWORD,HERO,CHEST,3,1);assert(parent[SWORD]==HERO && !moved);
    move(SWORD,HERO,0,-1,2);assert(parent[SWORD]==HERO && !moved);
    move(GOLD,CHEST,HERO,3,0x21);assert(!moved);
    /* Equipping and unequipping with the gamepad. */
    inven_ui_mode=INVEN_UI_MODE_INVENTORY;parent[SWORD]=HERO;place[SWORD]=0;
    assert(modern_inventory_gamepad_equip(SWORD) && !moved && refused==1);works=true;
    assert(modern_inventory_gamepad_equip(SWORD) && moved==1 && place[SWORD]==ITEM_INV_LOC_WEAPON);
    assert(modern_inventory_gamepad_equip(SWORD) && moved==2 && !place[SWORD] && refused==1);
    puts("PASS: transfers, equipping and drops clear an earlier refusal only when the item moved");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-refusal-cleared-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
