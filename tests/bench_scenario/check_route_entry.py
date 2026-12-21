"""Exact private route parser/entry plus existing phase functions, no game."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]

HARNESS = r"""
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
#define LOCATION_GET_X(l) ((l) & 0xFFFFFFFF)
#define LOCATION_GET_Y(l) (((l) >> 32) & 0xFFFFFFFF)
#define LOCATION_MAKE(x, y) ((x) | ((y) << 32))
#define FIXTURE_STILL_NS UINT64_C(3000000000)
#define FIXTURE_WALK_NS UINT64_C(60000000000)
#define ROUTE_SURVEY_HERO_CONCEALED_REASON "route_survey_hero_concealed"

#include "bench_scenario_parse.inc"
#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_guard.inc"
#include "bench_scenario_route_walk.inc"

enum {
    FIXTURE_SEED_X = 90226, FIXTURE_SEED_Y = 84176, AG_ANIM_FIDGET, AG_MOVE_TO_TILE,
    AG_RUN_TO_TILE, AGDATA_TARGET_TILE = 0, ANIM_GOAL_MAX = 90000
};

typedef struct {
    int64_t actor, tile, origin_x, origin_y;
    struct { unsigned days, milliseconds; } time;
    int map, story, followers, offset_x, offset_y;
    bool ready;
    const char* not_ready;
} FixtureState;

typedef struct {
    int type;
    struct { int64_t loc; } params[1];
} Goal;
typedef struct {
    int64_t anim_obj;
    struct { int slot_num; } id;
    int current_goal;
    Goal goals[3];
    Goal* cur_stack_data;
} AnimRunInfo;
typedef struct { int field_8; } GoalNode;
static const GoalNode node = {0};
static const GoalNode* anim_goal_nodes[ANIM_GOAL_MAX] = {
    [AG_ANIM_FIDGET] = &node, [AG_MOVE_TO_TILE] = &node, [AG_RUN_TO_TILE] = &node,
};
static AnimRunInfo anim_run_info[2];
static bool has_goal;
static int anim_find_first(int64_t actor) { assert(actor == 11); return has_goal ? 0 : -1; }
static int anim_find_next(int slot, int64_t actor) { assert(slot == 0 && actor == 11); return -1; }

typedef struct { int64_t actor; uint64_t deadline; } RouteSurveyNative;
typedef struct {
    int width, height;
    int64_t loaded_x, loaded_y;
    RouteSurveyTile seed;
} RouteSurveyCameraFacts;
typedef struct { RouteSurveyNative native; RouteSurveyCameraFacts camera; } RouteSurveyRun;

static FixtureState state;
static RouteSurveyStatus surveyed;
static const char* survey_fault;
static uint64_t clock_value;
static bool clock_expires_during_observer;
static bool display_ok, inputs_ok, scrolling, observer_active, reject_order, mutate_after_survey;
static unsigned surveys, orders, finishes;
static uint64_t sectors;
static uint64_t scenario_now(void) { return clock_value; }
static bool scenario_ok(void) { return inputs_ok; }
static bool scenario_mode(void) { return display_ok; }
static bool scroll_bench_active(void) { return scrolling; }
static int hrp_iso_window_width_get(void) { return 1720; }
static int hrp_iso_window_height_get(void) { return 720; }
static bool fixture_same_world(const FixtureState* a, const FixtureState* b)
{
    return a->actor == b->actor && a->map == b->map && a->story == b->story && a->followers == b->followers;
}
static bool fixture_state_read(FixtureState* out, bool goals)
{
    assert(!goals);
    *out = state;
    return true;
}
static bool route_survey_native_snapshot(RouteSurveySnapshot* s, void* context)
{
    (void)context;
    *s = (RouteSurveySnapshot){.count = 1, .ids = {2}, .counters = {sectors, 0, 0}};
    return true;
}
static bool route_walk_sector_delta(const uint64_t before[3], const uint64_t after[3], uint64_t out[3])
{
    for (unsigned i = 0; i < 3; ++i) {
        if (after[i] < before[i]) return false;
        out[i] = after[i] - before[i];
    }
    return true;
}
static bool script_bench_route_begin(int64_t actor)
{
    assert(actor == 11 && !observer_active);
    observer_active = true;
    if (clock_expires_during_observer) clock_value = 2 * FIXTURE_WALK_NS;
    return true;
}
static bool script_bench_route_finish(uint32_t counts[36][3])
{
    assert(observer_active);
    observer_active = false;
    ++finishes;
    counts[3][0] = 1; /* Observe it but do not change probe acceptance. */
    return true;
}
static bool anim_goal_move_to_tile(int64_t actor, int64_t target)
{
    assert(actor == 11 && observer_active && target == LOCATION_MAKE(INT64_C(90229), INT64_C(84143)));
    ++orders;
    return !reject_order;
}
static RouteSurveyGuardResult route_survey_run_once(RouteSurveyRun* run)
{
    assert(run->native.actor == 11 && run->camera.width == 1720);
    ++surveys;
    if (mutate_after_survey) ++state.origin_x;
    return (RouteSurveyGuardResult){.stop = survey_fault,
        .survey = {.status = surveyed, .target = {90229, 84143}, .steps = 10}};
}

