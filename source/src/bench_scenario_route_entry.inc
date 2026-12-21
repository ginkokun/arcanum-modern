/* Private bridge for the new route mode. No old probe, save command, or
 * alternate order path is accepted by this entry. */

#define ROUTE_SURVEY_TEXT "load\nstill 3\nsurvey\nstill 3\nend\n"

typedef struct {
    SurveyWalk walk;
    FixtureState initial;
    RouteSurveySnapshot walk_before;
    uint32_t scripts[36][3];
    uint64_t sector_delta[3];
    uint64_t loaded_at;
    bool deadline_at_order;
    bool observation_present, observation_complete, observation_reported, order_issued;
    RouteSurveyRun run;
} RouteSurveyEntry;

static bool route_survey_entry_parse(const unsigned char* text, size_t size, ScenarioPlan* plan)
{
    static const unsigned char expected[] = ROUTE_SURVEY_TEXT;
    if (size != sizeof(expected) - 1 || memcmp(text, expected, size) != 0) return false;
    *plan = (ScenarioPlan) {
        .steps = { { SC_LOAD, 0, 0 }, { SC_STILL, 3, 0 }, { SC_SURVEY, 0, 0 }, { SC_STILL, 3, 0 }, { SC_END, 0, 0 } },
        .count = 5,
    };
    return true;
}

static bool route_survey_entry_goals(int64_t actor, bool moving, RouteSurveyTile target, bool* active)
{
    int previous = -1;
    *active = false;
    const int64_t dest = LOCATION_MAKE((int64_t)target.x, (int64_t)target.y);
    for (int slot = anim_find_first(actor); slot != -1; slot = anim_find_next(slot, actor)) {
        if (slot <= previous || (size_t)slot >= SDL_arraysize(anim_run_info)) return false;
        previous = slot;
        const AnimRunInfo* run = &anim_run_info[slot];
        const int root = run->goals[0].type;
        if (root < 0 || root >= ANIM_GOAL_MAX || !anim_goal_nodes[root]) return false;
        if (anim_goal_nodes[root]->field_8) continue;
        const int step = run->current_goal;
        if (run->anim_obj != actor || run->id.slot_num != slot || step < 0
            || (size_t)step >= SDL_arraysize(run->goals) || run->cur_stack_data != &run->goals[step])
            return false;
        if (root == AG_ANIM_FIDGET && run->goals[step].type == AG_ANIM_FIDGET) continue;
        if (!moving || *active || (root != AG_MOVE_TO_TILE && root != AG_RUN_TO_TILE)
            || run->goals[0].params[AGDATA_TARGET_TILE].loc != dest) return false;
        int goal = run->goals[step].type;
        if (goal < 0 || goal >= ANIM_GOAL_MAX || !anim_goal_nodes[goal]) return false;
        *active = true;
    }
    return true;
}

static bool route_survey_entry_begin_observation(void* context)
{
    RouteSurveyEntry* entry = context;
    return !entry->observation_present
        && route_survey_native_snapshot(&entry->walk_before, &entry->run.native)
        && script_bench_route_begin(entry->run.native.actor);
}

static bool route_survey_entry_order(RouteSurveyTile target, void* context)
{
    RouteSurveyEntry* entry = context;
    if (entry->order_issued || !scenario_ok() || !scenario_mode() || scroll_bench_active()) return false;
    const uint64_t now = scenario_now();
    if (!now || now < entry->walk.phase_at || now >= entry->run.native.deadline) {
        entry->deadline_at_order = true;
        return false;
    }
    entry->walk.phase_at = now;
    entry->order_issued = true;
    return anim_goal_move_to_tile(entry->run.native.actor, LOCATION_MAKE((int64_t)target.x, (int64_t)target.y));
}

static void route_survey_entry_end_observation(void* context)
{
    RouteSurveyEntry* entry = context;
    RouteSurveySnapshot after = { 0 };
    const bool scripts = script_bench_route_finish(entry->scripts);
    const bool counters = route_survey_native_snapshot(&after, &entry->run.native)
        && route_walk_sector_delta(entry->walk_before.counters, after.counters, entry->sector_delta);
    entry->observation_present = true;
    entry->observation_complete = scripts && counters;
    for (unsigned i = 0; i < 3; ++i) {
        if (entry->sector_delta[i] > UINT32_MAX) {
            entry->sector_delta[i] = 0;
            entry->observation_complete = false;
        }
    }
}

static SurveyWalkActions route_survey_entry_actions(RouteSurveyEntry* entry)
{
    return (SurveyWalkActions) {
        route_survey_entry_begin_observation,
        route_survey_entry_order,
        route_survey_entry_end_observation,
        entry,
    };
}

static SurveyWalkSample route_survey_entry_sample(const FixtureState* state, uint64_t now, bool goal)
{
    return (SurveyWalkSample) {
        .now = now,
        .tile = { (int32_t)LOCATION_GET_X(state->tile), (int32_t)LOCATION_GET_Y(state->tile) },
        .offset_x = state->offset_x,
        .offset_y = state->offset_y,
        .origin_x = state->origin_x,
        .origin_y = state->origin_y,
        .goal = goal,
    };
}

static bool route_survey_entry_same(const FixtureState* first, const FixtureState* after)
{
    /* During one synchronous survey the game clock cannot advance. */
    return fixture_same_world(first, after)
        && first->time.days == after->time.days && first->time.milliseconds == after->time.milliseconds
        && first->tile == after->tile && first->origin_x == after->origin_x && first->origin_y == after->origin_y
        && !after->offset_x && !after->offset_y;
}

