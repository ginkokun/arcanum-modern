/* Q4 trial: render-only state; never serialized or written to object fields. */
#ifdef ARC_WALK_SMOOTHING_TRIAL
enum { WALK_CAPACITY = 216 };
enum {
    WALK_CONTEXT,
    WALK_HIDDEN,
    WALK_FOLLOW,
    WALK_DISCONTINUITY,
    WALK_OVERLAP,
    WALK_SKIPPED,
    WALK_CAPACITY_REFUSED,
    WALK_REASON_COUNT
};

typedef struct WalkDraw {
    int64_t obj;
    int64_t x, y;
    int map;
    tig_art_id_t aid;
    uint64_t started;
    int interval, displacement_x, displacement_y;
    int dx, dy;
    bool active, blocked;
    TigRect last;
    int64_t origin_x, origin_y;
} WalkDraw;

static WalkDraw walk_draws[WALK_CAPACITY];
static unsigned long long walk_exclusions[WALK_REASON_COUNT];
static uint64_t walk_epoch;

static WalkDraw* walk_find(int64_t obj)
{
    for (int i = 0; i < WALK_CAPACITY; i++) {
        if (obj && walk_draws[i].obj == obj) return &walk_draws[i];
    }
    return NULL;
}

static WalkDraw* walk_allocate(int64_t obj)
{
    WalkDraw* entry = walk_find(obj);
    if (entry) return entry;
    for (int i = 0; i < WALK_CAPACITY; i++) {
        if (!walk_draws[i].obj) {
            walk_draws[i] = (WalkDraw) { .obj = obj };
            return &walk_draws[i];
        }
    }
    walk_exclusions[WALK_CAPACITY_REFUSED]++;
    return NULL;
}

static void walk_cancel(WalkDraw* entry, int reason)
{
    if (entry && entry->active) {
        entry->active = false;
        entry->blocked = true;
        walk_exclusions[reason]++;
    }
}

static bool walk_anchor(int64_t obj, int64_t* x, int64_t* y, tig_art_id_t* aid)
{
    if (!obj || !obj_handle_is_valid(obj)
        || !obj_type_is_critter(obj_field_int32_get(obj, OBJ_F_TYPE))
        || (obj_field_int32_get(obj, OBJ_F_FLAGS) & (OF_OFF | OF_DESTROYED | OF_EXTINCT | OF_DONTDRAW | OF_INVISIBLE))
        || (obj_field_int32_get(obj, OBJ_F_SPELL_FLAGS) & OSF_INVISIBLE)) return false;
    int64_t loc = obj_field_int64_get(obj, OBJ_F_LOCATION);
    if (roof_is_covered_loc(loc, true)) return false;
    int64_t ox, oy;
    location_xy(loc, x, y);
    location_origin_get(&ox, &oy);
    *x += obj_field_int32_get(obj, OBJ_F_OFFSET_X) - ox;
    *y += obj_field_int32_get(obj, OBJ_F_OFFSET_Y) - oy;
    *aid = obj_field_int32_get(obj, OBJ_F_CURRENT_AID);
    return true;
}

static bool walk_aid(tig_art_id_t aid)
{
    int anim = tig_art_id_anim_get(aid);
    return anim == TIG_ART_ANIM_WALK || anim == TIG_ART_ANIM_RUN;
}

/* Signed nearest whole pixel, no extrapolation and no per-reader clock. */
static int walk_remaining(int displacement, uint64_t elapsed, int interval)
{
    if (interval <= 0 || elapsed >= (uint64_t)interval) return 0;
    int remain = (int)((uint64_t)interval - elapsed);
    int magnitude = (abs(displacement) * remain + interval / 2) / interval;
    return displacement > 0 ? -magnitude : magnitude;
}

