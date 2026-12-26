#ifdef ARC_BENCH_SCENARIO_LINUX
#include "../../shared/world_updates_codec.h"
#include "bench_scenario_align.inc"
#include "bench_scenario_crash.inc"
#include "bench_scenario_parse.inc"
#include "game/modern_save_directory.h"
#include "game/modern_world_updates.h"
#include "game/obj_pool.h"
#include "game/tile.h"
#include "ui/follower_ui.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <sys/stat.h>
#include <time.h>

static bool scenario_ok(void);
static bool scenario_mode(void);
static uint64_t scenario_now(void);

#include "bench_scenario_fixture.inc"
#include "bench_scenario_route_control.inc"
#include "bench_scenario_route_probe.inc"
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
#include "bench_scenario_route_private.inc"
#endif

typedef struct {
    BenchScenarioCounts graphics;
    int64_t x, y;
    int width, height;
    float zoom;
    bool scrolling;
} ScenarioSample;

static struct {
    ScenarioPlan plan;
    bool enabled, load_started, started, completed, phase_active, fixture_build, route_probe, route_control;
    const char* error;
    char sha[65];
    uint64_t started_at, deadline, until, menu_generation;
    unsigned index;
    ScenarioSample before, base;
#ifdef ARC_HD_SLICE
    bool f1, f1_off;
    BenchF1Snapshot f1_hold_start;
    FixtureState f1_stationary;
#endif
    ScenarioAlign align;
    FixtureBuild fixture;
    RouteProbe probe;
    RouteControl control;
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    bool route_harness;
    bool route_harness_teardown;
    RouteSurveyEntry route;
#endif
    char fixture_token[65];
    SDL_Window* window;
    SDL_DisplayID display;
    float hz;
} scenario;

// This clock survives SDL initialization and teardown.
static uint64_t scenario_now(void)
{
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time) != 0) return 0;
    return (uint64_t)time.tv_sec * UINT64_C(1000000000) + (uint64_t)time.tv_nsec;
}

static bool scenario_file(const char* path)
{
    // Do not block on a FIFO or follow a replaced last path component.
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return false;
    struct stat status;
    unsigned char bytes[SC_MAX_BYTES + 1], digest[32];
    size_t size = 0;
    if (fstat(fd, &status) != 0 || !S_ISREG(status.st_mode) || status.st_size < 1 || status.st_size > SC_MAX_BYTES) {
        close(fd);
        return false;
    }
    while (size < sizeof(bytes)) {
        ssize_t count = read(fd, bytes + size, sizeof(bytes) - size);
        if (count < 0) {
            close(fd);
            return false;
        }
        if (!count) break;
        size += (size_t)count;
    }
    close(fd);
    if ((off_t)size != status.st_size) return false;
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    bool parsed = scenario.route_harness ? route_survey_entry_parse(bytes, size, &scenario.plan) :
#else
    bool parsed =
#endif
        scenario.fixture_build   ? scenario_fixture_parse(bytes, size, &scenario.plan)
        : scenario.route_probe           ? scenario_route_probe_parse(bytes, size, &scenario.plan)
        : scenario.route_control         ? scenario_route_control_parse(bytes, size, &scenario.plan, &scenario.control.hold_ns)
                                         : scenario_parse(bytes, size, &scenario.plan);
    if (!parsed) return false;
    rw_sha256(bytes, size, digest);
    for (size_t i = 0; i < sizeof(digest); ++i)
        snprintf(scenario.sha + i * 2, 3, "%02x", (unsigned)digest[i]);
    return true;
}

static bool scenario_fixture(void)
{
    struct stat marker, copy;
    // The existing isolated driver overlays a receipted test installation
    // and exposes only the copied save tree at /private/modules.
    return lstat(".ard-test-install", &marker) == 0 && S_ISREG(marker.st_mode) && marker.st_size > 0
        && lstat("modern-ui/tutorial/dismissed-v1", &marker) == 0 && S_ISREG(marker.st_mode)
        && lstat("/private/modules", &copy) == 0 && S_ISDIR(copy.st_mode);
}

static bool scenario_before_load(void);

