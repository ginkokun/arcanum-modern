#include "ui/modern_movie.h"
#include "ui/modern_gamepad.h"
#include "ui/modern_media.h"
#include "ui/modern_ui.h"
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/samplefmt.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <process.h>
#include <windows.h>
#else
#include <pthread.h>
#include <time.h>
#endif
#include <tig/bench_trace.h>
#include <tig/tig.h>

typedef struct MovieRequest MovieRequest;

typedef struct Movie {
    AVFormatContext* format;
    AVCodecContext* video;
    AVCodecContext* audio;
    AVFrame* frame;
    AVPacket* packet;
    SDL_Renderer* renderer;
    SDL_Texture* texture;
    SDL_AudioStream* sound;
    int video_index, audio_index;
    bool started, stopped, ignore_keys, silent, replacement;
    SDL_Scancode skip_key;
    ModernPadState pad;
    bool skip_pad;
    Uint64 start;
    Sint64 renderer_limit;
    MovieRequest* request;
    double end_time, frame_duration, audio_origin, audio_media;
    bool bink_timeline;
    Uint64 audio_bytes, audio_byte_rate;
    unsigned audio_resyncs;
    int64_t expected_packets, video_packets;
    const char* replacement_error;
} Movie;

static bool movie_quit;

int modern_movie_check(void)
{
    return av_find_input_format("bink") && avcodec_find_decoder(AV_CODEC_ID_BINKVIDEO)
        && avcodec_find_decoder(AV_CODEC_ID_BINKAUDIO_RDFT)
        && avcodec_find_decoder(AV_CODEC_ID_BINKAUDIO_DCT) ? 0 : 1;
}

static void movie_events(Movie* movie)
{
    tig_ping();
    bool skip=modern_pad_movie_skip(&movie->pad,SDL_GetKeyboardFocus()==SDL_GetRenderWindow(movie->renderer));
    if(!movie->ignore_keys && !movie->stopped && skip) {
        movie->skip_pad=movie->stopped=true;
        modern_pad_log("movie-skip",0,(int)movie->pad.held);
    }
    TigMessage message;
    while (tig_message_dequeue(&message) == TIG_OK) {
        if (message.type == TIG_MESSAGE_QUIT) movie_quit = movie->stopped = true;
        if (!movie->ignore_keys && message.type == TIG_MESSAGE_KEYBOARD
            && message.data.keyboard.pressed && movie->skip_key == SDL_SCANCODE_UNKNOWN) {
            movie->skip_key = message.data.keyboard.scancode;
            movie->stopped = true;
        }
    }
}

static void movie_wait(Movie* movie, double seconds)
{
    while (!movie->stopped && (SDL_GetTicksNS() - movie->start) / 1e9 < seconds) {
        movie_events(movie);
        SDL_Delay(2);
    }
}

static AVCodecContext* movie_decoder(AVStream* stream, bool replacement)
{
    const AVCodec* codec = avcodec_find_decoder(stream->codecpar->codec_id);
    if (!codec) return NULL;
    AVCodecContext* context = avcodec_alloc_context3(codec);
    if (!context) return NULL;
    if (replacement) {
        context->err_recognition = AV_EF_EXPLODE;
        if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO)
            context->max_pixels = MODERN_MEDIA_MOVIE_MAX_WIDTH * MODERN_MEDIA_MOVIE_MAX_HEIGHT;
    }
    if (avcodec_parameters_to_context(context, stream->codecpar) < 0
        || avcodec_open2(context, codec, NULL) < 0) avcodec_free_context(&context);
    return context;
}

