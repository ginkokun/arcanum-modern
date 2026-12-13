/* Main thread, diagnostic builds only. No asset I/O, no owner or filesystem identifiers on disk. */
#include "tig/art.h"
#include "hd_route.h"
#include "hd_manifest.h"
#include <fcntl.h>
#include <inttypes.h>
#include <string.h>
#include <unistd.h>

typedef struct {
    char path[TIG_MAX_PATH];
    HdStamp stamp;
} Winner;

static struct {
    FILE *file;
    Winner winners[2048];
    unsigned count, rows, family, rejected[3][HS_LIMIT][HR_LIMIT];
    bool invalid, actor;
    int index, palette, direction, frame, width, height;
#ifdef ARC_HD_AMBIENT_POC
    unsigned draws[2], sampled[2], lit[2];
#endif
} logbook;
enum HdRouteShadow hd_route_shadow;
enum HdRouteDrop hd_route_reason;
bool hd_route_world, hd_route_sample;
#ifdef ARC_HD_AMBIENT_POC
bool hd_route_lit;
#define ROUTE_SCHEMA "route4"
#else
#define ROUTE_SCHEMA "route3"
#endif

static void record_row(int bytes)
{
    if (bytes <= 0 || ++logbook.rows >= 1048576) logbook.invalid = true;
}

void hd_route_start(uint64_t sdl, uint64_t mono)
{
    const char *path = SDL_getenv("ARC_HD_ROUTE_FILE");
    if (!path || !*path) return;
    memset(&logbook, 0, sizeof(logbook));
    int fd = path[0] == '/' ? open(path, O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC, 0600) : -1;
    if (fd < 0 || !(logbook.file = fdopen(fd, "w"))) {
        if (fd >= 0) close(fd);
        fputs("ARC_HD_ROUTE: require a fresh absolute report path in a private directory\n", stderr);
        return;
    }
    record_row(fprintf(logbook.file, ROUTE_SCHEMA ",%" PRIu64 ",%" PRIu64 "\n", sdl, mono));
}

void hd_route_stop(void)
{
    if (!logbook.file) return;
    if (!logbook.invalid && !hd_route_world && !ferror(logbook.file))
        fprintf(logbook.file, "end,%u\n", logbook.rows);
    if (fclose(logbook.file) || logbook.invalid || hd_route_world)
        fputs("ARC_HD_ROUTE: incomplete diagnostic; discard and check source stability, caps and storage\n", stderr);
    logbook.file = NULL;
}

void tig_route_begin(const TigArtBlitInfo *draw, bool actor)
{
    hd_route_world = logbook.file && !logbook.invalid;
    if (!hd_route_world) return;
    int type = tig_art_type(draw->art_id);
    logbook.family = type == TIG_ART_TYPE_SCENERY ? 0
        : (type == TIG_ART_TYPE_CRITTER || type == TIG_ART_TYPE_MONSTER || type == TIG_ART_TYPE_UNIQUE_NPC) ? 1 : 2;
    hd_route_shadow = HS_NONE;
    hd_route_reason = HR_NOT_VISITED;
    logbook.actor = actor;
    logbook.index = -1;
    hd_route_sample = false;
#ifdef ARC_HD_AMBIENT_POC
    hd_route_lit = false;
#endif
}

void hd_route_candidate(const char *winner, const HdStamp stamp, bool actor, int palette,
    int rotations, int frames, int direction, int frame, int width, int height)
{
    if (actor && !logbook.actor) { hd_route_reason = HR_OWNER; return; }
    char path[TIG_MAX_PATH];
    if (SDL_strlcpy(path, winner, sizeof(path)) >= sizeof(path)) { logbook.invalid = true; return; }
    for (char *p = path; *p; ++p) *p = *p == '\\' ? '/' : (char)SDL_tolower((unsigned char)*p);
    if (!hd_manifest_art_path(path)) { hd_route_reason = HR_PATH; return; }
    if (!strcmp(path, "art/badart.art")) { hd_route_reason = HR_BADART; return; }
    if (!stamp[2]) { logbook.invalid = true; return; }
    /* No keys or samples for hypothetical draws. This is not a source witness. */
    if (hd_route_shadow) { hd_route_reason = HR_SHAPE_PASS; return; }
    unsigned i = 0;
    while (i < logbook.count && strcmp(logbook.winners[i].path, path)) ++i;
    if (i == logbook.count) {
        if (i == SDL_arraysize(logbook.winners)) { logbook.invalid = true; return; }
        ++logbook.count;
        strcpy(logbook.winners[i].path, path);
        memcpy(logbook.winners[i].stamp, stamp, sizeof(HdStamp));
#ifndef ARC_HD_AMBIENT_POC
        record_row(fprintf(logbook.file, "key,%u,%s,%d,%d\n", i, path, rotations, frames));
#endif
    } else if (memcmp(logbook.winners[i].stamp, stamp, sizeof(HdStamp))) {
        logbook.invalid = true;
        return;
    }
    logbook.index = (int)i;
    logbook.actor = actor;
    logbook.palette = palette;
    logbook.direction = rotations == 1 ? 0 : direction;
    logbook.frame = frame;
    logbook.width = width;
    logbook.height = height;
}