static bool scenario_begin(int argc, char** argv)
{
    const char* path = getenv("ARC_BENCH_SCENARIO");
    const char* fixture_mode = getenv("ARC_BENCH_FIXTURE_BUILD");
    const char* probe_mode = getenv("ARC_BENCH_ROUTE_PROBE");
    const char* control_mode = getenv("ARC_BENCH_ROUTE_CONTROL");
#ifdef ARC_HD_SLICE
    const char* f1_mode = getenv("ARC_BENCH_F1");
    const char* f1_bench = f1_mode ? getenv("ARC_BENCH") : NULL;
    scenario.f1 = f1_mode != NULL;
#endif
    const char* fixture_map = (fixture_mode || probe_mode || control_mode) ? getenv("ARC_BENCH_FIXTURE_SEED_MAP") : NULL;
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    scenario.route_harness = scenario_test_route_select();
    if (scenario.route_harness) fixture_map = getenv("ARC_BENCH_FIXTURE_SEED_MAP");
    if (!scenario.route_harness)
#endif
#ifdef ARC_HD_SLICE
        if (!scenario.f1)
#endif
            if (!path && !fixture_mode && !probe_mode && !control_mode) return true;
    scenario.enabled = true;
    scenario.fixture_build = fixture_mode != NULL;
    scenario.route_probe = probe_mode != NULL;
    scenario.route_control = control_mode != NULL;
    uint64_t start = scenario_now();
    scenario.started_at = start;
    scenario.deadline = start + UINT64_C(120000000000);
    if (!start)
        scenario.error = "monotonic_clock_unavailable";
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    else if (scenario.route_harness
        && (fixture_mode || probe_mode || control_mode || !path || strcmp(path, "/run/bench-scenario")
            || getenv("ARC_BENCH_FIXTURE_TOKEN") || !fixture_map
            || !scenario_number(&fixture_map, &scenario.probe.expected_map) || *fixture_map
            || scenario.probe.expected_map <= 0))
        scenario.error = "route_harness_owned_entry_required";
#endif
#ifdef ARC_HD_SLICE
    else if (scenario.f1 && (strcmp(f1_mode, "1") || !f1_bench || strcmp(f1_bench, "1") || fixture_mode || probe_mode || control_mode
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
                 || scenario.route_harness
#endif
                 || !path || strcmp(path, "/run/bench-scenario")))
        scenario.error = "f1_requires_separate_stationary_entry";
#endif
    else if (scenario.route_control
        && (scenario.route_probe || scenario.fixture_build || strcmp(control_mode, "1") || !path
            || strcmp(path, "/run/bench-scenario") || getenv("ARC_BENCH_FIXTURE_TOKEN") || !fixture_map
            || !scenario_number(&fixture_map, &scenario.probe.expected_map) || *fixture_map
            || scenario.probe.expected_map <= 0))
        scenario.error = "route_control_owned_entry_required";
    else if (scenario.route_probe
        && (scenario.fixture_build || strcmp(probe_mode, "1") || !path || strcmp(path, "/run/bench-scenario")
            || getenv("ARC_BENCH_FIXTURE_TOKEN") || !fixture_map
            || !scenario_number(&fixture_map, &scenario.probe.expected_map) || *fixture_map
            || scenario.probe.expected_map <= 0))
        scenario.error = "route_probe_owned_entry_required";
    else if (scenario.fixture_build
        && (strcmp(fixture_mode, "1") != 0 || !path || strcmp(path, "/run/bench-scenario") != 0
            || !fixture_parse_token(getenv("ARC_BENCH_FIXTURE_TOKEN")) || !fixture_map
            || !scenario_number(&fixture_map, &scenario.fixture.expected_map) || *fixture_map
            || scenario.fixture.expected_map <= 0))
        scenario.error = "fixture_owned_entry_required";
    else if (!scenario_file(path))
        scenario.error = "invalid_scenario_file";
#ifdef ARC_HD_SLICE
    else if (scenario.f1 && (scenario.plan.count != 3 || scenario.plan.steps[0].op != SC_LOAD || scenario.plan.steps[1].op != SC_STILL || scenario.plan.steps[2].op != SC_END))
        scenario.error = "f1_requires_load_still_end";
#endif
    else if (argc != 2 || strcmp(argv[1], "--renaissance-launcher") != 0)
        scenario.error = "scenario_requires_only_launcher_flag";
    else if (getenv("ARC_BENCH_X11_ESCAPE")
        || (getenv("SDL_EVENT_LOGGING") && strcmp(getenv("SDL_EVENT_LOGGING"), "0") != 0))
        scenario.error = "input_payload_logging_not_allowed";
    else if (!scenario_fixture())
        scenario.error = "isolated_fixture_marker_required";
    else {
        if (scenario.fixture_build)
            memcpy(scenario.fixture_token, getenv("ARC_BENCH_FIXTURE_TOKEN"), sizeof(scenario.fixture_token));
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
        if (scenario.route_harness) {
            if (!scenario_crash_install()) {
                scenario.error = "route_harness_crash_report_unavailable";
                return false;
            }
            modern_autosave_bench_fixture_arm();
        }
#endif
        if ((scenario.route_probe || scenario.route_control) && !scenario_crash_install()) {
            scenario.error = scenario.route_control ? "route_control_crash_report_unavailable" : "route_probe_crash_report_unavailable";
            return false;
        }
        if (scenario.fixture_build || scenario.route_probe || scenario.route_control)
            modern_autosave_bench_fixture_arm();
#ifdef ARC_HD_SLICE
        if (scenario.f1) {
            modern_autosave_bench_fixture_arm();
            const char* ambient = getenv("ARC_HD_AMBIENT");
            if (ambient && strcmp(ambient, "0") && strcmp(ambient, "1")) {
                scenario.error = "f1_ambient_setting_invalid";
                return false;
            }
            scenario.f1_off = !ambient || strcmp(ambient, "1");
            bench_f1_enable();
        }
#endif
        bench_scenario_arm(scenario_before_load);
    }
    return !scenario.error;
}

