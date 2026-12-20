/* Asset-free test doubles. The included state machine and parser are
 * production. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define SDL_strcasecmp strcasecmp
#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
#define LOCATION_GET_X(v) ((v)&0xFFFFFFFF)
#define LOCATION_GET_Y(v) (((v) >> 32) & 0xFFFFFFFF)
#define LOCATION_MAKE(x, y) ((int64_t)(x) | ((int64_t)(y) << 32))
enum {
    OBJ_HANDLE_NULL,
    OBJ_F_LOCATION,
    OBJ_F_OFFSET_X,
    OBJ_F_OFFSET_Y,
    OBJ_F_FLAGS,
    OBJ_F_TYPE,
    INTGAME_MODE_MAIN = 0
};
typedef struct {
    int count;
} TigFileList;
typedef struct {
    int8_t rotations[128];
    int max;
} AnimPath;
typedef struct {
    unsigned days, milliseconds;
} DateTime;
static int scenario_condition, walk_goal, preview_ok = 1, save_ok = 1,
                                          save_count, walk_count, existing;
static bool in_dialog, autosave, active_combat, selected, dead, blocked, autosave_request, input;
static bool turn_based, tutorial, menu, world_map, teleport, in_reset, in_load, in_save, follow_camera, bad_updates;
static int64_t actor_tile, origin_x, origin_y;
static int actor_offset_x, order_effect;
static bool invalid_view;
static unsigned elapsed_game_ms = 1245;
typedef struct {
    const char* reason;
    int unclamped_steps, expanded, width, height, elapsed_ms;
    unsigned searches;
} BenchPathTrace;
typedef struct ObjectNode {
    int64_t obj;
    struct ObjectNode* next;
} ObjectNode;
typedef struct {
    ObjectNode* head;
} ObjectList;
enum { OBJ_TM_CRITTER = 1,
    OBJ_TM_SCENERY = 2,
    OBJ_TM_CONTAINER = 4,
    OF_NO_BLOCK = 8 };
static bool occupied_fixture;
static int occupancy_flags, occupancy_type;
static ObjectNode test_occupant = { 2, NULL };
static int path_steps = 8, refusals, preview_ordinal;
static uint64_t probe_clock;
static int64_t ordered;
static bool scan_tiles;
static const int64_t sample_tiles[] = {
    LOCATION_MAKE(90228, 84144),
    LOCATION_MAKE(90228, 84141),
    LOCATION_MAKE(90227, 84145),
    LOCATION_MAKE(90228, 84145),
};
static void path_bench_trace_begin(int64_t actor) { assert(actor == 1); }
static BenchPathTrace path_bench_trace_latest(void)
{
    return (BenchPathTrace) { "found", 75, 4, 100, 125, 2, 1 };
}

typedef struct {
    uint64_t requested, shown, incomplete, rejected, output, texture, pack,
        memory;
} BenchScenarioCounts;

static const BenchScenarioCounts route_hd = { .requested = 1, .shown = 1 };
static void path_bench_trace_end(void) { }
static bool tile_is_blocking(int64_t loc, bool loose)
{
    assert(loc && !loose);
    return false;
}
static void object_list_location(int64_t loc, int flags, ObjectList* l)
{
    assert(loc && flags == 7);
    l->head = occupied_fixture ? &test_occupant : NULL;
}
static void object_list_destroy(ObjectList* l) { assert(l); }
static bool obj_type_is_critter(int type) { return type == OBJ_TM_CRITTER; }
static bool scenario_ok(void) { return !input && !autosave_request; }
static bool scenario_mode(void) { return !input; }
static bool scroll_bench_active(void) { return false; }
static uint64_t scenario_now(void) { return probe_clock; }
static int64_t player_get_local_pc_obj(void) { return 1; }
static bool obj_handle_is_valid(int64_t obj) { return obj == 1; }
static bool player_is_pc_obj(int64_t obj) { return obj == 1; }
static bool tig_net_is_active(void) { return false; }
static const char* gamelib_current_module_name_get(void) { return "Arcanum"; }
static const char* modern_save_directory_get(void)
{
    return "/private/modules";
}
static int64_t obj_field_int64_get(int64_t obj, int field)
{
    assert(obj == 1 && field == OBJ_F_LOCATION);
    return actor_tile;
}
static int obj_field_int32_get(int64_t obj, int field)
{
    if (obj == 2) {
        if (field == OBJ_F_TYPE) return occupancy_type;
        if (field == OBJ_F_FLAGS) return occupancy_flags;
        assert(0);
    }

    assert(obj == 1 && (field == OBJ_F_OFFSET_X || field == OBJ_F_OFFSET_Y));
    return field == OBJ_F_OFFSET_X ? actor_offset_x : 0;
}
static int map_current_map(void) { return 16; }
static int intgame_mode_get(void) { return scenario_condition; }
static int script_story_state_get(void) { return 4; }
static DateTime sub_45A7C0(void) { return (DateTime) { 341, elapsed_game_ms }; }
static int modern_followers_get(int64_t* f, int n)
{
    assert(f && n == 128);
    return 1;
}
static bool critter_is_dead(int64_t obj)
{
    if (obj == 2) return true;
    assert(obj == 1);
    return dead;
}
static bool critter_is_unconscious(int64_t obj)
{
    assert(obj == 1);
    return false;
}
static bool combat_critter_is_combat_mode_active(int64_t obj)
{
    assert(obj == 1);
    return active_combat;
}
static bool combat_turn_based_is_active(void) { return turn_based; }
static bool dialog_ui_is_local_pc_in_dialog(void) { return in_dialog; }
static bool modern_tutorial_active(void) { return tutorial; }
static bool modern_autosave_bench_busy(void) { return autosave; }
static int64_t modern_party_selected(void) { return selected; }
typedef struct {
    int slot_num, unique_id;
} AnimID;
enum { AG_ANIMATE = 0,
    AG_ANIM_FIDGET = 2,
    AG_MOVE_TO_TILE = 3,
    ANIM_GOAL_MAX = 4 };
typedef struct {
    int field_8;
} AnimGoalNode;
static AnimGoalNode counted, uncounted = { .field_8 = 1 };
static AnimGoalNode* anim_goal_nodes[ANIM_GOAL_MAX] = {
    &uncounted, NULL, &counted, &counted
};
typedef struct {
    int type;
} AnimGoalData;
typedef struct {
    AnimID id;
    int64_t anim_obj;
    int current_goal;
    AnimGoalData goals[2];
    AnimGoalData* cur_stack_data;
} AnimRunInfo;
static AnimRunInfo anim_run_info[3];
static bool invalid_anim_slot;
static bool sub_423300(int64_t obj, AnimID* id)
{
    assert(obj == 1 && id == NULL);
    return walk_goal;
}
static int anim_find_next(int prev, int64_t obj)
{
    for (size_t slot = prev + 1; slot < SDL_arraysize(anim_run_info); ++slot) {
        if (anim_run_info[slot].anim_obj == obj) return (int)slot;
    }
    return -1;
}
static int anim_find_first(int64_t obj)
{
    return invalid_anim_slot ? (int)SDL_arraysize(anim_run_info) : anim_find_next(-1, obj);
}
static void mock_goal(int slot, int root, int current, int identity)
{
    AnimRunInfo* run = &anim_run_info[slot];
    *run = (AnimRunInfo) { .id = { slot, identity }, .anim_obj = 1, .current_goal = 1, .goals = { { root }, { current } } };
    run->cur_stack_data = &run->goals[1];
}
static bool mainmenu_ui_is_active(void) { return menu; }
static bool wmap_ui_is_created(void) { return world_map; }
static bool teleport_is_teleporting(void) { return teleport; }
static bool gamelib_in_reset(void) { return in_reset; }
static bool gamelib_in_load(void) { return in_load; }
static bool gamelib_in_save(void) { return in_save; }
static bool modern_follow_camera_active(void) { return follow_camera; }
static bool modern_combat_input_blocked(void) { return blocked; }
static bool modern_autosave_bench_fixture_requested(void) { return autosave_request; }
static bool bench_scenario_focus_lost(void) { return false; }
static bool bench_scenario_interrupted(void) { return input; }
static const char* modern_world_updates_error(void) { return bad_updates ? "test message (not logged)" : ""; }
static void location_origin_get(int64_t* x, int64_t* y)
{
    *x = origin_x;
    *y = origin_y;
}
static int hrp_iso_window_width_get(void) { return invalid_view ? 3440 : 1720; }
static int hrp_iso_window_height_get(void) { return 720; }
static float modern_ui_bench_zoom(void) { return 2.0f; }
static bool anim_preview_path(int64_t actor, int64_t dst, bool adjacent,
    AnimPath* p)
{
    assert(actor == 1 && !adjacent);
    memset(p, 0, sizeof(*p));
    p->max = path_steps;
    if (scan_tiles) {
        assert(preview_ordinal < 4 && dst == sample_tiles[preview_ordinal]);
        return preview_ordinal++ >= refusals;
    }
    assert(dst == LOCATION_MAKE(90228, 84144));
    return preview_ok;
}
static bool anim_goal_move_to_tile(int64_t actor, int64_t dst)
{
    assert(actor == 1 && dst && (!scan_tiles || preview_ordinal == 4));
    ordered = dst;
    ++walk_count;
    if (!save_ok) {
        if (order_effect == 1) ++elapsed_game_ms;
        if (order_effect == 2) walk_goal = 1;
        if (order_effect == 3) actor_tile = dst;
        if (order_effect == 4) actor_offset_x = 1;
        if (order_effect == 5) in_dialog = true;
        if (order_effect == 6) input = true;
        if (order_effect == 7) autosave_request = true;
        if (order_effect == 8) ++origin_x;
        if (order_effect == 9) invalid_view = true;
    }
    return save_ok;
}
static void tig_file_list_create(TigFileList* f, const char* pattern)
{
    assert(!strcmp(pattern, "Save\\Slot0096*"));
    f->count = existing;
}
static void tig_file_list_destroy(TigFileList* f) { assert(f); }
static bool gamelib_save(const char* slot, const char* label)
{
    assert(!strcmp(slot, "Slot0096") && !strcmp(label, "S5Fixture"));
    ++save_count;
    return save_ok;
}

/* PARSER */
/* BUILD */
/* ROUTE */
/* CONTROL */

