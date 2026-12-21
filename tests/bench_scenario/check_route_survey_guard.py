"""Synchronous no-tick survey proof with authored resident and I/O doubles."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
source = (ROOT / "source/src/game/object.c").read_text(encoding="utf-8")
hook = source.split("#ifdef ARC_BENCH_SCENARIO_LINUX\nstatic _Thread_local bool object_bench_survey_active;", 1
                   )[1].split("#endif", 1)[0]
hook = "static _Thread_local bool object_bench_survey_active;" + hook
assert """bool object_script_execute(int64_t triggerer_obj, int64_t attachee_obj, int64_t extra_obj, int attachment_point, int line)
{
#ifdef ARC_BENCH_SCENARIO_LINUX
    object_bench_survey_observe();
#endif""" in source

SETUP = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
/* Minimal numeric output contract; the full pure selector has its own fixture. */
typedef enum { ROUTE_SURVEY_NONE, ROUTE_SURVEY_HERO_CONCEALED, ROUTE_SURVEY_SELECTED,
    ROUTE_SURVEY_INVALID } RouteSurveyStatus;
typedef struct { RouteSurveyStatus status; unsigned steps; } RouteSurveyResult;
#include "bench_scenario_route_guard.inc"
enum { BASIC_SKILL_PROWLING = 12 };
static bool concealed;
static int training;
static unsigned concealment_reads, training_reads;
static bool critter_is_concealed(int64_t hero)
{
    assert(hero == 11);
    ++concealment_reads;
    return concealed;
}
static int basic_skill_training_get(int64_t hero, int skill)
{
    assert(hero == 11 && skill == BASIC_SKILL_PROWLING);
    ++training_reads;
    return training;
}
#include "bench_scenario_route_hero.inc"
"""
TEST = r"""
typedef struct {
    RouteSurveySnapshot now;
    bool door_call, sector_load, evict, write, replace_id, swap_order, bad_snapshot, cache_and_log;
    unsigned surveys, snapshots, orders_after_guard, cache_updates, logs;
} Authored;

static bool begin(void* context)
{
    (void)context;
    return object_bench_survey_begin();
}
static bool finish(uint64_t* calls, void* context)
{
    (void)context;
    return object_bench_survey_end(calls);
}
static bool snapshot(RouteSurveySnapshot* out, void* context)
{
    Authored* authored = context;
    ++authored->snapshots;
    *out = authored->now;
    return !authored->bad_snapshot;
}
static RouteSurveyResult survey(void* context)
{
    Authored* authored = context;
    ++authored->surveys;
    if (authored->door_call) object_bench_survey_observe(); /* Actual central object adapter. */
    if (authored->sector_load) ++authored->now.counters[0];
    if (authored->evict) ++authored->now.counters[1];
    if (authored->write) ++authored->now.counters[2];
    if (authored->replace_id) authored->now.ids[1] = 17;
    if (authored->swap_order) {
        const int64_t saved = authored->now.ids[0];
        authored->now.ids[0] = authored->now.ids[1];
        authored->now.ids[1] = saved;
    }
    if (authored->cache_and_log) {
        ++authored->cache_updates;
        ++authored->logs;
    }
    return (RouteSurveyResult){.status = ROUTE_SURVEY_SELECTED, .steps = 1};
}
static bool hero_concealed(void* context)
{
    (void)context;
    return route_survey_hero_concealed(11);
}
static RouteSurveyGuardResult run(Authored* authored)
{
    RouteSurveyGuard guard = {snapshot, begin, finish, hero_concealed, survey, authored};
    const RouteSurveyGuardResult result = route_survey_guard_step(&guard);
    if (!result.stop && result.survey.status == ROUTE_SURVEY_SELECTED) ++authored->orders_after_guard;
    return result;
}
static void assert_stopped(Authored authored, unsigned surveys)
{
    const RouteSurveyGuardResult result = run(&authored);
    assert(result.stop && strcmp(result.stop, "route_survey_not_read_only") == 0);
    assert(result.survey.status == ROUTE_SURVEY_INVALID && result.survey.steps == 0);
    assert(authored.orders_after_guard == 0 && authored.surveys == surveys);
    assert(authored.snapshots == surveys + 1);
    /* The synchronous bracket must close on every stopped path. */
    assert(!object_bench_survey_active);
}
int main(void)
{
    const RouteSurveySnapshot good = {.ids = {2, 8}, .count = 2, .counters = {5, 6, 8}};
    assert_stopped((Authored){.now = good, .door_call = true}, 1);
    assert_stopped((Authored){.now = good, .sector_load = true}, 1);
    assert_stopped((Authored){.now = good, .evict = true}, 1);
    assert_stopped((Authored){.now = good, .write = true}, 1);
    assert_stopped((Authored){.now = good, .replace_id = true}, 1);
    assert_stopped((Authored){.now = good, .bad_snapshot = true}, 0);
    assert_stopped((Authored){.now = {.ids = {2, 2}, .count = 2}}, 0);
    assert_stopped((Authored){.now = {.count = ROUTE_SURVEY_RESIDENT_CAP + 1}}, 0);

    Authored authored = {.now = good, .cache_and_log = true, .swap_order = true};
    assert(!run(&authored).stop && authored.orders_after_guard == 1 && authored.surveys == 1);
    assert(authored.snapshots == 2 && authored.cache_updates == 1 && authored.logs == 1);
    assert(!object_bench_survey_active);
    assert(training_reads == 0 && concealment_reads > 0);

    concealed = true;
    training = 0;
    authored = (Authored){.now = good};
    RouteSurveyGuardResult no_order = run(&authored);
    assert(!no_order.stop && no_order.survey.status == ROUTE_SURVEY_HERO_CONCEALED);
    assert(!strcmp(ROUTE_SURVEY_HERO_CONCEALED_REASON, "route_survey_hero_concealed"));
    assert(authored.surveys == 0 && authored.orders_after_guard == 0 && training_reads == 1);
    assert(authored.snapshots == 2 && !object_bench_survey_active);
    training = 1;
    authored = (Authored){.now = good};
    assert(!run(&authored).stop && authored.surveys == 1 && authored.orders_after_guard == 1);
    assert(training_reads == 2);
    concealed = false;

    uint64_t calls = 0;
    object_bench_survey_observe();
    assert(object_bench_survey_begin() && !object_bench_survey_begin());
    object_bench_survey_observe();
    assert(object_bench_survey_end(&calls) && calls == 1);
    assert(!object_bench_survey_end(&calls));
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_survey_guard.c"
    exe = Path(work) / "route_survey_guard"
    src.write_text(SETUP + hook + TEST, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-I", ROOT / "source/src", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("synchronous survey guard rejects script calls/sector mutations; ordinary cache/log doubles allowed")
