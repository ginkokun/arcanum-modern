/* Private proof composition tested with authored callbacks. No integration
 * with the stock preview, animation, object getters or game tick yet. */

enum { ROUTE_SURVEY_ATTACHMENTS = 36 }; /* M13 SAP_EXAMINE through SAP_CRITICAL_MISS. */

typedef enum {
    ROUTE_PORTAL_UNKNOWN,
    ROUTE_PORTAL_OPEN,
    ROUTE_PORTAL_CLOSED,
} RouteSurveyPortal;

typedef bool (*RouteSurveyAttachment)(unsigned index, bool* attached, void* context);

typedef enum {
    ROUTE_PORTAL_PROVED_OPEN,
    ROUTE_PORTAL_METADATA_UNKNOWN,
    ROUTE_PORTAL_HAS_ATTACHMENT,
    ROUTE_PORTAL_CLOSED_NO_ATTACHMENT_UNPROVEN,
} RouteSurveyPortalProof;

static RouteSurveyPortalProof route_survey_portal_proof(RouteSurveyPortal portal, RouteSurveyAttachment attachment,
    void* context)
{
    if (portal == ROUTE_PORTAL_OPEN) return ROUTE_PORTAL_PROVED_OPEN;
    if (portal != ROUTE_PORTAL_CLOSED || !attachment) return ROUTE_PORTAL_METADATA_UNKNOWN;

    /* For even a completely scriptless closed door, M13 traversal can read
     * the facing neighbor outside the proved window. Check all attachments
     * through the injected, prototype-aware reader, but do not assume that
     * their absence proves the remaining traversal safe. */
    bool complete = true, any = false;
    for (unsigned index = 0; index < ROUTE_SURVEY_ATTACHMENTS; ++index) {
        bool attached = false;
        if (!attachment(index, &attached, context)) complete = false;
        if (attached) any = true;
    }
    if (any) return ROUTE_PORTAL_HAS_ATTACHMENT;
    if (!complete) return ROUTE_PORTAL_METADATA_UNKNOWN;
    return ROUTE_PORTAL_CLOSED_NO_ATTACHMENT_UNPROVEN;
}

typedef struct {
    unsigned not_resident, door_script_possible, camera_unproven, time_budget, clearance, clearance_unproven;
} RouteSurveyReasons;

typedef enum {
    ROUTE_GATE_EXCLUDED,
    ROUTE_GATE_ADMITTED,
    ROUTE_GATE_INVALID,
    ROUTE_GATE_WINDOW_MISMATCH,
} RouteSurveyProof;

typedef bool (*RouteSurveyDoors)(RouteSurveyBox box, void* context);
typedef bool (*RouteSurveyCamera)(RouteSurveyTile target, void* context);
typedef RouteSurveyPreview (*RouteSurveyWindowPreview)(RouteSurveyTile target,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, int* observed_width,
    int* observed_height, void* context);

typedef struct {
    RouteSurveyResident resident;
    RouteSurveyDoors doors;
    RouteSurveyCamera camera;
    RouteSurveyWindowPreview preview;
    void* context;
    RouteSurveyCheck occupancy; /* If present, checked after doors/camera. */
} RouteSurveyCallbacks;

/* Each halo row must be covered by the union of the two inclusive
 * Chebyshev census squares, not merely by their bounding rectangle. */
static bool route_survey_census_covers(RouteSurveyBox halo, RouteSurveyTile start)
{
    RouteSurveyTile left = start, right = { ROUTE_SURVEY_X, ROUTE_SURVEY_Y };
    if (left.x > right.x) {
        RouteSurveyTile swap = left;
        left = right;
        right = swap;
    }
    const int64_t lo = (int64_t)left.x - ROUTE_SURVEY_NEAR;
    const int64_t hi = (int64_t)left.x + ROUTE_SURVEY_NEAR;
    const int64_t rlo = (int64_t)right.x - ROUTE_SURVEY_NEAR;
    const int64_t rhi = (int64_t)right.x + ROUTE_SURVEY_NEAR;
    for (int64_t y = halo.top; y <= halo.bottom; ++y) {
        bool a = y >= (int64_t)left.y - ROUTE_SURVEY_NEAR && y <= (int64_t)left.y + ROUTE_SURVEY_NEAR;
        bool b = y >= (int64_t)right.y - ROUTE_SURVEY_NEAR && y <= (int64_t)right.y + ROUTE_SURVEY_NEAR;
        if ((a && halo.left >= lo && halo.right <= hi)
            || (b && halo.left >= rlo && halo.right <= rhi)
            || (a && b && rlo <= hi + 1 && halo.left >= lo && halo.right <= rhi)) continue;
        return false;
    }
    return true;
}