// The picture follows the wall clock and the audio device plays queued samples.
// A stall longer than the queued audio makes the device play silence, so the
// following samples are late by the rest of the stall. Delay the picture clock
// by that lag, so both continue together and the remaining audio is not cut.
static void movie_audio_resync(Movie* movie)
{
    if (!movie->started || !movie->audio_byte_rate)
        return;
    int queued = SDL_GetAudioStreamQueued(movie->sound);
    if (queued < 0 || (Uint64)queued > movie->audio_bytes)
        return;
    Uint64 elapsed = SDL_GetTicksNS() - movie->start;
    double played = (double)(movie->audio_bytes - (Uint64)queued) / movie->audio_byte_rate;
    double lag = elapsed / 1e9 - movie->audio_origin - played;
    if (lag <= movie->frame_duration)
        return;
    movie->start += (Uint64)(lag * 1e9);
    if (movie->audio_resyncs++ < 8)
        SDL_Log("Movie audio resync: lag_ms=%.0f audio_ms=%.0f video_ms=%.0f",
            lag * 1e3, played * 1e3, movie->end_time * 1e3);
}

static bool movie_audio_put(Movie* movie, const void* samples, size_t size)
{
    movie_audio_resync(movie);
    if (!SDL_PutAudioStreamData(movie->sound, samples, (int)size))
        return false;
    movie->audio_bytes += size;
    return true;
}

static bool movie_audio(Movie* movie, AVFrame* frame)
{
    if (movie->silent) return true;
    int channels = frame->ch_layout.nb_channels;
    if (channels < 1 || channels > 8 || frame->nb_samples < 0 || frame->nb_samples > 1048576) return false;
    if (!movie->sound) {
        SDL_AudioSpec spec = {SDL_AUDIO_F32, channels, frame->sample_rate};
        movie->sound = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
        if (!movie->sound) {
            SDL_Log("Movie audio unavailable: %s", SDL_GetError());
            movie->silent = true;
            return true;
        }
        movie->audio_byte_rate = (Uint64)frame->sample_rate * channels * sizeof(float);
        if (movie->started) {
            // Audio opened after the first picture starts at its media time.
            // A stall before it is a lag, resynchronized before the first put.
            movie->audio_origin = movie->bink_timeline ? movie->audio_media
                                                       : (SDL_GetTicksNS() - movie->start) / 1e9;
            SDL_ResumeAudioStreamDevice(movie->sound);
        }
    }
    if (frame->format == AV_SAMPLE_FMT_FLT)
        return movie_audio_put(movie, frame->data[0], (size_t)frame->nb_samples * channels * sizeof(float));
    if (frame->format != AV_SAMPLE_FMT_FLTP) return false;
    size_t size = (size_t)frame->nb_samples * channels * sizeof(float);
    float* samples = SDL_malloc(size);
    if (!samples) return false;
    for (int n = 0; n < frame->nb_samples; n++)
        for (int c = 0; c < channels; c++)
            samples[n * channels + c] = ((const float*)frame->extended_data[c])[n];
    bool ok = movie_audio_put(movie, samples, size);
    SDL_free(samples);
    return ok;
}

static bool movie_validate_size(Sint64 limit, int width, int height)
{
    return modern_media_movie_size(width, height)
        && (limit <= 0 || (width <= limit && height <= limit));
}

static bool movie_texture(Movie* movie, const AVFrame* frame)
{
    if (frame->format != AV_PIX_FMT_YUV420P && frame->format != AV_PIX_FMT_YUVA420P)
        return false;
    if (movie->replacement && !movie_validate_size(movie->renderer_limit, frame->width, frame->height))
        return false;
    if (!movie->texture) {
        SDL_PropertiesID props = SDL_CreateProperties();
        SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_FORMAT_NUMBER, SDL_PIXELFORMAT_IYUV);
        SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_ACCESS_NUMBER, SDL_TEXTUREACCESS_STREAMING);
        SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_WIDTH_NUMBER, frame->width);
        SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_HEIGHT_NUMBER, frame->height);
        SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_COLORSPACE_NUMBER,
            frame->color_range == AVCOL_RANGE_JPEG ? SDL_COLORSPACE_BT601_FULL : SDL_COLORSPACE_BT601_LIMITED);
        movie->texture = SDL_CreateTextureWithProperties(movie->renderer, props);
        SDL_DestroyProperties(props);
        if (!movie->texture) return false;
        SDL_SetTextureScaleMode(movie->texture, SDL_SCALEMODE_LINEAR);
    }
    return true;
}

