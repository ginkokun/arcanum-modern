#!/usr/bin/env python3
"""Measure manual scrolling through the real input handlers, scroll.c and settings.c."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source/src"

main = (SOURCE / "main.c").read_text()
start = main.index("// 0x401F50\nvoid handle_mouse_scroll")
handlers = main[start:main.index("void build_cmd_line", start)]
location = (ROOT / "source/src/game/location.c").read_text()
bounds = ""
for name in ("bool location_at(", "bool location_origin_can_scroll(",
             "void location_origin_scroll(", "void location_origin_reframe("):
    start = location.index(name + "int64_t")
    bounds += location[start:location.index("\n}\n", start) + 3]

menu_source = (ROOT / "source/src/ui/modern_ui.c").read_text()
edge_action_start = menu_source.index("    case EDGE_SCROLL_LESS_ACTION:")
edge_actions = menu_source[edge_action_start:menu_source.index("    case 429:", edge_action_start)]
edge_action_enum = menu_source[menu_source.index("    EDGE_SCROLL_LESS_ACTION = "):
                               menu_source.index("};", menu_source.index("    EDGE_SCROLL_LESS_ACTION = "))]
menu_guard_start = menu_source.index("    if (!native_menu() || pending_action < 400")
menu_guard = menu_source[menu_guard_start:menu_source.index("\n", menu_guard_start) + 1]
pad_source = (ROOT / "source/src/ui/modern_gamepad_ui.inc").read_text()
pair_start = pad_source.index("static int pad_value_pair(int action)\n{")
pair_function = pad_source[pair_start:pad_source.index("\n}\n", pair_start) + 2]


STUB = r'''
#pragma once
#include <assert.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
typedef uint64_t Uint64;
#define SDL_NS_PER_SECOND 1000000000LL
#define SDL_NS_PER_MS 1000000
#define SDL_min(a, b) (((a) < (b)) ? (a) : (b))
#define SDL_max(a, b) (((a) > (b)) ? (a) : (b))
Uint64 SDL_GetTicksNS(void);
#define BENCH_BEGIN(a, b)
#define BENCH_END(a)
#define BENCH_DO(a, b) b
#define TIG_OK 0
#define MALLOC malloc
#define FREE free
#define STRDUP strdup
#define LOCATION_MAKE(x, y) ((x) | ((y) << 32))
#define SDL_strcasecmp strcasecmp
#define SDL_isspace(c) isspace((unsigned char)(c))
#define SDL_itoa(v, s, r) snprintf(s, sizeof(s), "%d", v)
#define SDL_clamp(x, a, b) (((x) < (a)) ? (a) : (((x) > (b)) ? (b) : (x)))
#define OBJ_HANDLE_NULL 0
#define OID_TYPE_NULL 0
enum { OBJ_F_LOCATION = 1, STAT_PERCEPTION = 2, OBJ_F_OFFSET_X = 3, OBJ_F_OFFSET_Y = 4 };
enum { VIEW_TYPE_ISOMETRIC, VIEW_TYPE_TOP_DOWN };
typedef struct { int type; } ObjectID;
typedef int TigFindFileData;
typedef unsigned tig_art_id_t;
typedef int tig_window_handle_t;
typedef struct { int x, y, width, height; } TigRect;
typedef struct { TigRect rect; } TigWindowData;
typedef struct { int width, height; } TigArtFrameData;
typedef struct { int x, y; } TigMouseState;
typedef struct { int type, zoom; } ViewOptions;
typedef struct {
    bool editor;
    tig_window_handle_t iso_window_handle;
    void (*invalidate_rect_func)(TigRect*);
    void (*draw_func)(void);
} GameInitInfo;
typedef struct { tig_window_handle_t window_handle; TigRect window_rect, content_rect; } GameResizeInfo;
bool tig_find_first_file(const char* path, TigFindFileData* data);
void tig_find_close(TigFindFileData* data);
void objid_id_to_str(char* str, ObjectID id);
void objid_id_from_str(ObjectID* id, const char* str);
extern unsigned gamelib_ping_time;
int tig_window_data(int window, TigWindowData* data);
unsigned tig_timer_between(unsigned a, unsigned b);
void tig_art_interface_id_create(int n, int a, int b, int c, tig_art_id_t* id);
int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data);
int tig_mouse_cursor_set_art_id(tig_art_id_t id);
tig_art_id_t tig_mouse_cursor_get_art_id(void);
void tig_mouse_cursor_set_offset(int x, int y);
tig_art_id_t name_normalize_aid(tig_art_id_t id);
void tig_window_scroll(int window, int dx, int dy);
void ui_refresh_cursor(void);
void tc_scroll(int dx, int dy);
void gsound_listener_set(int64_t loc);
int64_t modern_party_selected(void);
int64_t player_get_local_pc_obj(void);
int64_t obj_field_int64_get(int64_t obj, int field);
int obj_field_int32_get(int64_t obj, int field);
int stat_level_get(int64_t obj, int stat);
void location_xy(int64_t loc, int64_t* x, int64_t* y);
bool location_at(int64_t x, int64_t y, int64_t* loc);
int location_rot(int64_t from, int64_t to);
void location_origin_get(int64_t* x, int64_t* y);
void location_origin_scroll(int64_t dx, int64_t dy);
void location_origin_reframe(int64_t dx, int64_t dy);
void location_origin_significant_change_callback_set(void (*func)(int64_t));
'''

CODE = r'''
#include "game/gamelib.h"
#include "game/scroll.h"

Settings settings;
unsigned gamelib_ping_time;
static uint64_t clock_ns; /* The engine reads milliseconds once per pass; both show the same time. */
Uint64 SDL_GetTicksNS(void) { return clock_ns; }
static int64_t location_origin_x, location_origin_y;
static int64_t location_screen_center_x, location_screen_center_y, qword_5FC2D8;
static bool location_editor;
static ViewOptions location_view_options;
static TigRect location_iso_content_rect;
static int64_t location_limit_x, location_limit_y, start_x, start_y;
static int tiles = 1000000; /* Map side. The map is a diamond with its apex at the origin. */
static int width = 1720, height = 720, perception = 8;
static bool active = true, follow, combat, parked, keys[8];
static TigMouseState mouse;
static int moves, world_map_calls;
/* World pixels from the start: 1 is the hero, 2 a companion. The engine keeps a tile and an offset inside it. */
static int64_t actor_x[3], actor_y[3], selected;
static int64_t tile_of(int64_t v, int size) { return (v >= 0 ? v + size / 2 : v - size / 2) / size * size; }

''' + bounds + r'''
void location_origin_get(int64_t* x, int64_t* y) { *x = location_origin_x; *y = location_origin_y; }
void location_origin_significant_change_callback_set(void (*func)(int64_t)) { (void)func; }
/* scroll.c adds 40, 20 to reach the tile center. */
void location_xy(int64_t loc, int64_t* x, int64_t* y)
{
    int who = loc == 8 ? 2 : 1;
    *x = width / 2 + location_origin_x - start_x - 40 + tile_of(actor_x[who], 80);
    *y = height / 2 + location_origin_y - start_y - 20 + tile_of(actor_y[who], 40);
}
/* Direction from the view to the hero, in ScrollDirection order. */
int location_rot(int64_t from, int64_t to)
{
    (void)from;
    int who = to == 8 ? 2 : 1;
    int64_t dx = location_origin_x - start_x + tile_of(actor_x[who], 80), dy = location_origin_y - start_y + tile_of(actor_y[who], 40);
    static const int table[3][3] = { { 7, 0, 1 }, { 6, -9, 2 }, { 5, 4, 3 } };
    return table[(dy > 0) - (dy < 0) + 1][(dx > 0) - (dx < 0) + 1];
}
bool tig_find_first_file(const char* path, TigFindFileData* data)
{
    (void)data;
    FILE* f = fopen(path, "r");
    if (f) fclose(f);
    return f != NULL;
}
void tig_find_close(TigFindFileData* data) { (void)data; }
void objid_id_to_str(char* str, ObjectID id) { (void)str; (void)id; abort(); }
void objid_id_from_str(ObjectID* id, const char* str) { (void)id; (void)str; abort(); }
int tig_window_data(int window, TigWindowData* data)
{
    (void)window;
    data->rect = (TigRect) { 0, 0, width, height };
    return TIG_OK;
}
unsigned tig_timer_between(unsigned a, unsigned b) { return b - a; }
void tig_art_interface_id_create(int n, int a, int b, int c, tig_art_id_t* id) { (void)a; (void)b; (void)c; *id = (unsigned)n; }
int tig_art_frame_data(tig_art_id_t id, TigArtFrameData* data) { (void)id; *data = (TigArtFrameData) { 8, 8 }; return TIG_OK; }
static tig_art_id_t cursor;
int tig_mouse_cursor_set_art_id(tig_art_id_t id) { cursor = id; return TIG_OK; }
tig_art_id_t tig_mouse_cursor_get_art_id(void) { return cursor; }
void tig_mouse_cursor_set_offset(int x, int y) { (void)x; (void)y; }
tig_art_id_t name_normalize_aid(tig_art_id_t id) { return id; }
void tig_window_scroll(int window, int dx, int dy) { (void)window; (void)dx; (void)dy; ++moves; }
void ui_refresh_cursor(void) { cursor = 0; }
void tc_scroll(int dx, int dy) { (void)dx; (void)dy; }
void gsound_listener_set(int64_t loc) { (void)loc; }
int64_t modern_party_selected(void) { return selected; }
int64_t player_get_local_pc_obj(void) { return 1; }
int64_t obj_field_int64_get(int64_t obj, int field) { (void)field; return obj == 2 ? 8 : 7; }
int obj_field_int32_get(int64_t obj, int field)
{
    return field == OBJ_F_OFFSET_X ? (int)(actor_x[obj] - tile_of(actor_x[obj], 80)) : (int)(actor_y[obj] - tile_of(actor_y[obj], 40));
}
int stat_level_get(int64_t obj, int stat) { (void)obj; assert(stat == STAT_PERCEPTION); return perception; }
static void invalidate(TigRect* rect) { (void)rect; }
static void draw(void) { }

/* Input side of main.c. */
enum { SDL_SCANCODE_UP, SDL_SCANCODE_LEFT, SDL_SCANCODE_DOWN, SDL_SCANCODE_RIGHT,
    SDL_SCANCODE_W, SDL_SCANCODE_A, SDL_SCANCODE_S, SDL_SCANCODE_D };
static bool modern_combat_input_blocked(void) { return combat; }
static bool modern_follow_camera_active(void) { return follow; }
static bool modern_view_slide_active(void) { return false; }
static bool modern_view_slide_blocks_edge(bool at_edge) { (void)at_edge; return false; }
static bool tig_get_active(void) { return active; }
static bool modern_gamepad_pointer_parked(void) { return parked; }
static void tig_mouse_get_state(TigMouseState* state) { *state = mouse; }
static int hrp_iso_window_width_get(void) { return width; }
static int hrp_iso_window_height_get(void) { return height; }
static bool tig_kb_is_key_pressed(int key) { return keys[key]; }
static bool modern_camera_key(int key) { return keys[key]; }
''' + handlers + r'''
static void percent(const char* value)
{
    settings_exit(&settings);
    settings_init(&settings, "arcanum.cfg");
    if (value) settings_set_str_value(&settings, "modern edge scroll speed", value);
}
static void tick(uint64_t ns)
{
    clock_ns += ns;
    gamelib_ping_time = (unsigned)(clock_ns / 1000000);
}
static void reset(void)
{
    tick(UINT64_C(10000000000)); /* Leave the previous rate slot. */
    location_screen_center_x = width / 2;
    location_screen_center_y = height / 2;
    location_limit_x = location_limit_y = tiles;
    qword_5FC2D8 = INT64_C(20) * tiles;
    /* Just above the middle of the map, where the engine checks its edges. */
    start_x = location_origin_x = width / 2;
    start_y = location_origin_y = height / 2 - qword_5FC2D8 + 100;
    location_iso_content_rect = (TigRect) { 0, 0, width, height };
    GameResizeInfo resize = { .window_handle = 1, .content_rect = location_iso_content_rect };
    scroll_resize(&resize);
    memset(keys, 0, sizeof(keys));
    mouse = (TigMouseState) { width / 2, height / 2 };
    moves = world_map_calls = 0;
    memset(actor_x, 0, sizeof(actor_x));
    memset(actor_y, 0, sizeof(actor_y));
    selected = 0;
}
static void edge(int direction)
{
    static const int sx[] = { 0, 1, 1, 1, 0, -1, -1, -1 }, sy[] = { -1, -1, 0, 1, 1, 1, 0, -1 };
    mouse.x = sx[direction] < 0 ? 0 : sx[direction] > 0 ? width - 1 : width / 2;
    mouse.y = sy[direction] < 0 ? 0 : sy[direction] > 0 ? height - 1 : height / 2;
}
/* The input half of one main_loop turn. Keys are polled once per message. */
static int messages = 1;
static void pass(void)
{
    for (int i = 0; i < messages; ++i) handle_keyboard_scroll();
    handle_mouse_scroll();
}
/* One main_loop turn per frame: clock, keyboard, then mouse. */
static void run(int fps, int frames)
{
    clock_ns = (uint64_t)gamelib_ping_time * 1000000; /* Whole milliseconds, as the limiter expects. */
    uint64_t began = clock_ns;
    for (int i = 0; i < frames; ++i) {
        clock_ns = began + (uint64_t)i * 1000000000 / fps;
        gamelib_ping_time = (unsigned)(clock_ns / 1000000);
        pass();
    }
}
static int64_t moved_x(void) { return llabs(location_origin_x - start_x); }
static int64_t moved_y(void) { return llabs(location_origin_y - start_y); }

static void hold(int direction, bool by_key)
{
    static const int key[8][2] = { { 0, 0 }, { 0, 3 }, { 3, 3 }, { 2, 3 }, { 2, 2 }, { 2, 1 }, { 1, 1 }, { 0, 1 } };
    memset(keys, 0, sizeof(keys));
    mouse = (TigMouseState) { width / 2, height / 2 };
    if (by_key) keys[key[direction][0]] = keys[key[direction][1]] = true;
    else edge(direction);
}

/* Panning by elapsed time. The original limiter gave 30 steps of 20 pixels per second
 * at 60 Hz; the speed is those 600 pixels per second on any display. */
static void check_even(void)
{
    static const int rates[] = { 60, 75, 90, 144 };
    static const char* const speeds[] = { "100", "150", "200", "250", "300" };
    static const struct { ScrollSpeed level; int x, y; } levels[] = {
        { SCROLL_SPEED_SLOW, 8, 4 }, { SCROLL_SPEED_NORMAL, 20, 10 },
        { SCROLL_SPEED_FAST, 28, 14 }, { SCROLL_SPEED_VERY_FAST, 56, 28 },
    };
    static const struct { int set, rate; } configured[] = { { 30, 30 }, { 35, 30 }, { 60, 60 }, { 20, 20 }, { 100000, 60 } };

    /* Same speed on every display, in every direction, for edges and keys. */
    for (unsigned c = 0; c < 5; ++c) for (unsigned l = 0; l < 4; ++l) for (unsigned s = 0; s < 5; ++s) {
        scroll_fps_set(configured[c].set);
        scroll_speed_set(levels[l].level);
        percent(speeds[s]);
        for (unsigned r = 0; r < 4; ++r) for (int d = 0; d < 8; ++d) for (int by_key = 0; by_key < 2; ++by_key) {
            int scale = by_key ? 100 : atoi(speeds[s]);
            bool diagonal = d % 2 != 0;
            int64_t want_x = d % 4 == 0 ? 0 : (int64_t)(levels[l].x + (diagonal ? 4 : 0)) * configured[c].rate * scale / 10;
            int64_t want_y = d % 4 == 2 ? 0 : (int64_t)(levels[l].y + (diagonal ? 2 : 0)) * configured[c].rate * scale / 10;
            messages = by_key ? 3 : 1;
            reset(); hold(d, by_key); run(rates[r], rates[r] * 10);
            assert(llabs(moved_x() - want_x) * 50 <= want_x && llabs(moved_y() - want_y) * 50 <= want_y);
            if (diagonal) assert(moved_x() == 2 * moved_y());
        }
    }
    messages = 1;
    scroll_speed_set(SCROLL_SPEED_NORMAL);

    /* Every pass moves by the same distance, give or take the pixel that rounds. */
    scroll_fps_set(35); percent(NULL);
    for (unsigned r = 0; r < 4; ++r) {
        reset(); hold(SCROLL_DIRECTION_RIGHT, false);
        for (int i = 0; i < 600; ++i) {
            int64_t before = moved_x();
            tick(UINT64_C(1000000000) / rates[r]); pass();
            int64_t step = moved_x() - before;
            if (i == 0) assert(step == 10); /* A pan starts with one 60 Hz pass. */
            else assert(step == 600 / rates[r] || step == 600 / rates[r] + 1);
        }
    }

    /* A held key and the pointer at an edge share one pass: the key's speed, never the sum. */
    percent("300");
    for (messages = 1; messages <= 4; messages += 3) {
        reset(); hold(SCROLL_DIRECTION_RIGHT, false); keys[SDL_SCANCODE_RIGHT] = true; run(60, 600);
        assert(llabs(moved_x() - 6000) <= 1);
        reset(); hold(SCROLL_DIRECTION_LEFT, false); keys[SDL_SCANCODE_RIGHT] = true; run(60, 600);
        assert(location_origin_x < start_x && llabs(moved_x() - 6000) <= 1);
    }
    messages = 1;

    /* Speed holds down to 20 passes per second. A longer pass counts for 50 ms. */
    percent(NULL);
    reset(); hold(SCROLL_DIRECTION_RIGHT, false); run(20, 200);
    assert(llabs(moved_x() - 6000) <= 30);
    static const int stall[] = { 51, 200, 250, 251, 500, 60000 };
    for (unsigned i = 0; i < 6; ++i) {
        reset(); hold(SCROLL_DIRECTION_RIGHT, false); run(60, 60);
        int64_t before = moved_x();
        tick((uint64_t)stall[i] * 1000000); pass();
        int64_t step = moved_x() - before;
        /* Beyond 250 ms it is a new pan and starts with one 60 Hz pass. */
        assert(stall[i] <= 250 ? step == 30 || step == 31 : step == 10);
    }

    /* Release, a new direction and every camera guard drop the elapsed time and the
     * remainder: the next pan starts exactly like a first one. */
    bool* guards[] = { NULL, &follow, &combat, &parked };
    for (int by_key = 0; by_key < 2; ++by_key) {
        for (int g = 0; g < 4; ++g) {
            if (by_key && g == 3) continue; /* A parked pointer does not concern keys. */
            for (int warm = 1; warm <= 5; ++warm) {
                reset(); hold(SCROLL_DIRECTION_RIGHT, by_key); run(144, warm);
                if (g) *guards[g] = true; else hold(0, true), keys[0] = false;
                int64_t before = moved_x();
                tick(40000000); pass();
                assert(moved_x() == before);
                if (g) *guards[g] = false;
                hold(SCROLL_DIRECTION_RIGHT, by_key);
                tick(40000000); pass();
                assert(moved_x() - before == 10);
            }
        }
        for (int warm = 1; warm <= 5; ++warm) {
            reset(); hold(SCROLL_DIRECTION_RIGHT, by_key); run(144, warm);
            int64_t before = moved_x();
            hold(SCROLL_DIRECTION_DOWN, by_key); tick(40000000); pass();
            assert(moved_x() == before && moved_y() == 5);
        }
    }

    /* World map scrolling and the editor count native steps. */
    void world_map(int direction);
    scroll_set_scroll_func(world_map);
    reset(); hold(SCROLL_DIRECTION_RIGHT, false); run(60, 600);
    assert(world_map_calls == 300 && moved_x() == 0);
    scroll_set_scroll_func(NULL);
    GameInitInfo init = { .editor = true, .iso_window_handle = 1, .invalidate_rect_func = invalidate, .draw_func = draw };
    assert(scroll_init(&init));
    reset(); scroll_start(SCROLL_DIRECTION_RIGHT); scroll_start(SCROLL_DIRECTION_RIGHT);
    assert(moved_x() == 40);
    init.editor = false;
    assert(scroll_init(&init));

    /* Perception limit and map edge: never crossed, always reached, never pushed
     * back, and never a trap. */
    for (int map = 0; map < 2; ++map) for (perception = 1; perception <= 20; ++perception) {
        scroll_distance_set(map ? 0 : 10);
        tiles = map ? 60 + perception : 1000000;
        int limit_x = 80 * (perception / 2 + 3), limit_y = limit_x / 2;
        for (int d = 0; d < 8; ++d) {
            if (map && d >= SCROLL_DIRECTION_DOWN_RIGHT && d <= SCROLL_DIRECTION_DOWN_LEFT) continue;
            percent(NULL); reset(); hold(d, false); run(60, 600);
            int64_t end_x = moved_x(), end_y = moved_y();
            if (!map) assert(end_x == (d % 4 ? limit_x - 1 : 0) && end_y == (d % 4 == 2 ? 0 : limit_y - 1));
            for (unsigned r = 0; r < 4; ++r) for (unsigned s = 0; s < 5; ++s) {
                percent(speeds[s]); reset(); hold(d, false);
                int64_t far_x = 0, far_y = 0;
                for (int i = 0; i < rates[r] * 5; ++i) {
                    tick(UINT64_C(1000000000) / rates[r]); pass();
                    assert(moved_x() >= far_x && moved_y() >= far_y);
                    far_x = moved_x(); far_y = moved_y();
                }
                if (map) {
                    int64_t loc;
                    assert(location_at(0, 0, &loc) && location_at(width, 0, &loc)
                        && location_at(0, height, &loc) && location_at(width, height, &loc));
                } else {
                    assert(far_x == end_x && far_y == end_y);
                }
                assert(llabs(far_x - end_x) <= 24 && llabs(far_y - end_y) <= 24);
                hold((d + 4) % 8, false);
                for (int i = 0; i < 4; ++i) { tick(UINT64_C(1000000000) / rates[r]); pass(); }
                assert(moved_x() + moved_y() < far_x + far_y);
            }
        }
    }

    /* One axis at its limit: a diagonal pan slides along it without moving that axis. */
    perception = 20; tiles = 1000000; scroll_distance_set(10);
    for (int d = 1; d < 8; d += 2) for (int side = -1; side <= 1; side += 2) {
        percent("300"); reset();
        hold((d + side + 8) % 8, false); run(60, 300);
        int64_t x = location_origin_x, y = location_origin_y;
        bool vertical = (d + side) % 4 == 0; /* The axis already at its limit. */
        hold(d, false); run(60, 10);
        if (vertical) assert(location_origin_y == y && llabs(location_origin_x - x) > 100);
        else assert(location_origin_x == x && llabs(location_origin_y - y) > 50);
    }
    perception = 8; scroll_distance_set(0); percent(NULL);
}

/* An actor walks in poses, 20 a second, and the pan is held at the perception limit. */
static const int way_x[8] = { 0, 1, 1, 1, 0, -1, -1, -1 }, way_y[8] = { -1, -1, 0, 1, 1, 1, 0, -1 };
static int64_t view_x(void) { return start_x - location_origin_x; }
static int64_t view_y(void) { return start_y - location_origin_y; }
/* Walking poses are uneven, five to a stride. Some arrive a frame late. */
static const int shapes[3][5] = { { 2, 8, 18, 19, 9 }, { 16, 3, 11, 5, 17 }, { 11, 11, 11, 11, 11 } };
static uint64_t pose_ns, pose_length = 50000000;
static unsigned pose_index, pose_shape, pose_seed;
static bool pose_late, late_poses;
static void step_actor(int direction)
{
    int step = shapes[pose_shape][pose_index++ % 5], who = selected ? 2 : 1;
    actor_x[who] += way_x[direction] * step;
    /* Half as far vertically, on whole pixels: odd halves alternate. */
    actor_y[who] += way_y[direction] * (direction % 4 ? (step + (int)(pose_index & 1)) / 2 : step);
}
static void walk(int rate, int direction)
{
    uint64_t ns = UINT64_C(1000000000) / rate;
    if (pose_late) { pose_late = false; step_actor(direction); }
    for (pose_ns += ns; pose_ns >= pose_length; pose_ns -= pose_length) {
        pose_seed = pose_seed * 1103515245 + 12345;
        if (late_poses && (pose_seed >> 16) % 5 == 0) pose_late = true;
        else step_actor(direction);
    }
    tick(ns);
    pass();
}
static void rest(int frames)
{
    for (int i = 0; i < frames; ++i) { tick(16666667); pass(); }
}
static void at_limit(const char* speed, int direction, int rate)
{
    percent(speed); reset(); hold(direction, false);
    pose_ns = 0; pose_index = 0; pose_shape = 0; pose_late = late_poses = false; pose_length = 50000000;
    for (int i = 0; i < rate * 3; ++i) { tick(UINT64_C(1000000000) / rate); pass(); }
}
/* How far the view is ahead of the actor's exact position, in the direction of the pan. */
static int64_t ahead_x(int d) { return way_x[d] * (view_x() - actor_x[selected ? 2 : 1]); }
static int64_t ahead_y(int d) { return way_y[d] * (view_y() - actor_y[selected ? 2 : 1]); }
static void check_running(void)
{
    static const int rates[] = { 60, 75, 90, 144 };
    static const char* const speeds[] = { "150", "300" };
    static int64_t path[1024];
    perception = 8; tiles = 1000000; scroll_distance_set(10); scroll_fps_set(35);
    for (unsigned s = 0; s < 2; ++s) for (unsigned r = 0; r < 4; ++r) for (int d = 0; d < 8; ++d)
    for (unsigned shape = 0; shape < 3; ++shape) for (unsigned first = 0; first < 5; ++first) for (int fast = 0; fast < 2; ++fast) {
        int rate = rates[r], count = rate * 4, window = (rate + 10) / 20, still = 0;
        at_limit(speeds[s], d, rate);
        pose_shape = shape; pose_index = first; pose_seed = first * 7 + shape; late_poses = true;
        if (fast) pose_length = 30000000; /* Speed 20. */
        for (int i = 0; i < count; ++i) {
            int64_t x = view_x(), y = view_y();
            walk(rate, d);
            assert(ahead_x(d) <= 559 && ahead_y(d) <= 279); /* Never past the limit of the exact position. */
            assert(way_x[d] * (view_x() - x) >= 0 && way_y[d] * (view_y() - y) >= 0);
            path[i] = d % 4 ? llabs(view_x()) : llabs(view_y());
            if (i < rate / 2) continue; /* The window fills. */
            still = llabs(view_x() - x) + llabs(view_y() - y) ? 0 : still + 1;
            assert(still <= (rate == 144));
            assert(cursor == (unsigned)(d + 679));
        }
        /* Speed of the ground over any 50 ms. Whole pixels alone may add one to each end. */
        int64_t low = INT64_MAX, high = 0;
        for (int i = rate / 2; i + window < count; ++i) {
            int64_t moved = path[i + window] - path[i];
            low = SDL_min(low, moved); high = SDL_max(high, moved);
        }
        int64_t mean = (path[count - 1] - path[rate / 2]) * window * 100 / (count - 1 - rate / 2);
        assert((high - low) * 100 <= mean * 40 / 100 + 100);
    }
    /* Every display shows the same path. */
    int64_t base[12];
    for (unsigned r = 0; r < 4; ++r) {
        at_limit("150", SCROLL_DIRECTION_LEFT, rates[r]);
        for (int third = 0; third < 12; ++third) {
            for (int i = 0; i < (rates[r] + third % 3) / 3; ++i) walk(rates[r], SCROLL_DIRECTION_LEFT);
            if (r == 0) base[third] = view_x();
            assert(llabs(view_x() - base[third]) <= 5);
        }
    }
}
static void check_limit(void)
{
    check_running();
    /* The actor stops: the view rests within 350 ms, one pixel inside the limit, and the cursor follows after 250 ms. */
    for (int d = 0; d < 8; ++d) for (int first = 0; first < 5; ++first) {
        at_limit("150", d, 60);
        assert(d % 4 == 0 || llabs(view_x()) == 559);
        assert(d % 4 == 2 || llabs(view_y()) == 279);
        assert(cursor == 678);
        for (int i = 0; i < 120 + first * 3; ++i) walk(60, d);
        int64_t x = view_x(), y = view_y();
        for (int i = 0; i < 21; ++i) {
            rest(1);
            assert(way_x[d] * (view_x() - x) >= 0 && way_y[d] * (view_y() - y) >= 0);
            x = view_x(); y = view_y();
            assert(ahead_x(d) <= 559 && ahead_y(d) <= 279);
        }
        assert(d % 4 == 0 || ahead_x(d) == 559);
        assert(d % 4 == 2 || ahead_y(d) == 279);
        assert(cursor == (unsigned)(d + 679));
        rest(20);
        assert(view_x() == x && view_y() == y && cursor == 678);
        /* He turns back: nothing pulls the view, outward is closed, toward him is open at full speed. */
        for (int i = 0; i < 60; ++i) { walk(60, (d + 4) % 8); assert(view_x() == x && view_y() == y); }
        hold((d + 4) % 8, false);
        rest(60);
        assert(d % 4 == 0 || llabs(llabs(view_x() - x) - (d % 2 ? 1080 : 900)) <= 20);
        assert(d % 4 == 2 || llabs(llabs(view_y() - y) - (d % 2 ? 540 : 450)) <= 10);
    }
    /* He turns round in mid-run: his exact position closes the way out while the mean still moves on. */
    for (int d = 0; d < 8; ++d) for (int first = 0; first < 5; ++first) {
        at_limit("150", d, 60);
        for (int i = 0; i < 120 + first * 3; ++i) walk(60, d);
        for (int i = 0; i < 40; ++i) {
            int64_t x = view_x(), y = view_y();
            walk(60, (d + 4) % 8);
            assert(way_x[d] * (view_x() - x) >= 0 && way_y[d] * (view_y() - y) >= 0);
            assert(view_x() == x || ahead_x(d) <= 559);
            assert(view_y() == y || ahead_y(d) <= 279);
        }
    }
    /* One axis at the limit: the other keeps its full step, and nothing is carried over from what was cut. */
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    hold(SCROLL_DIRECTION_UP_LEFT, false);
    for (int i = 0; i < 30; ++i) {
        int64_t y = view_y();
        tick(16666667); pass();
        assert(view_x() == -559 && llabs(view_y() - y) >= 5 && llabs(view_y() - y) <= 7);
    }
    assert(cursor == SCROLL_DIRECTION_UP + 679);
    /* A teleport and a change of the controlled actor in mid-pan do not glide. */
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    actor_x[1] -= 200;
    int64_t before = view_x();
    tick(16666667); pass(); tick(16666667); pass();
    assert(before - view_x() >= 19 && before - view_x() <= 21);
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    actor_x[2] = 47; selected = 2;
    for (int i = 0; i < 60; ++i) { tick(16666667); pass(); assert(view_x() == -559); }
    actor_x[2] = 0; tick(16666667); pass();
    for (int i = 0; i < 60; ++i) walk(60, SCROLL_DIRECTION_LEFT);
    assert(view_x() < -640 && actor_x[1] == 0);
    /* Nor does an actor or a pause whose distance could pass for a step. */
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    actor_x[2] = -40; selected = 2;
    rest(5);
    assert(view_x() == -599);
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    hold(0, true); keys[0] = false; rest(17);
    actor_x[1] = -40; hold(SCROLL_DIRECTION_LEFT, false);
    rest(5);
    assert(view_x() == -599);
    /* A new direction gets its own 250 ms before the cursor calls an axis blocked. */
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    hold(SCROLL_DIRECTION_DOWN_LEFT, false);
    rest(3);
    assert(cursor == SCROLL_DIRECTION_DOWN_LEFT + 679);
    rest(17);
    assert(cursor == SCROLL_DIRECTION_DOWN + 679);
    selected = 0;
    /* A floating actor bobs in place: the view settles. */
    at_limit("100", SCROLL_DIRECTION_UP, 60);
    for (int i = 0; i < 240; ++i) {
        actor_y[1] = (i / 6 % 4 == 1) * 3 - (i / 6 % 4 == 3) * 3;
        tick(16666667); pass();
        if (i == 60) before = view_y();
        if (i > 60) assert(view_y() == before);
    }
    /* A zoom step in mid-pan keeps the view where it is. */
    at_limit("100", SCROLL_DIRECTION_LEFT, 60);
    before = view_x();
    int old_width = width;
    width = 1200; location_origin_x += (width - old_width) / 2; start_x += (width - old_width) / 2;
    location_iso_content_rect.width = width; location_screen_center_x = width / 2;
    GameResizeInfo resize = { .window_handle = 1, .content_rect = location_iso_content_rect };
    scroll_resize(&resize); hold(SCROLL_DIRECTION_LEFT, false);
    for (int i = 0; i < 30; ++i) { tick(16666667); pass(); assert(view_x() == before); }
    width = old_width;
    /* A blocked stretch leaves no debt. */
    at_limit("300", SCROLL_DIRECTION_LEFT, 60);
    for (int i = 0; i < 60; ++i) { tick(16666667); pass(); }
    actor_x[1] -= 14;
    int64_t from = view_x();
    rest(20);
    assert(from - view_x() == 14);
    /* The map edge holds with a walking actor. */
    tiles = 70; perception = 20;
    at_limit("300", SCROLL_DIRECTION_UP, 60);
    for (int i = 0; i < 120; ++i) {
        int64_t loc;
        walk(60, SCROLL_DIRECTION_UP);
        assert(location_at(0, 0, &loc) && location_at(width, 0, &loc));
    }
    perception = 8; scroll_distance_set(0); percent(NULL); reset();
}

enum {
''' + edge_action_enum + r'''
    MM_WINDOW_OPTIONS
};
static int options_tab;
static bool key_gamepad;
static bool pad_options(void) { return true; }
static bool pad_graphics(void) { return options_tab < 0; }
static bool pad_sheet(void) { return false; }
enum { INTGAME_MODE_QUANTITY = 42 };
static int intgame_mode_get(void) { return 0; }
''' + pair_function + r'''
static struct { int deadline; } modern_graphics;
static bool native_menu(void) { return true; }
static void select_edge_speed(int pending_action, int type)
{
    /* The menu drops action numbers outside its range before the switch. */
''' + menu_guard + r'''
    int action = pending_action;
    switch (action) {
''' + edge_actions + r'''
    default: assert(false);
    }
}

int main(int argc, char** argv)
{
    (void)argc; (void)argv;
    GameInitInfo init = { .iso_window_handle = 1, .invalidate_rect_func = invalidate, .draw_func = draw };
    assert(scroll_init(&init));
    scroll_fps_set(35); /* highres_config default */
    scroll_distance_set(0);
    if (argc > 1) { check_limit(); return 0; }

    /* The zoom does not change the speed in game pixels. */
    static const char* const values[] = { NULL, "100", "150", "200", "250", "300" };
    static const int scale[] = { 100, 100, 150, 200, 250, 300 };
    static const double zooms[] = { .5, 1, 1.5, 2, 3 };
    for (unsigned z = 0; z < 5; ++z) {
        width = (int)(3440 / zooms[z]); height = (int)(1440 / zooms[z]);
        for (unsigned v = 0; v < 6; ++v) {
            percent(values[v]);
            reset(); edge(SCROLL_DIRECTION_RIGHT); run(60, 600);
            assert(llabs(moved_x() - 60 * scale[v]) <= 1 && moved_y() == 0);
            reset(); edge(SCROLL_DIRECTION_UP); run(60, 600);
            assert(llabs(moved_y() - 30 * scale[v]) <= 1 && moved_x() == 0);
            reset(); edge(SCROLL_DIRECTION_DOWN_LEFT); run(60, 600);
            assert(llabs(moved_x() - 72 * scale[v]) <= 2 && moved_y() * 2 == moved_x());
        }
    }
    width = 1720; height = 720;

    /* The edge speed is for the pointer only: not for keys, direct scroll_by (follow, gamepad, scripts) or the world map. */
    static const int key[] = { SDL_SCANCODE_RIGHT, SDL_SCANCODE_D };
    percent("300");
    for (int k = 0; k < 2; ++k) {
        reset(); keys[key[k]] = true; run(60, 600);
        assert(llabs(moved_x() - 6000) <= 1);
    }
    reset(); scroll_by(37, -11);
    assert(moved_x() == 37 && moved_y() == 11);

    void world_map(int direction);
    scroll_set_scroll_func(world_map);
    reset(); edge(SCROLL_DIRECTION_RIGHT); run(60, 600);
    assert(world_map_calls == 300 && moved_x() == 0);
    scroll_set_scroll_func(NULL);

    /* Follow camera, blocked combat input and lost focus still stop it. */
    bool* guards[] = { &follow, &combat, &parked };
    for (int g = 0; g < 3; ++g) {
        reset(); edge(SCROLL_DIRECTION_RIGHT); *guards[g] = true; run(60, 60); *guards[g] = false;
        assert(!moves && !moved_x());
    }
    reset(); edge(SCROLL_DIRECTION_RIGHT); active = false; run(60, 60); active = true;
    assert(!moves && !moved_x());

    check_even();
    check_limit();

    /* Persistence through the real settings file. */
    remove("arcanum.cfg");
    percent(NULL);
    assert(scroll_edge_speed_get() == 100);
    settings_register(&settings, "difficulty", "1", NULL);
    settings_set_value(&settings, "difficulty", 2);
    settings_save(&settings);
    char text[256] = { 0 };
    FILE* f = fopen("arcanum.cfg", "r");
    assert(f && fread(text, 1, sizeof(text) - 1, f)); fclose(f);
    assert(!strstr(text, "edge scroll")); /* An unset speed is not written as a choice. */
    options_tab = -1;
    assert(EDGE_SCROLL_LESS_ACTION + 1 == EDGE_SCROLL_MORE_ACTION);
    assert(pad_value_pair(EDGE_SCROLL_LESS_ACTION) == EDGE_SCROLL_LESS_ACTION);
    assert(pad_value_pair(EDGE_SCROLL_MORE_ACTION) == EDGE_SCROLL_LESS_ACTION);
    options_tab = 0;
    assert(pad_value_pair(EDGE_SCROLL_MORE_ACTION) == -1);
    options_tab = -1;
    select_edge_speed(EDGE_SCROLL_LESS_ACTION, MM_WINDOW_OPTIONS);
    select_edge_speed(EDGE_SCROLL_MORE_ACTION, -1);
    options_tab = 0;
    select_edge_speed(EDGE_SCROLL_MORE_ACTION, MM_WINDOW_OPTIONS);
    options_tab = -1;
    modern_graphics.deadline = 1;
    select_edge_speed(EDGE_SCROLL_MORE_ACTION, MM_WINDOW_OPTIONS);
    modern_graphics.deadline = 0;
    assert(scroll_edge_speed_get() == 100);
    select_edge_speed(EDGE_SCROLL_MORE_ACTION, MM_WINDOW_OPTIONS);
    assert(scroll_edge_speed_get() == 150);
    select_edge_speed(EDGE_SCROLL_MORE_ACTION, MM_WINDOW_OPTIONS);
    assert(scroll_edge_speed_get() == 200);
    percent(NULL);
    settings_load(&settings);
    assert(scroll_edge_speed_get() == 200 && settings_get_value(&settings, "difficulty") == 2);
    static const struct { const char* text; int value; } bad[] = {
        { "junk", 100 }, { "0", 100 }, { "-5", 100 }, { "50", 100 }, { "175", 175 }, { "300", 300 }, { "99999", 300 },
    };
    for (unsigned i = 0; i < sizeof(bad) / sizeof(*bad); ++i) {
        percent(bad[i].text);
        assert(scroll_edge_speed_get() == bad[i].value);
    }
    settings_exit(&settings);
    puts("PASS: edge speed by frame rate and zoom, even panning, isolation, limits, guards and persistence");
}
void world_map(int direction) { (void)direction; ++world_map_calls; }
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    for name in ("tig/bench_trace.h", "ui/follower_ui.h", *(f"game/{n}.h" for n in (
            "context", "gamelib", "gsound", "location", "name", "obj", "obj_private", "object",
            "player", "stat", "tc", "ui"))):
        header = path / name
        header.parent.mkdir(exist_ok=True)
        header.write_text('#include "stub.h"\n')
    with (path / "game/gamelib.h").open("a") as header:
        header.write('#include "game/settings.h"\nextern Settings settings;\n')
    (path / "stub.h").write_text(STUB)
    (path / "test.c").write_text(CODE)
    def build(scroll, output):
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu17", "-Wall", "-Werror",
                        "-I", str(path), "-I", str(SOURCE), "-iquote", str(SOURCE / "game"), "test.c",
                        str(scroll), str(ROOT / "source/src/game/settings.c"),
                        "-o", output], cwd=path, check=True)

    build(SOURCE / "game/scroll.c", "test")
    result = subprocess.run(["./test"], cwd=path, check=True, stdout=subprocess.PIPE, text=True).stdout
    print(result.splitlines()[-1])

    # Each part of the moving limit is needed, and so is each reset.
    source = (SOURCE / "game/scroll.c").read_text()
    clock = "    Uint64 now = SDL_GetTicksNS();\n    int64_t actor"
    parts = {
        "tile": (" + obj_field_int32_get(actor, OBJ_F_OFFSET_X)", ""),
        "whole": ("return SDL_clamp(step, -room, room);", "return abs(step) <= room ? step : 0;"),
        "no_mean": ("SCROLL_ANCHOR_MEAN_NS ((Uint64)300", "SCROLL_ANCHOR_MEAN_NS ((Uint64)1"),
        "passes": (clock, "    static Uint64 now;\n    now += SCROLL_EVEN_FIRST_NS;\n    int64_t actor"),
        "mean_only": ("-SDL_min(offset, mean) : SDL_max(offset, mean)", "-mean : mean"),
        "actor": ("        || scroll_anchor.actor != actor\n", ""),
        "idle": ("    if (idle\n        || scroll_anchor.actor", "    if (scroll_anchor.count == 0\n        || scroll_anchor.actor"),
        "direction": ("idle || scroll_anchor.direction != direction", "idle"),
    }
    for name, (old, new) in parts.items():
        assert source.count(old) == 1, name
        (path / f"{name}.c").write_text(source.replace(old, new))
        build(path / f"{name}.c", name)
        broken = subprocess.run([f"./{name}", "limit"], cwd=path, stderr=subprocess.PIPE, text=True)
        assert broken.returncode and "Assertion" in broken.stderr, (name, broken)
        if os.environ.get("ARC_EDGE_SCROLL_TRACE"):
            print(name, broken.stderr.strip())
    print("PASS: the limit follows a running actor evenly; " + ", ".join(parts) + " variants fail")
