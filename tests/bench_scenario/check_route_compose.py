"""Whole synchronous native survey composition with authored engine doubles."""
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
#define SECTOR_X(id) ((id) & 0x3FFFFFF)
#define SECTOR_Y(id) (((id) >> 26) & 0x3FFFFFF)
#define PATH_ROUTE_MAX_STEPS 200
#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_window.inc"
#include "bench_scenario_route_gate.inc"
#include "bench_scenario_route_guard.inc"

typedef struct { int64_t actor; uint64_t deadline; } RouteSurveyNative;
typedef struct { RouteSurveyCensus census; } RouteSurveyNativeCensus;
typedef enum { SURVEY_NATIVE_CHECK_SAFE, SURVEY_NATIVE_CHECK_EXCLUDED,
    SURVEY_NATIVE_CHECK_INVALID } RouteSurveyNativeCheck;
typedef struct {
    int width, height, distance;
    int64_t limit_x, limit_y, loaded_x, loaded_y;
    RouteSurveyTile seed;
} RouteSurveyCameraFacts;
enum { OBJ_F_LOCATION = 15 };
static bool script_active, concealed, occupied, script_called, changed_sectors, all_camera;
static bool nonresident, bad_doors, post_preview_nonresident;
static int32_t detour_x;
static unsigned precedence, previews;
static int64_t start = LOCATION_MAKE(INT64_C(90226), INT64_C(84176));

static uint64_t scenario_now(void) { return 100; }
static bool route_survey_native_in_time(const RouteSurveyNative* native) { return native->deadline > 100; }
static bool route_survey_hero_concealed(int64_t actor) { assert(actor == 11); return concealed; }
static int64_t obj_field_int64_get(int64_t actor, int fld)
{
    assert(actor == 11 && fld == OBJ_F_LOCATION && script_active);
    return start;
}
static void location_limits_get(int64_t* x, int64_t* y) { *x = *y = 100000; }
static void sector_limits_get(int64_t* x, int64_t* y) { *x = *y = 2000; }
static int scroll_distance_get(void) { return 13; }
static bool route_survey_native_snapshot(RouteSurveySnapshot* s, void* context)
{
    (void)context;
    *s = (RouteSurveySnapshot){.count = 1, .ids = {SECTOR_MAKE(INT64_C(1409), INT64_C(1315))},
        .counters = {changed_sectors && previews != 0, 0, 0}};
    return true;
}
static bool route_survey_native_script_begin(void* context)
{
    (void)context;
    assert(!script_active);
    script_active = true;
    return true;
}
static bool route_survey_native_script_end(uint64_t* calls, void* context)
{
    (void)context;
    assert(script_active);
    script_active = false;
    *calls = script_called && previews != 0;
    return true;
}
static RouteSurveyNativeCheck route_survey_native_census(RouteSurveyNative* native,
    RouteSurveyTile hero, const RouteSurveySnapshot* snapshot, RouteSurveyNativeCensus* census)
{
    assert(native->actor == 11 && hero.x == 90226 && hero.y == 84176 && snapshot->count == 1 && script_active);
    *census = (RouteSurveyNativeCensus){0};
    return SURVEY_NATIVE_CHECK_SAFE;
}
static bool route_survey_native_resident(int64_t x, int64_t y, void* context)
{
    (void)x;
    (void)y;
    (void)context;
    assert(script_active);
    precedence = 1;
    return !nonresident && !(post_preview_nonresident && previews);
}
static bool route_survey_native_doors(RouteSurveyBox box, void* context)
{
    (void)box;
    (void)context;
    assert(precedence == 1);
    precedence = 2;
    return !bad_doors;
}
static bool route_survey_camera_prove(const RouteSurveyCameraFacts* camera, RouteSurveyTile tile,
    uint64_t now, uint64_t deadline)
{
    assert(precedence == 2 && camera->distance == 13 && now < deadline);
    precedence = 3;
    return all_camera || (tile.x == 90229 && tile.y == 84143);
}
static RouteSurveyNativeCheck route_survey_native_occupancy(RouteSurveyNative* native,
    RouteSurveyWindow window, RouteSurveyTile tile)
{
    (void)native;
    assert(precedence == 3 && tile.x >= window.search.left && tile.x <= window.search.right);
    precedence = 4;
    return occupied ? SURVEY_NATIVE_CHECK_EXCLUDED : SURVEY_NATIVE_CHECK_SAFE;
}
static RouteSurveyPreview route_survey_native_preview(RouteSurveyTile tile,
    RouteSurveyTile steps[200], unsigned* count, int* width, int* height, void* context)
{
    (void)context;
    assert(precedence == 4 && script_active);
    ++previews;
    RouteSurveyTile here = {90226, 84176};
    RouteSurveyWindow window;
    assert(route_survey_window(here, tile, 200, &window));
    *width = window.width;
    *height = window.height;
    while (here.x != tile.x || here.y != tile.y) {
        here.x += (tile.x > here.x) - (tile.x < here.x);
        here.y += (tile.y > here.y) - (tile.y < here.y);
        assert(*count < 200);
        steps[(*count)++] = here;
    }
    if (detour_x) {
        while (here.x < detour_x) {
            assert(*count < 200);
            ++here.x;
            steps[(*count)++] = here;
        }
        while (here.x > tile.x) {
            assert(*count < 200);
            --here.x;
            steps[(*count)++] = here;
        }
    }
    return ROUTE_SURVEY_COMPLETE_PATH;
}
#include "bench_scenario_route_compose.inc"

