"""Asset-free C policy tests; no engine tick, order, or game fixture."""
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
#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_window.inc"
#include "bench_scenario_route_gate.inc"

typedef struct {
    RouteSurveyTile start;
    unsigned calls, mode, old_calls;
} AuthoredSurvey;

static RouteSurveyPrecheck check(RouteSurveyTile t, void* opaque)
{
    AuthoredSurvey* s = opaque;
    if (route_survey_old_target(t)) ++s->old_calls;
    if (s->mode == 3 || s->mode == 4) return ROUTE_SURVEY_ELIGIBLE;
    if (s->mode == 5 && t.x == 90225 && t.y == 84144) return ROUTE_SURVEY_ELIGIBLE;
    if (t.x >= 90223 && t.x <= 90225 && t.y >= 84143 && t.y <= 84145)
        return ROUTE_SURVEY_ELIGIBLE;
    return ROUTE_SURVEY_EXCLUDED;
}

static RouteSurveyPreview preview(RouteSurveyTile t, RouteSurveyTile path[ROUTE_SURVEY_PATH_LIMIT],
    unsigned* count, void* opaque)
{
    AuthoredSurvey* s = opaque;
    ++s->calls;
    if (s->mode == 3) return ROUTE_SURVEY_TIME_BUDGET;
    if (s->mode == 4 || (s->mode == 1 && t.x == 90225)) return ROUTE_SURVEY_UNREACHABLE;
    if (t.x == 90224 && t.y == 84144) return ROUTE_SURVEY_TIME_BUDGET;
    RouteSurveyTile at = s->start;
    while (at.x != t.x || at.y != t.y) {
        at.x += (t.x > at.x) - (t.x < at.x);
        at.y += (t.y > at.y) - (t.y < at.y);
        assert(*count < ROUTE_SURVEY_PATH_LIMIT);
        path[(*count)++] = at;
    }
    if (s->mode == 2) --*count;  /* Truncated data must never be scored. */
    return ROUTE_SURVEY_COMPLETE_PATH;
}

typedef struct {
    int64_t missing_x, missing_y;
    unsigned queries;
} AuthoredResidency;

static bool resident(int64_t x, int64_t y, void* context)
{
    AuthoredResidency* snapshot = context;
    ++snapshot->queries;
    return x != snapshot->missing_x || y != snapshot->missing_y;
}

static void test_window(void)
{
    RouteSurveyWindow window;
    const RouteSurveyTile start = {127, 122}, target = {128, 120};
    assert(route_survey_window(start, target, 200, &window));
    assert(window.search.left == 121 && window.search.right == 134
        && window.search.top == 115 && window.search.bottom == 128);
    assert(window.clearance.left == 117 && window.clearance.right == 138
        && window.clearance.top == 110 && window.clearance.bottom == 132);
    assert(window.width == 14 && window.height == 14);
    assert(route_survey_window_matches(window, ROUTE_SURVEY_COMPLETE_PATH, 14, 14));
    assert(route_survey_window_matches(window, ROUTE_SURVEY_DIRECT_PATH, 0, 0));
    assert(!route_survey_window_matches(window, ROUTE_SURVEY_COMPLETE_PATH, 0, 0));
    assert(!route_survey_window_matches(window, ROUTE_SURVEY_UNREACHABLE, 0, 0));
    assert(!route_survey_window_matches(window, ROUTE_SURVEY_COMPLETE_PATH, 14, 13));
    assert(!route_survey_window_matches(window, ROUTE_SURVEY_COMPLETE_PATH, 0, 14));
    assert(route_survey_window(target, start, 200, &window));
    assert(window.search.left == 121 && window.search.bottom == 128);
    assert(!route_survey_window(start, start, 200, &window));

    AuthoredResidency ready = {-1, -1, 0};
    assert(route_survey_window_resident(window, resident, &ready));
    assert(ready.queries == 8);  /* Both rectangles overlap four sectors. */
    AuthoredResidency missing = {2, 2, 0};
    assert(!route_survey_window_resident(window, resident, &missing));
    assert(missing.queries == 4); /* The search rectangle alone refuses. */

    assert(route_survey_window((RouteSurveyTile){60, 120}, (RouteSurveyTile){61, 120}, 200, &window));
    assert(window.search.bottom == 125 && window.clearance.bottom == 130);
    missing = (AuthoredResidency){1, 2, 0};
    assert(!route_survey_box_resident(window.clearance, resident, &missing));
    assert(route_survey_box_resident(window.search, resident, &missing));
    assert(!route_survey_window_resident(window, resident, &missing));
    assert(route_survey_window((RouteSurveyTile){1, 10}, (RouteSurveyTile){2, 10}, 200, &window));
    assert(!route_survey_window_resident(window, resident, &ready));

    const uint64_t before[] = {5, 6, 8};
    uint64_t delta[3] = {13, 14, 15};
    const uint64_t later[] = {7, 6, 9}, regressed[] = {7, 5, 9};
    assert(!route_walk_sector_delta(before, regressed, delta));
    assert(delta[0] == 13 && delta[1] == 14 && delta[2] == 15);
    assert(route_walk_sector_delta(before, later, delta));
    assert(delta[0] == 2 && delta[1] == 0 && delta[2] == 1);
}