static bool movie_upload(Movie* movie, const AVFrame* frame)
{
    return movie_texture(movie, frame)
        && SDL_UpdateYUVTexture(movie->texture, NULL, frame->data[0], frame->linesize[0],
            frame->data[1], frame->linesize[1], frame->data[2], frame->linesize[2]);
}

static bool movie_video(Movie* movie, AVFrame* frame, bool uploaded)
{
    if (!uploaded && !movie_texture(movie, frame))
        return false;
    AVStream* stream = movie->format->streams[movie->video_index];
    double timestamp = frame->best_effort_timestamp == AV_NOPTS_VALUE ? movie->end_time
        : frame->best_effort_timestamp * av_q2d(stream->time_base);
    double duration = frame->duration > 0 ? frame->duration * av_q2d(stream->time_base)
        : stream->avg_frame_rate.num > 0 ? av_q2d(av_inv_q(stream->avg_frame_rate)) : 1.0 / 30;
    if (movie->started) movie_wait(movie, timestamp);
    if (movie->stopped) return true;
    if (!uploaded && !SDL_UpdateYUVTexture(movie->texture, NULL, frame->data[0], frame->linesize[0], frame->data[1], frame->linesize[1], frame->data[2], frame->linesize[2])) return false;
    SDL_SetRenderLogicalPresentation(movie->renderer, frame->width, frame->height, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    SDL_SetRenderDrawColor(movie->renderer, 0, 0, 0, 255);
    SDL_RenderClear(movie->renderer);
    if (!SDL_RenderTexture(movie->renderer, movie->texture, NULL, NULL)
        || !BENCH_PRESENT(BENCH_PATH_MOVIE, SDL_RenderPresent(movie->renderer))) return false;
    if (!movie->started) {
        movie->start = SDL_GetTicksNS();
        movie->started = true;
        if (movie->sound) SDL_ResumeAudioStreamDevice(movie->sound);
    }
    movie->end_time = timestamp + duration;
    movie->frame_duration = duration;
    return true;
}

static bool movie_receive(Movie* movie, AVCodecContext* decoder, bool video)
{
    int result;
    while ((result = avcodec_receive_frame(decoder, movie->frame)) >= 0) {
        bool ok = !(movie->replacement && (movie->frame->flags & AV_FRAME_FLAG_CORRUPT))
            && (video ? movie_video(movie, movie->frame, false) : movie_audio(movie, movie->frame));
        av_frame_unref(movie->frame);
        if (!ok) return false;
        if (movie->stopped) return true;
    }
    return result == AVERROR(EAGAIN) || result == AVERROR_EOF;
}

static bool movie_decode(Movie* movie, AVCodecContext* decoder, const AVPacket* packet, bool video)
{
    return avcodec_send_packet(decoder, packet) >= 0 && movie_receive(movie, decoder, video);
}

enum {
    MOVIE_PENDING,
    MOVIE_READY,
    MOVIE_CLAIMED,
    MOVIE_EXPIRED,
};

struct MovieRequest {
    SDL_AtomicInt state;
    SDL_AtomicInt refs;
    Uint64 deadline;
    int sound_track;
    Sint64 renderer_limit;
    char path[TIG_MAX_PATH];
    // Owned by the worker until publication. No renderer or game state crosses
    // this boundary. The request remains alive as long as AVIO can call it.
    AVFormatContext* format;
    AVCodecContext* video;
    AVCodecContext* audio;
    AVFrame* first;
    AVFrame* first_audio;
    int video_index, audio_index;
    int64_t expected_packets;
    bool ok;
    const char* error;
};

static SDL_AtomicInt movie_worker_busy;

// Process-lifetime clock, independent of SDL_Init/SDL_Quit and usable by an
// expired worker after the renderer, SDL timers or the movie player are gone.
static Uint64 movie_preflight_now(void)
{
#ifdef _WIN32
    LARGE_INTEGER ticks, frequency;
    if (!QueryPerformanceCounter(&ticks) || !QueryPerformanceFrequency(&frequency)
        || ticks.QuadPart < 0 || frequency.QuadPart <= 0)
        return UINT64_MAX;
    Uint64 count = (Uint64)ticks.QuadPart;
    Uint64 hz = (Uint64)frequency.QuadPart;
    return (count / hz) * SDL_NS_PER_SECOND
        + (Uint64)((long double)(count % hz) * SDL_NS_PER_SECOND / hz);
#else
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time) != 0)
        return UINT64_MAX;
    return (Uint64)time.tv_sec * SDL_NS_PER_SECOND + time.tv_nsec;