void tig_route_end(int result)
{
    if (hd_route_world && !logbook.invalid && (result != TIG_OK || logbook.index < 0)) {
        enum HdRouteDrop reason = result != TIG_OK ? HR_FAILED : logbook.family == 2 ? HR_OTHER_TYPE : hd_route_reason;
        unsigned shadow = result == TIG_OK && logbook.family != 2 ? hd_route_shadow : HS_NONE;
        if (++logbook.rejected[logbook.family][shadow][reason] >= 1048576) logbook.invalid = true;
    } else if (hd_route_world && !logbook.invalid) {
#ifdef ARC_HD_AMBIENT_POC
        unsigned f = logbook.actor;
        if (++logbook.draws[f] >= 1048576) logbook.invalid = true;
        logbook.sampled[f] += hd_route_sample;
        logbook.lit[f] += hd_route_lit;
#else
        record_row(fprintf(logbook.file, "draw,%" PRIu64 ",%d,%d,%d,%d,%d,%d,%d,%d\n",
            (uint64_t)SDL_GetTicksNS(), logbook.index, logbook.actor, logbook.palette, logbook.direction,
            logbook.frame, logbook.width, logbook.height, hd_route_sample));
#endif
    }
    hd_route_world = false;
}

#ifdef ARC_HD_AMBIENT_POC
/* A published CPU base with nonuniform 2x2 RGB is not nearest-expansion.
 * Do not export colors or assume the sampled sprite survived occlusion. */
static bool detail(const HdTarget *t)
{
    for (int y = 0; y < t->h; y += 2) {
        const uint32_t *a = t->pixels + y * (t->pitch / 4), *b = a + t->pitch / 4;
        for (int x = 0; x < t->w; x += 2)
            if (((a[x] ^ a[x+1]) | (a[x] ^ b[x]) | (a[x] ^ b[x+1])) & 0xffffff) return true;
    }
    return false;
}

void hd_route_present(bool loaded, int reason, bool hd, const HdTarget *target)
#else
void hd_route_present(bool loaded, int reason)
#endif
{
    if (!logbook.file || logbook.invalid) return;
    /* Aggregate rejections to the next successful TIG return. No rejected names or pixel data. */
    for (unsigned family = 0; family < 3; ++family) {
        for (unsigned shadow = 0; shadow < HS_LIMIT; ++shadow)
        for (unsigned why = 0; why < HR_LIMIT; ++why) {
            unsigned *count = &logbook.rejected[family][shadow][why];
            if (!*count) continue;
            record_row(fprintf(logbook.file, "drop,%" PRIu64 ",%u,%u,%u,%u\n",
                hd_route_last_return(), family, why, *count, shadow));
            *count = 0;
            if (logbook.invalid) return;
        }
    }
#ifdef ARC_HD_AMBIENT_POC
    if (hd && (!target || !target->valid || !target->pixels || (target->w | target->h) & 1)) {
        logbook.invalid = true;
        return;
    }
    record_row(fprintf(logbook.file, "present,%" PRIu64 ",%d,%d,%d,%d,%u,%u,%u,%u,%u,%u\n",
        hd_route_last_return(), loaded, reason, hd, hd && detail(target),
        logbook.draws[0], logbook.sampled[0], logbook.lit[0],
        logbook.draws[1], logbook.sampled[1], logbook.lit[1]));
    for (int i = 0; i < 2; ++i)
        logbook.draws[i] = logbook.sampled[i] = logbook.lit[i] = 0;
#else
    record_row(fprintf(logbook.file, "present,%" PRIu64 ",%d,%d\n",
        hd_route_last_return(), loaded, reason));
#endif
}
