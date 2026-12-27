"""Exercise the actual healing and slide lookup paths with synthetic game state."""
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = root / 'source/src'
campaign = src / 'game/campaign'


def function(path, name):
    source = (src / path).read_text()
    return re.search(rf'(?ms)^(?:bool|void) {name}\([^;]*?\n\{{\n.*?^\}}', source)[0]


# Use a zeroed two-instruction fixture instead of shipping the original SCR.
# Compile the complete campaign logic against the fixture's engine services.
endings = (campaign / 'campaign_endings.c').read_text()
endings = re.sub(r'(?m)^#include "game/.*$', '', endings)
endings = re.sub(r'[0-9a-f]{64}', hashlib.sha256(bytes(264)).hexdigest(), endings, count=1)
code = r'''
#include <assert.h>
#include <stdio.h>
#include <strings.h>
#include <string.h>
#include "campaign_repairs.h"
#include "campaign_resources.h"

enum { MAX_STRING=2000, SLIDE_UI_TYPE_END_GAME, SLIDE_UI_TYPE_CREDITS };
typedef struct { int num; const char* str; } MesFileEntry;
static int slide_ui_type, slide_ui_slide_mes_file;
static const char* mapping = "Credits2.bmp 10second.mp3";
static bool voice_installed = true;
#define SDL_strcasecmp strcasecmp
static bool mes_search(int file, MesFileEntry* entry) {
    assert(file == 0 && entry->num == 46);
    entry->str = mapping;
    return true;
}
static bool tig_file_exists(const char* path, void* info) {
    assert(!info);
    return !strcmp(path, "slide\\ShroudedDeath.bmp")
        || (voice_installed && !strcmp(path, "sound\\speech\\slide\\v42_m.mp3"));
}
''' + function('ui/slide_ui.c', 'slide_ui_get_assets') + r'''

static void check_slides(void) {
    char image[260], speech[260];
    int bridge = MODERN_SLIDE_SHROUDED_HILLS_UNRESOLVED;
    slide_ui_type = SLIDE_UI_TYPE_END_GAME;
    assert(slide_ui_get_assets(bridge, image, 260, speech, 260));
    assert(!strcmp(image, "slide\\ShroudedDeath.bmp"));
    assert(!strcmp(speech, "sound\\speech\\slide\\v42_m.mp3"));
    voice_installed = false;
    assert(!slide_ui_get_assets(bridge, image, 260, speech, 260));
    assert(slide_ui_get_assets(46, image, 260, speech, 260));
    assert(!strcmp(image, "slide\\Credits2.bmp"));
    slide_ui_type = SLIDE_UI_TYPE_CREDITS;
    assert(slide_ui_get_assets(46, image, 260, speech, 260));
    assert(!strcmp(speech, "sound\\speech\\slide\\10second.mp3"));
    slide_ui_type = SLIDE_UI_TYPE_END_GAME;
    mapping = "custom.bmp narration.mp3";
    assert(slide_ui_get_assets(bridge, image, 260, speech, 260));
    assert(!strcmp(image, "slide\\custom.bmp") && !strcmp(speech, "sound\\speech\\slide\\narration.mp3"));
}

typedef struct { int type; struct { struct { unsigned char data[16]; } g; } d; } ObjectID;
typedef struct { int num; } Script;
typedef struct ScriptFile { int flags, num_entries; unsigned char entries[2][132]; } ScriptFile;
static ObjectID target_id = {2, {{{0,168,119,196,142,227,241,68,169,150,198,107,249,226,179,242}}}};
static ScriptFile fixture = { .num_entries=2 };
static int attached=3054, locks;
static const char* module = "Arcanum";
enum { OID_TYPE_GUID=2, SAP_RESURRECT=18 };
#define gamelib_current_module_name_get() module
#define obj_get_id(obj) (assert((obj)==1),target_id)
#define obj_arrayfield_script_get(obj,key,event,s) (assert((event)==18),(s)->num=attached)
#define script_lock(id) (assert((id)==3054),++locks,&fixture)
#define script_unlock(id) (assert((id)==3054),--locks)

typedef int tig_art_id_t;
typedef struct { int target_obj, attacker_obj, dam_flags, dam[3]; } CombatContext;
enum { OBJ_HANDLE_NULL, OBJ_TYPE_NPC, OBJ_TYPE_PC, OBJ_F_TYPE, OBJ_F_CRITTER_FLAGS, OBJ_F_CURRENT_AID };
enum { DAMAGE_TYPE_NORMAL, DAMAGE_TYPE_FATIGUE, DAMAGE_TYPE_POISON };
enum { CDF_RESURRECT=1, CDF_REANIMATE=2, CDF_FULL=4, CDF_SCAR=8,
       CDF_BLIND=16, CDF_CRIPPLE_ARM=32, CDF_CRIPPLE_LEG=64 };
enum { OCF_UNRESSURECTABLE=1, OCF_UNREVIVIFIABLE=2, OCF_STUNNED=4, OCF_BLINDED=8,
       OCF_CRIPPLED_ARMS_ONE=16, OCF_CRIPPLED_ARMS_BOTH=32, OCF_CRIPPLED_LEGS_BOTH=64 };
static int damage, dead_flag, traits, attempts;
static bool allowed_by_script;
#define obj_type_is_critter(t) ((t)==OBJ_TYPE_NPC)
#define obj_field_int32_get(o,k) ((k)==OBJ_F_TYPE ? OBJ_TYPE_NPC : traits)
#define obj_field_int32_set(o,k,v) (traits=(v))
#define critter_is_dead(o) (assert((o)==1),damage>=10)
#define object_hp_damage_get(o) damage
#define object_hp_damage_set(o,d) (damage=(d))
#define script_global_flag_get(i) (assert((i)==2690),dead_flag)
#define script_global_flag_set(i,v) (assert((i)==2690),dead_flag=(v))
#define object_script_execute(a,b,c,event,line) (assert((event)==18),++attempts,dead_flag=1,allowed_by_script)
#define tig_art_id_anim_set(id,a) (id)
#define tig_art_id_frame_set(id,f) (id)
#define object_set_current_aid(o,id) ((void)(id))
#define critter_fatigue_damage_get(o) 10
#define critter_fatigue_current(o) 1
#define reaction_get(a,b) 70
#define critter_leader_get(o) 0
#define critter_follow(...) false
#define critter_pc_leader_get(o) 0
#define player_get_local_pc_obj() 1
#define stat_base_get(o,s) 0
''' + '\n'.join(f'#define {name}(...) ((void)0)' for name in (
    'effect_remove_one_caused_by magictech_error_unressurectable combat_remove_blood_splotch '
    'ai_stop_fleeing object_flags_unset critter_decay_timeevent_cancel critter_fatigue_damage_set '
    'sub_459740 reaction_adj critter_leader_set anim_goal_get_up stat_base_set sub_4AD6E0 '
    'ui_follower_update combat_recalc_reaction').split()) + '\n' + endings + '\n' + function('game/combat.c', 'combat_heal') + r'''

static void cast(int flags, int forbidden, bool allowed, int initial, int expected, int remaining) {
    damage=12; dead_flag=initial; traits=forbidden; attempts=0; allowed_by_script=allowed;
    CombatContext combat={.target_obj=1, .dam_flags=flags, .dam={2,0,0}};
    combat_heal(&combat);
    assert(dead_flag==expected && damage==remaining && locks==0);
    assert(attempts==!!(flags & CDF_RESURRECT));
}
int main(void) {
    check_slides();
    int full=CDF_RESURRECT | CDF_FULL;
    cast(full,0,true,1,0,0);
    cast(full,OCF_UNRESSURECTABLE,true,1,1,12);
    cast(full,OCF_UNRESSURECTABLE,true,0,0,12);
    cast(full,0,false,1,1,12);
    cast(CDF_RESURRECT,0,true,1,1,10);
    cast(CDF_FULL,0,true,1,1,12);
    cast(full|CDF_REANIMATE,0,true,1,1,0);
    target_id.d.g.data[0]++;
    cast(full,0,true,1,1,0);
    target_id.d.g.data[0]--;
    module="Vormantown";
    cast(full,0,true,1,1,0);
    module="Arcanum";
    attached=3055;
    cast(full,0,true,1,1,0);
    attached=3054;
    fixture.entries[1][131]++;
    cast(full,0,true,1,1,0);
    puts("PASS: Loghaire resurrection outcomes and unresolved Shrouded Hills ending");
}
'''

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / 'endings.c'
    binary = Path(tmp) / 'endings'
    source.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-I', campaign, source, campaign / 'campaign_resources.c',
                    root / 'shared/world_updates_codec.c', '-o', binary], check=True)
    subprocess.run([binary], check=True)
