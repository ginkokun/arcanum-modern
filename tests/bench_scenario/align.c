/* The Python fixture supplies the production parser, planner, scroll deltas
 * and scenario tick. This supplies only camera, clock, and engine test doubles. */
typedef struct {
    uint64_t generation, requested, shown, incomplete, rejected, output, texture, pack, memory;
} BenchScenarioCounts;
typedef void SDL_Window;
typedef unsigned SDL_DisplayID;

static int64_t camera_x, camera_y;
static uint64_t clock_ns, presents, clock_jump_value;
static unsigned clock_calls, clock_jump_on;
static unsigned scroll_calls;
static bool focus_lost, input_seen, display_ok, can_scroll, scrolling;
static int move_style;
enum { NORMAL,
    RATE,
    BLOCK,
    PARTIAL,
    OVERSHOOT,
    RATE_WITH_MOVEMENT };

static bool scroll_bench_steps(ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS])
{
    const int scroll_speed_x = 20, scroll_speed_y = 10;
    enum { SCROLL_DIAG_X = 4,
        SCROLL_DIAG_Y = 2 };
    for (int direction = 0; direction < SCROLL_BENCH_DIRECTIONS; ++direction) {
        int dx = 0, dy = 0;
#include "scroll_delta.inc"
        steps[direction] = (ScrollBenchStep) { dx, dy };
    }
    return can_scroll;
}

static ScrollBenchResult scroll_bench_step(ScrollDirection direction, ScrollBenchStep step, ScrollBenchObservation* observation)
{
    *observation = (ScrollBenchObservation) { 0 };
    ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS];
    if (!scroll_bench_steps(steps) || steps[direction].x != step.x || steps[direction].y != step.y)
        return SCROLL_BENCH_UNAVAILABLE;
    ++scroll_calls;
    if (move_style == RATE || move_style == RATE_WITH_MOVEMENT) {
        if (move_style == RATE_WITH_MOVEMENT) ++camera_x;
        return SCROLL_BENCH_RATE_LIMITED;
    }
    scrolling = true;
    observation->branch = SCROLL_BENCH_NATIVE_UNLIMITED;
    observation->requested = step;
    if (move_style == NORMAL) {
        camera_x += step.x;
        camera_y += step.y;
    }
    if (move_style == PARTIAL) {
        camera_x += step.x ? step.x / 2 : 0;
        camera_y += step.y ? step.y / 2 : 0;
    }
    if (move_style == OVERSHOOT) camera_x += 4096;
    return SCROLL_BENCH_ATTEMPTED;
}

static void location_origin_get(int64_t* x, int64_t* y)
{
    *x = camera_x;
    *y = camera_y;
}
/* PLAN */
/* STATE */

static uint64_t scenario_now(void)
{
    if (++clock_calls == clock_jump_on) clock_ns = clock_jump_value;
    return clock_ns;
}
static bool bench_scenario_focus_lost(void) { return focus_lost; }
static bool bench_scenario_interrupted(void) { return input_seen; }
/* ENGINE GUARD */

static bool scenario_mode(void) { return display_ok; }
static bool intgame_mode_supports_scrolling(int mode)
{
    (void)mode;
    return can_scroll;
}
static int intgame_mode_get(void) { return 0; }
static bool modern_combat_input_blocked(void) { return false; }
static bool modern_follow_camera_active(void) { return false; }
static void scroll_stop(void) { scrolling = false; }

static void scroll_bench_start(int direction)
{
    ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS];
    assert(scroll_bench_steps(steps));
    ScrollBenchObservation observation;
    assert(scroll_bench_step((ScrollDirection)direction, steps[direction], &observation) == SCROLL_BENCH_ATTEMPTED);
}

static void scenario_sample(ScenarioSample* sample)
{
    ++presents;
    *sample = (ScenarioSample) {
        .graphics = { .generation = 2, .requested = presents, .shown = presents },
        .x = camera_x,
        .y = camera_y,
        .width = 1720,
        .height = 720,
        .zoom = 2,
        .scrolling = scrolling,
    };
}

static unsigned align_start, align_end;
static void scenario_emit_boundary(const char* phase, const char* step, const ScenarioSample* sample)
{
    if (strcmp(step, "align")) return;
    if (!strcmp(phase, "step_start")) ++align_start;
    if (!strcmp(phase, "step_end")) {
        assert(sample->x == 244272 && sample->y == -3487068 && !sample->scrolling);
        ++align_end;
    }
}
static void bench_scenario_inputs(uint64_t* keys, uint64_t* buttons)
{
    *keys = *buttons = 0;
}
/* ENGINE TICK */

