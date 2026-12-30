#include "hd_group.h"
#include "hd_part.h"
#include "tig/art.h"
#include "world_updates_codec.h"
#include <png.h>
#include <string.h>

#define MIB ((size_t)1024 * 1024)
/* Either v1 roots in order of precedence or one set, which has no precedence:
 * its index names the only part of a path, and count is 1. */
static struct {
    HdManifest* roots;
    HdStore* store;
    size_t count, limit, stage, used;
    int axis;
} cfg;
static uint64_t epoch;
static bool failed;
static bool dropped; /* a picture on the screen may have no HD any more */
static bool scenery, actors, ambient;
bool hd_ambient_enabled(void) { return ambient; }
/* This bounds diagnostics only: a full log table never changes rendering or
 * the independent resident/staging budgets. One-based resource rows identify
 * entries in the current configuration; zero means no resource. */
static struct {
    uint32_t resource;
    unsigned palettes;
} misses[1024];
static size_t miss_count;
static bool miss_log_full;
static uint32_t miss_round; /* a set may give another reason after a listing */

static bool declared_source(const char* path, const char* sha)
{
    if (cfg.store) {
        uint32_t row = hd_set_row(cfg.store->set, path);
        char text[65];
        if (row) hd_digest_text(text, cfg.store->set->arts[row - 1].source_sha256);
        return row && !strcmp(text, sha);
    }
    for (size_t i = 0; i < cfg.count; ++i) {
        json_t* r = json_object_get(cfg.roots[i].by_art, path);
        if (r && !strcmp(json_string_value(json_object_get(r, "source_sha256")), sha)) return true;
    }
    return false;
}

/* Bookkeeping used declared_source(path, NULL): the first root that HAS
 * the path, not necessarily the root whose digest/shape/images fit. Keep
 * selection in declared_source/group_resource/load exactly as before. */
static uint32_t resource_id(const char* path)
{
    if (cfg.store) return hd_set_row(cfg.store->set, path);
    /* At most 64 roots with at most 100000 validated rows each. */
    uint32_t previous = 0;
    for (size_t i = 0; i < cfg.count; ++i) {
        uint32_t row = hd_manifest_row(&cfg.roots[i], path);
        if (row) return previous + row;
        previous += hd_manifest_row_count(&cfg.roots[i]);
    }
    return 0;
}

/* One bit per validated resource row: at most 64 * 100000 of v1 roots, and a
 * set has fewer, because each of its rows takes over 128 bytes of its file.
 * Only the active rows are cleared at a configuration boundary. This memo
 * is not bounded by the diagnostic log or dependent on an allocation. */
#define SOURCE_MISMATCH_ROWS (64u * 100000u)
static uint8_t source_mismatches[(SOURCE_MISMATCH_ROWS + 7) / 8];
_Static_assert(HD_SET_FILE_LIMIT / 128 <= SOURCE_MISMATCH_ROWS, "every row of a set has its bit");

static void forget_source_mismatches(void)
{
    uint32_t rows = cfg.store ? cfg.store->set->art_count : 0;
    for (size_t i = 0; !cfg.store && i < cfg.count; ++i)
        rows += hd_manifest_row_count(&cfg.roots[i]);
    memset(source_mismatches, 0, (rows + 7) / 8);
}

static bool source_mismatched(uint32_t row)
{
    return row && (source_mismatches[(row - 1) / 8] & (1u << ((row - 1) % 8)));
}

static void remember_source_mismatch(uint32_t row, const char* path)
{
    if (!row || source_mismatched(row)) return;
    source_mismatches[(row - 1) / 8] |= 1u << ((row - 1) % 8);
    fprintf(stderr, "HD: original for %s (source_mismatch)\n", path);
}

static void sequence_original(const char* path, int palette, const char* reason)
{
    if (palette < 0 || palette >= 4) return;
    uint32_t resource = resource_id(path);
    if (!resource) return;
    if (miss_round != hd_source_round()) {
        miss_round = hd_source_round();
        miss_count = 0;
        miss_log_full = false;
    }
    for (size_t i = 0; i < miss_count; ++i) {
        if (misses[i].resource != resource) continue;
        if (misses[i].palettes & (1u << palette)) return;
        misses[i].palettes |= 1u << palette;
        fprintf(stderr, "HD: original for %s palette %d (%s)\n", path, palette, reason);
        return;
    }
    if (miss_count == SDL_arraysize(misses)) {
        if (!miss_log_full) fprintf(stderr, "HD: additional sequence fallback diagnostics suppressed\n");
        miss_log_full = true;
        return;
    }
    misses[miss_count].resource = resource;
    misses[miss_count++].palettes = 1u << palette;
    fprintf(stderr, "HD: original for %s palette %d (%s)\n", path, palette, reason);
}
bool hd_actor_enabled(void) { return actors; }
bool hd_static_enabled(void) { return scenery; }
static HdManifest active = {.root_fd=-1};
bool hd_live_failed(void) { return failed; }
bool hd_live_dropped(void)
{
    bool was = dropped;
    dropped = false;
    return was;
}
size_t hd_live_bytes(void) { return cfg.used; }
/* A town square with its walls, roofs and people takes about 80 MiB. */
size_t hd_live_limit = 256 * MIB;
static bool held; /* a healthy set waits, with its images, for the end of a resize */

void hd_live_hold(void)
{
    if (cfg.store && !failed && !dropped)
        held = true;
    else
        hd_live_pack(false, 0);
}

