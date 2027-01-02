#!/usr/bin/env python3
"""A controller pointer left at a screen edge must not pan once it is out of use."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
main = (root / "source/src/main.c").read_text(encoding="utf-8")
pad = (root / "source/src/ui/modern_gamepad_ui.inc").read_text(encoding="utf-8")
ui = (root / "source/src/ui/modern_ui.c").read_text(encoding="utf-8")
events = (root / "source/src/ui/modern_gamepad.c").read_text(encoding="utf-8")
scroll = (root / "source/src/game/scroll.h").read_text(encoding="utf-8")


def between(text, first, last):
    start = text.index(first)
    return text[start:text.index(last, start)]


def function(text, signature):
    return between(text, signature + "\n{", "\n}") + "\n}\n"


directions = between(scroll, "typedef enum ScrollDirection", "typedef void")
handler = function(main, "void handle_mouse_scroll(void)")
parked = function(pad, "static bool pad_modal(void)") + function(pad, "bool modern_gamepad_pointer_parked(void)")
event_filter = function(ui, "static bool handle_event(SDL_Event* event)")
# The tick stops here while another device is in use.
claim = between(pad, "    if(!gamepad.active){pad_radial=false;return;}", "    if(pressed&PAD_BUTTON(modern_pad_back(&gamepad)))")
# The two production branches that leave and enter pointer mode, and the hover
# call that turns the pointer into the engine's mouse position.
walk = between(pad, "        if(!tactical_active() && !pad_aiming() && gamepad.left.length>0.1f) {",
               "        if(!resizing && (pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))))pad_world_activate();")
point = between(pad, "    if(!pad_target_stick_blocked && !asking_world && gamepad.right.length>0.05f) {",
                "    static bool pad_prev_lt")
hover = between(pad, "    if(!modal && pad_cursor_mode && !hud_region(mouse_x,mouse_y))", "\n}")
# Input that hands control back from the controller, and a disconnected device.
release = between(events, "    if(event->type==SDL_EVENT_KEY_DOWN", "        pad->active=false;") + "        pad->active=false;"
removed = re.search(r"pad->active=false;(?=modern_pad_barrier\(pad\);pad_open\(pad\);)", events).group()
wake = re.search(r"    if\(left\.length>0\.1f \|\| right\.length>0\.1f[^;]*;", events).group()

code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define TIG_OK 0
#define canvas_w 1600
#define canvas_h 900
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
enum { SDL_EVENT_KEY_DOWN=1, SDL_EVENT_KEY_UP, SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_MOTION, SDL_EVENT_GAMEPAD_REMOVED };
typedef enum { SDL_SCANCODE_UNKNOWN, SDL_SCANCODE_A=4, SDL_SCANCODE_COUNT=512 } SDL_Scancode;
typedef struct { int type; struct { float x,y,xrel,yrel; } motion; struct { SDL_Scancode scancode; } key; } SDL_Event;
typedef struct { float x,y,length; } Stick;
typedef struct { bool active,left_trigger,right_trigger; Stick left,right; int cursor_speed; } ModernGamepad;
typedef struct { int x,y; } TigMouseState;
static ModernGamepad gamepad={.cursor_speed=100};
static TigMouseState engine_mouse={400,250};
static bool enabled=true, pad_cursor_mode, pad_target_stick_blocked, pad_radial, pad_owns_pointer, tactical, aiming;
static bool follow, menu, journal, asking_world, ui_consumes;
static int panel;
static struct { int pages; } album;
static struct { bool active; } portrait_editor;
#define native_menu() menu
#define native_panel() panel
#define hotbar_event(event) ((void)(event))
#define tig_movie_is_playing() false
#define tactical_camera_event(event) ((void)(event),false)
#define view_slide_event(event) ((void)(event),false)
#define modern_view_slide_blocks_edge(at_edge) ((void)(at_edge),false)
#define handle_ui_event(event) ((void)(event),ui_consumes)
static int64_t pad_target;
static float mouse_x=800, mouse_y=450;
static int direction;
#define tactical_active() tactical
#define pad_aiming() aiming
#define pad_pointer_from_target() ((void)0)
#define combat_input_actor() 1
#define combat_critter_is_combat_mode_active(obj) false
#define hud_region(x,y) false
#define world_button_press(event,consumed) ((void)(event),(void)(consumed))
#define modern_combat_input_blocked() false
#define modern_follow_camera_active() follow
#define tig_get_active() true
#define tig_mouse_get_state(s) (*(s)=engine_mouse)
#define hrp_iso_window_width_get() 800
#define hrp_iso_window_height_get() 500
#define modern_intgame_gamepad_hover(px,py) (engine_mouse=(TigMouseState){px,py})
static void scroll_start(int d){direction=d;}
#define scroll_start_edge scroll_start
static void scroll_stop(void){direction=-1;}
''' + directions + parked + handler + r'''
static bool modern_pad_event(ModernGamepad* pad, SDL_Event* event)
{
    if(event->type==SDL_EVENT_GAMEPAD_REMOVED) {
''' + "        " + removed + r'''
        return true;
    }
''' + release + r'''
    return false;
}
''' + event_filter + r'''
/* The wheel returns from the pad tick before the pointer code. */
static void pad_tick(void)
{
    const float seconds=.016f;
    const bool modal=pad_modal();
''' + claim + r'''
    if(pad_radial)return;
    if(!modal) {
''' + walk + r'''
    }
''' + point + hover + r'''
}
/* One frame: device state, then the pad tick, then the camera handler. */
static int frame(float lx, float rx)
{
    Stick left={lx,0,fabsf(lx)}, right={rx,0,fabsf(rx)};
    ModernGamepad* pad=&gamepad;
    gamepad.left=left; gamepad.right=right;
''' + wake + r'''
    pad_tick();
    direction=-2;
    handle_mouse_scroll();
    return direction;
}
/* The engine takes a mouse position only from motion the interface lets through. */
static void input(int type, float xrel, int x, int y)
{
    SDL_Event event={.type=type,.motion={(float)x,(float)y,xrel,0},.key={SDL_SCANCODE_A}};
    if(!handle_event(&event) && type==SDL_EVENT_MOUSE_MOTION)engine_mouse=(TigMouseState){x,y};
}
static void push_pointer_left(void)
{
    for(int i=0;i<200;i++) frame(0,-1);
    assert(engine_mouse.x==0 && frame(0,-1)==SCROLL_DIRECTION_LEFT);
}
int main(void)
{
    /* A plain mouse at an edge pans, with no controller in use. */
    assert(frame(0,0)==-1);
    engine_mouse.x=0; assert(frame(0,0)==SCROLL_DIRECTION_LEFT);
    engine_mouse.x=799; assert(frame(0,0)==SCROLL_DIRECTION_RIGHT);

    /* A question over the world has its lit answer and no pointer beside it. */
    asking_world=true;
    for(int i=0;i<30;i++) frame(0,-1);
    assert(!pad_cursor_mode && mouse_x==800);
    asking_world=false;

    /* The visible right-stick pointer pans, also while the stick rests. */
    push_pointer_left();
    assert(frame(0,0)==SCROLL_DIRECTION_LEFT);

    /* Walking hides the pointer. Its old position must not pan, then or later. */
    for(int i=0;i<30;i++) assert(frame(1,0)==-1);
    for(int i=0;i<30;i++) assert(frame(0,0)==-1);
    assert(engine_mouse.x==0);

    /* A key press does not move the pointer, so it stays ignored. */
    input(SDL_EVENT_KEY_DOWN,0,0,0);
    assert(!gamepad.active && frame(0,0)==-1);

    /* The right stick takes the pointer back. */
    assert(frame(0,-1)==SCROLL_DIRECTION_LEFT);

    /* So does a real mouse movement along the edge. */
    assert(frame(1,0)==-1);
    input(SDL_EVENT_MOUSE_MOTION,-5,0,engine_mouse.y+5);
    assert(!gamepad.active && frame(0,0)==SCROLL_DIRECTION_LEFT);

    /* Any motion counts, also one that ends on the pointer's own pixel or only
     * jitters after another device took over. */
    push_pointer_left(); assert(frame(1,0)==-1);
    input(SDL_EVENT_MOUSE_MOTION,-5,engine_mouse.x,engine_mouse.y);
    assert(!gamepad.active && frame(0,0)==SCROLL_DIRECTION_LEFT);
    push_pointer_left(); assert(frame(1,0)==-1);
    input(SDL_EVENT_KEY_DOWN,0,0,0); assert(frame(0,0)==-1);
    input(SDL_EVENT_MOUSE_MOTION,1,engine_mouse.x,engine_mouse.y);
    assert(frame(0,0)==SCROLL_DIRECTION_LEFT);

    /* Jitter that leaves the controller in use does not release a hidden pointer. */
    push_pointer_left(); assert(frame(1,0)==-1);
    input(SDL_EVENT_MOUSE_MOTION,1,engine_mouse.x,engine_mouse.y);
    assert(gamepad.active && frame(1,0)==-1);
    input(SDL_EVENT_KEY_DOWN,0,0,0); assert(frame(0,0)==-1);

    /* Motion the interface keeps for itself does not reach the engine's position. */
    ui_consumes=true; input(SDL_EVENT_MOUSE_MOTION,-5,400,250); ui_consumes=false;
    assert(engine_mouse.x==0 && frame(0,0)==-1);

    /* A visible pointer at the edge, then a key, a click or a lost controller. */
    const int leave[]={SDL_EVENT_KEY_DOWN,SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_GAMEPAD_REMOVED};
    for(int i=0;i<3;i++) {
        push_pointer_left();
        input(leave[i],0,0,0);
        assert(!gamepad.active && pad_cursor_mode);
        for(int n=0;n<30;n++) assert(frame(0,0)==-1);
        input(SDL_EVENT_MOUSE_MOTION,5,0,300);
        assert(frame(0,0)==SCROLL_DIRECTION_LEFT);
    }

    /* The same when the camera was following, so its handler stopped early. */
    push_pointer_left();
    input(SDL_EVENT_MOUSE_MOTION,5,400,250); assert(frame(0,0)==-1);
    follow=true;
    for(int i=0;i<200;i++) assert(frame(0,-1)==-1);
    input(SDL_EVENT_KEY_DOWN,0,0,0); follow=false;
    assert(engine_mouse.x==0 && frame(0,0)==-1);

    /* In dialogue the stick moves the pointer on that screen, not in the world. */
    push_pointer_left(); assert(frame(1,0)==-1);
    panel=4;
    for(int i=0;i<30;i++) assert(frame(0,1)==-1);
    assert(pad_cursor_mode && engine_mouse.x==0);
    input(SDL_EVENT_MOUSE_MOTION,5,0,300); assert(frame(0,0)==SCROLL_DIRECTION_LEFT);
    panel=0;

    /* The open wheel hides the pointer. Closing it brings the pointer back. */
    push_pointer_left();
    pad_radial=true; for(int i=0;i<30;i++) assert(frame(0,0)==-1);
    pad_radial=false; assert(frame(0,0)==SCROLL_DIRECTION_LEFT);

    /* Aiming and tactical combat keep the pointer while the left stick moves. */
    push_pointer_left();
    aiming=true; assert(frame(1,0)==SCROLL_DIRECTION_LEFT); aiming=false;
    tactical=true; assert(frame(1,0)==SCROLL_DIRECTION_LEFT); tactical=false;

    /* The Classic interface always shows its cursor. */
    assert(frame(1,0)==-1);
    enabled=false; assert(frame(0,0)==SCROLL_DIRECTION_LEFT); enabled=true;
    puts("PASS: hidden and abandoned controller pointer, dialogue, wheel, right stick, mouse, aiming, tactical and Classic edge panning");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-edge-pan-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    "test.c", "-lm", "-o", "test"], cwd=path, check=True)
    subprocess.run(["./test"], cwd=path, check=True)
