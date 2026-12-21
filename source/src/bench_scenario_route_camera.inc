/* Conservative proof over the native planner's specific route, not a request
 * to move the actual camera. Unknown map/view/scroll parameters fail closed.
 * The current permitted fixture uses the isometric native projection. */

enum {
    ROUTE_SURVEY_REFERENCE_X = 244272,
    ROUTE_SURVEY_REFERENCE_Y = -3487068,
    ROUTE_SURVEY_MARGIN_X = 24,
    ROUTE_SURVEY_MARGIN_Y = 12,
};

typedef struct {
    int width, height, distance;
    int64_t limit_x, limit_y, loaded_x, loaded_y;
    RouteSurveyTile seed;
} RouteSurveyCameraFacts;

static bool route_survey_camera_corner(const RouteSurveyCameraFacts* facts, int64_t origin_x,
    int64_t origin_y, int64_t screen_x, int64_t screen_y)
{
    /* Native location_at isometric branch. The >>1 there rounds negative
     * numbers down on this target; avoid relying on a signed right shift. */
    const int64_t n = screen_x - origin_x;
    const int64_t dx = n / 2 - (n < 0 && n % 2 != 0);
    const int64_t dy = screen_y - origin_y;
    const int64_t tile_x = dy - dx, tile_y = dy + dx;
    if (tile_x < 0 || tile_y < 0 || tile_y > INT_MAX) return false;
    return tile_x / 40 < facts->limit_x && tile_y / 40 < facts->limit_y;
}

static bool route_survey_camera_edges(const RouteSurveyCameraFacts* facts, int64_t x, int64_t y)
{
    /* Stronger than location_origin_scroll's selected edge test: all four
     * native viewport corners are in map bounds at this predicted origin. */
    return route_survey_camera_corner(facts, x, y, 0, 0)
        && route_survey_camera_corner(facts, x, y, 0, facts->height)
        && route_survey_camera_corner(facts, x, y, facts->width, 0)
        && route_survey_camera_corner(facts, x, y, facts->width, facts->height);
}

static bool route_survey_camera_prove(const RouteSurveyCameraFacts* facts, RouteSurveyTile future,
    uint64_t now, uint64_t deadline)
{
    if (!facts || facts->width != 1720 || facts->height != 720
        || facts->distance <= 0 || facts->distance > 13
        || facts->limit_x <= 0 || facts->limit_y <= 0
        || facts->limit_x > INT64_C(0x100000000) || facts->limit_y > INT64_C(0x100000000)
        || future.x < 0 || future.y < 0 || future.x >= facts->limit_x || future.y >= facts->limit_y
        || !route_survey_camera_selfcheck(facts->seed, facts->width, facts->height,
            facts->loaded_x, facts->loaded_y)) return false;

    int64_t future_x, future_y;
    route_survey_centered_origin(future, facts->width, facts->height, &future_x, &future_y);
    /* Future centering is only the approved hypothesis, not a claim that
     * ordinary movement actually changes the camera origin. */
    ScenarioAlign plan = { 0 };
    const char* error = scenario_align_prepare(&plan, future_x, future_y,
        ROUTE_SURVEY_REFERENCE_X, ROUTE_SURVEY_REFERENCE_Y, now, deadline);
    if (error) return false;
    static const ScrollBenchStep expected[SCROLL_BENCH_DIRECTIONS] = {
        { 0, 10 },
        { -24, 12 },
        { -20, 0 },
        { -24, -12 },
        { 0, -10 },
        { 24, -12 },
        { 20, 0 },
        { 24, 12 },
    };
    bool valid = route_survey_camera_edges(facts, future_x, future_y);
    int64_t x = future_x, y = future_y;
    if (plan.count) {
        for (unsigned i = 0; i < SCROLL_BENCH_DIRECTIONS; ++i) {
            if (plan.steps[i].x != expected[i].x || plan.steps[i].y != expected[i].y)
                valid = false;
        }
    }
    for (unsigned i = 0; valid && i <= plan.count; ++i) {
        /* Native viewport center minus scroll anchor screen point:
         * dx = future centered origin - proposed origin;
         * dy = future centered origin - proposed origin - 20. */
        const int64_t hor = llabs(future_x - x);
        const int64_t vert = llabs(future_y - y - 20);
        if (hor + ROUTE_SURVEY_MARGIN_X >= 80 * facts->distance
            || vert + ROUTE_SURVEY_MARGIN_Y >= 40 * facts->distance
            || !route_survey_camera_edges(facts, x, y)) {
            valid = false;
            break;
        }
        if (i == plan.count) break;
        unsigned direction = plan.route[i];
        if (direction >= SCROLL_BENCH_DIRECTIONS) {
            valid = false;
            break;
        }
        x += plan.steps[direction].x;
        y += plan.steps[direction].y;
    }
    free(plan.route);
    return valid && x == ROUTE_SURVEY_REFERENCE_X && y == ROUTE_SURVEY_REFERENCE_Y;
}
