#ifndef ART_PALETTE_GUARD_H
#define ART_PALETTE_GUARD_H

/* Internal HD slice helper. The integration uses a thread-local guard
 * for each synchronous callback chain, not as a cache lock. */
#include <stdbool.h>
#include <stdint.h>
#ifdef _WIN32
#include <process.h>
#include <windows.h>
#else
#include <unistd.h>
#endif

enum {
    ART_PALETTE_EXIT_GUARD = 86,
    ART_PALETTE_EXIT_EPOCH = 87,
};

typedef struct {
    uint64_t epoch;
    bool active;
} ArtPaletteGuard;

static _Noreturn void art_palette_stop(int code)
{
    /* Exit status is the receipt. No writes, flushing, or app cleanup. */
#ifdef _WIN32
    TerminateProcess(GetCurrentProcess(), (UINT)code);
    /* Self-termination does not return on success. */
#endif
    _exit(code);
}

static inline void art_palette_guard_mutate(ArtPaletteGuard* guard)
{
    if (guard->active) art_palette_stop(ART_PALETTE_EXIT_GUARD);
    if (guard->epoch == UINT64_MAX) art_palette_stop(ART_PALETTE_EXIT_EPOCH);
    ++guard->epoch;
}

static inline uint64_t art_palette_guard_enter(ArtPaletteGuard* guard)
{
    if (guard->active) art_palette_stop(ART_PALETTE_EXIT_GUARD);
    if (guard->epoch == UINT64_MAX) art_palette_stop(ART_PALETTE_EXIT_EPOCH);
    guard->active = true;
    return guard->epoch;
}

static inline void art_palette_guard_finish(ArtPaletteGuard* guard, uint64_t epoch)
{
    if (!guard->active || guard->epoch != epoch) art_palette_stop(ART_PALETTE_EXIT_EPOCH);
    guard->active = false;
}

#endif
