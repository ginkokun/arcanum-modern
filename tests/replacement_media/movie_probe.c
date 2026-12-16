/* Exercise the native player and pinned FFmpeg on strictly synthetic Bink.
 * TIG state, the original archive and time/skip stimuli are controlled stubs. */
#define _POSIX_C_SOURCE 200809L
#undef NDEBUG
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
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
static SDL_ThreadID main_thread;
static SDL_AtomicInt entered, checked, first_reads, observation_delayed;
static int blocking_pipe[2];
static unsigned first_uploads, first_audio_blocks, audio_resumes, timeouts,
    busy_fallbacks;
static bool callback_cancelled;
static Uint64 timeout_us;
enum { BUSY_ATTEMPTS = 12 };

static Uint64 probe_clock(void)
{
    simulated_time += SDL_NS_PER_MS;
    return simulated_time;
}

static void probe_delay(Uint32 ms)
{
    simulated_time += ms * SDL_NS_PER_MS;
}

// A real blocking syscall ignores FFmpeg's cooperative callback. The sole
// writer is the test's main thread, after stock fallback has already begun.
static bool block_once(const char* operation)
{
    if (strcmp(mode, operation) || !SDL_CompareAndSwapAtomicInt(&entered, 0, 1))
        return false;
    char byte;
    assert(read(blocking_pipe[0], &byte, 1) == 1 && byte == 'x');
    return true;
}

static int probe_stat(const char* path, struct stat* info)
{
    assert(SDL_GetCurrentThreadID() != main_thread);
    SDL_AddAtomicInt(&checked, 1);
    if (block_once("blocked_stat") || block_once("blocked_shutdown")) {
        errno = ENOENT;
        return -1;
    }
    return stat(path, info);
}

static int probe_open(AVFormatContext** format, const char* path,
    const AVInputFormat* input, AVDictionary** options)
{
    if (strcmp(path, "synthetic-archive-start") == 0) {
        stock_opens++;
        assert(!input && !*format);
        return avformat_open_input(format, path, input, options);
    }
    assert(SDL_GetCurrentThreadID() != main_thread);
    replacement_opens++;
    opened_at = SDL_GetPerformanceCounter();
    assert(input && *format && (*format)->interrupt_callback.callback);
    while (!strcmp(mode, "late_observation") && !SDL_GetAtomicInt(&observation_delayed))
        SDL_DelayNS(SDL_NS_PER_MS);
    if (block_once("blocked_open")) {
        callback_cancelled = (*format)->interrupt_callback.callback(
            (*format)->interrupt_callback.opaque);
        avformat_free_context(*format);
        *format = NULL;
        return AVERROR_EXIT;
    }
    return avformat_open_input(format, path, input, options);
}

static void probe_close(AVFormatContext** format)
{
    if (*format && !strcmp(mode, "late_observation") && !SDL_GetAtomicInt(&entered)) {
        // A ready result missed by the main thread is still closed by the
        // worker; let AVIO cleanup block until after that main thread falls back.
        assert(SDL_GetCurrentThreadID() != main_thread);
        block_once("late_observation");
    }
    avformat_close_input(format);
}

static void probe_observer_delay(Uint64 interval)
{
    if (!strcmp(mode, "late_observation") && SDL_CompareAndSwapAtomicInt(&observation_delayed, 0, 1)) {
        SDL_DelayNS(2075 * SDL_NS_PER_MS);
        return;
    }
    SDL_DelayNS(interval);
}

static bool probe_audio_data(SDL_AudioStream* stream, const void* data,
    int bytes)
{
    if (!frames && !stock_opens) {
        assert(SDL_GetCurrentThreadID() == main_thread && !fades && bytes > 0);
        first_audio_blocks++;
    }
    return SDL_PutAudioStreamData(stream, data, bytes);
}

static bool probe_audio_resume(SDL_AudioStream* stream)
{
    if (!strcmp(mode, "audio_first")) {
        assert(frames == 1 && first_uploads == 1 && first_audio_blocks == 1);
        assert(SDL_AudioStreamDevicePaused(stream));
        audio_resumes++;
    }
    return SDL_ResumeAudioStreamDevice(stream);
}

