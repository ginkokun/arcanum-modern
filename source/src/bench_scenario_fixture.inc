/* This code is included only by the Linux ARC_BENCH scenario. It does not expose
 * movement, save, or gate controls to the normal player or the S5 parser. */
#define FIXTURE_WALK_TEXT "walk 90228 84144\n"
#define FIXTURE_SCENARIO_TEXT "load\nstill 3\n" FIXTURE_WALK_TEXT "still 3\nsave\nend\n"
#define FIXTURE_GATE_DIR "/run/s5-fixture-gate"
#define FIXTURE_SLOT "Slot0096"
#define FIXTURE_DESCRIPTION "S5Fixture"
enum { FIXTURE_TARGET_X = 90228,
    FIXTURE_TARGET_Y = 84144,
    FIXTURE_SEED_X = 90226,
    FIXTURE_SEED_Y = 84176 };
#define FIXTURE_WALK_NS UINT64_C(60000000000)
#define FIXTURE_STILL_NS UINT64_C(3000000000)
#define FIXTURE_SAVE_GATE_NS UINT64_C(30000000000)

static bool scenario_fixture_parse(const unsigned char* text, size_t size, ScenarioPlan* plan)
{
    static const unsigned char expected[] = FIXTURE_SCENARIO_TEXT;
    if (size != sizeof(expected) - 1 || memcmp(text, expected, size) != 0) return false;
    *plan = (ScenarioPlan) {
        .steps = { { SC_LOAD, 0, 0 }, { SC_STILL, 3, 0 },
            { SC_WALK, FIXTURE_TARGET_X, FIXTURE_TARGET_Y }, { SC_STILL, 3, 0 },
            { SC_SAVE, 0, 0 }, { SC_END, 0, 0 } },
        .count = 6,
    };
    return true;
}

static bool fixture_parse_token(const char* token)
{
    return token && strlen(token) == 64 && strspn(token, "0123456789abcdef") == 64;
}