static const char* route_survey_entry_close(RouteSurveyEntry* entry, const char* stop)
{
    const SurveyWalkActions actions = route_survey_entry_actions(entry);
    survey_walk_stop(&entry->walk, &actions, stop);
    return entry->walk.outcome;
}

/* Once, after the caller records the semantic walk outcome and before End.
 * Do not fabricate a packet for an order that was never attempted or was
 * refused, or for an asynchronous crash with no completed observation. */
static bool route_survey_entry_emit_walk_observed(RouteSurveyEntry* entry)
{
    if (!entry->observation_present || entry->observation_reported || !entry->order_issued
        || (entry->walk.phase != SURVEY_WALK_FINAL_STILL && entry->walk.phase != SURVEY_WALK_STOPPED)
        || (entry->walk.outcome && !strcmp(entry->walk.outcome, "route_survey_order_refused"))) return false;
    entry->observation_reported = true;
    printf("ARC_ROUTE_SURVEY {\"event\":\"walk_observed\",\"script_counts\":[");
    for (unsigned i = 0; i < 36; ++i) {
        printf("%s[%" PRIu32 ",%" PRIu32 ",%" PRIu32 "]", i ? "," : "",
            entry->scripts[i][0], entry->scripts[i][1], entry->scripts[i][2]);
    }
    printf("],\"sector_walk_delta\":[%" PRIu64 ",%" PRIu64 ",%" PRIu64 "],"
           "\"walk_observation_complete\":%s}\n",
        entry->sector_delta[0], entry->sector_delta[1], entry->sector_delta[2],
        entry->observation_complete ? "true" : "false");
    fflush(stdout);
    return true;
}

/* Caller supplies the existing window/input/autosave/graphics failure
 * before reading state when possible. Always close the observer on that path. */
static const char* route_survey_entry_tick(RouteSurveyEntry* entry, const FixtureState* state,
    const char* outer_stop, int expected_map, uint64_t now, uint64_t deadline, bool* completed)
{
    const SurveyWalkActions actions = route_survey_entry_actions(entry);
    *completed = entry->walk.phase == SURVEY_WALK_ENDED;
    if (*completed) return NULL;
    if (entry->walk.phase == SURVEY_WALK_STOPPED) return entry->walk.outcome;
    if (outer_stop || !state) return route_survey_entry_close(entry, outer_stop ? outer_stop : "route_survey_wrong_owner");
    const bool moving = entry->walk.phase == SURVEY_WALK_ACTIVE;
    const char* stop = state->not_ready;
    if (!stop && !state->ready) stop = "route_survey_not_ready";
    bool active = false;
    if (!stop && (state->map != expected_map || (entry->loaded_at && !fixture_same_world(&entry->initial, state))))
        stop = "route_survey_world_changed";
    if (!stop && (!now || now >= deadline || (entry->loaded_at && now < entry->loaded_at))) stop = "time_limit";
    if (!stop && !route_survey_entry_goals(state->actor, moving, entry->walk.target, &active))
        stop = "route_survey_active_goal";
    if (stop) return route_survey_entry_close(entry, stop);
    if (!entry->loaded_at) {
        if (state->tile != LOCATION_MAKE((int64_t)FIXTURE_SEED_X, (int64_t)FIXTURE_SEED_Y)
            || state->offset_x || state->offset_y || state->origin_x != 242860 || state->origin_y != -3487680)
            return route_survey_entry_close(entry, "route_survey_wrong_seed");
        entry->initial = *state;
        entry->loaded_at = now;
        return NULL;
    }
    if (entry->walk.phase == SURVEY_WALK_READY) {
        if (state->tile != entry->initial.tile || state->offset_x || state->offset_y
            || state->origin_x != entry->initial.origin_x || state->origin_y != entry->initial.origin_y)
            return route_survey_entry_close(entry, "route_survey_initial_still_drift");
        if (now - entry->loaded_at < FIXTURE_STILL_NS) return NULL;
        entry->run.native = (RouteSurveyNative) { state->actor, deadline };
        entry->run.camera = (RouteSurveyCameraFacts) { .width = hrp_iso_window_width_get(),
            .height = hrp_iso_window_height_get(),
            .loaded_x = state->origin_x,
            .loaded_y = state->origin_y,
            .seed = { (int32_t)LOCATION_GET_X(state->tile), (int32_t)LOCATION_GET_Y(state->tile) } };
        const RouteSurveyGuardResult proof = route_survey_run_once(&entry->run);
        if (proof.stop) return route_survey_entry_close(entry, proof.stop);
        FixtureState after;
        if (!scenario_ok() || !scenario_mode() || scroll_bench_active()
            || !fixture_state_read(&after, false) || !after.ready
            || !route_survey_entry_same(state, &after)
            || !route_survey_entry_goals(after.actor, false, (RouteSurveyTile) { 0 }, &active))
            return route_survey_entry_close(entry, "route_survey_postcheck_changed");
        const uint64_t checked = scenario_now();
        if (!checked || checked < now || checked >= deadline) return route_survey_entry_close(entry, "time_limit");
        survey_walk_begin(&entry->walk, &actions, proof, route_survey_entry_sample(&after, checked, active));
        if (entry->deadline_at_order) entry->walk.outcome = "time_limit";
    } else {
        const uint64_t checked = scenario_now();
        if (!checked || checked < now || checked >= deadline) return route_survey_entry_close(entry, "time_limit");
        survey_walk_tick(&entry->walk, &actions, route_survey_entry_sample(state, checked, active));
    }
    if (entry->walk.phase == SURVEY_WALK_STOPPED) return entry->walk.outcome;
    *completed = entry->walk.phase == SURVEY_WALK_ENDED;
    return NULL;
}
