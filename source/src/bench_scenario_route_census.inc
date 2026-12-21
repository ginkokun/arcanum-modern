/* Static reads for the new survey only. Used only under the synchronous
 * §13 bracket; do not query or populate an unloaded sector. */
typedef enum {
    SURVEY_NATIVE_CHECK_SAFE,
    SURVEY_NATIVE_CHECK_EXCLUDED,
    SURVEY_NATIVE_CHECK_INVALID,
} RouteSurveyNativeCheck;

typedef struct {
    RouteSurveyCensus census;
    int64_t creatures[ROUTE_SURVEY_CREATURE_LIMIT];
    int64_t followers[ROUTE_SURVEY_CREATURE_LIMIT + 1];
    unsigned follower_count;
} RouteSurveyNativeCensus;

static bool route_survey_native_is_follower(const RouteSurveyNativeCensus* census, int64_t object)
{
    for (unsigned i = 0; i < census->follower_count; ++i) {
        if (census->followers[i] == object) return true;
    }
    return false;
}

static bool route_survey_native_scripted(int64_t object)
{
    for (unsigned i = 0; i < ROUTE_SURVEY_ATTACHMENTS; ++i) {
        bool attached = false;
        /* Unreadable attachment metadata cannot prove absence. */
        if (!route_survey_native_attachment(i, &attached, &object) || attached) return true;
    }
    return false;
}

static RouteSurveyNativeCheck route_survey_native_census(RouteSurveyNative* native,
    RouteSurveyTile hero, const RouteSurveySnapshot* snapshot, RouteSurveyNativeCensus* result)
{
    if (!native || !snapshot || !result || !route_survey_snapshot_valid(snapshot))
        return SURVEY_NATIVE_CHECK_INVALID;
    *result = (RouteSurveyNativeCensus) { 0 };
    const int amount = modern_followers_get(result->followers, ROUTE_SURVEY_CREATURE_LIMIT + 1);
    /* Native getter returns a truncated count. One extra slot distinguishes
     * an exactly full verified list from an unknown/incomplete list. */
    if (amount < 0 || amount > ROUTE_SURVEY_CREATURE_LIMIT) return SURVEY_NATIVE_CHECK_INVALID;
    result->follower_count = (unsigned)amount;
    const RouteSurveyTile reference = { ROUTE_SURVEY_X, ROUTE_SURVEY_Y };
    for (size_t s = 0; s < snapshot->count; ++s) {
        int64_t id = snapshot->ids[s];
        const int64_t x0 = (int64_t)SECTOR_X(id) * 64;
        const int64_t y0 = (int64_t)SECTOR_Y(id) * 64;
        if (x0 > INT32_MAX - 63 || y0 > INT32_MAX - 63) return SURVEY_NATIVE_CHECK_INVALID;
        bool near_hero = x0 <= (int64_t)hero.x + ROUTE_SURVEY_NEAR && x0 + 63 >= (int64_t)hero.x - ROUTE_SURVEY_NEAR
            && y0 <= (int64_t)hero.y + ROUTE_SURVEY_NEAR && y0 + 63 >= (int64_t)hero.y - ROUTE_SURVEY_NEAR;
        bool near_reference = x0 <= reference.x + ROUTE_SURVEY_NEAR && x0 + 63 >= reference.x - ROUTE_SURVEY_NEAR
            && y0 <= reference.y + ROUTE_SURVEY_NEAR && y0 + 63 >= reference.y - ROUTE_SURVEY_NEAR;
        if (!near_hero && !near_reference) continue;
        const Sector* sector = sector_bench_resident(id);
        if (!sector) return SURVEY_NATIVE_CHECK_INVALID;
        for (int32_t dx = 0; dx < 64; ++dx) {
            if (!route_survey_native_in_time(native)) return SURVEY_NATIVE_CHECK_INVALID;
            for (int32_t dy = 0; dy < 64; ++dy) {
                RouteSurveyTile tile = { (int32_t)x0 + dx, (int32_t)y0 + dy };
                if (route_survey_distance(tile, hero) > ROUTE_SURVEY_NEAR
                    && route_survey_distance(tile, reference) > ROUTE_SURVEY_NEAR) continue;
                const int64_t at = LOCATION_MAKE((int64_t)tile.x, (int64_t)tile.y);
                for (const ObjectNode* node = sector->objects.heads[tile_id_from_loc(at)]; node; node = node->next) {
                    const int64_t object = node->obj;
                    if (!route_survey_native_in_time(native) || !object || !obj_handle_is_valid(object))
                        return SURVEY_NATIVE_CHECK_INVALID;
                    const int type = obj_field_int32_get(object, OBJ_F_TYPE);
                    if (!obj_type_is_critter(type)) continue;
                    if (obj_field_int64_get(object, OBJ_F_LOCATION) != at) return SURVEY_NATIVE_CHECK_INVALID;
                    unsigned i = 0;
                    while (i < result->census.observed && result->creatures[i] != object)
                        ++i;
                    if (i < result->census.observed) continue;
                    if (i == ROUTE_SURVEY_CREATURE_LIMIT) {
                        result->census.overflow = true;
                        return SURVEY_NATIVE_CHECK_INVALID;
                    }
                    result->creatures[i] = object;
                    const unsigned flags = obj_field_int32_get(object, OBJ_F_FLAGS);
                    /* OFF hides an object from some stock lists; it does not kill it. */
                    bool living = (flags & (OF_DESTROYED | OF_EXTINCT)) == 0 && !critter_is_dead(object);
                    bool follower = object == native->actor || route_survey_native_is_follower(result, object);
                    bool scripted = living && !follower && route_survey_native_scripted(object);
                    if (!route_survey_census_add(&result->census, hero, tile, living, follower, scripted))
                        return SURVEY_NATIVE_CHECK_INVALID;
                }
            }
        }
    }
    return SURVEY_NATIVE_CHECK_SAFE;
}

