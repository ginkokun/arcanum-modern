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
static int64_t actor_tile, origin_x, origin_y;
static int occupied, path_steps = 32;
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
    assert(obj == 1 && (field == OBJ_F_OFFSET_X || field == OBJ_F_OFFSET_Y));
    return 0;
}
static int map_current_map(void) { return 16; }
static int intgame_mode_get(void) { return scenario_condition; }
static int script_story_state_get(void) { return 4; }
static DateTime sub_45A7C0(void) { return (DateTime) { 341, 1245 }; }
static int modern_followers_get(int64_t* f, int n)
{
    assert(f && n == 128);
    return 1;
}
static bool critter_is_dead(int64_t obj)
{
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
static bool combat_turn_based_is_active(void) { return false; }
static bool dialog_ui_is_local_pc_in_dialog(void) { return in_dialog; }
static bool modern_tutorial_active(void) { return false; }
static bool modern_autosave_bench_busy(void) { return autosave; }
static int64_t modern_party_selected(void) { return selected; }
static bool sub_423300(int64_t obj, void* id)
{
    assert(obj == 1 && id == NULL);
    return walk_goal;
}
static bool mainmenu_ui_is_active(void) { return false; }
static bool wmap_ui_is_created(void) { return false; }
static bool teleport_is_teleporting(void) { return false; }
static bool gamelib_in_reset(void) { return false; }
static bool gamelib_in_load(void) { return false; }
static bool gamelib_in_save(void) { return false; }
static bool modern_follow_camera_active(void) { return false; }
static bool modern_combat_input_blocked(void) { return blocked; }
static bool modern_autosave_bench_fixture_requested(void) { return autosave_request; }
static bool bench_scenario_focus_lost(void) { return false; }
static bool bench_scenario_interrupted(void) { return input; }
static const char* modern_world_updates_error(void) { return ""; }
static void location_origin_get(int64_t* x, int64_t* y)
{
    *x = origin_x;
    *y = origin_y;
}
static int hrp_iso_window_width_get(void) { return 1720; }
static int hrp_iso_window_height_get(void) { return 720; }
static float modern_ui_bench_zoom(void) { return 2.0f; }
static bool anim_preview_path(int64_t actor, int64_t dst, bool adjacent,
    AnimPath* p)
{
    assert(actor == 1 && dst == LOCATION_MAKE(90228, 84144) && !adjacent);
    memset(p, 0, sizeof(*p));
    p->max = path_steps;
    p->rotations[0] = p->rotations[1] = 1;
    return preview_ok;
}
static bool location_in_dir(int64_t loc, int dir, int64_t* dest)
{
    assert(dir == 0 || dir == 1);
    *dest = occupied ? loc
                     : LOCATION_MAKE(LOCATION_GET_X(loc) + dir,
                         LOCATION_GET_Y(loc) - 1);
    return true;
}
static bool anim_goal_move_to_tile(int64_t actor, int64_t dst)
{
    assert(actor == 1 && dst == LOCATION_MAKE(90228, 84144));
    ++walk_count;
    return true;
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

int main(void)
{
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
    assert(fixture_valid_stop("fixture_path_refused") && !fixture_valid_stop("fixture_save_gate_refused"));
    assert(mkdir(FIXTURE_GATE_DIR, 0700) == 0);
    assert(fixture_save_gate(token) == 0);
    assert(symlink("out", FIXTURE_GATE_DIR "/ready") == 0);
    assert(fixture_save_gate(token) == -1 && unlink(FIXTURE_GATE_DIR "/ready") == 0);
    const uint64_t sec = UINT64_C(1000000000);
    const int64_t before = LOCATION_MAKE(90226, 84176),
                  target = LOCATION_MAKE(90228, 84144);
    FixtureBuild b = { .expected_map = 15 };
    bool completed = false;
    state(before, 242860, -3487680, false);
    assert(!strcmp(tick(&b, sec, &completed), "fixture_wrong_map") && !walk_count && !save_count);
    b.expected_map = 16;
    assert(!tick(&b, sec, &completed));
    assert(!tick(&b, sec * 3, &completed) && walk_count == 0);
    preview_ok = 0;
    assert(!strcmp(tick(&b, sec * 4, &completed), "fixture_path_refused"));
    preview_ok = 1;
    occupied = 1;
    assert(!strcmp(tick(&b, sec * 4, &completed), "fixture_path_refused"));
    occupied = 0;
    path_steps = 65;
    assert(!strcmp(tick(&b, sec * 4, &completed), "fixture_path_refused"));
    assert(!save_count && !walk_count);
    path_steps = 32;
    assert(!tick(&b, sec * 4, &completed) && walk_count == 1);
    state(before, 242860, -3487680, true);
    assert(!tick(&b, sec * 5, &completed));
    assert(!strcmp(tick(&b, sec * 34, &completed), "fixture_arrival_timeout"));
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
    puts("{\"fixture_parser\":\"pass\",\"guarded_path_and_save\":\"pass\","
         "\"bounded_gate\":\"pass\",\"game_launched\":false}");
}
