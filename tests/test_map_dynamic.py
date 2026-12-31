#!/usr/bin/env python3
"""Check dynamic map object reads, diagnostics and stream lifetime."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/src/game/map.c").read_text(encoding="utf-8")
reader = re.search(r"^bool map_load_dynamic\([^\n]+\)\n\{.*?^\}", source, re.M | re.S).group()
inventory = re.search(r"^static bool map_read_inventory_mob\([^\n]+\)\n\{.*?^\}", source, re.M | re.S).group()
game = (root / "source/src/game/gamelib.c").read_text(encoding="utf-8")
ping = re.search(r"^bool gamelib_ping\(void\)\n\{.*?^\}", game, re.M | re.S).group()

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define TIG_MAX_PATH 260
#define TigFile FILE
#define tig_file_fgetc fgetc
#define tig_file_ungetc ungetc
#define tig_file_feof feof
#define tig_debug_printf(...) ((void)0)

static FILE* input;
static const char* expected_path = "test\\mobile.mdy";
static bool present, io_error;
static int closes, objects;
static const char* failure;

static bool tig_file_exists(const char* path, void* unused)
{
    assert(!unused && !strcmp(path, "test\\mobile.mdy"));
    return present;
}
static FILE* tig_file_fopen(const char* path, const char* mode)
{
    assert(!strcmp(path, expected_path) && !strcmp(mode, "rb"));
    return input;
}
static int tig_file_ferror(FILE* stream) { return io_error || ferror(stream); }
static int tig_file_fclose(FILE* stream)
{
    assert(!closes && stream == input);
    closes++;
    return fclose(stream);
}
static void gamelib_save_log(const char* event, const char* detail)
{
    assert(!strcmp(event, "map_read_failure") && !failure);
    failure = detail;
}
static bool obj_read(FILE* stream, int64_t* obj)
{
    char record[2];
    if (fread(record, sizeof(record), 1, stream) != 1 || memcmp(record, "ok", 2)) return false;
    *obj = ++objects;
    return true;
}
#define OID_TYPE_GUID 2
#define OF_INVENTORY 1
#define OF_DYNAMIC 2
#define OF_DESTROYED 4
#define OF_EXTINCT 8
#define tig_file_ftell ftell
#define tig_file_fseek fseek
typedef struct { int type; struct { struct { uint8_t data[16]; } g; } d; } ObjectID;
typedef struct { ObjectID id; int type, object_flags; } CompanionSnapshot;
static bool map_editor;
static CompanionSnapshot mounted;
static int tig_file_filelength(FILE* f) { assert(f == input); return 2; }
static bool obj_type_is_item(int type) { return type == 7; }
static bool objid_is_equal(ObjectID a, ObjectID b)
{
    return a.type == b.type && !memcmp(a.d.g.data, b.d.g.data, 16);
}
static bool obj_companion_snapshot(FILE* f, CompanionSnapshot* out)
{
    *out = mounted;
    return fgetc(f) == 'o' && fgetc(f) == 'k';
}
''' + inventory + reader + r'''
static void check_inventory(ObjectID id, bool metadata, bool expected)
{
    CompanionSnapshot snapshot;
    int64_t obj = 0;
    input = tmpfile();
    assert(input && fputs("ok", input) >= 0);
    rewind(input);
    closes = objects = 0;
    assert(map_read_inventory_mob("test", id, &snapshot, metadata ? NULL : &obj) == expected);
    assert(closes == 1 && objects == (expected && !metadata) && obj == objects);
}
static void check(const char* data, int count, const char* error)
{
    closes = objects = 0;
    failure = NULL;
    input = tmpfile();
    assert(input && fputs(data, input) >= 0);
    rewind(input);
    assert(map_load_dynamic("test") == (error == NULL));
    assert(closes == 1 && objects == count);
    if (error) assert(failure && !strcmp(failure, error));
    else assert(!failure);
}
static bool valid, lose_map;
static int ticks;
static unsigned gamelib_ping_time;
static bool map_is_valid(void) { return valid; }
static void tig_timer_now(unsigned* t) { *t = 42; }
static void teleport_ping(unsigned t) { assert(t == 42); if (lose_map) valid = false; }
static void later_ping(unsigned t) { assert(t == 42); ticks++; }
static void modern_world_updates_tick(void) { ticks++; }
static void modern_house_tick(void) { ticks++; }
static void modern_progression_tick(void) { ticks++; }
#define MODULE_COUNT 2
static struct { void (*ping_func)(unsigned); } gamelib_modules[] = {
    {teleport_ping}, {later_ping}
};
''' + ping + r'''
int main(void)
{
    assert(map_load_dynamic("test") && !closes && !failure);
    present = true;
    assert(!map_load_dynamic("test") && !closes && !strcmp(failure, "mobile.mdy:open"));
    check("", 0, NULL);
    check("okok", 2, NULL);
    check("okxxok", 1, "mobile.mdy:record");
    check("oko", 1, "mobile.mdy:truncated");
    io_error = true;
    check("ok", 1, "mobile.mdy:io");
    assert(gamelib_ping() && ticks == 4); // Menu without an active map.
    valid = true;
    assert(gamelib_ping() && ticks == 8);
    lose_map = true;
    assert(!gamelib_ping() && ticks == 8); // Skip callbacks after a failed transfer.
    expected_path = "test\\G_03020100_0504_0706_0809_0A0B0C0D0E0F.mob";
    ObjectID id = {.type = OID_TYPE_GUID};
    for (int i = 0; i < 16; i++) id.d.g.data[i] = i;
    mounted = (CompanionSnapshot){id, 7, OF_INVENTORY};
    check_inventory(id, true, true);
    check_inventory(id, false, true);
    mounted.id.d.g.data[0]++;
    check_inventory(id, false, false);
    mounted.id = id;
    mounted.type = 16;
    check_inventory(id, false, false);
    mounted.type = 7;
    mounted.object_flags |= OF_DYNAMIC;
    check_inventory(id, false, false);
    puts("PASS: dynamic records, stream lifetime, failed map tick and mounted inventory identity");
}
'''

with tempfile.TemporaryDirectory(prefix="map-dynamic-") as directory:
    exe = Path(directory) / "check"
    unit = exe.with_suffix(".c")
    unit.write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall",
                    "-Wextra", "-Werror", str(unit), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
