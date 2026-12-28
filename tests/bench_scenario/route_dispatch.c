/* Included by check_route_dispatch.py after the private entry doubles.
 * The harness intercepts all file access and time while retaining the actual
 * start, fixture/save checks, mode, tick, dialog, teardown and exit functions. */
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define ARC_BENCH_SCENARIO_ROUTE_HARNESS 1
#define ARC_BENCH_SCENARIO_SHA "0000000000000000000000000000000000000000"
#ifndef O_CLOEXEC
#define O_CLOEXEC 0x40000000
#endif
#ifndef O_NOFOLLOW
#define O_NOFOLLOW 0x20000000
#endif
#ifndef S_IFREG
#define S_IFREG 0100000
#define S_IFDIR 0040000
#endif
#ifndef CLOCK_MONOTONIC
#define CLOCK_MONOTONIC 123
#endif

typedef struct {
    uint64_t generation, requested, shown, incomplete, rejected, output, texture, pack, memory;
} BenchScenarioCounts;
typedef int SDL_Window, SDL_DisplayID;
typedef struct {
    int w, h;
    float refresh_rate;
} SDL_DisplayMode;
enum { TIG_OK,
    SDL_WINDOW_INPUT_FOCUS = 1,
    OBJ_F_LOCATION,
    SC_ALIGN_MISMATCH_RECEIPT_BYTES = 16,
    SCROLL_DIRECTION_RIGHT,
    SCROLL_DIRECTION_LEFT,
    SCROLL_DIRECTION_DOWN,
    SCROLL_DIRECTION_UP };
typedef struct {
    void* route;
    unsigned next, count;
    uint64_t progress;
    struct {
        unsigned route_step;
    } mismatch;
} ScenarioAlign;
typedef struct {
    int unused;
} BenchPathTrace;
typedef struct {
    uint64_t hold_ns;
} RouteControl;
typedef struct {
    int expected_map;
} RouteProbe;
typedef struct {
    int expected_map;
    FixtureState last;
    BenchPathTrace preview;
    bool saved, save_invoked;
} FixtureBuild;

static SDL_Window window;
static bool selected, focus_lost, input_seen, auto_requested, graphics_invalid;
typedef enum { INTERRUPT_NONE,
    INTERRUPT_TIME_LIMIT,
    INTERRUPT_FOCUS,
    INTERRUPT_INPUT,
    INTERRUPT_AUTOSAVE } SurveyInterruption;
