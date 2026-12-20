"""Compile the native-facing census and occupancy policy with authored data."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
path_source = (ROOT / "source/src/game/path.c").read_text(encoding="utf-8")
start = path_source.index("    if ((path_create_info->flags & (PATH_FLAG_0x0040 | PATH_FLAG_0x0001)) == 0) {")
stop = path_source.index("    int v2 = 0;", start)
endpoint = path_source[start:stop]

HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define LOCATION_GET_X(l) ((l) & 0xFFFFFFFF)
#define LOCATION_GET_Y(l) (((l) >> 32) & 0xFFFFFFFF)
#define LOCATION_MAKE(x, y) ((x) | ((y) << 32))
#define SECTOR_MAKE(x, y) ((x) | ((y) << 26))
#define SECTOR_X(id) ((id) & 0x3FFFFFF)
#define SECTOR_Y(id) (((id) >> 26) & 0x3FFFFFF)
enum {
    OBJ_TYPE_PORTAL, OBJ_TYPE_PC, OBJ_TYPE_NPC, OBJ_TYPE_SCENERY, OBJ_TYPE_CONTAINER,
    OBJ_F_TYPE, OBJ_F_FLAGS, OBJ_F_LOCATION, OBJ_F_OFFSET_X, OBJ_F_OFFSET_Y,
    OBJ_TM_CRITTER = 1, OBJ_TM_SCENERY = 2, OBJ_TM_CONTAINER = 4,
    PATH_FLAG_0x0040 = 0x40, PATH_FLAG_0x0001 = 1, PATH_FLAG_0x0008 = 8,
    OF_DESTROYED = 1, OF_OFF = 2, OF_EXTINCT = 4, OF_NO_BLOCK = 8,
};
typedef struct ObjectNode { int64_t obj; struct ObjectNode* next; } ObjectNode;
typedef struct { struct { ObjectNode* heads[4096]; } objects; } Sector;
typedef struct { int num_sectors; int64_t sectors[9]; ObjectNode* head; } ObjectList;
typedef struct { int flags; int64_t to; } PathCreateInfo;
typedef struct { int type; unsigned flags; int64_t at; bool dead, scripted; } Actor;
static Actor actors[160];
static Sector hero_sector, reference_sector;
static bool sector_absent, terrain_blocked, time_available = true;
static unsigned sector_reads, tile_reads, attachment_reads, unrelated_reads, list_reads, list_releases;
static unsigned visibility_mask = OF_DESTROYED | OF_OFF;
static bool list_lock_fails, list_returns_wrong_sector;
static int hero_offset_x, hero_offset_y;
static int follower_total = 1;
static int64_t sector_limit_x = 2000, sector_limit_y = 2000;
static void sector_limits_get(int64_t* x, int64_t* y)
{
    *x = sector_limit_x;
    *y = sector_limit_y;
}


static int64_t sector_id_from_loc(int64_t at)
{
    return SECTOR_MAKE(LOCATION_GET_X(at) >> 6, LOCATION_GET_Y(at) >> 6);
}
static int tile_id_from_loc(int64_t at)
{
    return (int)((LOCATION_GET_X(at) & 63) | ((LOCATION_GET_Y(at) & 63) << 6));
}
static const Sector* sector_bench_resident(int64_t id)
{
    ++sector_reads;
    if (sector_absent) return NULL;
    if (id == 0) return &hero_sector;
    if (id == SECTOR_MAKE(INT64_C(90228) >> 6, INT64_C(84144) >> 6)) return &reference_sector;
    ++unrelated_reads;
    return NULL;
}
static bool obj_handle_is_valid(int64_t object) { return object > 0 && object < 160; }
static bool obj_type_is_critter(int type) { return type == OBJ_TYPE_PC || type == OBJ_TYPE_NPC; }
static int obj_field_int32_get(int64_t object, int field)
{
    assert(obj_handle_is_valid(object));
    if (field == OBJ_F_TYPE) return actors[object].type;
    if (field == OBJ_F_OFFSET_X || field == OBJ_F_OFFSET_Y) {
        assert(object == 1);
        return field == OBJ_F_OFFSET_X ? hero_offset_x : hero_offset_y;
    }
    assert(field == OBJ_F_FLAGS);
    return (int)actors[object].flags;
}
static int64_t obj_field_int64_get(int64_t object, int field)
{
    assert(obj_handle_is_valid(object) && field == OBJ_F_LOCATION);
    return actors[object].at;
}
static bool critter_is_dead(int64_t object) { return actors[object].dead; }
static int modern_followers_get(int64_t* out, int capacity)
{
    assert(capacity == 129);
    out[0] = 3;
    return follower_total;
}
static bool tile_is_blocking(int64_t tile, bool loose)
{
    assert(!loose && LOCATION_GET_X(tile) >= 0);
    ++tile_reads;
    return terrain_blocked;
}
static void object_list_location(int64_t tile, unsigned flags, ObjectList* list)
{
    assert(flags == (OBJ_TM_CRITTER | OBJ_TM_SCENERY | OBJ_TM_CONTAINER));
    static ObjectNode copy[160];
    unsigned count = 0;
    ++list_reads;
    list->head = NULL;
    list->num_sectors = 0;
    if (list_lock_fails) return;
    const int64_t id = sector_id_from_loc(tile);
    list->num_sectors = 1;
    list->sectors[0] = id + list_returns_wrong_sector;
    if (list_returns_wrong_sector) return;
    ObjectNode** tail = &list->head;
    const Sector* sector = sector_bench_resident(id);
    assert(sector);
    for (const ObjectNode* p = sector->objects.heads[tile_id_from_loc(tile)]; p; p = p->next) {
        const Actor actor = actors[p->obj];
        if ((actor.flags & visibility_mask)
            || !(obj_type_is_critter(actor.type) || actor.type == OBJ_TYPE_SCENERY || actor.type == OBJ_TYPE_CONTAINER))
            continue;
        assert(count < 160);
        copy[count] = (ObjectNode){.obj = p->obj};
        *tail = &copy[count++];
        tail = &(*tail)->next;
    }
}
static void object_list_destroy(ObjectList* list)
{
    ++list_releases;
    list->head = NULL;
}
static bool stock_endpoint(PathCreateInfo* path_create_info)
{
    bool v1 = false;
""" + endpoint + r"""
    return true;
}

#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_window.inc"
#include "bench_scenario_route_gate.inc"
#include "bench_scenario_route_guard.inc"

typedef struct { int64_t actor; uint64_t deadline; } RouteSurveyNative;
static bool route_survey_native_resident(int64_t x, int64_t y, void* context)
{
    (void)context;
    return sector_bench_resident(SECTOR_MAKE(x, y)) != NULL;
}
static bool route_survey_native_in_time(const RouteSurveyNative* native)
{
    (void)native;
    return time_available;
}
static bool route_survey_native_attachment(unsigned index, bool* attached, void* context)
{
    const int64_t object = *(const int64_t*)context;
    ++attachment_reads;
    *attached = actors[object].scripted && index == ROUTE_SURVEY_ATTACHMENTS - 1;
    return true;
}
#include "bench_scenario_route_census.inc"

static RouteSurveyNativeCheck compare_endpoint(RouteSurveyNative* native, RouteSurveyWindow window,
    RouteSurveyTile target, int inherent_flags)
{
    PathCreateInfo input = {.flags = inherent_flags,
        .to = LOCATION_MAKE((int64_t)target.x, (int64_t)target.y)};
    bool stock = stock_endpoint(&input);
    const RouteSurveyNativeCheck ours = route_survey_native_occupancy(native, window, target);
    assert(ours != SURVEY_NATIVE_CHECK_INVALID && (ours == SURVEY_NATIVE_CHECK_SAFE) == stock);
    assert(list_reads == list_releases);
    return ours;
}

static void place(Sector* sector, ObjectNode* node, int type, int64_t x, int64_t y, bool dead, bool scripted)
{
    int64_t at = LOCATION_MAKE(x, y);
    actors[node->obj] = (Actor){.type = type, .at = at, .dead = dead, .scripted = scripted};
    int tile = tile_id_from_loc(at);
    node->next = sector->objects.heads[tile];
    sector->objects.heads[tile] = node;
}
int main(void)
{
    RouteSurveyNative native = {.actor = 1};
    const int64_t ref = SECTOR_MAKE(INT64_C(90228) >> 6, INT64_C(84144) >> 6);
    RouteSurveySnapshot snapshot = {.count = 3, .ids = {0, ref, 4}};
    RouteSurveyNativeCensus result;
    RouteSurveyTile hero = {30, 30};
    ObjectNode nodes[] = {{.obj = 1}, {.obj = 2}, {.obj = 3}, {.obj = 4}, {.obj = 5}, {.obj = 6}, {.obj = 7}, {.obj = 8}};
    place(&hero_sector, &nodes[0], OBJ_TYPE_PC, 30, 30, false, true);
    place(&hero_sector, &nodes[1], OBJ_TYPE_NPC, 31, 31, false, true);
    place(&hero_sector, &nodes[2], OBJ_TYPE_NPC, 29, 29, false, true);
    place(&hero_sector, &nodes[3], OBJ_TYPE_NPC, 30, 31, true, true);
    place(&hero_sector, &nodes[4], OBJ_TYPE_SCENERY, 31, 30, false, false);
    place(&hero_sector, &nodes[5], OBJ_TYPE_NPC, 63, 63, false, true);
    place(&reference_sector, &nodes[6], OBJ_TYPE_NPC, 90228, 84144, false, true);
    place(&hero_sector, &nodes[7], OBJ_TYPE_NPC, 32, 30, false, true);
    actors[8].flags = OF_OFF;
    assert(route_survey_native_census(&native, hero, &snapshot, &result) == SURVEY_NATIVE_CHECK_SAFE);
    assert(result.census.observed == 6 && result.census.clearance_count == 3);
    assert(attachment_reads == 108 && unrelated_reads == 0); /* 3 exact full script-array scans. */
    follower_total = 129;
    assert(route_survey_native_census(&native, hero, &snapshot, &result) == SURVEY_NATIVE_CHECK_INVALID);
    follower_total = 1;
    sector_absent = true;
    assert(route_survey_native_census(&native, hero, &snapshot, &result) == SURVEY_NATIVE_CHECK_INVALID);
    sector_absent = false;

    RouteSurveyWindow window = {.search = {27, 27, 35, 35}, .clearance = {17, 17, 45, 45}};
    /* All three native calls return an empty head. Only one provides proof. */
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){33, 33}) == SURVEY_NATIVE_CHECK_SAFE);
    list_lock_fails = true;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){33, 33}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(list_reads == list_releases);
    list_lock_fails = false;
    list_returns_wrong_sector = true;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){33, 33}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(list_reads == list_releases);
    list_returns_wrong_sector = false;
    assert(compare_endpoint(&native, window, (RouteSurveyTile){31, 31}, 0) == SURVEY_NATIVE_CHECK_EXCLUDED);
    actors[2].flags = OF_NO_BLOCK;
    assert(compare_endpoint(&native, window, (RouteSurveyTile){31, 31}, 0x0002 | 0x0004 | 0x0010 | 0x0400) == SURVEY_NATIVE_CHECK_SAFE);
    actors[5].flags = OF_OFF;
    assert(compare_endpoint(&native, window, (RouteSurveyTile){31, 30}, 0x0002 | 0x0004 | 0x0010 | 0x0400) == SURVEY_NATIVE_CHECK_SAFE);
    visibility_mask = 0; /* Stock debug visibility may change the live mask. */
    assert(compare_endpoint(&native, window, (RouteSurveyTile){31, 30}, 0) == SURVEY_NATIVE_CHECK_EXCLUDED);
    visibility_mask = OF_DESTROYED | OF_OFF;
    actors[5].flags = 0;
    assert(compare_endpoint(&native, window, (RouteSurveyTile){31, 30}, 0) == SURVEY_NATIVE_CHECK_EXCLUDED);
    assert(compare_endpoint(&native, window, (RouteSurveyTile){30, 31}, 0x0002 | 0x0004 | 0x0010 | 0x0400) == SURVEY_NATIVE_CHECK_SAFE);
    terrain_blocked = true;
    assert(compare_endpoint(&native, window, (RouteSurveyTile){30, 31}, 0) == SURVEY_NATIVE_CHECK_EXCLUDED);
    terrain_blocked = false;
    tile_reads = 0;
    const unsigned lists = list_reads, released = list_releases;
    sector_limit_x = 0; /* Target sector still exists in the authored cache. */
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){30, 31}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(tile_reads == 0 && list_reads == lists && list_releases == released);
    sector_limit_x = 2000;
    sector_limit_y = 0;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){30, 31}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(tile_reads == 0 && list_reads == lists && list_releases == released);
    sector_limit_y = 2000;
    hero_offset_x = 1;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){30, 31}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(tile_reads == 0 && list_reads == lists);
    hero_offset_x = 0;
    hero_offset_y = -1;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){30, 31}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(tile_reads == 0 && list_reads == lists);
    hero_offset_y = 0;
    window.clearance.right = 65;
    assert(route_survey_native_occupancy(&native, window, (RouteSurveyTile){30, 31}) == SURVEY_NATIVE_CHECK_INVALID);
    assert(tile_reads == 0); /* Clearance-only missing sector stops before native terrain. */

    ObjectNode extra[126];
    for (unsigned i = 0; i < 126; ++i) {
        extra[i] = (ObjectNode){.obj = i + 20};
        place(&hero_sector, &extra[i], OBJ_TYPE_NPC, 30, 30, true, false);
    }
    assert(route_survey_native_census(&native, hero, &snapshot, &result) == SURVEY_NATIVE_CHECK_INVALID);
    assert(result.census.overflow && result.census.observed == 128);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_census.c"
    exe = Path(work) / "route_census"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("resident-only census, real count cap and loaded occupancy checked with doubles")
