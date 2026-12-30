#include "hd_target.h"

typedef struct {
    SDL_Surface *logical;
    HdTarget target;
    bool pending, was_valid;
    /* For the renderer's copy: see HdTargetUpdate. */
    SDL_Rect changed[HD_CHANGED_MAX];
    int changed_count;
    SDL_Point moved;
    /* The screen only: the window whose pixels it shows without a copy. */
    SDL_Surface* shared;
    uint64_t shared_order; /* of the window when it was last composed */
    bool shared_sent;
    /* A write that HD cannot repeat is under way: see hd_original_begin. */
    bool original;
    SDL_Rect before_rect;
    uint32_t* before;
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

/* Announced by hd_target_share and hd_target_move for the next write only. */
static bool next_shared, next_moved;

static Slot* lookup(SDL_Surface* s);

/* Give the screen its own pixels again. */
static void unshare(Slot* slot)
{
    if (!slot->shared) return;
    Slot* window = lookup(slot->shared);
    slot->shared = NULL;
    if (window && window->target.valid)
        SDL_memcpy(slot->target.pixels, window->target.pixels, (size_t)slot->target.pitch * slot->target.h);
    else
        slot->target.valid = false;
}

static void clear(Slot *slot)
{
    HdTarget *t = &slot->target;
    used -= (size_t)t->pitch * t->h;
    SDL_free(t->pixels);
    SDL_free(slot->before);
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

static Slot* lookup(SDL_Surface* s)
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
    if (!slot) return;
    for (size_t i = 0; i < SDL_arraysize(slots); ++i)
        if (slots[i].shared == s) unshare(&slots[i]);
    clear(slot);
}

/* Many small regions stay apart, so that a walking figure in one corner and a
 * lamp in another do not send everything between them. */
static void note_changed(Slot* slot, SDL_Rect r)
{
    for (int i = 0; i < slot->changed_count; ++i) {
        SDL_Rect both;
        SDL_GetRectUnion(&slot->changed[i], &r, &both);
        int64_t apart = (int64_t)slot->changed[i].w * slot->changed[i].h + (int64_t)r.w * r.h;
        if ((int64_t)both.w * both.h > apart && slot->changed_count < HD_CHANGED_MAX) continue;
        /* The larger region can now touch the others: start over with it. */
        slot->changed[i] = slot->changed[--slot->changed_count];
        r = both;
        i = -1;
    }
    slot->changed[slot->changed_count++] = r;
}

static void forget_changes(Slot* slot)
{
    slot->changed_count = 0;
    slot->moved = (SDL_Point) { 0, 0 };
}

void hd_target_move(SDL_Surface* s, int dx, int dy)
{
    Slot* slot = lookup(s);
    if (!slot || !limit || paused) return;
    const SDL_Rect whole = { 0, 0, slot->target.w, slot->target.h };
    SDL_Rect old[HD_CHANGED_MAX], r = whole;
    int count = slot->changed_count;
    SDL_memcpy(old, slot->changed, count * sizeof(*old));
    slot->changed_count = 0;
    slot->moved.x += 2 * dx;
    slot->moved.y += 2 * dy;
    next_moved = true;
    /* What was changed moves along; the uncovered edges are new. */
    for (int i = 0; i < count; ++i) {
        old[i].x += 2 * dx;
        old[i].y += 2 * dy;
        if (SDL_GetRectIntersection(&old[i], &whole, &r)) note_changed(slot, r);
    }
    if (dx) note_changed(slot, (SDL_Rect) { dx > 0 ? 0 : whole.w + 2 * dx, 0, 2 * SDL_abs(dx), whole.h });
    if (dy) note_changed(slot, (SDL_Rect) { 0, dy > 0 ? 0 : whole.h + 2 * dy, whole.w, 2 * SDL_abs(dy) });
    if (SDL_abs(slot->moved.x) >= whole.w || SDL_abs(slot->moved.y) >= whole.h) {
        forget_changes(slot);
        note_changed(slot, whole);
    }
}

bool hd_target_share(SDL_Surface* dst, SDL_Surface* src, const SDL_Rect* rect)
{
    SDL_Rect clip;
    if (!in_window || paused || dst == src || !SDL_GetSurfaceClipRect(dst, &clip) || clip.w != dst->w || clip.h != dst->h) return false;
    Slot *screen = lookup(dst), *window = lookup(src);
    /* The second lookup can suspend the pool. */
    if (!limit || !screen || !window || !window->target.valid
        || window->target.w != screen->target.w || window->target.h != screen->target.h) return false;
    if (screen->shared != src) {
        if (rect->x > 0 || rect->y > 0 || rect->x + rect->w < dst->w || rect->y + rect->h < dst->h) return false;
        screen->shared = src;
        screen->shared_sent = false;
    }
    screen->shared_order = window->target.order;
    next_shared = true;
    return true;
}

void hd_target_unshare(SDL_Surface* s)
{
    Slot* slot = lookup(s);
    if (slot) unshare(slot);
}

bool hd_target_take_update(SDL_Surface* s, HdTargetUpdate* out)
{
    Slot* slot = lookup(s);
    if (!slot) return false;
    Slot* from = slot;
    out->moved = (SDL_Point) { 0, 0 };
    out->count = 0;
    if (slot->shared) {
        from = lookup(slot->shared);
        if (!from || !from->target.valid) return false;
        out->pixels = from->target.pixels;
        /* Already drawn into, but not composed yet: keep the sent picture. */
        if (slot->shared_sent && from->target.order != slot->shared_order) return true;
        forget_changes(slot);
        if (!slot->shared_sent) {
            slot->shared_sent = true;
            forget_changes(from);
            note_changed(from, (SDL_Rect) { 0, 0, from->target.w, from->target.h });
        }
    }
    out->pixels = from->target.pixels;
    out->moved = from->moved;
    out->count = from->changed_count;
    SDL_memcpy(out->regions, from->changed, out->count * sizeof(*out->regions));
    forget_changes(from);
    return true;
}

static Slot *acquire(SDL_Surface *s)
{
    Slot *slot = lookup(s);
    if (slot || !limit) return slot;
    /* No padding: SDL would copy the picture once more before an upload.
     * Axis already bounded, so pitch * height fits in 32 bits. */
    int pitch = 8 * s->w;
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
    bool pool_full = false, shared = next_shared, moved = next_moved;
    next_shared = next_moved = false;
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
    if (!shared) unshare(slot);
    if (!moved) note_changed(slot, t->clip);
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
        slots[i].shared = NULL;
    }
}

