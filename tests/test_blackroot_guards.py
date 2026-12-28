#!/usr/bin/env python3
"""Black Root's "all the guards are dead" reply must survive the guard script bug.

Script 1018 adds one to global 1003 each time it runs, and the mayor's reply
(dialogue 1009, lines 10, 32, 479 and 499 -> 200) requires exactly 6. Five
native Tarant guards carry it in their dying slot; guard
g_066f5793_5858_4b8f_8224_93749c152914 carries it in its examine slot, so
hovering over or talking to that guard also counted. A save with every guard
dead held 125 and never offered the reply.

This checks that only that guard's script moves to the dying slot, that the
mayor's replies test the guards themselves (all carrying 1018 must be dead or
gone) whatever the counter holds, and the campaign-repairs.log records.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
campaign = root / 'source/src/game/campaign'
dialogs = (campaign / 'campaign_dialogs.c').read_text()
map_c = (root / 'source/src/game/map.c').read_text()


def fn(text, signature):
    start = text.index(signature + '\n{')
    return text[start:text.index('\n}\n', start) + 3]


log_fn = fn(dialogs, 'void campaign_repair_log(const char* line)')
guards_fn = fn(dialogs, 'static void campaign_blackroot_guards(int* dead, int* total)')
start = dialogs.index('    /* The mayor of Black Root accepts')
end = dialogs.index('    return dialog_conditions_met(state, entry->conditions);\n}', start)
mayor = dialogs[start:end]

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include "campaign_repairs.h"
typedef uint64_t Uint64;
#define SDL_strcasecmp strcasecmp
#define OBJ_TYPE_NPC 16
#define OBJ_F_TYPE 1
#define OBJ_F_FLAGS 2
#define OBJ_F_SCRIPTS_IDX 3
#define OF_DESTROYED 1u
typedef struct { unsigned flags, counters; } ScriptHeader;
typedef struct { ScriptHeader hdr; int num; } Script;
typedef struct { const char* path; } DialogFile;
typedef struct { int num; int response_val; char* conditions; } DialogFileEntry;
typedef struct { int pc_obj; } DialogState;

static Uint64 now_ms = 5000;
static Uint64 SDL_GetTicks(void) { return now_ms; }
static char last_line[256], last_path[64]; static int log_lines;
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line)
{
    (void)previous; snprintf(last_path, sizeof(last_path), "%s", path);
    snprintf(last_line, sizeof(last_line), "%s", line); log_lines++;
}

/* Objects: type, flags, hp, scripts per slot. */
typedef struct { int type; unsigned flags; int hp; int scripts[36]; } Obj;
static Obj objs[16]; static int obj_count;
static bool obj_inst_first(int64_t* obj, int* iter) { *iter = 0; if (!obj_count) return false; *obj = 0; return true; }
static bool obj_inst_next(int64_t* obj, int* iter) { if (++*iter >= obj_count) return false; *obj = *iter; return true; }
static int obj_field_int32_get(int64_t obj, int field) { return field == OBJ_F_TYPE ? objs[obj].type : (int)objs[obj].flags; }
#define SAP_CRITICAL_MISS 35
/* As in the engine: the number of stored scripts, not the highest slot. */
static int obj_arrayfield_length_get(int64_t obj, int field)
{ (void)field; int n = 0; for (int i = 0; i < 36; i++) n += objs[obj].scripts[i] != 0; return n; }
static void obj_arrayfield_script_get(int64_t obj, int field, int index, void* value)
{ (void)field; Script s = { { 0, 0 }, objs[obj].scripts[index] }; memcpy(value, &s, sizeof(s)); }
static bool critter_is_dead(int64_t obj) { return objs[obj].hp <= 0; }
static int counter, lf5;
static int script_global_var_get(int index) { return index == 1003 ? counter : 0; }
static const char* gamelib_current_module_name_get(void) { return "Arcanum"; }
/* Remaining conditions: only the mayor's local flag 5 matters here. */
static bool dialog_conditions_met(DialogState* state, char* conditions)
{ (void)state; return strstr(conditions, "lf5 0") == NULL || lf5 == 0; }

LOG
GUARDS
static int mayor(DialogFile* dialog, DialogFileEntry* entry)
{
    DialogState s = { 0 }, *state = &s;
MAYOR
    return -1; /* native evaluation */
}

static void guard(int index, int slot, int hp) { objs[index] = (Obj){ OBJ_TYPE_NPC, 0, hp, { 0 } }; objs[index].scripts[slot] = 1018; }

int main(void)
{
    /* Only the identified guard's examine-slot script moves, once. */
    const unsigned char id[16] = { 0x93,0x57,0x6F,0x06,0x58,0x58,0x8F,0x4B,0x82,0x24,0x93,0x74,0x9C,0x15,0x29,0x14 };
    unsigned char other[16]; memcpy(other, id, 16); other[15]++;
    assert(campaign_guard_death_script("Arcanum", 17098, id, 1018, 0));
    assert(!campaign_guard_death_script("Arcanum", 17098, id, 0, 1018));     /* already moved */
    assert(!campaign_guard_death_script("Arcanum", 17098, id, 1018, 1018));  /* dying slot taken */
    assert(!campaign_guard_death_script("Arcanum", 17098, id, 1017, 0));
    assert(!campaign_guard_death_script("Arcanum", 17252, id, 1018, 0));
    assert(!campaign_guard_death_script("Arcanum", 17098, other, 1018, 0));
    assert(!campaign_guard_death_script("Other", 17098, id, 1018, 0));
    assert(!campaign_guard_death_script(NULL, 17098, id, 1018, 0));
    assert(!campaign_guard_death_script("Arcanum", 17098, NULL, 1018, 0));

    /* Native, UAP and translated condition strings of the four replies. */
    char rest[64];
    assert(campaign_blackroot_guard_conditions("gv 1003 6", rest, sizeof(rest)) && !strcmp(rest, ""));
    assert(campaign_blackroot_guard_conditions("qb1000 3, gv 1003 6", rest, sizeof(rest)) && !strcmp(rest, "qb1000 3"));
    assert(campaign_blackroot_guard_conditions("lf5 0, qb1000 3, gv 1003 6", rest, sizeof(rest)) && !strcmp(rest, "lf5 0, qb1000 3"));
    assert(!campaign_blackroot_guard_conditions("gv 1003 7", rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions("gv 1003 6, qb1000 3", rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions("xgv 1003 6", rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions("qb1000 3,gv 1003 6", rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions("gv 10036", rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions(NULL, rest, sizeof(rest)));
    assert(!campaign_blackroot_guard_conditions("qb1000 3, gv 1003 6", rest, 8));

    /* Six scripted guards, one in the examine slot as in the native map. The
     * real array length counts stored scripts (1 here), so a loop bounded by it
     * would never reach the dying slot 12. */

    obj_count = 8;
    for (int i = 0; i < 5; i++) guard(i, 12, 0);
    guard(5, 0, 0);
    objs[6] = (Obj){ OBJ_TYPE_NPC, 0, 20, { 0 } };      /* unrelated villager */
    objs[7] = (Obj){ 5, 0, 0, { 0 } };                  /* item */
    objs[7].scripts[12] = 1018;
    DialogFile mayor_dlg = { "dlg\\01009mayor_blackroot.dlg" };
    char c10[] = "qb1000 3, gv 1003 6", c479[] = "lf5 0, qb1000 3, gv 1003 6", c32[] = "gv 1003 6";
    DialogFileEntry r10 = { 10, 200, c10 }, r479 = { 479, 200, c479 }, r32 = { 32, 200, c32 };

    /* The reported save: every guard dead, counter inflated to 125. */
    counter = 125;
    assert(mayor(&mayor_dlg, &r10) == 1 && mayor(&mayor_dlg, &r32) == 1 && mayor(&mayor_dlg, &r479) == 1);
    assert(!strcmp(last_path, "ArcanumModern/campaign-repairs.log"));
    assert(!strcmp(last_line, "ticks_ms=5000 event=blackroot_guards reply=479 counter=125 dead=6 total=6 available=1"));
    /* Remaining native conditions still apply. */
    lf5 = 1; assert(mayor(&mayor_dlg, &r479) == 0 && mayor(&mayor_dlg, &r10) == 1); lf5 = 0;
    /* A living guard closes the reply, whatever the counter says. */
    counter = 6; objs[5].hp = 4;
    assert(mayor(&mayor_dlg, &r10) == 0 && strstr(last_line, "dead=5 total=6 available=0"));
    /* A guard destroyed outright counts as gone. */
    objs[5].flags = OF_DESTROYED;
    assert(mayor(&mayor_dlg, &r10) == 1);
    /* Counter too low after an uncounted death: still offered. */
    counter = 5; assert(mayor(&mayor_dlg, &r10) == 1);
    /* No scripted guard loaded: never offered. */
    obj_count = 0; assert(mayor(&mayor_dlg, &r10) == 0); obj_count = 8;
    /* Other dialogues, targets and conditions keep native evaluation. */
    DialogFile other_dlg = { "dlg\\01010other.dlg" };
    DialogFileEntry r201 = { 10, 201, c10 };
    char c12[] = "qb1000 3, in 5601, lf5 0"; DialogFileEntry r12 = { 12, 140, c12 }, r12b = { 12, 200, c12 };
    assert(mayor(&other_dlg, &r10) == -1 && mayor(&mayor_dlg, &r201) == -1);
    assert(mayor(&mayor_dlg, &r12) == -1 && mayor(&mayor_dlg, &r12b) == -1);

    /* At most 20 records per second. */
    log_lines = 0; now_ms += 1000;
    for (int i = 0; i < 40; i++) campaign_repair_log("event=test");
    assert(log_lines == 20);
    puts("PASS: only the examine-slot guard script moves; mayor replies check the guards, not the counter");
    return 0;
}
'''.replace('LOG', log_fn).replace('GUARDS', guards_fn).replace('MAYOR', mayor)

# The map correction runs on every NPC at map postprocessing and moves the script.
post = fn(map_c, 'void map_load_postprocess(void)')
assert 'campaign_guard_death_script(gamelib_current_module_name_get(),' in post, 'map loading must apply the guard correction'
assert 'obj_arrayfield_script_set(obj, OBJ_F_SCRIPTS_IDX, SAP_DYING, &examine);' in post, 'the script must move to the dying slot'
assert 'obj_arrayfield_script_set(obj, OBJ_F_SCRIPTS_IDX, SAP_EXAMINE, &examine);' in post, 'the examine slot must be cleared'
assert re.search(r'event=guard_script_moved', post), 'the move must be logged'

with tempfile.TemporaryDirectory(prefix='renaissance-guards-') as tmp:
    source = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    source.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', campaign, source,
                    campaign / 'campaign_repairs.c', '-o', binary], check=True)
    print(subprocess.run([str(binary)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
