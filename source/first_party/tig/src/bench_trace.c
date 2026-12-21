#include "tig/bench_trace.h"
#include <SDL3/SDL.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#ifdef __linux__
#include <time.h>
#endif

// The producer never waits; published/consumed release ownership of each ring slot.
// Bound both row count and actual serialized bytes; reserve 2 KiB for metadata.
enum { PAGE_ROWS = 2048, SLOTS = 2 * PAGE_ROWS, BYTE_BUDGET = 64 * 1024 * 1024 - 2048, MAX_ROWS = BYTE_BUDGET / 96 };
enum { TRACE_OPEN, TRACE_PROBING, TRACE_SEALED };
#define WINDOW_NS UINT64_C(1800000000000)
typedef struct {
    uint64_t ns[BS_COUNT], entry, rects[2], area[2], attempted, payload;
    unsigned ticks, engine_time, errors, width, height, pitch, format;
    unsigned world[3];
    bool clock_error;
} Work;
typedef struct {
    Work work;
    uint64_t ns, loop, present;
    unsigned path;
    int success; // -1 for a loop; 0/1 for a present return
} Record;
static struct {
    Record page[2][PAGE_ROWS];
    SDL_AtomicInt published, consumed, state, io_error;
    uint64_t start, last, loop_seq, loop, present, drops, failures, lost_writes;
    uint64_t cursor, failed_updates, sync_sdl, sync_mono;
    size_t written;
    enum BenchStage stage, before_present;
    Work work;
    int width, height;
    unsigned flags;
    FILE* file;
    SDL_Thread* writer;
} s;

static Record* slot(int seq)
{
    return &s.page[(seq / PAGE_ROWS) % 2][seq % PAGE_ROWS];
}

static bool expired(uint64_t now) { return now >= s.start && now - s.start >= WINDOW_NS; }

// Only the producer touches the accumulating interval. Returning from a nested
// scope restores the parent, so elapsed time is never charged inclusively twice.
static bool active(void) { return s.writer && SDL_GetAtomicInt(&s.state) != TRACE_SEALED; }

static void charge(uint64_t now)
{
    if (now < s.cursor) s.work.clock_error = true;
    else s.work.ns[s.stage] += now - s.cursor;
    s.cursor = now;
}

enum BenchStage bench_stage(enum BenchStage stage)
{
    enum BenchStage parent = s.stage;
    if (active()) { charge(SDL_GetTicksNS()); s.stage = stage; }
    return parent;
}

void bench_tick(unsigned engine_time)
{
    if (active()) { ++s.work.ticks; s.work.engine_time = engine_time; }
}

void bench_world(enum BenchWorld result) { if (active()) ++s.work.world[result]; }

void bench_rect(bool window, int width, int height)
{
    if (!active()) return;
    ++s.work.rects[window];
    if (width > 0 && height > 0) s.work.area[window] += (uint64_t)width * height;
}

void bench_upload(int width, int height, int pitch, unsigned format, bool ok)
{
    if (!active()) return;
    // TIG's logical streaming texture is always XRGB8888, irrespective of stride.
    uint64_t bytes = (width > 0 && height > 0) ? (uint64_t)width * height * 4 : 0;
    s.work.width = width; s.work.height = height; s.work.pitch = pitch; s.work.format = format;
    s.work.attempted += bytes;
    if (ok) s.work.payload += bytes;
    else ++s.work.errors;
}

void bench_present_enter(void)
{
    if (!active()) return;
    s.before_present = bench_stage(BS_PRESENT);
    s.work.entry = s.cursor;
}

static void record(unsigned path, int success)
{
    // At the deadline the writer can seal even if the main thread is idle. No hot probe waits.
    if (!SDL_CompareAndSwapAtomicInt(&s.state, TRACE_OPEN, TRACE_PROBING)) return;
    uint64_t now = SDL_GetTicksNS(), present = 0;
    if (expired(now)) {
        SDL_SetAtomicInt(&s.state, TRACE_SEALED);
        return;
    }
    if (success < 0) s.loop = ++s.loop_seq;
    else {
        charge(now);
        present = ++s.present; s.failures += !success; s.failed_updates += s.work.errors;
        if (path == BENCH_PATH_TIG && s.before_present == BS_MAIN) path = BENCH_PATH_MAIN;
    }
    int next = SDL_GetAtomicInt(&s.published);
    if (now < s.last || s.work.clock_error || next >= MAX_ROWS || next - SDL_GetAtomicInt(&s.consumed) >= SLOTS
        || SDL_GetAtomicInt(&s.io_error)) {
        ++s.drops;
    } else {
        s.last = now;
        Record* r = slot(next);
        r->ns = now; r->loop = s.loop; r->present = present; r->path = path; r->success = success;
        if (present) r->work = s.work;
        SDL_SetAtomicInt(&s.published, next + 1);
    }
    if (present) { memset(&s.work, 0, sizeof(s.work)); s.stage = s.before_present; }
    SDL_SetAtomicInt(&s.state, TRACE_OPEN);
}