static RouteSurveyNativeCheck route_survey_native_occupancy(RouteSurveyNative* native,
    RouteSurveyWindow window, RouteSurveyTile target)
{
    if (!native || !route_survey_native_in_time(native)
        || target.x < window.search.left || target.x > window.search.right
        || target.y < window.search.top || target.y > window.search.bottom
        || !route_survey_window_resident(window, route_survey_native_resident, NULL))
        return SURVEY_NATIVE_CHECK_INVALID;
    const int64_t tile = LOCATION_MAKE((int64_t)target.x, (int64_t)target.y);
    const int64_t sector = sector_id_from_loc(tile);
    int64_t limit_x, limit_y;
    sector_limits_get(&limit_x, &limit_y);
    /* Cache residency alone is not the native object-list range gate.
     * Its early out-of-range return precedes list accounting. */
    if (SECTOR_X(sector) >= limit_x || SECTOR_Y(sector) >= limit_y)
        return SURVEY_NATIVE_CHECK_INVALID;
    if (!native->actor || !obj_handle_is_valid(native->actor)
        || obj_field_int32_get(native->actor, OBJ_F_OFFSET_X) != 0
        || obj_field_int32_get(native->actor, OBJ_F_OFFSET_Y) != 0
        || !sector_bench_resident(sector)) return SURVEY_NATIVE_CHECK_INVALID;

    /* Native preview is exact tile / zero actor offsets. It has neither
     * those flags that skip endpoint testing nor the loose-tile flag. Use
     * stock object-list mode masks rather than assuming they cannot change. */
    if (tile_is_blocking(tile, false)) return SURVEY_NATIVE_CHECK_EXCLUDED;
    ObjectList objects;
    object_list_location(tile, OBJ_TM_CRITTER | OBJ_TM_SCENERY | OBJ_TM_CONTAINER, &objects);
    /* A failed native sector lock also returns an empty list. Only a
     * receipt for the exact target sector can attest genuine emptiness. */
    RouteSurveyNativeCheck result = objects.num_sectors == 1 && objects.sectors[0] == sector
        ? SURVEY_NATIVE_CHECK_SAFE
        : SURVEY_NATIVE_CHECK_INVALID;
    for (const ObjectNode* node = objects.head; result == SURVEY_NATIVE_CHECK_SAFE && node; node = node->next) {
        const int64_t object = node->obj;
        if (!route_survey_native_in_time(native) || !object || !obj_handle_is_valid(object)) {
            result = SURVEY_NATIVE_CHECK_INVALID;
            break;
        }
        const unsigned flags = obj_field_int32_get(object, OBJ_F_FLAGS);
        if ((flags & OF_NO_BLOCK) == 0
            && (!obj_type_is_critter(obj_field_int32_get(object, OBJ_F_TYPE)) || !critter_is_dead(object))) {
            result = SURVEY_NATIVE_CHECK_EXCLUDED;
            break;
        }
    }
    object_list_destroy(&objects);
    return result;
}