static const char* token = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

static void state(int64_t tile, int64_t x, int64_t y, bool moving)
{
    actor_tile = tile;
    origin_x = x;
    origin_y = y;
    walk_goal = moving;
}

static const char* tick(FixtureBuild* b, uint64_t ns, bool* completed)
{
    FixtureState s;
    assert(fixture_state(&s));
    return fixture_build_step(b, &s, ns, token, completed);
}

static void readiness_cases(int64_t before, uint64_t sec)
{
    struct {
        bool* blocker;
        const char* reason;
    } cases[] = {
        { &in_dialog, "route_probe_dialog" },
        { &active_combat, "route_probe_combat" },
        { &turn_based, "route_probe_turn_based" },
        { &tutorial, "route_probe_tutorial" },
        { &autosave, "route_probe_autosave" },
        { &selected, "route_probe_companion" },
        { &menu, "route_probe_menu" },
        { &world_map, "route_probe_world_map" },
        { &teleport, "route_probe_teleport" },
        { &in_reset, "route_probe_reset" },
        { &in_load, "route_probe_load" },
        { &in_save, "route_probe_save" },
        { &follow_camera, "route_probe_follow_camera" },
        { &blocked, "route_probe_combat_input" },
        { &bad_updates, "route_probe_world_updates" },
        { &dead, "route_probe_actor_unavailable" },
        { &autosave_request, "route_probe_autosave_requested" },
    };
    state(before, 242860, -3487680, false);
    RouteProbe probe = { .expected_map = 16 };
    FixtureState snapshot;
    bool complete = false;
    const int orders = walk_count, saves = save_count;
    for (size_t i = 0; i < SDL_arraysize(cases); ++i) {
        *cases[i].blocker = true;
        assert(fixture_state(&snapshot));
        const char* reason = route_probe_step(&probe, &snapshot, &route_hd, sec, 120 * sec, &complete);
        assert(reason && !strcmp(reason, cases[i].reason) && !route_probe_valid_stop(reason));
        assert(!complete && !probe.phase && walk_count == orders && save_count == saves);
        *cases[i].blocker = false;
    }

    scenario_condition = 1;
    active_combat = true;
    in_dialog = true;
    assert(fixture_state(&snapshot));
    assert(!strcmp(route_probe_state_reason(&probe, &snapshot), "route_probe_dialog"));
    in_dialog = false;
    assert(fixture_state(&snapshot));
    assert(!strcmp(route_probe_state_reason(&probe, &snapshot), "route_probe_interface_mode"));
    scenario_condition = 0;
    active_combat = false;

    probe.expected_map = 15;
    assert(fixture_state(&snapshot));
    assert(!strcmp(route_probe_state_reason(&probe, &snapshot), "route_probe_wrong_map"));
    route_probe_dialog_record("ARC_ROUTE_PROBE", 17, LOCATION_MAKE(61, 62), LOCATION_MAKE(71, 72), 1234);
}