ObjectWalkSample object_walk_sample_begin(int64_t obj)
{
    ObjectWalkSample sample = { .obj = obj, .map = map_current_map(), .started = SDL_GetTicks(), .epoch = walk_epoch };
    int reason = WALK_CONTEXT;
    if (modern_walk_smoothing_allowed() && !sub_4B8040(obj) && map_is_valid() && !gamelib_in_load() && !gamelib_in_reset()) {
        reason = WALK_HIDDEN;
        if (walk_anchor(obj, &sample.x, &sample.y, &sample.aid)) {
            reason = WALK_FOLLOW;
            if (!modern_follow_actor_compensated(obj)) {
                reason = WALK_SKIPPED;
                sample.valid = walk_aid(sample.aid);
            }
        }
    }
    if (!sample.valid) {
        WalkDraw* e = walk_find(obj);
        if (e && e->active)
            walk_cancel(e, reason);
        else
            walk_exclusions[reason]++;
    }
    return sample;
}

void object_walk_sample_end(ObjectWalkSample sample, int interval, bool continued)
{
    if (!sample.valid) return;
    if (sample.epoch != walk_epoch) {
        walk_exclusions[WALK_CONTEXT]++;
        return;
    }
    WalkDraw* entry = walk_find(sample.obj);
    int64_t x, y;
    tig_art_id_t aid;
    int reason = WALK_CONTEXT;
    if (!modern_walk_smoothing_allowed() || !map_is_valid() || map_current_map() != sample.map) goto excluded;
    reason = WALK_SKIPPED;
    if (!continued || !walk_anchor(sample.obj, &x, &y, &aid) || !walk_aid(aid)
        || aid != tig_art_id_frame_inc(sample.aid)) goto excluded;
    if (modern_follow_actor_compensated(sample.obj)) {
        reason = WALK_FOLLOW;
        goto excluded;
    }
    reason = WALK_DISCONTINUITY;
    if ((entry && entry->active && (entry->x != sample.x || entry->y != sample.y || entry->aid != sample.aid))
        || interval < 30 || interval > 800 || llabs(x - sample.x) > 48 || llabs(y - sample.y) > 48) goto excluded;
    int dx = (int)(x - sample.x), dy = (int)(y - sample.y);
    TigArtFrameData data;
    if (tig_art_frame_data(aid, &data) != TIG_OK || dx != data.offset_x || dy != data.offset_y) goto excluded;
    reason = WALK_OVERLAP;
    if (entry && (entry->blocked || (entry->active && (walk_remaining(entry->displacement_x, sample.started - entry->started, entry->interval) || walk_remaining(entry->displacement_y, sample.started - entry->started, entry->interval))))) goto excluded;
    if (!dx && !dy) {
        if (entry) entry->active = false;
        return;
    }
    entry = walk_allocate(sample.obj);
    if (!entry) return;
    entry->active = true;
    entry->x = x;
    entry->y = y;
    entry->map = sample.map;
    entry->aid = aid;
    entry->started = sample.started;
    entry->interval = interval;
    entry->displacement_x = dx;
    entry->displacement_y = dy;
    return;

excluded:
    walk_exclusions[reason]++;
    if (entry) {
        entry->active = false;
        entry->blocked = true;
    }
}

static void walk_offset(int64_t obj, int* dx, int* dy)
{
    WalkDraw* e = walk_find(obj);
    if (e && modern_follow_actor_compensated(obj)) e = NULL;
    *dx = e ? e->dx : 0;
    *dy = e ? e->dy : 0;
}

static void walk_invalidate(TigRect r)
{
    if (object_iso_invalidate_rect && r.width > 0 && r.height > 0) {
        /* Same conservative padding as Follow; test incremental vs full. */
        r.x -= 56;
        r.y -= 56;
        r.width += 112;
        r.height += 112;
        object_iso_invalidate_rect(&r);
    }
}

