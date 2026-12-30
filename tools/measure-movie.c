/* Measure real playback of an installed replacement movie: picture lateness,
 * missed pictures and sound against picture. Uses the production player, the
 * real window, vertical sync and audio device, and needs no game data.
 *
 *   cd ISOLATED_DIR   # holds modern-ui/hd-movies/...
 *   measure-movie NAME.bik [DISPLAY] [WIDTHxHEIGHT]
 *
 * DISPLAY counts from 0. Without a size the window is full screen. Sound is
 * muted after the device queue, so timing is unchanged. One JSON line goes to
 * stdout, the player's own log to stderr. It never falls back to an original.
 *
 * Exit 0, "measured": played to its end on the requested display, at the
 * requested size, with vertical sync, all read back before and after playback.
 * Exit 1, "failed": no window, or the replacement was not played to its end.
 * Exit 2: wrong arguments. Exit 3, "inconclusive": the screen was not as
 * requested or could not be read; "reason" says why and no timing is given.
 * Native Wayland refuses to place a window, so use X11 or Xwayland. */
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <tig/bench_trace.h>
#include <tig/tig.h>

#include "ui/modern_movie.h"
#include "ui/modern_ui.h"

/* Standalone timing probe has no campaign or subtitle handoff. */
#include "../tests/movie_test_subtitles.inc"

enum { FRAME_CAPACITY = 36000 };

static double presented[FRAME_CAPACITY], skews[FRAME_CAPACITY], idles[FRAME_CAPACITY];
static int frame_count, skew_count, underruns, resyncs;
static SDL_Window* window;
static SDL_Renderer* renderer;
static SDL_AudioStream* stream;
/* All prepared movies run at 30 frames per second. */
static const double nominal_frame = 1.0 / 30;
static double byte_rate, put_bytes, first_sound;
static Uint64 idle, present_started;

static double seconds(void)
{
    return SDL_GetTicksNS() / 1e9;
}

static SDL_AudioStream* measured_open(SDL_AudioDeviceID device, const SDL_AudioSpec* spec,
    SDL_AudioStreamCallback callback, void* data)
{
    stream = SDL_OpenAudioDeviceStream(device, spec, callback, data);
    if (stream) {
        SDL_SetAudioStreamGain(stream, 0.0f);
        byte_rate = (double)spec->freq * SDL_AUDIO_FRAMESIZE(*spec);
        first_sound = frame_count;
    }
    return stream;
}

static bool measured_put(SDL_AudioStream* target, const void* data, int bytes)
{
    if (frame_count && put_bytes > 0 && SDL_GetAudioStreamQueued(target) == 0)
        underruns++;
    put_bytes += bytes;
    return SDL_PutAudioStreamData(target, data, bytes);
}

/* Work is the time between two pictures less the player's waits in SDL_Delay and
 * the present call, which blocks for the display. */
static void measured_delay(Uint32 ms)
{
    Uint64 start = SDL_GetTicksNS();
    SDL_Delay(ms);
    idle += SDL_GetTicksNS() - start;
}

static bool measured_present(bool ok)
{
    assert(frame_count < FRAME_CAPACITY);
    idle += SDL_GetTicksNS() - present_started;
    presented[frame_count] = seconds();
    idles[frame_count] = idle / 1e9;
    idle = 0;
    frame_count++;
    return ok;
}

/* Called when a picture is due: its media time less the sound already taken by
 * the device, whose own buffer is not visible here. Negative: picture behind. */
static void measure_skew(void)
{
    if (!stream || !byte_rate || !frame_count)
        return;
    int queued = SDL_GetAudioStreamQueued(stream);
    if (queued >= 0)
        skews[skew_count++] = (frame_count - first_sound) * nominal_frame - (put_bytes - queued) / byte_rate;
}

#undef BENCH_PRESENT
#define BENCH_PRESENT(path, call) \
    ((path) == BENCH_PATH_MOVIE ? (measure_skew(), present_started = SDL_GetTicksNS(), measured_present(call)) : (call))
