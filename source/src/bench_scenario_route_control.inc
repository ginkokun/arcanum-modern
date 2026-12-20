/* Owned no-input control only; never route preview, order, save or measure S5. */
typedef struct {
    FixtureState initial;
    uint64_t phase_at;
    uint64_t hold_ns;
} RouteControl;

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

static void route_control_active_goal(int64_t actor, uint64_t elapsed_ns)
{
    AnimID id;
    int type = -1; // Unavailable; never replace the original stop reason.
    if (sub_423300(actor, &id) && id.slot_num >= 0
        && (size_t)id.slot_num < sizeof(anim_run_info) / sizeof(anim_run_info[0])) {
        type = (int)anim_run_info[id.slot_num].goals[0].type;
    }
    printf("ARC_ROUTE_CONTROL {\"event\":\"active_goal\",\"goal_type\":%d,"
           "\"fidget\":%s,\"elapsed_ms\":%" PRIu64 "}\n",
        type, anim_is_fidgeting(actor) ? "true" : "false", elapsed_ns / UINT64_C(1000000));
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
        control->initial = *s;
        control->phase_at = now;
        route_control_sample("load", s, 0);
        return NULL;
    }
    if (s->tile != control->initial.tile || s->offset_x || s->offset_y)
        return "route_control_tile_changed";
    if (s->origin_x != control->initial.origin_x || s->origin_y != control->initial.origin_y)
        return "route_control_origin_changed";
    if (s->goal) {
        route_control_active_goal(s->actor, now - control->phase_at);
        return "route_control_active_goal";
    }
    if (!fixture_same_world(&control->initial, s)) return "route_control_world_changed";
    const uint64_t elapsed = now - control->phase_at;
    if (elapsed < control->hold_ns) return NULL;
    route_control_sample("hold_end", s, elapsed);
    *completed = true;
    return NULL;
}