static bool scenario_ok(void)
{
    uint64_t now = scenario_now();
    if (bench_scenario_focus_lost())
        scenario.error = "own_window_lost_focus";
    else if (bench_scenario_interrupted())
        scenario.error = "unexpected_input_or_close";
    else if ((scenario.fixture_build || scenario.route_probe || scenario.route_control)
        && modern_autosave_bench_fixture_requested() && !scenario.error)
        scenario.error = scenario.fixture_build ? "fixture_autosave_requested" : "route_probe_autosave_requested";
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    else if (scenario.route_harness && !scenario.error && modern_autosave_bench_fixture_requested())
        scenario.error = "route_probe_autosave_requested";
#endif
#ifdef ARC_HD_SLICE
    else if (scenario.f1 && !scenario.error && modern_autosave_bench_fixture_requested())
        scenario.error = "f1_autosave_requested";
#endif
    else if ((!now || now >= scenario.deadline) && !scenario.error)
        scenario.error = "time_limit";
    return !scenario.error;
}

static void scenario_emit_boundary(const char* phase, const char* step, const ScenarioSample* sample)
{
    const BenchScenarioCounts* w = &sample->graphics;
    printf("ARC_SCENARIO {\"event\":\"%s\",\"step\":\"%s\",\"index\":%u,"
           "\"generation\":%" PRIu64 ",\"origin\":[%" PRId64 ",%" PRId64 "],"
           "\"zoom\":%.9g,\"logical\":[%d,%d],\"scrolling\":%d,"
           "\"requested\":%" PRIu64 ",\"shown\":%" PRIu64 ",\"incomplete\":%" PRIu64 ","
           "\"rejected\":%" PRIu64 ",\"output\":%" PRIu64 ",\"texture\":%" PRIu64 ","
           "\"pack\":%" PRIu64 ",\"memory\":%" PRIu64 "}\n",
        phase, step, scenario.index, w->generation, sample->x, sample->y,
        (double)sample->zoom, sample->width, sample->height, sample->scrolling, w->requested, w->shown,
        w->incomplete, w->rejected, w->output, w->texture, w->pack, w->memory);
    fflush(stdout);
}

#ifdef ARC_HD_SLICE
static void scenario_f1_snapshot(const char* marker, const BenchF1Snapshot* s)
{
    static const char* const names[] = { "presents", "requested", "shown", "incomplete", "rejected",
        "output", "texture", "pack", "memory", "palette", "sampled", "tinted" };
    _Static_assert(sizeof(names) / sizeof(*names) == F1_COUNTER_COUNT, "F1 snapshot fields");
    printf("ARC_F1_SNAPSHOT {\"event\":\"%s\",\"scene\":%" PRIu64, marker, s->scene);
    for (unsigned i = 0; i < F1_COUNTER_COUNT; ++i)
        printf(",\"%s\":%" PRIu64, names[i], s->count[i]);
    printf("}\n");
    fflush(stdout);
}

static const char* scenario_f1_complete_hold(const BenchF1Snapshot* before, const BenchF1Snapshot* after,
    bool world_ok, bool hd_growth_ok)
{
    if (!bench_f1_delta_valid(before, after)) return "f1_hold_coverage_invalid";
    /* Only called after the normal deadline and continuous guards. A known
     * HD outcome failure is not a missing/truncated snapshot. */
    scenario_f1_snapshot("hold_end", after);
    return world_ok && hd_growth_ok ? NULL : "no_hd_present_in_step";
}

#endif

static void scenario_sample(ScenarioSample* s)
{
    bench_scenario_graphics(&s->graphics);
    location_origin_get(&s->x, &s->y);
    s->width = hrp_iso_window_width_get();
    s->height = hrp_iso_window_height_get();
    s->zoom = modern_ui_bench_zoom();
    s->scrolling = scroll_bench_active();
}

