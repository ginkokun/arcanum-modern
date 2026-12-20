/* Owned no-input control only; never route preview, order, save or measure S5. */
typedef struct {
    bool active;
    int unique_id;
} RouteFidgetRun;

typedef struct {
    FixtureState initial;
    uint64_t phase_at;
    uint64_t hold_ns;
    uint64_t fidget_onsets;
    uint64_t first_fidget_ns;
    RouteFidgetRun fidgets[SDL_arraysize(anim_run_info)];
} RouteControl;

typedef struct {
    bool counted;
    bool blocked;
    bool fidget;
    int goal_type;
    RouteFidgetRun fidgets[SDL_arraysize(anim_run_info)];
} RouteControlGoals;

// Mirror the slot iteration and root-node count used by sub_423300, but
// validate every index before reading it and classify every counted run.
static RouteControlGoals route_control_goals(int64_t actor)
{
    RouteControlGoals sample = { .goal_type = -1 };
    int previous = -1;
    for (int slot = anim_find_first(actor); slot != -1; slot = anim_find_next(slot, actor)) {
        if (slot <= previous || (size_t)slot >= SDL_arraysize(anim_run_info)) {
            sample.blocked = true;
            break;
        }
        const AnimRunInfo* run = &anim_run_info[slot];
        const int root = run->goals[0].type;
        if (root < 0 || root >= ANIM_GOAL_MAX || !anim_goal_nodes[root]) {
            sample.blocked = true;
            break;
        }
        // The M5/M7 fidget query uses the first active slot, not the
        // first counted slot. AG_ANIM_FIDGET has no goal aliases.
        if (previous == -1) sample.fidget = root == AG_ANIM_FIDGET;
        previous = slot;
        if (anim_goal_nodes[root]->field_8) continue;
        // Preserve the first counted goal as the diagnostic even if a
        // later slot is what stops the hold. The exemption still scans all.
        if (!sample.counted) {
            sample.goal_type = root;
            sample.counted = true;
        }
        const int step = run->current_goal;
        if (root != AG_ANIM_FIDGET || run->anim_obj != actor || run->id.slot_num != slot
            || step < 0 || (size_t)step >= SDL_arraysize(run->goals)
            || run->cur_stack_data != &run->goals[step] || run->goals[step].type != AG_ANIM_FIDGET) {
            sample.blocked = true;
            break;
        }
        sample.fidgets[slot] = (RouteFidgetRun) { true, run->id.unique_id };
    }
    return sample;
}

static void route_control_note_fidgets(RouteControl* control, const RouteControlGoals* sample, uint64_t elapsed_ns)
{
    for (size_t slot = 0; slot < SDL_arraysize(control->fidgets); ++slot) {
        const RouteFidgetRun old = control->fidgets[slot];
        const RouteFidgetRun current = sample->fidgets[slot];
        if (current.active && (!old.active || old.unique_id != current.unique_id)) {
            if (!control->fidget_onsets) control->first_fidget_ns = elapsed_ns;
            ++control->fidget_onsets;
        }
        control->fidgets[slot] = current;
    }
}

static bool scenario_route_control_parse(const unsigned char* text, size_t size,
    ScenarioPlan* plan, uint64_t* hold_ns)
{
    ScenarioPlan parsed;
    if (!scenario_parse(text, size, &parsed) || parsed.count < 3 || parsed.count > 4)
        return false;
    // The existing parser already bounds each still to 30 s and the total to 60 s.
    unsigned seconds = 0;
    for (unsigned index = 1; index + 1 < parsed.count; ++index) {
        if (parsed.steps[index].op != SC_STILL) return false;
        seconds += (unsigned)parsed.steps[index].x;
    }
    *plan = parsed;
    *hold_ns = seconds * UINT64_C(1000000000);
    return true;
}

static void route_control_sample(const char* event, const FixtureState* s, uint64_t elapsed_ns)
{
    printf("ARC_ROUTE_CONTROL {\"event\":\"%s\",\"tile\":[%" PRId64 ",%" PRId64 "],"
           "\"origin\":[%" PRId64 ",%" PRId64 "],\"elapsed_ms\":%" PRIu64 "}\n",
        event, LOCATION_GET_X(s->tile), LOCATION_GET_Y(s->tile), s->origin_x, s->origin_y,
        elapsed_ns / UINT64_C(1000000));
    fflush(stdout);
}

static void route_control_active_goal(const RouteControlGoals* goals, uint64_t elapsed_ns)
{
    printf("ARC_ROUTE_CONTROL {\"event\":\"active_goal\",\"goal_type\":%d,"
           "\"fidget\":%s,\"elapsed_ms\":%" PRIu64 "}\n",
        goals->goal_type, goals->fidget ? "true" : "false", elapsed_ns / UINT64_C(1000000));
    fflush(stdout);
}

static void route_control_teardown(const RouteControl* control, bool complete, const char* reason)
{
    printf("ARC_ROUTE_CONTROL {\"event\":\"teardown\",\"completed\":%s,\"reason\":\"%s\","
           "\"fidget_onsets\":%" PRIu64 ",\"first_fidget_elapsed_ms\":",
        complete ? "true" : "false", reason, control->fidget_onsets);
    if (control->fidget_onsets)
        printf("%" PRIu64, control->first_fidget_ns / UINT64_C(1000000));
    else
        printf("null");
    printf("}\n");
    fflush(stdout);
}

static const char* route_control_step(RouteControl* control, const FixtureState* s,
    uint64_t now, uint64_t deadline, bool* completed)
{
    if (!now || now >= deadline || now < control->phase_at) return "time_limit";
    if (!control->phase_at) {
        if (!fixture_stationary(s, s)
            || s->tile != LOCATION_MAKE((int64_t)FIXTURE_SEED_X, (int64_t)FIXTURE_SEED_Y)
            || s->origin_x != 242860 || s->origin_y != -3487680)
            return "route_control_wrong_seed";
        const RouteControlGoals goals = route_control_goals(s->actor);
        if (goals.counted || goals.blocked) return "route_control_wrong_seed";
        control->initial = *s;
        control->phase_at = now;
        route_control_sample("load", s, 0);
        return NULL;
    }
    if (s->tile != control->initial.tile || s->offset_x || s->offset_y)
        return "route_control_tile_changed";
    if (s->origin_x != control->initial.origin_x || s->origin_y != control->initial.origin_y)
        return "route_control_origin_changed";
    const uint64_t elapsed = now - control->phase_at;
    const RouteControlGoals goals = route_control_goals(s->actor);
    if (goals.blocked) {
        route_control_active_goal(&goals, elapsed);
        return "route_control_active_goal";
    }
    if (!fixture_same_world(&control->initial, s)) return "route_control_world_changed";
    route_control_note_fidgets(control, &goals, elapsed);
    if (elapsed < control->hold_ns) return NULL;
    route_control_sample("hold_end", s, elapsed);
    *completed = true;
    return NULL;
}
