#include "hd_target.h"

typedef struct {
    SDL_Surface *logical;
    HdTarget target;
    bool pending, was_valid;
} Slot;

static Slot slots[16];
static size_t used, limit, peak_used;
size_t hd_targets_peak_bytes(void) { return peak_used; }
static int axis;
static bool in_window, suspended, exhausted, paused;
bool hd_front_incomplete;
bool hd_transition;
size_t hd_transition_peak;
unsigned hd_failed_count;
static SDL_Surface *failed[16];
/* Only the front itself can be repaired from the retained inputs. */
bool hd_inputs_ready(SDL_Surface *front) { return !hd_failed_count || (hd_failed_count == 1 && failed[0] == front); }
void hd_write(SDL_Surface *src, SDL_Surface *dst, bool ok, bool overwrite) {
    if ((!limit && !suspended && !hd_failed_count && !hd_transition) || hd_failed_count > SDL_arraysize(failed)) return;
    unsigned pos = hd_failed_count;
    for (unsigned i = 0; i < hd_failed_count; ++i) {
        SDL_Surface *bad = failed[i];
        if (src) {
            uintptr_t a = (uintptr_t)src->pixels, b = (uintptr_t)bad->pixels;
            if (a < b ? b-a < (uint64_t)src->pitch*src->h : a-b < (uint64_t)bad->pitch*bad->h) ok = false;
        }
        if (dst == bad) pos = i;
    }
    if (!ok) {
        hd_front_incomplete = true;
        if (dst && !in_window && pos == hd_failed_count
            && ++hd_failed_count <= SDL_arraysize(failed)) failed[pos] = dst;
    } else if (!in_window && overwrite && pos < hd_failed_count) failed[pos] = failed[--hd_failed_count];
}
bool hd_targets_enabled(void) { return !paused && (limit || suspended); }
bool hd_targets_paused(void) { return paused; }
void hd_targets_pause(bool pause) { paused = pause; }
bool hd_targets_exhausted(void) { return exhausted; }
bool hd_targets_pending(void) {
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) if (slots[i].pending) return true;
    return false;
}
static uint64_t serial, rejections;
static bool rejected;

static void clear(Slot *slot)
{
    HdTarget *t = &slot->target;
    used -= (size_t)t->pitch * t->h;
    SDL_free(t->pixels);
    *slot = (Slot){0};
}

/* A full-screen picture doubled in both directions takes 16 bytes per screen
 * pixel, and the game keeps several of them at once: the frame, the world and
 * a menu page over it. A fixed 64 MiB holds two at 1920x1080 but only one at
 * 2560x1440, where HD then never started. Memory is taken only when used. */
size_t hd_targets_budget(const SDL_Surface* screen)
{
    size_t bytes = screen && screen->w > 0 && screen->h > 0
        ? HD_TARGETS_SCREENS * 16 * (size_t)screen->w * (size_t)screen->h
        : 0;
    return SDL_clamp(bytes, (size_t)HD_TARGETS_MIN, (size_t)HD_TARGETS_MAX);
}

void hd_targets_configure(size_t bytes, int renderer_axis)
{
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) clear(&slots[i]);
    limit = SDL_min(bytes, (size_t)HD_TARGETS_MAX);
    axis = SDL_clamp(renderer_axis, 0, 16384);
    in_window = suspended = exhausted = paused = false;
    rejections = 0;
    rejected = false;
}

size_t hd_targets_bytes(void) { return used; }
void hd_targets_window(bool composing) { in_window = composing; }

static Slot *lookup(SDL_Surface *s)
{
    if (!limit || !s) return NULL;
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) {
        SDL_Surface *other = slots[i].logical;
        if (!other) continue;
        if (other == s) return &slots[i];
        /* A second wrapper over the same storage is not an independent target. */
        uintptr_t a = (uintptr_t)s->pixels, b = (uintptr_t)other->pixels;
        if (a < b ? b - a < (uint64_t)s->pitch * s->h : a - b < (uint64_t)other->pitch * other->h) {
            hd_targets_configure(0, 0);
            suspended = true;
            break;
        }
    }
    return NULL;
}

const HdTarget *hd_target_get(SDL_Surface *s)
{
    Slot *slot = lookup(s);
    return slot ? &slot->target : NULL;
}

void hd_target_release(SDL_Surface *s)
{
    hd_write(NULL, s, true, true);
    Slot *slot = lookup(s);
    if (slot) clear(slot);
}

