#include "ui/modern_movie.h"
#include "ui/modern_gamepad.h"
#include "ui/modern_ui.h"
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/samplefmt.h>
#include <string.h>
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
#include "ui/modern_media.h"
#include <sys/stat.h>
#ifdef _WIN32
#include <process.h>
#include <windows.h>
#else
#include <pthread.h>
#include <time.h>
#endif
#include <tig/bench_trace.h>
#elif defined(ARC_BENCH_SCENARIO_LINUX) && defined(ARC_HD_SLICE)
#include <tig/bench_trace.h>
#endif
#include <tig/tig.h>

#if defined(ARC_BENCH_SCENARIO_LINUX) && defined(ARC_HD_SLICE)
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
#define MOVIE_PRESENT(path, call) BENCH_PRESENT(path, BENCH_F1_ALTERNATE(call))
#else
#define MOVIE_PRESENT(path, call) BENCH_F1_ALTERNATE(call)
#endif
#elif defined(ARC_MOVIE_REPLACEMENT_LAYER)
#define MOVIE_PRESENT(path, call) BENCH_PRESENT(path, call)
#else
#define MOVIE_PRESENT(path, call) (call)
#endif

#ifdef ARC_MOVIE_REPLACEMENT_LAYER
typedef struct MovieRequest MovieRequest;
#endif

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
    bool started, stopped, ignore_keys, silent;
    SDL_Scancode skip_key;
    ModernPadState pad;
    bool skip_pad;
    Uint64 start;
    double end_time, frame_duration, audio_origin;
    Uint64 audio_bytes, audio_byte_rate;
    unsigned audio_resyncs;
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    bool replacement;
    bool first_uploaded;
    Sint64 renderer_limit;
    MovieRequest* request;
    int64_t expected_packets, video_packets;
    const char* replacement_error;
#endif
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

// The last picture can finish while the stream still has input to consume.
// Flush conversion and give that tail a short, event-responsive opportunity
// to drain. SDL's input queue does not measure hardware playback latency.
static void movie_finish_audio(Movie* movie)
{
    if (!movie->sound || movie->stopped)
        return;
    if (!SDL_GetAudioStreamDevice(movie->sound) || SDL_AudioStreamDevicePaused(movie->sound)) {
        SDL_Log("Movie audio tail: inactive device");
        return;
    }
    if (!SDL_FlushAudioStream(movie->sound)) {
        SDL_Log("Movie audio tail: flush failed");
        return;
    }
    const Uint64 drain_limit_ns = 250 * SDL_NS_PER_MS;
    Uint64 started = SDL_GetTicksNS();
    while (!movie->stopped) {
        int queued = SDL_GetAudioStreamQueued(movie->sound);
        if (queued < 0) {
            SDL_Log("Movie audio tail: queue query failed");
            return;
        }
        if (!queued)
            return;
        if (SDL_GetTicksNS() - started >= drain_limit_ns) {
            SDL_Log("Movie audio tail: drain timed out");
            return;
        }
        movie_events(movie);
        if (!movie->stopped && SDL_GetTicksNS() - started < drain_limit_ns)
            SDL_Delay(2);
    }
}

static AVCodecContext* movie_decoder(AVStream* stream)
{
    const AVCodec* codec = avcodec_find_decoder(stream->codecpar->codec_id);
    if (!codec) return NULL;
    AVCodecContext* context = avcodec_alloc_context3(codec);
    if (!context) return NULL;
    if (avcodec_parameters_to_context(context, stream->codecpar) < 0
        || avcodec_open2(context, codec, NULL) < 0) avcodec_free_context(&context);
    return context;
}

// The audio device keeps draining during a main-thread stall. Once it
// underruns, let the picture clock wait for the remaining audio instead of
// letting the picture end early and destroying a still-queued audio tail.
static bool movie_is_bink(const Movie* movie)
{
    return strcmp(movie->format->iformat->name, "bink") == 0;
}

static bool movie_audio_put(Movie* movie, const void* data, int bytes)
{
    if (movie->started && movie->audio_byte_rate) {
        // SDL reports input bytes consumed, not the physical playback position.
        int queued = SDL_GetAudioStreamQueued(movie->sound);
        if (queued >= 0 && (Uint64)queued <= movie->audio_bytes) {
            Uint64 now = SDL_GetTicksNS();
            Uint64 elapsed_ns = now - movie->start;
            double elapsed = elapsed_ns / 1e9;
            double consumed = (double)(movie->audio_bytes - (Uint64)queued) / movie->audio_byte_rate;
            double lag = elapsed - movie->audio_origin - consumed;
            // Do not infer a stall from missing audio packets alone.
            // Rebase at most by how far the main thread missed picture time.
            double media_time = movie->end_time;
            if (!movie_is_bink(movie))
                media_time -= movie->frame_duration;
            double late = elapsed - media_time;
            if (lag > late)
                lag = late;
            if (lag > movie->frame_duration) {
                double lag_ns = lag * 1e9;
                movie->start += lag_ns < elapsed_ns ? (Uint64)lag_ns : elapsed_ns;
                if (movie->audio_resyncs++ < 8)
                    SDL_Log("Movie audio resync: lag_ms=%.0f", lag * 1e3);
            }
        }
    }
    if (!SDL_PutAudioStreamData(movie->sound, data, bytes))
        return false;
    movie->audio_bytes += (Uint64)bytes;
    return true;
}

