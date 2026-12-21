/* Appended only to the independently compiled dispatcher fixture. These
 * authored callback labels are not native game or provider wire events. */
static void sample(const char* label)
{
    printf("CALL %s %" PRIu64 " %" PRId64 " %" PRId64 "\n",
        label, clock_value, (int64_t)LOCATION_GET_X(state.tile), (int64_t)LOCATION_GET_Y(state.tile));
}

static void trial(const char* label, RouteSurveyStatus choice, unsigned fault)
{
    printf("TEST %s\n", label);
    prepare();
    start();
    printf("CALL init %" PRIu64 " 0 0\n", scenario.started_at);
    assert(scenario.route.loaded_at == clock_value);
    sample("load");
    surveyed = choice;
    clock_value += FIXTURE_STILL_NS - 1;
    assert(scenario_tick() && !surveys && !orders);
    ++clock_value;
    sample("still");
    assert(scenario_tick() && surveys == 1);
    if (choice == ROUTE_SURVEY_SELECTED) {
        assert(orders == 1 && scenario.route.order_issued && scenario.route.walk.phase_at == clock_value);
        sample("selected");
        sample("order");
        goal(AG_MOVE_TO_TILE);
        if (fault == 1) {
            clock_value += FIXTURE_WALK_NS;
            assert(!scenario_tick() && !strcmp(scenario.error, "route_survey_walk_timeout"));
        } else if (fault == 2) {
            focus_lost = true;
            auto_requested = true;
            assert(!scenario_tick() && !strcmp(scenario.error, "own_window_lost_focus"));
        } else {
            ++clock_value;
            state.tile = LOCATION_MAKE(INT64_C(90228), INT64_C(84143));
            assert(scenario_tick());
            sample("progress");
            ++clock_value;
            state.tile = LOCATION_MAKE(INT64_C(90229), INT64_C(84143));
            sample("progress");
            has_goal = false;
            /* The walk packet emitted by the actual tick is held until the
             * separately sampled semantic arrival is available to the adapter. */
            assert(scenario_tick() && !state.offset_x && !state.offset_y
                && scenario.route.walk.phase == SURVEY_WALK_FINAL_STILL);
            sample("arrival");
        }
    } else {
        assert(!orders && scenario.route.walk.phase == SURVEY_WALK_FINAL_STILL);
        sample(choice == ROUTE_SURVEY_NONE ? "none" : "concealed");
    }
    if (fault == 1 || fault == 2) {
        sample(fault == 1 ? "walk_timeout" : "ready_stop");
    } else if (fault == 3) {
        clock_value = scenario.deadline;
        assert(!scenario_tick() && !scenario.completed && !strcmp(scenario.error, "time_limit"));
        sample("deadline_stop");
    } else {
        clock_value += FIXTURE_STILL_NS - 1;
        assert(scenario_tick() && !scenario.completed);
        ++clock_value;
        assert(!scenario_tick() && scenario.completed);
        sample("still");
    }
    sample("end");
    scenario_route_teardown();
    scenario_route_teardown();
    const int status = scenario_exit();
    assert((status == EXIT_SUCCESS) == !fault);
    assert(!observer_active && !old_dispatch);
    printf("STATUS %d\n", status);
}

#include "bench_scenario_route_gate.inc"

typedef enum {
    CALLBACK_DEFAULT,
    CALLBACK_NOT_RESIDENT,
    CALLBACK_DOOR,
    CALLBACK_CAMERA,
    CALLBACK_CONCEALED,
    CALLBACK_LOAD_ATTEMPT,
    CALLBACK_SCRIPT_CALL,
} CallbackGate;

static CallbackGate callback_gate;
static unsigned callback_previews, callback_snapshots, callback_census;
static bool callback_bracket;

static bool callback_snapshot(RouteSurveySnapshot* s, void* context)
{
    (void)context;
    assert(callback_bracket && callback_snapshots < 2);
    *s = (RouteSurveySnapshot) { .count = 1, .ids = { 2 }, .counters = { callback_snapshots++ && callback_gate == CALLBACK_LOAD_ATTEMPT, 0, 0 } };
    return true;
}

static bool callback_script_begin(void* context)
{
    (void)context;
    assert(!callback_bracket && !observer_active);
    callback_bracket = true;
    return true;
}

static bool callback_script_end(uint64_t* calls, void* context)
{
    (void)context;
    assert(callback_bracket);
    callback_bracket = false;
    *calls = callback_gate == CALLBACK_SCRIPT_CALL;
    return true;
}

static bool callback_concealed(void* context)
{
    (void)context;
    assert(callback_bracket);
    return callback_gate == CALLBACK_CONCEALED;
}

static bool callback_resident(int64_t x, int64_t y, void* context)
{
    (void)x;
    (void)y;
    (void)context;
    assert(callback_bracket);
    return callback_gate != CALLBACK_NOT_RESIDENT;
}

