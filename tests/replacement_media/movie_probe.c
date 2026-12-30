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
#include <tig/bench_trace.h>
#include <tig/tig.h>

#include "../movie_test_subtitles.inc"

static SDL_Renderer* renderer;
static int (*native_player)(const char*, TigMovieFlags, int);
static const char* mode;
static Uint64 simulated_time;
static unsigned frames, fades, replacement_opens, stock_opens, original_starts, refusals;
static Uint64 opened_at, preflight_us;
static bool pending_skip, pending_quit, skip_sent;
static char reason[40];
static bool toggled_truncation;
static SDL_ThreadID main_thread;
static SDL_AtomicInt entered, checked, first_reads, observation_delayed;
static int blocking_pipe[2];
static unsigned first_uploads, first_audio_blocks, audio_resumes, timeouts,
    busy_fallbacks;
static bool callback_cancelled;
static Uint64 timeout_us;
static Uint64 decision_start, first_decision_us;
static bool stalled_observer(void) { return !strcmp(mode, "late_observation") || !strcmp(mode, "late_refused") || !strcmp(mode, "blocked_late_pending"); }
enum { BUSY_ATTEMPTS = 12 };

// "select": one line of the receipt per showing on a resizable dummy window.
static bool select_mode;
static SDL_Window* window;
static char opened_paths[8][TIG_MAX_PATH];
static char variant_logs[4][80];
static unsigned opened_count, variant_log_count;
static int shown_width, shown_height;
static int selected_output_width, selected_output_height, uploaded_width, uploaded_height;
static unsigned selection_logs;
static char selected_preset[16];
static const char* slow_folder;
static unsigned slow_ms;
static SDL_AtomicInt open_inputs;
// A new size waits here until the player pumps events, like a monitor change.
static int pending_width, pending_height, density = 1;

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
    if (select_mode) {
        assert(opened_count < SDL_arraysize(opened_paths));
        SDL_strlcpy(opened_paths[opened_count++], path, TIG_MAX_PATH);
        if (slow_ms && strstr(path, slow_folder))
            nanosleep(&(const struct timespec) { slow_ms / 1000, slow_ms % 1000 * 1000000L }, NULL);
    }
    while (stalled_observer() && !SDL_GetAtomicInt(&observation_delayed))
        SDL_DelayNS(SDL_NS_PER_MS);
    if (block_once("blocked_open") || block_once("blocked_late_pending")) {
        callback_cancelled = (*format)->interrupt_callback.callback(
            (*format)->interrupt_callback.opaque);
        avformat_free_context(*format);
        *format = NULL;
        return AVERROR_EXIT;
    }
    int status = avformat_open_input(format, path, input, options);
    if (status >= 0)
        SDL_AddAtomicInt(&open_inputs, 1);
    return status;
}

static void probe_pump_events(void)
{
    if (pending_width)
        assert(SDL_SetWindowSize(window, pending_width, pending_height) && SDL_SyncWindow(window));
    pending_width = 0;
    SDL_PumpEvents();
}

static bool probe_output_size(SDL_Renderer* target, int* width, int* height)
{
    bool ok = SDL_GetRenderOutputSize(target, width, height);
    *width *= density;
    *height *= density;
    selected_output_width = ok ? *width : 0;
    selected_output_height = ok ? *height : 0;
    return ok;
}

static void probe_close(AVFormatContext** format)
{
    if (*format)
        SDL_AddAtomicInt(&open_inputs, -1);
    avformat_close_input(format);
}

static void probe_observer_delay(Uint32 interval)
{
    if (stalled_observer() && SDL_CompareAndSwapAtomicInt(&observation_delayed, 0, 1)) {
        SDL_DelayNS(2075 * SDL_NS_PER_MS);
        return;
    }
    SDL_Delay(interval);
}