// clang-format off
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
        if (frame->sample_rate > 0)
            movie->audio_byte_rate = (Uint64)frame->sample_rate * channels * sizeof(float);
        if (movie->started) {
            // Bink returns a frame's audio before its picture, and audio PTS
            // skips frames without audio. Use the end of the last picture,
            // not the wall time (which may already include a stall).
            movie->audio_origin = movie_is_bink(movie)
                ? movie->end_time : (SDL_GetTicksNS() - movie->start) / 1e9;
            SDL_ResumeAudioStreamDevice(movie->sound);
        }
    }
    if (frame->format == AV_SAMPLE_FMT_FLT)
        return movie_audio_put(movie, frame->data[0], frame->nb_samples * channels * sizeof(float));
    if (frame->format != AV_SAMPLE_FMT_FLTP) return false;
    size_t size = (size_t)frame->nb_samples * channels * sizeof(float);
    float* samples = SDL_malloc(size);
    if (!samples) return false;
    for (int n = 0; n < frame->nb_samples; n++)
        for (int c = 0; c < channels; c++)
            samples[n * channels + c] = ((const float*)frame->extended_data[c])[n];
    bool ok = movie_audio_put(movie, samples, (int)size);
    SDL_free(samples);
    return ok;
}
// clang-format on

#ifdef ARC_MOVIE_REPLACEMENT_LAYER
static bool movie_validate_size(Sint64 limit, int width, int height)
{
    return modern_media_movie_size(width, height)
        && (limit <= 0 || (width <= limit && height <= limit));
}
#endif

