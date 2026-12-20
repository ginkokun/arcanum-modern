/* Private Linux ARC_BENCH only. A preview is a compatibility gate, not proof
 * that the actor arrived. The production goal owns all eight-step replanning. */
#define ROUTE_PROBE_SCENARIO "load\nstill 3\nprobe\nend\n"

static const int64_t route_probe_tiles[] = {
    LOCATION_MAKE((int64_t)90228, (int64_t)84144),
    LOCATION_MAKE((int64_t)90228, (int64_t)84141),
    LOCATION_MAKE((int64_t)90227, (int64_t)84145),
    LOCATION_MAKE((int64_t)90228, (int64_t)84145),
};

typedef struct {
    FixtureState initial;
    uint64_t phase_at;
    unsigned phase, progress_count;
    int64_t last_progress_tile;
    int64_t target;
    int32_t expected_map;
} RouteProbe;

static bool scenario_route_probe_parse(const unsigned char* text, size_t size, ScenarioPlan* plan)
{
    static const unsigned char expected[] = ROUTE_PROBE_SCENARIO;
    if (size != sizeof(expected) - 1 || memcmp(text, expected, size) != 0) return false;
    *plan = (ScenarioPlan) {
        .steps = { { SC_LOAD, 0, 0 }, { SC_STILL, 3, 0 }, { SC_PROBE, 0, 0 }, { SC_END, 0, 0 } },
        .count = 4,
    };
    return true;
}

static void route_probe_sample(const char* event, const FixtureState* s,
    uint64_t elapsed_ms, const char* outcome, const BenchPathTrace* trace)
{
    printf("ARC_ROUTE_PROBE {\"event\":\"%s\",\"tile\":[%" PRId64 ",%" PRId64 "],"
           "\"offsets\":[%d,%d],\"origin\":[%" PRId64 ",%" PRId64 "],\"map\":%d,\"game_mode\":%d,"
           "\"story\":%d,\"game_time\":[%u,%u],\"followers\":%d,\"logical\":[%d,%d],\"zoom\":%.9g,"
           "\"alive\":%s,\"combat\":%s,\"turn_based\":%s,\"dialog\":%s,\"tutorial\":%s,\"autosave_busy\":%s,"
           "\"companion_selected\":%s,\"goal_active\":%s,\"elapsed_ms\":%" PRIu64 ",\"result\":\"%s\",\"trace\":",
        event, LOCATION_GET_X(s->tile), LOCATION_GET_Y(s->tile), s->offset_x, s->offset_y, s->origin_x, s->origin_y,
        s->map, s->mode, s->story, s->time.days, s->time.milliseconds, s->followers, hrp_iso_window_width_get(),
        hrp_iso_window_height_get(), (double)modern_ui_bench_zoom(), s->alive ? "true" : "false",
        s->combat ? "true" : "false", s->turn_based ? "true" : "false", s->dialog ? "true" : "false",
        s->tutorial ? "true" : "false", s->autosave ? "true" : "false", s->companion ? "true" : "false",
        s->goal ? "true" : "false", elapsed_ms, outcome);
    if (trace)
        fixture_trace_json(trace);
    else
        printf("null");
    printf("}\n");
    fflush(stdout);
}

static bool route_probe_occupied(int64_t target)
{
    ObjectList objects;
    object_list_location(target, OBJ_TM_CRITTER | OBJ_TM_SCENERY | OBJ_TM_CONTAINER, &objects);
    bool occupied = false;
    for (ObjectNode* node = objects.head; node; node = node->next) {
        if (!(obj_field_int32_get(node->obj, OBJ_F_FLAGS) & OF_NO_BLOCK)
            && (!obj_type_is_critter(obj_field_int32_get(node->obj, OBJ_F_TYPE)) || !critter_is_dead(node->obj))) {
            occupied = true;
            break;
        }
    }
    object_list_destroy(&objects);
    return occupied;
}

static void route_probe_progress(RouteProbe* probe, const FixtureState* s,
    const BenchScenarioCounts* w, uint64_t elapsed)
{
    if (probe->last_progress_tile == s->tile || probe->progress_count >= 64) return;
    probe->last_progress_tile = s->tile;
    ++probe->progress_count;
    const BenchPathTrace trace = path_bench_trace_latest();
    printf("ARC_ROUTE_PROBE {\"event\":\"progress\",\"tile\":[%" PRId64 ",%" PRId64 "],"
           "\"offsets\":[%d,%d],\"elapsed_ms\":%" PRIu64 ",\"replans\":%u,\"trace\":",
        LOCATION_GET_X(s->tile), LOCATION_GET_Y(s->tile), s->offset_x, s->offset_y,
        elapsed / UINT64_C(1000000), trace.searches ? trace.searches - 1 : 0);
    fixture_trace_json(&trace);
    printf(",\"hd\":[%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64
           ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 "]}\n",
        w->requested, w->shown, w->incomplete, w->rejected, w->output, w->texture, w->pack, w->memory);
    fflush(stdout);
}

static const char* route_probe_state_reason(const RouteProbe* probe, const FixtureState* s)
{
    if (modern_autosave_bench_fixture_requested()) return "route_probe_autosave_requested";
    if (s->not_ready) return s->not_ready;
    if (s->map != probe->expected_map) return "route_probe_wrong_map";
    return NULL;
}