#endif
}

static int movie_replacement_interrupted(void* context)
{
    MovieRequest* request = context;
    int state = SDL_GetAtomicInt(&request->state);
    return state == MOVIE_EXPIRED
        || (state == MOVIE_PENDING && movie_preflight_now() >= request->deadline);
}

static void movie_request_clear(MovieRequest* request)
{
    av_frame_free(&request->first_audio);
    av_frame_free(&request->first);
    avcodec_free_context(&request->video);
    avcodec_free_context(&request->audio);
    avformat_close_input(&request->format);
}

static void movie_request_release(MovieRequest* request)
{
    if (request && SDL_AtomicDecRef(&request->refs))
        av_free(request);
}

// A missing replacement is not an error and does not open a file. This
// potentially blocking query belongs to the worker, not to the render thread.
static bool movie_file_size(const char* path, int64_t* size)
{
#ifdef _WIN32
    wchar_t wide[TIG_MAX_PATH];
    struct _stat64 info;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, TIG_MAX_PATH)
        || _wstat64(wide, &info) != 0 || (info.st_mode & _S_IFMT) != _S_IFREG)
        return false;
#else
    struct stat info;
    if (stat(path, &info) != 0 || !S_ISREG(info.st_mode))
        return false;
#endif
    *size = info.st_size;
    return true;
}

static bool movie_replacement_structure(MovieRequest* request, AVStream* video)
{
    if (video->codecpar->codec_id != AV_CODEC_ID_BINKVIDEO
        || (video->codecpar->codec_tag & 0xFFFFFF) != MKTAG('B', 'I', 'K', 0)) {
        request->error = "format";
        return false;
    }
    if (!movie_validate_size(request->renderer_limit, video->codecpar->width, video->codecpar->height)) {
        request->error = "dimensions";
        return false;
    }

    // The pinned Bink demuxer publishes the header's frame count as duration
    // in frame units (nb_frames is unset), and one index entry per video packet.
    int count = avformat_index_get_entries_count(video);
    if (count <= 0 || video->duration != count) {
        request->error = "index";
        return false;
    }
    const AVIndexEntry* first = avformat_index_get_entry(video, 0);
    const AVIndexEntry* last = avformat_index_get_entry(video, count - 1);
    AVIOContext* io = request->format->pb;
    int64_t first_packet = avio_tell(io);
    int64_t file_size = avio_size(io);
    if (!first || !last || first->pos < 0 || first_packet < first->pos
        || last->pos < first->pos || last->size <= 0 || file_size < first_packet) {
        request->error = "index";
        return false;
    }
    // read_header seeks this same open stream to the first packet. Its offset
    // from the first index also accounts for the supported SMUSH prefix.
    int64_t prefix = first_packet - first->pos;
    int64_t extent = file_size - prefix;
    if (last->pos > extent || last->size > extent - last->pos) {
        request->error = "truncated";
        return false;
    }
    request->expected_packets = count;
    return true;
}