static void control_cases(int64_t before, uint64_t sec)
{
    ScenarioPlan plan = { .count = 9 };
    uint64_t hold = 0;
    const char* good = "load\nstill 30\nstill 30\nend\n";
    assert(scenario_route_control_parse((const unsigned char*)good, strlen(good), &plan, &hold));
    assert(plan.count == 4 && hold == 60 * sec);
    const char* wrong[] = {
        ROUTE_PROBE_SCENARIO,
        FIXTURE_SCENARIO_TEXT,
        "load\nstill 3\nalign 244272 -3487068\nend\n",
        "load\nstill 3\npan 1 1\nend\n",
        "load\nstill 30\nstill 31\nend\n",
        "load\nstill 1\nstill 1\nstill 1\nend\n",
        "load\nstill 0\nend\n",
        "load\nend\n",
    };
    for (size_t i = 0; i < SDL_arraysize(wrong); ++i) {
        assert(!scenario_route_control_parse((const unsigned char*)wrong[i], strlen(wrong[i]), &plan, &hold));
        assert(plan.count == 4 && hold == 60 * sec);
    }
    const int orders = walk_count, saves = save_count;
    const int previews = preview_ordinal;
    RouteControl control = { .hold_ns = hold };
    FixtureState s;
    bool complete = false;
    state(before + 1, 242860, -3487680, false);
    assert(fixture_state(&s));
    assert(!strcmp(route_control_step(&control, &s, sec, 120 * sec, &complete), "route_control_wrong_seed"));
    state(before, 242860, -3487680, false);
    assert(fixture_state(&s));
    assert(!route_control_step(&control, &s, sec, 120 * sec, &complete) && !complete);
    assert(!route_control_step(&control, &s, 61 * sec - 1, 120 * sec, &complete) && !complete);
    assert(!strcmp(route_control_step(&control, &s, 120 * sec, 120 * sec, &complete), "time_limit"));

    s.tile++;
    assert(!strcmp(route_control_step(&control, &s, 61 * sec, 120 * sec, &complete), "route_control_tile_changed") && !complete);
    s.tile--;
    s.offset_x++;
    assert(!strcmp(route_control_step(&control, &s, 61 * sec, 120 * sec, &complete), "route_control_tile_changed") && !complete);
    s.offset_x--;
    s.origin_x++;
    assert(!strcmp(route_control_step(&control, &s, 61 * sec, 120 * sec, &complete), "route_control_origin_changed") && !complete);
    s.origin_x--;
    s.actor++;
    assert(!strcmp(route_control_step(&control, &s, 61 * sec, 120 * sec, &complete), "route_control_world_changed") && !complete);
    s.actor--;
    assert(!route_control_step(&control, &s, 61 * sec, 120 * sec, &complete) && complete);
    route_control_teardown(&control, complete, "end");
    assert(walk_count == orders && save_count == saves && preview_ordinal == previews);
}

