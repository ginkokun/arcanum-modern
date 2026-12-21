"""Compare the camera proof against native align preparation, without scrolling."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
source = (ROOT / "source/src/bench_scenario_align.inc").read_text(encoding="utf-8")
align = source.split("static const char* scenario_align_tick(", 1)[0]
window = (ROOT / "source/src/bench_scenario_route_window.inc").read_text(encoding="utf-8")
projection = "static void route_survey_centered_origin(" + window.split(
    "static void route_survey_centered_origin(", 1
)[1].split("static bool route_walk_sector_delta(", 1)[0]

SETUP = r"""
#include <assert.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef struct { int32_t x, y; } RouteSurveyTile;

typedef enum {
    SCROLL_DIRECTION_UP, SCROLL_DIRECTION_UP_RIGHT, SCROLL_DIRECTION_RIGHT,
    SCROLL_DIRECTION_DOWN_RIGHT, SCROLL_DIRECTION_DOWN, SCROLL_DIRECTION_DOWN_LEFT,
    SCROLL_DIRECTION_LEFT, SCROLL_DIRECTION_UP_LEFT,
} ScrollDirection;
enum { SCROLL_BENCH_DIRECTIONS = 8, SCROLL_DIAG_X = 4, SCROLL_DIAG_Y = 2 };
typedef struct { int x, y; } ScrollBenchStep;
typedef int ScrollBenchObservation;
static uint64_t scenario_now(void) { return 10000; }
static bool scroll_available = true;
static int scroll_speed_x = 20;
static bool scroll_bench_steps(ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS])
{
    const int scroll_speed_y = 10;
    for (int direction = 0; direction < SCROLL_BENCH_DIRECTIONS; ++direction) {
        int dx = 0, dy = 0;
#include "scroll_delta.inc"
        steps[direction] = (ScrollBenchStep){dx, dy};
    }
    return scroll_available;
}
"""
TEST = r"""
#include "bench_scenario_route_camera.inc"
int main(void)
{
    const RouteSurveyCameraFacts nominal = {.width = 1720, .height = 720, .distance = 13,
        .limit_x = 100000, .limit_y = 100000, .loaded_x = 242860, .loaded_y = -3487680,
        .seed = {90226, 84176}};
    const RouteSurveyTile target = {90228, 84144};
    assert(route_survey_camera_prove(&nominal, target, 10000, 10100));
    assert(!route_survey_camera_prove(&nominal, target, 10000, 10000));
    RouteSurveyCameraFacts invalid = nominal;
    ++invalid.loaded_x;
    assert(!route_survey_camera_prove(&invalid, target, 10000, 10100));
    invalid = nominal;
    invalid.limit_x = 90229; /* Target is in map, viewport corner is not. */
    assert(!route_survey_camera_prove(&invalid, target, 10000, 10100));

    invalid = nominal;
    invalid.distance = 1;
    assert(!route_survey_camera_prove(&invalid, target, 10000, 10100)); /* Tight vertical limit. */
    invalid.distance = 4;
    assert(route_survey_camera_prove(&invalid, target, 10000, 10100));

    scroll_available = false;
    assert(!route_survey_camera_prove(&nominal, target, 10000, 10100));
    scroll_available = true;
    scroll_speed_x = 24;
    assert(!route_survey_camera_prove(&nominal, target, 10000, 10100));
    return 0;
}
"""

with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "route_camera.c"
    exe = Path(work) / "route_camera"
    src.write_text(SETUP + align + projection + TEST, encoding="ascii")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-I", ROOT / "source/src", "-I", ROOT / "source/src/game", src, "-o", exe], check=True,
    )
    subprocess.run([exe], check=True)
print("hypothetical camera checked with native align preparation and no scroll execution")