// A/V sync modes replace the audio device by a deterministic model on the
// probe clock: a resumed device plays queued samples in real time and plays
// silence (no content progress) when the queue is empty, like a real underrun.
static bool sync_mode;
static SDL_AudioStream* sync_stream;
static bool sync_playing;
static Uint64 sync_last, sync_rate, sync_frame_bytes, sync_queued, sync_played, sync_put;
// Elapsed sample time below one sample, in ns * rate units, carried to the
// next poll: dropping it made the model fall behind the clock on long clips.
static Uint64 sync_fraction;
static Uint64 sync_stall_ns, sync_resume_at, sync_truncated;
static double sync_max_before, sync_max_after, sync_max_window, sync_first_after;
static unsigned sync_after_samples, sync_resync_logs;
static unsigned sync_stall_frame = 15, sync_flushes, quit_posts;
static Uint64 sync_flush_at, sync_destroyed_at;
static bool sync_gap;
static char sync_tail_reason[40];
static unsigned present_path, counted_movie, counted_final;
enum { SYNC_GAP_START = 45,
    SYNC_GAP_LENGTH = 12 };

static void sync_advance(void)
{
    if (sync_playing && simulated_time > sync_last
        && !(sync_flushes && (strstr(mode, "_stuck") || strstr(mode, "_during_drain")))) {
        Uint64 time = (simulated_time - sync_last) * sync_rate + sync_fraction;
        Uint64 capacity = time / SDL_NS_PER_SECOND;
        sync_fraction = time % SDL_NS_PER_SECOND;
        Uint64 take = SDL_min(capacity, sync_queued);
        sync_queued -= take;
        sync_played += take;
    }
    sync_last = simulated_time;
}

static SDL_AudioStream* probe_open_audio(SDL_AudioDeviceID device, const SDL_AudioSpec* spec,
    SDL_AudioStreamCallback callback, void* data)
{
    if (!sync_mode)
        return SDL_OpenAudioDeviceStream(device, spec, callback, data);
    assert(!sync_stream && spec->format == SDL_AUDIO_F32 && spec->freq > 0);
    sync_stream = SDL_CreateAudioStream(spec, spec);
    sync_rate = spec->freq;
    sync_frame_bytes = sizeof(float) * spec->channels;
    sync_last = simulated_time;
    return sync_stream;
}

static int probe_audio_queued(SDL_AudioStream* stream)
{
    if (!sync_mode || stream != sync_stream)
        return SDL_GetAudioStreamQueued(stream);
    sync_advance();
    return (int)(sync_queued * sync_frame_bytes);
}

static void probe_destroy_audio(SDL_AudioStream* stream)
{
    if (sync_mode && stream && stream == sync_stream) {
        sync_advance();
        sync_destroyed_at = simulated_time;
        sync_truncated += sync_queued;
        sync_queued = 0;
        sync_playing = false;
        sync_stream = NULL;
    }
    SDL_DestroyAudioStream(stream);
}

static bool probe_audio_data(SDL_AudioStream* stream, const void* data,
    int bytes)
{
    if (sync_mode && stream == sync_stream) {
        assert(bytes >= 0 && bytes % sync_frame_bytes == 0);
        sync_advance();
        sync_queued += bytes / sync_frame_bytes;
        sync_put += bytes / sync_frame_bytes;
        return SDL_ClearAudioStream(stream);
    }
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
    if (sync_mode && stream == sync_stream) {
        sync_advance();
        sync_playing = true;
        return true;
    }
    return SDL_ResumeAudioStreamDevice(stream);
}

static SDL_AudioDeviceID probe_audio_device(SDL_AudioStream* stream)
{
    if (sync_mode && stream == sync_stream && (strstr(mode, "sync_tail_") || strstr(mode, "_during_drain")))
        return strstr(mode, "_unbound") ? 0 : 1;
    return SDL_GetAudioStreamDevice(stream);
}

static bool probe_audio_paused(SDL_AudioStream* stream)
{
    if (sync_mode && stream == sync_stream && (strstr(mode, "sync_tail_") || strstr(mode, "_during_drain")))
        return !sync_playing;
    return SDL_AudioStreamDevicePaused(stream);
}

static bool probe_audio_flush(SDL_AudioStream* stream)
{
    if (sync_mode && stream == sync_stream) {
        sync_advance();
        sync_flushes++;
        sync_flush_at = simulated_time;
        return true;
    }
    return SDL_FlushAudioStream(stream);
}

static int probe_send_packet(AVCodecContext* codec, const AVPacket* packet)
{
    if (!frames && strcmp(mode, "first_frame_control") == 0)
        return AVERROR_INVALIDDATA;
    block_once("late_ready");
    return avcodec_send_packet(codec, packet);
}

