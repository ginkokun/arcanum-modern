"""Exercise campaign repairs with synthetic data, without distributing game files."""
import hashlib
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
game = root / 'source/src/game'
script = (game / 'script.c').read_text()
types = (game / 'script.h').read_text()
dialog = (game / 'dialog.c').read_text()
dialog_types = (game / 'dialog_internal.h').read_text()
campaign = game / 'campaign'


# Supply the engine services below, keeping the complete campaign logic.
def campaign_source(name):
    return re.sub(r'(?m)^#include "game/.*$', '', (campaign / name).read_text())


routes = campaign_source('campaign_dialogs.c')


def function(source, name):
    return re.search(rf'(?ms)^(?:static )?(?:void|bool|int|DialogFileEntry\*) {name}\([^;]*?\n\{{\n.*?^\}}', source)[0]


assert 'campaign_repair_script(script_id, script_cache_entries[cache_entry_id].file);' in script
assert 'campaign_prepare_dialog(stream, dialog->path,' in dialog
assert 'campaign_reply_available(a1, dialog, entry)' in dialog
assert 'campaign_dialog_actions(a1, &entry)' in dialog
assert 'campaign_repair_dialog(&dialog);' in dialog

# Substitute only the fingerprints in the test translation unit. Keep the
# production matching code, table indices, sizes and real SHA-256 implementation.
repair = campaign_source('campaign_scripts.c')
checks = []
for number, count, index, offset, old, new in (
    (1537, 14, 3, 56, 30, 6), (1539, 19, 3, 56, 35, 6),
    (1164, 3, 0, 56, 2685, 2688), (2922, 20, 14, 12, 2642, 2462),
    (2928, 19, 8, 56, 46, -2928),
):
    data = bytearray(count * 132)
    struct.pack_into('<i', data, index * 132 + offset, old)
    digest = re.search(rf'\{{ {number}, [^"]+"([0-9a-f]{{64}})"', repair)[1]
    repair = repair.replace(digest, hashlib.sha256(data).hexdigest())
    checks.append(f'check_script({number}, {count}, {index * 132 + offset}, {old}, {new});')

code = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdlib.h>
#include <stdio.h>
#include <strings.h>
#include <string.h>
#include "campaign_resources.h"
#include "campaign_repairs.h"
#define SDL_strcasecmp strcasecmp
#define STRDUP strdup
#define FREE free
#define TIG_MAX_PATH 260
typedef int ScriptFlags, DateTime, TigTextEncoding;
static const char* module = "Arcanum";
static const char* gamelib_current_module_name_get(void) { return module; }
typedef struct DialogState { int field_17EC, pc_obj, script_num; } DialogState;
typedef struct TigFile { int kind, size, pos; } TigFile;
enum { TIG_FILE_SOURCE_DATABASE=1, QUEST_STATE_UNKNOWN=0 };
#define tig_file_source(stream) (*(stream))
#define tig_file_filelength(stream) ((stream)->size)
#define tig_file_rewind(stream) ((stream)->pos=0)
static size_t tig_file_fread(char* buffer, size_t width, size_t count, TigFile* stream) {
    assert(width==1 && count==(size_t)stream->size);
    memset(buffer,0,count);
    stream->pos+=count;
    return count;
}
static int quest_state_get(int pc, int id) {
    assert(pc==42 && id==1098);
    return 4;
}
enum { GENDER_FEMALE, GENDER_MALE, STAT_BEAUTY, STAT_STRENGTH };
#define dialog_speaker_get(pc) (pc)
static int beauty, speaker_strength, flag4;
static int stat_level_get(int pc, int stat) {
    assert(pc==42 && (stat==STAT_BEAUTY || stat==STAT_STRENGTH));
    return stat==STAT_BEAUTY ? beauty : speaker_strength;
}
/* Black Root guard check: no objects are loaded in these routes. */
typedef unsigned long long Uint64;
static Uint64 SDL_GetTicks(void) { return 0; }
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line) { (void)path; (void)previous; (void)line; }
enum { OBJ_TYPE_NPC=16, OBJ_F_TYPE, OBJ_F_FLAGS, OBJ_F_SCRIPTS_IDX, OF_DESTROYED=1 };
typedef struct { unsigned flags, counters; int num; } Script;
static bool obj_inst_first(long long* obj, int* iter) { (void)obj; (void)iter; return false; }
static bool obj_inst_next(long long* obj, int* iter) { (void)obj; (void)iter; return false; }
static int obj_field_int32_get(long long obj, int field) { (void)obj; (void)field; return 0; }
enum { SAP_CRITICAL_MISS=35 };
static void obj_arrayfield_script_get(long long obj, int field, int index, Script* script) { (void)obj; (void)field; (void)index; script->num = 0; }
static bool critter_is_dead(long long obj) { (void)obj; return true; }
static int script_global_var_get(int index) { (void)index; return 0; }
static bool dialog_conditions_met(DialogState* state, char* conditions) {
    assert(state->pc_obj==42);
    if (!strcmp(conditions,"lf4 1")) return flag4;
    if (!strcmp(conditions,"lf4 0")) return !flag4;
    return !strcmp(conditions,"re 60, ch 10") || !strcmp(conditions,"re 60, ch 10, lf8 0");
}
''' + types[types.index('typedef struct ScriptAction'):types.index('typedef struct ScriptHeader')] + repair + '\n' + (
    dialog_types[dialog_types.index('typedef struct DialogFileEntry'):dialog_types.index('int dialog_entry_compare')]
) + function(dialog, 'dialog_entry_compare') + '\n' + routes + r'''