void object_walk_tick(void)
{
    uint64_t now = SDL_GetTicks(); /* exactly one time sample for this frame */
    int64_t ox, oy;
    location_origin_get(&ox, &oy);
    bool context = modern_walk_smoothing_allowed() && map_is_valid() && !gamelib_in_load() && !gamelib_in_reset();
    for (int i = 0; i < WALK_CAPACITY; i++) {
        WalkDraw* e = &walk_draws[i];
        if (!e->obj) continue;
        int64_t x, y;
        tig_art_id_t aid;
        bool valid = map_is_valid() && map_current_map() == e->map && walk_anchor(e->obj, &x, &y, &aid);
        if (!context || sub_4B8040(e->obj) || map_current_map() != e->map)
            walk_cancel(e, WALK_CONTEXT);
        else if (!valid)
            walk_cancel(e, WALK_HIDDEN);
        else if (modern_follow_actor_compensated(e->obj))
            walk_cancel(e, WALK_FOLLOW);
        else if (x != e->x || y != e->y || aid != e->aid || !walk_aid(aid))
            walk_cancel(e, WALK_SKIPPED);
        int nx = e->active ? walk_remaining(e->displacement_x, now - e->started, e->interval) : 0;
        int ny = e->active ? walk_remaining(e->displacement_y, now - e->started, e->interval) : 0;
        if (e->dx || e->dy || nx || ny) {
            walk_invalidate(e->last);
            TigRect shifted = e->last;
            if (shifted.width > 0 && shifted.height > 0) {
                shifted.x += (int)(ox - e->origin_x);
                shifted.y += (int)(oy - e->origin_y);
                walk_invalidate(shifted);
            }
            if (valid) {
                TigRect baseline;
                object_get_rect(e->obj, 0x7, &baseline);
                walk_invalidate(baseline);
                e->last = baseline;
                if (baseline.width > 0 && baseline.height > 0) {
                    e->last.x += nx;
                    e->last.y += ny;
                    walk_invalidate(e->last);
                }
            }
        }
        e->dx = nx;
        e->dy = ny;
        e->origin_x = ox;
        e->origin_y = oy;
        if (!nx && !ny) *e = (WalkDraw) { 0 };
    }
}

void object_walk_reset(void)
{
    walk_epoch++;
    for (int i = 0; i < WALK_CAPACITY; i++) {
        WalkDraw* e = &walk_draws[i];
        if (e->obj) {
            walk_invalidate(e->last);
            if (e->active) walk_exclusions[WALK_CONTEXT]++;
        }
        *e = (WalkDraw) { 0 };
    }
}

/* Destruction retains the last rectangle until the next display tick. */
static void walk_destroyed(int64_t obj)
{
    walk_cancel(walk_find(obj), WALK_HIDDEN);
}

static void walk_pick_log(int64_t obj, int x, int y, const TigRect* baseline)
{
    int dx, dy;
    walk_offset(obj, &dx, &dy);
    if ((!dx && !dy) || baseline->width <= 0 || baseline->height <= 0) return;
    bool near_baseline = x >= baseline->x - 2 && x < baseline->x + baseline->width + 2
        && y >= baseline->y - 2 && y < baseline->y + baseline->height + 2;
    bool near_picture = x >= baseline->x + dx - 2 && x < baseline->x + dx + baseline->width + 2
        && y >= baseline->y + dy - 2 && y < baseline->y + dy + baseline->height + 2;
    if (!near_baseline && !near_picture) return;
    static uint64_t window;
    static int count;
    uint64_t now = SDL_GetTicks();
    if (now - window >= 1000) {
        window = now;
        count = 0;
    }
    if (count++ < 20) fprintf(stderr, "ARC_WALK_PICK lag=%d,%d\n", dx, dy);
}

static void walk_report(void)
{
    fprintf(stderr, "ARC_WALK_TRIAL context=%llu hidden=%llu follow=%llu discontinuity=%llu overlap=%llu skipped=%llu capacity=%llu\n",
        walk_exclusions[WALK_CONTEXT], walk_exclusions[WALK_HIDDEN], walk_exclusions[WALK_FOLLOW],
        walk_exclusions[WALK_DISCONTINUITY], walk_exclusions[WALK_OVERLAP], walk_exclusions[WALK_SKIPPED], walk_exclusions[WALK_CAPACITY_REFUSED]);
}
#else
static void walk_offset(int64_t obj, int* dx, int* dy)
{
    (void)obj;
    *dx = *dy = 0;
}
#endif

void object_get_draw_rect(int64_t obj, unsigned int flags, TigRect* rect)
{
    object_get_rect(obj, flags, rect);
    if (rect->width > 0 && rect->height > 0) {
        int dx, dy;
        walk_offset(obj, &dx, &dy);
        rect->x += dx;
        rect->y += dy;
    }
}

static void object_draw_anchor_offset(int64_t obj, int* dx, int* dy)
{
    modern_follow_actor_render_offset(obj, dx, dy);
    if (!*dx && !*dy) walk_offset(obj, dx, dy);
}