bool hd_live_pack(bool enable, int axis)
{
    bool keep = held && enable && !failed && !dropped && cfg.store && cfg.axis == SDL_clamp(axis, 0, 16384);
    held = false;
    if (keep) {
        /* The images stay, but an actor or a file refused before the resize
         * gets another chance, as when the set is opened. */
        hd_action_clear();
        forget_source_mismatches();
        return true;
    }
    ++epoch;
    failed = dropped = false;
    if (hd_groups_enabled()) hd_groups_configure(NULL,0,0,0,0);
    hd_manifest_close(&active);
    active = (HdManifest){.root_fd=-1};
    if (!enable) return false;
    const char* path = SDL_getenv("ARC_HD_STORE");
    HdStore* store = hd_store_start(path);
    if (store->kind == HD_STORE_SET) {
        hd_groups_configure_set(store, hd_live_limit, 64 * MIB, axis);
        return true;
    }
    if (store->kind == HD_STORE_REFUSED || !hd_manifest_active(&active, path)) return false;
    hd_groups_configure(&active, 1, hd_live_limit, 64 * MIB, axis);
    return true;
}

struct HdGroup {
    uint64_t epoch;
    size_t refs, charge;
    int rot, count, palette;
    HdSource* owner;
    HdGroup *older, *newer, *batch_next;
    bool batched;
    HdImage images[];
};
static HdGroup *oldest, *newest, *batch_head;
static unsigned batch_depth;
typedef struct {
    int32_t w, h, encoded, x, y, dx, dy;
} HdGeometry;
typedef struct {
    int rot, count, fps, action;
    const unsigned char* geometry;
} HdShape;
struct HdSource {
    uint64_t epoch;
    char path[TIG_MAX_PATH], sha[65];
    HdStamp stamp;
    unsigned refs;
    int rot, count, fps, action;
    unsigned tried; /* per palette: 4 bits for good, 4 bits until a new listing; then its number */
    HdGroup *groups[4];
    HdGeometry geometry[];
};

/* P2/H8 use the conservative resident admission charge for an oversized
 * singleton. Pin every component to the offline formula on 64-bit targets;
 * on smaller ABIs that formula remains an upper bound. No runtime cap or
 * allocation changes here. */
_Static_assert(sizeof(HdSource) <= 440 && (sizeof(void*) != 8 || sizeof(HdSource) == 440), "HD source charge");
_Static_assert(sizeof(HdGroup) <= 80 && (sizeof(void*) != 8 || sizeof(HdGroup) == 80), "HD group charge");
_Static_assert(sizeof(HdGeometry) == 28, "HD geometry charge");
_Static_assert(sizeof(HdImage) <= 16 && (sizeof(void*) != 8 || sizeof(HdImage) == 16), "HD image charge");

/* A v1 sequence is a resolved ART path + SHA and effective palette in one
 * generation. Hold the verified source (which owns its complete groups)
 * outside the evictable ART cache. Never steal another actor's live pin. */
typedef struct {
    int64_t owner;
    HdSource* source;
    HdGroup* group;
    int palette;
} Action;
static Action pins[64], *selected;

/* An original-only action holds no image/source storage and cannot use an HD
 * pin. Keep its decision across ART cache eviction and temporary pressure. */
typedef struct {
    int64_t owner;
    uint32_t resource;
    int palette;
} OriginalAction;
static OriginalAction originals[256];
static bool originals_full;

/* No picture of a quarantined part is given out again, whoever still holds it. */
static bool quarantined(const HdSource* source)
{
    if (!cfg.store || !cfg.store->quarantined || source->epoch != epoch) return false;
    uint32_t row = hd_set_row(cfg.store->set, source->path);
    return row && hd_store_part(cfg.store, cfg.store->set->arts[row - 1].part) == HD_PART_QUARANTINED;
}

static bool source_key(const char* winner, char path[TIG_MAX_PATH])
{
    if (!winner || SDL_strlcpy(path, winner, TIG_MAX_PATH) >= TIG_MAX_PATH) return false;
    for (char* p = path; *p; ++p)
        *p = *p == '\\' ? '/' : (char)SDL_tolower((unsigned char)*p);
    return true;
}

static uint32_t action_resource(const char* winner)
{
    char path[TIG_MAX_PATH];
    return source_key(winner, path) ? resource_id(path) : 0;
}

static OriginalAction* original_action(int64_t owner)
{
    for (size_t i = 0; i < SDL_arraysize(originals); ++i) {
        if (originals[i].owner == owner) return &originals[i];
    }
    return NULL;
}

static HdSource* source_held(const char* path)
{
    for (size_t i = 0; actors && i < SDL_arraysize(pins); ++i) {
        HdSource* source = pins[i].source;
        if (source && source->epoch == epoch && !strcmp(source->path, path)) return source;
    }
    return NULL;
}

bool hd_action_cached(int64_t owner, const char* winner, const HdStamp stamp, int palette, HdSource** result)
{
    *result = NULL;
    const OriginalAction* action = original_action(owner);
    if (!action && !originals_full) return false;
    char path[TIG_MAX_PATH];
    if (!source_key(winner, path)) return false;
    bool original = action && action->palette == palette && action->resource == resource_id(path);
    if (!original && !originals_full) return false;

    /* Someone else can still rely on this ART. Verify their winner without
     * staging, hashing or admitting a group for the original-only actor. */
    bool pinned = false;
    HdSource* same = NULL;
    for (size_t i = 0; actors && i < SDL_arraysize(pins); ++i) {
        HdSource* source = pins[i].source;
        if (!source || source->epoch != epoch || strcmp(source->path, path)) continue;
        pinned = true;
        if (memcmp(source->stamp, stamp, sizeof(HdStamp))) failed = true;
        if (pins[i].owner == owner && pins[i].palette == palette) same = source;
    }
    if (pinned && !failed) {
        TigFile* stream = hd_verified_open(winner, stamp);
        if (stream)
            tig_file_fclose(stream);
        else
            failed = true;
    }
    /* A full original table forbids new pins, not an already verified
     * same-action pin. Return that exact borrowed source, not a new one. */
    if (!original && !failed) {
        if (same)
            *result = same;
        else
            sequence_original(path, palette, "actor fallback tracking full");
    }
    return true;
}