static bool movie_read_first(MovieRequest* request)
{
    int64_t size;
    if (!movie_file_size(request->path, &size))
        return false;
    if (size == 0) {
        request->error = "empty";
        return false;
    }
    if (movie_replacement_interrupted(request))
        return false;

    request->error = "open_or_format";
    const AVInputFormat* input = av_find_input_format("bink");
    request->format = avformat_alloc_context();
    if (!input || !request->format)
        return false;
    request->format->interrupt_callback = (AVIOInterruptCB) { movie_replacement_interrupted, request };
    if (avformat_open_input(&request->format, request->path, input, NULL) < 0)
        return false;
    for (unsigned i = 0; i < request->format->nb_streams; i++) {
        AVStream* stream = request->format->streams[i];
        if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO && request->video_index < 0)
            request->video_index = i;
        if (stream->codecpar->codec_type == AVMEDIA_TYPE_AUDIO && stream->id == request->sound_track)
            request->audio_index = i;
    }
    if (request->video_index < 0)
        return false;

    AVStream* video = request->format->streams[request->video_index];
    if (!movie_replacement_structure(request, video))
        return false;

    request->error = "first_frame";
    request->video = movie_decoder(video, true);
    if (request->audio_index >= 0) {
        AVStream* audio = request->format->streams[request->audio_index];
        if (audio->codecpar->sample_rate <= 0)
            return false;
        request->audio = movie_decoder(audio, true);
    }
    request->first = av_frame_alloc();
    AVPacket* audio_packet = av_packet_alloc();
    AVPacket* packet = av_packet_alloc();
    bool ok = false;
    while (request->video && (request->audio_index < 0 || request->audio)
        && request->first && audio_packet && packet
        && !movie_replacement_interrupted(request) && av_read_frame(request->format, packet) >= 0) {
        if (packet->flags & AV_PKT_FLAG_CORRUPT)
            break;
        if (packet->stream_index == request->video_index) {
            ok = avcodec_send_packet(request->video, packet) >= 0
                && avcodec_receive_frame(request->video, request->first) >= 0
                && !(request->first->flags & AV_FRAME_FLAG_CORRUPT)
                && movie_validate_size(request->renderer_limit, request->first->width, request->first->height);
            break;
        }
        // The pinned Bink demuxer emits at most one packet per track per
        // video frame. Keep the selected lead-in, with no second file read.
        if (packet->stream_index == request->audio_index) {
            if (audio_packet->data)
                break;
            av_packet_move_ref(audio_packet, packet);
        }
        av_packet_unref(packet);
    }
    av_packet_free(&packet);
    if (ok && audio_packet->data) {
        // Prime the lead-in on its own decoder. One decoded block is enough
        // before the first image; other blocks stay in the decoder and are
        // drained during playback, never by reopening or rereading the file.
        request->error = "first_audio";
        request->first_audio = av_frame_alloc();
        ok = request->first_audio
            && avcodec_send_packet(request->audio, audio_packet) >= 0;
        if (ok) {
            int read_audio = avcodec_receive_frame(request->audio, request->first_audio);
            ok = read_audio == AVERROR(EAGAIN) || (read_audio >= 0 && !(request->first_audio->flags & AV_FRAME_FLAG_CORRUPT));
        }
    }
    av_packet_free(&audio_packet);
    return ok;
}

#ifdef _WIN32
static unsigned __stdcall movie_preflight_worker(void* context)
#else
static void* movie_preflight_worker(void* context)
#endif
{
    MovieRequest* request = context;
    if (!movie_replacement_interrupted(request))
        request->ok = movie_read_first(request);
    if (movie_preflight_now() >= request->deadline) {
        request->error = "timeout";
        request->ok = false;
    }
    SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_PENDING, MOVIE_READY);
    // Keep ownership until the caller acknowledges the result. In particular,
    // a result arriving at the deadline must never close its AVIO on the caller.
    while (SDL_GetAtomicInt(&request->state) == MOVIE_READY) {
        if (movie_preflight_now() >= request->deadline) {
            SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_READY, MOVIE_EXPIRED);
            break;
        }
#ifdef _WIN32
        Sleep(1);