static SurveyInterruption interruption;
static bool markers_present, crash_available;
static const char* save_root;
static const char* plan_file;
static const char *coexisting, *override_path;
static unsigned open_calls, crash_calls, arm_calls, old_dispatch;
static bool (*arm_callback)(void);
static bool scenario_test_route_select(void) { return selected; }
static char* fake_env(const char* name)
{
    if (!strcmp(name, "ARC_BENCH_SCENARIO")) return (char*)override_path;
    if (!strcmp(name, "ARC_BENCH_FIXTURE_SEED_MAP")) return "13";
    if (coexisting && !strcmp(name, coexisting)) return "1";
    return NULL;
}
static size_t read_at;
static int fake_open(const char* path, int flags)
{
    assert(!strcmp(path, "/run/bench-scenario"));
    assert(flags == (O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW));
    ++open_calls;
    read_at = 0;
    return 17;
}
static int fake_fstat(int fd, struct stat* st)
{
    assert(fd == 17);
    *st = (struct stat) { .st_mode = S_IFREG | 0400, .st_size = (off_t)strlen(plan_file) };
    return 0;
}
static ssize_t fake_read(int fd, void* dest, size_t max)
{
    assert(fd == 17 && max > 0);
    size_t bytes = strlen(plan_file) - read_at;
    if (bytes > max) bytes = max;
    memcpy(dest, plan_file + read_at, bytes);
    read_at += bytes;
    return (ssize_t)bytes;
}
static int fake_close(int fd)
{
    assert(fd == 17);
    return 0;
}
static int fake_lstat(const char* path, struct stat* st)
{
    const bool copy = !strcmp(path, "/private/modules");
    assert(copy || !strcmp(path, ".ard-test-install") || !strcmp(path, "modern-ui/tutorial/dismissed-v1"));
    *st = (struct stat) { .st_mode = copy ? S_IFDIR | 0700 : S_IFREG | 0400, .st_size = 1 };
    return markers_present ? 0 : -1;
}
static int fake_clock(int id, struct timespec* ts)
{
    assert(id == CLOCK_MONOTONIC);
    ts->tv_sec = (time_t)(clock_value / UINT64_C(1000000000));
    ts->tv_nsec = (long)(clock_value % UINT64_C(1000000000));
    return 0;
}
static bool scenario_crash_install(void)
{
    ++crash_calls;
    return crash_available;
}
static bool bench_scenario_focus_lost(void) { return focus_lost; }
static bool bench_scenario_interrupted(void) { return input_seen || !inputs_ok; }
static void bench_scenario_arm(bool (*callback)(void)) { arm_callback = callback; }
static bool modern_autosave_bench_fixture_requested(void) { return auto_requested; }
static void modern_autosave_bench_fixture_arm(void) { ++arm_calls; }
static const char* modern_save_directory_get(void) { return save_root; }
static void rw_sha256(const unsigned char* text, size_t n, unsigned char digest[32])
{
    assert(!memcmp(text, plan_file, n));
    memset(digest, 77, 32);
}
static int tig_video_window_get(SDL_Window** win)
{
    *win = &window;
    return TIG_OK;
}
static bool SDL_GetWindowSizeInPixels(SDL_Window* win, int* w, int* h)
{
    assert(win == &window);
    *w = 3440;
    *h = 1440;
    return display_ok;
}
static const char* SDL_GetCurrentVideoDriver(void) { return "x11"; }
static SDL_DisplayID SDL_GetDisplayForWindow(SDL_Window* win)
{
    assert(win == &window);
    return 5;
}
static const SDL_DisplayMode* SDL_GetCurrentDisplayMode(SDL_DisplayID id)
{
    static const SDL_DisplayMode mode = { 3440, 1440, 59.94f };
    assert(id == 5);
    return &mode;
}
static unsigned SDL_GetWindowFlags(SDL_Window* win)
{
    assert(win == &window);
    return SDL_WINDOW_INPUT_FOCUS;
}
static void bench_scenario_graphics(BenchScenarioCounts* counts)
{
    *counts = (BenchScenarioCounts) { .generation = clock_value == 10 ? 1 : 2, .requested = 1, .shown = !graphics_invalid };
}
static void location_origin_get(int64_t* x, int64_t* y)
{
    *x = state.origin_x;
    *y = state.origin_y;
}
static float modern_ui_bench_zoom(void) { return 2.0f; }
static int64_t obj_field_int64_get(int64_t object, int field)
{
    assert((object == 11 || object == 12) && field == OBJ_F_LOCATION);
    return state.tile;
}
static void route_probe_dialog_record(const char* mode, int script, int64_t pc, int64_t npc, uint64_t ms)
{
    assert(!strcmp(mode, "ARC_TEST_ROUTE_DISPATCH") && script == 30 && pc == npc && ms >= 3000);
    printf("%s {\"event\":\"dialog_started\",\"elapsed_ms\":%" PRIu64 "}\n", mode, ms);
}
static void bench_scenario_inputs(uint64_t* keys, uint64_t* buttons)
{
    *keys = input_seen;
    *buttons = 0;
}

/* Any actual old walking, fixture, scrolling or path trace call is a test
 * failure; these compile-only doubles are not allowed to perform an action. */
#define NEVER()                            \
    do {                                   \
        ++old_dispatch;                    \
        assert(!"legacy dispatch called"); \
    } while (0)