static bool scenario_mode(void)
{
    SDL_Window* win;
    int width, height;
    if (tig_video_window_get(&win) != TIG_OK || !SDL_GetWindowSizeInPixels(win, &width, &height)) return false;
    const char* driver = SDL_GetCurrentVideoDriver();
    SDL_DisplayID id = SDL_GetDisplayForWindow(win);
    const SDL_DisplayMode* mode = id ? SDL_GetCurrentDisplayMode(id) : NULL;
    if (!driver || strcmp(driver, "x11") || !mode || mode->w != 3440 || mode->h != 1440
        || width != 3440 || height != 1440 || !(SDL_GetWindowFlags(win) & SDL_WINDOW_INPUT_FOCUS)
        || !(mode->refresh_rate > 0)
        || (scenario.window && (scenario.window != win || scenario.display != id || scenario.hz != mode->refresh_rate))) return false;
    if (!scenario.window) {
        scenario.window = win;
        scenario.display = id;
        scenario.hz = mode->refresh_rate;
        printf("%s {\"event\":\"identity\",\"build_sha\":\"%s\",\"scenario_sha256\":\"%s\","
               "\"driver\":\"x11\",\"mode\":[3440,1440,%.9g],\"window\":[3440,1440]}\n",
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
            scenario.route_harness ? "ARC_TEST_ROUTE_DISPATCH" :
#endif
            scenario.route_control       ? "ARC_ROUTE_CONTROL"
                : scenario.route_probe   ? "ARC_ROUTE_PROBE"
                : scenario.fixture_build ? "ARC_FIXTURE"
                                         : "ARC_SCENARIO",
            ARC_BENCH_SCENARIO_SHA, scenario.sha, (double)scenario.hz);
        fflush(stdout);
    }
    return true;
}

static bool scenario_before_load(void)
{
    if (!scenario_ok()) return false;
#ifdef ARC_HD_SLICE
    if (scenario.f1 && !bench_f1_trace_active()) {
        scenario.error = "f1_bench_trace_required";
        return false;
    }
#endif
    if (!scenario_mode()) {
        scenario.error = "invalid_display_mode";
        return false;
    }
    if (strcmp(modern_save_directory_get(), "/private/modules") != 0) {
        scenario.error = "wrong_save_copy";
        return false;
    }
    if (scenario.load_started) return true;
    scenario.load_started = true;
    scenario_sample(&scenario.before);
    scenario.menu_generation = scenario.before.graphics.generation;
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    if (!scenario.route_harness)
#endif
    if (!scenario.fixture_build && !scenario.route_probe && !scenario.route_control)
        scenario_emit_boundary("step_start", "load", &scenario.before);
    return true;
}

void bench_scenario_dialog_started(int script, int64_t pc_obj, int64_t npc_obj)
{
#ifdef ARC_HD_SLICE
    if (scenario.f1 && scenario.load_started && !scenario.completed) {
        bench_f1_scene_lost();
        if (!scenario.error) scenario.error = "f1_unexpected_dialog";
        return;
    }
#endif
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    if (scenario.route_harness) {
        if (scenario.load_started && !scenario.error && !scenario.completed) {
            scenario.error = "route_probe_dialog";
            const uint64_t now = scenario_now();
            const uint64_t elapsed_ms = now >= scenario.started_at
                ? (now - scenario.started_at) / UINT64_C(1000000)
                : 0;
            route_probe_dialog_record("ARC_TEST_ROUTE_DISPATCH", script, obj_field_int64_get(pc_obj, OBJ_F_LOCATION),
                obj_field_int64_get(npc_obj, OBJ_F_LOCATION), elapsed_ms);
            route_survey_entry_close(&scenario.route, scenario.error);
        }
        return;
    }
#endif
    if ((!scenario.route_probe && !scenario.route_control) || !scenario.load_started) return;
    if (scenario.route_control && !scenario.error)
        scenario.error = "route_probe_dialog";
    const uint64_t now = scenario_now();
    const uint64_t elapsed_ms = now >= scenario.started_at
        ? (now - scenario.started_at) / UINT64_C(1000000)
        : 0;
    route_probe_dialog_record(scenario.route_control ? "ARC_ROUTE_CONTROL" : "ARC_ROUTE_PROBE",
        script, obj_field_int64_get(pc_obj, OBJ_F_LOCATION),
        obj_field_int64_get(npc_obj, OBJ_F_LOCATION), elapsed_ms);
}