static void camera(int x, int y)
{
    camera_x = x;
    camera_y = y;
    clock_ns = UINT64_C(1000000000);
    clock_calls = clock_jump_on = 0;
    focus_lost = input_seen = scrolling = false;
    can_scroll = display_ok = true;
    presents = scroll_calls = align_start = align_end = 0;
    move_style = NORMAL;
}

static void test_route(void)
{
    const int x = 242860, y = -3487680, tx = 244272, ty = -3487068;
    camera(x, y);
    ScenarioAlign a = { 0 };
    assert(!scenario_align_prepare(&a, x, y, tx, ty, clock_ns, UINT64_MAX));
    assert(a.count == 60 && scroll_calls == 0);
    bool done = false;
    for (unsigned i = 0; i < a.count; ++i) {
        assert(!scenario_align_tick(&a, camera_x, camera_y, clock_ns, &done));
        assert(done == (i + 1 == a.count));
        assert(camera_x >= x && camera_x <= tx && camera_y >= y && camera_y <= ty);
        clock_ns += UINT64_C(30000000);
    }
    assert(done && scroll_calls == 60 && camera_x == tx && camera_y == ty);
    free(a.route);

    a = (ScenarioAlign) { 0 };
    camera(x, y);
    assert(!strcmp(scenario_align_prepare(&a, x, y, x + 2, y, clock_ns, UINT64_MAX), "align_no_exact_route"));
    // These are lattice coordinates, but no route can move only 4px without
    // leaving the zero-height envelope.
    assert(!strcmp(scenario_align_prepare(&a, x, y, x + 4, y, clock_ns, UINT64_MAX), "align_no_exact_route"));
    assert(!strcmp(scenario_align_prepare(&a, x, y, x, y - 2049, clock_ns, UINT64_MAX), "align_distance_limit"));
    assert(!strcmp(scenario_align_prepare(&a, INT64_MIN, y, x, y, clock_ns, UINT64_MAX), "align_invalid_origin"));
    assert(!a.route && scroll_calls == 0);
    assert(!scenario_align_prepare(&a, x, y, x, y, clock_ns, UINT64_MAX));
    assert(!scenario_align_tick(&a, x, y, clock_ns, &done) && done && scroll_calls == 0);
}

static void test_planner_deadlines(void)
{
    // Single-axis 40px takes exactly two expansions. Its deadline reads
    // are: initial expansion, exhausted/found result, reverse count, route
    // fill, final publication check. The real 60-step route has more than
    // one expansion batch, so read 2 can interrupt its search in progress.
    const struct {
        int dx, dy;
        unsigned sample;
        uint64_t expires_after, total_after;
        const char* reason;
    } cases[] = {
        { 1412, 612, 2, SC_ALIGN_TIME_NS, UINT64_C(120000000000), "align_time_limit" },
        { 4, 0, 2, SC_ALIGN_TIME_NS, UINT64_C(120000000000), "align_time_limit" },
        { 4, 0, 2, UINT64_C(5000000000), UINT64_C(5000000000), "time_limit" },
        { 40, 0, 3, SC_ALIGN_TIME_NS, UINT64_C(120000000000), "align_time_limit" },
        { 40, 0, 4, UINT64_C(5000000000), UINT64_C(5000000000), "time_limit" },
        { 40, 0, 5, SC_ALIGN_TIME_NS, UINT64_C(120000000000), "align_time_limit" },
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        const int x = 242860, y = -3487680;
        camera(x, y);
        clock_jump_on = cases[i].sample;
        uint64_t start = clock_ns;
        clock_jump_value = start + cases[i].expires_after;
        ScenarioAlign a = { 0 };
        const char* error = scenario_align_prepare(&a, x, y, x + cases[i].dx, y + cases[i].dy,
            start, start + cases[i].total_after);
        assert(error && !strcmp(error, cases[i].reason));
        assert(clock_calls == clock_jump_on && !a.route && a.count == 0);
        assert(!scroll_calls && camera_x == x && camera_y == y);
    }
}

