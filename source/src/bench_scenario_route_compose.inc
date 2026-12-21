/* Private synchronous native survey composition. No dispatcher/provider binds
 * this entry until its owned mode and wire have independent approval. */

typedef struct {
    RouteSurveyNative native; /* Explicitly passed to native adapters below. */
    RouteSurveyCameraFacts camera;
    RouteSurveyWindow window;
    int64_t sectors_x, sectors_y;
    RouteSurveyReasons reasons;
    unsigned previews;
    const char* invalid;
} RouteSurveyRun;

static bool route_survey_run_resident(int64_t x, int64_t y, void* context)
{
    RouteSurveyRun* run = context;
    return x >= 0 && y >= 0 && x < run->sectors_x && y < run->sectors_y
        && route_survey_native_resident(x, y, &run->native);
}

static bool route_survey_run_doors(RouteSurveyBox box, void* context)
{
    RouteSurveyRun* run = context;
    return route_survey_native_doors(box, &run->native);
}

static bool route_survey_run_camera(RouteSurveyTile tile, void* context)
{
    RouteSurveyRun* run = context;
    return route_survey_camera_prove(&run->camera, tile, scenario_now(), run->native.deadline);
}

static RouteSurveyPrecheck route_survey_run_occupancy(RouteSurveyTile tile, void* context)
{
    RouteSurveyRun* run = context;
    switch (route_survey_native_occupancy(&run->native, run->window, tile)) {
    case SURVEY_NATIVE_CHECK_SAFE:
        return ROUTE_SURVEY_ELIGIBLE;
    case SURVEY_NATIVE_CHECK_EXCLUDED:
        return ROUTE_SURVEY_EXCLUDED;
    default:
        run->invalid = "route_survey_occupancy_unproven";
        return ROUTE_SURVEY_FAILED;
    }
}

static RouteSurveyPreview route_survey_run_preview(RouteSurveyTile tile,
    RouteSurveyTile steps[ROUTE_SURVEY_PATH_LIMIT], unsigned* count, int* width, int* height, void* context)
{
    RouteSurveyRun* run = context;
    if (run->previews == ROUTE_SURVEY_PREVIEW_LIMIT) {
        run->invalid = "route_survey_preview_limit";
        return ROUTE_SURVEY_PREVIEW_FAILED;
    }
    ++run->previews;
    return route_survey_native_preview(tile, steps, count, width, height, &run->native);
}

static bool route_survey_run_hero_concealed(void* context)
{
    RouteSurveyRun* run = context;
    return route_survey_hero_concealed(run->native.actor);
}

static RouteSurveyResult route_survey_run_collect(void* context)
{
    RouteSurveyRun* run = context;
    const RouteSurveyResult failed = { .status = ROUTE_SURVEY_INVALID };
    const int64_t hero = run->native.actor;
    const int64_t loc = obj_field_int64_get(hero, OBJ_F_LOCATION);
    const RouteSurveyTile start = { (int32_t)LOCATION_GET_X(loc), (int32_t)LOCATION_GET_Y(loc) };
    if (!route_survey_camera_selfcheck(start, run->camera.width, run->camera.height,
            run->camera.loaded_x, run->camera.loaded_y)) {
        run->invalid = "camera_formula_mismatch";
        return failed;
    }
    int64_t fx, fy;
    location_limits_get(&fx, &fy);
    run->camera.limit_x = fx;
    run->camera.limit_y = fy;
    run->camera.distance = scroll_distance_get(); /* Effective native limit, not a settings write. */
    sector_limits_get(&run->sectors_x, &run->sectors_y);

    RouteSurveySnapshot snapshot = { 0 };
    RouteSurveyNativeCensus census;
    if (!route_survey_native_snapshot(&snapshot, &run->native) || !route_survey_snapshot_valid(&snapshot)) {
        run->invalid = "route_survey_census_unproven";
        return failed;
    }
    for (size_t i = 0; i < snapshot.count; ++i) {
        if (SECTOR_X(snapshot.ids[i]) >= run->sectors_x || SECTOR_Y(snapshot.ids[i]) >= run->sectors_y) {
            run->invalid = "route_survey_census_unproven";
            return failed;
        }
    }
    if (route_survey_native_census(&run->native, start, &snapshot, &census) != SURVEY_NATIVE_CHECK_SAFE) {
        run->invalid = "route_survey_census_unproven";
        return failed;
    }
    const RouteSurveyCallbacks callbacks = {
        .resident = route_survey_run_resident,
        .doors = route_survey_run_doors,
        .camera = route_survey_run_camera,
        .preview = route_survey_run_preview,
        .context = run,
        .occupancy = route_survey_run_occupancy,
    };
    RouteSurveyResult best = { .status = ROUTE_SURVEY_NONE };
    for (int32_t x = ROUTE_SURVEY_X - ROUTE_SURVEY_RADIUS; x <= ROUTE_SURVEY_X + ROUTE_SURVEY_RADIUS; ++x) {
        for (int32_t y = ROUTE_SURVEY_Y - ROUTE_SURVEY_RADIUS; y <= ROUTE_SURVEY_Y + ROUTE_SURVEY_RADIUS; ++y) {
            if (!route_survey_native_in_time(&run->native)) {
                run->invalid = "route_survey_deadline";
                return failed;
            }
            RouteSurveyTile tile = { x, y };
            if (route_survey_old_target(tile) || route_survey_distance(start, tile) == 0) continue;
            RouteSurveyWindow window;
            if (!route_survey_window(start, tile, PATH_ROUTE_MAX_STEPS, &window)) continue;
            run->window = window;
            unsigned steps = 0;
            /* One native chain: resident, doors, camera, exact occupancy,
             * then (and only then) a complete-path preview. */
            const RouteSurveyProof proof = route_survey_candidate_proof(start, tile, window,
                census.census.clearance, census.census.clearance_count, &callbacks, &run->reasons, &steps);
            if (proof == ROUTE_GATE_WINDOW_MISMATCH) {
                run->invalid = "route_survey_window_mismatch";
                return failed;
            }
            if (proof == ROUTE_GATE_INVALID) {
                if (!run->invalid) run->invalid = "route_survey_preview_unproven";
                return failed;
            }
            if (proof == ROUTE_GATE_ADMITTED && (!best.steps || steps < best.steps)) {
                best.status = ROUTE_SURVEY_SELECTED;
                best.target = tile;
                best.steps = steps;
            }
        }
    }
    best.previews = run->previews;
    best.time_budgets = run->reasons.time_budget;
    best.clearance_excluded = run->reasons.clearance;
    return best;
}

static RouteSurveyGuardResult route_survey_run_once(RouteSurveyRun* run)
{
    const RouteSurveyGuard guard = {
        .snapshot = route_survey_native_snapshot,
        .script_begin = route_survey_native_script_begin,
        .script_end = route_survey_native_script_end,
        .hero_concealed = route_survey_run_hero_concealed,
        .survey = route_survey_run_collect,
        .context = run,
    };
    RouteSurveyGuardResult proof = route_survey_guard_step(&guard);
    if (!proof.stop && proof.survey.status == ROUTE_SURVEY_INVALID)
        proof.stop = run->invalid ? run->invalid : "route_survey_invalid_proof";
    return proof;
}