static int fixture_save_gate(const char* token)
{
    // Private parent-controlled read-only mount. Missing waits; an incorrect,
    // oversized, linked or partial publication is an immediate refusal.
    int path = open(FIXTURE_GATE_DIR, O_RDONLY | O_CLOEXEC | O_DIRECTORY | O_NOFOLLOW);
    if (path < 0) return -1;
    int fd = openat(path, "ready", O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    int fault = errno;
    close(path);
    if (fd < 0) return fault == ENOENT ? 0 : -1;
    char actual[65];
    struct stat status;
    bool valid = fstat(fd, &status) == 0 && S_ISREG(status.st_mode)
        && status.st_nlink == 1 && status.st_size == 64
        && read(fd, actual, sizeof(actual)) == 64 && memcmp(actual, token, 64) == 0;
    close(fd);
    return valid ? 1 : -1;
}

typedef struct {
    int64_t actor, tile, origin_x, origin_y;
    DateTime time;
    int map, mode, story, followers, offset_x, offset_y;
    bool alive, combat, turn_based, dialog, tutorial, autosave, companion, goal, ready;
    const char* not_ready;
} FixtureState;

static const char* fixture_not_ready(const FixtureState* s)
{
    if (s->dialog) return "route_probe_dialog";
    if (s->mode != INTGAME_MODE_MAIN) return "route_probe_interface_mode";
    if (s->combat) return "route_probe_combat";
    if (s->turn_based) return "route_probe_turn_based";
    if (s->tutorial) return "route_probe_tutorial";
    if (s->autosave) return "route_probe_autosave";
    if (s->companion) return "route_probe_companion";
    if (mainmenu_ui_is_active()) return "route_probe_menu";
    if (wmap_ui_is_created()) return "route_probe_world_map";
    if (teleport_is_teleporting()) return "route_probe_teleport";
    if (gamelib_in_reset()) return "route_probe_reset";
    if (gamelib_in_load()) return "route_probe_load";
    if (gamelib_in_save()) return "route_probe_save";
    if (modern_follow_camera_active()) return "route_probe_follow_camera";
    if (modern_combat_input_blocked()) return "route_probe_combat_input";
    if (*modern_world_updates_error()) return "route_probe_world_updates";
    if (!s->alive) return "route_probe_actor_unavailable";
    if (s->map <= 0) return "route_probe_wrong_map";
    return NULL;
}

static bool fixture_state_read(FixtureState* s, bool read_goal)
{
    *s = (FixtureState) { 0 };
    s->actor = player_get_local_pc_obj();
    if (!s->actor || !obj_handle_is_valid(s->actor)
        || !player_is_pc_obj(s->actor) || tig_net_is_active()
        || SDL_strcasecmp(gamelib_current_module_name_get(), "Arcanum") != 0
        || strcmp(modern_save_directory_get(), "/private/modules") != 0) return false;
    int64_t followers[128];
    s->tile = obj_field_int64_get(s->actor, OBJ_F_LOCATION);
    s->offset_x = obj_field_int32_get(s->actor, OBJ_F_OFFSET_X);
    s->offset_y = obj_field_int32_get(s->actor, OBJ_F_OFFSET_Y);
    s->map = map_current_map();
    s->mode = intgame_mode_get();
    s->story = script_story_state_get();
    s->time = sub_45A7C0();
    s->followers = modern_followers_get(followers, SDL_arraysize(followers));
    s->alive = !critter_is_dead(s->actor) && !critter_is_unconscious(s->actor);
    s->combat = combat_critter_is_combat_mode_active(s->actor);
    s->turn_based = combat_turn_based_is_active();
    s->dialog = dialog_ui_is_local_pc_in_dialog();
    s->tutorial = modern_tutorial_active();
    s->autosave = modern_autosave_bench_busy();
    s->companion = modern_party_selected() != OBJ_HANDLE_NULL;
    if (read_goal) s->goal = sub_423300(s->actor, NULL);
    s->not_ready = fixture_not_ready(s);
    s->ready = s->not_ready == NULL;
    location_origin_get(&s->origin_x, &s->origin_y);
    return true;
}

static bool fixture_state(FixtureState* s)
{
    return fixture_state_read(s, true);
}

static bool fixture_same_world(const FixtureState* a, const FixtureState* b)
{
    return a->actor == b->actor && a->map == b->map && a->story == b->story && a->followers == b->followers
        && (b->time.days > a->time.days
            || (b->time.days == a->time.days && b->time.milliseconds >= a->time.milliseconds));
}

static bool fixture_stationary(const FixtureState* a, const FixtureState* b)
{
    return !b->goal && !a->offset_x && !a->offset_y && !b->offset_x && !b->offset_y
        && a->tile == b->tile && a->origin_x == b->origin_x && a->origin_y == b->origin_y;
}

// Native Move may alter actor/goal state before returning false. Only a
// fresh safe, stationary snapshot can attest refusal without movement.
static bool fixture_confirm_refused_order(const FixtureState* before, FixtureState* after)
{
    return scenario_ok() && scenario_mode() && fixture_state(after) && after->ready && !scroll_bench_active()
        && hrp_iso_window_width_get() == 1720 && hrp_iso_window_height_get() == 720 && modern_ui_bench_zoom() == 2.0f
        && fixture_same_world(before, after) && fixture_stationary(before, after);
}

static void fixture_emit(const char* event, const FixtureState* s, int path_length)
{
    printf("ARC_FIXTURE {\"event\":\"%s\",\"tile\":[%" PRId64 ",%" PRId64 "],"
           "\"origin\":[%" PRId64 ",%" PRId64 "],\"map\":%d,\"game_mode\":%d,\"story\":%d,"
           "\"game_time\":[%u,%u],\"logical\":[%d,%d],\"zoom\":%.9g,\"followers\":%d,\"alive\":%s,\"combat\":%s,"
           "\"turn_based\":%s,\"dialog\":%s,\"tutorial\":%s,\"autosave_busy\":%s,"
           "\"companion_selected\":%s,\"goal_active\":%s,\"path_length\":%d}\n",
        event, LOCATION_GET_X(s->tile), LOCATION_GET_Y(s->tile), s->origin_x, s->origin_y,
        s->map, s->mode, s->story, s->time.days, s->time.milliseconds,
        hrp_iso_window_width_get(), hrp_iso_window_height_get(), (double)modern_ui_bench_zoom(), s->followers,
        s->alive ? "true" : "false", s->combat ? "true" : "false", s->turn_based ? "true" : "false",
        s->dialog ? "true" : "false", s->tutorial ? "true" : "false", s->autosave ? "true" : "false",
        s->companion ? "true" : "false", s->goal ? "true" : "false", path_length);
    fflush(stdout);
}

static bool fixture_preview(int64_t actor, int64_t target, AnimPath* path, BenchPathTrace* trace)
{
    path_bench_trace_begin(actor);
    const bool found = anim_preview_path(actor, target, false, path);
    *trace = path_bench_trace_latest();
    path_bench_trace_end();
    if (trace->reason && !strcmp(trace->reason, "not_run")) trace->reason = "preview_precheck";
    return found;
}

static const char* fixture_walk(int64_t actor, int64_t target, int* count, BenchPathTrace* trace)
{
    AnimPath preview;
    if (!fixture_preview(actor, target, &preview, trace)) return "fixture_path_not_found";
    path_bench_trace_begin(actor); // Native movement will stream/replan itself.
    if (!anim_goal_move_to_tile(actor, target)) return "fixture_order_refused";
    *count = preview.max;
    return NULL;
}

static void fixture_trace_json(const BenchPathTrace* trace)
{
    const char* reason = trace->reason ? trace->reason : "not_run";
    printf("{\"reason\":\"%s\",\"unclamped_steps\":", reason);
    if (trace->unclamped_steps > 0)
        printf("%d", trace->unclamped_steps);
    else
        printf("null");
    printf(",\"expanded\":%d,\"grid\":[%d,%d],\"elapsed_ms\":%d}",
        trace->expanded, trace->width, trace->height, trace->elapsed_ms);
}

static bool fixture_slot_unused(void)
{
    TigFileList found;
    tig_file_list_create(&found, "Save\\" FIXTURE_SLOT "*");
    const bool unused = found.count == 0;
    tig_file_list_destroy(&found);
    return unused;
}

typedef struct {
    FixtureState initial, arrived, last;
    BenchPathTrace preview;
    uint64_t phase_at;
    unsigned phase;
    int32_t expected_map;
    bool save_invoked, saved;
} FixtureBuild;

static const char* fixture_build_step(FixtureBuild* build, const FixtureState* s, uint64_t now,
    const char* token, bool* completed)
{
    build->last = *s;
    if (!now) return "fixture_monotonic_unavailable";
    if (modern_autosave_bench_fixture_requested()) return "fixture_autosave_requested";
    if (s->map != build->expected_map) return "fixture_wrong_map";
    const int64_t target = LOCATION_MAKE((int64_t)FIXTURE_TARGET_X, (int64_t)FIXTURE_TARGET_Y);
    if (build->phase && (now < build->phase_at || !fixture_same_world(&build->initial, s)))
        return "fixture_world_drift";
    if (!s->ready) return "fixture_unsafe_game_state";
    switch (build->phase) {
    case 0:
        if (!fixture_stationary(s, s) || s->tile != LOCATION_MAKE((int64_t)FIXTURE_SEED_X, (int64_t)FIXTURE_SEED_Y)
            || s->origin_x != 242860 || s->origin_y != -3487680)
            return "fixture_wrong_seed_state";
        build->initial = *s;
        fixture_emit("load", s, 0);
        break;
    case 1: {
        if (!fixture_stationary(&build->initial, s)) return "fixture_start_drift";
        if (now - build->phase_at < FIXTURE_STILL_NS) return NULL;
        int count;
        const char* refusal = fixture_walk(s->actor, target, &count, &build->preview);
        if (refusal) {
            if (!strcmp(refusal, "fixture_order_refused")) {
                FixtureState after;
                if (!fixture_confirm_refused_order(s, &after)) return "fixture_unverified_order_refusal";
                build->last = after;
            }
            return refusal;
        }
        fixture_emit("walk_order", s, count);
        break;
    }
    case 2:
        if (now - build->phase_at >= FIXTURE_WALK_NS) return "fixture_arrival_timeout";
        if (s->goal) return NULL;
        if (s->tile != target || s->offset_x || s->offset_y) return "fixture_wrong_arrival";
        path_bench_trace_end();
        build->arrived = *s;
        fixture_emit("walk_arrived", s, 0);
        break;
    case 3:
        if (!fixture_stationary(&build->arrived, s)) return "fixture_arrival_drift";
        if (now - build->phase_at < FIXTURE_STILL_NS) return NULL;
        fixture_emit("save_ready", s, 0);
        break;
    case 4: {
        if (!fixture_stationary(&build->arrived, s)) return "fixture_arrival_drift";
        if (now - build->phase_at >= FIXTURE_SAVE_GATE_NS) return "fixture_save_gate_timeout";
        const int permit = fixture_save_gate(token);
        if (!permit) return NULL;
        if (permit != 1 || !fixture_slot_unused()) return "fixture_save_gate_refused";
        if (bench_scenario_focus_lost() || bench_scenario_interrupted()) return "fixture_interrupted_at_save";
        if (modern_autosave_bench_fixture_requested()) return "fixture_autosave_requested";
        FixtureState confirmed;
        if (!fixture_state(&confirmed) || !confirmed.ready) return "fixture_unsafe_game_state";
        if (!fixture_same_world(s, &confirmed) || !fixture_stationary(&build->arrived, &confirmed))
            return "fixture_arrival_drift";
        build->save_invoked = true;
        build->saved = gamelib_save(FIXTURE_SLOT, FIXTURE_DESCRIPTION);
        if (!build->saved) return "fixture_native_save_failed";
        fixture_emit("save_result", &confirmed, 0);
        break;
    }
    case 5:
        if (!fixture_stationary(&build->arrived, s) || !build->saved) return "fixture_after_save_drift";
        *completed = true;
        return NULL;
    default:
        return "fixture_invalid_phase";
    }
    build->phase_at = now;
    ++build->phase;
    return NULL;
}

static bool fixture_valid_stop(const char* reason)
{
    return reason && (!strcmp(reason, "fixture_path_not_found") || !strcmp(reason, "fixture_order_refused") || !strcmp(reason, "fixture_arrival_timeout") || !strcmp(reason, "fixture_wrong_arrival") || !strcmp(reason, "fixture_unsafe_game_state") || !strcmp(reason, "fixture_start_drift") || !strcmp(reason, "fixture_arrival_drift") || !strcmp(reason, "fixture_wrong_seed_state"));
}