static void check_script(int id, int count, size_t offset, int old, int replacement)
{
    ScriptCondition entries[20] = {0}, expected[20] = {0};
    ScriptFile file = { .num_entries=count, .entries=entries };
    memcpy((char*)entries + offset, &old, sizeof(old));
    memcpy(expected, entries, sizeof(entries));
    module = "Vormantown";
    campaign_repair_script(id, &file);
    assert(!memcmp(entries, expected, sizeof(entries)));
    module = "Arcanum";
    entries[0].type = 1;
    campaign_repair_script(id, &file);
    entries[0].type = 0;
    assert(!memcmp(entries, expected, sizeof(entries)));
    campaign_repair_script(id, &file);
    campaign_repair_script(id, &file);
    memcpy((char*)expected + offset, &replacement, sizeof(replacement));
    assert(!memcmp(entries, expected, sizeof(entries)));
}

static DialogFileEntry reply(int num, int iq, char* condition, int target, char* action)
{
    return (DialogFileEntry){ .num=num, .iq=iq, .data.gender=-1,
        .conditions=condition, .response_val=target, .actions=action };
}

static void check_thorvald(void)
{
    char* effects="gf1035 1, gf2526 1, ru2027, gf2701 1";
    DialogFileEntry rows[] = {
        reply(123,5,"gf1040 1,gf1035 0",142,NULL),
        { .num=152, .actions=effects },
        reply(320,5,"gf1035 0,gf1040 1",325,NULL),
        { .num=325, .actions=effects },
        { .num=526 },
        reply(533,5,strdup("gf1040 0,gf1040 1"),152,NULL),
    };
    DialogFile dlg = { .path="dlg\\01066ThorvaldDialogue.dlg", .entries=rows, .entries_length=6 };
    rows[1].actions = "custom";
    campaign_repair_dialog(&dlg);
    assert(!strcmp(rows[5].conditions,"gf1040 0,gf1040 1"));
    rows[1].actions = effects;
    campaign_repair_dialog(&dlg);
    campaign_repair_dialog(&dlg);
    assert(!strcmp(rows[5].conditions,"gf1035 0,gf1040 1"));
    assert(rows[5].conditions != rows[2].conditions && rows[5].response_val == 152);
    assert(!rows[5].actions && rows[1].actions == effects);
    free(rows[5].conditions);
}