/* Not a terminal receipt: teardown may itself fail after this breadcrumb. */
static void scenario_route_teardown(void)
{
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    if (scenario.route_harness) {
        if (scenario.route_harness_teardown) return;
        scenario.route_harness_teardown = true;
        if (scenario.completed && !scenario.error && scenario_ok() && !scenario_mode())
            scenario.error = "window_mode_changed";
        if (!scenario.completed && !scenario.error) scenario.error = "main_loop_exit";
        if (scenario.error) route_survey_entry_close(&scenario.route, scenario.error);
        route_survey_entry_emit_walk_observed(&scenario.route);
        printf("ARC_TEST_ROUTE_DISPATCH {\"event\":\"teardown\",\"completed\":%s,\"reason\":\"%s\"}\n",
            scenario.completed && !scenario.error ? "true" : "false", scenario.error ? scenario.error : "end");
        fflush(stdout);
        return;
    }
#endif
    if (!scenario.route_probe && !scenario.route_control) return;
    if (scenario.route_control && scenario.completed && !scenario.error && scenario_ok() && !scenario_mode())
        scenario.error = "window_mode_changed";
    const bool complete = scenario.completed && (!scenario.route_control || !scenario.error);
    const char* reason = scenario.error ? scenario.error : scenario.completed ? "end"
                                                                              : "main_loop_exit";
    if (scenario.route_control) {
        route_control_teardown(&scenario.control, complete, reason);
        return;
    }
    printf("ARC_ROUTE_PROBE {\"event\":\"teardown\",\"completed\":%s,\"reason\":\"%s\"}\n",
        complete ? "true" : "false", reason);
    fflush(stdout);
}

static int scenario_exit(void)
{
    if (!scenario.enabled) return EXIT_SUCCESS;
    uint64_t keys, buttons;
    bench_scenario_inputs(&keys, &buttons);
    if (scenario.completed) scenario_ok();
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    if (scenario.route_harness) {
        const bool complete = scenario.route_harness_teardown && scenario.completed
            && !scenario.error && !keys && !buttons;
        printf("ARC_TEST_ROUTE_DISPATCH {\"event\":\"exit\",\"completed\":%s,\"reason\":\"%s\","
               "\"keyboard\":%" PRIu64 ",\"mouse_buttons\":%" PRIu64 ",\"save_invoked\":false}\n",
            complete ? "true" : "false", scenario.error ? scenario.error : complete ? "end"
                                                                                    : "engine_exited_early",
            keys, buttons);
        fflush(stdout);
        return complete ? EXIT_SUCCESS : EXIT_FAILURE;
    }
#endif
    if (scenario.route_control) {
        const bool complete = scenario.completed && !scenario.error && !keys && !buttons;
        printf("ARC_ROUTE_CONTROL {\"event\":\"exit\",\"outcome\":\"%s\",\"reason\":\"%s\","
               "\"keyboard\":%" PRIu64 ",\"mouse_buttons\":%" PRIu64 ",\"save_invoked\":false}\n",
            complete ? "route_control_idle" : "invalid",
            complete ? "end" : scenario.error ? scenario.error
                                              : "route_control_engine_exited_early",
            keys, buttons);
        fflush(stdout);
        return complete ? EXIT_SUCCESS : EXIT_FAILURE;
    }
    if (scenario.route_probe) {
        path_bench_trace_end();
        const bool complete = scenario.completed && !scenario.error && !keys && !buttons;
        const bool stopped = !keys && !buttons && route_probe_valid_stop(scenario.error);
        printf("ARC_ROUTE_PROBE {\"event\":\"exit\",\"outcome\":\"%s\",\"reason\":\"%s\","
               "\"keyboard\":%" PRIu64 ",\"mouse_buttons\":%" PRIu64 ",\"save_invoked\":false}\n",
            complete ? "route_probe_arrived" : stopped ? "route_probe_stopped"
                                                       : "invalid",
            complete ? "end" : scenario.error ? scenario.error
                                              : "route_probe_engine_exited_early",
            keys, buttons);
        fflush(stdout);
        return complete ? EXIT_SUCCESS : EXIT_FAILURE;
    }
    if (scenario.fixture_build) {
        if (scenario.error && (!strcmp(scenario.error, "fixture_path_not_found") || !strcmp(scenario.error, "fixture_order_refused") || !strcmp(scenario.error, "fixture_arrival_timeout") || !strcmp(scenario.error, "fixture_wrong_arrival"))) {
            const FixtureState* last = &scenario.fixture.last;
            const BenchPathTrace trace = path_bench_trace_latest();
            printf("ARC_FIXTURE {\"event\":\"path_failure\",\"tile\":[%" PRId64 ",%" PRId64 "],"
                   "\"offsets\":[%d,%d],\"preview\":",
                LOCATION_GET_X(last->tile), LOCATION_GET_Y(last->tile), last->offset_x, last->offset_y);
            fixture_trace_json(&scenario.fixture.preview);
            printf(",\"last_trace\":");
            fixture_trace_json(&trace);
            printf("}\n");
        }
        path_bench_trace_end();
        bool complete = scenario.completed && !scenario.error && scenario.fixture.saved && !keys && !buttons;
        bool stopped = !scenario.fixture.save_invoked && !keys && !buttons && fixture_valid_stop(scenario.error);
        printf("ARC_FIXTURE {\"event\":\"exit\",\"outcome\":\"%s\",\"reason\":\"%s\","
               "\"keyboard\":%" PRIu64 ",\"mouse_buttons\":%" PRIu64 ",\"save_invoked\":%s,\"save_success\":%s}\n",
            complete ? "fixture_built" : stopped ? "fixture_stopped"
                                                 : "invalid",
            complete ? "end" : scenario.error ? scenario.error
                                              : "fixture_engine_exited_early",
            keys, buttons, scenario.fixture.save_invoked ? "true" : "false", scenario.fixture.saved ? "true" : "false");
        fflush(stdout);
        return complete ? EXIT_SUCCESS : EXIT_FAILURE;
    }
    free(scenario.align.route);
    scenario.align.route = NULL;
    char mismatch[SC_ALIGN_MISMATCH_RECEIPT_BYTES] = "";
    if (scenario.error && !strcmp(scenario.error, "align_wrong_step") && scenario.align.mismatch.route_step)
        scenario_align_format_mismatch(&scenario.align, mismatch);
    printf("ARC_SCENARIO {\"event\":\"exit\",\"outcome\":\"%s\",\"reason\":\"%s\","
           "\"keyboard\":%" PRIu64 ",\"mouse_buttons\":%" PRIu64 ",\"player_quit\":false%s}\n",
        scenario.completed && !scenario.error ? "scenario_exit" : "invalid",
        scenario.error ? scenario.error : scenario.completed ? "end"
                                                             : "engine_exited_early",
        keys, buttons, mismatch);
    fflush(stdout);
    return scenario.completed && !scenario.error ? EXIT_SUCCESS : EXIT_FAILURE;
}