#else
        nanosleep(&(const struct timespec) { .tv_nsec = SDL_NS_PER_MS }, NULL);
#endif
    }
    if (SDL_GetAtomicInt(&request->state) != MOVIE_CLAIMED)
        movie_request_clear(request);
    movie_request_release(request);
    SDL_SetAtomicInt(&movie_worker_busy, 0);
    return 0;
}

static bool movie_start_worker(MovieRequest* request)
{
    // SDL_CreateThread waits on its child's unbounded ready semaphore. Native
    // detached creation returns without waiting for the worker to get CPU.
#ifdef _WIN32
    uintptr_t thread = _beginthreadex(NULL, 0, movie_preflight_worker, request, 0, NULL);
    if (!thread)
        return false;
    CloseHandle((HANDLE)thread);
    return true;
#else
    pthread_attr_t attr;
    pthread_t thread;
    if (pthread_attr_init(&attr) != 0)
        return false;
    int error = pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (!error)
        error = pthread_create(&thread, &attr, movie_preflight_worker, request);
    pthread_attr_destroy(&attr);
    return !error;
#endif
}

static bool movie_preflight(Movie* movie, const char* path, int sound_track)
{
    Uint64 now = movie_preflight_now();
    if (!SDL_CompareAndSwapAtomicInt(&movie_worker_busy, 0, 1)) {
        movie->replacement_error = "preflight_busy";
        return false;
    }
    movie->replacement_error = "preflight_worker";
    MovieRequest* request = av_mallocz(sizeof(*request));
    if (!request || now >= UINT64_MAX - 2 * SDL_NS_PER_SECOND) {
        av_free(request);
        SDL_SetAtomicInt(&movie_worker_busy, 0);
        return false;
    }
    if (SDL_strlcpy(request->path, path, sizeof(request->path)) >= sizeof(request->path)) {
        av_free(request);
        SDL_SetAtomicInt(&movie_worker_busy, 0);
        return false;
    }
    request->deadline = now + 2 * SDL_NS_PER_SECOND;
    request->renderer_limit = movie->renderer_limit;
    request->sound_track = sound_track;
    request->video_index = request->audio_index = -1;
    SDL_SetAtomicInt(&request->refs, 2);
    if (!movie_start_worker(request)) {
        movie_request_release(request);
        movie_request_release(request);
        SDL_SetAtomicInt(&movie_worker_busy, 0);
        return false;
    }
    movie->request = request;
    int state;
    while ((state = SDL_GetAtomicInt(&request->state)) == MOVIE_PENDING) {
        now = movie_preflight_now();
        if (now >= request->deadline)
            break;
        Uint64 remaining = request->deadline - now;
        SDL_DelayNS(SDL_min(remaining, SDL_NS_PER_MS));
    }
    if (state != MOVIE_READY || movie_preflight_now() >= request->deadline) {
        if (!SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_PENDING, MOVIE_EXPIRED))
            SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_READY, MOVIE_EXPIRED);
        // Never join here. If a syscall ignored FFmpeg's cooperative callback,
        // the worker still owns its reference and the sole process-wide slot.
        movie->replacement_error = "timeout";
        return false;
    }
    movie->replacement_error = request->error;
    if (!request->ok) {
        SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_READY, MOVIE_EXPIRED);
        return false;
    }
    if (!SDL_CompareAndSwapAtomicInt(&request->state, MOVIE_READY, MOVIE_CLAIMED)) {
        movie->replacement_error = "timeout";
        return false;
    }

    movie->format = request->format;
    request->format = NULL;
    movie->video = request->video;
    request->video = NULL;
    movie->audio = request->audio;
    request->audio = NULL;
    movie->frame = request->first;
    request->first = NULL;
    movie->packet = av_packet_alloc();
    movie->video_index = request->video_index;
    movie->audio_index = request->audio_index;
    movie->expected_packets = request->expected_packets;
    movie->video_packets = 1;
    movie->replacement_error = "first_frame";
    if (!movie->packet || !movie_upload(movie, movie->frame))
        return false;
    if (request->first_audio && request->first_audio->nb_samples > 0
        && !movie_audio(movie, request->first_audio)) {
        movie->replacement_error = "first_audio";
        return false;
    }
    av_frame_free(&request->first_audio);
    movie->replacement_error = NULL;
    return true;
}