// Fixture facts observed from the demuxed stream, not from the mode name:
// audio packets read before the first picture packet of the replacement,
// and the picture packet index before which the first audio packet arrives.
static const AVFormatContext* read_format;
static int64_t read_video_packets;
static unsigned lead_audio_reads;
static int64_t sync_audio_from = -1;

static void probe_observe_packet(const AVFormatContext* format, const AVPacket* packet)
{
    if (format != read_format) {
        read_format = format;
        read_video_packets = 0;
    }
    enum AVMediaType type = format->streams[packet->stream_index]->codecpar->codec_type;
    if (type == AVMEDIA_TYPE_VIDEO)
        read_video_packets++;
    else if (type == AVMEDIA_TYPE_AUDIO) {
        if (!stock_opens && !frames && !read_video_packets)
            lead_audio_reads++;
        if (sync_audio_from < 0)
            sync_audio_from = read_video_packets;
    }
}

static int probe_read_frame(AVFormatContext* format, AVPacket* packet)
{
    if (!stock_opens && !frames)
        SDL_AddAtomicInt(&first_reads, 1);
    if (block_once("blocked_read")) {
        callback_cancelled = format->interrupt_callback.callback(format->interrupt_callback.opaque);
        return AVERROR_EXIT;
    }
    if (frames && (!strcmp(mode, "read_error") || !strcmp(mode, "variant_playback_failure")))
        return AVERROR(EIO);
    int status = av_read_frame(format, packet);
    if (status >= 0)
        probe_observe_packet(format, packet);
    if (status >= 0 && frames && strcmp(mode, "packet_flag") == 0)
        packet->flags |= AV_PKT_FLAG_CORRUPT;
    return status;
}

static SDL_Texture* probe_create_texture(SDL_Renderer* target, SDL_PropertiesID properties)
{
    if (!strcmp(mode, "texture_failure") && !stock_opens) return NULL;
    return SDL_CreateTextureWithProperties(target, properties);
}

static bool probe_upload(SDL_Texture* texture, const SDL_Rect* rectangle,
    const Uint8* y, int ypitch, const Uint8* u, int upitch,
    const Uint8* v, int vpitch)
{
    assert(SDL_GetCurrentThreadID() == main_thread);
    if (select_mode) {
        float width, height;
        assert(SDL_GetTextureSize(texture, &width, &height));
        shown_width = (int)width;
        shown_height = (int)height;
    }
    if (!frames && !stock_opens) {
        assert(!fades && SDL_GetAtomicInt(&first_reads) >= 1);
        first_uploads++;
        if (!strcmp(mode, "upload_failure"))
            return false;
        if (!strcmp(mode, "replace_path"))
            assert(SDL_RenamePath("synthetic-second.bik",
                "modern-ui/hd-movies/Logo.bik"));
    }
    bool ok = SDL_UpdateYUVTexture(texture, rectangle, y, ypitch, u, upitch, v, vpitch);
    if (ok && !frames && !stock_opens) {
        float width, height;
        assert(SDL_GetTextureSize(texture, &width, &height));
        uploaded_width = (int)width;
        uploaded_height = (int)height;
    }
    return ok;
}

static bool brightened;

void tig_video_apply_gamma(SDL_Renderer* target)
{
    assert(target == renderer && !brightened);
    brightened = true;
}