static Slot *acquire(SDL_Surface *s)
{
    Slot *slot = lookup(s);
    if (slot || !limit) return slot;
    /* Axis already bounded, so even padded pitch * height fits in 32 bits. */
    int pitch = (8 * s->w + 63) & ~63;
    size_t bytes = (size_t)pitch * (2 * s->h);
    if (bytes > limit - used) return NULL;
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) {
        if (slots[i].logical) continue;
        uint32_t *pixels = SDL_malloc(bytes);
        if (!pixels) break;
        used += bytes;
        if (used > peak_used) peak_used = used;
        if (hd_transition && used > hd_transition_peak) hd_transition_peak = used;
        slots[i].logical = s;
        slots[i].target = (HdTarget){.pixels=pixels, .w=2*s->w, .h=2*s->h,
            .pitch=pitch, .generation=serial};
        return &slots[i];
    }
    return NULL;
}

static const HdTarget *begin(SDL_Surface *s, const TigRect *rect, bool physical)
{
    bool pool_full = false;
    if (!limit || paused) return NULL;
    if (!s || s->format != SDL_PIXELFORMAT_XRGB8888 || !s->pixels ||
        s->w <= 0 || s->h <= 0 || s->w > axis / 2 || s->h > axis / 2 ||
        s->pitch < 4 * s->w || serial == UINT64_MAX) goto suspend;

    TigRect r = rect ? *rect : (TigRect){0, 0, s->w, s->h};
    SDL_Rect bounds = {0, 0, s->w, s->h};
    /* A NULL legacy rect denotes raw CPU access, unconstrained by SDL. */
    if ((physical || rect) && !SDL_GetSurfaceClipRect(s, &bounds)) goto suspend;
    int x = SDL_max(bounds.x, r.x), y = SDL_max(bounds.y, r.y);
    int64_t right = SDL_min(bounds.x + bounds.w, (int64_t)r.x + r.width);
    int64_t bottom = SDL_min(bounds.y + bounds.h, (int64_t)r.y + r.height);
    if (right <= x || bottom <= y) return NULL;

    ++serial;
    Slot *slot = acquire(s);
    if (!slot) {
        /* Only capacity (bytes, slots) or malloc can fail with a live pool.
         * Aliasing already suspended it in lookup; geometry never gets here. */
        pool_full = limit != 0;
        goto suspend;
    }
    HdTarget *t = &slot->target;
    t->clip = (SDL_Rect){2*x, 2*y, 2*(right-x), 2*(bottom-y)};
    t->order = serial;
    slot->pending = physical;
    slot->was_valid = t->valid;
    t->valid = false;
    return t;

suspend:
    hd_targets_configure(0, 0);
    suspended = true;
    exhausted = pool_full;
    return NULL;
}

const HdTarget *hd_target_begin(SDL_Surface *s, const TigRect *rect)
{
    return begin(s, rect, true);
}

void hd_target_finish(SDL_Surface *s, uint64_t order, bool overwrite)
{
    Slot *slot = lookup(s);
    if (!slot || !slot->pending || slot->target.order != order) return;
    HdTarget *t = &slot->target;
    slot->pending = false;
    t->valid = !rejected && (slot->was_valid || (overwrite && t->clip.w == t->w && t->clip.h == t->h));
}

/* The logical surface must be a complete original. A recovery caller may
 * use this only for the authoritative world, before its full redraw. */
bool hd_target_seed_original(SDL_Surface* s)
{
    if (!s || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)) return false;
    const HdTarget* t = hd_target_begin(s, NULL);
    if (!t) return false;
    for (int y = 0; y < t->h; ++y) {
        const uint32_t* p = (const uint32_t*)s->pixels + y / 2 * (s->pitch / 4);
        uint32_t* q = t->pixels + y * (t->pitch / 4);
        for (int x = 0; x < t->w; ++x)
            q[x] = p[x / 2];
    }
    hd_target_finish(s, t->order, true);
    return t->valid;
}

/* Only the synchronous logical half of a known paired ART draw. */
SDL_Surface *hd_art_destination;
bool hd_targets_follow(SDL_Surface *src, SDL_Surface *dst)
{
    return !paused && limit && (!hd_art_destination || dst != hd_art_destination) && (in_window || lookup(src) || lookup(dst));
}

uint64_t hd_targets_rejections(void) { return rejections; }
bool hd_targets_rejected(void) { return rejected; }

void hd_targets_classic_presented(void)
{
    if (!rejected) return;
    /* Discard even writes begun after the fault. All targets stay invalid
     * until a new full overwrite; a late acknowledgement cannot repair them. */
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) slots[i].pending = false;
    rejected = false;
}

void hd_targets_reject(void)
{
    /* A later full overwrite must not hide an unsupported operation this frame. */
    rejected = true;
    if (rejections != UINT64_MAX) ++rejections;
    for (size_t i = 0; i < SDL_arraysize(slots); ++i) {
        slots[i].target.valid = false;
        slots[i].pending = false;
    }
}

void hd_target_legacy(SDL_Surface *src, SDL_Surface *dst, const TigRect *rect)
{
    if (src) hd_write(src, dst, true, false);
    if (hd_targets_follow(src, dst) && begin(dst, rect, false)) hd_targets_reject();
}
