#!/usr/bin/env python3
"""Check that a discovered or bought house that was never built gets built,
while installed houses keep their state."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
house = (root / 'source/src/game/modern_house.c').read_text(encoding='utf-8')
state = (root / 'source/src/game/modern_world_state.c').read_text(encoding='utf-8')


def function(text, signature):
    start = text.index(signature + '{')
    return text[start:text.index('\n}\n', start) + 3]


prepare = function(house, 'static bool prepare_update(const RwPackage* package,Sector* sector,void* context)')
assert 'owned(p)' not in prepare and 'discovered' not in prepare, 'ownership and discovery do not prove an installation'
assert prepare.index('rw_state_backup_repair()') < prepare.index('rw_state_reopen('), 'back up before reopening'

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "world_updates_format.h"
#define SECTOR_MAKE(x, y) ((x) | ((y) << 26))
#define OPS 6
typedef struct { int num; const char* str; } MesFileEntry;
typedef int mes_file_handle_t;
typedef struct { int64_t id; struct { uint32_t art_ids[4096]; } tiles; struct { uint32_t art_ids[256]; } roofs; } Sector;
typedef struct { int x, y; mes_file_handle_t objects; char scene[64]; } Property;

static Property property = { 1346, 1024, 1, "forest" };
static const char* object_entries[] = { "door 020002524d86c3cafb43a2b3d7b96336e895", "chest 02000503d5a201473241b578741dbc1899c0" };
static bool present[2];
static int outcomes[OPS];
static int backups, backup_failures, reopened, adopted, recorded;
static RwOperation ops[OPS];
static RwPackage package = { .operation_count = OPS, .operations = ops };

static bool on_main_map(void) { return true; }
static Property* update_property(const RwPackage* p) { return p == &package ? &property : NULL; }
static int64_t lookup(const char* id)
{
    for (int i = 0; i < 2; i++) if (present[i] && strstr(object_entries[i], id)) return i + 1;
    return 0;
}
static int cursor;
static bool mes_find_next(mes_file_handle_t file, MesFileEntry* entry)
{
    assert(file == 1);
    if (cursor >= 2) return false;
    entry->num = 100 + cursor;
    entry->str = object_entries[cursor++];
    return true;
}
static bool mes_find_first(mes_file_handle_t file, MesFileEntry* entry) { cursor = 0; return mes_find_next(file, entry); }
static int rw_state_outcome(const RwPackage* p, const RwOperation* op) { (void)p; return outcomes[op - ops]; }
static bool rw_state_record(const RwPackage* p, const RwOperation* op, unsigned outcome, const char* detail)
{
    (void)p; (void)detail; outcomes[op - ops] = (int)outcome; recorded++;
    if (strstr(detail, "Adopted")) adopted++;
    return true;
}
static bool rw_state_reopen(const RwPackage* p, const RwOperation* op, const char* detail)
{
    (void)p; (void)detail; assert(backups > 0); if (outcomes[op - ops] == RW_APPLIED) outcomes[op - ops] = RW_PENDING; reopened++;
    return true;
}
static bool rw_state_backup_repair(void) { if (backup_failures) { backup_failures--; return false; } backups++; return true; }
static bool rw_state_roof_put(const char* map, uint64_t sector, unsigned index, uint32_t value) { (void)map; (void)sector; (void)index; (void)value; return true; }
static void tig_debug_printf(const char* format, ...) { (void)format; }
@@TERRAIN@@
@@AUTHORED@@
@@PREPARE@@

static Sector sector;
static void reset(int outcome)
{
    memset(&sector, 0, sizeof(sector));
    sector.id = SECTOR_MAKE(1346LL, 1024LL);
    present[0] = present[1] = false;
    backups = backup_failures = reopened = adopted = recorded = 0;
    for (int i = 0; i < OPS; i++) {
        memset(&ops[i], 0, sizeof(ops[i]));
        ops[i].revision = 1;
        ops[i].sector = (uint64_t)sector.id;
        outcomes[i] = outcome;
    }
    ops[0].kind = RW_ADD; strcpy(ops[0].guid, "020002524d86c3cafb43a2b3d7b96336e895");
    ops[1].kind = RW_ADD; strcpy(ops[1].guid, "02000503d5a201473241b578741dbc1899c0");
    for (int i = 2; i < 5; i++) { ops[i].kind = RW_GROUND; ops[i].index = (uint32_t)i; ops[i].before[0] = 10; ops[i].after[0] = 20; sector.tiles.art_ids[i] = 10; }
    ops[5].kind = RW_HIDE;
}
static int count(int outcome) { int n = 0; for (int i = 0; i < OPS; i++) n += outcomes[i] == outcome; return n; }

int main(void)
{
    /* First visit after only talking to the agent: nothing recorded, build normally. */
    reset(RW_PENDING);
    assert(prepare_update(&package, &sector, NULL));
    assert(count(RW_PENDING) == OPS && adopted == 0 && reopened == 0 && backups == 0);

    /* Broken save: everything recorded as adopted, nothing built. Back up, then reopen
     * objects and terrain; hidden scenery stays done. */
    reset(RW_APPLIED);
    assert(prepare_update(&package, &sector, NULL));
    assert(backups == 1 && reopened == 5 && outcomes[5] == RW_APPLIED && count(RW_PENDING) == 5);

    /* Backup fails: the save is left unchanged, and updates keep running. */
    reset(RW_APPLIED);
    backup_failures = 1;
    assert(prepare_update(&package, &sector, NULL));
    assert(reopened == 0 && count(RW_APPLIED) == OPS);

    /* Installed house with a consumed item: nothing is reopened or recreated. */
    reset(RW_APPLIED);
    present[0] = true;
    assert(prepare_update(&package, &sector, NULL));
    assert(reopened == 0 && backups == 0 && count(RW_APPLIED) == OPS);

    /* No objects found, but the house terrain is there: treated as installed. */
    reset(RW_APPLIED);
    sector.tiles.art_ids[2] = sector.tiles.art_ids[3] = 20;
    assert(prepare_update(&package, &sector, NULL));
    assert(reopened == 0 && count(RW_APPLIED) == OPS);

    /* Pre-ledger house with objects: adopt it and never recreate missing objects. */
    reset(RW_PENDING);
    present[1] = true;
    assert(prepare_update(&package, &sector, NULL));
    assert(outcomes[0] == RW_APPLIED && outcomes[2] == RW_APPLIED && outcomes[1] == RW_PENDING && adopted == 4);

    /* A single terrain tile is not enough to call the house installed. */
    reset(RW_APPLIED);
    sector.tiles.art_ids[2] = 20;
    assert(prepare_update(&package, &sector, NULL));
    assert(reopened == 5);

    puts("PASS: unbuilt houses are repaired and installed houses keep their state");
    return 0;
}
'''
code = (code.replace('@@TERRAIN@@', function(house, 'static bool terrain_installed(const RwPackage* package,const Sector* sector)'))
        .replace('@@AUTHORED@@', function(house, 'static bool authored_present(Property* p,const RwPackage* package)'))
        .replace('@@PREPARE@@', prepare))

with tempfile.TemporaryDirectory(prefix='renaissance-house-repair-') as tmp:
    source = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    source.write_text(code, encoding='utf-8')
    cc = shlex.split(os.environ.get('CC', 'cc -fsanitize=address,undefined -fno-sanitize-recover=all'))
    subprocess.run(cc + ['-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I', str(root / 'shared'),
                         str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