static RouteSurveyReasons reasons;

static RouteSurveyGuardResult run(void)
{
    previews = 0;
    RouteSurveyRun run = {.native = {.actor = 11, .deadline = 1000},
        .camera = {.width = 1720, .height = 720, .loaded_x = 242860, .loaded_y = -3487680}};
    RouteSurveyGuardResult result = route_survey_run_once(&run);
    reasons = run.reasons;
    return result;
}

int main(void)
{
    RouteSurveyGuardResult result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_SELECTED && result.survey.previews == 1);
    assert(result.survey.target.x == 90229 && result.survey.target.y == 84143 && result.survey.steps == 33);
    assert(!script_active);

    /* A valid endpoint and full trace do not cover a detour's clearance
     * halo. Exactly x+10 = reference.x+24 is allowed; one farther is not. */
    detour_x = 90242;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_SELECTED && result.survey.steps == 59);
    detour_x++;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_NONE && !result.survey.steps);
    assert(result.survey.previews == 1 && reasons.clearance == 1 && reasons.clearance_unproven == 1);
    detour_x = 0;
    post_preview_nonresident = true;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_NONE && reasons.not_resident >= 1);
    post_preview_nonresident = false;

    concealed = true;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_HERO_CONCEALED && previews == 0);
    concealed = false;

    occupied = true;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_NONE && previews == 0);
    occupied = false;
    nonresident = true;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_NONE && previews == 0);
    nonresident = false;
    bad_doors = true;
    result = run();
    assert(!result.stop && result.survey.status == ROUTE_SURVEY_NONE && previews == 0);
    bad_doors = false;

    script_called = true;
    result = run();
    assert(result.stop && !strcmp(result.stop, "route_survey_not_read_only") && !result.survey.steps);
    script_called = false;
    changed_sectors = true;
    result = run();
    assert(result.stop && !strcmp(result.stop, "route_survey_not_read_only") && !result.survey.steps);
    changed_sectors = false;
    all_camera = true;
    result = run();
    assert(result.stop && !strcmp(result.stop, "route_survey_preview_limit") && previews == 512 && !result.survey.steps);
    assert(!script_active);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_compose.c"
    exe = Path(work) / "route_compose"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("synchronous ordering and native proof outcomes checked with engine doubles")
