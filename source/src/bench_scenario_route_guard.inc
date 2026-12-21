/* Private synchronous survey envelope. No order/tick callback is offered;
 * the caller receives a candidate only if the before/after proof passes. */

enum { ROUTE_SURVEY_RESIDENT_CAP = 16 }; /* Current sector_cache_init capacity. */

typedef struct {
    int64_t ids[ROUTE_SURVEY_RESIDENT_CAP];
    size_t count;
    uint64_t counters[3]; /* Load attempts, evictions, write attempts. */
} RouteSurveySnapshot;

typedef bool (*RouteSurveySnapshotRead)(RouteSurveySnapshot* snapshot, void* context);
typedef bool (*RouteSurveyScriptBegin)(void* context);
typedef bool (*RouteSurveyScriptEnd)(uint64_t* calls, void* context);
typedef RouteSurveyResult (*RouteSurveySynchronous)(void* context);
typedef bool (*RouteSurveyHeroConcealed)(void* context);

typedef struct {
    RouteSurveySnapshotRead snapshot;
    RouteSurveyScriptBegin script_begin;
    RouteSurveyScriptEnd script_end;
    RouteSurveyHeroConcealed hero_concealed;
    RouteSurveySynchronous survey;
    void* context;
} RouteSurveyGuard;

typedef struct {
    const char* stop;
    RouteSurveyResult survey;
} RouteSurveyGuardResult;

static bool route_survey_snapshot_valid(const RouteSurveySnapshot* snapshot)
{
    if (snapshot->count > ROUTE_SURVEY_RESIDENT_CAP) return false;
    for (size_t i = 0; i < snapshot->count; ++i) {
        if (snapshot->ids[i] < 0) return false;
        for (size_t j = 0; j < i; ++j) {
            if (snapshot->ids[i] == snapshot->ids[j]) return false;
        }
    }
    return true;
}

static bool route_survey_snapshot_same(const RouteSurveySnapshot* first, const RouteSurveySnapshot* second)
{
    if (!route_survey_snapshot_valid(first) || !route_survey_snapshot_valid(second)
        || first->count != second->count) return false;
    for (unsigned i = 0; i < 3; ++i) {
        if (first->counters[i] != second->counters[i]) return false;
    }
    for (size_t i = 0; i < first->count; ++i) {
        bool seen = false;
        for (size_t j = 0; j < second->count; ++j) {
            if (first->ids[i] == second->ids[j]) {
                seen = true;
                break;
            }
        }
        if (!seen) return false;
    }
    return true;
}

static RouteSurveyGuardResult route_survey_guard_step(const RouteSurveyGuard* guard)
{
    const RouteSurveyGuardResult stopped = { .stop = "route_survey_not_read_only",
        .survey = { .status = ROUTE_SURVEY_INVALID } };
    RouteSurveySnapshot before = { 0 }, after = { 0 };
    uint64_t scripts = 0;
    if (!guard || !guard->snapshot || !guard->script_begin || !guard->script_end || !guard->hero_concealed || !guard->survey
        || !guard->script_begin(guard->context)) return stopped;

    RouteSurveyResult result = { .status = ROUTE_SURVEY_INVALID };
    bool valid = guard->snapshot(&before, guard->context) && route_survey_snapshot_valid(&before);
    if (valid) {
        /* This is outcome C, not a stop: the caller keeps the final still/end.
         * The exact fixed hero is checked before any candidate or native path. */
        if (guard->hero_concealed(guard->context))
            result = (RouteSurveyResult) { .status = ROUTE_SURVEY_HERO_CONCEALED };
        else
            result = guard->survey(guard->context);
        valid = guard->snapshot(&after, guard->context) && route_survey_snapshot_same(&before, &after);
    }
    /* Always end a successfully opened script observation, even on failure. */
    if (!guard->script_end(&scripts, guard->context) || scripts != 0 || !valid) return stopped;
    return (RouteSurveyGuardResult) { .survey = result };
}