static void test_camera(void)
{
    const RouteSurveyTile seed = {90226, 84176};
    assert(route_survey_camera_selfcheck(seed, 1720, 720, 242860, -3487680));
    assert(!route_survey_camera_selfcheck(seed, 1720, 720, 242861, -3487680));
    assert(!route_survey_camera_selfcheck(seed, 1720, 720, 242860, -3487681));
    assert(!route_survey_camera_selfcheck(seed, 1718, 720, 242860, -3487680));
    assert(!route_survey_camera_selfcheck(seed, 0, 720, 242860, -3487680));
    int64_t x, y;
    route_survey_centered_origin((RouteSurveyTile){90228, 84144}, 1720, 720, &x, &y);
    assert(x == 244220 && y == -3487080);
}


typedef struct {
    unsigned reads, scripted, unknown;
    unsigned previews, door_checks, camera_checks;
    bool initial_unresident, bad_camera, initial_door;
    bool timing, mismatch, bad_preview, gridless, direct;
} GateFixture;

static bool fixture_attachment(unsigned i, bool* attached, void* opaque)
{
    GateFixture* fixture = opaque;
    assert(i == fixture->reads++);
    if (i == fixture->unknown) return false;
    *attached = i == fixture->scripted;
    return true;
}

static bool gate_resident(int64_t x, int64_t y, void* opaque)
{
    GateFixture* f = opaque;
    (void)x;
    (void)y;
    return !f->initial_unresident;
}
static bool gate_doors(RouteSurveyBox box, void* opaque)
{
    GateFixture* f = opaque;
    ++f->door_checks;
    (void)box;
    return !f->initial_door;
}
static bool gate_camera(RouteSurveyTile t, void* opaque)
{
    GateFixture* f = opaque;
    assert(t.x == 127 && t.y == 120);
    ++f->camera_checks;
    return !f->bad_camera;
}
static RouteSurveyPreview gate_preview(RouteSurveyTile target, RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT],
    unsigned* count, int* width, int* height, void* opaque)
{
    GateFixture* f = opaque;
    ++f->previews;
    *width = f->gridless ? 0 : f->mismatch ? 9 : 10;
    *height = f->gridless ? 0 : 10;
    if (f->bad_preview) return ROUTE_SURVEY_PREVIEW_FAILED;
    if (f->timing) return ROUTE_SURVEY_TIME_BUDGET;
    *count = 1;
    steps[0] = target;
    return f->direct ? ROUTE_SURVEY_DIRECT_PATH : ROUTE_SURVEY_COMPLETE_PATH;
}
static void test_gates(void)
{
    GateFixture f = {.scripted = ROUTE_SURVEY_ATTACHMENTS, .unknown = ROUTE_SURVEY_ATTACHMENTS};
    assert(route_survey_portal_proof(ROUTE_PORTAL_OPEN, fixture_attachment, &f) == ROUTE_PORTAL_PROVED_OPEN);
    assert(route_survey_portal_proof(ROUTE_PORTAL_UNKNOWN, fixture_attachment, &f) == ROUTE_PORTAL_METADATA_UNKNOWN);
    assert(f.reads == 0);
    assert(route_survey_portal_proof(ROUTE_PORTAL_CLOSED, fixture_attachment, &f)
        == ROUTE_PORTAL_CLOSED_NO_ATTACHMENT_UNPROVEN);
    assert(f.reads == ROUTE_SURVEY_ATTACHMENTS);
    f.reads = 0;
    f.scripted = ROUTE_SURVEY_ATTACHMENTS - 1; /* Last valid attachment. */
    assert(route_survey_portal_proof(ROUTE_PORTAL_CLOSED, fixture_attachment, &f) == ROUTE_PORTAL_HAS_ATTACHMENT);
    assert(f.reads == ROUTE_SURVEY_ATTACHMENTS);
    f.reads = 0;
    f.unknown = f.scripted;
    assert(route_survey_portal_proof(ROUTE_PORTAL_CLOSED, fixture_attachment, &f) == ROUTE_PORTAL_METADATA_UNKNOWN);
    assert(f.reads == ROUTE_SURVEY_ATTACHMENTS);

    RouteSurveyWindow window;
    RouteSurveyTile start = {126, 120}, target = {127, 120};
    assert(route_survey_window(start, target, 200, &window));
    RouteSurveyCallbacks callbacks = {
        .resident = gate_resident, .doors = gate_doors, .camera = gate_camera,
        .preview = gate_preview, .context = &f,
    };
    RouteSurveyReasons reasons = {0};
    unsigned steps = 123;
#define PROVE() route_survey_candidate_proof(start, target, window, NULL, 0, &callbacks, &reasons, &steps)
    f = (GateFixture){.initial_unresident = true};
    assert(PROVE() == ROUTE_GATE_EXCLUDED && f.previews == 0 && f.door_checks == 0);
    f = (GateFixture){.initial_door = true};
    assert(PROVE() == ROUTE_GATE_EXCLUDED && f.previews == 0 && f.camera_checks == 0);
    f = (GateFixture){.bad_camera = true};
    assert(PROVE() == ROUTE_GATE_EXCLUDED && f.previews == 0 && f.door_checks == 1);
    f = (GateFixture){.timing = true};
    assert(PROVE() == ROUTE_GATE_EXCLUDED && f.previews == 1);
    f = (GateFixture){.mismatch = true};
    assert(PROVE() == ROUTE_GATE_WINDOW_MISMATCH && f.previews == 1);
    f = (GateFixture){.gridless = true};
    assert(PROVE() == ROUTE_GATE_WINDOW_MISMATCH && steps == 0);
    f = (GateFixture){.bad_preview = true, .gridless = true};
    assert(PROVE() == ROUTE_GATE_INVALID && steps == 0);
    f = (GateFixture){.direct = true, .gridless = true};
    assert(PROVE() == ROUTE_GATE_ADMITTED && steps == 1);
    f = (GateFixture){0};
    RouteSurveyTile doorless_creature = {136, 120};
    assert(route_survey_candidate_proof(start, target, window, &doorless_creature, 1, &callbacks,
        &reasons, &steps) == ROUTE_GATE_EXCLUDED && f.previews == 1);
    f = (GateFixture){0};
    assert(PROVE() == ROUTE_GATE_ADMITTED && steps == 1 && f.door_checks == 1);
#undef PROVE
    assert(reasons.not_resident == 1 && reasons.door_script_possible == 1
        && reasons.camera_unproven == 1 && reasons.time_budget == 1 && reasons.clearance == 1);
}