static bool scenario_fixture_parse(const unsigned char* s, size_t n, ScenarioPlan* p)
{
    (void)s;
    (void)n;
    (void)p;
    NEVER();
    return false;
}
static bool scenario_route_probe_parse(const unsigned char* s, size_t n, ScenarioPlan* p)
{
    (void)s;
    (void)n;
    (void)p;
    NEVER();
    return false;
}
static bool scenario_route_control_parse(const unsigned char* s, size_t n, ScenarioPlan* p, uint64_t* hold)
{
    (void)s;
    (void)n;
    (void)p;
    (void)hold;
    NEVER();
    return false;
}
static bool fixture_parse_token(const char* token)
{
    (void)token;
    NEVER();
    return false;
}
static void route_control_teardown(RouteControl* ctl, bool b, const char* r)
{
    (void)ctl;
    (void)b;
    (void)r;
    NEVER();
}
static BenchPathTrace path_bench_trace_latest(void)
{
    NEVER();
    return (BenchPathTrace) { 0 };
}
static void path_bench_trace_end(void) { NEVER(); }
static void fixture_trace_json(const BenchPathTrace* t)
{
    (void)t;
    NEVER();
}
static bool route_probe_valid_stop(const char* stop)
{
    (void)stop;
    NEVER();
    return false;
}
static bool fixture_valid_stop(const char* stop)
{
    (void)stop;
    NEVER();
    return false;
}
static bool fixture_state(FixtureState* s)
{
    (void)s;
    NEVER();
    return false;
}
static const char* fixture_build_step(FixtureBuild* b, const FixtureState* s, uint64_t n, const char* t, bool* c)
{
    (void)b;
    (void)s;
    (void)n;
    (void)t;
    (void)c;
    NEVER();
    return NULL;
}
static const char* route_probe_state_reason(const RouteProbe* p, const FixtureState* s)
{
    (void)p;
    (void)s;
    NEVER();
    return NULL;
}
static const char* route_probe_step(RouteProbe* p, const FixtureState* s, const BenchScenarioCounts* g,
    uint64_t t, uint64_t l, bool* c)
{
    (void)p;
    (void)s;
    (void)g;
    (void)t;
    (void)l;
    (void)c;
    NEVER();
    return NULL;
}
static const char* route_control_step(RouteControl* c, const FixtureState* s, uint64_t t, uint64_t l, bool* done)
{
    (void)c;
    (void)s;
    (void)t;
    (void)l;
    (void)done;
    NEVER();
    return NULL;
}
static void scenario_align_format_mismatch(const ScenarioAlign* a, char* s)
{
    (void)a;
    (void)s;
    NEVER();
}
static const char* scenario_align_prepare(ScenarioAlign* a, int64_t x, int64_t y, int64_t u, int64_t v,
    uint64_t t, uint64_t l)
{
    (void)a;
    (void)x;
    (void)y;
    (void)u;
    (void)v;
    (void)t;
    (void)l;
    NEVER();
    return NULL;
}
static const char* scenario_align_tick(ScenarioAlign* a, int64_t x, int64_t y, uint64_t t, bool* d)
{
    (void)a;
    (void)x;
    (void)y;
    (void)t;
    (void)d;
    NEVER();
    return NULL;
}
static const char* scenario_align_timeout(const ScenarioAlign* a, uint64_t t)
{
    (void)a;
    (void)t;
    NEVER();
    return NULL;
}
static bool intgame_mode_supports_scrolling(int mode)
{
    (void)mode;
    NEVER();
    return false;
}
static int intgame_mode_get(void)
{
    NEVER();
    return 0;
}
static bool modern_combat_input_blocked(void)
{
    NEVER();
    return false;
}
static bool modern_follow_camera_active(void)
{
    NEVER();
    return false;
}
static void scroll_bench_start(int dir)
{
    (void)dir;
    NEVER();
}
static void scroll_stop(void) { NEVER(); }

#define getenv fake_env
#define open fake_open
#define lstat fake_lstat
#define fstat fake_fstat
#define read fake_read
#define close fake_close
#define clock_gettime fake_clock
/* REAL DISPATCHER */
#undef getenv
#undef open
#undef lstat
#undef fstat
#undef read
#undef close
#undef clock_gettime

static void interrupt_survey(void)
{
    switch (interruption) {
    case INTERRUPT_NONE:
        break;
    case INTERRUPT_TIME_LIMIT:
        clock_value = scenario.deadline;
        break;
    case INTERRUPT_FOCUS:
        focus_lost = true;
        break;
    case INTERRUPT_INPUT:
        input_seen = true;
        break;
    case INTERRUPT_AUTOSAVE:
        auto_requested = true;
        break;
    }
}

