#!/usr/bin/env python3
"""A question over the world: only a plain yes dismisses a familiar, everything else keeps it."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = (root / "source/src/ui/modern_ui.c").read_text(encoding="utf-8")
question = (root / "source/src/ui/modern_question.inc").read_text(encoding="utf-8")
party = (root / "source/src/ui/modern_party.inc").read_text(encoding="utf-8")
pad = (root / "source/src/ui/modern_gamepad_ui.inc").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}\n", start) + 3]


# Nothing of the interface behind a question sees an event, and a controller answers it
# through the same actions.
events = function(ui, "static bool handle_ui_event(SDL_Event* event)")
assert events.split("{\n", 1)[1].lstrip().startswith("if(asking_world)return question_event(event);")
cancel = function(pad, "static void pad_cancel(void)")
assert cancel.split("{\n", 1)[1].lstrip().startswith("if(asking_world){pending_action=451;return;}")
assert "asking_world" in function(pad, "static bool pad_modal(void)")
# The stick that moves a pointer makes no second choice beside the lit one.
pointer = pad[:pad.index("pad_cursor_mode=true;pad_target=0;\n        mouse_x=SDL_clamp(")].rstrip().splitlines()[-1]
assert "!asking_world" in pointer, pointer
# The system's own box stops the whole program; it is not used while the game runs.
assert "SDL_ShowMessageBox" not in party
start = party.index("    if(action==1948){")
dismiss = party[start:party.index("\n    }\n", start) + 7]
assert dismiss.index('tr("Garder","Keep")') < dismiss.index('tr("Renvoyer","Dismiss")')

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum { SDL_EVENT_KEY_DOWN = 1, SDL_EVENT_KEY_UP, SDL_EVENT_TEXT_INPUT, SDL_EVENT_MOUSE_MOTION, SDL_EVENT_MOUSE_WHEEL,
    SDL_EVENT_MOUSE_BUTTON_DOWN, SDL_EVENT_MOUSE_BUTTON_UP, SDL_EVENT_WINDOW_FOCUS_LOST };
enum { SDL_BUTTON_LEFT = 1, SDL_BUTTON_MIDDLE, SDL_BUTTON_RIGHT };
enum { SDL_SCANCODE_A = 4, SDL_SCANCODE_Y = 28, SDL_SCANCODE_RETURN = 40, SDL_SCANCODE_ESCAPE, SDL_SCANCODE_TAB = 43, SDL_SCANCODE_SPACE,
    SDL_SCANCODE_RIGHT = 79, SDL_SCANCODE_LEFT, SDL_SCANCODE_KP_ENTER = 88, SDL_SCANCODE_LALT = 226, SDL_KMOD_ALT = 0x300 };
enum { TIG_OK, TIG_EMPTY, TIG_MESSAGE_QUIT, TIG_MESSAGE_REDRAW };
typedef struct { int type; struct { int scancode; bool repeat; int mod; } key; struct { int button; bool down; float x, y; } button; } SDL_Event;
typedef struct { int type; } TigMessage;
static int window, canvas_w = 1600, canvas_h = 900, pressed_action = -1, pending_action = -1, button_count, confirmation_choice, pings;
static bool click_captured, asking_world, quit, passed_on, familiar = true, goes_away;
static int dismissed, grouped;
static const SDL_Event* script;
static bool keys[512], highlighted;
static const bool* SDL_GetKeyboardState(int* count) { assert(!count); return keys; }
static void object_highlight_mode_set(bool on) { highlighted = on; }
static const char* said[4];
static void SDL_GetWindowSize(int w, int* x, int* y) { (void)w; *x = 800; *y = 450; }
/* Keep lies at the left, the other answer at the right. */
static int hit(float x, float y) { return y < 480 || y > 530 ? -1 : x > 530 && x < 790 ? 451 : x > 806 && x < 1066 ? 450 : -1; }
static bool question_event(const SDL_Event* event);
static void tig_ping(void)
{
    assert(asking_world && ++pings < 50);
    if (script->type) assert(question_event(script++));
    if (goes_away) familiar = false;
}
static void pad_ui_tick(void) { }
static int tig_message_dequeue(TigMessage* m) { if (!quit) return TIG_EMPTY; quit = false; m->type = TIG_MESSAGE_QUIT; return TIG_OK; }
static void tig_message_enqueue(TigMessage* m) { assert(m->type == TIG_MESSAGE_QUIT && !passed_on); passed_on = true; }
static void gamelib_redraw(void) { }
static void tig_window_display(void) { }
static void SDL_Delay(int ms) { (void)ms; }
static const char* tr(const char* french, const char* english) { (void)french; return english; }
static bool party_can_dismiss(int64_t obj) { return obj == 7 && familiar; }
static bool modern_party_set_grouped(int64_t obj, bool on) { assert(obj == 7 && on); return grouped++, true; }
static void critter_dismiss_familiar(int64_t obj) { assert(obj == 7 && grouped == dismissed + 1); dismissed++; }
static int64_t party_action_obj = 7;
/* A controller has its own list of what can be chosen: here both answers. */
static struct { int action; } pad_focus_nodes[2] = { { 451 }, { 450 } };
static int pad_focus_count = 2, pad_focus_index, pad_draw_context;
static bool controller;
static int pad_screen(void) { return 313; }
static bool pad_focus_shown(void) { return controller; }
""" + function(ui, "static bool confirmation_wait(void)") + question[:question.index("static void draw_world_question(void)")] + r"""
static bool party_action(int action)
{
""" + dismiss + r"""
    return false;
}
#define PRESS(k) { .type = SDL_EVENT_KEY_DOWN, .key = { SDL_SCANCODE_##k, false, 0 } }
#define KEY(k) PRESS(k), { .type = SDL_EVENT_KEY_UP, .key = { SDL_SCANCODE_##k, false, 0 } }
#define HELD(k) { .type = SDL_EVENT_KEY_DOWN, .key = { SDL_SCANCODE_##k, true, 0 } }
#define DOWN(b, x) { .type = SDL_EVENT_MOUSE_BUTTON_DOWN, .button = { b, true, x, 250 } }
#define UP(b, x) { .type = SDL_EVENT_MOUSE_BUTTON_UP, .button = { b, false, x, 250 } }
/* Both answers, in pixels of a window of half the size of the canvas. */
enum { KEEP = 300, ACT = 450, WOOD = 400 };
static bool ask(const SDL_Event* events)
{
    int before = dismissed;
    script = events;
    pings = 0;
    familiar = true;
    pressed_action = 450; /* what was pressed before must not answer */
    pending_action = 450;
    assert(party_action(1948));
    assert(!asking_world && pending_action == -1 && !button_count && !script->type);
    said[0] = question.title; said[1] = question.text; said[2] = question.keep; said[3] = question.act;
    goes_away = false;
    return dismissed > before;
}
#define ASK(...) ask((const SDL_Event[]) { __VA_ARGS__, { .type = 0 } })
int main(void)
{
    /* Enter and Space give the answer with the ring, which is on the harmless one. */
    assert(!ASK(PRESS(RETURN)));
    assert(!ASK(PRESS(SPACE)));
    assert(!ASK(PRESS(ESCAPE)));
    assert(!strcmp(said[2], "Keep") && !strcmp(said[3], "Dismiss") && *said[0] && *said[1]);
    /* The ring has to be moved first. It starts on the harmless answer every time. */
    assert(ASK(KEY(RIGHT), PRESS(RETURN)));
    assert(!ASK(PRESS(KP_ENTER)));
    assert(ASK(KEY(TAB), PRESS(SPACE)));
    assert(!ASK(KEY(TAB), KEY(TAB), PRESS(SPACE)));
    assert(!ASK(KEY(RIGHT), KEY(LEFT), PRESS(RETURN)));
    assert(!ASK(KEY(RIGHT), PRESS(ESCAPE)));
    /* A key that was held when the question came does not answer it, nor does any other. */
    assert(!ASK(KEY(RIGHT), HELD(RETURN), HELD(SPACE), KEY(Y), KEY(A), { .type = SDL_EVENT_TEXT_INPUT }, PRESS(ESCAPE)));
    /* A click is a press and a release on the same answer with the left button. */
    assert(ASK(DOWN(SDL_BUTTON_LEFT, ACT), UP(SDL_BUTTON_LEFT, ACT)));
    assert(!ASK(DOWN(SDL_BUTTON_LEFT, KEEP), UP(SDL_BUTTON_LEFT, KEEP)));
    assert(!ASK(UP(SDL_BUTTON_LEFT, ACT), DOWN(SDL_BUTTON_LEFT, ACT), UP(SDL_BUTTON_LEFT, WOOD), DOWN(SDL_BUTTON_LEFT, WOOD), UP(SDL_BUTTON_LEFT, ACT),
        DOWN(SDL_BUTTON_RIGHT, ACT), UP(SDL_BUTTON_RIGHT, ACT), DOWN(SDL_BUTTON_LEFT, ACT), UP(SDL_BUTTON_LEFT, KEEP), { .type = SDL_EVENT_MOUSE_WHEEL },
        { .type = SDL_EVENT_MOUSE_MOTION, .button = { 0, false, ACT, 250 } }, PRESS(RETURN)));
    /* Answered by a key with the button down: the release that follows is not for the world. */
    assert(!ASK(DOWN(SDL_BUTTON_LEFT, ACT), PRESS(ESCAPE)) && click_captured);
    click_captured = false;
    assert(!ASK(DOWN(SDL_BUTTON_RIGHT, WOOD), PRESS(ESCAPE)) && click_captured);
    assert(!ASK(DOWN(SDL_BUTTON_RIGHT, WOOD), UP(SDL_BUTTON_RIGHT, WOOD), PRESS(ESCAPE)) && !click_captured);
    /* Another window is called, and the key that lights up the world is let go or still held. */
    assert(!ASK({ .type = SDL_EVENT_KEY_DOWN, .key = { SDL_SCANCODE_TAB, false, SDL_KMOD_ALT } }, PRESS(RETURN)));
    highlighted = true;
    assert(!ASK(PRESS(ESCAPE)) && !highlighted);
    highlighted = keys[SDL_SCANCODE_LALT] = true;
    assert(!ASK(PRESS(ESCAPE)) && highlighted);
    /* One ring for all. The list of the last window says nothing about this one. */
    question.focus = 451;
    controller = true;
    pad_focus_index = 1;
    question_ring();
    assert(question.focus == 451);
    /* The controller lays it on the other answer, a touch of the mouse leaves it there. */
    pad_draw_context = 313;
    question_ring();
    assert(question.focus == 450);
    controller = false;
    question_ring();
    assert(question.focus == 450 && pad_focus_nodes[pad_focus_index].action == 450);
    /* The keyboard brings it back, and the controller takes it over there. */
    SDL_Event left = PRESS(LEFT);
    assert(question_event(&left));
    question_ring();
    controller = true;
    question_ring();
    assert(question.focus == 451 && pad_focus_nodes[pad_focus_index].action == 451);
    controller = false;
    /* Closing the game keeps the familiar, and one that is gone meanwhile is not sent away. */
    quit = true;
    assert(!ask((const SDL_Event[]) { { .type = 0 } }) && !quit && passed_on); /* and the game does close */
    goes_away = true;
    assert(!ASK(DOWN(SDL_BUTTON_LEFT, ACT), UP(SDL_BUTTON_LEFT, ACT)));
    /* What concerns the window itself goes on to the engine. */
    SDL_Event lost = { .type = SDL_EVENT_WINDOW_FOCUS_LOST };
    assert(!question_event(&lost));
    /* Nobody is asked about a companion that cannot be sent away. */
    familiar = false;
    script = (const SDL_Event[]) { { .type = 0 } };
    pings = 0;
    assert(party_action(1948) && !pings);
    assert(dismissed == 3 && grouped == 3);
    puts("PASS: a familiar leaves only after a plain yes by mouse or keyboard");
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-question-") as folder:
    source = Path(folder) / "test.c"
    source.write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror", str(source), "-o", str(source.with_suffix(""))], check=True)
    subprocess.run([str(source.with_suffix(""))], check=True)
