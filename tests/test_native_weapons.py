#!/usr/bin/env python3
"""Exercise the native campaign rules against both verified weapon layouts."""
from pathlib import Path
import os, shlex, subprocess, tempfile

root = Path(__file__).resolve().parents[1] / 'source/src'
source = (root / 'game/modern_weapons.c').read_text()
skills = (root / 'game/skill.c').read_text()
def skill_function(name):
    start = skills.index('int '+name+'(')
    return skills[start:skills.index('\n}',start)+2]

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <strings.h>
#include <string.h>
#include "game/descriptions.h"
#include "game/modern_weapons.h"
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_strcasecmp strcasecmp
enum {OBJ_F_TYPE,OBJ_F_DESCRIPTION,OBJ_F_WEAPON_FLAGS,OBJ_F_WEAPON_SPEED_FACTOR,
 OBJ_F_WEAPON_AMMO_CONSUMPTION,OBJ_F_WEAPON_RANGE,OBJ_F_WEAPON_DAMAGE_LOWER_IDX,
 OBJ_F_WEAPON_DAMAGE_UPPER_IDX,OBJ_F_PROTOTYPE_HANDLE,OBJ_F_ITEM_DESCRIPTION_EFFECTS,OBJ_TYPE_WEAPON,OID_TYPE_A,
 SKILL_FIREARMS,TECH_SKILL_FIREARMS,OWF_DEFAULT_THROWS=512};