static bool movie_texture(Movie* movie, const AVFrame* frame)
{
    if (frame->format != AV_PIX_FMT_YUV420P && frame->format != AV_PIX_FMT_YUVA420P)
        return false;
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    if (movie->replacement && !movie_validate_size(movie->renderer_limit, frame->width, frame->height))
        return false;
#endif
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

#ifdef ARC_MOVIE_REPLACEMENT_LAYER
static bool movie_upload(Movie* movie, const AVFrame* frame)
{
    return movie_texture(movie, frame)
        && SDL_UpdateYUVTexture(movie->texture, NULL, frame->data[0], frame->linesize[0],
            frame->data[1], frame->linesize[1], frame->data[2], frame->linesize[2]);
}
#endif

static bool movie_video(Movie* movie, AVFrame* frame)
{
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    bool uploaded = movie->first_uploaded;
    movie->first_uploaded = false;
    if (!uploaded && !movie_texture(movie, frame)) return false;
#else
    if (!movie_texture(movie, frame)) return false;
#endif
    AVStream* stream = movie->format->streams[movie->video_index];
    double timestamp = frame->best_effort_timestamp == AV_NOPTS_VALUE ? movie->end_time
        : frame->best_effort_timestamp * av_q2d(stream->time_base);
    double duration = frame->duration > 0 ? frame->duration * av_q2d(stream->time_base)
        : stream->avg_frame_rate.num > 0 ? av_q2d(av_inv_q(stream->avg_frame_rate)) : 1.0 / 30;
    if (movie->started) movie_wait(movie, timestamp);
    if (movie->stopped) return true;
    // clang-format off
    if (
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
        !uploaded &&
#endif
        !SDL_UpdateYUVTexture(movie->texture, NULL, frame->data[0], frame->linesize[0],
            frame->data[1], frame->linesize[1], frame->data[2], frame->linesize[2])) return false;
    // clang-format on
    SDL_SetRenderLogicalPresentation(movie->renderer, frame->width, frame->height, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    SDL_SetRenderDrawColor(movie->renderer, 0, 0, 0, 255);
    SDL_RenderClear(movie->renderer);
    if (!SDL_RenderTexture(movie->renderer, movie->texture, NULL, NULL)
        || !MOVIE_PRESENT(BENCH_PATH_MOVIE, SDL_RenderPresent(movie->renderer))) return false;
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
        bool ok =
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
            !(movie->replacement && (movie->frame->flags & AV_FRAME_FLAG_CORRUPT)) &&
#endif
            (video ? movie_video(movie, movie->frame) : movie_audio(movie, movie->frame));
        av_frame_unref(movie->frame);
        if (!ok) return false;
        if (movie->stopped) return true;
    }
    return result == AVERROR(EAGAIN) || result == AVERROR_EOF;
}

static bool movie_decode(Movie* movie, AVCodecContext* decoder, const AVPacket* packet, bool video)
{
    int result = avcodec_send_packet(decoder, packet);
    if (result < 0) return false;
    return movie_receive(movie, decoder, video);
}

#ifdef ARC_MOVIE_REPLACEMENT_LAYER
#include "modern_movie_replacement.inc"
#endif

static int movie_play(const char* path, TigMovieFlags flags, int sound_track)
{
    if (modern_tutorial_skip_movie(path)) return TIG_OK;
    movie_quit = false;
    Movie movie = {0};
    movie.video_index = movie.audio_index = -1;
    movie.ignore_keys = (flags & TIG_MOVIE_IGNORE_KEYBOARD) != 0;
    if (!path || tig_video_renderer_get(&movie.renderer) != TIG_OK) return TIG_ERR_INVALID_PARAM;
    int result = TIG_ERR_IO;
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    movie.replacement = modern_media_movie_path(path);
    if (movie.replacement) {
        movie.renderer_limit = SDL_GetNumberProperty(SDL_GetRendererProperties(movie.renderer),
            SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 0);
        if (!movie_preflight(&movie, path, sound_track))
            goto cleanup;
    } else
#endif
    {
        if (avformat_open_input(&movie.format, path, NULL, NULL) < 0) goto cleanup;
        if (avformat_find_stream_info(movie.format, NULL) < 0) goto cleanup;
        for (unsigned i = 0; i < movie.format->nb_streams; i++) {
            AVStream* stream = movie.format->streams[i];
            if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO && movie.video_index < 0) movie.video_index = i;
            if (stream->codecpar->codec_type == AVMEDIA_TYPE_AUDIO && stream->id == sound_track) movie.audio_index = i;
        }
        if (movie.video_index < 0) goto cleanup;
        movie.video = movie_decoder(movie.format->streams[movie.video_index]);
        if (movie.audio_index >= 0) movie.audio = movie_decoder(movie.format->streams[movie.audio_index]);
        movie.frame = av_frame_alloc();
        movie.packet = av_packet_alloc();
        if (!movie.video || (movie.audio_index >= 0 && !movie.audio) || !movie.frame || !movie.packet) goto cleanup;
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
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    if (movie.replacement && !movie.stopped) {
        movie_events(&movie);
        if (!movie.stopped) {
            movie.first_uploaded = true;
            ok = movie_video(&movie, movie.frame);
        }
        av_frame_unref(movie.frame);
        if (ok && movie.audio && !movie.stopped)
            ok = movie_receive(&movie, movie.audio, false);
    }
#endif
    while (ok && !movie.stopped && (read_result = av_read_frame(movie.format, movie.packet)) >= 0) {
        movie_events(&movie);
        // clang-format off
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
        if (!movie.stopped && movie.replacement && (movie.packet->flags & AV_PKT_FLAG_CORRUPT)) {
            movie.replacement_error = "corrupt_packet";
            ok = false;
        } else
#endif
        if (!movie.stopped && movie.packet->stream_index == movie.video_index) {
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
            if (movie.replacement) movie.video_packets++;
#endif
            ok = movie_decode(&movie, movie.video, movie.packet, true);
        } else if (!movie.stopped && movie.audio && movie.packet->stream_index == movie.audio_index) {
            ok = movie_decode(&movie, movie.audio, movie.packet, false);
        }
        // clang-format on
        av_packet_unref(movie.packet);
        if (!ok) {
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
            if (movie.replacement && !movie.replacement_error)
                movie.replacement_error = "decode_or_render";
#endif
            break;
        }
    }
    if (ok && !movie.stopped && read_result == AVERROR_EOF) {
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
        if (movie.replacement && movie.video_packets != movie.expected_packets) {
            movie.replacement_error = "truncated";
            ok = false;
        } else
#endif
        {
            ok = movie_decode(&movie, movie.video, NULL, true);
            if (ok && movie.audio) ok = movie_decode(&movie, movie.audio, NULL, false);
            if (ok && movie.started) {
                movie_wait(&movie, movie.end_time);
                movie_finish_audio(&movie);
            }
        }
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    } else if (ok && !movie.stopped && movie.replacement) {
        movie.replacement_error = "read";
#endif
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
        SDL_RenderClear(movie.renderer);
        MOVIE_PRESENT(BENCH_PATH_MOVIE_END, SDL_RenderPresent(movie.renderer));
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
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
        if (movie.replacement) {
            if (movie.replacement_error)
                SDL_Log("Replacement movie refused: reason=%s", movie.replacement_error);
            else if (movie.started || movie.texture)
                SDL_Log("Replacement movie refused: reason=decode_or_render");
        } else
#endif
        {
            SDL_Log("Cannot play movie %s: %s", path, SDL_GetError());
        }
    }
    SDL_DestroyAudioStream(movie.sound);
    SDL_DestroyTexture(movie.texture);
    av_packet_free(&movie.packet); av_frame_free(&movie.frame);
    avcodec_free_context(&movie.video); avcodec_free_context(&movie.audio);
    avformat_close_input(&movie.format);
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    if (movie.request && SDL_GetAtomicInt(&movie.request->state) == MOVIE_CLAIMED)
        movie_request_clear(movie.request);
    movie_request_release(movie.request);
#endif
    return result;
}

void modern_movie_init(void)
{
    movie_quit = false;
    tig_movie_set_player(movie_play);
}
