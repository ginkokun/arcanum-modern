#include <SDL3/SDL.h>
#include <X11/Xlib.h>
#include <X11/keysym.h>

#include "bench_x11.h"

// Main-thread writer. The bench observer reads these fixed-width symbols
// externally. Publish the target last at setup and the hit count last per press.
volatile Uint64 bench_x11_window;
volatile Uint64 bench_x11_escape_code;
volatile Uint64 bench_x11_count;
volatile Uint64 bench_x11_other_count;
volatile Uint64 bench_x11_last_ns;
volatile Uint64 bench_x11_last_window;
volatile Uint64 bench_x11_last_code;
volatile Uint64 bench_x11_last_state;
volatile Uint64 bench_x11_last_sent;
volatile Uint64 bench_x11_last_serial;

static bool SDLCALL observe_escape(void* connection, XEvent* event)
{
    if (event->type != KeyPress || event->xkey.display != connection
        || event->xkey.keycode != bench_x11_escape_code) return true;

    if (event->xkey.window != bench_x11_window) {
        ++bench_x11_other_count;
        return true;
    }

    bench_x11_last_ns = SDL_GetTicksNS();
    bench_x11_last_window = event->xkey.window;
    bench_x11_last_code = event->xkey.keycode;
    bench_x11_last_state = event->xkey.state;
    bench_x11_last_sent = event->xkey.send_event != False;
    bench_x11_last_serial = event->xkey.serial;
    ++bench_x11_count;
    return true;
}

void bench_x11_start(SDL_Window* window)
{
    const char* request = SDL_getenv("ARC_BENCH_X11_ESCAPE");
    const char* driver = SDL_GetCurrentVideoDriver();
    if (!request || SDL_strcmp(request, "1") || !driver || SDL_strcmp(driver, "x11") || bench_x11_window) return;

    SDL_PropertiesID props = SDL_GetWindowProperties(window);
    Display* display = SDL_GetPointerProperty(props, SDL_PROP_WINDOW_X11_DISPLAY_POINTER, NULL);
    Sint64 target = SDL_GetNumberProperty(props, SDL_PROP_WINDOW_X11_WINDOW_NUMBER, 0);
    if (!display || target <= 0) return;

    // Match SDL's runtime SONAME; don't add a libX11 import to the package.
    SDL_SharedObject* lib = SDL_LoadObject("libX11.so.6");
    if (!lib) return;
    typedef KeyCode (*Lookup)(Display*, KeySym);
    Lookup lookup = (Lookup)SDL_LoadFunction(lib, "XKeysymToKeycode");
    KeyCode code = lookup ? lookup(display, XK_Escape) : 0;
    SDL_UnloadObject(lib);
    if (!code) return;

    bench_x11_count = bench_x11_other_count = 0;
    bench_x11_last_ns = bench_x11_last_window = bench_x11_last_code = 0;
    bench_x11_last_state = bench_x11_last_sent = bench_x11_last_serial = 0;
    bench_x11_escape_code = code;
    SDL_SetX11EventHook(observe_escape, display);
    bench_x11_window = (Uint64)target;
}

void bench_x11_stop(void)
{
    if (bench_x11_window) {
        SDL_SetX11EventHook(NULL, NULL);
        bench_x11_window = 0;
    }
}
