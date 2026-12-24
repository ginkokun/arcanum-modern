#include "tig/bench_zoom.h"
#include <SDL3/SDL.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* A held input can resize on every frame. Bound the output, not the counting. */
enum { MAX_LINES = 4096 };

static struct {
    bool open;
    int width, height, reason;
    bool hd;
    unsigned wheels, redraws, presents, classic_presents;
    float zoom;
    uint64_t wheel, start, end, window, modules, first_redraw, redraw;
    uint64_t count[BZ_COUNTS], time[BZ_TIMES];
} step;
static struct {
    unsigned count;
    float zoom;
    uint64_t first;
} wheels;
static uint64_t steps;

static bool enabled(void)
{
    static int state = -1;
    if (state < 0) {
        const char* bench = SDL_getenv("ARC_BENCH");
        const char* zoom = SDL_getenv("ARC_BENCH_ZOOM");
        state = bench && !strcmp(bench, "1") && zoom && !strcmp(zoom, "1");
    }
    return state;
}

static void finish(const char* end)
{
    if (!step.open) return;
    step.open = false;
    if (steps > MAX_LINES) {
        if (steps == MAX_LINES + 1) fputs("ARC_BENCH_ZOOM {\"v\":1,\"end\":\"suppressed\"}\n", stderr);
        return;
    }
    /* One write per step, so another thread cannot split the line. */
    char line[1088];
    int n = snprintf(line, sizeof(line), "ARC_BENCH_ZOOM {\"v\":1,\"end\":\"%s\",\"hd\":%d,\"reason\":%d", end, step.hd, step.reason);
    const struct {
        const char* name;
        uint64_t value;
    } fields[] = {
        { "step", steps },
        { "wheels", step.wheels },
        { "zoom_milli", (uint64_t)(step.zoom * 1000 + .5f) },
        { "width", step.width },
        { "height", step.height },
        { "wheel_ns", step.wheel },
        { "start_ns", step.start },
        { "end_ns", step.end },
        { "window_ns", step.window },
        { "modules_ns", step.modules },
        { "first_redraw_ns", step.first_redraw },
        { "redraw_ns", step.redraw },
        { "pack_ns", step.time[BZ_PACK] },
        { "load_ns", step.time[BZ_LOAD] },
        { "redraws", step.redraws },
        { "presents", step.presents },
        { "classic_presents", step.classic_presents },
        { "mounts", step.count[BZ_MOUNTS] },
        { "mount_failures", step.count[BZ_MOUNT_FAILURES] },
        { "art_flushes", step.count[BZ_ART_FLUSHES] },
        { "target_builds", step.count[BZ_TARGET_BUILDS] },
        { "source_checks", step.count[BZ_SOURCE_CHECKS] },
        { "group_loads", step.count[BZ_GROUP_LOADS] },
        { "decoded_bytes", step.count[BZ_DECODED_BYTES] },
    };
    /* A name is at most 16 characters, a value 20, the punctuation 4. */
    _Static_assert(80 + SDL_arraysize(fields) * 40 + 3 <= sizeof(line), "step line");
    for (size_t i = 0; i < SDL_arraysize(fields); ++i)
        n += snprintf(line + n, sizeof(line) - n, ",\"%s\":%" PRIu64, fields[i].name, fields[i].value);
    snprintf(line + n, sizeof(line) - n, "}\n");
    fputs(line, stderr);
}

/* A step the process never showed must not disappear from the evidence. */
static void unfinished(void) { finish("unfinished"); }

void bench_zoom_wheel(float zoom)
{
    if (!enabled()) return;
    if (!wheels.count++) wheels.first = SDL_GetTicksNS();
    wheels.zoom = zoom;
}

/* The wheel events of one frame end in one resize or in none. Do not carry
 * them to a later resize that has another cause. */
void bench_zoom_synced(void) { memset(&wheels, 0, sizeof(wheels)); }

void bench_zoom_resize(int width, int height)
{
    if (!enabled()) return;
    const uint64_t now = SDL_GetTicksNS();
    if (step.open) {
        step.end = now;
        finish("superseded");
    }
    if (!steps++) atexit(unfinished);
    memset(&step, 0, sizeof(step));
    step.open = true;
    step.width = width;
    step.height = height;
    step.reason = -1; /* nothing shown yet */
    step.wheels = wheels.count;
    step.zoom = wheels.zoom;
    step.wheel = wheels.first;
    step.start = step.end = now;
}

bool bench_zoom_resized(bool ok)
{
    if (step.open) {
        step.end = SDL_GetTicksNS();
        step.window = step.end - step.start;
        if (!ok) finish("failed");
    }
    return ok;
}

void bench_zoom_modules(void)
{
    if (!step.open) return;
    step.end = SDL_GetTicksNS();
    step.modules = step.end - step.start - step.window;
}

void bench_zoom_count(enum BenchZoomCount counter, uint64_t amount)
{
    if (step.open) step.count[counter] += amount;
}

/* Zero means "no step": work outside a step is not charged to the next one. */
uint64_t bench_zoom_clock(void) { return step.open ? SDL_GetTicksNS() : 0; }

void bench_zoom_charge(enum BenchZoomTime time, uint64_t start)
{
    if (step.open && start) step.time[time] += SDL_GetTicksNS() - start;
}

void bench_zoom_redrawn(uint64_t start)
{
    if (!step.open || !start) return;
    const uint64_t spent = SDL_GetTicksNS() - start;
    if (!step.redraws++) step.first_redraw = spent;
    step.redraw += spent;
}

/* A TIG present, successful in an HD build. The step ends with the first one that shows the
 * redrawn world, unless the caller still has HD to restore. */
void bench_zoom_present(bool hd, int reason, bool settled)
{
    if (!step.open) return;
    step.end = SDL_GetTicksNS();
    ++step.presents;
    step.classic_presents += !hd;
    step.hd = hd;
    step.reason = reason;
    if (settled && step.redraws) finish("presented");
}