static void control_goal_cases(int64_t before, uint64_t sec)
{
    const int orders = walk_count, saves = save_count;
    const int previews = preview_ordinal;
    for (int which = 0; which < 9; ++which) {
        memset(anim_run_info, 0, sizeof(anim_run_info));
        invalid_anim_slot = false;
        RouteControl control = { .hold_ns = 30 * sec };
        FixtureState s;
        bool complete = false;
        state(before, 242860, -3487680, false);
        assert(fixture_state_read(&s, false));
        // Even a fidget at load is not an allowed seed.
        mock_goal(0, AG_ANIM_FIDGET, AG_ANIM_FIDGET, 1);
        assert(!strcmp(route_control_step(&control, &s, sec, 120 * sec, &complete), "route_control_wrong_seed"));
        memset(anim_run_info, 0, sizeof(anim_run_info));
        assert(!route_control_step(&control, &s, sec, 120 * sec, &complete));
        mock_goal(0, AG_ANIMATE, AG_ANIMATE, 100); // Uncounted, like sub_423300.
        mock_goal(1, AG_ANIM_FIDGET, AG_ANIM_FIDGET, 101);
        const char* expected = "route_control_active_goal";
        switch (which) {
        case 0: // Fidget only.
        case 8: // A new run identity reuses one still-occupied slot.
            expected = NULL;
            break;
        case 1: // Fidget plus move; first counted slot cannot hide the second.
            mock_goal(0, AG_ANIM_FIDGET, AG_ANIM_FIDGET, 100);
            mock_goal(2, AG_MOVE_TO_TILE, AG_MOVE_TO_TILE, 102);
            break;
        case 2: // Move only.
            mock_goal(1, AG_MOVE_TO_TILE, AG_MOVE_TO_TILE, 101);
            break;
        case 3: // Uncounted first root, then fidget root/current step mismatch.
            mock_goal(1, AG_ANIM_FIDGET, AG_MOVE_TO_TILE, 101);
            break;
        case 4: // Two fidgets in different simultaneously active slots.
            mock_goal(2, AG_ANIM_FIDGET, AG_ANIM_FIDGET, 102);
            expected = NULL;
            break;
        case 5: // Stack data unreadable for the alleged fidget.
            anim_run_info[1].cur_stack_data = NULL;
            break;
        case 6: // Index out of range and no dereference.
            invalid_anim_slot = true;
            break;
        case 7: // Offset drift has priority over the allowed fidget.
            s.offset_x = 1;
            expected = "route_control_tile_changed";
            break;
        }
        const char* reason = route_control_step(&control, &s, 5 * sec, 120 * sec, &complete);
        if (!expected) {
            assert(!reason && !complete);
            const uint64_t expected_onsets = which == 4 ? 2 : 1;
            assert(control.fidget_onsets == expected_onsets && control.first_fidget_ns == 4 * sec);
            assert(!route_control_step(&control, &s, 6 * sec, 120 * sec, &complete));
            assert(control.fidget_onsets == expected_onsets); // Same slots and identities.
            if (which == 8) {
                anim_run_info[1].id.unique_id = 103;
                assert(!route_control_step(&control, &s, 7 * sec, 120 * sec, &complete));
                assert(control.fidget_onsets == 2);
            }
            assert(!route_control_step(&control, &s, 31 * sec, 120 * sec, &complete) && complete);
        } else {
            assert(reason && !strcmp(reason, expected) && !complete);
            assert(control.fidget_onsets == 0);
        }
        route_control_teardown(&control, complete, reason ? reason : "end");
    }
    memset(anim_run_info, 0, sizeof(anim_run_info));
    assert(walk_count == orders && save_count == saves && preview_ordinal == previews);
}