static void remember_original(int64_t owner, uint32_t resource, int palette)
{
    for (size_t i = 0; i < SDL_arraysize(originals); ++i) {
        if (originals[i].owner) continue;
        originals[i] = (OriginalAction) { .owner = owner, .resource = resource, .palette = palette };
        return;
    }
    /* Beyond the tracking bound, an unknown actor may already be drawing an
     * original action. Do not mix it with HD later in this generation. */
    originals_full = true;
}

static void release_action(const Action* action)
{
    hd_group_release(action->group);
    hd_source_release(action->source);
}

void hd_action_clear(void)
{
    selected = NULL;
    for (size_t i = 0; i < SDL_arraysize(pins); ++i)
        release_action(&pins[i]);
    memset(pins, 0, sizeof(pins));
    memset(originals, 0, sizeof(originals));
    originals_full = false;
}

void hd_action_pin(int64_t owner, HdSource* s, const char* winner, int p)
{
    uint32_t resource = action_resource(winner);
    OriginalAction* original = original_action(owner);
    if (winner && original) {
        if (resource && original->resource == resource && original->palette == p) return;
        *original = (OriginalAction) { 0 };
    }
    Action *slot = NULL;
    for (size_t i = 0; i < SDL_arraysize(pins); ++i) {
        if (pins[i].owner == owner) { slot = &pins[i]; break; }
        if (!pins[i].owner) slot = &pins[i];
    }
    if (winner && slot && slot->owner == owner
        && (failed || (s && slot->source == s && slot->palette == p))) return;
    bool admit = slot && !originals_full;
    HdGroup* group = admit ? hd_group_pin(s, p) : NULL;
    if (group) {
        ++s->refs; /* the action also takes the group reference from hd_group_pin */
    } else if (resource) {
        if (s && !admit)
            sequence_original(s->path, p, originals_full ? "actor fallback tracking full" : "actor pin capacity");
        remember_original(owner, resource, p);
    }
    if (slot) {
        release_action(slot);
        *slot = group ? (Action) { owner, s, group, p } : (Action) { 0 };
    }
}

void hd_action_release(int64_t owner)
{
    OriginalAction* original = original_action(owner);
    if (original) *original = (OriginalAction) { 0 };
    hd_action_pin(owner, NULL, NULL, 0);
}

void tig_art_select_actor(int64_t owner) {
    selected = NULL;
    if (owner && actors)
        for (size_t i = 0; i < SDL_arraysize(pins); ++i)
            if (pins[i].owner == owner) { selected = &pins[i]; break; }
}

/* A reloaded cache entry must be the same winner, not merely the same AID. */
static bool same_art(HdSource *s, const char *path, const HdStamp stamp) {
    if (!s || s->epoch != epoch || memcmp(stamp,s->stamp,sizeof(s->stamp))) return false;
    for (size_t i = 0; ; ++i) {
        int c = path[i] == '\\' ? '/' : SDL_tolower((unsigned char)path[i]);
        if (c != (unsigned char)s->path[i]) return false;
        if (!c) return true;
    }
}

/* Only complete, source-owned groups are on the list. An actor pin or an
 * outside caller owns an additional reference, so it cannot be evicted. */
static void group_unlink(HdGroup* group)
{
    if (group->older)
        group->older->newer = group->newer;
    else
        oldest = group->newer;
    if (group->newer)
        group->newer->older = group->older;
    else
        newest = group->older;
    group->older = group->newer = NULL;
}

static void group_append(HdGroup* group)
{
    group->older = newest;
    if (newest)
        newest->newer = group;
    else
        oldest = group;
    newest = group;
}

static void group_use(HdGroup* group)
{
    if (!group || !group->owner || newest == group) return;
    group_unlink(group);
    group_append(group);
}

static void group_forget(HdSource* source, int palette)
{
    HdGroup* group = source->groups[palette];
    if (!group) return;
    group_unlink(group);
    group->owner = NULL;
    source->groups[palette] = NULL;
    source->tried &= ~(1u << palette); /* the verified source can reload this group */
    hd_group_release(group);
}

/* Loaded groups of a quarantined part go at once. A pinned one goes with its
 * last pin, in hd_group_release. */
static void drop_quarantined(void)
{
    dropped = true;
    for (HdGroup* group = oldest; group;) {
        HdGroup* next = group->newer;
        if (group->refs == 1 && quarantined(group->owner)) group_forget(group->owner, group->palette);
        group = next;
    }
}

const HdImage *hd_action_frame(const char *path, const HdStamp stamp, int p, int d, int f) {
    if (!selected) return NULL;
    if (selected->palette != p || !same_art(selected->source,path,stamp)) {
        failed = true; /* changed between preflight and paint: no mixed publication */
        return NULL;
    }
    HdSource *s = selected->source;
    const HdImage* image = hd_group_frame(selected->group, s->rot == 1 ? 0 : d, f);
    if (!image)
        failed = true; /* a verified pin must contain this frame */
    else
        group_use(selected->group);
    return image;
}

void tig_art_hd_static_begin(void)
{
    if (scenery) ++batch_depth;
}

void hd_static_cancel(void)
{
    batch_depth = 0;
    while (batch_head) {
        HdGroup* group = batch_head;
        HdSource* source = group->owner; /* the batch also holds the verified source */
        batch_head = group->batch_next;
        group->batch_next = NULL;
        group->batched = false;
        hd_group_release(group);
        hd_source_release(source);
    }
}