int main(void)
{
    test_window();
    test_camera();
    test_gates();
    AuthoredSurvey s = {.start = {90210, 84144}};
    RouteSurveyResult r = route_survey_select(s.start, 0, 0, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_SELECTED && r.steps == 13 && r.target.x == 90223 && r.target.y == 84143);
    assert(r.time_budgets == 1 && r.previews == 9 && s.calls == 9 && s.old_calls == 0);

    const RouteSurveyTile near[] = {{90234, 84144}};  /* 11, 10, 9 tiles from three x columns. */
    s.start = (RouteSurveyTile){90224, 84144};
    r = route_survey_select(s.start, near, 1, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_SELECTED && r.steps == 1 && r.target.x == 90223 && r.target.y == 84143);
    assert(r.clearance_excluded == 3);

    s.start = (RouteSurveyTile){90210, 84144};
    const RouteSurveyTile crossing[] = {{90215, 84153}};  /* Start already too close. */
    assert(route_survey_select(s.start, crossing, 1, check, preview, &s).status == ROUTE_SURVEY_NONE);
    const RouteSurveyTile crossing_later[] = {{90220, 84153}};
    assert(route_survey_select(s.start, crossing_later, 1, check, preview, &s).clearance_excluded > 0);
    s.mode = 2;
    r = route_survey_select(s.start, 0, 0, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_INVALID && r.steps == 0 && r.previews == 1);

    s.mode = 3;
    s.calls = s.old_calls = 0;
    r = route_survey_select(s.start, 0, 0, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_LIMIT && s.calls == 512 && r.previews == 512
        && r.time_budgets == 512 && r.steps == 0 && s.old_calls == 0);

    s.mode = 4;
    s.calls = 0;
    r = route_survey_select(s.start, near, 129, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_LIMIT && s.calls == 0);

    s.mode = 5;
    s.start = (RouteSurveyTile){90226, 84144};
    const RouteSurveyTile edge[] = {{90215, 84144}};
    r = route_survey_select(s.start, edge, 1, check, preview, &s);
    assert(r.status == ROUTE_SURVEY_SELECTED && r.steps == 1 && r.target.x == 90225);

    RouteSurveyCensus census = {0};
    const RouteSurveyTile hero = {90226, 84176};
    const RouteSurveyTile near_hero = {90228, 84197};
    const RouteSurveyTile near_reference = {90228, 84124};
    assert(route_survey_census_add(&census, hero, near_hero, true, false, true));
    assert(route_survey_census_add(&census, hero, near_reference, true, false, true));
    assert(route_survey_census_add(&census, hero, (RouteSurveyTile){90228,84119}, true, false, true));
    assert(route_survey_census_add(&census, hero, near_hero, false, false, true));
    assert(route_survey_census_add(&census, hero, near_hero, true, true, true));
    assert(route_survey_census_add(&census, hero, near_hero, true, false, false));
    assert(census.observed == 5 && census.clearance_count == 2);
    for (unsigned i = census.observed; i < ROUTE_SURVEY_CREATURE_LIMIT; ++i)
        assert(route_survey_census_add(&census, hero, near_hero, true, false, true));
    assert(!route_survey_census_add(&census, hero, near_hero, true, false, true));
    assert(census.overflow && census.observed == ROUTE_SURVEY_CREATURE_LIMIT);

    assert(route_survey_old_target((RouteSurveyTile){90228, 84144}));
    assert(route_survey_old_target((RouteSurveyTile){90228, 84141}));
    assert(route_survey_old_target((RouteSurveyTile){90227, 84145}));
    assert(route_survey_old_target((RouteSurveyTile){90228, 84145}));
    assert(!route_survey_old_target((RouteSurveyTile){90227, 84144}));
    return 0;
}
"""

sector_source = (ROOT / "source/src/game/sector.c").read_text(encoding="utf-8")
# Compile the actual bench accessor with an authored cache, no sector IO.
sector_accessor = sector_source.split(
    "#ifdef ARC_BENCH_SCENARIO_LINUX\nstatic uint64_t sector_bench_load_attempts", 1
)[1].split("#endif", 1)[0]
sector_accessor = "static uint64_t sector_bench_load_attempts" + sector_accessor
SECTOR_FIXTURE = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
enum { SECTOR_IS_NEW = 1 };
typedef struct { int64_t id; unsigned flags; } Sector;
typedef struct { bool used; Sector sector; } SectorCacheEntry;

static SectorCacheEntry sector_cache_entries[] = {
    {true, {9, 0}}, {true, {3, 0}}, {true, {5, SECTOR_IS_NEW}}, {false, {7, 0}},
};
static unsigned sector_cache_indexes[] = {1, 2, 3, 0};
static unsigned sector_cache_size = 4;
static bool sector_cache_find_by_id(int64_t id, int* index)
{
    for (unsigned i = 0; i < sector_cache_size; ++i) {
        if (sector_cache_entries[sector_cache_indexes[i]].sector.id == id) {
            *index = (int)i;
            return true;
        }
    }
    return false;
}
""" + sector_accessor + r"""
int main(void)
{
    assert(sector_bench_resident(3) == &sector_cache_entries[1].sector);
    assert(!sector_bench_resident(5) && !sector_bench_resident(7) && !sector_bench_resident(10));
    assert(sector_bench_resident(9) == &sector_cache_entries[0].sector);
    int64_t ids[2] = {0, 0};
    uint64_t counters[3] = {0, 0, 0};
    size_t count = 0;
    assert(!sector_bench_snapshot(ids, 1, &count, counters) && count == 0);
    sector_bench_load_attempts = 3;
    sector_bench_evictions = 2;
    sector_bench_write_attempts = 1;
    assert(sector_bench_snapshot(ids, 2, &count, counters));
    assert(count == 2 && ids[0] == 3 && ids[1] == 9);
    assert(counters[0] == 3 && counters[1] == 2 && counters[2] == 1);
    sector_cache_size = 0;
    assert(sector_bench_snapshot(NULL, 0, &count, counters) && count == 0);
    return 0;
}
"""