static bool probe_present(SDL_Renderer* target)
{
    assert(fades && target == renderer && brightened);
    brightened = false;
    if (present_path == BENCH_PATH_MOVIE_END)
        return SDL_RenderPresent(target);
    if (!select_mode && !frames && !stock_opens) {
        // No second packet fetch between upload and the first visible frame.
        assert(first_uploads == 1);
        assert(SDL_GetAtomicInt(&first_reads) == 1 + (!strcmp(mode, "blocked_read") || !strcmp(mode, "late_ready")) + lead_audio_reads);
    }
    if (sync_mode && sync_stream && sync_audio_from >= 0 && frames >= sync_audio_from) {
        sync_advance();
        // The synthetic movie is 30 frames/s with one 1/30 s audio block per
        // frame from picture sync_audio_from on: audio media time starts there.
        int gap_frames = sync_gap
            ? SDL_clamp((int)frames - SYNC_GAP_START, 0, SYNC_GAP_LENGTH)
            : 0;
        double skew = (frames - sync_audio_from - gap_frames) / 30.0 - (double)sync_played / sync_rate;
        double size = skew < 0 ? -skew : skew;
        if (!sync_resume_at)
            sync_max_before = SDL_max(sync_max_before, size);
        else if (simulated_time >= sync_resume_at + SDL_NS_PER_SECOND) {
            if (!sync_after_samples++)
                sync_first_after = skew;
            sync_max_after = SDL_max(sync_max_after, size);
        } else
            sync_max_window = SDL_max(sync_max_window, size);
    }
    frames++;
    if (sync_mode && frames == sync_stall_frame && sync_stall_ns) {
        // The main thread stalls while the audio device keeps running.
        simulated_time += sync_stall_ns;
        sync_resume_at = simulated_time;
    }
#ifndef _WIN32
    if (frames == 1 && (!strcmp(mode, "late_cut") || strstr(mode, "late_cut_audio"))) {
        // Keep 60 complete packets. This test's packs exceed AVIO's read buffer.
        long length = 48 + 120 * 4 + 60 * 32768;
        if (strstr(mode, "late_cut_audio"))
            length += 12 + 60 * (4 + 76); // Bink audio header, length and packet.
        assert(truncate("modern-ui/hd-movies/Logo.bik", length) == 0);
        toggled_truncation = true;
    }
#endif
    return SDL_RenderPresent(target);
}

static bool probe_counted_present(unsigned path, bool success)
{
    if (success) {
        if (path == BENCH_PATH_MOVIE)
            counted_movie++;
        if (path == BENCH_PATH_MOVIE_END)
            counted_final++;
    }
    return success;
}

#undef BENCH_PRESENT
#define BENCH_PRESENT(path, call) (present_path = (path), probe_counted_present((path), (call)))
#define SDL_GetAudioStreamDevice probe_audio_device
#define SDL_AudioStreamDevicePaused probe_audio_paused
#define SDL_FlushAudioStream probe_audio_flush
#define SDL_PutAudioStreamData probe_audio_data
#define SDL_ResumeAudioStreamDevice probe_audio_resume
#define SDL_OpenAudioDeviceStream probe_open_audio
#define SDL_GetAudioStreamQueued probe_audio_queued
#define SDL_DestroyAudioStream probe_destroy_audio
#define avformat_close_input probe_close
#define SDL_RenderPresent probe_present
#define avformat_open_input probe_open
#define SDL_PumpEvents probe_pump_events
#define SDL_GetRenderOutputSize probe_output_size
#define av_read_frame probe_read_frame
#define SDL_UpdateYUVTexture probe_upload
#define SDL_CreateTextureWithProperties probe_create_texture
#define stat(path, info) probe_stat(path, info)
#define avcodec_send_packet probe_send_packet
#include "ui/modern_movie_worker.c"
#undef stat
#define SDL_Delay probe_observer_delay
#include "ui/modern_movie_file.c"
#undef SDL_Delay
#define SDL_GetTicksNS probe_clock
#define SDL_Delay probe_delay
#include "ui/modern_movie.c"
#undef avcodec_send_packet
#undef stat
#undef SDL_UpdateYUVTexture
#undef SDL_CreateTextureWithProperties
#undef av_read_frame
#undef avformat_open_input
#undef SDL_PumpEvents
#undef SDL_GetRenderOutputSize
#undef SDL_RenderPresent
#undef SDL_Delay
#undef SDL_DelayNS
#undef SDL_PutAudioStreamData
#undef SDL_ResumeAudioStreamDevice
#undef SDL_OpenAudioDeviceStream
#undef SDL_GetAudioStreamQueued
#undef SDL_DestroyAudioStream
#undef avformat_close_input
#undef SDL_GetTicksNS
#undef SDL_GetAudioStreamDevice
#undef SDL_AudioStreamDevicePaused
#undef SDL_FlushAudioStream
#undef BENCH_PRESENT

