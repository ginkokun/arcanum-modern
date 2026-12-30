#!/usr/bin/env python3
"""Record and list injuries from creatures with synthetic objects and text."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
logbook = (root / "source/src/game/logbook.c").read_text(encoding="utf-8")
ui = (root / "source/src/ui/logbook_ui.c").read_text(encoding="utf-8")
obj = (root / "source/src/game/obj.h").read_text(encoding="utf-8")


def function(source, name):
    start = re.search(rf"^(?:static )?(?:inline )?\w+ {name}\([^;\n]*\)\n\{{", source, re.M).start()
    return source[start:source.index("\n}", start) + 2]


header = (root / "source/src/game/logbook.h").read_text(encoding="utf-8")
enums = header[header.index("typedef enum LogbookKill"):header.index("void logbook_add_kill")]

# The injury loader is one block inside the function that fills every tab.
start = ui.index("        // Kill stats use default fonts.")
loader = ui[start:ui.index("        // For any injury type that is currently active", start)]

harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
#define SDL_itoa(value, text, base) snprintf(text, sizeof(text), "%d", value)
#define SDL_strlcpy(out, in, size) snprintf(out, size, "%s", in)
#define OBJ_HANDLE_NULL 0
#define SND_INTERFACE_BOOK_PAGE_TURN 0
enum { OBJ_TYPE_SCENERY, OBJ_TYPE_PC, OBJ_TYPE_NPC, OBJ_TYPE_TRAP };
enum { OBJ_F_TYPE, OBJ_F_PC_LOGBOOK_EGO_IDX };
enum { PLAYER = 1, OTHER_PLAYER, CREATURE, TRAP, SCENERY };

typedef struct { int num; const char* str; } MesFileEntry;
typedef struct { unsigned days, milliseconds; } DateTime;

""" + enums + r"""
static uint32_t ego[8192];

static int obj_field_int32_get(int64_t obj, int field)
{
    static const int types[] = {
        0, OBJ_TYPE_PC, OBJ_TYPE_PC, OBJ_TYPE_NPC, OBJ_TYPE_TRAP, OBJ_TYPE_SCENERY,
    };
    assert(field == OBJ_F_TYPE && obj >= PLAYER && obj <= SCENERY);
    return types[obj];
}

static uint32_t obj_arrayfield_uint32_get(int64_t obj, int field, int index)
{
    assert(obj == PLAYER && field == OBJ_F_PC_LOGBOOK_EGO_IDX);
    assert(index >= 0 && index < (int)SDL_arraysize(ego));
    return ego[index];
}

static void obj_arrayfield_uint32_set(int64_t obj, int field, int index, uint32_t value)
{
    assert(obj == PLAYER && field == OBJ_F_PC_LOGBOOK_EGO_IDX);
    assert(index >= 0 && index < (int)SDL_arraysize(ego));
    ego[index] = value;
}

static int critter_description_get(int64_t critter, int64_t viewer)
{
    assert(critter == CREATURE && viewer == PLAYER);
    return 28001;
}

// Tab state.
static int logbook_ui_entry_ids[3000];
static DateTime logbook_ui_entry_datetimes[3000];
static int logbook_ui_entry_fonts[3000];
static int logbook_ui_page_spread_starts[100];
static int logbook_ui_kill_stats[LBK_COUNT];
static int logbook_ui_entry_count, logbook_ui_last_visible_entry, logbook_ui_current_page = 1;
static int logbook_ui_font_default = 1, logbook_ui_font_struck = 2;
static int logbook_ui_mes_file;
static int64_t logbook_ui_obj = PLAYER;

static void mes_get_msg(int file, MesFileEntry* entry)
{
    (void)file;
    entry->str = entry->num == 36 ? "Leg crippled by" : "Blinded by";
}

static const char* description_get(int num)
{
    return num == 28001 ? "wolf" : NULL;
}

static void logbook_ui_refresh(void) {}
static void gsound_play_sfx(int id, int loops) { (void)id; (void)loops; }
""" + "\n".join((
    function(obj, "obj_type_is_critter"),
    "#define FIRST_INJURY_RECORD_IDX 64",
    function(logbook, "logbook_add_injury"),
    function(logbook, "logbook_find_first_injury"),
    function(logbook, "logbook_find_next_injury"),
    function(ui, "logbook_ui_turn_page_right"),
    function(ui, "logbook_ui_format_kill_or_injury"),
)) + r"""
static void load_injuries(void)
{
    int index, desc, injury;
""" + loader + r"""
}

static int recorded(void)
{
    int desc, injury, count = 0;
    int index = logbook_find_first_injury(PLAYER, &desc, &injury);
    while (index != 0) {
        count++;
        index = logbook_find_next_injury(PLAYER, index, &desc, &injury);
    }
    return count;
}

int main(void)
{
    char text[64];
    int desc, injury, index;

    // Nobody, a trap and scenery leave no record, and only players keep one.
    logbook_add_injury(PLAYER, OBJ_HANDLE_NULL, LBI_BLINDED);
    logbook_add_injury(PLAYER, TRAP, LBI_BLINDED);
    logbook_add_injury(PLAYER, SCENERY, LBI_BLINDED);
    logbook_add_injury(CREATURE, PLAYER, LBI_BLINDED);
    assert(recorded() == 0);

    // A creature leaves exactly one record with its name and the injury.
    logbook_add_injury(PLAYER, CREATURE, LBI_CRIPPLED_LEG);
    assert(recorded() == 1);
    index = logbook_find_first_injury(PLAYER, &desc, &injury);
    assert(desc == 28001 && injury == LBI_CRIPPLED_LEG);

    // Later injuries follow in order, including self-inflicted ones.
    logbook_add_injury(PLAYER, PLAYER, LBI_SCARRED);
    logbook_add_injury(PLAYER, OTHER_PLAYER, LBI_BLINDED);
    assert(recorded() == 3);
    index = logbook_find_next_injury(PLAYER, index, &desc, &injury);
    assert(desc == 30286 && injury == LBI_SCARRED);
    logbook_find_next_injury(PLAYER, index, &desc, &injury);
    assert(desc == 30287 && injury == LBI_BLINDED);

    // The page lists nine statistics lines, then the injuries.
    load_injuries();
    assert(logbook_ui_entry_count == 12);
    logbook_ui_format_kill_or_injury(text, sizeof(text), 9);
    assert(strcmp(text, "Leg crippled by wolf") == 0);

    // A creature without a description still shows the injury itself.
    logbook_ui_entry_ids[9] = 12345;
    memset(text, 'x', sizeof(text));
    logbook_ui_format_kill_or_injury(text, sizeof(text), 9);
    assert(strcmp(text, "Leg crippled by") == 0);

    // A very long history stops at the page capacity.
    for (index = 64; index < 64 + 2 * 3500; index += 2) {
        ego[index] = 28001;
        ego[index + 1] = LBI_SCARRED;
    }
    load_injuries();
    assert(logbook_ui_entry_count == 3000);

    // Page turns stop at the last recorded spread.
    for (index = 0; index < 200; index++) {
        logbook_ui_last_visible_entry = index;
        logbook_ui_turn_page_right();
    }
    assert(logbook_ui_current_page == 199);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp, "injury_log.c")
    binary = Path(tmp, "injury_log")
    source.write_text(harness, encoding="utf-8")
    subprocess.run([
        *shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror", "-g",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
        source, "-o", binary,
    ], check=True)
    subprocess.run([binary], check=True)

print("Injuries from creatures are recorded and listed")