static int probe_send_packet(AVCodecContext* codec, const AVPacket* packet)
{
    if (!frames && strcmp(mode, "first_frame_control") == 0)
        return AVERROR_INVALIDDATA;
    block_once("late_ready");
    return avcodec_send_packet(codec, packet);
}

static int probe_read_frame(AVFormatContext* format, AVPacket* packet)
{
    if (!stock_opens && !frames)
        SDL_AddAtomicInt(&first_reads, 1);
    if (block_once("blocked_read")) {
        callback_cancelled = format->interrupt_callback.callback(format->interrupt_callback.opaque);
        return AVERROR_EXIT;
    }
    if (frames && strcmp(mode, "read_error") == 0)
        return AVERROR(EIO);
    int status = av_read_frame(format, packet);
    if (status >= 0 && frames && strcmp(mode, "packet_flag") == 0)
        packet->flags |= AV_PKT_FLAG_CORRUPT;
    return status;
}

static bool probe_upload(SDL_Texture* texture, const SDL_Rect* rectangle,
    const Uint8* y, int ypitch, const Uint8* u, int upitch,
    const Uint8* v, int vpitch)
{
    assert(SDL_GetCurrentThreadID() == main_thread);
    if (!frames && !stock_opens) {
        assert(!fades && SDL_GetAtomicInt(&first_reads) >= 1);
        first_uploads++;
        if (!strcmp(mode, "upload_failure"))
            return false;
        if (!strcmp(mode, "replace_path"))
            assert(SDL_RenamePath("synthetic-second.bik",
                "modern-ui/hd-movies/Logo.bik"));
    }
    return SDL_UpdateYUVTexture(texture, rectangle, y, ypitch, u, upitch, v,
        vpitch);
}

static bool probe_present(SDL_Renderer* target)
{
    assert(fades && target == renderer);
    if (!frames && !stock_opens) {
        // No second packet fetch between upload and the first visible frame.
        assert(first_uploads == 1);
        assert(SDL_GetAtomicInt(&first_reads) == 1 + (!strcmp(mode, "blocked_read") || !strcmp(mode, "late_ready") || !strcmp(mode, "late_observation") || !strcmp(mode, "audio_first")));
    }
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
#define SDL_DelayNS probe_observer_delay
#define SDL_PutAudioStreamData probe_audio_data
#define SDL_ResumeAudioStreamDevice probe_audio_resume
#define avformat_close_input probe_close
#define SDL_RenderPresent probe_present
#define avformat_open_input probe_open
#define av_read_frame probe_read_frame
#define SDL_UpdateYUVTexture probe_upload
#define stat(path, info) probe_stat(path, info)
#define avcodec_send_packet probe_send_packet
#include "ui/modern_movie.c"
#undef avcodec_send_packet
#undef stat
#undef SDL_UpdateYUVTexture
#undef av_read_frame
#undef avformat_open_input
#undef SDL_RenderPresent
#undef SDL_Delay
#undef SDL_DelayNS
#undef SDL_PutAudioStreamData
#undef SDL_ResumeAudioStreamDevice
#undef avformat_close_input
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
        if (!strncmp(mode, "blocked_", 8) || !strcmp(mode, "late_ready") || !strcmp(mode, "late_observation"))
            assert(SDL_GetAtomicInt(&entered) && SDL_GetAtomicInt(&movie_worker_busy));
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
        timeouts += !strcmp(reason, "timeout");
        busy_fallbacks += !strcmp(reason, "preflight_busy");
    }
}