void tig_art_hd_static_end(void)
{
    if (batch_depth && !--batch_depth) hd_static_cancel();
}

void hd_static_hold(HdGroup* group)
{
    if (!group || !group->owner || !batch_depth || group->batched) {
        hd_group_release(group); /* outside a batch or already held by this batch */
        return;
    }
    group->batched = true;
    group->batch_next = batch_head;
    batch_head = group;
    ++group->owner->refs;
}

static void configure(HdManifest* roots, size_t count, HdStore* store, size_t resident, size_t staging, int axis)
{
    hd_static_cancel();
    hd_action_clear();
    miss_count = 0;
    miss_log_full = false;
    tig_art_flush(); /* only the normal ART cache; action pins are independent */
    cfg.roots = roots;
    cfg.count = store ? 1 : roots && count <= 64 ? count
                                                 : 0; /* bounded, never truncate */
    cfg.store = store;
    forget_source_mismatches();
    const char *opt = SDL_getenv("ARC_HD_STATIC");
    scenery = cfg.count && opt && !strcmp(opt, "1");
    opt = SDL_getenv("ARC_HD_ACTOR");
    actors = cfg.count && opt && !strcmp(opt, "1");
    opt = SDL_getenv("ARC_HD_AMBIENT");
    ambient = cfg.count && opt && !strcmp(opt, "1");
    cfg.limit = SDL_min(resident, 256 * MIB);
    cfg.stage = SDL_min(staging, 128 * MIB);
    cfg.axis = SDL_clamp(axis, 0, 16384);
}

void hd_groups_configure(HdManifest* roots, size_t count, size_t resident, size_t staging, int axis)
{
    configure(roots, count, NULL, resident, staging, axis);
}

void hd_groups_configure_set(HdStore* store, size_t resident, size_t staging, int axis)
{
    configure(NULL, 0, store, resident, staging, axis);
}

uint32_t hd_source_round(void) { return cfg.store ? cfg.store->listings : 0; }

bool hd_groups_enabled(void) { return cfg.count != 0; }
static bool fits(size_t bytes) { return cfg.used <= cfg.limit && bytes <= cfg.limit - cfg.used; }

static bool room_for(size_t bytes)
{
    if (fits(bytes)) return true;
    if (bytes > cfg.limit) return false;

    /* If the unpinned groups are not enough, preserve them as well. */
    size_t need = cfg.used - (cfg.limit - bytes);
    for (HdGroup* group = oldest; need && group; group = group->newer) {
        if (group->refs == 1) need -= SDL_min(need, group->charge);
    }
    return need == 0;
}

bool hd_source_room_ready(size_t wait_bytes)
{
    return room_for(wait_bytes);
}

static bool reserve(size_t bytes)
{
    if (!room_for(bytes)) return false;
    for (HdGroup* group = oldest; !fits(bytes) && group;) {
        HdGroup* next = group->newer;
        if (group->refs == 1) group_forget(group->owner, group->palette);
        group = next;
    }
    return true;
}

static void hash(char out[65], const void *ptr, size_t n) {
    uint8_t bytes[32]; rw_sha256(ptr,n,bytes);
    hd_digest_text(out, bytes);
}

/* Why a candidate gave no group. Only a set tells the last four apart: a v1 root
 * has no parts, so everything but room is an incomplete sequence there. */
typedef enum {
    MISS_SEQUENCE,
    MISS_ROOM,
    MISS_PENDING,
    MISS_SHORTAGE,
    MISS_METADATA,
    MISS_DAMAGE,
} Miss;
static const char* const miss_reasons[] = { "no complete sequence", "sequence resident budget", "part_pending", "part_io",
    "metadata_budget", "part_quarantined" };

/* The entry of one path in a v1 root or in a leased part. */
typedef struct {
    int folder; /* where its images are opened */
    json_t* json; /* v1 */
    const HdPartTable* table; /* a set */
    const HdPartArt* art;
    uint32_t part;
} Row;
static bool row_open(Row* out, size_t candidate, const char* path, const char* sha, const HdShape* shape, Miss* miss);
static void row_close(const Row* row);
static size_t group_charge(const Row* row, const HdShape* shape, int palette);
static HdReadResult group_valid_pngs(const Row* row, int palette);
static Miss read_miss(const Row* row, HdReadResult result);

/* MISS_SEQUENCE if the part may be opened. */
static Miss part_miss(uint32_t part)
{
    switch (hd_store_part(cfg.store, part)) {
    case HD_PART_PENDING:
        return MISS_PENDING;
    case HD_PART_QUARANTINED:
        return MISS_DAMAGE;
    default:
        return hd_store_held(cfg.store, part) ? MISS_SHORTAGE : MISS_SEQUENCE;
    }
}

