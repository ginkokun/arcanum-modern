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
    unsigned not_resident, door_script_possible, camera_unproven, time_budget, clearance;
} RouteSurveyReasons;

typedef enum {
    ROUTE_GATE_EXCLUDED,
    ROUTE_GATE_ADMITTED,
    ROUTE_GATE_INVALID,
    ROUTE_GATE_WINDOW_MISMATCH,
} RouteSurveyProof;

typedef bool (*RouteSurveyDoors)(RouteSurveyBox box, void* context);
typedef bool (*RouteSurveyCamera)(RouteSurveyTile target, void* context);
typedef bool (*RouteSurveyReplan)(RouteSurveyTile tile, RouteSurveyBox* box, void* context);
typedef RouteSurveyPreview (*RouteSurveyWindowPreview)(RouteSurveyTile target,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, int* observed_width,
    int* observed_height, void* context);

typedef struct {
    RouteSurveyResident resident;
    RouteSurveyDoors doors;
    RouteSurveyCamera camera;
    RouteSurveyWindowPreview preview;
    RouteSurveyReplan replan;
    void* context;
} RouteSurveyCallbacks;

static RouteSurveyProof route_survey_candidate_proof(RouteSurveyTile start, RouteSurveyTile target,
    RouteSurveyWindow window, const RouteSurveyTile* creatures, unsigned creature_count,
    const RouteSurveyCallbacks* callbacks, RouteSurveyReasons* reasons, unsigned* steps_count)
{
    if (!callbacks || !reasons || !steps_count) return ROUTE_GATE_INVALID;
    *steps_count = 0;
    if (creature_count > ROUTE_SURVEY_CREATURE_LIMIT || (creature_count && !creatures)
        || !callbacks->resident || !callbacks->doors || !callbacks->camera || !callbacks->preview
        || !callbacks->replan) return ROUTE_GATE_INVALID;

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

    /* Later replans are not yet knowable. This first proof covers only the
     * initial preview, never authorization to move on a best-so-far result. */
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT];
    unsigned count = 0;
    int width = 0, height = 0;
    RouteSurveyPreview preview = callbacks->preview(target, steps, &count, &width, &height, context);
    if (!route_survey_window_matches(window, width, height)) return ROUTE_GATE_WINDOW_MISMATCH;
    if (preview == ROUTE_SURVEY_TIME_BUDGET) {
        ++reasons->time_budget;
        return ROUTE_GATE_EXCLUDED;
    }
    if (preview == ROUTE_SURVEY_UNREACHABLE) return ROUTE_GATE_EXCLUDED;
    if (preview != ROUTE_SURVEY_COMPLETE_PATH || !count || count > ROUTE_SURVEY_PATH_LIMIT
        || route_survey_distance(steps[count - 1], target) != 0) return ROUTE_GATE_INVALID;

    bool clear = route_survey_clear(start, creatures, creature_count);
    RouteSurveyTile previous = start;
    for (unsigned i = 0; i < count; ++i) {
        if (route_survey_distance(previous, steps[i]) != 1
            || steps[i].x < window.search.left || steps[i].x > window.search.right
            || steps[i].y < window.search.top || steps[i].y > window.search.bottom) return ROUTE_GATE_INVALID;
        if (!route_survey_clear(steps[i], creatures, creature_count)) clear = false;
        previous = steps[i];
    }
    if (!clear) {
        ++reasons->clearance;
        return ROUTE_GATE_EXCLUDED;
    }

    /* Complete union with the initial window, checking each sub-box before
     * any contents are inspected. Repeated overlaps are harmless. */
    for (unsigned i = 0; i <= count; ++i) {
        RouteSurveyTile at = i ? steps[i - 1] : start;
        RouteSurveyBox box;
        if (!callbacks->replan(at, &box, context) || box.left > at.x || box.right < at.x
            || box.top > at.y || box.bottom < at.y
            || box.left < (int64_t)at.x - ROUTE_SURVEY_PATH_LIMIT
            || box.right > (int64_t)at.x + ROUTE_SURVEY_PATH_LIMIT
            || box.top < (int64_t)at.y - ROUTE_SURVEY_PATH_LIMIT
            || box.bottom > (int64_t)at.y + ROUTE_SURVEY_PATH_LIMIT) return ROUTE_GATE_INVALID;
        if (!route_survey_box_resident(box, callbacks->resident, context)) {
            ++reasons->not_resident;
            return ROUTE_GATE_EXCLUDED;
        }
        if (!callbacks->doors(box, context)) {
            ++reasons->door_script_possible;
            return ROUTE_GATE_EXCLUDED;
        }
    }
    *steps_count = count;
    return ROUTE_GATE_ADMITTED;
}
