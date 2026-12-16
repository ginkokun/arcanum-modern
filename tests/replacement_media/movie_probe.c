/* Exercise the native player and pinned FFmpeg on strictly synthetic Bink.
 * TIG state, the original archive and time/skip stimuli are controlled stubs. */
#define _POSIX_C_SOURCE 200809L
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <unistd.h>
#endif

#include <SDL3/SDL.h>
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>

#include "game/gmovie.h"
#include "game/gsound.h"
#include "ui/modern_gamepad.h"
#include <tig/tig.h>

static SDL_Renderer* renderer;
static int (*native_player)(const char*, TigMovieFlags, int);
static const char* mode;
static Uint64 simulated_time;
static unsigned frames, fades, replacement_opens, stock_opens, original_starts, refusals;
static Uint64 opened_at, preflight_us;
static bool pending_skip, skip_sent;
static char reason[40];
static bool toggled_truncation;

static Uint64 probe_clock(void)
{
    simulated_time += SDL_NS_PER_MS;
    return simulated_time;
}

static void probe_delay(Uint32 ms)
{
    simulated_time += ms * SDL_NS_PER_MS;
}

static int probe_open(AVFormatContext** format, const char* path,
    const AVInputFormat* input, AVDictionary** options)
{
    if (strcmp(path, "synthetic-archive-start") == 0) {
        stock_opens++;
        assert(!input && !*format);
        return avformat_open_input(format, path, input, options);
    }
    replacement_opens++;
    opened_at = SDL_GetPerformanceCounter();
    assert(input && *format && (*format)->interrupt_callback.callback);
    if (strcmp(mode, "timeout") == 0) {
        simulated_time += 2 * SDL_NS_PER_SECOND;
        assert((*format)->interrupt_callback.callback((*format)->interrupt_callback.opaque));
        avformat_free_context(*format);
        *format = NULL;
        return AVERROR_EXIT;
    }
    return avformat_open_input(format, path, input, options);
}

static int probe_send_packet(AVCodecContext* codec, const AVPacket* packet)
{
    if (!frames && strcmp(mode, "first_frame_control") == 0)
        return AVERROR_INVALIDDATA;
    return avcodec_send_packet(codec, packet);
}

static int probe_read_frame(AVFormatContext* format, AVPacket* packet)
{
    if (!frames && strcmp(mode, "timeout_read") == 0) {
        simulated_time += 2 * SDL_NS_PER_SECOND;
        assert(format->interrupt_callback.callback(format->interrupt_callback.opaque));
        return AVERROR_EXIT;
    }
    if (frames && strcmp(mode, "read_error") == 0)
        return AVERROR(EIO);
    int status = av_read_frame(format, packet);
    if (status >= 0 && frames && strcmp(mode, "packet_flag") == 0)
        packet->flags |= AV_PKT_FLAG_CORRUPT;
    return status;
}

static int probe_seek(AVFormatContext* format, int stream, int64_t timestamp, int flags)
{
    int result = av_seek_frame(format, stream, timestamp, flags);
    if (result >= 0 && strcmp(mode, "replace_path") == 0) {
        // The pathname changes after validation, but playback uses the open input.
        assert(SDL_RenamePath("synthetic-second.bik", "modern-ui/hd-movies/Logo.bik"));
    }
    return result;
}

static bool probe_present(SDL_Renderer* target)
{
    assert(fades && target == renderer);
    frames++;
#ifndef _WIN32
    if (frames == 1 && strcmp(mode, "late_cut") == 0) {
        // Keep 60 complete packets. This test's packs exceed AVIO's read buffer.
        assert(truncate("modern-ui/hd-movies/Logo.bik", 48 + 120 * 4 + 60 * 32768) == 0);
        toggled_truncation = true;
    }
#endif
    return SDL_RenderPresent(target);
}

#define SDL_GetTicksNS probe_clock
#define SDL_Delay probe_delay
#define SDL_RenderPresent probe_present
#define avformat_open_input probe_open
#define av_read_frame probe_read_frame
#define av_seek_frame probe_seek
#define avcodec_send_packet probe_send_packet
#include "ui/modern_movie.c"
#undef avcodec_send_packet
#undef av_seek_frame
#undef av_read_frame
#undef avformat_open_input
#undef SDL_RenderPresent
#undef SDL_Delay
#undef SDL_GetTicksNS