#define SDL_OpenAudioDeviceStream measured_open
#define SDL_PutAudioStreamData measured_put
#define SDL_Delay measured_delay
#include "../source/src/ui/modern_movie.c"
#undef SDL_Delay
#undef SDL_PutAudioStreamData
#undef SDL_OpenAudioDeviceStream

bool modern_tutorial_skip_movie(const char* path)
{
    (void)path;
    return false;
}

void modern_ui_gamepad_barrier(void) { }
void modern_pad_init(ModernPadState* pad) { (void)pad; }
void modern_pad_exit(ModernPadState* pad) { (void)pad; }
bool modern_pad_event(ModernPadState* pad, const SDL_Event* event)
{
    (void)pad;
    (void)event;
    return false;
}
void tig_message_set_movie_input(void (*observe)(void*, const SDL_Event*), void* context)
{
    (void)observe;
    (void)context;
}

Uint32 modern_pad_movie_skip(ModernPadState* pad, bool focus)
{
    (void)pad;
    (void)focus;
    return false;
}

void modern_pad_log(const char* event, int context, int action)
{
    (void)event;
    (void)context;
    (void)action;
}

/* Only what the player asks of the game library. Input is ignored. */
static int (*player)(const char*, TigMovieFlags, int);

void tig_movie_set_player(int (*callback)(const char*, TigMovieFlags, int))
{
    player = callback;
}

int tig_video_renderer_get(SDL_Renderer** target)
{
    *target = renderer;
    return TIG_OK;
}

void tig_video_apply_gamma(SDL_Renderer* target)
{
    (void)target;
}

int tig_video_fade(tig_color_t color, int steps, float duration, TigFadeFlags flags)
{
    (void)color;
    (void)steps;
    (void)duration;
    (void)flags;
    return TIG_OK;
}

void tig_ping(void)
{
    SDL_PumpEvents();
    SDL_FlushEvents(SDL_EVENT_FIRST, SDL_EVENT_LAST);
}

int tig_message_dequeue(TigMessage* message)
{
    (void)message;
    return TIG_ERR_GENERIC;
}

int tig_message_post_quit(int status)
{
    (void)status;
    return TIG_OK;
}

bool tig_kb_is_key_pressed(SDL_Scancode code)
{
    (void)code;
    return false;
}

void tig_window_invalidate_rect(TigRect* rect)
{
    (void)rect;
}

static void log_message(void* data, int category, SDL_LogPriority priority, const char* message)
{
    (void)data;
    (void)category;
    (void)priority;
    resyncs += strncmp(message, "Movie audio resync:", 19) == 0;
    fprintf(stderr, "%s\n", message);
}

static int ascending(const void* a, const void* b)
{
    double x = *(const double*)a, y = *(const double*)b;
    return (x > y) - (x < y);
}

static double percentile(double* values, int count, double part)
{
    qsort(values, count, sizeof(*values), ascending);
    return count ? values[(int)((count - 1) * part + 0.5)] * 1e3 : 0.0;
}

typedef struct Screen {
    int width, height, vsync;
    float refresh;
} Screen;

/* SDL accepts a vertical sync request that the driver refuses, paces pictures
 * with a timer instead and still reports it as on. Ask the driver itself. */
static const char* read_vsync(int* vsync)
{
    const char* name = SDL_GetRendererName(renderer);
    if (!SDL_GetRenderVSync(renderer, vsync) || !name)
        return "vsync_unknown";
    if (!strncmp(name, "opengl", 6)) {
        if (!SDL_GL_GetSwapInterval(vsync))
            return "vsync_unknown";
    } else if (strcmp(name, "vulkan") != 0) {
        /* Only the Vulkan renderer never needs the timer for an interval of 1. */
        return "vsync_unverified";
    }
    return *vsync == 1 ? NULL : "vsync_off";
}