void bench_loop(void) { if (s.writer) record(BENCH_PATH_LOOP, -1); }
void bench_leave_loop(void) { (void)bench_stage(BS_OTHER); s.loop = 0; }
bool bench_present(unsigned path, bool success) { if (s.writer) record(path, success); return success; }

// Loop records have no frame metrics. Present rows partition work since the previous
// present return (or capture start), even if a nested modal display split an outer scope.
static bool write_row(const Record* r)
{
    char line[1024];
    int n = snprintf(line, sizeof(line), "%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%u,%d",
        r->ns, r->loop, r->present, r->path, r->success);
    const Work* w = &r->work;
    if (r->present) {
        n += snprintf(line+n, sizeof(line)-n, ",%" PRIu64 ",%u,%u,%" PRIu64 ",%" PRIu64
            ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%u,%u,%u,%u,%u,%u,%u,%u",
            w->entry, w->ticks, w->engine_time, w->rects[0], w->area[0], w->rects[1], w->area[1],
            w->attempted, w->payload, w->errors, w->width, w->height, w->pitch, w->format,
            w->world[BW_CLEAN], w->world[BW_LOCKED], w->world[BW_DRAWN]);
        for (int j=0; j<BS_COUNT; ++j) n += snprintf(line+n, sizeof(line)-n, ",%" PRIu64, w->ns[j]);
    } else {
        memset(line+n, ',', 17 + BS_COUNT); n += 17 + BS_COUNT;
    }
    _Static_assert((22 + BS_COUNT) * 21 < sizeof(line), "budget one delimiter + 20 digits per field");
    line[n++] = '\n';
    if (s.written + n > BYTE_BUDGET || fwrite(line, 1, n, s.file) != (size_t)n) return false;
    s.written += n;
    return true;
}

static void drain(void)
{
    int end = SDL_GetAtomicInt(&s.published);
    for (int i = SDL_GetAtomicInt(&s.consumed); i < end; ++i) {
        const Record* r = slot(i);
        if (SDL_GetAtomicInt(&s.io_error) || !write_row(r)) {
            SDL_SetAtomicInt(&s.io_error, 1);
            ++s.lost_writes;
        }
        if ((i + 1) % PAGE_ROWS == 0 || i + 1 == end) SDL_SetAtomicInt(&s.consumed, i + 1);
    }
}

// Fixed-width metadata can be updated in place without moving the bounded CSV rows.
static bool header(bool valid)
{
    return fprintf(s.file, "# v=2 valid=%d drops=%020" PRIu64 " failed_presents=%020" PRIu64
            " failed_uploads=%020" PRIu64 " io_error=%d build=%.80s config=%dx%d flags=0x%x clock=SDL_GetTicksNS"
            " sync_sdl=%020" PRIu64 " sync_mono=%020" PRIu64 "\n",
               valid, s.drops + s.lost_writes, s.failures, s.failed_updates, SDL_GetAtomicInt(&s.io_error), ARC_BENCH_BUILD, s.width, s.height, s.flags, s.sync_sdl, s.sync_mono) > 0;
}

static int SDLCALL write_trace(void* unused)
{
    (void)unused;
    while (SDL_GetAtomicInt(&s.state) != TRACE_SEALED) {
        drain();
        if (expired(SDL_GetTicksNS()) && SDL_CompareAndSwapAtomicInt(&s.state, TRACE_OPEN, TRACE_SEALED)) break;
        SDL_Delay(2);
    }
    drain(); // producer can no longer publish or change the segment's counters
    bool valid = SDL_GetAtomicInt(&s.published) && !SDL_GetAtomicInt(&s.io_error) && !s.drops && !s.failures && !s.failed_updates;
    // A truncated/crashed run lacks the commit marker or still has the initial invalid header.
    bool flushed = fputs("# end\n", s.file) >= 0 && fflush(s.file) == 0;
    if (!flushed) SDL_SetAtomicInt(&s.io_error, 1);
    bool signed_off = fseek(s.file, 0, SEEK_SET) == 0 && header(valid && flushed) && fflush(s.file) == 0;
    if (fclose(s.file) != 0 || !signed_off || !flushed || !valid)
        fputs("ARC_BENCH: segment invalid; exclude it from timing comparisons\n", stderr);
    return 0;
}

