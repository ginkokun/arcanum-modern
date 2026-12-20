"""Single-order phase and terminal-state control tested without the engine."""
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
#include "bench_scenario_route_survey.inc"
#include "bench_scenario_route_guard.inc"
#define ROUTE_SURVEY_HERO_CONCEALED_REASON "route_survey_hero_concealed"
#define FIXTURE_STILL_NS UINT64_C(3000000000)
#define FIXTURE_WALK_NS UINT64_C(60000000000)
#include "bench_scenario_route_walk.inc"

typedef struct { unsigned begin, orders, end; bool accepts, observer; } Authored;
static bool begin(void* context)
{
    Authored* a = context;
    ++a->begin;
    return a->observer;
}
static bool order(RouteSurveyTile t, void* context)
{
    Authored* a = context;
    ++a->orders;
    assert(t.x == 4 && t.y == 8);
    return a->accepts;
}
static void finish(void* context) { ++((Authored*)context)->end; }

int main(void)
{
    const RouteSurveyGuardResult ready = {.survey = {.status = ROUTE_SURVEY_SELECTED, .target = {4, 8}, .steps = 9}};
    Authored a = {.accepts = true, .observer = true};
    const SurveyWalkActions actions = {begin, order, finish, &a};
    SurveyWalk walk = {0};
    const SurveyWalkSample seed = {.now = 10, .origin_x = 3, .origin_y = 5};
    survey_walk_begin(&walk, &actions, ready, seed);
    assert(walk.phase == SURVEY_WALK_ACTIVE && a.begin == 1 && a.orders == 1 && a.end == 0);
    survey_walk_begin(&walk, &actions, ready, seed);
    assert(a.orders == 1);
    survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 11, .goal = true});
    assert(walk.phase == SURVEY_WALK_ACTIVE);
    survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 12, .tile = {4, 8}});
    assert(walk.phase == SURVEY_WALK_FINAL_STILL && a.end == 1 && !strcmp(walk.outcome, "route_survey_arrived"));
    survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 11 + FIXTURE_STILL_NS, .tile = {4, 8}});
    assert(walk.phase == SURVEY_WALK_FINAL_STILL);
    survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 12 + FIXTURE_STILL_NS, .tile = {4, 8}});
    assert(walk.phase == SURVEY_WALK_ENDED && a.orders == 1 && a.end == 1);

    const RouteSurveyStatus absent[] = {ROUTE_SURVEY_NONE, ROUTE_SURVEY_HERO_CONCEALED};
    const char* reasons[] = {"route_survey_no_candidate", ROUTE_SURVEY_HERO_CONCEALED_REASON};
    for (unsigned i = 0; i < 2; ++i) {
        walk = (SurveyWalk){0};
        a = (Authored){0};
        survey_walk_begin(&walk, &actions, (RouteSurveyGuardResult){.survey = {.status = absent[i]}}, seed);
        assert(walk.phase == SURVEY_WALK_FINAL_STILL && !strcmp(walk.outcome, reasons[i]));
        survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 10 + FIXTURE_STILL_NS, .origin_x = 3, .origin_y = 5});
        assert(walk.phase == SURVEY_WALK_ENDED && !a.orders && !a.begin && !a.end);
    }
    walk = (SurveyWalk){0};
    survey_walk_begin(&walk, &actions, (RouteSurveyGuardResult){.stop = "route_survey_not_read_only"}, seed);
    assert(walk.phase == SURVEY_WALK_STOPPED && !a.orders);
    walk = (SurveyWalk){0};
    survey_walk_begin(&walk, &actions, ready, seed);
    assert(walk.phase == SURVEY_WALK_STOPPED && !a.orders && !a.end);

    walk = (SurveyWalk){0};
    a = (Authored){.observer = true};
    survey_walk_begin(&walk, &actions, ready, seed);
    assert(walk.phase == SURVEY_WALK_STOPPED && a.orders == 1 && a.end == 1);
    assert(!strcmp(walk.outcome, "route_survey_order_refused"));

    const SurveyWalkSample final_drifts[] = {
        {.now = 12 + FIXTURE_STILL_NS, .tile = {4, 7}},
        {.now = 12 + FIXTURE_STILL_NS, .tile = {4, 8}, .offset_y = 1},
        {.now = 12 + FIXTURE_STILL_NS, .tile = {4, 8}, .goal = true},
        {.now = 12 + FIXTURE_STILL_NS, .tile = {4, 8}, .origin_x = 1},
    };
    for (unsigned i = 0; i < sizeof(final_drifts) / sizeof(*final_drifts); ++i) {
        walk = (SurveyWalk){0};
        a = (Authored){.accepts = true, .observer = true};
        survey_walk_begin(&walk, &actions, ready, seed);
        survey_walk_tick(&walk, &actions, (SurveyWalkSample){.now = 12, .tile = {4, 8}});
        assert(walk.phase == SURVEY_WALK_FINAL_STILL);
        survey_walk_tick(&walk, &actions, final_drifts[i]);
        assert(walk.phase == SURVEY_WALK_STOPPED && a.orders == 1 && a.end == 1);
        assert(!strcmp(walk.outcome, "route_survey_final_still_drift"));
    }

    const SurveyWalkSample stopped[] = {
        {.now = 10 + FIXTURE_WALK_NS, .goal = true},
        {.now = 11, .tile = {4, 7}},
        {.now = 11, .tile = {4, 8}, .offset_x = 1},
        {.now = 11, .first_stop = "route_probe_dialog"},
        {.now = 11, .first_stop = "unexpected_input_or_close"},
        {.now = 11, .first_stop = "own_window_lost_focus"},
        {.now = 11, .first_stop = "route_probe_autosave_requested"},
        {.now = 11, .first_stop = "time_limit"},
        {.now = 9},
    };
    const char* stop_reasons[] = {
        "route_survey_walk_timeout", "route_survey_wrong_arrival", "route_survey_wrong_arrival",
        "route_probe_dialog", "unexpected_input_or_close", "own_window_lost_focus",
        "route_probe_autosave_requested", "time_limit", "monotonic_clock_unavailable",
    };
    for (unsigned i = 0; i < sizeof(stopped) / sizeof(*stopped); ++i) {
        walk = (SurveyWalk){0};
        a = (Authored){.accepts = true, .observer = true};
        survey_walk_begin(&walk, &actions, ready, seed);
        survey_walk_tick(&walk, &actions, stopped[i]);
        assert(walk.phase == SURVEY_WALK_STOPPED && a.orders == 1 && a.end == 1);
        assert(!strcmp(walk.outcome, stop_reasons[i]));
        survey_walk_stop(&walk, &actions, "cannot_replace_first_stop");
        assert(a.end == 1 && !strcmp(walk.outcome, stop_reasons[i]));
    }
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_walk.c"
    exe = Path(work) / "route_walk"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("single-order walk policy and no-order/failure/arrival endings checked with doubles")