static bool scenario_world_ok(const ScenarioSample* s)
{
    const BenchScenarioCounts* w = &s->graphics;
    return s->width == 1720 && s->height == 720 && s->zoom == 2.0f
        && w->generation != scenario.menu_generation && w->shown && !w->memory
        && w->requested == w->shown + w->incomplete + w->rejected + w->output + w->texture + w->pack + w->memory;
}

static bool scenario_tick(void)
{
#ifdef ARC_BENCH_SCENARIO_ROUTE_HARNESS
    if (scenario.route_harness) {
        if (!scenario_ok()) goto route_harness_stop;
        if (!scenario_mode()) {
            scenario.error = "window_mode_changed";
            goto route_harness_stop;
        }
        if (!scenario.load_started) {
            scenario.error = "route_harness_load_not_started";
            goto route_harness_stop;
        }
        ScenarioSample sample;
        scenario_sample(&sample);
        FixtureState state;
        if (!fixture_state_read(&state, false)) {
            scenario.error = "route_survey_wrong_owner";
            goto route_harness_stop;
        }
        if (state.not_ready) {
            scenario.error = state.not_ready;
            goto route_harness_stop;
        }
        if (sample.scrolling || !scenario_world_ok(&sample)
            || (scenario.started && sample.graphics.generation != scenario.base.graphics.generation)) {
            scenario.error = "gameplay_generation_zoom_or_hd_changed";
            goto route_harness_stop;
        }
        if (!scenario.started) {
            scenario.base = sample;
            scenario.started = true;
        }
        const char* problem = route_survey_entry_tick(&scenario.route, &state, NULL, scenario.probe.expected_map,
            scenario_now(), scenario.deadline, &scenario.completed);
        // Keep the first authoritative outer stop if a synchronous entry check set it.
        if (!scenario.error) scenario.error = problem;
        route_survey_entry_emit_walk_observed(&scenario.route);
        return !scenario.error && !scenario.completed;
    route_harness_stop:
        route_survey_entry_close(&scenario.route, scenario.error);
        return false;
    }
#endif
    if (!scenario_ok()) return false;
    if (!scenario_mode()) {
        scenario.error = "window_mode_changed";
        return false;
    }
    ScenarioSample now;
    scenario_sample(&now);
    FixtureState route_state;
    if (scenario.route_probe || scenario.route_control) {
        // The stationary hold uses its own checked goal scan; do not perform
        // the general fixture goal read before its other stop checks.
        if (!fixture_state_read(&route_state, !scenario.route_control)) {
            scenario.error = "route_probe_wrong_owner";
            return false;
        }
        // A ready term may also affect the graphics receipt; report the
        // actual state blocker rather than its secondary graphics symptom.
        scenario.error = route_probe_state_reason(&scenario.probe, &route_state);
        if (scenario.error) return false;
        if (now.scrolling) {
            scenario.error = "route_probe_scrolling";
            return false;
        }
    }
    bool world_ok = scenario_world_ok(&now);
#ifdef ARC_HD_SLICE
    BenchF1Snapshot f1_now = { 0 };
    bool f1_on_world_ok = true;
    if (scenario.f1) {
        FixtureState state;
        f1_now = bench_f1_snapshot();
        f1_on_world_ok = scenario.f1_off || world_ok;
        world_ok = bench_f1_trace_active() && scenario.load_started && f1_now.scene && !f1_now.invalid
            && fixture_state_read(&state, false) && state.ready
            && fixture_stationary(&state, &state)
            && (!scenario.started || (fixture_same_world(&scenario.f1_stationary, &state) && fixture_stationary(&scenario.f1_stationary, &state)))
            && now.width == 1720 && now.height == 720 && now.zoom == 2.0f
            && now.x == 242860 && now.y == -3487680 && !now.scrolling;
        if (world_ok && !scenario.started) scenario.f1_stationary = state;
    }
#endif
    if (!scenario.started) {
        if (!world_ok
#ifdef ARC_HD_SLICE
            || !f1_on_world_ok
#endif
        ) {
            scenario.error = "invalid_gameplay_generation_zoom_or_hd";
            return false;
        }
        scenario.base = now;
        if (!scenario.fixture_build && !scenario.route_probe && !scenario.route_control)
            scenario_emit_boundary("step_end", "load", &now);
        scenario.index = 1;
        scenario.started = true;
    }
    if (!world_ok || now.graphics.generation != scenario.base.graphics.generation) {
        scenario.error = "gameplay_generation_zoom_or_hd_changed";
        return false;
    }

    if (scenario.route_control) {
        scenario.error = route_control_step(&scenario.control, &route_state, scenario_now(), scenario.deadline, &scenario.completed);
        return !scenario.error && !scenario.completed;
    }
    if (scenario.route_probe) {
        const char* problem = route_probe_step(&scenario.probe, &route_state, &now.graphics, scenario_now(), scenario.deadline, &scenario.completed);
        if (!scenario.error) scenario.error = problem;
        return !scenario.error && !scenario.completed;
    }
    if (scenario.fixture_build) {
        FixtureState state;
        if (!fixture_state(&state) || now.scrolling) {
            scenario.error = "fixture_wrong_owner_or_scrolling";
            return false;
        }
        const char* problem = fixture_build_step(&scenario.fixture, &state, scenario_now(), scenario.fixture_token,
            &scenario.completed);
        if (!scenario.error) scenario.error = problem;
        return !scenario.error && !scenario.completed;
    }
    const ScenarioStep* step = &scenario.plan.steps[scenario.index];
    const char* name = step->op == SC_STILL ? "still"
        : step->op == SC_ALIGN              ? "align"
        : step->op == SC_PAN                ? "pan"
                                            : "end";
#ifdef ARC_HD_SLICE
    if (!f1_on_world_ok && (!scenario.phase_active || step->op != SC_STILL)) {
        scenario.error = "gameplay_generation_zoom_or_hd_changed";
        return false;
    }
#endif
    if (!scenario.phase_active && scenario.plan.steps[scenario.index - 1].op == SC_ALIGN
        && (now.x != scenario.base.x || now.y != scenario.base.y || now.scrolling)) {
        scenario.error = "align_camera_drift";
        return false;
    }
    if (!scenario.phase_active) {
        scenario.before = now;
        scenario.phase_active = true;
        const uint64_t phase_start = scenario_now();
        const uint64_t duration = (step->op == SC_STILL ? (uint64_t)step->x : 5) * UINT64_C(1000000000);
#ifdef ARC_HD_SLICE
        if (scenario.f1 && (!phase_start || UINT64_MAX - phase_start < duration)) {
            scenario.error = "f1_hold_clock_unavailable";
            return false;
        }
#endif
        scenario.until = phase_start + duration;
        scenario_emit_boundary("step_start", name, &now);
#ifdef ARC_HD_SLICE
        if (scenario.f1 && step->op == SC_STILL) {
            scenario.f1_hold_start = f1_now;
            scenario_f1_snapshot("hold_start", &f1_now);
        }
#endif
        if (step->op == SC_ALIGN) {
            scenario.error = now.scrolling ? "align_camera_drift"
                                           : scenario_align_prepare(&scenario.align, now.x, now.y, step->x, step->y, scenario_now(), scenario.deadline);
            if (!scenario_ok()) return false;
        }
    }
    if (step->op == SC_ALIGN) {
        if (scenario.align.next < scenario.align.count
            && (!intgame_mode_supports_scrolling(intgame_mode_get()) || modern_combat_input_blocked()
                || modern_follow_camera_active())) {
            scenario.error = "align_scroll_unavailable";
            return false;
        }
        bool done;
        scenario.error = scenario_align_tick(&scenario.align, now.x, now.y, scenario_now(), &done);
        if (scenario.error) return false;
        if (!done) return true;
        scroll_stop();
        if (!scenario_ok()) return false;
        uint64_t stopped_at = scenario_now();
        scenario.error = scenario_align_timeout(&scenario.align, stopped_at);
        if (!scenario.error && stopped_at < scenario.align.progress) scenario.error = "monotonic_clock_unavailable";
        if (scenario.error) return false;
        scenario_sample(&now);
        if (now.x != step->x || now.y != step->y || now.scrolling) {
            scenario.error = "align_wrong_reference";
            return false;
        }
        scenario.base.x = now.x;
        scenario.base.y = now.y;
        free(scenario.align.route);
        scenario.align.route = NULL;
        scenario_emit_boundary("step_end", name, &now);
        ++scenario.index;
        scenario.phase_active = false;
        return true;
    }
    if (step->op == SC_END) {
        scenario_emit_boundary("step_end", name, &now);
        scenario.completed = true;
        return false;
    }
    if (step->op == SC_STILL) {
        if (now.x != scenario.before.x || now.y != scenario.before.y || now.scrolling) {
            scenario.error = "still_camera_moved";
            return false;
        }
        const uint64_t checked_at = scenario_now();
#ifdef ARC_HD_SLICE
        if (scenario.f1 && !checked_at) {
            scenario.error = "f1_hold_clock_unavailable";
            return false;
        }
#endif
        if (checked_at < scenario.until) {
#ifdef ARC_HD_SLICE
            if (!f1_on_world_ok) {
                scenario.error = "gameplay_generation_zoom_or_hd_changed";
                return false;
            }
#endif
            return true;
        }
    } else {
        // Origin values should be game-map offsets, never extreme integers.
        if (scenario.base.x < INT32_MIN || scenario.base.x > INT32_MAX
            || scenario.base.y < INT32_MIN || scenario.base.y > INT32_MAX) {
            scenario.error = "invalid_camera_origin";
            return false;
        }
        const int64_t x = scenario.base.x + step->x, y = scenario.base.y + step->y;
        if (now.x != x || now.y != y) {
            if (scenario_now() >= scenario.until) {
                scenario.error = "pan_no_progress_or_time_limit";
                return false;
            }
            if (!intgame_mode_supports_scrolling(intgame_mode_get()) || modern_combat_input_blocked()
                || modern_follow_camera_active()) {
                scenario.error = "scroll_not_available";
                return false;
            }
            // The original timed steps of an arrow key, not a direct camera relocation.
            scroll_bench_start(now.x != x ? (now.x > x ? SCROLL_DIRECTION_RIGHT : SCROLL_DIRECTION_LEFT)
                                          : (now.y > y ? SCROLL_DIRECTION_DOWN : SCROLL_DIRECTION_UP));
            int64_t moved_x, moved_y;
            location_origin_get(&moved_x, &moved_y);
            if ((now.x != x && (moved_y != now.y || (now.x > x ? moved_x < x || moved_x > now.x : moved_x > x || moved_x < now.x)))
                || (now.x == x && (moved_x != x || (now.y > y ? moved_y < y || moved_y > now.y : moved_y > y || moved_y < now.y)))) {
                scenario.error = "unreachable_pan_offset";
                return false;
            }
            return true;
        }
        scroll_stop();
        scenario_sample(&now);
    }

#ifdef ARC_HD_SLICE
    const bool require_hd = !scenario.f1 || !scenario.f1_off || step->op != SC_STILL;
    const bool hd_growth = bench_f1_still_growth(require_hd, scenario.before.graphics.requested, scenario.before.graphics.shown,
        now.graphics.requested, now.graphics.shown);
    if (scenario.f1 && step->op == SC_STILL) {
        scenario.error = scenario_f1_complete_hold(&scenario.f1_hold_start, &f1_now, f1_on_world_ok, hd_growth);
        if (scenario.error) return false;
    } else if (!hd_growth) {
#else
    if (now.graphics.requested <= scenario.before.graphics.requested
        || now.graphics.shown <= scenario.before.graphics.shown) {
#endif
        scenario.error = "no_hd_present_in_step";
        return false;
    }
    scenario_emit_boundary("step_end", name, &now);
    ++scenario.index;
    scenario.phase_active = false;
    return true;
}
#endif
