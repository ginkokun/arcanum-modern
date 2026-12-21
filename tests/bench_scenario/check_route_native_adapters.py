"""Compile the native-facing survey adapters against authored engine doubles."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]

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
enum { SAP_CRITICAL_MISS = 35, OBJ_F_TYPE = 1, OBJ_F_CURRENT_AID, OBJ_F_OFFSET_X, OBJ_F_OFFSET_Y,
       OBJ_F_LOCATION, OBJ_F_SCRIPTS_IDX, OBJ_TYPE_PORTAL = 5, TIG_ART_ID_INVALID = -1 };
typedef int tig_art_id_t;
typedef struct { int num; } Script;
typedef struct ObjectNode { int64_t obj; struct ObjectNode* next; } ObjectNode;
typedef struct { struct { ObjectNode* heads[4096]; } objects; } Sector;
typedef struct { int max; int64_t field_E8, field_F0; int8_t rotations[200]; } AnimPath;
typedef struct {
    const char* reason;
    int width, height, unclamped_steps;
    unsigned searches;
} BenchPathTrace;

static unsigned reads, attachments, previews, elapsed;
static bool open_door = true, unknown_door, missing_sector, bad_path, time_budget, shifted, wrong_max;
static const char* forced_reason;
static bool forced_failure, gridless;
static Sector owned_sector;
static bool script_active;

static const Sector* sector_bench_resident(int64_t id)
{
    return !missing_sector && id == 0 ? &owned_sector : NULL;
}
static bool sector_bench_snapshot(int64_t* ids, size_t capacity, size_t* count, uint64_t counters[3])
{
    assert(capacity == 16);
    ids[0] = 0;
    *count = 1;
    counters[0] = counters[1] = counters[2] = 0;
    return true;
}
static bool object_bench_survey_begin(void) { return !script_active && (script_active = true); }
static bool object_bench_survey_end(uint64_t* calls)
{
    if (!script_active) return false;
    script_active = false;
    *calls = 0;
    return true;
}
static uint64_t scenario_now(void) { return ++elapsed; }
static int64_t sector_id_from_loc(int64_t loc)
{
    return SECTOR_MAKE(LOCATION_GET_X(loc) >> 6, LOCATION_GET_Y(loc) >> 6);
}
static int tile_id_from_loc(int64_t loc)
{
    return (int)((LOCATION_GET_X(loc) & 63) | ((LOCATION_GET_Y(loc) & 63) << 6));
}
static bool obj_handle_is_valid(int64_t obj) { return obj == 2 || obj == 3; }
static int obj_field_int32_get(int64_t obj, int field)
{
    ++reads;
    if (obj == 2) {
        assert(field == OBJ_F_OFFSET_X || field == OBJ_F_OFFSET_Y);
        return shifted;
    }
    assert(obj == 3);
    if (field == OBJ_F_TYPE) return OBJ_TYPE_PORTAL;
    assert(field == OBJ_F_CURRENT_AID);
    return unknown_door ? TIG_ART_ID_INVALID : open_door;
}
static int64_t obj_field_int64_get(int64_t obj, int field)
{
    assert(obj == 2 && field == OBJ_F_LOCATION);
    return LOCATION_MAKE(INT64_C(1), INT64_C(1));
}
static unsigned tig_art_id_frame_get(tig_art_id_t aid) { return (unsigned)aid; }
static void obj_arrayfield_script_get(int64_t obj, int field, int index, Script* out)
{
    assert(obj == 3 && field == OBJ_F_SCRIPTS_IDX && index >= 0 && index <= SAP_CRITICAL_MISS);
    ++attachments;
    out->num = 0;
}
static bool fixture_preview(int64_t actor, int64_t target, AnimPath* path, BenchPathTrace* trace)
{
    assert(actor == 2 && target == LOCATION_MAKE(INT64_C(12), INT64_C(1)));
    ++previews;
    *path = (AnimPath){.max = wrong_max ? 11 : 8, .field_E8 = LOCATION_MAKE(INT64_C(1), INT64_C(1)),
        .field_F0 = target};
    *trace = (BenchPathTrace){.reason = forced_reason ? forced_reason : time_budget ? "time_budget" : "found",
        .width = gridless ? 0 : 50, .height = gridless ? 0 : 50,
        .unclamped_steps = time_budget || forced_failure ? -1 : 11, .searches = 1};
    for (int i = 0; i < 11; ++i) path->rotations[i] = 5;
    if (bad_path) path->rotations[10] = 7; /* Wrong endpoint is not complete. */
    return !time_budget && !forced_failure;
}
static bool location_in_dir(int64_t at, int direction, int64_t* out)
{
    int64_t x = LOCATION_GET_X(at), y = LOCATION_GET_Y(at);
    if (direction == 5) ++x;
    else if (direction == 7) --y;
    else return false;
    *out = LOCATION_MAKE(x, y);
    return true;
}

#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_window.inc"
#include "bench_scenario_route_gate.inc"
#include "bench_scenario_route_guard.inc"
#include "bench_scenario_route_native.inc"

static void check_pure_siblings(void)
{
    RouteSurveyCensus census = {0};
    assert(route_survey_census_add(&census, (RouteSurveyTile){1, 1}, (RouteSurveyTile){1, 2}, true, false, true));
    assert(!route_survey_candidate_proof((RouteSurveyTile){1, 1}, (RouteSurveyTile){2, 1},
        (RouteSurveyWindow){0}, NULL, 0, NULL, NULL, NULL));
}
static RouteSurveyPrecheck skip(RouteSurveyTile tile, void* context)
{
    (void)tile;
    (void)context;
    return ROUTE_SURVEY_EXCLUDED;
}
static RouteSurveyPreview unused_preview(RouteSurveyTile tile, RouteSurveyTile steps[200], unsigned* count, void* context)
{
    (void)tile;
    (void)steps;
    (void)count;
    (void)context;
    assert(false);
    return ROUTE_SURVEY_PREVIEW_FAILED;
}
static bool hero_ok(void* context) { (void)context; return false; }
static RouteSurveyResult no_candidate(void* context)
{
    return route_survey_select((RouteSurveyTile){1, 1}, NULL, 0, skip, unused_preview, context);
}

int main(void)
{
    (void)check_pure_siblings;
    RouteSurveyNative native = {.actor = 2, .deadline = 1000};
    const RouteSurveyGuard guard = {route_survey_native_snapshot, route_survey_native_script_begin,
        route_survey_native_script_end, hero_ok, no_candidate, &native};
    assert(!route_survey_guard_step(&guard).stop);
    const RouteSurveyBox box = {1, 1, 1, 1};
    ObjectNode door = {.obj = 3};
    owned_sector.objects.heads[65] = &door;
    assert(route_survey_native_doors(box, &native) && attachments == 0);
    unknown_door = true;
    assert(!route_survey_native_doors(box, &native) && attachments == 0);
    unknown_door = false;
    open_door = false;
    assert(!route_survey_native_doors(box, &native) && attachments == 36);
    missing_sector = true;
    reads = 0;
    assert(!route_survey_native_doors(box, &native) && reads == 0);
    missing_sector = false;

    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], target = {12, 1};
    unsigned count = 0;
    int width, height;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_COMPLETE_PATH);
    assert(count == 11 && steps[10].x == 12 && steps[10].y == 1 && width == 50 && height == 50);
    bad_path = true;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    assert(count == 0);
    bad_path = false;
    wrong_max = true;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    wrong_max = false;
    time_budget = true;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_TIME_BUDGET);
    time_budget = false;
    forced_failure = true;
    forced_reason = "allocation";
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    forced_reason = "unreachable";
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_UNREACHABLE);
    gridless = true;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    forced_failure = false;
    forced_reason = "found";
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    forced_reason = "direct_or_blocked";
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_DIRECT_PATH);
    shifted = true;
    const unsigned before = previews;
    assert(route_survey_native_preview(target, steps, &count, &width, &height, &native) == ROUTE_SURVEY_PREVIEW_FAILED);
    assert(previews == before);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_native_adapters.c"
    exe = Path(work) / "route_native_adapters"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("native-facing resident, portal and full rotation adapters passed with doubles")