script_source = (ROOT / "source/src/game/script.c").read_text(encoding="utf-8")
script_observer = script_source.split(
    '#ifdef ARC_BENCH_SCENARIO_LINUX\n#include "bench_scenario_route_observe.inc"', 1
)[1].split("#endif", 1)[0]
SCRIPT_FIXTURE = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "bench_scenario_route_observe.inc"

enum { SAP_CRITICAL_MISS = 35, OBJ_HANDLE_NULL = 0, OBJ_F_TYPE = 1,
    OBJ_TYPE_PORTAL = 5, OBJ_TYPE_NPC = 6, OBJ_TYPE_PC = 7 };
typedef struct { int attachment_point; int64_t triggerer_obj, attachee_obj; } ScriptInvocation;

static unsigned lookups;
static bool obj_handle_is_valid(int64_t obj) { return obj >= 1 && obj <= 9; }
static int obj_field_int32_get(int64_t obj, int field)
{
    assert(field == OBJ_F_TYPE);
    ++lookups;
    return (int)obj;
}
static bool obj_type_is_critter(int type) { return type == OBJ_TYPE_PC || type == OBJ_TYPE_NPC; }
""" + script_observer + r"""
static void call(int attachment, int64_t triggerer, int64_t attachee)
{
    ScriptInvocation invocation = {attachment, triggerer, attachee};
    script_bench_route_observe(&invocation);
}

