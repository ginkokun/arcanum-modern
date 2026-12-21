/* Standalone authored guard-state canary. No engine/cache linkage or calls. */
#include "art_palette_guard.h"
#include <pthread.h>
#include <string.h>

static int dummy_callback(unsigned char* bytes)
{
    bytes[0] = 17;
    bytes[1] = 32;
    return 1;
}

static _Thread_local ArtPaletteGuard local_guard;

static void* dummy_worker(void* result)
{
    /* An independent ordinary call chain must not inherit callback state. */
    art_palette_guard_mutate(&local_guard);
    *(bool*)result = !local_guard.active && local_guard.epoch == 1;
    return NULL;
}

int main(int argc, char** argv)
{
    ArtPaletteGuard guard = { 0 };
    if (argc != 2) return 2;
    if (strcmp(argv[1], "normal") == 0) {
        unsigned char expected[2] = { 0 };
        unsigned char observed[2] = { 0 };
        art_palette_guard_mutate(&guard);
        uint64_t epoch = art_palette_guard_enter(&guard);
        int no_guard_result = dummy_callback(expected);
        int call_count = 0;
        ++call_count;
        int guard_result = dummy_callback(observed);
        art_palette_guard_finish(&guard, epoch);
        art_palette_guard_mutate(&guard);
        return (guard.active || guard.epoch != 2 || call_count != 1
                   || no_guard_result != guard_result || memcmp(expected, observed, sizeof(expected)))
            ? 1
            : 0;
    }
    if (strcmp(argv[1], "independent") == 0) {
        pthread_t thread;
        bool worker_ok = false;
        uint64_t epoch = art_palette_guard_enter(&local_guard);
        if (pthread_create(&thread, NULL, dummy_worker, &worker_ok) != 0
            || pthread_join(thread, NULL) != 0) return 4;
        art_palette_guard_finish(&local_guard, epoch);
        return (worker_ok && !local_guard.active && local_guard.epoch == 0) ? 0 : 1;
    }
    if (strcmp(argv[1], "busy") == 0) {
        /* Directly supply synthetic guard state, not a nested engine call. */
        guard.active = true;
        art_palette_guard_mutate(&guard);
    }
    if (strcmp(argv[1], "changed") == 0) {
        guard.active = true;
        guard.epoch = 2;
        art_palette_guard_finish(&guard, 1);
    }
    if (strcmp(argv[1], "saturated") == 0) {
        guard.epoch = UINT64_MAX;
        (void)art_palette_guard_enter(&guard);
    }
    return 3;
}