bool modern_tutorial_skip_movie(const char* path)
{
    (void)path;
    return false;
}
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
void modern_ui_gamepad_barrier(void) { }
bool tig_kb_is_key_pressed(SDL_Scancode code)
{
    (void)code;
    return false;
}
int tig_message_post_quit(int status)
{
    assert(status == 0 && strstr(mode, "quit_during_drain"));
    quit_posts++;
    return TIG_OK;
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
    if (!skip_sent && sync_flushes && simulated_time - sync_flush_at >= 10 * SDL_NS_PER_MS
        && strstr(mode, "_during_drain")) {
        pending_quit = strstr(mode, "quit_during_drain") != NULL;
        pending_skip = !pending_quit;
        skip_sent = true;
    }
    if (!skip_sent && frames >= 1 && (!strcmp(mode, "skip") || !strcmp(mode, "measure") || strstr(mode, "playback_skip"))) {
        pending_skip = true;
        skip_sent = true;
    }
}

int tig_message_dequeue(TigMessage* message)
{
    if (pending_quit) {
        pending_quit = false;
        *message = (TigMessage) { .type = TIG_MESSAGE_QUIT };
        return TIG_OK;
    }
    if (!pending_skip)
        return -1;
    pending_skip = false;
    *message = (TigMessage) { 0 };
    message->type = TIG_MESSAGE_KEYBOARD;
    message->data.keyboard.pressed = 1;
    message->data.keyboard.scancode = SDL_SCANCODE_ESCAPE;
    return TIG_OK;
}

void gsound_lock(void)
{
    if (!first_decision_us && decision_start) first_decision_us = (SDL_GetTicksNS() - decision_start) / 1000;
}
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
        if (!strncmp(mode, "blocked_", 8) || !strcmp(mode, "late_ready"))
            assert(SDL_GetAtomicInt(&entered) && atomic_load(&movie_file_busy));
        if (strcmp(mode, "stock") == 0 || (sync_mode && strstr(mode, "_stock")))
            return native_player(path, flags, track);
        ModernSubtitles* captions = modern_subtitles_take_movie();
        assert(captions && captions->track == track);
        modern_subtitles_close(captions);
        return TIG_OK;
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
    const char tail_prefix[] = "Movie audio tail: ";
    const char variant_prefix[] = "Replacement movie variant refused: ";
    const char selection_prefix[] = "Replacement movie: ";
    if (!strncmp(message, selection_prefix, sizeof(selection_prefix) - 1)) {
        int width, height, output_width, output_height;
        assert(SDL_sscanf(message, "Replacement movie: preset=%15s size=%dx%d output=%dx%d",
                   selected_preset, &width, &height, &output_width, &output_height)
            == 5);
        assert(uploaded_width > 0 && uploaded_height > 0 && !fades);
        assert(width == uploaded_width && height == uploaded_height);
        assert(output_width == selected_output_width && output_height == selected_output_height);
        ++selection_logs;
    }
    if (!strncmp(message, variant_prefix, sizeof(variant_prefix) - 1)) {
        assert(variant_log_count < SDL_arraysize(variant_logs));
        SDL_strlcpy(variant_logs[variant_log_count++], message + sizeof(variant_prefix) - 1, sizeof(variant_logs[0]));
    }
    sync_resync_logs += !strncmp(message, "Movie audio resync: lag_ms=", 27);
    if (!strncmp(message, tail_prefix, sizeof(tail_prefix) - 1))
        SDL_strlcpy(sync_tail_reason, message + sizeof(tail_prefix) - 1, sizeof(sync_tail_reason));
    if (strncmp(message, prefix, sizeof(prefix) - 1) == 0) {
        refusals++;
        SDL_strlcpy(reason, message + sizeof(prefix) - 1, sizeof(reason));
        timeouts += !strcmp(reason, "timeout");
        busy_fallbacks += !strcmp(reason, "preflight_busy");
    }
}

