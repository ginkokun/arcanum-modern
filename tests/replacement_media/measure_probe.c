/* The real measurement tool with one screen operation made to fail or to
 * answer wrongly, named by MEASURE_FAULT. Needs no monitor and no game data. */
#include <SDL3/SDL.h>
#include <string.h>

static bool measure_fault(const char* name)
{
    const char* fault = SDL_getenv("MEASURE_FAULT");
    return fault && !strcmp(fault, name);
}

static bool played(void);

static bool probe_position(SDL_Window* window, int x, int y)
{
    return !measure_fault("position_request") && SDL_SetWindowPosition(window, x, y);
}

static bool probe_size(SDL_Window* window, int width, int height)
{
    if (measure_fault("size_request"))
        return false;
    /* A window manager may accept the request and apply something else. */
    return SDL_SetWindowSize(window, width, height - measure_fault("window_size"));
}

static bool probe_fullscreen(SDL_Window* window, bool on)
{
    if (measure_fault("fullscreen_request"))
        return false;
    return measure_fault("window_mode") || SDL_SetWindowFullscreen(window, on);
}

static bool probe_sync(SDL_Window* window)
{
    static int calls;
    if (measure_fault("slow_window_manager") && calls++ < 5)
        return false;
    return !measure_fault("window_not_settled") && SDL_SyncWindow(window);
}

static SDL_DisplayID probe_display(SDL_Window* window)
{
    SDL_DisplayID display = SDL_GetDisplayForWindow(window);
    if (measure_fault("display_unknown"))
        return 0;
    return display + (measure_fault("wrong_display") || (measure_fault("moved_while_playing") && played()));
}

static const SDL_DisplayMode* probe_mode(SDL_DisplayID display)
{
    static SDL_DisplayMode mode;
    const SDL_DisplayMode* actual = SDL_GetCurrentDisplayMode(display);
    if (!actual || measure_fault("mode_unknown"))
        return NULL;
    mode = *actual;
    if (measure_fault("known_refresh"))
        mode.refresh_rate = 59.94f;
    if (measure_fault("mode_changed"))
        mode.refresh_rate = played() ? 60.0f : 50.0f;
    return &mode;
}

static bool probe_output(SDL_Renderer* renderer, int* width, int* height)
{
    if (measure_fault("output_size_unknown"))
        return false;
    bool ok = SDL_GetRenderOutputSize(renderer, width, height);
    *width -= measure_fault("output_size");
    return ok;
}

static bool probe_set_vsync(SDL_Renderer* renderer, int vsync)
{
    return !measure_fault("vsync_request") && SDL_SetRenderVSync(renderer, vsync);
}

/* The dummy devices have no driver to ask, so stand in for an OpenGL one. */
static const char* probe_renderer_name(SDL_Renderer* renderer)
{
    return measure_fault("vsync_unverified") ? SDL_GetRendererName(renderer) : "opengles2";
}

static bool probe_swap_interval(int* interval)
{
    *interval = !measure_fault("vsync_off");
    return !measure_fault("vsync_unknown");
}

static bool probe_bounds(SDL_DisplayID display, SDL_Rect* bounds)
{
    return !measure_fault("display_size_unknown") && SDL_GetDisplayBounds(display, bounds);
}

static bool probe_pixels(SDL_Window* window, int* width, int* height)
{
    return !measure_fault("window_size_unknown") && SDL_GetWindowSizeInPixels(window, width, height);
}

#define SDL_SetWindowPosition probe_position
#define SDL_SetWindowSize probe_size
#define SDL_SetWindowFullscreen probe_fullscreen
#define SDL_SyncWindow probe_sync
#define SDL_GetDisplayForWindow probe_display
#define SDL_GetCurrentDisplayMode probe_mode
#define SDL_GetRenderOutputSize probe_output
#define SDL_SetRenderVSync probe_set_vsync
#define SDL_GetRendererName probe_renderer_name
#define SDL_GL_GetSwapInterval probe_swap_interval
#define SDL_GetDisplayBounds probe_bounds
#define SDL_GetWindowSizeInPixels probe_pixels
#include "../../tools/measure-movie.c"

static bool played(void)
{
    return frame_count > 0;
}
