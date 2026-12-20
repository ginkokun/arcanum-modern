/* Private §12/14 phase policy. These callbacks are a typed seam, not a
 * launch entry; the enrolled fixed-hero survey is required before any call. */

typedef enum {
    SURVEY_WALK_READY,
    SURVEY_WALK_ACTIVE,
    SURVEY_WALK_FINAL_STILL,
    SURVEY_WALK_ENDED,
    SURVEY_WALK_STOPPED,
} SurveyWalkPhase;

typedef struct {
    SurveyWalkPhase phase;
    RouteSurveyTile target;
    uint64_t phase_at;
    bool observation_active;
    const char* outcome;
} SurveyWalk;

typedef struct {
    bool (*begin_observation)(void* context);
    bool (*order)(RouteSurveyTile target, void* context);
    void (*end_observation)(void* context);
    void* context;
} SurveyWalkActions;

typedef struct {
    uint64_t now;
    RouteSurveyTile tile;
    int offset_x, offset_y;
    bool goal; /* The native adapter excludes only the specified hero fidget. */
    const char* first_stop; /* Existing focus/input/ready/fatal priority. */
} SurveyWalkSample;

static void survey_walk_close(SurveyWalk* walk, const SurveyWalkActions* actions)
{
    if (!walk->observation_active) return;
    walk->observation_active = false;
    actions->end_observation(actions->context);
}

static void survey_walk_stop(SurveyWalk* walk, const SurveyWalkActions* actions, const char* reason)
{
    if (walk->phase == SURVEY_WALK_STOPPED || walk->phase == SURVEY_WALK_ENDED) return;
    survey_walk_close(walk, actions);
    walk->phase = SURVEY_WALK_STOPPED;
    walk->outcome = reason;
}

static void survey_walk_begin(SurveyWalk* walk, const SurveyWalkActions* actions,
    RouteSurveyGuardResult proof, uint64_t now)
{
    if (walk->phase != SURVEY_WALK_READY) return;
    if (proof.stop || !now) {
        survey_walk_stop(walk, actions, proof.stop ? proof.stop : "monotonic_clock_unavailable");
        return;
    }
    walk->phase_at = now;
    if (proof.survey.status == ROUTE_SURVEY_HERO_CONCEALED || proof.survey.status == ROUTE_SURVEY_NONE) {
        walk->phase = SURVEY_WALK_FINAL_STILL;
        walk->outcome = proof.survey.status == ROUTE_SURVEY_HERO_CONCEALED
            ? ROUTE_SURVEY_HERO_CONCEALED_REASON : "route_survey_no_candidate";
        return;
    }
    if (proof.survey.status != ROUTE_SURVEY_SELECTED || !proof.survey.steps || !actions
        || !actions->begin_observation || !actions->end_observation || !actions->order) {
        survey_walk_stop(walk, actions, "route_survey_invalid_proof");
        return;
    }
    walk->target = proof.survey.target;
    if (!actions->begin_observation(actions->context)) {
        survey_walk_stop(walk, actions, "route_survey_walk_observer_unavailable");
        return;
    }
    walk->observation_active = true;
    walk->phase = SURVEY_WALK_ACTIVE;
    if (!actions->order(walk->target, actions->context))
        survey_walk_stop(walk, actions, "route_survey_order_refused");
}

static void survey_walk_tick(SurveyWalk* walk, const SurveyWalkActions* actions, SurveyWalkSample now)
{
    if (walk->phase != SURVEY_WALK_ACTIVE && walk->phase != SURVEY_WALK_FINAL_STILL) return;
    if (now.first_stop) {
        survey_walk_stop(walk, actions, now.first_stop);
        return;
    }
    if (!now.now || now.now < walk->phase_at) {
        survey_walk_stop(walk, actions, "monotonic_clock_unavailable");
        return;
    }
    uint64_t elapsed = now.now - walk->phase_at;
    if (walk->phase == SURVEY_WALK_FINAL_STILL) {
        if (elapsed >= FIXTURE_STILL_NS) walk->phase = SURVEY_WALK_ENDED;
        return;
    }
    if (elapsed >= FIXTURE_WALK_NS) {
        survey_walk_stop(walk, actions, "route_survey_walk_timeout");
        return;
    }
    if (now.goal) return;
    if (route_survey_distance(walk->target, now.tile) != 0 || now.offset_x || now.offset_y) {
        survey_walk_stop(walk, actions, "route_survey_wrong_arrival");
        return;
    }
    survey_walk_close(walk, actions);
    walk->phase_at = now.now;
    walk->phase = SURVEY_WALK_FINAL_STILL;
    walk->outcome = "route_survey_arrived";
}