int main(int argc, char** argv)
{
    assert(argc == 2);
    mode = argv[1];
    main_thread = SDL_GetCurrentThreadID();
    bool shutdown = !strcmp(mode, "blocked_shutdown");
    bool blocked = !strncmp(mode, "blocked_", 8) || !strcmp(mode, "late_ready") || !strcmp(mode, "late_observation");
    if (blocked)
        assert(pipe(blocking_pipe) == 0);
    av_log_set_level(AV_LOG_QUIET);
    if (!strncmp(mode, "audio_", 6)) {
        assert(SDL_SetHint(SDL_HINT_AUDIO_DRIVER, "dummy"));
        assert(SDL_Init(SDL_INIT_AUDIO));
    }
    SDL_SetLogOutputFunction(log_message, NULL);
    SDL_Surface* surface = SDL_CreateSurface(64, 64, SDL_PIXELFORMAT_RGBA32);
    renderer = SDL_CreateSoftwareRenderer(surface);
    assert(renderer);
    if (strcmp(mode, "renderer_cap") == 0) {
        assert(SDL_SetNumberProperty(SDL_GetRendererProperties(renderer),
            SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 8));
    }
    modern_movie_init();
    Uint64 start = movie_preflight_now();
    gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
    if (blocked) {
        timeout_us = (movie_preflight_now() - start) / 1000;
        assert(timeout_us >= 2000000 && timeout_us < 2750000);
        assert(original_starts == 1 && timeouts == 1 && !frames && !fades && !first_uploads);
        unsigned opened = replacement_opens;
        Uint64 busy_start = movie_preflight_now();
        for (int i = 0; i < BUSY_ATTEMPTS; i++)
            gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
        assert(movie_preflight_now() - busy_start < 200 * SDL_NS_PER_MS);
        assert(original_starts == 1 + BUSY_ATTEMPTS && busy_fallbacks == BUSY_ATTEMPTS && replacement_opens == opened && SDL_GetAtomicInt(&checked) == 1);
        assert(SDL_GetAtomicInt(&movie_worker_busy));
        if (shutdown) {
            SDL_DestroyRenderer(renderer);
            SDL_DestroySurface(surface);
            SDL_Quit();
        }
        assert(write(blocking_pipe[1], "x", 1) == 1);
        Uint64 drain = movie_preflight_now() + SDL_NS_PER_SECOND;
        while (SDL_GetAtomicInt(&movie_worker_busy) && movie_preflight_now() < drain)
            nanosleep(&(const struct timespec) { .tv_nsec = SDL_NS_PER_MS }, NULL);
        assert(!SDL_GetAtomicInt(&movie_worker_busy));
        assert(!frames && !fades && !first_uploads);
        close(blocking_pipe[0]);
        close(blocking_pipe[1]);
        if (!shutdown)
            gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
        assert(original_starts == 1 + BUSY_ATTEMPTS && refusals == original_starts && frames == (shutdown ? 0 : 120));
    } else {
        assert(original_starts <= 1 && replacement_opens <= 1 && refusals <= 1);
    }
    printf("{\"replacement_opens\":%u,\"replacement_frames\":%u,\"fades\":%u,"
           "\"original_starts\":%u,\"original_frames\":%u,\"stock_opens\":%u,"
           "\"refusals\":%u,\"reason\":\"%s\",\"preflight_us\":%llu,"
           "\"skip\":%s,\"late_cut\":%s,\"path_checks\":%d,"
           "\"first_uploads\":%u,\"timeout_us\":%llu,\"timeouts\":%u,"
           "\"busy_fallbacks\":%u,\"callback_cancelled\":%s,\"first_audio_blocks\":%u,"
           "\"audio_resumes\":%u}\n",
        replacement_opens, stock_opens ? 0 : frames, fades, original_starts,
        stock_opens ? frames : 0, stock_opens, refusals, reason,
        (unsigned long long)preflight_us, skip_sent ? "true" : "false",
        toggled_truncation ? "true" : "false", SDL_GetAtomicInt(&checked),
        first_uploads, (unsigned long long)timeout_us, timeouts,
        busy_fallbacks, callback_cancelled ? "true" : "false",
        first_audio_blocks, audio_resumes);
    if (!shutdown) {
        SDL_DestroyRenderer(renderer);
        SDL_DestroySurface(surface);
        if (!strncmp(mode, "audio_", 6))
            SDL_Quit();
    }
    return 0;
}