/* Reads what the window really got. Returns NULL, or why it is not usable. */
static const char* read_screen(Screen* screen, SDL_DisplayID wanted, int width, int height)
{
    SDL_DisplayID actual = SDL_GetDisplayForWindow(window);
    if (!actual)
        return "display_unknown";
    if (actual != wanted)
        return "wrong_display";
    const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(actual);
    if (!mode)
        return "mode_unknown";
    screen->refresh = mode->refresh_rate;
    bool fullscreen = (SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) != 0;
    if (fullscreen != (width == 0))
        return "window_mode";
    if (!width) {
        SDL_Rect bounds;
        if (!SDL_GetDisplayBounds(actual, &bounds))
            return "display_size_unknown";
        width = bounds.w;
        height = bounds.h;
    }
    int points_width, points_height, pixels_width, pixels_height;
    if (!SDL_GetWindowSize(window, &points_width, &points_height)
        || !SDL_GetWindowSizeInPixels(window, &pixels_width, &pixels_height))
        return "window_size_unknown";
    if (points_width != width || points_height != height)
        return "window_size";
    if (!SDL_GetRenderOutputSize(renderer, &screen->width, &screen->height))
        return "output_size_unknown";
    if (screen->width != pixels_width || screen->height != pixels_height)
        return "output_size";
    return read_vsync(&screen->vsync);
}

static int inconclusive(const char* when, const char* reason, int wanted)
{
    fprintf(stderr, "Measurement inconclusive: %s playback: %s (%s)\n", when, reason, SDL_GetError());
    printf("{\"result\":\"inconclusive\",\"when\":\"%s\",\"reason\":\"%s\",\"requested_display\":%d}\n",
        when, reason, wanted);
    SDL_Quit();
    return 3;
}