/* Doubles the original pixels of the region, or only those that differ from
 * `before`. The rest of the picture keeps its HD pixels. */
static void double_region(SDL_Surface* s, Slot* slot, SDL_Rect r, const uint32_t* before)
{
    HdTarget* t = &slot->target;
    int left = r.x + r.w, right = r.x, top = r.y + r.h, bottom = r.y, pitch = s->pitch / 4;
    const uint32_t* now = (const uint32_t*)s->pixels + (size_t)r.y * pitch;
    for (int y = r.y; y < r.y + r.h; ++y, now += pitch) {
        const uint32_t* old = before ? before + (size_t)(y - r.y) * r.w - r.x : NULL;
        if (old && !SDL_memcmp(old + r.x, now + r.x, (size_t)r.w * 4)) continue;
        int from = r.x, to = r.x + r.w;
        while (old && old[from] == now[from])
            ++from;
        while (old && old[to - 1] == now[to - 1])
            --to;
        left = SDL_min(left, from);
        right = SDL_max(right, to);
        top = SDL_min(top, y);
        bottom = y + 1;
    }
    if (left >= right || serial == UINT64_MAX) return; /* only read */
    unshare(slot);
    t->order = ++serial;
    t->clip = (SDL_Rect) { 2 * left, 2 * top, 2 * (right - left), 2 * (bottom - top) };
    note_changed(slot, t->clip);
    for (int y = top; y < bottom; ++y) {
        const uint32_t* old = before ? before + (size_t)(y - r.y) * r.w - r.x : NULL;
        uint32_t* upper = t->pixels + (size_t)2 * y * (t->pitch / 4);
        uint32_t* lower = upper + t->pitch / 4;
        now = (const uint32_t*)s->pixels + (size_t)y * pitch;
        for (int x = left; x < right; ++x)
            if (!old || old[x] != now[x]) upper[2 * x] = upper[2 * x + 1] = lower[2 * x] = lower[2 * x + 1] = now[x];
    }
}

void hd_original_begin(SDL_Surface* src, SDL_Surface* dst, const SDL_Rect* rect)
{
    if (src) hd_write(src, dst, true, false);
    if (rejected || !hd_targets_follow(src, dst)) return;
    Slot* slot = lookup(dst);
    if (!slot || slot->original) return; /* the outer write covers this one */
    SDL_Rect r = { 0, 0, dst->w, dst->h };
    if (rect && !SDL_GetRectIntersection(rect, &r, &r)) return;
    slot->original = true;
    slot->before_rect = r;
    if (!slot->target.valid || slot->pending) return;
    /* Without this copy the whole region becomes the original. */
    slot->before = SDL_malloc((size_t)r.w * r.h * 4);
    for (int y = 0; slot->before && y < r.h; ++y)
        SDL_memcpy(slot->before + (size_t)y * r.w, (const uint32_t*)dst->pixels + (size_t)(r.y + y) * (dst->pitch / 4) + r.x, (size_t)r.w * 4);
}

void hd_original_end(SDL_Surface* dst)
{
    Slot* slot = lookup(dst);
    if (!slot || !slot->original) return;
    uint32_t* before = slot->before;
    slot->original = false;
    slot->before = NULL;
    if (rejected)
        (void)0;
    else if (slot->target.valid && !slot->pending)
        double_region(dst, slot, slot->before_rect, before);
    else
        hd_target_seed_original(dst);
    SDL_free(before);
}

void hd_original_region(SDL_Surface* dst, const SDL_Rect* rect, bool valid)
{
    Slot* slot = lookup(dst);
    const SDL_Rect whole = { 0, 0, dst->w, dst->h };
    SDL_Rect r;
    if (!slot || rejected || !SDL_GetRectIntersection(rect, &whole, &r)) return;
    if (!valid) {
        hd_target_seed_original(dst);
        return;
    }
    double_region(dst, slot, r, NULL);
    slot->pending = false;
    slot->target.valid = true;
}