bool modern_tutorial_skip_movie(const char* path)
{
    (void)path;
    return false;
}
void modern_pad_init(ModernPadState* pad) { (void)pad; }
void modern_pad_exit(ModernPadState* pad) { (void)pad; }
bool modern_pad_movie_skip(ModernPadState* pad, bool focus)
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
void modern_ui_gamepad_barrier(void) { }
bool tig_kb_is_key_pressed(SDL_Scancode code)
{
    (void)code;
    return false;
}
int tig_message_post_quit(int status)
{
    (void)status;
    assert(false);
    return -1;
}
void tig_window_invalidate_rect(TigRect* rect) { (void)rect; }

int tig_video_renderer_get(SDL_Renderer** target)
{
    *target = renderer;
    return TIG_OK;
}

void tig_movie_set_player(int (*player)(const char*, TigMovieFlags, int))
{
    native_player = player;
}

int tig_video_fade(tig_color_t color, int steps, float duration, TigFadeFlags flags)
{
    (void)color;
    (void)steps;
    (void)duration;
    (void)flags;
    if (!fades && opened_at)
        preflight_us = (SDL_GetPerformanceCounter() - opened_at) * 1000000 / SDL_GetPerformanceFrequency();
    fades++;
    return TIG_OK;
}

void tig_ping(void)
{
    if (!skip_sent && frames >= 1 && (strcmp(mode, "skip") == 0 || strcmp(mode, "measure") == 0)) {
        pending_skip = true;
        skip_sent = true;
    }
}

int tig_message_dequeue(TigMessage* message)
{
    if (!pending_skip)
        return -1;
    pending_skip = false;
    *message = (TigMessage) { 0 };
    message->type = TIG_MESSAGE_KEYBOARD;
    message->data.keyboard.pressed = 1;
    message->data.keyboard.scancode = SDL_SCANCODE_ESCAPE;
    return TIG_OK;
}

void gsound_lock(void) { }
void gsound_unlock(void) { }

bool tig_file_extract(const char* filename, char* path)
{
    assert(strcmp(filename, "movies\\Logo.bik") == 0);
    SDL_strlcpy(path, "synthetic-archive-start", TIG_MAX_PATH);
    return true;
}

int tig_movie_play(const char* path, TigMovieFlags flags, int track)
{
    if (strcmp(path, "synthetic-archive-start") == 0) {
        original_starts++;
        return strcmp(mode, "stock") == 0 ? native_player(path, flags, track) : TIG_OK;
    }
    assert(strcmp(path, "modern-ui/hd-movies/Logo.bik") == 0);
    return native_player(path, flags, track);
}

#include "replacement_movie_request.inc"

static void log_message(void* data, int category, SDL_LogPriority priority, const char* message)
{
    (void)data;
    (void)category;
    (void)priority;
    const char prefix[] = "Replacement movie refused: reason=";
    if (strncmp(message, prefix, sizeof(prefix) - 1) == 0) {
        refusals++;
        SDL_strlcpy(reason, message + sizeof(prefix) - 1, sizeof(reason));
    }
}

int main(int argc, char** argv)
{
    assert(argc == 2);
    mode = argv[1];
    av_log_set_level(AV_LOG_QUIET);
    SDL_SetLogOutputFunction(log_message, NULL);
    SDL_Surface* surface = SDL_CreateSurface(64, 64, SDL_PIXELFORMAT_RGBA32);
    renderer = SDL_CreateSoftwareRenderer(surface);
    assert(renderer);
    if (strcmp(mode, "renderer_cap") == 0) {
        assert(SDL_SetNumberProperty(SDL_GetRendererProperties(renderer),
            SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 8));
    }
    modern_movie_init();
    gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
    assert(original_starts <= 1 && replacement_opens <= 1 && refusals <= 1);
    printf("{\"replacement_opens\":%u,\"replacement_frames\":%u,\"fades\":%u,"
           "\"original_starts\":%u,\"original_frames\":%u,\"stock_opens\":%u,"
           "\"refusals\":%u,\"reason\":\"%s\",\"preflight_us\":%llu,"
           "\"skip\":%s,\"late_cut\":%s}\n",
        replacement_opens, stock_opens ? 0 : frames, fades, original_starts,
        stock_opens ? frames : 0, stock_opens, refusals, reason,
        (unsigned long long)preflight_us, skip_sent ? "true" : "false", toggled_truncation ? "true" : "false");
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
    return 0;
}
