#!/usr/bin/env python3
"""Measure edge scrolling through the real input handlers, scroll.c and settings.c.

Pass another scroll.c / main.c checkout with ARC_EDGE_SCROLL_BASE to print the
native trace of that revision (it must match the default trace printed here).
"""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("ARC_EDGE_SCROLL_BASE")
SOURCE = Path(BASE) if BASE else ROOT / "source/src"

main = (SOURCE / "main.c").read_text()
start = main.index("// 0x401F50\nvoid handle_mouse_scroll")
handlers = main[start:main.index("void build_cmd_line", start)]
location = (ROOT / "source/src/game/location.c").read_text()
bounds = ""
for name in ("bool location_at(", "void location_origin_scroll("):
    start = location.index(name + "int64_t")
    bounds += location[start:location.index("\n}\n", start) + 3]

menu_source = (ROOT / "source/src/ui/modern_ui.c").read_text()
edge_action_start = menu_source.index("    case EDGE_SCROLL_LESS_ACTION:")
edge_actions = menu_source[edge_action_start:menu_source.index("    case 429:", edge_action_start)]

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
enum { OBJ_F_LOCATION = 1, STAT_PERCEPTION = 2 };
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
int stat_level_get(int64_t obj, int stat);
void location_xy(int64_t loc, int64_t* x, int64_t* y);
bool location_at(int64_t x, int64_t y, int64_t* loc);
int location_rot(int64_t from, int64_t to);
void location_origin_get(int64_t* x, int64_t* y);
void location_origin_scroll(int64_t dx, int64_t dy);
void location_origin_significant_change_callback_set(void (*func)(int64_t));
'''

CODE = r'''
#include "game/gamelib.h"
#include "game/scroll.h"

Settings settings;
unsigned gamelib_ping_time;
static int64_t location_origin_x, location_origin_y;
static int64_t location_screen_center_x, location_screen_center_y, qword_5FC2D8;
static bool location_editor;
static ViewOptions location_view_options;
static TigRect location_iso_content_rect;
static int64_t location_limit_x, location_limit_y, start_x, start_y;
static int tiles = 1000000; /* Map side. The map is a diamond with its apex at the origin. */
static int width = 1720, height = 720, perception = 8;
static bool active = true, follow, combat, keys[8];
static TigMouseState mouse;
static int moves, world_map_calls;