typedef struct {int type;struct {int a;}d;} ObjectID;
static ObjectID oid={.type=OID_TYPE_A};
enum {OBJ_TYPE_NPC=100,OBJ_TYPE_PC,STAT_PERCEPTION,ITEM_INV_LOC_WEAPON};
static int field[16],skill,classification=SKILL_FIREARMS;
static int npc_desc,pe=20,weapon_modifier,equipped=1,leader;
static const char *actor_guid,*weapon_guid,*lookup;
static bool objid_id_from_str(ObjectID* id,const char* s){*id=oid;lookup=s;return true;}
static int64_t obj_pool_perm_lookup(ObjectID id){
    (void)id;
    return actor_guid && !strcmp(lookup,actor_guid)?4:weapon_guid && !strcmp(lookup,weapon_guid)?1:0;
}
static int64_t item_wield_get(int64_t actor,int slot){assert(actor==4&&slot==ITEM_INV_LOC_WEAPON);return equipped;}
static int64_t critter_pc_leader_get(int64_t actor){assert(actor==4);return leader;}
#define obj_type_is_critter(t) ((t)==OBJ_TYPE_NPC || (t)==OBJ_TYPE_PC)
#define IS_TECH_SKILL_VALID(s) ((s)==TECH_SKILL_FIREARMS)
#define tech_skill_stat(ts) STAT_PERCEPTION
#define stat_level_get(obj,stat) pe
#define tech_skill_base(actor,ts) ((actor)==3?skill:0)
#define effect_adjust_tech_skill_level(obj,ts,level) ((level)+weapon_modifier)
#define BASIC_SKILL_COUNT 12
#define BASIC_SKILL_MELEE 2
#define IS_TECH_SKILL(s) ((s)>=BASIC_SKILL_COUNT)
#define GET_TECH_SKILL(s) ((s)-BASIC_SKILL_COUNT)
#define GET_BASIC_SKILL(s) (s)
#define critter_is_monstrous(actor) false
#define effect_adjust_basic_skill_level(actor,bs,level) (level)
static int tech_skill_level_for_weapon(int64_t obj,int ts,int64_t weapon);
static bool network;
static const char* module="Arcanum";
static const char* gamelib_current_module_name_get(void){return module;}
static bool tig_net_is_active(void){return network;}
static int obj_field_int32_get(int64_t w,int f){
    if(w==3||w==4)return f==OBJ_F_TYPE?(w==3?OBJ_TYPE_PC:OBJ_TYPE_NPC):npc_desc;
    assert(w==1||w==2);return field[f];
}
static int obj_arrayfield_int32_get(int64_t w,int f,int i){assert(!i);return obj_field_int32_get(w,f);}
static bool obj_is_proto(int64_t w){return w==2;}
static ObjectID obj_get_id(int64_t w){assert(w==2);return oid;}
static ObjectID sub_407100(int64_t w,int f){assert(w==1&&f==OBJ_F_PROTOTYPE_HANDLE);return oid;}
static int item_weapon_skill(int64_t w){assert(w);return classification;}
''' + source[source.index('typedef struct WeaponBase'):]
start = skills.index('static int max_skill_level_tbl[')
code += skills[start:skills.index('};',start)+2] + '\n'
start = skills.index('int max_skill_for_stat_level(int stat_level)\n{')
code += skills[start:skills.index('\n}',start)+2] + '\n'
code += 'static ' + skill_function('skill_rank') + '\n'
code += skill_function('tech_skill_level_for_weapon') + r'''
static void install(int id,WeaponBase b)
{
    oid.d.a=id+20;
    field[OBJ_F_DESCRIPTION]=id;
    field[OBJ_F_TYPE]=OBJ_TYPE_WEAPON;
    field[OBJ_F_WEAPON_FLAGS]=b.flags;
    field[OBJ_F_WEAPON_SPEED_FACTOR]=b.speed;
    field[OBJ_F_WEAPON_AMMO_CONSUMPTION]=b.ammo;
    field[OBJ_F_WEAPON_RANGE]=b.range;
    field[OBJ_F_WEAPON_DAMAGE_LOWER_IDX]=b.low;
    field[OBJ_F_WEAPON_DAMAGE_UPPER_IDX]=b.high;
}
int main(void)
{
    int found=0;
    for(size_t i=0;i<SDL_arraysize(rules);i++){
        const WeaponRule* r=&rules[i];
        if(!r->stock.speed)continue;
        found++;
        for(int variant=0;variant<2;variant++){
            WeaponBase b=variant?r->localized:r->stock;
            install(FIRST+i,b);
            for(int w=1;w<=2;w++){
                assert(modern_weapon_known(w));
                for(skill=0;skill<=20;skill++){
                    assert(modern_weapon_usable(3,w)==(skill>=r->minimum));
                    assert(modern_weapon_usable(4,w)==(r->minimum==0));
                }
                int lo=b.low,hi=b.high;
                modern_weapon_damage(w,&lo,&hi);
                assert(lo==(r->high?r->low:b.low)&&hi==(r->high?r->high:b.high));
                assert(modern_weapon_speed(w)==(r->speed?r->speed:b.speed));
                if(FIRST+i==BP_LOOKING_GLASS_RIFLE){
                    assert(modern_weapon_speed(w)==5 && lo==26 && hi==58);
                }
                assert(field[OBJ_F_WEAPON_DAMAGE_UPPER_IDX]==b.high);
                assert(field[OBJ_F_WEAPON_AMMO_CONSUMPTION]==b.ammo);
                assert(field[OBJ_F_WEAPON_SPEED_FACTOR]==b.speed);
            }
        }
    }
    assert(found==28);
    install(BP_HUNTING_RIFLE,(WeaponBase){2,24,6,2,25,13});
    int lo=2,hi=24;
    modern_weapon_damage(1,&lo,&hi);
    assert(lo==7&&hi==17&&modern_weapon_speed(1)==7&&modern_firearms_minimum(1)==12);
    skill=11;assert(!modern_weapon_usable(3,1));
    network=true;assert(modern_weapon_usable(3,1)&&modern_weapon_speed(1)==6);
    network=false;module="Vormantown";assert(!modern_weapon_known(1));
    module="arcanum";assert(modern_weapon_known(1));
    classification=0;assert(!modern_weapon_known(1));classification=SKILL_FIREARMS;
    oid.d.a++;assert(!modern_weapon_known(1));oid.d.a--;
    field[OBJ_F_ITEM_DESCRIPTION_EFFECTS]=30001;assert(!modern_weapon_known(1));
    field[OBJ_F_ITEM_DESCRIPTION_EFFECTS]=0;
    field[OBJ_F_WEAPON_DAMAGE_UPPER_IDX]++;assert(!modern_weapon_known(1));
    lo=2;hi=25;modern_weapon_damage(1,&lo,&hi);assert(lo==2&&hi==25);
    field[OBJ_F_DESCRIPTION]=30014;assert(!modern_weapon_known(1));
    assert(modern_weapon_usable(3,0));
    assert(SDL_arraysize(shooters)==6);
    for(size_t i=0;i<SDL_arraysize(shooters);i++){
        const NativeShooter* n=&shooters[i];
        const WeaponRule* r=&rules[n->weapon-FIRST];
        install(n->weapon,r->stock);
        npc_desc=n->description;pe=n->perception;
        actor_guid=n->actor_id;weapon_guid=n->weapon_id;
        assert(tech_skill_level_for_weapon(4,TECH_SKILL_FIREARMS,0)==r->minimum);
        assert(modern_weapon_usable(4,1));
        assert(modern_npc_intrinsic_ammo(4,1)==(n->weapon==BP_LOOKING_GLASS_RIFLE));
        leader=1;assert(!modern_npc_intrinsic_ammo(4,1));leader=0;
        equipped=0;
        assert(!tech_skill_level_for_weapon(4,TECH_SKILL_FIREARMS,0));
        assert(modern_weapon_usable(4,1));equipped=1;
        skill=0;assert(!modern_weapon_usable(3,1));
        pe--;assert(!modern_weapon_usable(4,1));pe++;
        weapon_modifier=-1;assert(!modern_weapon_usable(4,1));weapon_modifier=0;
        weapon_guid=NULL;assert(!modern_weapon_usable(4,1));
        weapon_guid=n->weapon_id;actor_guid=NULL;assert(!modern_weapon_usable(4,1));
    }
    install(BP_THROWING_DAGGER,(WeaponBase){1,4,10,0,15,536});
    assert(modern_equipped_throw(1)&&!modern_weapon_known(1));
    network=true;assert(!modern_equipped_throw(1));
    puts("PASS native weapon identity, campaign scope, stat overrides and skill boundaries");
}
'''
with tempfile.TemporaryDirectory() as d:
    exe = Path(d)/'native-weapons'
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-std=c17', '-Wall', '-Wextra',
                    '-Werror', '-I',root,'-x','c','-','-o',exe],input=code,text=True,check=True)
    subprocess.run([exe],check=True)