HdSource* hd_source_prepare(const char* winner, const HdStamp stamp, int palette, size_t* wait_bytes)
{
    *wait_bytes = 0;
    char path[TIG_MAX_PATH];
    if (!source_key(winner, path)) return NULL;
    uint32_t row = resource_id(path);
    if (!row) return NULL;
    TigFile* stream = hd_verified_open(winner, stamp);
    if (!stream) {
        failed = true;
        return NULL;
    }
    HdSource* held = source_held(path);
    if (held) {
        tig_file_fclose(stream);
        /* Detect a changed live winner before any staging/size refusal can
         * disguise it as an ordinary budget miss. Do not drop the old pin. */
        if (memcmp(held->stamp, stamp, sizeof(HdStamp))) {
            failed = true;
            return NULL;
        }
        ++held->refs;
        return held;
    }
    /* Do not hide an unverifiable open or changed live pin behind the memo.
     * A previously mismatched, unpinned resource is not read again. */
    if (source_mismatched(row)) {
        tig_file_fclose(stream);
        return NULL;
    }
    /* Nothing to read, neither the source nor the part. */
    Miss miss = cfg.store ? part_miss(cfg.store->set->arts[row - 1].part) : MISS_SEQUENCE;
    if (miss != MISS_SEQUENCE) {
        tig_file_fclose(stream);
        sequence_original(path, palette, miss_reasons[miss]);
        return NULL;
    }
    HdStamp current;
    int n = tig_file_filelength(stream);
    uint8_t *bytes = NULL;
    HdSource *s = NULL;
    if (n < 0) goto bad_source;
    if ((size_t)n > cfg.stage || !(bytes = malloc(n ? (size_t)n : 1))) {
        sequence_original(path, palette, "source staging budget");
        goto done;
    }
    if (tig_file_fread(bytes, 1, n, stream) != (size_t)n || tig_file_fgetc(stream) != EOF
        || tig_file_ferror(stream) || !hd_file_stamp(stream, current)
        || memcmp(stamp, current, sizeof(current))) goto bad_source;
    char sha[65];
    hash(sha, bytes, n);
    if (!declared_source(path, sha)) {
        remember_source_mismatch(row, path);
        goto done;
    }
    /* A stable short file with a different digest is a mismatch too. A
     * malformed file that actually matches the manifest remains invalid. */
    if (n < 132) goto bad_source;
    /* Same LE32 wire fields as TIG art_read_header, before any mirror aliases. */
    int32_t h[9]; memcpy(h, bytes, sizeof(h));
    int rot=(h[0]&1)?1:8, count=h[8];
    size_t offset=132+1024*(!!h[3]+!!h[4]+!!h[5]+!!h[6]);
    if (count < 1 || count > 4096 || h[2] != 8) goto bad_source;
    size_t geom = rot * count * sizeof(HdGeometry), charge = sizeof(*s) + geom;
    if (offset + geom > (size_t)n) goto bad_source;
    if (fits(charge)) {
        s = calloc(1, charge);
        if (!s) goto source_budget;
        memcpy(s->geometry, bytes + offset, geom);
    } else {
        if (charge > cfg.stage) goto source_budget;
        /* Source bookkeeping must not displace images before the selected
         * palette proves it can be admitted. Inspect the wire geometry while
         * it is in staging, then release those bytes before inspecting PNGs. */
        const HdShape shape = { rot, count, h[1], h[7], bytes + offset };
        uint64_t candidates = 0;
        for (size_t i = 0; i < cfg.count; ++i) {
            Row resource;
            if (!row_open(&resource, i, path, sha, &shape, &miss)) continue;
            size_t requested = group_charge(&resource, &shape, palette);
            row_close(&resource);
            if (!requested || charge > cfg.limit - requested) continue;
            size_t needed = charge + requested;
            if (room_for(needed))
                candidates |= UINT64_C(1) << i;
            else if (!*wait_bytes || needed < *wait_bytes)
                *wait_bytes = needed;
        }
        free(bytes);
        bytes = NULL;
        bool verified = false;
        for (size_t i = 0; i < cfg.count && !verified; ++i) {
            if (!(candidates & (UINT64_C(1) << i))) continue;
            const HdShape same = { rot, count, h[1], h[7], NULL };
            Row resource;
            if (!row_open(&resource, i, path, sha, &same, &miss)) continue;
            HdReadResult result = group_valid_pngs(&resource, palette);
            verified = result == HD_READ_OK;
            if (!verified) miss = read_miss(&resource, result);
            row_close(&resource);
        }
        if (!verified) goto source_budget;
        s = calloc(1, charge);
        if (!s) goto source_budget;
        /* Read the shape from the same open, authenticated source. Also
         * confirm that its name still resolves to this verified winner. */
        TigFile* check = hd_verified_open(winner, stamp);
        if (!check || tig_file_fseek(stream, offset, SEEK_SET)
            || tig_file_fread(s->geometry, 1, geom, stream) != geom
            || !hd_file_stamp(stream, current) || memcmp(stamp, current, sizeof(current))) {
            if (check) tig_file_fclose(check);
            free(s);
            s = NULL;
            goto bad_source;
        }
        tig_file_fclose(check);
        if (!reserve(charge)) {
            free(s);
            s = NULL;
            *wait_bytes = charge;
            goto source_budget;
        }
    }
    s->refs = 1;
    memcpy(s->stamp, stamp, sizeof(s->stamp));
    s->epoch = epoch;
    strcpy(s->path, path);
    memcpy(s->sha, sha, sizeof(sha));
    s->rot = rot;
    s->count = count;
    s->fps = h[1];
    s->action = h[7];
    cfg.used += charge;
    *wait_bytes = 0;
    goto done;
source_budget:
    sequence_original(path, palette, miss > MISS_ROOM ? miss_reasons[miss] : "source resident budget or unavailable sequence");
    goto done;
bad_source:
    failed = true;
done:
    free(bytes); tig_file_fclose(stream);
    return s;
}

void hd_group_release(HdGroup *g) {
    if (!g) return;
    if (--g->refs) {
        /* Only the source holds it now, and nobody may ask for it again. */
        if (g->refs == 1 && g->owner && quarantined(g->owner)) group_forget(g->owner, g->palette);
        return;
    }
    for (int i = 0; i < g->rot * g->count; ++i) free(g->images[i].rgba);
    cfg.used -= g->charge;
    free(g);
}

