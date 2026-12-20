/* Private proof geometry. No native preview/scroll calls are performed here. */
typedef struct {
    int64_t left, top, right, bottom; /* Inclusive stock path grid. */
} RouteSurveyBox;

typedef struct {
    RouteSurveyBox search, clearance;
    int width, height;
} RouteSurveyWindow;

/* Exact M13 zero-offset, non-adjacent single-goal formula:
 * sub_426320's fresh capacity, then modern_path_search_goals' window.
 * Actor modes which alter those inputs cannot use this proof. */
static bool route_survey_window(RouteSurveyTile start, RouteSurveyTile goal,
    unsigned native_capacity, RouteSurveyWindow* window)
{
    uint64_t distance = route_survey_distance(start, goal);
    if (!distance || !native_capacity || native_capacity > ROUTE_SURVEY_PATH_LIMIT
        || distance > native_capacity || !window) return false;
    int64_t capacity = (int64_t)(4 * distance + 5);
    int64_t limit = capacity < native_capacity ? capacity : native_capacity;
    int64_t left = start.x < goal.x ? start.x : goal.x;
    int64_t top = start.y < goal.y ? start.y : goal.y;
    int64_t right = start.x > goal.x ? start.x : goal.x;
    int64_t bottom = start.y > goal.y ? start.y : goal.y;
    int64_t spare_x = limit - (right - left);
    int64_t spare_y = limit - (bottom - top);
    RouteSurveyBox search = {
        left - spare_x / 2, top - spare_y / 2,
        right + (spare_x + 1) / 2, bottom + (spare_y + 1) / 2,
    };
    RouteSurveyBox clearance = {left - ROUTE_SURVEY_CLEARANCE, top - ROUTE_SURVEY_CLEARANCE,
        right + ROUTE_SURVEY_CLEARANCE, bottom + ROUTE_SURVEY_CLEARANCE};
    *window = (RouteSurveyWindow){search, clearance, (int)(search.right - search.left + 1),
        (int)(search.bottom - search.top + 1)};
    return true;
}

typedef bool (*RouteSurveyResident)(int64_t sector_x, int64_t sector_y, void* context);

static bool route_survey_box_resident(RouteSurveyBox box, RouteSurveyResident resident, void* context)
{
    if (!resident || box.left < 0 || box.top < 0 || box.right < box.left || box.bottom < box.top
        || box.right > INT32_MAX || box.bottom > INT32_MAX) return false;
    /* sector_id_from_loc uses unsigned tile axes shifted right by six. */
    for (int64_t x = box.left >> 6; x <= box.right >> 6; ++x) {
        for (int64_t y = box.top >> 6; y <= box.bottom >> 6; ++y) {
            if (!resident(x, y, context)) return false;
        }
    }
    return true;
}

static bool route_survey_window_resident(RouteSurveyWindow window,
    RouteSurveyResident resident, void* context)
{
    return route_survey_box_resident(window.search, resident, context)
        && route_survey_box_resident(window.clearance, resident, context);
}

static bool route_survey_window_matches(RouteSurveyWindow window, int observed_x, int observed_y)
{
    /* Zero dimensions on both axes mean no modern search rectangle was
     * used. The caller must separately distinguish direct success/precheck. */
    return (observed_x == 0 && observed_y == 0)
        || (observed_x == window.width && observed_y == window.height);
}

static bool route_survey_cache_unchanged(const int64_t* before, unsigned before_count,
    const uint64_t before_counters[3], const int64_t* after, unsigned after_count,
    const uint64_t after_counters[3])
{
    if (before_count != after_count) return false;
    for (unsigned i = 0; i < 3; ++i) {
        if (before_counters[i] != after_counters[i]) return false;
    }
    for (unsigned i = 0; i < before_count; ++i) {
        if (before[i] != after[i]) return false;
    }
    return true;
}

static void route_survey_centered_origin(RouteSurveyTile tile, int logical_w, int logical_h,
    int64_t* x, int64_t* y)
{
    /* Isometric location_xy, then native center alignment's zero-tile
     * horizontal offset (-40). No live location globals are consulted. */
    *x = logical_w / 2 + INT64_C(40) * ((int64_t)tile.x - tile.y);
    *y = logical_h / 2 - INT64_C(20) * ((int64_t)tile.x + tile.y);
}

static bool route_survey_camera_selfcheck(RouteSurveyTile seed, int logical_w, int logical_h,
    int64_t loaded_x, int64_t loaded_y)
{
    int64_t x, y;
    if (logical_w <= 0 || logical_h <= 0) return false;
    route_survey_centered_origin(seed, logical_w, logical_h, &x, &y);
    return x == loaded_x && y == loaded_y;
}

static bool route_walk_sector_delta(const uint64_t before[3], const uint64_t after[3], uint64_t delta[3])
{
    for (unsigned i = 0; i < 3; ++i) {
        if (after[i] < before[i]) return false;
    }
    for (unsigned i = 0; i < 3; ++i) delta[i] = after[i] - before[i];
    return true;
}