// Plays the same movie once per "WIDTHxHEIGHT[@DENSITY]" argument. The window and its
// renderer survive a resize, as they do when a monitor is connected.
static int run_select(int argc, char** argv)
{
    select_mode = true;
    slow_folder = argv[2];
    slow_ms = (unsigned)SDL_atoi(argv[3]);
    assert(SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy"));
    assert(SDL_Init(SDL_INIT_VIDEO));
    window = SDL_CreateWindow("synthetic", 64, 64, 0);
    renderer = SDL_CreateRenderer(window, "software");
    assert(window && renderer);
    modern_movie_init();
    for (int i = 4; i < argc; i++) {
        int width, height;
        density = 1;
        assert(sscanf(argv[i], "%dx%d@%d", &width, &height, &density) >= 2);
        pending_width = width;
        pending_height = height;
        opened_count = variant_log_count = frames = fades = original_starts = refusals = first_uploads = 0;
        shown_width = shown_height = 0;
        uploaded_width = uploaded_height = 0;
        selection_logs = 0;
        selected_preset[0] = 0;
        reason[0] = 0;
        SDL_SetAtomicInt(&first_reads, 0);
        Uint64 start = SDL_GetTicksNS();
        gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
        Uint64 elapsed = (SDL_GetTicksNS() - start) / 1000;
        // Let an expired worker finish before reading what it opened.
        while (atomic_load(&movie_file_busy))
            nanosleep(&(const struct timespec) { .tv_nsec = SDL_NS_PER_MS }, NULL);
        assert(SDL_GetAtomicInt(&open_inputs) == 0);
        printf("{\"screen\":\"%s\",\"width\":%d,\"height\":%d,\"frames\":%u,\"original_starts\":%u,"
               "\"reason\":\"%s\",\"elapsed_us\":%llu,\"opened\":[",
            argv[i], shown_width, shown_height, frames, original_starts, reason, (unsigned long long)elapsed);
        for (unsigned n = 0; n < opened_count; n++)
            printf("%s\"%s\"", n ? "," : "", opened_paths[n]);
        printf("],\"refused\":[");
        for (unsigned n = 0; n < variant_log_count; n++)
            printf("%s\"%s\"", n ? "," : "", variant_logs[n]);
        printf("],\"selection_logs\":%u,\"selected_preset\":\"%s\"}\n", selection_logs, selected_preset);
    }
    SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}

int main(int argc, char** argv)
{
    assert(argc >= 2);
    mode = argv[1];
    main_thread = SDL_GetCurrentThreadID();
    if (!strcmp(mode, "select")) {
        assert(argc > 4);
        av_log_set_level(AV_LOG_QUIET);
        SDL_SetLogOutputFunction(log_message, NULL);
        return run_select(argc, argv);
    }
    assert(argc == 2);
    bool shutdown = !strcmp(mode, "blocked_shutdown");
    bool blocked = !strncmp(mode, "blocked_", 8) || !strcmp(mode, "late_ready");
    if (blocked)
        assert(pipe(blocking_pipe) == 0);
    av_log_set_level(AV_LOG_QUIET);
    sync_mode = !strncmp(mode, "sync_", 5);
    sync_gap = strstr(mode, "sync_gap_") != NULL;
    if (!strncmp(mode, "sync_stall", 10))
        sync_stall_ns = 2 * SDL_NS_PER_SECOND;
    else if (!strncmp(mode, "sync_pause", 10))
        sync_stall_ns = 20 * SDL_NS_PER_MS;
    if (sync_gap && strstr(mode, "_stall")) {
        sync_stall_frame = 80;
        sync_stall_ns = 2 * SDL_NS_PER_SECOND;
    }
    if (strstr(mode, "sync_tail_") || strstr(mode, "_during_drain")) {
        sync_stall_frame = 30;
        sync_stall_ns = 65 * SDL_NS_PER_MS;
    }
    if (!strncmp(mode, "audio_", 6) || sync_mode) {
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
    Uint64 start = SDL_GetTicksNS();
    decision_start = start;
    bool count_final = strstr(mode, "count_final") || strstr(mode, "sync_tail_normal");
    gmovie_play_path("movies\\Logo.bik", count_final ? 0 : GAME_MOVIE_NO_FINAL_FLIP, 0);
    if (blocked) {
        timeout_us = (SDL_GetTicksNS() - start) / 1000;
        assert(timeout_us >= 2000000 && timeout_us < 2750000);
        assert(original_starts == 1 && timeouts == 1 && !frames && !fades && !first_uploads);
        unsigned opened = replacement_opens;
        int looked_up = SDL_GetAtomicInt(&checked);
        Uint64 busy_start = SDL_GetTicksNS();
        for (int i = 0; i < BUSY_ATTEMPTS; i++)
            gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
        assert(SDL_GetTicksNS() - busy_start < 200 * SDL_NS_PER_MS);
        assert(original_starts == 1 + BUSY_ATTEMPTS && busy_fallbacks == BUSY_ATTEMPTS && replacement_opens == opened && SDL_GetAtomicInt(&checked) == looked_up);
        assert(atomic_load(&movie_file_busy));
        if (shutdown) {
            SDL_DestroyRenderer(renderer);
            SDL_DestroySurface(surface);
            SDL_Quit();
        }
        assert(write(blocking_pipe[1], "x", 1) == 1);
        Uint64 drain = SDL_GetTicksNS() + SDL_NS_PER_SECOND;
        while (atomic_load(&movie_file_busy) && SDL_GetTicksNS() < drain)
            nanosleep(&(const struct timespec) { .tv_nsec = SDL_NS_PER_MS }, NULL);
        assert(!atomic_load(&movie_file_busy));
        assert(!frames && !fades && !first_uploads);
        close(blocking_pipe[0]);
        close(blocking_pipe[1]);
        if (!shutdown)
            gmovie_play_path("movies\\Logo.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
        assert(original_starts == 1 + BUSY_ATTEMPTS && refusals == original_starts && frames == (shutdown ? 0 : 120));
    } else {
        assert(!atomic_load(&movie_file_busy));
        assert(original_starts <= 1 && replacement_opens <= 1 && refusals <= 1);
    }
    printf("{\"replacement_opens\":%u,\"replacement_frames\":%u,\"fades\":%u,"
           "\"original_starts\":%u,\"original_frames\":%u,\"stock_opens\":%u,"
           "\"refusals\":%u,\"reason\":\"%s\",\"preflight_us\":%llu,"
           "\"skip\":%s,\"late_cut\":%s,\"path_checks\":%d,"
           "\"first_uploads\":%u,\"selection_logs\":%u,\"selected_preset\":\"%s\",\"timeout_us\":%llu,\"decision_us\":%llu,\"timeouts\":%u,"
           "\"busy_fallbacks\":%u,\"callback_cancelled\":%s,\"first_audio_blocks\":%u,"
           "\"audio_resumes\":%u,\"audio_rate\":%llu,\"audio_put_ms\":%.3f,"
           "\"audio_played_ms\":%.3f,\"audio_truncated_ms\":%.3f,"
           "\"skew_before_max_ms\":%.3f,\"skew_resume_window_max_ms\":%.3f,"
           "\"skew_after_1s_first_ms\":%.3f,\"skew_after_1s_max_ms\":%.3f,"
           "\"skew_after_1s_samples\":%u,\"stall_ms\":%.3f,\"resync_logs\":%u,"
           "\"audio_from_frame\":%lld,\"lead_audio_reads\":%u,"
           "\"elapsed_ms\":%.3f,\"flushes\":%u,\"drain_ms\":%.3f,\"tail_reason\":\"%s\","
           "\"quit_posts\":%u,\"counted_movie\":%u,\"counted_final\":%u}\n",
        replacement_opens, stock_opens ? 0 : frames, fades, original_starts,
        stock_opens ? frames : 0, stock_opens, refusals, reason,
        (unsigned long long)preflight_us, skip_sent ? "true" : "false",
        toggled_truncation ? "true" : "false", SDL_GetAtomicInt(&checked),
        first_uploads, selection_logs, selected_preset, (unsigned long long)timeout_us, (unsigned long long)first_decision_us, timeouts,
        busy_fallbacks, callback_cancelled ? "true" : "false",
        first_audio_blocks, audio_resumes, (unsigned long long)sync_rate,
        sync_rate ? sync_put * 1e3 / sync_rate : 0.0, sync_rate ? sync_played * 1e3 / sync_rate : 0.0,
        sync_rate ? sync_truncated * 1e3 / sync_rate : 0.0, sync_max_before * 1e3,
        sync_max_window * 1e3, sync_first_after * 1e3, sync_max_after * 1e3,
        sync_after_samples, sync_stall_ns / 1e6, sync_resync_logs,
        (long long)sync_audio_from, lead_audio_reads, simulated_time / 1e6,
        sync_flushes, sync_flushes ? (sync_destroyed_at - sync_flush_at) / 1e6 : 0.0,
        sync_tail_reason, quit_posts, counted_movie, counted_final);
    if (!shutdown) {
        SDL_DestroyRenderer(renderer);
        SDL_DestroySurface(surface);
        if (!strncmp(mode, "audio_", 6) || sync_mode)
            SDL_Quit();
    }
    return 0;
}