void hd_source_release(HdSource *s) {
    if (!s || --s->refs) return;
    for (int i = 0; i < 4; ++i)
        group_forget(s, i);
    cfg.used -= sizeof(*s) + s->rot * s->count * sizeof(HdGeometry);
    free(s);
}

typedef struct {
    const unsigned char* p;
    size_t n, budget;
    volatile bool no_memory; /* read after a longjmp */
} Reader;
static void read_png(png_structp png, png_bytep dst, size_t n) {
    Reader *r = png_get_io_ptr(png);
    if (n > r->n) png_error(png, "truncated PNG");
    memcpy(dst, r->p, n); r->p += n; r->n -= n;
}
static void *png_alloc(png_structp png, size_t n) {
    Reader *r = png_get_mem_ptr(png);
    if (n > r->budget) return NULL;
    r->budget -= n; /* conservative upper bound, even across internal reallocations */
    void* p = malloc(n);
    if (!p) r->no_memory = true;
    return p;
}
static void png_drop(png_structp png, void *p) { (void)png; free(p); }
static void png_bad(png_structp png, png_const_charp msg) { (void)msg; png_longjmp(png, 1); }

static HdReadResult decode_rgba(HdImage* image, const unsigned char* bytes, size_t n, size_t scratch, int axis, bool discard)
{
    Reader r = { bytes, n, scratch, false };
    png_structp png = png_create_read_struct_2(PNG_LIBPNG_VER_STRING, NULL, png_bad, png_bad, &r, png_alloc, png_drop);
    png_infop info = png ? png_create_info_struct(png) : NULL;
    bool ok = false;
    if (!info || setjmp(png_jmpbuf(png))) goto end;
    png_set_read_fn(png, &r, read_png);
    png_set_crc_action(png, PNG_CRC_ERROR_QUIT, PNG_CRC_ERROR_QUIT);
    png_set_user_limits(png, axis, axis);
    png_read_info(png, info);
    if (png_get_image_width(png, info) != (unsigned)image->w || png_get_image_height(png, info) != (unsigned)image->h
        || png_get_color_type(png, info) != PNG_COLOR_TYPE_RGBA || png_get_bit_depth(png, info) != 8
        || !png_get_valid(png, info, PNG_INFO_sRGB) || png_get_valid(png, info, PNG_INFO_iCCP)) goto end;
    /* With no destination libpng validates the same rows using only its
     * existing capped working storage; no second decoded image is kept. */
    int passes = png_set_interlace_handling(png);
    for (int p = 0; p < passes; ++p)
        for (int y = 0; y < image->h; ++y)
            png_read_row(png, discard ? NULL : image->rgba + (size_t)y * image->w * 4, NULL);
    png_read_end(png, info);
    ok = !r.n;
end:
    png_destroy_read_struct(&png, &info, NULL);
    return ok ? HD_READ_OK : r.no_memory ? HD_READ_SHORTAGE
                                         : HD_READ_DAMAGE;
}

bool hd_decode_rgba(HdImage* image, const unsigned char* bytes, size_t n, size_t scratch, int axis)
{
    return decode_rgba(image, bytes, n, scratch, axis, false) == HD_READ_OK;
}

static HdReadResult image_read(int folder, const char* path, const char* sha, HdImage* out, size_t staging, int axis)
{
    FILE* fp;
    const HdManifest root = { .root_fd = folder };
    HdReadResult result = hd_manifest_open_image_result(&fp, &root, path);
    if (result != HD_READ_OK) return result;
    unsigned char* bytes;
    size_t n;
    result = hd_read_bytes(&bytes, &n, fp, staging ? staging - 1 : 0);
    fclose(fp);
    if (result != HD_READ_OK) return result;
    char digest[65];
    hash(digest, bytes, n);
    result = strcmp(digest, sha)
        ? HD_READ_DAMAGE
        : decode_rgba(out, bytes, n, staging - n, axis, !out->rgba);
    free(bytes);
    return result;
}

HdReadResult hd_image_read(const HdManifest* root, json_t* frame, HdImage* out, size_t staging, int axis)
{
    return image_read(root->root_fd, json_string_value(json_object_get(frame, "image")),
        json_string_value(json_object_get(frame, "image_sha256")), out, staging, axis);
}

static int num(json_t *o, const char *key) { return (int)json_number_value(json_object_get(o,key)); }
static int item(json_t* o, const char* key, size_t i) { return (int)json_number_value(json_array_get(json_object_get(o, key), i)); }

typedef struct {
    int rotation, frame;
    int w, h, x, y, dx, dy;
    const char* image;
    char sha[65];
} Frame;

static size_t frame_count(const Row* row)
{
    return row->art ? row->art->frames : json_array_size(json_object_get(row->json, "frames"));
}

/* False for a frame of another palette. Both forms passed the same check. */
static bool frame_at(const Row* row, size_t i, int palette, Frame* out)
{
    if (row->art) {
        const HdPartFrame* f = &row->table->frames[row->art->first + i];
        if (f->palette != palette) return false;
        *out = (Frame) { f->rotation, f->frame, f->size[0], f->size[1], f->anchor[0], f->anchor[1], f->offset[0], f->offset[1],
            .image = row->table->strings + f->image };
        hd_digest_text(out->sha, f->image_sha256);
        return true;
    }
    json_t* f = json_array_get(json_object_get(row->json, "frames"), i);
    if (num(f, "palette") != palette) return false;
    *out = (Frame) { num(f, "rotation"), num(f, "frame"), item(f, "logical_size", 0), item(f, "logical_size", 1),
        item(f, "anchor", 0), item(f, "anchor", 1), item(f, "offset", 0), item(f, "offset", 1),
        .image = json_string_value(json_object_get(f, "image")) };
    memcpy(out->sha, json_string_value(json_object_get(f, "image_sha256")), sizeof(out->sha));
    return true;
}

