#!/usr/bin/env python3
"""The middle button slides the world view and the maps without ever clicking."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = (root / "source/src/ui/modern_ui.c").read_text(encoding="utf-8")
slide = (root / "source/src/ui/modern_view_slide.inc").read_text(encoding="utf-8")
panels = (root / "source/src/ui/modern_panels.inc").read_text(encoding="utf-8")
main = (root / "source/src/main.c").read_text(encoding="utf-8")
scroll = (root / "source/src/game/scroll.c").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}\n", start) + 3]


# The slide sees an event after the tactical camera and before the interface, and
# is drawn in the frame that received it.
consumed = re.search(r"bool consumed = camera_consumed \|\| .*;", ui).group()
assert consumed.index("view_slide_event(event)") < consumed.index("handle_ui_event(event)")
loop = function(main, "void main_loop(void)")
frame = [loop.index(name) for name in ("tig_ping();", "modern_view_slide_tick();", "iso_redraw();")]
assert frame == sorted(frame)
assert "modern_view_slide_active()" in function(main, "void handle_keyboard_scroll(void)")
# A middle release on a map never reaches the route.
events = function(panels, "static bool panels_event(SDL_Event* event)")
assert "if(p==3 && !motion && event->button.button==SDL_BUTTON_MIDDLE)return true;" in events

world = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint32_t Uint32;
typedef int SDL_Scancode;
enum { SDL_EVENT_WINDOW_FOCUS_LOST = 1, SDL_EVENT_MOUSE_MOTION, SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_BUTTON_UP, SDL_EVENT_KEY_DOWN };
enum { SDL_BUTTON_LEFT = 1, SDL_BUTTON_MIDDLE, SDL_BUTTON_RIGHT, SDL_BUTTON_X1, KEY_MOUSE = 1 << 17 };
#define SDL_BUTTON_MASK(b) (1u << ((b) - 1))
#define SDL_BUTTON_MMASK SDL_BUTTON_MASK(SDL_BUTTON_MIDDLE)
typedef struct { int type; struct { float x, y; } motion; struct { int button; float x, y; } button;
    struct { int type, mod; SDL_Scancode scancode; } key; } SDL_Event;
static bool hud = true, follow_camera, allowed = true, menu, menu_suspended, asking_world, slides, blocked, view_sliding, captured;
static int panel, window, renderer, width = 800, height = 450, command, commands, over = -1;
static float canvas_w = 1600, canvas_h = 900, zoom = 1, mx, my;
static Uint32 buttons;
static int64_t view_x, view_y;
static int scrolls;
static bool world_zoom_allowed(void) { return allowed; }
static int native_panel(void) { return panel; }
static bool native_menu(void) { return menu; }
static bool slide_ui_is_active(void) { return slides; }
static bool modern_combat_input_blocked(void) { return blocked; }
static bool hud_region(float x, float y) { (void)x; return y >= 800; }
static int hit(float x, float y) { (void)x; (void)y; return over; }
static void SDL_CaptureMouse(bool on) { captured = on; }
static void SDL_GetWindowSize(int w, int* x, int* y) { (void)w; *x = width; *y = height; }
static Uint32 SDL_GetMouseState(float* x, float* y) { (void)x; (void)y; return buttons; }
static int SDL_GetModState(void) { return 3; }
static bool SDL_RenderCoordinatesFromWindow(int r, float x, float y, float* rx, float* ry) { (void)r; *rx = x * zoom; *ry = y * zoom; return true; }
static void scroll_drag(int dx, int dy) { view_x += dx; view_y += dy; scrolls++; }
""" + slide + r"""
static bool handle_binding_event(SDL_Event* e) { assert(e->type == 0 || e->key.type == SDL_EVENT_KEY_DOWN); command = e->key.scancode; assert(e->key.mod == 3); commands++; return true; }
static bool move(float x, float y) { mx = x; my = y; SDL_Event e = { .type = SDL_EVENT_MOUSE_MOTION, .motion = { x, y } }; return view_slide_event(&e); }
static bool press(int b, bool down)
{
    if (down) buttons |= SDL_BUTTON_MASK(b); else buttons &= ~SDL_BUTTON_MASK(b);
    SDL_Event e = { .type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP, .button = { b, mx, my } };
    return view_slide_event(&e);
}
static bool down(void) { return press(SDL_BUTTON_MIDDLE, true); }
static bool up(void) { return press(SDL_BUTTON_MIDDLE, false); }
static void reset(void) { view_x = view_y = 0; scrolls = commands = 0; }
static void refused(void) { reset(); move(400, 200); down(); move(500, 300); modern_view_slide_tick(); up(); modern_view_slide_tick(); assert(!scrolls && !commands && !view_sliding && !captured); }
/* The context changes while the ground is held. */
static void interrupted(bool* flag, bool value)
{
    reset(); move(400, 200); assert(down()); move(420, 200); modern_view_slide_tick(); assert(view_x == 20);
    bool old = *flag; *flag = value; move(500, 200); modern_view_slide_tick(); assert(view_x == 20 && !view_sliding && !captured);
    *flag = old; move(520, 200); modern_view_slide_tick();
    assert(up()); modern_view_slide_tick(); assert(view_x == 20 && !commands);
}
int main(void)
{
    /* The ground follows the pointer exactly, once per frame, the threshold included. */
    move(400, 200); assert(down() && captured && !view_sliding);
    move(402, 201); modern_view_slide_tick(); assert(!scrolls && !modern_view_slide_active());
    for (int i = 1; i <= 50; i++) assert(!move(400 + i, 200 - i));
    assert(!scrolls); modern_view_slide_tick(); assert(scrolls == 1 && view_x == 50 && view_y == -50);
    modern_view_slide_tick(); assert(scrolls == 1);
    move(400, 200); modern_view_slide_tick(); assert(view_x == 0 && view_y == 0);
    /* The last motion before the release still counts, and the release is not a click. */
    move(390, 200); assert(up() && !captured); modern_view_slide_tick(); assert(view_x == -10 && !commands);
    move(600, 200); modern_view_slide_tick(); assert(view_x == -10);
    /* A press without a slide runs its command once, on release only. */
    reset(); move(400, 200); assert(down() && !commands); move(402, 200); assert(up());
    assert(commands == 1 && command == (KEY_MOUSE | SDL_BUTTON_MIDDLE) && !scrolls);
    /* Going back to the start is still a slide. */
    reset(); move(400, 200); down(); move(450, 200); move(400, 200); assert(up() && !commands);
    /* World pixels follow the zoom without losing fractions. */
    for (int i = 0; i < 2; i++) {
        zoom = i ? 1.75f : .4f; reset(); move(100, 100); down();
        for (int x = 101; x <= 300; x++) { move(x, 100); modern_view_slide_tick(); }
        assert(llabs(view_x - llround(200 * zoom)) <= 1 && view_y == 0); up(); modern_view_slide_tick();
    }
    zoom = 1;
    /* Over the interface: no start, but a slide goes on there and outside the window. */
    reset(); move(400, 420); assert(!down() && !up() && !scrolls);
    over = 5; refused(); over = -1;
    move(400, 200); down(); assert(!move(400, 420)); assert(move(400, 500)); modern_view_slide_tick(); assert(view_y == 300); assert(up() && !captured);
    /* Edge scrolling stays off until the pointer leaves the edge. */
    assert(modern_view_slide_blocks_edge(true) && modern_view_slide_blocks_edge(true));
    assert(!modern_view_slide_blocks_edge(false) && !modern_view_slide_blocks_edge(true));
    /* Places where the view cannot be panned. */
    follow_camera = true; refused(); follow_camera = false; allowed = false; refused(); allowed = true;
    menu = true; refused(); menu = false; panel = 5; refused(); panel = 0; blocked = true; refused(); blocked = false;
    slides = true; refused(); slides = false; hud = false; refused(); hud = true; menu_suspended = true; refused(); menu_suspended = false;
    asking_world = true; refused(); asking_world = false;
    interrupted(&menu, true); interrupted(&blocked, true); interrupted(&allowed, false); interrupted(&follow_camera, true);
    /* Other buttons do nothing during a slide, even when released after it. */
    reset(); move(400, 200); down(); move(450, 200);
    assert(press(SDL_BUTTON_LEFT, true) && press(SDL_BUTTON_RIGHT, true) && press(SDL_BUTTON_LEFT, false) && up());
    assert(press(SDL_BUTTON_RIGHT, false) && !press(SDL_BUTTON_RIGHT, true) && !press(SDL_BUTTON_RIGHT, false));
    modern_view_slide_tick(); assert(view_x == 50);
    /* Pressed before a slide, they keep their action and cancel the slide. */
    reset(); move(400, 200); down(); assert(!press(SDL_BUTTON_LEFT, true)); move(450, 200); assert(up() && !press(SDL_BUTTON_LEFT, false));
    modern_view_slide_tick(); assert(!scrolls && !commands);
    press(SDL_BUTTON_LEFT, true); assert(!down()); up(); press(SDL_BUTTON_LEFT, false);
    assert(!press(SDL_BUTTON_X1, true) && !press(SDL_BUTTON_X1, false));
    /* Focus loss, and a release that never arrived. */
    reset(); move(400, 200); down(); move(450, 200); SDL_Event lost = { .type = SDL_EVENT_WINDOW_FOCUS_LOST };
    assert(!view_slide_event(&lost) && !captured && !view_sliding); buttons = 0; modern_view_slide_tick(); assert(!scrolls);
    move(400, 200); down(); move(450, 200); modern_view_slide_tick(); assert(scrolls == 1);
    buttons = 0; move(500, 200); modern_view_slide_tick(); assert(scrolls == 1 && !view_sliding && !captured);
    width = 0; assert(!down() && !up());
    puts("PASS: world slide, threshold, command, zoom, contexts, other buttons, focus and lost releases");
}
"""