int main(void)
{
    uint32_t rows[36][3] = {0};
    call(3, 7, 5); /* Outside the walk. */
    assert(lookups == 0);
    assert(!script_bench_route_begin(0));
    assert(script_bench_route_begin(7));
    assert(!script_bench_route_begin(8));
    call(3, 6, 5); /* Non-hero trigger. */
    call(3, 7, 7); /* Hero talking to itself. */
    assert(lookups == 0);
    call(3, 7, 5); /* Portal. */
    call(9, 7, 6); /* Critter. */
    call(1, 7, 0); /* Tile, no object attachee: not included. */
    call(1, 7, 8); /* Other object. */
    assert(lookups == 3);
    assert(script_bench_route_finish(rows));
    assert(rows[3][0] == 1 && rows[9][1] == 1 && rows[1][2] == 1);
    assert(!script_bench_route_finish(rows));
    call(3, 7, 5);
    assert(lookups == 3);

    assert(script_bench_route_begin(7));
    call(1, 7, 99); /* Stale handle: no unsafe field read, incomplete evidence. */
    assert(!script_bench_route_finish(rows) && lookups == 3);
    assert(script_bench_route_begin(7));
    call(36, 7, 8);
    assert(!script_bench_route_finish(rows));
    assert(script_bench_route_begin(7));
    script_route_observer.scripts[35][ROUTE_WALK_OTHER] = UINT32_MAX;
    call(35, 7, 8);
    assert(!script_bench_route_finish(rows) && rows[35][ROUTE_WALK_OTHER] == UINT32_MAX);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    for name, authored in (("route_survey", HARNESS), ("sector_accessor", SECTOR_FIXTURE),
                           ("script_observer", SCRIPT_FIXTURE)):
        src = Path(work) / (name + ".c")
        exe = Path(work) / name
        src.write_text(authored, encoding="ascii")
        subprocess.run(
            [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-I", ROOT / "source/src", src, "-o", exe], check=True,
        )
        subprocess.run([exe], check=True)
print("route survey policy, window, camera projection, sector accessor and passive walk observer passed")