static bool frame_fits(const Frame* f, const HdGeometry* g)
{
    return f->w == g->w && f->h == g->h && f->x == g->x && f->y == g->y && f->dx == g->dx && f->dy == g->dy
        && g->w >= 1 && g->h >= 1 && g->w <= cfg.axis / 2 && g->h <= cfg.axis / 2;
}

static HdReadResult frame_read(const Row* row, const Frame* f, HdImage* out)
{
    return image_read(row->folder, f->image, f->sha, out, cfg.stage, cfg.axis);
}

/* A set part answers for what reading it came to; a v1 root has no such state. */
static Miss read_miss(const Row* row, HdReadResult result)
{
    if (!cfg.store) return MISS_SEQUENCE;
    hd_part_report(cfg.store, row->part, result);
    if (result == HD_READ_DAMAGE) drop_quarantined();
    return result == HD_READ_SHORTAGE ? MISS_SHORTAGE : MISS_DAMAGE;
}

/* A true answer must be closed before the call that asked returns. */
static bool row_open(Row* out, size_t candidate, const char* path, const char* sha, const HdShape* shape, Miss* miss)
{
    if (cfg.store) {
        uint32_t number = hd_set_row(cfg.store->set, path);
        if (!number || !declared_source(path, sha)) return false;
        uint32_t part = cfg.store->set->arts[number - 1].part;
        HdPartLease lease;
        HdPartResult result = hd_part_lease(cfg.store, part, &lease);
        if (result == HD_PART_DAMAGE) drop_quarantined();
        if (result != HD_PART_OPEN) {
            *miss = result == HD_PART_NOT_SHOWN ? MISS_PENDING
                : result == HD_PART_SHORTAGE    ? MISS_SHORTAGE
                : result == HD_PART_NO_ROOM     ? MISS_METADATA
                                                : MISS_DAMAGE;
            return false;
        }
        const HdPartArt* art = hd_part_art(lease.table, number); /* the lease proved that it exists */
        *out = (Row) { .folder = lease.folder, .table = lease.table, .art = art, .part = part };
        if (art->scale == 2 && art->rotations == shape->rot && art->count == shape->count && art->fps == shape->fps
            && art->action == shape->action) return true;
        row_close(out);
        return false;
    }
    const HdManifest* root = &cfg.roots[candidate];
    json_t* resource = json_object_get(root->by_art, path);
    if (!resource || strcmp(json_string_value(json_object_get(resource, "source_sha256")), sha)
        || num(resource, "scale") != 2 || num(resource, "rotations") != shape->rot
        || num(resource, "frames_per_rotation") != shape->count || num(resource, "fps") != shape->fps
        || num(resource, "action_frame") != shape->action) return false;
    *out = (Row) { .folder = root->root_fd, .json = resource };
    return true;
}

static void row_close(const Row* row)
{
    if (row->art) hd_part_return(cfg.store, row->part);
}

/* Return the complete group's resident charge before any eviction. The
 * manifest has already checked unique, in-range tuples. */
static size_t group_charge(const Row* row, const HdShape* shape, int palette)
{
    int frames = shape->rot * shape->count;
    size_t total = sizeof(HdGroup) + frames * sizeof(HdImage);
    if (total > cfg.limit) return 0;
    int count = 0;
    size_t n = frame_count(row);
    Frame f;
    for (size_t i = 0; i < n; ++i) {
        if (!frame_at(row, i, palette, &f)) continue;
        HdGeometry g;
        memcpy(&g, shape->geometry + (size_t)(f.rotation * shape->count + f.frame) * sizeof(g), sizeof(g));
        if (!frame_fits(&f, &g)) return 0;
        size_t bytes = (size_t)g.w * g.h * 16;
        if (bytes > 64 * MIB || bytes > cfg.limit - total) return 0;
        total += bytes;
        ++count;
    }
    return count == frames ? total : 0;
}

static HdReadResult group_valid_pngs(const Row* row, int palette)
{
    size_t n = frame_count(row);
    Frame f;
    for (size_t i = 0; i < n; ++i) {
        if (!frame_at(row, i, palette, &f)) continue;
        HdImage discard = { .w = 2 * f.w, .h = 2 * f.h };
        HdReadResult result = frame_read(row, &f, &discard);
        if (result != HD_READ_OK) return result;
    }
    return HD_READ_OK;
}

/* All frames of a character are needed before the next picture, 80 of them or
 * more. Each file is read, checked and decoded on its own, so every processor
 * core takes the next one. Nothing here touches the budget or the store. */
typedef struct {
    const Row* row;
    HdGroup* group;
    const Frame* frames;
    int count;
    SDL_AtomicInt next;
    HdReadResult* results;
} FrameWork;

static int SDLCALL frames_work(void* data)
{
    FrameWork* work = data;
    for (int i; (i = SDL_AddAtomicInt(&work->next, 1)) < work->count;) {
        const Frame* f = &work->frames[i];
        work->results[i] = frame_read(work->row, f, &work->group->images[f->rotation * work->group->count + f->frame]);
    }
    return 0;
}