limits = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define SDL_min(a, b) ((a) < (b) ? (a) : (b))
#define SDL_max(a, b) ((a) > (b) ? (a) : (b))
#define SDL_clamp(v, a, b) ((v) < (a) ? (a) : (v) > (b) ? (b) : (v))
enum { OBJ_F_LOCATION };
typedef struct { int x, y, width, height; } TigRect;
static TigRect scroll_iso_content_rect = { 0, 0, 1280, 720 };
static int64_t scroll_center = 1, selected, origin_x, origin_y;
static void (*scroll_func)(int);
static int distance = 7, edge = 100000, largest;
static int scroll_distance_get(void) { return distance; }
static int64_t modern_party_selected(void) { return selected; }
static int64_t obj_field_int64_get(int64_t obj, int field) { (void)field; return obj; }
/* Location 1 starts at the center of the view, location 2 is 300 pixels away. */
static void location_xy(int64_t loc, int64_t* x, int64_t* y) { *x = origin_x + 600 + (loc - 1) * 300; *y = origin_y + 340; }
static void location_origin_get(int64_t* x, int64_t* y) { *x = origin_x; *y = origin_y; }
static void scroll_by(int64_t dx, int64_t dy)
{
    if (llabs(dx) > largest) largest = (int)llabs(dx);
    if (llabs(origin_x + dx) > edge) return;
    origin_x += dx; origin_y += dy;
}
static void custom(int direction) { (void)direction; }
""" + scroll[scroll.index("static int scroll_axis_clamp("):scroll.index("/**\n * Sets the scroll frame rate.")] + r"""
int main(void)
{
    scroll_drag(30, -20); assert(origin_x == 30 && origin_y == -20);
    /* The keyboard refuses a step that ends 80 x 7 or 40 x 7 pixels away. */
    scroll_drag(5000, -5000); assert(origin_x == 559 && origin_y == -279);
    scroll_drag(1, -1); assert(origin_x == 559 && origin_y == -279);
    scroll_drag(-9, -50); assert(origin_x == 550 && origin_y == -279);
    scroll_drag(-1000, 0); scroll_drag(-1000, 0); assert(origin_x == -559);
    /* A selected companion becomes the center. Outside its limit, only go back. */
    origin_x = 550; origin_y = 0; selected = 2; scroll_drag(10, 5); assert(origin_x == 550 && origin_y == 5);
    scroll_drag(-10, 0); assert(origin_x == 540); scroll_drag(5, 0); assert(origin_x == 540);
    selected = 0;
    /* Without a distance limit the map edge still stops the view, one axis at a time. */
    distance = 0; origin_x = origin_y = 0; edge = 1000; scroll_drag(900, 0); scroll_drag(900, 40); assert(origin_x == 900 && origin_y == 40);
    for (int i = 0; i < 12; i++) scroll_drag(400, 0);
    assert(origin_x == 1000); scroll_drag(-50, 0); assert(origin_x == 950);
    edge = 100000; largest = 0; scroll_drag(9000, 0); assert(largest == 1279);
    scroll_func = custom; scroll_drag(-50, 0); assert(origin_x == 950 + 1279);
    puts("PASS: keyboard distance limit, companion center, map edge and step size");
}
"""

maps = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
enum { SDL_EVENT_MOUSE_MOTION = 1, SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_BUTTON_UP, SDL_BUTTON_LEFT = 1, SDL_BUTTON_MIDDLE, SDL_BUTTON_RIGHT,
    TIG_MESSAGE_MOUSE_MOVE, TIG_MESSAGE_MOUSE_LEFT_BUTTON_DOWN, TIG_MESSAGE_MOUSE_LEFT_BUTTON_UP };
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { SDL_FRect rect; int x, y, w, h, kind; } PanelRegion;
static bool map_pressed, map_dragged, captured;
static int map_button, queued, map_press_x, map_press_y;
static float mouse_x, mouse_y, map_start_x, map_start_y, map_last_x, map_last_y, map_pan_x, map_pan_y;
static PanelRegion map_drag_region, region = { { 100, 100, 800, 400 }, 0, 0, 400, 200, 3 };
static bool inside(SDL_FRect r, float x, float y) { return x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h; }
static void panel_mouse_queue(int kind, int x, int y, int event) { (void)x; (void)y; (void)event; assert(kind == 3); queued++; }
static void map_label_target(int* x, int* y) { (void)x; (void)y; }
static void SDL_CaptureMouse(bool on) { captured = on; }
""" + function(panels, "static bool map_drag_event(int type,int button,PanelRegion* region)") + r"""
static bool send(int type, int button, float x) { mouse_x = x; mouse_y = 200; return map_drag_event(type, button, &region); }
static void drag(int button)
{
    map_pan_x = 0; queued = 0;
    assert(send(SDL_EVENT_MOUSE_BUTTON_DOWN, button, 300) && captured && send(SDL_EVENT_MOUSE_MOTION, 0, 304) && !map_pan_x);
    assert(send(SDL_EVENT_MOUSE_MOTION, 0, 340) && map_pan_x == -20);
    /* Only the button that started the drag ends it. */
    int other = button == SDL_BUTTON_LEFT ? SDL_BUTTON_MIDDLE : SDL_BUTTON_LEFT;
    assert(send(SDL_EVENT_MOUSE_BUTTON_DOWN, other, 340) && send(SDL_EVENT_MOUSE_BUTTON_UP, other, 340) && map_pressed);
    assert(send(SDL_EVENT_MOUSE_BUTTON_UP, button, 340) && !map_pressed && !captured && !queued);
}
int main(void)
{
    drag(SDL_BUTTON_LEFT); drag(SDL_BUTTON_MIDDLE);
    send(SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_BUTTON_LEFT, 300); send(SDL_EVENT_MOUSE_BUTTON_UP, SDL_BUTTON_LEFT, 302); assert(queued == 3); queued = 0;
    send(SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_BUTTON_MIDDLE, 300); send(SDL_EVENT_MOUSE_BUTTON_UP, SDL_BUTTON_MIDDLE, 302); assert(!queued && !map_pressed);
    assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_BUTTON_RIGHT, 300) && !map_pressed);
    puts("PASS: maps slide with the left or middle button; only the left one places a point");
}
"""

with tempfile.TemporaryDirectory(prefix="arcanum-view-slide-") as directory:
    path = Path(directory)
    cc = shlex.split(os.environ.get("CC", "cc"))
    for name, code in (("world", world), ("limits", limits), ("maps", maps)):
        (path / f"{name}.c").write_text(code, encoding="utf-8")
        subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-missing-field-initializers", f"{name}.c", "-lm", "-o", name], cwd=path, check=True)
        subprocess.run([path / name], cwd=path, check=True)