static void check_spectacles(bool hotfix)
{
    DialogFileEntry rows[] = {
        { .num=235, .actions="in-2806" },
        reply(672,-4,NULL,675,hotfix ? "re -5" : "lf4 , re -5"),
        reply(674,-4,NULL,0,"in-2806, qu1042 2"),
        { .num=675 },
        reply(676,-4,hotfix ? "lf4 1" : "st -14",0,"co, fl 522"),
        reply(677,-4,hotfix ? "lf4 0" : "st 15",681,NULL),
        { .num=681 }, reply(682,-4,NULL,0,NULL),
    };
    DialogFile dlg = { .path="dlg\\01066ThorvaldDialogue.dlg", .entries=rows, .entries_length=8 };
    DialogState state = { .field_17EC=675, .pc_obj=42 };
    rows[7].actions="custom";
    campaign_repair_dialog(&dlg);
    assert(!rows[6].actions);
    rows[7].actions=NULL;
    rows[6].actions="custom";
    campaign_repair_dialog(&dlg);
    assert(!strcmp(rows[6].actions,"custom"));
    rows[6].actions=NULL;
    campaign_repair_dialog(&dlg);
    char* action=rows[6].actions;
    assert(action && action!=rows[0].actions && !strcmp(action,"in-2806"));
    campaign_repair_dialog(&dlg);
    assert(rows[6].actions==action && !rows[5].actions && !rows[7].actions);
    assert(!strcmp(rows[2].actions,"in-2806, qu1042 2"));
    assert(!strcmp(rows[4].actions,"co, fl 522"));
    for (speaker_strength=14; speaker_strength<=15; speaker_strength++) {
        for (flag4=0; flag4<=1; flag4++) {
            bool success=hotfix ? !flag4 : speaker_strength>=15;
            assert(campaign_reply_available(&state,&dlg,&rows[4])==!success);
            assert(campaign_reply_available(&state,&dlg,&rows[5])==success);
        }
    }
    free(action);
}

static void check_myrth(void)
{
    char* effects="mm17,mm 6,qu1018 4,ss 9";
    DialogFileEntry rows[] = {
        { .num=267 }, reply(270,5,"re 60, be 14, ch 10",279,NULL), { .num=279, .actions=effects },
    };
    DialogFile dlg = { .path="dlg\\01076MyrthDialogue.dlg", .entries=rows, .entries_length=3 };
    DialogState state = { .field_17EC=267, .pc_obj=42 };
    rows[1].data.gender=GENDER_FEMALE;
    beauty=13;
    assert(!campaign_reply_available(&state,&dlg,&rows[1]));
    beauty=14;
    assert(campaign_reply_available(&state,&dlg,&rows[1]));
    module="Vormantown";
    assert(!campaign_reply_available(&state,&dlg,&rows[1]));
    module="Arcanum";
    rows[1].data.gender=GENDER_MALE;
    assert(!campaign_reply_available(&state,&dlg,&rows[1]));
    rows[1].data.gender=GENDER_FEMALE;
    rows[2].actions="custom";
    assert(!campaign_reply_available(&state,&dlg,&rows[1]));
    rows[2].actions=effects;
    rows[1].conditions="re 60, ch 10, lf8 0";
    beauty=13; /* The hotfix delegates this test to the script. */
    assert(campaign_reply_available(&state,&dlg,&rows[1]));
}

static void check_qintarra(void)
{
    char* gate="lf1 1, pa -6613, gf2002 0";
    DialogFileEntry rows[] = {
        reply(16,5,gate,46,NULL), reply(17,-4,gate,46,NULL),
        { .num=45 }, reply(46,5,NULL,-7,NULL), reply(47,-4,NULL,-7,NULL),
    };
    DialogFile dlg = { .path="dlg\\01082Qintarra_guards.dlg", .entries=rows, .entries_length=5 };
    rows[3].iq = 0; /* NPC line 46 in the original game */
    campaign_repair_dialog(&dlg);
    assert(rows[0].response_val==46 && rows[1].response_val==46);
    rows[3].iq = 5;
    rows[4].response_val = -8;
    campaign_repair_dialog(&dlg);
    assert(rows[0].response_val==46 && rows[1].response_val==46);
    rows[4].response_val = -7;
    campaign_repair_dialog(&dlg);
    assert(rows[0].response_val==45 && rows[1].response_val==45);
    assert(rows[0].conditions==gate && rows[1].conditions==gate);
    assert(rows[3].response_val==-7 && rows[4].response_val==-7);
}

static void check_theo(void)
{
    DialogFileEntry rows[] = {
        reply(65,5,"tr3 -1",72,"et3 177"), reply(66,-4,"tr3 -1",73,"et3 177"),
        { .num=72 }, reply(73,1,NULL,72,NULL), reply(76,-4,"tr3 -1",72,"et3 177"),
        { .num=177 }, { .num=177 },
    };
    DialogFile dlg = { .path="dlg\\01718Theo_Brightstart.dlg", .entries=rows, .entries_length=7 };
    campaign_repair_dialog(&dlg); /* duplicate target */
    assert(rows[1].response_val==73);
    dlg.entries_length=6;
    campaign_repair_dialog(&dlg);
    campaign_repair_dialog(&dlg); /* already corrected by UAP */
    assert(rows[1].response_val==72 && !strcmp(rows[1].actions,"et3 177"));
}