void bench_start(int width, int height, unsigned flags)
{
    const char* enable = SDL_getenv("ARC_BENCH");
    if (s.writer || !enable || strcmp(enable, "1") != 0) return;
    const char* path = SDL_getenv("ARC_BENCH_FILE");
    memset(&s, 0, sizeof(s));
    s.width = width;
    s.height = height;
    s.flags = flags;
#ifdef __linux__
    // Pair the observer's CLOCK_MONOTONIC with SDL's process-relative clock.
    struct timespec mono;
    uint64_t before = SDL_GetTicksNS();
    if (clock_gettime(CLOCK_MONOTONIC, &mono) == 0) {
        uint64_t after = SDL_GetTicksNS();
        if (after >= before && after - before <= 1000000) {
            s.sync_sdl = before + (after - before) / 2;
            s.sync_mono = (uint64_t)mono.tv_sec * 1000000000 + mono.tv_nsec;
        }
    }
#endif
    s.file = fopen(path && *path ? path : "arc-bench.csv", "wbx"); // never overwrite
    if (s.file && header(false) && fputs("ns,loop_id,present_id,path,success,entry_ns,ticks,last_tick_ms,world_rects,world_area,window_rects,window_area,"
        "attempt_bytes,upload_bytes,upload_errors,width,height,pitch,format,world_clean,world_locked,world_drawn,other_ns,ui_ns,services_ns,sim_ns,autosave_ns,camera_ns,iso_ns,"
        "main_display_ns,late_ns,world_ns,window_ns,scroll_ns,move_ns,upload_ns,final_ns,present_ns\n", s.file) >= 0
        && fflush(s.file) == 0) {
        s.start = s.last = s.cursor = SDL_GetTicksNS();
        s.writer = SDL_CreateThread(write_trace, "bench-writer", NULL);
    }
    if (!s.writer) {
        if (s.file) fclose(s.file);
        fputs("ARC_BENCH: segment invalid; could not start output\n", stderr);
    }
}

void bench_stop(void)
{
    if (!s.writer) return;
    SDL_SetAtomicInt(&s.state, TRACE_SEALED);
    SDL_WaitThread(s.writer, NULL);
    s.writer = NULL;
}

#if defined(ARC_BENCH_SCENARIO_LINUX) && defined(ARC_HD_SLICE)
static BenchF1Snapshot f1_snapshot;
static bool f1_enabled;

void bench_f1_enable(void) { f1_enabled = true; }

bool bench_f1_trace_active(void) { return f1_enabled && active(); }

bool bench_f1_tig_in_gameplay(void)
{
    /* Before confirmed load these are pregame, not attributed to the hold.
     * Only the normal main-loop display owns BS_MAIN. This is the existing
     * phase saved at the actual SDL present, not the current caller phase. */
    return !f1_snapshot.scene || (bench_f1_trace_active() && s.before_present == BS_MAIN);
}

void bench_f1_loaded(void)
{
    /* One verified save-load per fallback process. A second load voids that scene. */
    if (!f1_enabled) return;
    if (f1_snapshot.scene)
        f1_snapshot.invalid = true;
    else
        f1_snapshot.scene = 1;
}

void bench_f1_scene_lost(void)
{
    if (f1_snapshot.scene) f1_snapshot.invalid = true;
}

BenchF1Snapshot bench_f1_snapshot(void) { return f1_snapshot; }

void bench_f1_count(enum F1Counter counter)
{
    if (f1_enabled && (counter == F1_PRESENTS || f1_snapshot.scene)) bench_f1_increment(&f1_snapshot, counter);
}

bool bench_f1_alternate(bool result)
{
    if (result) bench_f1_count(F1_PRESENTS);
    /* These are not authorized draws of the admitted gameplay scene. */
    bench_f1_scene_lost();
    return result;
}
#endif

#ifdef ARC_BENCH_SCENARIO_LINUX
static bool (*scenario_before_load)(void);
static bool scenario_interrupted, scenario_focus_lost;
static uint64_t scenario_keys, scenario_buttons;

void bench_scenario_arm(bool (*before_load)(void))
{
    scenario_before_load = before_load;
}

bool bench_scenario_active(void) { return scenario_before_load != NULL; }
bool bench_scenario_menu_ready(void) { return scenario_before_load && scenario_before_load(); }
bool bench_scenario_interrupted(void) { return scenario_interrupted; }

bool bench_scenario_focus_lost(void) { return scenario_focus_lost; }

bool bench_scenario_event(uint32_t type, bool owned_window)
{
    if (!scenario_before_load) return false;
    switch (type) {
    case SDL_EVENT_KEY_DOWN:
    case SDL_EVENT_KEY_UP:
        ++scenario_keys;
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
    case SDL_EVENT_MOUSE_BUTTON_UP:
        ++scenario_buttons;
        break;
    case SDL_EVENT_WINDOW_FOCUS_LOST:
        if (!owned_window) return false;
        scenario_focus_lost = true;
        break;
    case SDL_EVENT_MOUSE_WHEEL:
    case SDL_EVENT_GAMEPAD_AXIS_MOTION:
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
    case SDL_EVENT_GAMEPAD_BUTTON_UP:
    case SDL_EVENT_TEXT_INPUT:
    case SDL_EVENT_TEXT_EDITING:
    case SDL_EVENT_FINGER_DOWN:
    case SDL_EVENT_FINGER_UP:
    case SDL_EVENT_FINGER_MOTION:
    case SDL_EVENT_QUIT:
    case SDL_EVENT_WINDOW_CLOSE_REQUESTED:
        break;
    default:
        return false;
    }
    scenario_interrupted = true;
    return true;
}

void bench_scenario_inputs(uint64_t* keys, uint64_t* buttons)
{
    *keys = scenario_keys;
    *buttons = scenario_buttons;
}
#endif
