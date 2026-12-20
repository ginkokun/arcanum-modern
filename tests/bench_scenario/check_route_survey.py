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
#include <stdint.h>
#include "bench_scenario_route_survey.inc"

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

int main(void)
{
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

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_survey.c"
    exe = Path(work) / "route_survey"
    src.write_text(HARNESS, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("route survey policy passed")