''' + bounds + r'''
void location_origin_get(int64_t* x, int64_t* y) { *x = location_origin_x; *y = location_origin_y; }
void location_origin_significant_change_callback_set(void (*func)(int64_t)) { (void)func; }
/* scroll.c adds 40, 20 to reach the tile center. */
void location_xy(int64_t loc, int64_t* x, int64_t* y)
{
    (void)loc;
    *x = width / 2 + location_origin_x - start_x - 40;
    *y = height / 2 + location_origin_y - start_y - 20;
}
/* Direction from the view to the hero, in ScrollDirection order. */
int location_rot(int64_t from, int64_t to)
{
    (void)from; (void)to;
    int64_t dx = location_origin_x - start_x, dy = location_origin_y - start_y;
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
int64_t modern_party_selected(void) { return 0; }
int64_t player_get_local_pc_obj(void) { return 1; }
int64_t obj_field_int64_get(int64_t obj, int field) { (void)obj; (void)field; return 7; }
int stat_level_get(int64_t obj, int stat) { (void)obj; assert(stat == STAT_PERCEPTION); return perception; }
static void invalidate(TigRect* rect) { (void)rect; }
static void draw(void) { }

/* Input side of main.c. */
enum { SDL_SCANCODE_UP, SDL_SCANCODE_LEFT, SDL_SCANCODE_DOWN, SDL_SCANCODE_RIGHT,
    SDL_SCANCODE_W, SDL_SCANCODE_A, SDL_SCANCODE_S, SDL_SCANCODE_D };
static bool modern_combat_input_blocked(void) { return combat; }
static bool modern_follow_camera_active(void) { return follow; }
static bool tig_get_active(void) { return active; }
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
static void reset(void)
{
    gamelib_ping_time += 10000; /* Leave the previous rate slot. */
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
}
static void edge(int direction)
{
    static const int sx[] = { 0, 1, 1, 1, 0, -1, -1, -1 }, sy[] = { -1, -1, 0, 1, 1, 1, 0, -1 };
    mouse.x = sx[direction] < 0 ? 0 : sx[direction] > 0 ? width - 1 : width / 2;
    mouse.y = sy[direction] < 0 ? 0 : sy[direction] > 0 ? height - 1 : height / 2;
}
/* One main_loop turn per frame: clock, keyboard, then mouse. */
static void run(int fps, int frames)
{
    unsigned began = gamelib_ping_time;
    for (int i = 0; i < frames; ++i) {
        gamelib_ping_time = began + (unsigned)((int64_t)i * 1000 / fps);
        handle_keyboard_scroll();
        handle_mouse_scroll();
    }
}
__attribute__((unused)) static int64_t moved_x(void) { return llabs(location_origin_x - start_x); }
__attribute__((unused)) static int64_t moved_y(void) { return llabs(location_origin_y - start_y); }

#ifndef BASE
enum { EDGE_SCROLL_LESS_ACTION = 647, EDGE_SCROLL_MORE_ACTION, MM_WINDOW_OPTIONS };
static int options_tab;
static struct { int deadline; } modern_graphics;
static void select_edge_speed(int action, int type)
{
    switch (action) {
''' + edge_actions + r'''
    default: assert(false);
    }
}
#endif

int main(void)
{
    GameInitInfo init = { .iso_window_handle = 1, .invalidate_rect_func = invalidate, .draw_func = draw };
    assert(scroll_init(&init));
    scroll_fps_set(35); /* highres_config default: one step per 28 ms */
    scroll_distance_set(0);

    /* Default trace, also printed for the base revision. */
    static const int rates[] = { 25, 30, 40, 50, 60, 90, 120, 144, 240 };
    percent(NULL);
    for (int distance = 0; distance <= 10; distance += 10) {
        scroll_distance_set(distance);
        for (unsigned r = 0; r < sizeof(rates) / sizeof(*rates); ++r) {
            for (int d = 0; d < 8; ++d) {
                reset(); edge(d); run(rates[r], rates[r] * 3);
                printf("trace %d %d %d %lld %lld %d\n", distance, rates[r], d,
                    (long long)(location_origin_x - start_x), (long long)(location_origin_y - start_y), moves);
            }
        }
    }
#ifndef BASE
    scroll_distance_set(0);
    /* Independent expectation: pixels in 10 s at 100%. The 28 ms limiter lands on
     * whole frames, so 60 fps gives 30 steps/s, not 35. */
    static const struct { int fps, px; } native[] = { { 25, 5000 }, { 30, 6000 }, { 40, 4000 }, { 50, 5000 }, { 60, 6000 } };
    static const char* const values[] = { NULL, "100", "150", "200", "250", "300" };
    static const int scale[] = { 100, 100, 150, 200, 250, 300 };
    static const double zooms[] = { .5, 1, 1.5, 2, 3 };
    for (unsigned z = 0; z < 5; ++z) {
        width = (int)(3440 / zooms[z]); height = (int)(1440 / zooms[z]);
        for (unsigned v = 0; v < 6; ++v) {
            percent(values[v]);
            for (unsigned n = 0; n < 5; ++n) {
                reset(); edge(SCROLL_DIRECTION_RIGHT); run(native[n].fps, native[n].fps * 10);
                assert(moved_x() == (int64_t)native[n].px * scale[v] / 100 && moved_y() == 0);
                reset(); edge(SCROLL_DIRECTION_UP); run(native[n].fps, native[n].fps * 10);
                assert(moved_y() == (int64_t)native[n].px / 2 * scale[v] / 100 && moved_x() == 0);
                reset(); edge(SCROLL_DIRECTION_DOWN_LEFT); run(native[n].fps, native[n].fps * 10);
                assert(moved_x() == (int64_t)native[n].px * 24 / 20 * scale[v] / 100 && moved_y() * 2 == moved_x());
            }
        }
    }
    width = 1720; height = 720;

    /* Keyboard, direct scroll_by (follow, gamepad, scripts) and the world map stay native. */
    static const int key[] = { SDL_SCANCODE_RIGHT, SDL_SCANCODE_D };
    percent("300");
    for (int k = 0; k < 2; ++k) {
        reset(); keys[key[k]] = true; run(60, 600);
        assert(moved_x() == 6000);
    }
    reset(); scroll_by(37, -11);
    assert(moved_x() == 37 && moved_y() == 11);
    reset(); edge(SCROLL_DIRECTION_RIGHT); keys[SDL_SCANCODE_RIGHT] = true; run(60, 600);
    assert(moved_x() == 6000); /* A held key owns the shared rate slot. */

    void world_map(int direction);
    scroll_set_scroll_func(world_map);
    reset(); edge(SCROLL_DIRECTION_RIGHT); run(60, 600);
    assert(world_map_calls == 300 && moved_x() == 0);
    scroll_set_scroll_func(NULL);

    /* Follow camera, blocked combat input and lost focus still stop it. */
    bool* guards[] = { &follow, &combat };
    for (int g = 0; g < 2; ++g) {
        reset(); edge(SCROLL_DIRECTION_RIGHT); *guards[g] = true; run(60, 60); *guards[g] = false;
        assert(!moves && !moved_x());
    }
    reset(); edge(SCROLL_DIRECTION_RIGHT); active = false; run(60, 60); active = true;
    assert(!moves && !moved_x());

    /* The perception limit and the map edge are reached, never crossed. */
    static const char* const speeds[] = { "100", "150", "200", "250", "300" };
    for (int map = 0; map < 2; ++map) {
        for (perception = 1; perception <= 20; ++perception) {
            scroll_distance_set(map ? 0 : 10);
            tiles = map ? 60 + perception : 1000000;
            int limit_x = 80 * (perception / 2 + 3), limit_y = limit_x / 2;
            for (int d = 0; d < 8; ++d) {
                /* The engine checks map edges only in the upper half of the map. */
                if (map && d >= SCROLL_DIRECTION_DOWN_RIGHT && d <= SCROLL_DIRECTION_DOWN_LEFT) continue;
                int64_t end_x = 0, end_y = 0;
                for (int s = 0; s < 5; ++s) {
                    percent(speeds[s]); reset(); edge(d); run(60, 600);
                    if (map) {
                        int64_t loc;
                        assert(location_at(0, 0, &loc) && location_at(width, 0, &loc)
                            && location_at(0, height, &loc) && location_at(width, height, &loc));
                    } else {
                        assert(moved_x() < limit_x && moved_y() < limit_y);
                    }
                    int64_t far_x = moved_x(), far_y = moved_y();
                    run(60, 60); /* At rest: more pushing changes nothing. */
                    assert(moved_x() == far_x && moved_y() == far_y);
                    if (s == 0) { end_x = far_x; end_y = far_y; }
                    assert(llabs(far_x - end_x) < 24 && llabs(far_y - end_y) < 24);
                    /* Whole multiples stop on exactly the native pixel. */
                    if (s % 2 == 0 && d % 2 == 0) assert(far_x == end_x && far_y == end_y);
                    /* Coming back is not trapped. */
                    gamelib_ping_time += 100; edge((d + 4) % 8); run(60, 4);
                    assert(moved_x() + moved_y() < far_x + far_y);
                }
            }
        }
    }
    perception = 8; tiles = 1000000; scroll_distance_set(0);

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
#endif
    puts("PASS: edge speed by frame rate and zoom, isolation, limits, guards and persistence");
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
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu17", "-Wall", "-Werror",
                    *(["-DBASE"] if BASE else []), "-I", str(path), "-I", str(SOURCE), "test.c",
                    str(SOURCE / "game/scroll.c"), str(ROOT / "source/src/game/settings.c"),
                    "-o", "test"], cwd=path, check=True)
    result = subprocess.run(["./test"], cwd=path, check=True, stdout=subprocess.PIPE, text=True).stdout
    print(result if BASE or os.environ.get("ARC_EDGE_SCROLL_TRACE") else result.splitlines()[-1])
