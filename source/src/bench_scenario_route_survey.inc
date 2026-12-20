/* Private bench policy only. The callbacks must not issue an order, change
 * camera state or reinterpret a partial animation path as a complete path. */

enum {
    ROUTE_SURVEY_NEAR = 24,
    ROUTE_SURVEY_CLEARANCE = 10,
    ROUTE_SURVEY_RADIUS = 16,
    ROUTE_SURVEY_CREATURE_LIMIT = 128,
    ROUTE_SURVEY_PREVIEW_LIMIT = 512,
    ROUTE_SURVEY_PATH_LIMIT = 200, /* Native PATH_ROUTE_MAX_STEPS on M13. */
    ROUTE_SURVEY_X = 90228,
    ROUTE_SURVEY_Y = 84144,
};

typedef struct { int32_t x, y; } RouteSurveyTile;

typedef enum {
    ROUTE_SURVEY_EXCLUDED,
    ROUTE_SURVEY_ELIGIBLE,
    ROUTE_SURVEY_FAILED,
} RouteSurveyPrecheck;

typedef enum {
    ROUTE_SURVEY_UNREACHABLE,
    ROUTE_SURVEY_TIME_BUDGET,
    ROUTE_SURVEY_COMPLETE_PATH,
    ROUTE_SURVEY_DIRECT_PATH,
    ROUTE_SURVEY_PREVIEW_FAILED,
} RouteSurveyPreview;

typedef enum {
    ROUTE_SURVEY_NONE,
    ROUTE_SURVEY_HERO_CONCEALED,
    ROUTE_SURVEY_SELECTED,
    ROUTE_SURVEY_LIMIT,
    ROUTE_SURVEY_INVALID,
} RouteSurveyStatus;

typedef struct {
    RouteSurveyStatus status;
    RouteSurveyTile target;
    unsigned steps, previews, time_budgets, clearance_excluded;
} RouteSurveyResult;

typedef RouteSurveyPrecheck (*RouteSurveyCheck)(RouteSurveyTile target, void* context);
typedef RouteSurveyPreview (*RouteSurveyPath)(RouteSurveyTile target,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, void* context);

static uint64_t route_survey_distance(RouteSurveyTile first, RouteSurveyTile second)
{
    /* Native location_dist: max of the two absolute coordinate differences. */
    int64_t x = (int64_t)first.x - second.x;
    int64_t y = (int64_t)first.y - second.y;
    if (x < 0) x = -x;
    if (y < 0) y = -y;
    return (uint64_t)(x > y ? x : y);
}

typedef struct {
    unsigned observed, clearance_count;
    bool overflow;
    RouteSurveyTile clearance[ROUTE_SURVEY_CREATURE_LIMIT];
} RouteSurveyCensus;

static bool route_survey_census_add(RouteSurveyCensus* census, RouteSurveyTile start,
    RouteSurveyTile tile, bool living, bool follower, bool scripted)
{
    if (census->overflow) return false;
    const RouteSurveyTile reference = {ROUTE_SURVEY_X, ROUTE_SURVEY_Y};
    if (route_survey_distance(start, tile) > ROUTE_SURVEY_NEAR
        && route_survey_distance(reference, tile) > ROUTE_SURVEY_NEAR)
        return true;
    if (census->observed == ROUTE_SURVEY_CREATURE_LIMIT) {
        census->overflow = true;
        return false;
    }
    ++census->observed;
    if (living && !follower && scripted) census->clearance[census->clearance_count++] = tile;
    return true;
}

static bool route_survey_old_target(RouteSurveyTile tile)
{
    return (tile.x == 90228 && (tile.y == 84144 || tile.y == 84141 || tile.y == 84145))
        || (tile.x == 90227 && tile.y == 84145);
}

static bool route_survey_clear(RouteSurveyTile tile, const RouteSurveyTile* creatures, unsigned count)
{
    for (unsigned index = 0; index < count; ++index) {
        if (route_survey_distance(tile, creatures[index]) < ROUTE_SURVEY_CLEARANCE)
            return false;
    }
    return true;
}

static RouteSurveyResult route_survey_select(RouteSurveyTile start, const RouteSurveyTile* creatures,
    unsigned creature_count, RouteSurveyCheck precheck, RouteSurveyPath preview, void* context)
{
    RouteSurveyResult result = {0};
    if (creature_count > ROUTE_SURVEY_CREATURE_LIMIT) {
        result.status = ROUTE_SURVEY_LIMIT;
        return result;
    }
    if (!precheck || !preview || (creature_count && !creatures)) {
        result.status = ROUTE_SURVEY_INVALID;
        return result;
    }
    if (!route_survey_clear(start, creatures, creature_count))
        return result;

    for (int32_t x = ROUTE_SURVEY_X - ROUTE_SURVEY_RADIUS; x <= ROUTE_SURVEY_X + ROUTE_SURVEY_RADIUS; ++x) {
        for (int32_t y = ROUTE_SURVEY_Y - ROUTE_SURVEY_RADIUS; y <= ROUTE_SURVEY_Y + ROUTE_SURVEY_RADIUS; ++y) {
            RouteSurveyTile candidate = {x, y};
            if (route_survey_old_target(candidate) || route_survey_distance(start, candidate) == 0)
                continue;
            const RouteSurveyPrecheck check = precheck(candidate, context);
            if (check == ROUTE_SURVEY_EXCLUDED) continue;
            if (check != ROUTE_SURVEY_ELIGIBLE) goto invalid;
            if (result.previews == ROUTE_SURVEY_PREVIEW_LIMIT) {
                /* A best-so-far result is not a proven global minimum. */
                result = (RouteSurveyResult){.status = ROUTE_SURVEY_LIMIT, .previews = result.previews,
                    .time_budgets = result.time_budgets, .clearance_excluded = result.clearance_excluded};
                return result;
            }

            RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT];
            unsigned count = 0;
            ++result.previews;
            const RouteSurveyPreview outcome = preview(candidate, steps, &count, context);
            if (outcome == ROUTE_SURVEY_TIME_BUDGET) {
                ++result.time_budgets;
                continue;
            }
            if (outcome == ROUTE_SURVEY_UNREACHABLE) continue;
            if ((outcome != ROUTE_SURVEY_COMPLETE_PATH && outcome != ROUTE_SURVEY_DIRECT_PATH) || count == 0 || count > ROUTE_SURVEY_PATH_LIMIT)
                goto invalid;
            if (route_survey_distance(steps[count - 1], candidate) != 0) goto invalid;
            RouteSurveyTile previous = start;
            bool clear = true;
            for (unsigned i = 0; i < count; ++i) {
                if (route_survey_distance(previous, steps[i]) != 1) goto invalid;
                if (!route_survey_clear(steps[i], creatures, creature_count)) clear = false;
                previous = steps[i];
            }
            if (!clear) {
                ++result.clearance_excluded;
                continue;
            }
            /* x/y iteration establishes the tie-break; retain first equal. */
            if (result.steps == 0 || count < result.steps) {
                result.status = ROUTE_SURVEY_SELECTED;
                result.target = candidate;
                result.steps = count;
            }
        }
    }
    return result;

invalid:
    return (RouteSurveyResult){.status = ROUTE_SURVEY_INVALID, .previews = result.previews,
        .time_budgets = result.time_budgets, .clearance_excluded = result.clearance_excluded};
}
