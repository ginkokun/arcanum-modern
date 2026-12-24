#ifndef TIG_BENCH_ZOOM_H
#define TIG_BENCH_ZOOM_H

#include <stdbool.h>
#include <stdint.h>

/* Main-thread attribution of one logical world resize (a zoom step). Only an
 * ARC_BENCH build has it, and only ARC_BENCH=1 with ARC_BENCH_ZOOM=1 prints:
 * one "ARC_BENCH_ZOOM {json}" line on stderr per step. Times use the clock of
 * the frame trace (SDL_GetTicksNS), so the two outputs can be joined. */
enum BenchZoomCount { BZ_MOUNTS,
    BZ_MOUNT_FAILURES,
    BZ_ART_FLUSHES,
    BZ_TARGET_BUILDS,
    BZ_SOURCE_CHECKS,
    BZ_GROUP_LOADS,
    BZ_DECODED_BYTES,
    BZ_COUNTS };
/* Inclusive: BZ_PACK is spent inside the window and redraw times, BZ_LOAD
 * (source checks and group loads) inside the redraw time. Never add them. */
enum BenchZoomTime { BZ_PACK,
    BZ_LOAD,
    BZ_TIMES };

#ifdef ARC_BENCH
void bench_zoom_wheel(float zoom);
void bench_zoom_synced(void);
void bench_zoom_resize(int width, int height);
bool bench_zoom_resized(bool ok);
void bench_zoom_modules(void);
void bench_zoom_count(enum BenchZoomCount counter, uint64_t amount);
uint64_t bench_zoom_clock(void);
void bench_zoom_charge(enum BenchZoomTime time, uint64_t start);
void bench_zoom_redrawn(uint64_t start);
void bench_zoom_present(bool hd, int reason, bool settled);
#define BENCH_ZOOM_CLOCK(name) const uint64_t name = bench_zoom_clock()
#else
/* bench_zoom_resized keeps its argument: that is the resize itself. */
#define bench_zoom_wheel(zoom) ((void)0)
#define bench_zoom_synced() ((void)0)
#define bench_zoom_resize(w, h) ((void)0)
#define bench_zoom_resized(ok) (ok)
#define bench_zoom_modules() ((void)0)
#define bench_zoom_count(counter, amount) ((void)0)
#define bench_zoom_charge(time, start) ((void)0)
#define bench_zoom_redrawn(start) ((void)0)
#define bench_zoom_present(hd, reason, settled) ((void)0)
#define BENCH_ZOOM_CLOCK(name) ((void)0)
#endif
#endif