/* The first bad frame decides, whichever core finished first. */
static HdReadResult frames_read(const Row* row, HdGroup* g, const Frame* frames, int count)
{
    enum { HELPERS = 7,
        ALONE = 4 };
    SDL_Thread* helpers[HELPERS] = { 0 };
    FrameWork work = { .row = row, .group = g, .frames = frames, .count = count, .results = calloc(count, sizeof(HdReadResult)) };
    if (!work.results) return HD_READ_SHORTAGE;
    int cores = count < ALONE ? 0 : SDL_min(SDL_min(SDL_GetNumLogicalCPUCores(), count) - 1, HELPERS);
    /* A thread that does not start leaves its share to the others. */
    for (int i = 0; i < cores; ++i)
        helpers[i] = SDL_CreateThread(frames_work, "hd-frames", &work);
    frames_work(&work);
    for (int i = 0; i < cores; ++i)
        SDL_WaitThread(helpers[i], NULL);
    HdReadResult result = HD_READ_OK;
    for (int i = 0; result == HD_READ_OK && i < count; ++i)
        result = work.results[i];
    free(work.results);
    return result;
}

static HdGroup* load(const Row* row, HdSource* s, const HdShape* shape, int palette, Miss* miss)
{
    size_t total = group_charge(row, shape, palette);
    if (!total) return NULL;
    if (!room_for(total)) {
        *miss = MISS_ROOM;
        return NULL;
    }
    /* Under pressure, reject bad files before disturbing the LRU. Read
     * again with the same digest check when decoding the admitted group. */
    HdReadResult result = fits(total) ? HD_READ_OK : group_valid_pngs(row, palette);
    if (result != HD_READ_OK) {
        if (cfg.store) *miss = read_miss(row, result);
        return NULL;
    }
    if (!reserve(total)) {
        *miss = MISS_ROOM;
        return NULL;
    }
    int n = s->rot * s->count, done = 0;
    size_t charge = sizeof(HdGroup) + n * sizeof(HdImage), count = frame_count(row);
    HdGroup* g = calloc(1, charge);
    if (!g) {
        if (cfg.store) *miss = read_miss(row, HD_READ_SHORTAGE);
        return NULL;
    }
    g->epoch = epoch;
    g->rot = s->rot; g->count = s->count; g->refs = 1; g->charge = charge; cfg.used += charge;
    Frame f;
    Frame* wanted = malloc(n * sizeof(*wanted));
    if (!wanted) {
        if (cfg.store) *miss = read_miss(row, HD_READ_SHORTAGE);
        goto miss;
    }
    for (size_t i = 0; i < count; ++i) {
        if (!frame_at(row, i, palette, &f)) continue;
        int k = f.rotation * s->count + f.frame; /* envelope already range-checked */
        HdImage *out = &g->images[k];
        if (done == n || out->rgba || !frame_fits(&f, &s->geometry[k])) goto miss;
        out->w = 2 * f.w;
        out->h = 2 * f.h;
        size_t bytes = (size_t)out->w * out->h * 4;
        if (bytes > 64 * MIB || !fits(bytes)) goto miss;
        if (!(out->rgba = calloc(1, bytes))) {
            if (cfg.store) *miss = read_miss(row, HD_READ_SHORTAGE);
            goto miss;
        }
        g->charge += bytes; cfg.used += bytes;
        wanted[done++] = f;
    }
    if (done < n) goto miss;
    result = frames_read(row, g, wanted, n);
    if (result == HD_READ_OK) {
        free(wanted);
        return g;
    }
    if (cfg.store) *miss = read_miss(row, result);
miss:
    free(wanted);
    hd_group_release(g);
    return NULL;
}

/* What only a new listing can change is not tried again before it. */
static bool group_held(HdSource* s, int p)
{
    unsigned round = hd_source_round() << 8;
    if ((s->tried & ~0xffu) != round) s->tried = round | (s->tried & 15);
    return s->tried & (16u << p);
}

HdGroup *hd_group_pin(HdSource *s, int p) {
    if (!s || s->epoch != epoch || p < 0 || p >= 4) return NULL;
    if (quarantined(s)) {
        sequence_original(s->path, p, miss_reasons[MISS_DAMAGE]);
        return NULL;
    }
    if (!(s->tried & (1u << p)) && !group_held(s, p)) {
        const HdShape shape = { s->rot, s->count, s->fps, s->action, (const unsigned char*)s->geometry };
        Miss miss = MISS_SEQUENCE;
        for (size_t i = 0; i < cfg.count && !s->groups[p]; ++i) {
            Row row;
            if (!row_open(&row, i, s->path, s->sha, &shape, &miss)) continue;
            s->groups[p] = load(&row, s, &shape, p, &miss);
            row_close(&row);
        }
        /* MISS_ROOM is set only when room_for/reserve refuses the candidate;
         * actual data/geometry refusals remain the ordinary sequence miss. */
        if (s->groups[p] || miss == MISS_SEQUENCE)
            s->tried |= 1u << p;
        else if (miss != MISS_ROOM)
            s->tried |= 16u << p;
        if (!s->groups[p]) sequence_original(s->path, p, miss_reasons[miss]);
    }
    HdGroup* group = s->groups[p];
    if (group) {
        if (!group->owner) {
            group->owner = s;
            group->palette = p;
            group_append(group);
        } else {
            group_use(group);
        }
        ++group->refs;
    }
    return s->groups[p];
}

/* Borrow only an already verified group; never hash or decode at blit. */
const HdImage* hd_static_frame(HdSource* s, int palette, int direction, int frame)
{
    if (!scenery || !s || palette < 0 || palette >= 4 || quarantined(s)) return NULL;
    HdGroup* group = s->groups[palette];
    const HdImage* image = hd_group_frame(group, s->rot == 1 ? 0 : direction, frame);
    if (image) group_use(group);
    return image;
}

const HdImage *hd_group_frame(const HdGroup *g, int d, int f) {
    return g && g->epoch == epoch && d >= 0 && d < g->rot && f >= 0 && f < g->count ? &g->images[d*g->count+f] : NULL;
}