#include "bench_scenario_route_entry.inc"

static void seed(void)
{
    state = (FixtureState){.actor = 11, .ready = true, .map = 13, .origin_x = 242860, .origin_y = -3487680,
        .tile = LOCATION_MAKE((int64_t)FIXTURE_SEED_X, (int64_t)FIXTURE_SEED_Y)};
    surveyed = ROUTE_SURVEY_SELECTED;
    display_ok = inputs_ok = true;
    scrolling = observer_active = reject_order = mutate_after_survey = has_goal = false;
    survey_fault = NULL;
    clock_expires_during_observer = false;
    clock_value = 10;
    surveys = orders = finishes = 0;
    sectors = 5;
}
static const char* tick(RouteSurveyEntry* entry, uint64_t now, bool* completed)
{
    clock_value = now;
    const FixtureState sample = state; /* Production passes its own per-tick snapshot. */
    return route_survey_entry_tick(entry, &sample, NULL, 13, now, 2 * FIXTURE_WALK_NS, completed);
}
static void goal(int kind)
{
    has_goal = true;
    AnimRunInfo* run = &anim_run_info[0];
    *run = (AnimRunInfo){.anim_obj = 11, .goals = {{.type = kind}}};
    run->cur_stack_data = &run->goals[0];
    run->goals[0].params[0].loc = LOCATION_MAKE(INT64_C(90229), INT64_C(84143));
}
static void parse(const char* body, bool valid)
{
    ScenarioPlan plan = {.count = 99};
    assert(route_survey_entry_parse((const unsigned char*)body, strlen(body), &plan) == valid);
    if (valid) assert(plan.count == 5 && plan.steps[2].op == SC_SURVEY && plan.steps[4].op == SC_END);
    else assert(plan.count == 99);
    assert(!scenario_parse((const unsigned char*)body, strlen(body), &plan));
}