static int movie_play(const char* path, TigMovieFlags flags, int sound_track)
{
    if (modern_tutorial_skip_movie(path)) return TIG_OK;
    movie_quit = false;
    Movie movie = {0};
    movie.video_index = movie.audio_index = -1;
    movie.ignore_keys = (flags & TIG_MOVIE_IGNORE_KEYBOARD) != 0;
    if (!path || tig_video_renderer_get(&movie.renderer) != TIG_OK) return TIG_ERR_INVALID_PARAM;
    int result = TIG_ERR_IO;
    movie.replacement = modern_media_movie_path(path);
    if (movie.replacement) {
        movie.renderer_limit = SDL_GetNumberProperty(SDL_GetRendererProperties(movie.renderer),
            SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 0);
        if (!movie_preflight(&movie, path, sound_track))
            goto cleanup;
    } else {
        if (avformat_open_input(&movie.format, path, NULL, NULL) < 0
            || avformat_find_stream_info(movie.format, NULL) < 0)
            goto cleanup;
        for (unsigned i = 0; i < movie.format->nb_streams; i++) {
            AVStream* stream = movie.format->streams[i];
            if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO && movie.video_index < 0)
                movie.video_index = i;
            if (stream->codecpar->codec_type == AVMEDIA_TYPE_AUDIO && stream->id == sound_track)
                movie.audio_index = i;
        }
        if (movie.video_index < 0)
            goto cleanup;
        movie.frame = av_frame_alloc();
        movie.packet = av_packet_alloc();
        movie.video = movie_decoder(movie.format->streams[movie.video_index], false);
        if (movie.audio_index >= 0)
            movie.audio = movie_decoder(movie.format->streams[movie.audio_index], false);
        if (!movie.frame || !movie.packet || !movie.video || (movie.audio_index >= 0 && !movie.audio))
            goto cleanup;
    }

    SDL_Texture* target = SDL_GetRenderTarget(movie.renderer);
    int old_width, old_height;
    SDL_RendererLogicalPresentation old_mode;
    SDL_SetRenderTarget(movie.renderer, NULL);
    SDL_GetRenderLogicalPresentation(movie.renderer, &old_width, &old_height, &old_mode);
    Uint8 r, g, b, a;
    SDL_GetRenderDrawColor(movie.renderer, &r, &g, &b, &a);
    bool cursor = SDL_CursorVisible();
    modern_pad_init(&movie.pad);
    modern_pad_movie_skip(&movie.pad,SDL_GetKeyboardFocus()==SDL_GetRenderWindow(movie.renderer));
    SDL_HideCursor();
    if (flags & TIG_MOVIE_FADE_IN) tig_video_fade(0, 64, 3.0f, 0);
    tig_video_fade(0, 0, 0, 1);
    TigMessage message;
    while (tig_message_dequeue(&message) == TIG_OK)
        if (message.type == TIG_MESSAGE_QUIT) movie_quit = movie.stopped = true;
    int read_result = 0;
    bool ok = true;
    movie.bink_timeline = !strcmp(movie.format->iformat->name, "bink");
    if (movie.replacement && !movie.stopped) {
        movie_events(&movie);
        if (!movie.stopped)
            ok = movie_video(&movie, movie.frame, true);
        av_frame_unref(movie.frame);
        if (ok && movie.audio && !movie.stopped)
            ok = movie_receive(&movie, movie.audio, false);
    }
    while (ok && !movie.stopped && (read_result = av_read_frame(movie.format, movie.packet)) >= 0) {
        movie_events(&movie);
        if (!movie.stopped && movie.replacement && (movie.packet->flags & AV_PKT_FLAG_CORRUPT)) {
            movie.replacement_error = "corrupt_packet";
            ok = false;
        } else if (!movie.stopped && movie.packet->stream_index == movie.video_index) {
            movie.video_packets++;
            ok = movie_decode(&movie, movie.video, movie.packet, true);
        } else if (!movie.stopped && movie.audio && movie.packet->stream_index == movie.audio_index) {
            // Bink stores a frame's audio before its picture, and its audio PTS
            // skips frames without audio: use the next picture's time instead.
            movie.audio_media = movie.video_packets
                * av_q2d(movie.format->streams[movie.video_index]->time_base);
            ok = movie_decode(&movie, movie.audio, movie.packet, false);
        }
        av_packet_unref(movie.packet);
        if (!ok) {
            if (!movie.replacement_error)
                movie.replacement_error = "decode_or_render";
            break;
        }
    }
    if (ok && !movie.stopped && read_result == AVERROR_EOF) {
        if (movie.replacement && movie.video_packets != movie.expected_packets) {
            movie.replacement_error = "truncated";
            ok = false;
        } else {
            ok = movie_decode(&movie, movie.video, NULL, true);
            if (ok && movie.audio) ok = movie_decode(&movie, movie.audio, NULL, false);
            if (movie.started) movie_wait(&movie, movie.end_time);
        }
    } else if (ok && !movie.stopped && movie.replacement) {
        movie.replacement_error = "read";
    }
    SDL_DestroyAudioStream(movie.sound); movie.sound = NULL;
    while (!movie_quit && movie.skip_key != SDL_SCANCODE_UNKNOWN && tig_kb_is_key_pressed(movie.skip_key)) {
        movie_events(&movie); SDL_Delay(5);
    }
    while(!movie_quit && movie.skip_pad && movie.pad.focused && movie.pad.device && movie.pad.held) {
        movie_events(&movie);SDL_Delay(5);
    }
    modern_ui_gamepad_barrier();
    if (movie_quit) tig_message_post_quit(0);
    if (!(flags & TIG_MOVIE_NO_FINAL_FLIP)) {
        SDL_SetRenderDrawColor(movie.renderer, 0, 0, 0, 255);
        SDL_RenderClear(movie.renderer); BENCH_PRESENT(BENCH_PATH_MOVIE_END, SDL_RenderPresent(movie.renderer));
    }
    if (flags & TIG_MOVIE_FADE_OUT) tig_video_fade(0, 0, 0, 0);
    SDL_SetRenderLogicalPresentation(movie.renderer, old_width, old_height, old_mode);
    SDL_SetRenderDrawColor(movie.renderer, r, g, b, a);
    SDL_SetRenderTarget(movie.renderer, target);
    if (cursor) SDL_ShowCursor();
    tig_window_invalidate_rect(NULL);
    if (ok && (movie.stopped || read_result == AVERROR_EOF)) result = TIG_OK;
cleanup:
    modern_pad_exit(&movie.pad);
    if (result != TIG_OK) {
        if (movie.replacement) {
            if (movie.replacement_error)
                SDL_Log("Replacement movie refused: reason=%s", movie.replacement_error);
            else if (movie.started || movie.texture)
                SDL_Log("Replacement movie refused: reason=decode_or_render");
        } else {
            SDL_Log("Cannot play movie %s: %s", path, SDL_GetError());
        }
    }
    SDL_DestroyAudioStream(movie.sound);
    SDL_DestroyTexture(movie.texture);
    av_packet_free(&movie.packet); av_frame_free(&movie.frame);
    avcodec_free_context(&movie.video); avcodec_free_context(&movie.audio);
    avformat_close_input(&movie.format);
    if (movie.request && SDL_GetAtomicInt(&movie.request->state) == MOVIE_CLAIMED)
        movie_request_clear(movie.request);
    movie_request_release(movie.request);
    return result;
}

void modern_movie_init(void)
{
    movie_quit = false;
    tig_movie_set_player(movie_play);
}