int main(void)
{
    SCRIPT_CHECKS
    check_thorvald();
    check_spectacles(false);
    check_spectacles(true);
    check_myrth();
    check_qintarra();
    check_theo();
    DialogState speaker = { .pc_obj=42, .script_num=1565 };
    DialogFileEntry reward = { .num=50, .actions="$$7000, qu1098 4" };
    assert(!strcmp(campaign_dialog_actions(&speaker,&reward),"qu1098 4"));
    speaker.script_num=1066;
    assert(campaign_dialog_actions(&speaker,&reward)==reward.actions);

    /* A short buffer or an unrecognized archive must leave the stream readable. */
    TigFile stream = { .kind=TIG_FILE_SOURCE_DATABASE, .size=4588 };
    char buffer[5120] = { 'x' };
    const char* path = "dlg\\02900prison_warden.dlg";
    assert(!campaign_prepare_dialog(&stream,path,buffer,4588));
    assert(stream.pos==0 && buffer[0]=='x');
    assert(!campaign_prepare_dialog(&stream,path,buffer,sizeof(buffer)));
    assert(stream.pos==0 && buffer[0]==0);

    DialogFileEntry rows[21] = {0};
    DialogFile dlg = { .path="dlg\\02025Panarii_Acolyte.dlg", .entries=rows, .entries_length=21 };
    for (int i=0; i<21; ++i) rows[i].num=i+1;
    rows[1] = reply(2,5,"me 0",8,NULL);
    rows[3] = reply(4,-4,"me 0",-8,NULL);
    rows[10] = reply(11,-4,NULL,14,NULL);
    rows[3].actions = "custom";
    campaign_repair_dialog(&dlg);
    assert(rows[3].response_val == -8);
    rows[3].actions = NULL;
    module = "Vormantown";
    campaign_repair_dialog(&dlg);
    assert(rows[3].response_val == -8);
    module = "Arcanum";
    campaign_repair_dialog(&dlg);
    assert(rows[3].response_val == 8 && rows[10].response_val == 14);

    char data[1024] = "{1}{start}{}{}{}{}{}\r\n"
        "{36}{a}{}{5}{gf2679 1}{52}{}\r\n{37}{b}{}{5}{gf2680 1}{62}{}\r\n"
        "{38}{c}{}{-4}{gf2679 1}{52}{}\r\n{39}{d}{}{-4}{gf2680 1}{62}{}\r\n"
        "{58}{e}{}{5}{}-6}{$$-500, gf2678 1, fl 61}\r\n{59}{f}{}{-4}{}{-6}{$$-500, gf2678 1, fl 61}\r\n"
        "{68}{g}{}{5}{}{-2}{$$-500, gf2677 1, fl 71}\r\n{69}{h}{}{-4}{}{-2}{$$-500, gf2677 1, fl 71}\r\n"
        "{71}{end}{}{}{}{}{}\r\n";
    assert(!dialog_repair_warden(data, strlen(data)+1));
    assert(dialog_repair_warden(data, sizeof(data)));
    assert(!strcmp(data, "{1}{start}{}{}{}{}{}\r\n"
        "{36}{a}{}{5}{gf2678 0, gf2679 1}{52}{}\r\n{37}{b}{}{5}{gf2677 0, gf2680 1}{62}{}\r\n"
        "{38}{c}{}{-4}{gf2678 0, gf2679 1}{52}{}\r\n{39}{d}{}{-4}{gf2677 0, gf2680 1}{62}{}\r\n"
        "{58}{e}{}{5}{}{-2}{$$-500, gf2678 1}\r\n{59}{f}{}{-4}{}{-2}{$$-500, gf2678 1}\r\n"
        "{68}{g}{}{5}{}{-7}{$$-500, gf2677 1}\r\n{69}{h}{}{-4}{}{-7}{$$-500, gf2677 1}\r\n"
        "{71}{end}{}{}{}{}{}\r\n"));
    puts("PASS: campaign scripts, Caladon, prison warden, Thorvald, Myrth, Qintarra and Theo");
}
'''.replace('SCRIPT_CHECKS', '\n    '.join(checks))

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / 'routes.c'
    binary = Path(tmp) / 'routes'
    source.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-I', campaign, source, campaign / 'campaign_resources.c', campaign / 'campaign_repairs.c',
                    root / 'shared/world_updates_codec.c', '-o', binary], check=True)
    subprocess.run([binary], check=True)