int main(int argc, char** argv)
{
    if (argc < 2 || argc > 4) {
        fprintf(stderr, "usage: measure-movie NAME.bik [DISPLAY] [WIDTHxHEIGHT]\n");
        return 2;
    }
    char path[TIG_MAX_PATH];
    int width = 0, height = 0;
    if (!modern_media_path(MODERN_MEDIA_MOVIE, argv[1], 0, path, sizeof(path))
        || (argc == 4 && (sscanf(argv[3], "%dx%d", &width, &height) != 2 || width < 1 || height < 1))) {
        fprintf(stderr, "invalid movie name or size, or replacement movies are off here\n");
        return 2;
    }
    SDL_SetLogOutputFunction(log_message, NULL);
    /* The same window and renderer flags as the game's, without its data. */
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO)
        || !SDL_CreateWindowAndRenderer("measure-movie", 800, 600, SDL_WINDOW_HIGH_PIXEL_DENSITY, &window, &renderer)) {
        fprintf(stderr, "no window: %s\n", SDL_GetError());
        return 1;
    }
    int display_count = 0, wanted = argc > 2 ? SDL_atoi(argv[2]) : 0;
    SDL_DisplayID* displays = SDL_GetDisplays(&display_count);
    if (!displays || wanted < 0 || wanted >= display_count) {
        fprintf(stderr, "no such display: %d of %d\n", wanted, display_count);
        return 2;
    }
    SDL_DisplayID display = displays[wanted];
    SDL_free(displays);
    if (!SDL_SetRenderVSync(renderer, 1))
        return inconclusive("before", "vsync_request", wanted);
    if (!SDL_SetWindowPosition(window, SDL_WINDOWPOS_CENTERED_DISPLAY(display), SDL_WINDOWPOS_CENTERED_DISPLAY(display)))
        return inconclusive("before", "position_request", wanted);
    if (width ? !SDL_SetWindowSize(window, width, height) : !SDL_SetWindowFullscreen(window, true))
        return inconclusive("before", width ? "size_request" : "fullscreen_request", wanted);
    /* Let the window manager finish before timing starts. One wait may time
     * out while it is still working, so only the last one has to succeed. */
    bool settled = false;
    for (int i = 0; i < 20; i++) {
        settled = SDL_SyncWindow(window);
        SDL_PumpEvents();
        SDL_Delay(50);
    }
    if (!settled)
        return inconclusive("before", "window_not_settled", wanted);
    Screen screen, after;
    const char* problem = read_screen(&screen, display, width, height);
    if (problem)
        return inconclusive("before", problem, wanted);

    modern_movie_init();
    int result = modern_movie_prepare(path, 0) ? player(path, TIG_MOVIE_NO_FINAL_FLIP, 0) : TIG_ERR_IO;
    modern_movie_cancel();
    SDL_PumpEvents();
    problem = read_screen(&after, display, width, height);
    if (!problem && (after.refresh != screen.refresh || after.width != screen.width || after.height != screen.height))
        problem = "mode_changed";
    if (problem)
        return inconclusive("after", problem, wanted);

    int late = 0, missed = 0;
    double worst = 0, gap = 0;
    static double lateness[FRAME_CAPACITY], work[FRAME_CAPACITY];
    int count = 0;
    for (int i = 1; i < frame_count; i++) {
        double interval = presented[i] - presented[i - 1];
        double behind = presented[i] - presented[0] - i * nominal_frame;
        lateness[count] = behind;
        work[count++] = interval - idles[i];
        worst = SDL_max(worst, behind);
        gap = SDL_max(gap, interval);
        late += behind > nominal_frame;
        /* A picture that stayed up through most of the next one's slot. The
         * margin is above one display refresh, which alone moves a picture. */
        missed += interval >= 1.75 * nominal_frame;
    }
    double skew_min = 0, skew_max = 0;
    for (int i = 0; i < skew_count; i++) {
        skew_min = i ? SDL_min(skew_min, skews[i]) : skews[i];
        skew_max = i ? SDL_max(skew_max, skews[i]) : skews[i];
    }
    /* SDL gives 0 when the display does not state its rate. */
    char refresh[32] = "null";
    if (screen.refresh > 0)
        SDL_snprintf(refresh, sizeof(refresh), "%.2f", screen.refresh);
    printf("{\"result\":\"%s\",\"completed\":%s,\"frames\":%d,\"elapsed_ms\":%.1f,"
           "\"display\":%d,\"output\":\"%dx%d\",\"refresh_hz\":%s,"
           "\"renderer\":\"%s\",\"vsync\":%d,\"video_driver\":\"%s\",\"audio_driver\":\"%s\","
           "\"late_over_one_frame\":%d,\"missed_slots\":%d,\"worst_late_ms\":%.1f,\"longest_interval_ms\":%.1f,"
           "\"late_p50_ms\":%.1f,\"late_p99_ms\":%.1f,\"work_p50_ms\":%.1f,\"work_p99_ms\":%.1f,\"work_max_ms\":%.1f,"
           "\"sound\":%s,\"picture_minus_sound_min_ms\":%.1f,\"picture_minus_sound_max_ms\":%.1f,"
           "\"sound_underruns\":%d,\"resyncs\":%d}\n",
        result == TIG_OK ? "measured" : "failed", result == TIG_OK ? "true" : "false", frame_count,
        frame_count ? (presented[frame_count - 1] - presented[0]) * 1e3 : 0.0, wanted, screen.width, screen.height,
        refresh, SDL_GetRendererName(renderer), screen.vsync,
        SDL_GetCurrentVideoDriver(), SDL_GetCurrentAudioDriver() ? SDL_GetCurrentAudioDriver() : "none",
        late, missed, worst * 1e3, gap * 1e3, percentile(lateness, count, 0.5), percentile(lateness, count, 0.99),
        percentile(work, count, 0.5), percentile(work, count, 0.99), percentile(work, count, 1.0),
        byte_rate ? "true" : "false", skew_min * 1e3, skew_max * 1e3, underruns, resyncs);
    SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return result == TIG_OK ? 0 : 1;
}