static char* argv[] = { "test", "--renaissance-launcher" };
static void prepare(void)
{
    memset(&scenario, 0, sizeof(scenario));
    seed();
    selected = markers_present = crash_available = true;
    focus_lost = input_seen = auto_requested = graphics_invalid = false;
    coexisting = NULL;
    interruption = INTERRUPT_NONE;
    override_path = "/run/bench-scenario";
    save_root = "/private/modules";
    plan_file = ROUTE_SURVEY_TEXT;
    open_calls = crash_calls = arm_calls = old_dispatch = 0;
    arm_callback = NULL;
}
static void start(void)
{
    assert(scenario_begin(2, argv) && scenario.enabled && scenario.route_harness);
    assert(scenario.deadline == 10 + UINT64_C(120000000000));
    assert(open_calls == 1 && crash_calls == 1 && arm_calls == 1 && arm_callback == scenario_before_load);
    assert(arm_callback() && scenario.load_started);
    clock_value++;
    assert(scenario_tick());
}
static void walk(void)
{
    clock_value += FIXTURE_STILL_NS;
    assert(scenario_tick() && orders == 1 && observer_active);
    goal(AG_MOVE_TO_TILE);
}
static void end(bool expected_success)
{
    scenario_route_teardown();
    scenario_route_teardown();
    assert((scenario_exit() == EXIT_SUCCESS) == expected_success);
    assert(!observer_active && !old_dispatch);
}
int main(void)
{
    const char* conflict[] = { "ARC_BENCH_ROUTE_PROBE", "ARC_BENCH_ROUTE_CONTROL", "ARC_BENCH_FIXTURE_BUILD",
        "ARC_BENCH_FIXTURE_TOKEN" };
    for (unsigned i = 0; i < sizeof(conflict) / sizeof(*conflict); ++i) {
        prepare();
        coexisting = conflict[i];
        assert(!scenario_begin(2, argv) && !open_calls && !crash_calls && !arm_calls && !arm_callback);
        assert(!strcmp(scenario.error, "route_harness_owned_entry_required") && !old_dispatch);
    }
    prepare();
    selected = false;
    override_path = NULL;
    assert(scenario_begin(2, argv) && !scenario.enabled && !open_calls && !arm_callback);
    prepare();
    plan_file = "load\nstill 3\nend\n";
    assert(!scenario_begin(2, argv) && open_calls == 1 && !arm_callback);
    prepare();
    markers_present = false;
    assert(!scenario_begin(2, argv) && !arm_callback && !crash_calls);
    prepare();
    crash_available = false;
    assert(!scenario_begin(2, argv) && !arm_callback && crash_calls == 1);

    puts("TEST save_boundary");
    prepare();
    save_root = "/game/real-save";
    assert(scenario_begin(2, argv) && arm_callback && !arm_callback());
    assert(!scenario.load_started && !orders);
    end(false);

    puts("TEST missing_teardown");
    prepare();
    start();
    surveyed = ROUTE_SURVEY_NONE;
    clock_value += FIXTURE_STILL_NS;
    assert(scenario_tick() && !orders);
    clock_value += FIXTURE_STILL_NS;
    assert(!scenario_tick() && scenario.completed);
    assert(scenario_exit() == EXIT_FAILURE);

    puts("TEST arrival");
    prepare();
    start();
    walk();
    assert(!route_survey_entry_emit_walk_observed(&scenario.route));
    has_goal = false;
    state.tile = LOCATION_MAKE(INT64_C(90229), INT64_C(84143));
    clock_value++;
    assert(scenario_tick() && finishes == 1);
    clock_value += FIXTURE_STILL_NS;
    assert(!scenario_tick() && scenario.completed && orders == 1);
    end(true);

    puts("TEST concealed");
    prepare();
    start();
    surveyed = ROUTE_SURVEY_HERO_CONCEALED;
    clock_value += FIXTURE_STILL_NS;
    assert(scenario_tick() && !orders);
    clock_value += FIXTURE_STILL_NS;
    assert(!scenario_tick() && scenario.completed);
    end(true);

    const char* cases[] = { "dialog", "focus", "input", "autosave", "graphics", "shutdown" };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        printf("TEST %s\n", cases[i]);
        prepare();
        start();
        walk();
        if (i == 0) bench_scenario_dialog_started(30, 11, 12);
        if (i == 1) focus_lost = true;
        if (i == 2) input_seen = true;
        if (i == 3) auto_requested = true;
        if (i == 4) graphics_invalid = true;
        if (i < 5) assert(!scenario_tick() && !scenario.completed && finishes == 1);
        end(false);
        assert(finishes == 1 && orders == 1);
    }
    const char* midstep[] = { "survey_time_limit", "survey_focus", "survey_input", "survey_autosave" };
    const char* authoritative[] = { "time_limit", "own_window_lost_focus", "unexpected_input_or_close",
        "route_probe_autosave_requested" };
    for (unsigned i = 0; i < sizeof(midstep) / sizeof(*midstep); ++i) {
        printf("TEST %s\n", midstep[i]);
        prepare();
        start();
        interruption = (SurveyInterruption)(INTERRUPT_TIME_LIMIT + i);
        clock_value += FIXTURE_STILL_NS;
        assert(!scenario_tick() && !scenario.completed && surveys == 1 && !orders);
        assert(!strcmp(scenario.error, authoritative[i]));
        assert(!scenario.route.order_issued && !scenario.route.observation_present);
        end(false);
    }
    return EXIT_SUCCESS;
}