static RouteSurveyBox route_survey_tile_halo(RouteSurveyTile tile)
{
    return (RouteSurveyBox) { (int64_t)tile.x - ROUTE_SURVEY_CLEARANCE,
        (int64_t)tile.y - ROUTE_SURVEY_CLEARANCE, (int64_t)tile.x + ROUTE_SURVEY_CLEARANCE,
        (int64_t)tile.y + ROUTE_SURVEY_CLEARANCE };
}

static RouteSurveyProof route_survey_candidate_proof(RouteSurveyTile start, RouteSurveyTile target,
    RouteSurveyWindow window, const RouteSurveyTile* creatures, unsigned creature_count,
    const RouteSurveyCallbacks* callbacks, RouteSurveyReasons* reasons, unsigned* steps_count)
{
    if (!callbacks || !reasons || !steps_count) return ROUTE_GATE_INVALID;
    *steps_count = 0;
    if (creature_count > ROUTE_SURVEY_CREATURE_LIMIT || (creature_count && !creatures)
        || !callbacks->resident || !callbacks->doors || !callbacks->camera || !callbacks->preview) return ROUTE_GATE_INVALID;

    void* context = callbacks->context;
    if (!route_survey_window_resident(window, callbacks->resident, context)) {
        ++reasons->not_resident;
        return ROUTE_GATE_EXCLUDED;
    }
    if (!callbacks->doors(window.search, context)) {
        ++reasons->door_script_possible;
        return ROUTE_GATE_EXCLUDED;
    }
    if (!callbacks->camera(target, context)) {
        ++reasons->camera_unproven;
        return ROUTE_GATE_EXCLUDED;
    }
    if (callbacks->occupancy) {
        const RouteSurveyPrecheck occupancy = callbacks->occupancy(target, context);
        if (occupancy == ROUTE_SURVEY_EXCLUDED) return ROUTE_GATE_EXCLUDED;
        if (occupancy != ROUTE_SURVEY_ELIGIBLE) return ROUTE_GATE_INVALID;
    }

    /* §12 confines this proof to the survey. Native walk/replans are
     * separately observed, not pre-authorized by a guessed future grid. */
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT];
    unsigned count = 0;
    int width = 0, height = 0;
    RouteSurveyPreview preview = callbacks->preview(target, steps, &count, &width, &height, context);
    if (preview == ROUTE_SURVEY_PREVIEW_FAILED) return ROUTE_GATE_INVALID;
    if (!route_survey_window_matches(window, preview, width, height)) return ROUTE_GATE_WINDOW_MISMATCH;
    if (preview == ROUTE_SURVEY_TIME_BUDGET) {
        ++reasons->time_budget;
        return ROUTE_GATE_EXCLUDED;
    }
    if (preview == ROUTE_SURVEY_UNREACHABLE) return ROUTE_GATE_EXCLUDED;
    if ((preview != ROUTE_SURVEY_COMPLETE_PATH && preview != ROUTE_SURVEY_DIRECT_PATH) || !count || count > ROUTE_SURVEY_PATH_LIMIT
        || route_survey_distance(steps[count - 1], target) != 0) return ROUTE_GATE_INVALID;

    bool clear = route_survey_clear(start, creatures, creature_count);
    bool resident = true, census_coverage = true;
    RouteSurveyTile previous = start;
    for (unsigned i = 0; i < count; ++i) {
        if (route_survey_distance(previous, steps[i]) != 1
            || steps[i].x < window.search.left || steps[i].x > window.search.right
            || steps[i].y < window.search.top || steps[i].y > window.search.bottom) return ROUTE_GATE_INVALID;
        RouteSurveyBox halo = route_survey_tile_halo(steps[i]);
        if (!route_survey_census_covers(halo, start)) census_coverage = false;
        if (!route_survey_clear(steps[i], creatures, creature_count)) clear = false;
        if (!route_survey_box_resident(halo, callbacks->resident, context)) resident = false;
        previous = steps[i];
    }
    if (!resident) {
        ++reasons->not_resident;
        return ROUTE_GATE_EXCLUDED;
    }
    if (!clear || !census_coverage) {
        ++reasons->clearance;
        if (!census_coverage) ++reasons->clearance_unproven;
        return ROUTE_GATE_EXCLUDED;
    }

    *steps_count = count;
    return ROUTE_GATE_ADMITTED;
}
