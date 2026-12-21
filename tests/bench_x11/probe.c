// Asset-free fixture: no target parameter, no input on the host desktop.
#include "bench_x11.c"
#include <stdio.h>
#include <stdlib.h>

#define CHECK(expr)                                                      \
    do {                                                                 \
        if (!(expr)) {                                                   \
            fprintf(stderr, "failed: %s (%s)\n", #expr, SDL_GetError()); \
            exit(1);                                                     \
        }                                                                \
    } while (0)

enum { MM_WINDOW_MAINMENU = 1 };
static bool tutorial_invite = true;
static bool expert_invite, confirming_menu, tutorial_choosing;
static int startup_key_choice = -1;
static int pending_action = -1;
static void tutorial_choose_controls(void) { abort(); }
static bool tutorial_save_marker(const char* marker)
{
    (void)marker;
    abort();
}
#include "welcome.inc"

static void unit(void)
{
    SDL_Event key = { .key = { .type = SDL_EVENT_KEY_DOWN, .scancode = SDL_SCANCODE_ESCAPE } };
    confirming_menu = true;
    CHECK(!welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == -1);
    confirming_menu = false;
    tutorial_choosing = true;
    CHECK(!welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == -1);
    tutorial_choosing = false;
    CHECK(!welcome_key(0, &key) && pending_action == -1);
    tutorial_invite = false;
    CHECK(!welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == -1);
    expert_invite = true;
    CHECK(welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == 683);
    expert_invite = false;
    tutorial_invite = true;
    pending_action = -1;
    key.key.repeat = true;
    CHECK(welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == -1);
    key.key.repeat = false;
    CHECK(welcome_key(MM_WINDOW_MAINMENU, &key) && pending_action == 681);
    CHECK(welcome_tick(MM_WINDOW_MAINMENU) && !tutorial_invite);

    // Exercise the production callback without any X server.
    int first, second;
    bench_x11_window = 10;
    bench_x11_escape_code = 9;
    XEvent event = { .xkey = { .type = KeyPress, .window = 10, .display = (Display*)&first, .keycode = 9, .state = 4, .serial = 71, .send_event = True } };
    CHECK(observe_escape(&second, &event));
    event.type = KeyRelease;
    CHECK(observe_escape(&first, &event));
    event.type = KeyPress;
    event.xkey.keycode = 40;
    CHECK(observe_escape(&first, &event));
    CHECK(!bench_x11_count && !bench_x11_other_count && !bench_x11_last_ns);
    event.xkey.keycode = 9;
    event.xkey.window = 11;
    CHECK(observe_escape(&first, &event));
    CHECK(!bench_x11_count && bench_x11_other_count == 1 && !bench_x11_last_window);
    event.xkey.window = 10;
    XEvent before = event;
    CHECK(observe_escape(&first, &event));
    CHECK(!SDL_memcmp(&event, &before, sizeof(event)));
    CHECK(bench_x11_count == 1 && bench_x11_last_state == 4 && bench_x11_last_serial == 71);
    bench_x11_window = 0;
    CHECK(SDL_SetHintWithPriority(SDL_HINT_VIDEO_DRIVER, "dummy", SDL_HINT_OVERRIDE));
    CHECK(SDL_Init(SDL_INIT_VIDEO));
    SDL_Window* window = SDL_CreateWindow("dummy", 64, 64, 0);
    CHECK(window && SDL_setenv_unsafe("ARC_BENCH_X11_ESCAPE", "1", 1) == 0);
    bench_x11_start(window);
    CHECK(!bench_x11_window);
    SDL_DestroyWindow(window);
    SDL_Quit();
    puts("{\"callback\":\"pass\",\"non_x11\":\"disabled\"}");
}

static int logged;
static void SDLCALL count_down(void* data, int category, SDL_LogPriority priority, const char* text)
{
    (void)data;
    (void)category;
    (void)priority;
    if (SDL_strstr(text, "SDL EVENT: SDL_EVENT_KEY_DOWN ") && SDL_strstr(text, "scancode=41 keycode=27 ")) ++logged;
}

// The destination is always the fixture's own XID. No propagation, no XTEST.
static bool send_pair(Display* display, Window owned, Window expected)
{
    if (!owned || owned != expected) return false;
    XEvent event = { .xkey = { .type = KeyPress, .display = display, .window = owned, .root = DefaultRootWindow(display), .same_screen = True, .keycode = XKeysymToKeycode(display, XK_Escape) } };
    CHECK(event.xkey.keycode);
    CHECK(XSendEvent(display, owned, False, KeyPressMask, &event));
    event.type = KeyRelease;
    CHECK(XSendEvent(display, owned, False, KeyReleaseMask, &event));
    XSync(display, False);
    return true;
}

static void xvfb(void)
{
    CHECK(SDL_SetHintWithPriority(SDL_HINT_VIDEO_DRIVER, "x11", SDL_HINT_OVERRIDE));
    CHECK(SDL_SetHintWithPriority(SDL_HINT_EVENT_LOGGING, "1", SDL_HINT_OVERRIDE));
    SDL_SetLogOutputFunction(count_down, NULL);
    CHECK(SDL_Init(SDL_INIT_VIDEO));
    SDL_Window* window = SDL_CreateWindow("fixture", 320, 240, 0);
    CHECK(window);
    SDL_PropertiesID props = SDL_GetWindowProperties(window);
    Display* display = SDL_GetPointerProperty(props, SDL_PROP_WINDOW_X11_DISPLAY_POINTER, NULL);
    Window target = SDL_GetNumberProperty(props, SDL_PROP_WINDOW_X11_WINDOW_NUMBER, 0);
    CHECK(display && target);
    CHECK(SDL_unsetenv_unsafe("ARC_BENCH_X11_ESCAPE") == 0);
    bench_x11_start(window);
    CHECK(!bench_x11_window);
    CHECK(SDL_setenv_unsafe("ARC_BENCH_X11_ESCAPE", "1", 1) == 0);
    bench_x11_start(window);
    CHECK(bench_x11_window == target && bench_x11_escape_code == XKeysymToKeycode(display, XK_Escape));
    Window child = XCreateSimpleWindow(display, target, 0, 0, 1, 1, 0, 0, 0);
    CHECK(child && child != target);
    XSelectInput(display, child, KeyPressMask | KeyReleaseMask);
    CHECK(!send_pair(display, target, child));
    CHECK(send_pair(display, child, child));
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        CHECK(event.type != SDL_EVENT_KEY_DOWN);
    }
    CHECK(bench_x11_count == 0 && bench_x11_other_count == 1 && !bench_x11_last_window && !logged);
    XDestroyWindow(display, child);
    CHECK(SDL_GetKeyboardFocus() == window);

    Uint64 start = SDL_GetTicksNS();
    CHECK(send_pair(display, target, bench_x11_window));
    int down = 0, up = 0;
    while (SDL_PollEvent(&event)) {
        if (event.type != SDL_EVENT_KEY_DOWN && event.type != SDL_EVENT_KEY_UP) continue;
        CHECK(event.key.windowID == SDL_GetWindowID(window) && !event.key.repeat);
        CHECK(event.key.scancode == SDL_SCANCODE_ESCAPE && event.key.key == SDLK_ESCAPE);
        CHECK(welcome_key(MM_WINDOW_MAINMENU, &event));
        if (event.type == SDL_EVENT_KEY_DOWN) {
            CHECK(bench_x11_last_ns >= start && bench_x11_last_ns <= event.key.timestamp);
            ++down;
        } else {
            ++up;
        }
    }
    CHECK(down == 1 && up == 1 && logged == 1);
    CHECK(bench_x11_count == 1 && bench_x11_last_window == target && bench_x11_other_count == 1);
    CHECK(bench_x11_last_code == bench_x11_escape_code && bench_x11_last_state == 0);
    CHECK(bench_x11_last_sent == 1 && bench_x11_last_serial);
    CHECK(tutorial_invite && pending_action == 681);
    CHECK(welcome_tick(MM_WINDOW_MAINMENU) && !tutorial_invite);
    bench_x11_stop();
    CHECK(!bench_x11_window);
    SDL_DestroyWindow(window);
    SDL_Quit();
    puts("{\"own\":1,\"other\":1,\"mismatch_sent\":0,\"logged_down\":1,\"welcome_branch\":\"dismissed\"}");
}

int main(int argc, char** argv)
{
    if (argc == 1)
        unit();
    else if (argc == 2 && !SDL_strcmp(argv[1], "--private-xvfb"))
        xvfb();
    else
        return 2;
    return 0;
}