int main(void)
{
    assert(!route_probe_occupied(route_probe_tiles[0]));
    occupied_fixture = true;
    occupancy_type = OBJ_TM_SCENERY;
    assert(route_probe_occupied(route_probe_tiles[0]));
    occupancy_flags = OF_NO_BLOCK;
    assert(!route_probe_occupied(route_probe_tiles[0]));
    occupancy_flags = 0;
    occupancy_type = OBJ_TM_CRITTER;
    assert(!route_probe_occupied(route_probe_tiles[0]));
    occupied_fixture = false;

    ScenarioPlan plan = { .count = 9 };
    const char* good = FIXTURE_SCENARIO_TEXT;
    assert(!scenario_parse((const unsigned char*)good, strlen(good), &plan) && plan.count == 9);
    assert(
        scenario_fixture_parse((const unsigned char*)good, strlen(good), &plan));
    assert(plan.count == 6 && plan.steps[2].op == SC_WALK && plan.steps[4].op == SC_SAVE);
    const char* wrong[] = {
        "load\nstill 3\nalign 244272 -3487068\nend\n",
        "load\nstill 3\nwalk 90228 84143\nstill 3\nsave\nend\n",
        "load\nstill 3\nwalk 90228 84144\nstill 3\nsave\nsave\nend\n",
        "load\nstill 3\nwalk 90228 84144\nstill 3\npan -100 0\nend\n",
    };
    for (size_t i = 0; i < sizeof(wrong) / sizeof(wrong[0]); ++i)
        assert(!scenario_fixture_parse((const unsigned char*)wrong[i],
            strlen(wrong[i]), &plan));
    assert(fixture_parse_token(token) && !fixture_parse_token("1") && !fixture_parse_token(NULL));
    assert(fixture_valid_stop("fixture_path_not_found") && !fixture_valid_stop("fixture_save_gate_refused"));
    assert(mkdir(FIXTURE_GATE_DIR, 0700) == 0);
    assert(fixture_save_gate(token) == 0);
    assert(symlink("out", FIXTURE_GATE_DIR "/ready") == 0);
    assert(fixture_save_gate(token) == -1 && unlink(FIXTURE_GATE_DIR "/ready") == 0);
    const uint64_t sec = UINT64_C(1000000000);
    const int64_t before = LOCATION_MAKE(90226, 84176),
                  target = LOCATION_MAKE(90228, 84144);
    readiness_cases(before, sec);
    control_cases(before, sec);
    control_goal_cases(before, sec);
    FixtureBuild b = { .expected_map = 15 };
    bool completed = false;
    state(before, 242860, -3487680, false);
    assert(!strcmp(tick(&b, sec, &completed), "fixture_wrong_map") && !walk_count && !save_count);
    b.expected_map = 16;
    assert(!tick(&b, sec, &completed));
    assert(!tick(&b, sec * 3, &completed) && walk_count == 0);
    preview_ok = 0;
    assert(!strcmp(tick(&b, sec * 4, &completed), "fixture_path_not_found") && walk_count == 0);
    preview_ok = 1;
    save_ok = 0;
    assert(!strcmp(tick(&b, sec * 4, &completed), "fixture_order_refused") && walk_count == 1);
    save_ok = 1;
    assert(!tick(&b, sec * 4, &completed) && walk_count == 2);
    state(before, 242860, -3487680, true);
    assert(!tick(&b, sec * 5, &completed));
    assert(!strcmp(tick(&b, sec * 64, &completed), "fixture_arrival_timeout"));
    state(before, 242860, -3487680, false);
    assert(!strcmp(tick(&b, sec * 6, &completed), "fixture_wrong_arrival"));
    assert(!save_count);
    state(target, 244220, -3487080, false);
    assert(!tick(&b, sec * 6, &completed));
    in_dialog = true;
    assert(!strcmp(tick(&b, sec * 8, &completed), "fixture_unsafe_game_state"));
    in_dialog = false;
    active_combat = true;
    assert(!strcmp(tick(&b, sec * 8, &completed), "fixture_unsafe_game_state"));
    active_combat = false;
    autosave = true;
    assert(!strcmp(tick(&b, sec * 8, &completed), "fixture_unsafe_game_state"));
    autosave = false;
    selected = true;
    assert(!strcmp(tick(&b, sec * 8, &completed), "fixture_unsafe_game_state"));
    selected = false;
    scenario_condition = 1;
    assert(!strcmp(tick(&b, sec * 8, &completed), "fixture_unsafe_game_state"));
    scenario_condition = 0;
    assert(!tick(&b, sec * 9, &completed) && !save_count);
    assert(!tick(&b, sec * 10, &completed) && !save_count);
    assert(!strcmp(tick(&b, sec * 39, &completed), "fixture_save_gate_timeout"));
    FILE* f = fopen(FIXTURE_GATE_DIR "/ready", "wb");
    assert(f && fwrite(token, 1, 64, f) == 64 && fclose(f) == 0);
    existing = 1;
    assert(!strcmp(tick(&b, sec * 11, &completed), "fixture_save_gate_refused") && !save_count);
    existing = 0;
    FixtureState at_permit;
    assert(fixture_state(&at_permit) && at_permit.ready);
    dead = true;
    assert(!strcmp(fixture_build_step(&b, &at_permit, sec * 11, token, &completed), "fixture_unsafe_game_state"));
    dead = false;
    blocked = true;
    assert(!strcmp(fixture_build_step(&b, &at_permit, sec * 11, token, &completed), "fixture_unsafe_game_state"));
    blocked = false;
    input = true;
    assert(!strcmp(fixture_build_step(&b, &at_permit, sec * 11, token, &completed), "fixture_interrupted_at_save"));
    input = false;
    autosave_request = true;
    assert(!strcmp(fixture_build_step(&b, &at_permit, sec * 11, token, &completed), "fixture_autosave_requested"));
    autosave_request = false;
    assert(!b.save_invoked && !save_count);
    FixtureBuild invalid = b;
    save_ok = 0;
    assert(!strcmp(tick(&invalid, sec * 11, &completed),
        "fixture_native_save_failed"));
    assert(invalid.save_invoked && !invalid.saved && save_count == 1);
    save_ok = 1;
    assert(!tick(&b, sec * 11, &completed) && b.save_invoked && b.saved && save_count == 2);
    assert(!tick(&b, sec * 12, &completed) && completed);
    assert(scenario_route_probe_parse((const unsigned char*)ROUTE_PROBE_SCENARIO,
               strlen(ROUTE_PROBE_SCENARIO), &plan)
        && plan.steps[2].op == SC_PROBE && plan.count == 4);
    assert(!scenario_route_probe_parse((const unsigned char*)good, strlen(good), &plan));
    assert(!scenario_fixture_parse((const unsigned char*)ROUTE_PROBE_SCENARIO, strlen(ROUTE_PROBE_SCENARIO), &plan));
    assert(!scenario_parse((const unsigned char*)ROUTE_PROBE_SCENARIO, strlen(ROUTE_PROBE_SCENARIO), &plan));
    scan_tiles = true;
    assert(route_probe_valid_stop("route_probe_no_preview") && !route_probe_valid_stop("route_probe_dialog"));
    const int previous_saves = save_count;
    for (refusals = 0; refusals <= 4; ++refusals) {
        RouteProbe probe = { .expected_map = 16 };
        FixtureState st;
        unsigned orders = walk_count;
        completed = false;
        preview_ordinal = 0;
        state(before, 242860, -3487680, false);
        assert(fixture_state(&st));
        assert(!route_probe_step(&probe, &st, &route_hd, sec, 120 * sec,
            &completed));
        assert(!route_probe_step(&probe, &st, &route_hd, 3 * sec, 120 * sec,
            &completed));
        assert(preview_ordinal == 0 && walk_count == (int)orders);
        probe_clock = 4 * sec;
        const char* r = route_probe_step(&probe, &st, &route_hd, probe_clock,
            120 * sec, &completed);
        assert(preview_ordinal == 4);
        if (refusals == 4) {
            assert(r && !strcmp(r, "route_probe_no_preview") && walk_count == (int)orders);
            continue;
        }
        assert(r == NULL && !completed && ordered == sample_tiles[refusals] && walk_count == (int)orders + 1);
        st.goal = true;
        st.tile = LOCATION_MAKE(90228, 84168);
        for (unsigned step = 0; step < 70; ++step) {
            st.tile = LOCATION_MAKE((int64_t)90226, (int64_t)(84176 + step));
            assert(!route_probe_step(&probe, &st, &route_hd, 5 * sec + step,
                       120 * sec, &completed)
                && !completed);
            assert(!route_probe_step(&probe, &st, &route_hd, 5 * sec + step,
                       120 * sec, &completed)
                && !completed);
        }
        assert(probe.progress_count == 64);
        assert(!route_probe_step(&probe, &st, &route_hd, 6 * sec, 120 * sec,
                   &completed)
            && !completed);
        assert(!strcmp(route_probe_step(&probe, &st, &route_hd, 64 * sec,
                           120 * sec, &completed),
            "route_probe_arrival_timeout"));
        st.goal = false;
        assert(!strcmp(route_probe_step(&probe, &st, &route_hd, 6 * sec,
                           120 * sec, &completed),
            "route_probe_wrong_arrival"));
        st.tile = ordered;
        st.offset_x = 1;
        assert(!strcmp(route_probe_step(&probe, &st, &route_hd, 6 * sec,
                           120 * sec, &completed),
            "route_probe_wrong_arrival"));
        st.offset_x = 0;
        autosave_request = true;
        assert(!strcmp(route_probe_step(&probe, &st, &route_hd, 6 * sec,
                           120 * sec, &completed),
            "route_probe_autosave_requested"));
        autosave_request = false;
        assert(!route_probe_step(&probe, &st, &route_hd, 6 * sec, 120 * sec,
                   &completed)
            && completed);
        assert(walk_count == (int)orders + 1);
    }
    assert(save_count == previous_saves);

    // A native false can leave live state different from the pre-order
    // snapshot. Only effect 1 remains a safe, actual native refusal.
    save_ok = 0;
    refusals = 0;
    for (order_effect = 1; order_effect <= 9; ++order_effect) {
        const int prior_orders = walk_count;
        FixtureState before_order;
        RouteProbe rejected = { .expected_map = 16 };
        completed = false;
        preview_ordinal = 0;
        state(before, 242860, -3487680, false);
        assert(fixture_state(&before_order));
        assert(!route_probe_step(&rejected, &before_order, &route_hd, sec,
            120 * sec, &completed));
        probe_clock = 4 * sec;
        const char* stopped = route_probe_step(&rejected, &before_order, &route_hd, probe_clock,
            120 * sec, &completed);
        assert(walk_count == prior_orders + 1 && !completed);
        if (order_effect == 1)
            assert(!strcmp(stopped, "route_probe_order_refused"));
        else
            assert(stopped && !route_probe_valid_stop(stopped));
        state(before, 242860, -3487680, false);
        actor_offset_x = 0;
        in_dialog = input = autosave_request = invalid_view = false;
    }
    scan_tiles = false;
    for (order_effect = 1; order_effect <= 9; ++order_effect) {
        const int prior_orders = walk_count;
        FixtureBuild rejected = { .expected_map = 16 };
        completed = false;
        state(before, 242860, -3487680, false);
        assert(!tick(&rejected, sec, &completed));
        const char* stopped = tick(&rejected, 4 * sec, &completed);
        assert(stopped && walk_count == prior_orders + 1 && !completed && save_count == previous_saves);
        if (order_effect == 1) {
            assert(!strcmp(stopped, "fixture_order_refused"));
            assert(rejected.last.time.milliseconds == elapsed_game_ms);
        } else {
            assert(!fixture_valid_stop(stopped));
        }
        actor_offset_x = 0;
        in_dialog = input = autosave_request = invalid_view = false;
    }
    puts("{\"fixture_parser\":\"pass\",\"guarded_path_and_save\":\"pass\","
         "\"bounded_gate\":\"pass\",\"game_launched\":false}");
}
