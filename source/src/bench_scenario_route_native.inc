/* Engine-facing read/preview adapters for the private survey, deliberately
 * not registered as a scenario or an executable entry point. The caller
 * must prove the fixed hero precondition and use the synchronous bracket. */

static bool route_survey_native_resident(int64_t x, int64_t y, void* context)
{
    (void)context;
    return x >= 0 && y >= 0 && x <= 0x3FFFFFF && y <= 0x3FFFFFF
        && sector_bench_resident(SECTOR_MAKE(x, y));
}

static bool route_survey_native_snapshot(RouteSurveySnapshot* snapshot, void* context)
{
    (void)context;
    return sector_bench_snapshot(snapshot->ids, ROUTE_SURVEY_RESIDENT_CAP, &snapshot->count, snapshot->counters);
}

static bool route_survey_native_script_begin(void* context)
{
    (void)context;
    return object_bench_survey_begin();
}

static bool route_survey_native_script_end(uint64_t* calls, void* context)
{
    (void)context;
    return object_bench_survey_end(calls);
}

typedef struct {
    int64_t actor;
    uint64_t deadline;
} RouteSurveyNative;

static bool route_survey_native_in_time(const RouteSurveyNative* native)
{
    uint64_t now = scenario_now();
    return now && now < native->deadline;
}

static bool route_survey_native_attachment(unsigned index, bool* attached, void* context)
{
    const int64_t object = *(const int64_t*)context;
    if (index > SAP_CRITICAL_MISS || !object || !obj_handle_is_valid(object)) return false;
    Script script = { 0 };
    /* Normal object script lookup intentionally includes prototype defaults.
     * This is a field read only; never invoke object_script_execute here. */
    obj_arrayfield_script_get(object, OBJ_F_SCRIPTS_IDX, (int)index, &script);
    *attached = script.num != 0;
    return true;
}

static bool route_survey_native_doors(RouteSurveyBox box, void* context)
{
    const RouteSurveyNative* native = context;
    /* Do not inspect even one tile until the full search window is resident.
     * The top-level survey additionally proves its clearance halo. */
    if (!route_survey_box_resident(box, route_survey_native_resident, NULL)) return false;
    for (int64_t x = box.left; x <= box.right; ++x) {
        if (!route_survey_native_in_time(native)) return false;
        for (int64_t y = box.top; y <= box.bottom; ++y) {
            const int64_t tile = LOCATION_MAKE(x, y);
            const Sector* sector = sector_bench_resident(sector_id_from_loc(tile));
            if (!sector) return false;
            for (const ObjectNode* node = sector->objects.heads[tile_id_from_loc(tile)]; node; node = node->next) {
                int64_t object = node->obj;
                if (!object || !obj_handle_is_valid(object)) return false;
                if (obj_field_int32_get(object, OBJ_F_TYPE) != OBJ_TYPE_PORTAL) continue;
                tig_art_id_t aid = obj_field_int32_get(object, OBJ_F_CURRENT_AID);
                RouteSurveyPortal portal = aid == TIG_ART_ID_INVALID ? ROUTE_PORTAL_UNKNOWN
                    : tig_art_id_frame_get(aid) != 0                 ? ROUTE_PORTAL_OPEN
                                                                     : ROUTE_PORTAL_CLOSED;
                if (route_survey_portal_proof(portal, route_survey_native_attachment, &object)
                    != ROUTE_PORTAL_PROVED_OPEN) return false;
            }
        }
    }
    return true;
}

static RouteSurveyPreview route_survey_native_preview(RouteSurveyTile target,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, int* width, int* height, void* context)
{
    const RouteSurveyNative* native = context;
    *count = 0;
    *width = *height = 0;
    const int64_t actor = native->actor;
    if (!route_survey_native_in_time(native) || !actor || !obj_handle_is_valid(actor)
        || obj_field_int32_get(actor, OBJ_F_OFFSET_X) != 0 || obj_field_int32_get(actor, OBJ_F_OFFSET_Y) != 0)
        return ROUTE_SURVEY_PREVIEW_FAILED;

    /* The call contract is deliberately zero-offset only, so the first
     * rotation cannot account for an unreported offset-normalizing step. */
    const int64_t start = obj_field_int64_get(actor, OBJ_F_LOCATION);
    const int64_t destination = LOCATION_MAKE((int64_t)target.x, (int64_t)target.y);
    AnimPath path;
    BenchPathTrace trace;
    const bool found = fixture_preview(actor, destination, &path, &trace);
    *width = trace.width;
    *height = trace.height;
    if (!route_survey_native_in_time(native) || !trace.reason || trace.searches != 1)
        return ROUTE_SURVEY_PREVIEW_FAILED;
    bool grid = trace.width > 0 && trace.height > 0;
    if (!found) {
        if (!grid || trace.unclamped_steps != -1) return ROUTE_SURVEY_PREVIEW_FAILED;
        if (!strcmp(trace.reason, "time_budget")) return ROUTE_SURVEY_TIME_BUDGET;
        if (!strcmp(trace.reason, "unreachable")) return ROUTE_SURVEY_UNREACHABLE;
        return ROUTE_SURVEY_PREVIEW_FAILED;
    }
    const bool direct = trace.width == 0 && trace.height == 0 && !strcmp(trace.reason, "direct_or_blocked");
    if ((!direct && (!grid || strcmp(trace.reason, "found"))) || trace.unclamped_steps <= 0
        || (size_t)trace.unclamped_steps > sizeof(path.rotations)
        || trace.unclamped_steps > ROUTE_SURVEY_PATH_LIMIT || path.field_E8 != start
        || path.field_F0 != destination
        || path.max != (trace.unclamped_steps < 8 ? trace.unclamped_steps : 8))
        return ROUTE_SURVEY_PREVIEW_FAILED;
    int64_t at = start;
    for (int i = 0; i < trace.unclamped_steps; ++i) {
        const int rot = path.rotations[i];
        if (rot < 0 || rot >= 8 || !location_in_dir(at, rot, &at))
            return ROUTE_SURVEY_PREVIEW_FAILED;
        steps[i] = (RouteSurveyTile) { (int32_t)LOCATION_GET_X(at), (int32_t)LOCATION_GET_Y(at) };
    }
    if (at != destination) return ROUTE_SURVEY_PREVIEW_FAILED;
    *count = (unsigned)trace.unclamped_steps;
    return direct ? ROUTE_SURVEY_DIRECT_PATH : ROUTE_SURVEY_COMPLETE_PATH;
}
