/* Compile as part of the existing bench scenario translation unit, after
 * its fixture helpers. Deliberately no native environment or CLI dispatch. */
#ifdef ARC_BENCH_SCENARIO_LINUX
#include <limits.h>

#include "game/sector.h"
#include "game/skill.h"

#include "bench_scenario_route_survey.inc"

#include "bench_scenario_route_window.inc"

#include "bench_scenario_route_hero.inc"

#include "bench_scenario_route_camera.inc"

#include "bench_scenario_route_gate.inc"

#include "bench_scenario_route_guard.inc"

#include "bench_scenario_route_native.inc"

#include "bench_scenario_route_census.inc"

#include "bench_scenario_route_compose.inc"

#include "bench_scenario_route_walk.inc"

#include "bench_scenario_route_entry.inc"
#endif