static void test_invalid(void)
{
    const int x = 100, y = 200;
    bool done = false;
    const char* expected[] = { NULL, NULL, "align_edge_blocked", "align_wrong_step",
        "align_overshoot", "align_camera_drift" };
    for (int style = RATE; style <= RATE_WITH_MOVEMENT; ++style) {
        camera(x, y);
        ScenarioAlign a = { 0 };
        assert(!scenario_align_prepare(&a, x, y, x + 20, y, clock_ns, UINT64_MAX));
        move_style = style;
        const char* error = scenario_align_tick(&a, x, y, clock_ns, &done);
        if (style == RATE) {
            assert(!error && !done && scroll_calls == 1 && a.next == 0);
            move_style = NORMAL;
            assert(!scenario_align_tick(&a, x, y, clock_ns + 1, &done) && done && scroll_calls == 2);
        } else {
            assert(error && !strcmp(error, expected[style]) && !done && a.next == 0);
        }
        assert((a.mismatch.route_step == 1) == (style == PARTIAL));
        if (style == PARTIAL) {
            assert(a.mismatch.direction == SCROLL_DIRECTION_LEFT);
            assert(a.mismatch.predicted.x == 20 && a.mismatch.observed.x == 10);
            char wire[SC_ALIGN_MISMATCH_RECEIPT_BYTES] = "";
            scenario_align_format_mismatch(&a, wire);
            assert(strstr(wire, "\"observed\":[10,0]") && strstr(wire, "\"requested\":[20,0]"));
        }
        free(a.route);
    }

    camera(x, y);
    ScenarioAlign a = { 0 };
    assert(!scenario_align_prepare(&a, x, y, x + 20, y, clock_ns, UINT64_MAX));
    assert(!strcmp(scenario_align_tick(&a, x + 1, y, clock_ns, &done), "align_camera_drift"));
    assert(!strcmp(scenario_align_tick(&a, x, y, clock_ns + SC_ALIGN_NO_PROGRESS_NS, &done), "align_no_progress"));
    assert(!strcmp(scenario_align_tick(&a, x, y, clock_ns + SC_ALIGN_TIME_NS, &done), "align_time_limit"));
    assert(!scroll_calls && !done);
    free(a.route);
}

static const char script[] = "load\nstill 3\nalign 244272 -3487068\nstill 10\npan -100 0\nend\n";

static void start_alignment(int x, int y)
{
    free(scenario.align.route);
    memset(&scenario, 0, sizeof(scenario));
    camera(x, y);
    assert(scenario_parse((const unsigned char*)script, strlen(script), &scenario.plan));
    scenario.deadline = clock_ns + UINT64_C(120000000000);
    scenario.menu_generation = 1;
    scenario.index = 2;
    scenario.started = true;
    scenario_sample(&scenario.base);
}

static void test_engine_tick(void)
{
    const int x = 242860, y = -3487680, tx = 244272, ty = -3487068;
    start_alignment(x, y);
    for (unsigned i = 0; scenario.index == 2 && i < 80; ++i) {
        assert(scenario_tick());
        clock_ns += UINT64_C(30000000);
        if (scenario.index == 2) assert(scenario.base.x == x && scenario.base.y == y);
    }
    assert(scenario.index == 3 && scenario.base.x == tx && scenario.base.y == ty);
    assert(align_start == 1 && align_end == 1 && !scrolling && scroll_calls == 60);
    assert(scenario_tick() && scenario.index == 3); // second still
    clock_ns += UINT64_C(10000000000);
    assert(scenario_tick() && scenario.index == 4);
    for (unsigned i = 0; scenario.index == 4 && i < 10; ++i) {
        assert(scenario_tick());
        clock_ns += UINT64_C(30000000);
    }
    assert(scenario.index == 5 && camera_x == tx - 100 && camera_y == ty);
    assert(!scenario_tick() && scenario.completed);

    start_alignment(tx, ty);
    can_scroll = false; // An already exact origin needs no scroll path.
    assert(scenario_tick() && scenario.index == 3 && align_end == 1 && scroll_calls == 0);
    ++camera_x;
    assert(!scenario_tick() && !strcmp(scenario.error, "align_camera_drift"));

    start_alignment(x, y);
    assert(scenario_tick() && scroll_calls == 1);
    focus_lost = true;
    assert(!scenario_tick() && !strcmp(scenario.error, "own_window_lost_focus") && scroll_calls == 1);
    start_alignment(x, y);
    input_seen = true;
    assert(!scenario_tick() && !strcmp(scenario.error, "unexpected_input_or_close") && scroll_calls == 0);
    start_alignment(x, y);
    display_ok = false;
    assert(!scenario_tick() && !strcmp(scenario.error, "window_mode_changed") && scroll_calls == 0);

    // Three pre-planner reads, then the initial and second BFS batches.
    start_alignment(x, y);
    clock_jump_on = 5;
    clock_jump_value = clock_ns + SC_ALIGN_TIME_NS;
    assert(!scenario_tick() && !strcmp(scenario.error, "align_time_limit"));
    assert(!scroll_calls && !scenario.align.route && scenario.align.count == 0);

    // Check both clocks in the production tick, before any further movement.
    start_alignment(x, y);
    assert(scenario_tick() && scroll_calls == 1);
    clock_ns = scenario.align.start + SC_ALIGN_TIME_NS;
    assert(!scenario_tick() && !strcmp(scenario.error, "align_time_limit") && scroll_calls == 1);

    start_alignment(x, y);
    clock_ns = scenario.deadline;
    assert(!scenario_tick() && !strcmp(scenario.error, "time_limit") && scroll_calls == 0);
    free(scenario.align.route);
}