int main(void)
{
    parse(ROUTE_SURVEY_TEXT, true);
    parse("load\nstill 3\nsurvey\nwalk 1 1\nstill 3\nend\n", false);
    parse("load\nstill 3\nprobe\nend\n", false);
    parse("load\nstill 3\nsurvey\nstill 3\nsave\nend\n", false);

    const uint64_t after_hold = 10 + FIXTURE_STILL_NS;
    bool done = false;
    RouteSurveyEntry entry = {0};
    seed();
    assert(!tick(&entry, 10, &done) && !done);
    goal(AG_ANIM_FIDGET);
    assert(!tick(&entry, after_hold - 1, &done) && !orders && !surveys);
    assert(!tick(&entry, after_hold, &done) && orders == 1 && surveys == 1 && observer_active);
    goal(AG_MOVE_TO_TILE);
    assert(!tick(&entry, after_hold + 1, &done) && finishes == 0);
    assert(!route_survey_entry_emit_walk_observed(&entry));
    goal(AG_ANIM_FIDGET); /* Only this may remain at the exact stopped target. */
    state.tile = LOCATION_MAKE(INT64_C(90229), INT64_C(84143));
    sectors += 3;
    assert(!tick(&entry, after_hold + 2, &done) && finishes == 1 && !observer_active && !done);
    assert(entry.observation_present && entry.observation_complete && entry.scripts[3][0] == 1);
    assert(entry.sector_delta[0] == 3 && !strcmp(entry.walk.outcome, "route_survey_arrived"));
    assert(route_survey_entry_emit_walk_observed(&entry));
    assert(!route_survey_entry_emit_walk_observed(&entry));
    assert(!tick(&entry, after_hold + 2 + FIXTURE_STILL_NS, &done) && done && orders == 1);
    entry.observation_reported = false; /* Even a never-emitted late packet is not legal. */
    assert(!route_survey_entry_emit_walk_observed(&entry));

    const RouteSurveyStatus no_walk[] = {ROUTE_SURVEY_NONE, ROUTE_SURVEY_HERO_CONCEALED};
    for (unsigned i = 0; i < 2; ++i) {
        entry = (RouteSurveyEntry){0};
        seed();
        surveyed = no_walk[i];
        assert(!tick(&entry, 10, &done));
        assert(!tick(&entry, after_hold, &done) && !done && !orders && !observer_active);
        assert(!tick(&entry, after_hold + FIXTURE_STILL_NS, &done) && done && !entry.observation_present && !orders);
    }

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    mutate_after_survey = true;
    assert(!strcmp(tick(&entry, after_hold, &done), "route_survey_postcheck_changed") && !orders);
    assert(!strcmp(tick(&entry, after_hold + 1, &done), "route_survey_postcheck_changed") && surveys == 1);

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    survey_fault = "route_survey_not_read_only";
    assert(!strcmp(tick(&entry, after_hold, &done), survey_fault) && !orders);

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    assert(!tick(&entry, after_hold, &done) && orders == 1);
    state.not_ready = "route_probe_autosave_requested";
    assert(!strcmp(tick(&entry, after_hold + 1, &done), state.not_ready));
    assert(finishes == 1 && !observer_active);
    route_survey_entry_close(&entry, "main_loop_exit");
    assert(finishes == 1 && !strcmp(entry.walk.outcome, state.not_ready));

    const char* external_stops[] = {
        "own_window_lost_focus", "unexpected_input_or_close", "window_mode_changed",
        "route_probe_autosave_requested", "gameplay_generation_zoom_or_hd_changed", "main_loop_exit",
    };
    for (unsigned i = 0; i < sizeof(external_stops) / sizeof(*external_stops); ++i) {
        entry = (RouteSurveyEntry){0};
        seed();
        assert(!tick(&entry, 10, &done));
        assert(!tick(&entry, after_hold, &done) && orders == 1 && observer_active);
        assert(!strcmp(route_survey_entry_tick(&entry, NULL, external_stops[i], 13, 0,
            2 * FIXTURE_WALK_NS, &done), external_stops[i]));
        assert(!done && orders == 1 && finishes == 1 && !observer_active);
    }

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    assert(!tick(&entry, after_hold, &done) && orders == 1);
    goal(AG_MOVE_TO_TILE);
    assert(!strcmp(tick(&entry, after_hold + FIXTURE_WALK_NS, &done), "route_survey_walk_timeout"));
    assert(orders == 1 && finishes == 1 && !observer_active);

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    assert(!tick(&entry, after_hold, &done) && orders == 1);
    goal(AG_MOVE_TO_TILE);
    anim_run_info[0].goals[0].params[0].loc = 0;
    assert(!strcmp(tick(&entry, after_hold + 1, &done), "route_survey_active_goal"));
    assert(orders == 1 && finishes == 1 && !observer_active);

    /* The observer can finish preparing between the last gate and the
     * order deadline. No native order may run at equality. */
    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    clock_expires_during_observer = true;
    assert(!strcmp(tick(&entry, after_hold, &done), "time_limit"));
    assert(!done && !entry.order_issued && !orders && finishes == 1 && !observer_active);
    assert(!route_survey_entry_emit_walk_observed(&entry));

    /* The owning tick may hold a still-valid snapshot clock at arrival;
     * a fresh check, at the exact global deadline, refuses completion. */
    entry = (RouteSurveyEntry){0};
    seed();
    const uint64_t deadline = 2 * FIXTURE_WALK_NS;
    const uint64_t late_load = deadline - FIXTURE_STILL_NS - 2;
    assert(!tick(&entry, late_load, &done));
    assert(!tick(&entry, late_load + FIXTURE_STILL_NS, &done) && orders == 1);
    state.tile = LOCATION_MAKE(INT64_C(90229), INT64_C(84143));
    clock_value = deadline;
    assert(!strcmp(route_survey_entry_tick(&entry, &state, NULL, 13, deadline-1, deadline, &done),
        "time_limit"));
    assert(!done && entry.walk.phase == SURVEY_WALK_STOPPED && finishes == 1);

    entry = (RouteSurveyEntry){0};
    seed();
    assert(!tick(&entry, 10, &done));
    reject_order = true;
    assert(!strcmp(tick(&entry, after_hold, &done), "route_survey_order_refused"));
    assert(orders == 1 && finishes == 1 && !observer_active);
    assert(!route_survey_entry_emit_walk_observed(&entry));
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_entry.c"
    exe = Path(work) / "route_entry"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    output = subprocess.run([exe], check=True, stdout=subprocess.PIPE).stdout
assert output.startswith(b"ARC_ROUTE_SURVEY ") and output.endswith(b"\n")
assert output.count(b"\n") == 1
rows = [[0, 0, 0] for _ in range(36)]
rows[3][0] = 1
assert json.loads(output.removeprefix(b"ARC_ROUTE_SURVEY ")) == {
    "event": "walk_observed",
    "script_counts": rows,
    "sector_walk_delta": [3, 0, 0],
    "walk_observation_complete": True,
}
print("private route entry parser, survey/postcheck, one order, observation and final still passed")
