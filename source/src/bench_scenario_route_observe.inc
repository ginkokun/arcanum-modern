/* Private bench walk call counts. No script output, identity, or return value
 * is part of the numeric evidence. This does not start a walk or a script. */
enum {
    ROUTE_WALK_ATTACHMENTS = 36,
    ROUTE_WALK_PORTAL = 0,
    ROUTE_WALK_CRITTER = 1,
    ROUTE_WALK_OTHER = 2,
    ROUTE_WALK_KINDS = 3,
};

typedef struct {
    int64_t hero; /* Only active between begin/end; never output. */
    bool complete;
    uint32_t scripts[ROUTE_WALK_ATTACHMENTS][ROUTE_WALK_KINDS];
} RouteWalkObserver;

static bool route_walk_begin(RouteWalkObserver* observer, int64_t hero)
{
    if (!hero || observer->hero) return false;
    *observer = (RouteWalkObserver) { .hero = hero, .complete = true };
    return true;
}

static bool route_walk_interested(const RouteWalkObserver* observer, int64_t triggerer, int64_t attachee)
{
    /* No object attachee (e.g. tile scripts) is not an object-type event. */
    return observer->hero && triggerer == observer->hero && attachee && attachee != observer->hero;
}

static void route_walk_count(RouteWalkObserver* observer, int attachment, int kind)
{
    if (!observer->hero) return;
    if (attachment < 0 || attachment >= ROUTE_WALK_ATTACHMENTS || kind < 0 || kind >= ROUTE_WALK_KINDS
        || observer->scripts[attachment][kind] == UINT32_MAX) {
        observer->complete = false;
        return;
    }
    ++observer->scripts[attachment][kind];
}

static bool route_walk_finish(RouteWalkObserver* observer,
    uint32_t scripts[ROUTE_WALK_ATTACHMENTS][ROUTE_WALK_KINDS])
{
    if (!observer->hero || !scripts) return false;
    for (unsigned i = 0; i < ROUTE_WALK_ATTACHMENTS; ++i) {
        for (unsigned kind = 0; kind < ROUTE_WALK_KINDS; ++kind)
            scripts[i][kind] = observer->scripts[i][kind];
    }
    observer->hero = 0;
    return observer->complete;
}