static void test_diagnostic_plan(void)
{
    static const char good[] = "load\nstill 3\nalign 244272 -3487068\nend\n";
    static const char no_still[] = "load\nalign 244272 -3487068\nend\n";
    static const char late_align[] = "load\nstill 3\nstill 10\nalign 244272 -3487068\nend\n";
    assert(!scenario_parse((const unsigned char*)no_still, strlen(no_still), &scenario.plan));
    assert(!scenario_parse((const unsigned char*)late_align, strlen(late_align), &scenario.plan));
    start_alignment(242860, -3487680);
    assert(scenario_parse((const unsigned char*)good, strlen(good), &scenario.plan));
    assert(scenario.plan.count == 4 && scenario.plan.steps[3].op == SC_END);
    scenario.enabled = true;
    scenario.index = 1; // Loaded game state is a test double; still/align/end are native.
    assert(scenario_tick());
    clock_ns += UINT64_C(3000000000);
    assert(scenario_tick() && scenario.index == 2);
    for (unsigned i = 0; scenario.index == 2 && i < 80; ++i) {
        assert(scenario_tick());
        clock_ns += UINT64_C(30000000);
    }
    assert(scenario.index == 3 && align_end == 1 && scroll_calls == 60);
    assert(!scenario_tick() && scenario.completed && !scenario.error);
    assert(scenario_exit() == EXIT_SUCCESS);
}

static void test_architect_prediction(void)
{
    const int x = 242860, y = -3487680, tx = 244272, ty = -3487068;
    const int offsets[] = { 0, 40, -40 };
    const unsigned expected[][3] = { { 15, 13, 17 }, { 18, 17, 20 }, { 22, 20, 23 },
        { 25, 23, 27 }, { 28, 27, 30 }, { 32, 30, 33 }, { 35, 33, 37 }, { 38, 37, 40 },
        { 42, 40, 43 }, { 45, 43, 47 } };
    camera(x, y);
    ScenarioAlign a = { 0 };
    assert(!scenario_align_prepare(&a, x, y, tx, ty, clock_ns, UINT64_MAX));
    assert(a.count == 60 && scroll_calls == 0);
    for (unsigned i = 0; i < a.count; ++i)
        assert(a.route[i] == (i < 7 ? SCROLL_DIRECTION_LEFT : i == 8 ? SCROLL_DIRECTION_DOWN_LEFT
                                                                     : SCROLL_DIRECTION_UP_LEFT));
    printf("{\"production_alignment_route\":[[6,7],[7,1],[5,1],[7,51]],\"anchor_x_offsets\":[0,40,-40],\"table\":[");
    for (int d = 4; d <= 13; ++d) {
        printf("%s[%d", d == 4 ? "" : ",", d);
        for (unsigned j = 0; j < sizeof(offsets) / sizeof(*offsets); ++j) {
            unsigned first = 0;
            int dx = 0, dy = 0;
            for (unsigned i = 0; i < a.count; ++i) {
                ScrollBenchStep step = a.steps[a.route[i]];
                dx += step.x;
                dy += step.y;
                // Hypothesis: the selected anchor was centred at load except
                // for this horizontal offset; no heading-toward exception.
                assert(abs(dy) < 40 * d);
                if (abs(dx + offsets[j]) >= 80 * d) {
                    assert(a.route[i] == SCROLL_DIRECTION_UP_LEFT && step.x == 24 && step.y == 12);
                    first = i + 1;
                    break;
                }
            }
            if (first != expected[d - 4][j])
                fprintf(stderr, "production planner prediction differs: distance=%d anchor_x=%d got=%u expected=%u\n",
                    d, offsets[j], first, expected[d - 4][j]);
            assert(first == expected[d - 4][j]);
            printf(",%u", first);
        }
        printf("]");
    }
    puts("],\"game_launched\":false}");
    free(a.route);
}

int main(void)
{
    test_route();
    test_planner_deadlines();
    test_invalid();
    test_engine_tick();
    test_diagnostic_plan();
    test_architect_prediction();
    puts("{\"native_alignment_fixture\":\"pass\",\"example_moves\":60,\"game_launched\":false}");
}