static void route_probe_dialog_record(const char* prefix, int script, int64_t pc_tile, int64_t npc_tile, uint64_t elapsed_ms)
{
    printf("%s {\"event\":\"dialog_started\",\"script\":%d,"
           "\"pc_tile\":[%" PRId64 ",%" PRId64 "],\"npc_tile\":[%" PRId64 ",%" PRId64 "],"
           "\"elapsed_ms\":%" PRIu64 "}\n",
        prefix, script, LOCATION_GET_X(pc_tile), LOCATION_GET_Y(pc_tile),
        LOCATION_GET_X(npc_tile), LOCATION_GET_Y(npc_tile), elapsed_ms);
    fflush(stdout);
}

static const char* route_probe_step(RouteProbe* probe, const FixtureState* s,
    const BenchScenarioCounts* w, uint64_t now, uint64_t deadline,
    bool* completed)
{
    if (!now || now >= deadline || now < probe->phase_at) return "route_probe_time_limit";
    const char* reason = route_probe_state_reason(probe, s);
    if (reason) return reason;
    if (probe->phase && !fixture_same_world(&probe->initial, s)) return "route_probe_world_drift";
    if (probe->phase == 0) {
        if (!fixture_stationary(s, s) || s->tile != LOCATION_MAKE((int64_t)FIXTURE_SEED_X, (int64_t)FIXTURE_SEED_Y)
            || s->origin_x != 242860 || s->origin_y != -3487680) return "route_probe_wrong_seed";
        probe->initial = *s;
        probe->phase_at = now;
        probe->phase = 1;
        route_probe_sample("load", s, 0, "observed", NULL);
        return NULL;
    }
    if (probe->phase == 1) {
        if (!fixture_stationary(&probe->initial, s)) return "route_probe_start_drift";
        if (now - probe->phase_at < FIXTURE_STILL_NS) return NULL;
        for (size_t i = 0; i < SDL_arraysize(route_probe_tiles); ++i) {
            if (!scenario_ok()) return "route_probe_interrupted";
            const int64_t tile = route_probe_tiles[i];
            AnimPath path;
            BenchPathTrace trace;
            const bool blocking = tile_is_blocking(tile, false), occupied = route_probe_occupied(tile);
            const bool found = fixture_preview(s->actor, tile, &path, &trace);
            if (found && !probe->target) probe->target = tile;
            printf("ARC_ROUTE_PROBE {\"event\":\"preview\",\"tile\":[%" PRId64 ",%" PRId64 "],"
                   "\"blocking\":%s,\"occupied\":%s,\"found\":%s,\"returned_steps\":%d,\"trace\":",
                LOCATION_GET_X(tile), LOCATION_GET_Y(tile), blocking ? "true" : "false", occupied ? "true" : "false",
                found ? "true" : "false", found ? path.max : 0);
            fixture_trace_json(&trace);
            printf("}\n");
            fflush(stdout);
        }
        FixtureState rechecked;
        if (!scenario_ok()) return "route_probe_interrupted";
        if (!scenario_mode()) return "route_probe_display_changed";
        if (!fixture_state(&rechecked)) return "route_probe_wrong_owner";
        reason = route_probe_state_reason(probe, &rechecked);
        if (reason) return reason;
        if (scroll_bench_active()) return "route_probe_scrolling";
        if (!fixture_same_world(s, &rechecked)) return "route_probe_world_drift";
        if (!fixture_stationary(&probe->initial, &rechecked)) return "route_probe_start_drift";
        if (!probe->target) return "route_probe_no_preview";
        const uint64_t ordered_at = scenario_now();
        if (ordered_at < now || ordered_at >= deadline) return "route_probe_time_limit";
        probe->phase = 2; // Only this phase transition is allowed to issue an order.
        probe->phase_at = ordered_at;
        probe->last_progress_tile = rechecked.tile;
        path_bench_trace_begin(s->actor);
        const bool accepted = anim_goal_move_to_tile(s->actor, probe->target);
        const BenchPathTrace trace = path_bench_trace_latest();
        printf("ARC_ROUTE_PROBE {\"event\":\"order\",\"tile\":[%" PRId64 ",%" PRId64 "],\"accepted\":%s}\n",
            LOCATION_GET_X(probe->target), LOCATION_GET_Y(probe->target), accepted ? "true" : "false");
        fflush(stdout);
        if (!accepted) {
            FixtureState after;
            const uint64_t refused_at = scenario_now();
            if (refused_at < ordered_at || refused_at >= deadline) return "route_probe_time_limit";
            if (!fixture_confirm_refused_order(&rechecked, &after)) return "route_probe_unverified_refusal";
            route_probe_sample("result", &after, 0, "refused", &trace);
            return "route_probe_order_refused";
        }
        return NULL;
    }
    if (probe->phase != 2) return "route_probe_invalid_phase";
    const uint64_t elapsed = now - probe->phase_at;
    route_probe_progress(probe, s, w, elapsed);
    if (elapsed < FIXTURE_WALK_NS && s->goal) return NULL;
    const BenchPathTrace trace = path_bench_trace_latest();
    path_bench_trace_end();
    if (elapsed >= FIXTURE_WALK_NS) {
        route_probe_sample("result", s, elapsed / UINT64_C(1000000), "timeout", &trace);
        return "route_probe_arrival_timeout";
    }
    if (s->tile != probe->target || s->offset_x || s->offset_y) {
        route_probe_sample("result", s, elapsed / UINT64_C(1000000), "wrong_arrival", &trace);
        return "route_probe_wrong_arrival";
    }
    route_probe_sample("result", s, elapsed / UINT64_C(1000000), "arrived", &trace);
    *completed = true;
    return NULL;
}

static bool route_probe_valid_stop(const char* reason)
{
    return reason && (!strcmp(reason, "route_probe_no_preview") || !strcmp(reason, "route_probe_order_refused") || !strcmp(reason, "route_probe_arrival_timeout") || !strcmp(reason, "route_probe_wrong_arrival"));
}