static bool callback_doors(RouteSurveyBox box, void* context)
{
    (void)box;
    (void)context;
    assert(callback_bracket && callback_gate != CALLBACK_NOT_RESIDENT);
    return callback_gate != CALLBACK_DOOR;
}

static bool callback_camera(RouteSurveyTile tile, void* context)
{
    (void)tile;
    (void)context;
    assert(callback_bracket && callback_gate != CALLBACK_DOOR);
    return callback_gate != CALLBACK_CAMERA;
}

static RouteSurveyPreview callback_preview(RouteSurveyTile target,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, int* width, int* height, void* context)
{
    assert(callback_bracket && !observer_active);
    assert(callback_gate == CALLBACK_LOAD_ATTEMPT || callback_gate == CALLBACK_SCRIPT_CALL);
    ++callback_previews;
    const RouteSurveyWindow* window = context;
    RouteSurveyTile here = { 90226, 84176 };
    while (route_survey_distance(here, target)) {
        here.x += (target.x > here.x) - (target.x < here.x);
        here.y += (target.y > here.y) - (target.y < here.y);
        assert(*count < ROUTE_SURVEY_PATH_LIMIT);
        steps[(*count)++] = here;
    }
    *width = window->width;
    *height = window->height;
    return ROUTE_SURVEY_COMPLETE_PATH;
}

static RouteSurveyResult callback_survey_candidate(void* context)
{
    (void)context;
    ++callback_census;
    const RouteSurveyTile from = { 90226, 84176 }, target = { 90229, 84143 };
    RouteSurveyWindow window;
    assert(route_survey_window(from, target, ROUTE_SURVEY_PATH_LIMIT, &window));
    const RouteSurveyCallbacks callbacks = { .resident = callback_resident, .doors = callback_doors, .camera = callback_camera, .preview = callback_preview, .context = &window };
    unsigned steps = 0;
    RouteSurveyReasons reasons = { 0 };
    const RouteSurveyProof proof = route_survey_candidate_proof(
        from, target, window, NULL, 0, &callbacks, &reasons, &steps);
    assert(reasons.not_resident == (callback_gate == CALLBACK_NOT_RESIDENT));
    assert(reasons.door_script_possible == (callback_gate == CALLBACK_DOOR));
    assert(reasons.camera_unproven == (callback_gate == CALLBACK_CAMERA));
    if (callback_gate <= CALLBACK_CAMERA) {
        assert(proof == ROUTE_GATE_EXCLUDED && !steps && !callback_previews);
        return (RouteSurveyResult) { .status = ROUTE_SURVEY_NONE };
    }
    assert(proof == ROUTE_GATE_ADMITTED && steps == 33);
    return (RouteSurveyResult) { .status = ROUTE_SURVEY_SELECTED, .target = target, .steps = steps, .previews = 1 };
}

static bool callback_survey(RouteSurveyGuardResult* result)
{
    if (callback_gate == CALLBACK_DEFAULT) return false;
    const RouteSurveyGuard guard = { .snapshot = callback_snapshot, .script_begin = callback_script_begin, .script_end = callback_script_end, .hero_concealed = callback_concealed, .survey = callback_survey_candidate };
    *result = route_survey_guard_step(&guard);
    return true;
}

static void denied_dispatchers(void)
{
    for (CallbackGate kind = CALLBACK_NOT_RESIDENT; kind <= CALLBACK_SCRIPT_CALL; ++kind) {
        prepare();
        callback_gate = kind;
        callback_previews = callback_snapshots = callback_census = 0;
        start();
        clock_value += FIXTURE_STILL_NS;
        const bool closed = kind >= CALLBACK_LOAD_ATTEMPT;
        assert(scenario_tick() == !closed);
        assert(!callback_bracket && callback_snapshots == 2 && callback_previews == closed);
        assert(callback_census == (kind != CALLBACK_CONCEALED));
        if (closed) {
            assert(!strcmp(scenario.error, "route_survey_not_read_only"));
            assert(!scenario_tick() && callback_snapshots == 2);
        } else {
            const char* outcome = kind == CALLBACK_CONCEALED ? "route_survey_hero_concealed" : "route_survey_no_candidate";
            assert(!strcmp(scenario.route.walk.outcome, outcome));
            clock_value += FIXTURE_STILL_NS;
            assert(!scenario_tick() && scenario.completed);
        }
        assert(!orders && !scenario.route.order_issued && !scenario.route.observation_present && !observer_active);
    }
    callback_gate = CALLBACK_DEFAULT;
}

int main(void)
{
    puts("TEST guard_drill");
    denied_dispatchers();
    puts("GUARD six blocked selections");
    trial("A", ROUTE_SURVEY_SELECTED, 0);
    trial("none", ROUTE_SURVEY_NONE, 0);
    trial("concealed", ROUTE_SURVEY_HERO_CONCEALED, 0);
    trial("timeout", ROUTE_SURVEY_SELECTED, 1);
    trial("ready", ROUTE_SURVEY_SELECTED, 2);
    trial("deadline", ROUTE_SURVEY_NONE, 3);
    return EXIT_SUCCESS;
}
