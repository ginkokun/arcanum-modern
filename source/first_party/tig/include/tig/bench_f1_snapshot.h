#ifndef TIG_BENCH_F1_SNAPSHOT_H
#define TIG_BENCH_F1_SNAPSHOT_H

#include <stdbool.h>
#include <stdint.h>

enum { F1_PRESENT_LIMIT = 8192 };
enum F1Counter {
    F1_PRESENTS,
    F1_REQUESTED,
    F1_SHOWN,
    F1_INCOMPLETE,
    F1_REJECTED,
    F1_OUTPUT,
    F1_TEXTURE,
    F1_PACK,
    F1_MEMORY,
    F1_PALETTE,
    F1_SAMPLED,
    F1_TINTED,
    F1_COUNTER_COUNT,
};

typedef struct {
    uint64_t scene;
    uint64_t count[F1_COUNTER_COUNT];
    bool invalid;
} BenchF1Snapshot;

static inline void bench_f1_increment(BenchF1Snapshot* s, enum F1Counter which)
{
    if (s->invalid) return;
    if (s->count[which] == UINT64_MAX) {
        s->invalid = true;
        return;
    }
    ++s->count[which];
}

static inline bool bench_f1_still_growth(bool require_hd, uint64_t before_requested,
    uint64_t before_shown, uint64_t after_requested, uint64_t after_shown)
{
    return !require_hd || (after_requested > before_requested && after_shown > before_shown);
}

static inline bool bench_f1_delta_valid(const BenchF1Snapshot* begin, const BenchF1Snapshot* end)
{
    if (begin->invalid || end->invalid || begin->scene == 0 || begin->scene != end->scene
        || end->count[F1_PRESENTS] <= begin->count[F1_PRESENTS]
        || end->count[F1_PRESENTS] - begin->count[F1_PRESENTS] >= F1_PRESENT_LIMIT) return false;
    for (unsigned i = 0; i < F1_COUNTER_COUNT; ++i) {
        if (end->count[i] < begin->count[i]) return false;
    }
    const uint64_t present = end->count[F1_PRESENTS] - begin->count[F1_PRESENTS];
    const uint64_t requested = end->count[F1_REQUESTED] - begin->count[F1_REQUESTED];
    const uint64_t shown = end->count[F1_SHOWN] - begin->count[F1_SHOWN];
    const uint64_t sampled = end->count[F1_SAMPLED] - begin->count[F1_SAMPLED];
    const uint64_t tinted = end->count[F1_TINTED] - begin->count[F1_TINTED];
    if (requested > present || shown > requested || tinted > sampled) return false;
    uint64_t unexplained = requested - shown;
    for (unsigned i = F1_INCOMPLETE; i <= F1_MEMORY; ++i) {
        const uint64_t n = end->count[i] - begin->count[i];
        if (n > unexplained) return false;
        unexplained -= n;
    }
    return unexplained == 0;
}
#endif
