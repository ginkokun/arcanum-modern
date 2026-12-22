// Fork replacement request worker. Included by modern_movie.c only when enabled.
// clang-format off
static AVCodecContext* movie_replacement_decoder(AVStream* stream)
{
    const AVCodec* codec = avcodec_find_decoder(stream->codecpar->codec_id);
    if (!codec) return NULL;
    AVCodecContext* context = avcodec_alloc_context3(codec);
    if (!context) return NULL;
    context->err_recognition = AV_EF_EXPLODE;
    if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO)
        context->max_pixels = MODERN_MEDIA_MOVIE_MAX_WIDTH * MODERN_MEDIA_MOVIE_MAX_HEIGHT;
    if (avcodec_parameters_to_context(context, stream->codecpar) < 0
        || avcodec_open2(context, codec, NULL) < 0) avcodec_free_context(&context);
    return context;
}

enum {
    MOVIE_PENDING,
    MOVIE_READY,
    MOVIE_CLAIMED,
    MOVIE_EXPIRED,
};

enum { MOVIE_LOOSE = MODERN_MEDIA_MOVIE_PRESETS };

struct MovieRequest {
    SDL_AtomicInt state;
    SDL_AtomicInt refs;
    Uint64 deadline;
    int sound_track;
    Sint64 renderer_limit;
    int output_width, output_height;
    char movie[TIG_MAX_PATH];
    // The file being checked: a preset index, or MOVIE_LOOSE.
    char path[TIG_MAX_PATH];
    unsigned variant;
    // Static strings, readable by the caller while the worker still runs.
    void* refused[MODERN_MEDIA_MOVIE_PRESETS + 1];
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

static bool movie_open_replacement(MovieRequest* request)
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

    return movie_replacement_structure(request, request->format->streams[request->video_index]);
}

static bool movie_read_first(MovieRequest* request)
{
    AVStream* video = request->format->streams[request->video_index];
    request->error = "first_frame";
    request->video = movie_replacement_decoder(video);
    if (request->audio_index >= 0) {
        AVStream* audio = request->format->streams[request->audio_index];
        if (audio->codecpar->sample_rate <= 0)
            return false;
        request->audio = movie_replacement_decoder(audio);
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

// Leaves an accepted file open for playback. A file that is sound but too small
// for the output is only noted in `small` when the caller asks for that.
static bool movie_try_variant(MovieRequest* request, unsigned variant, unsigned* small)
{
    movie_request_clear(request);
    request->video_index = request->audio_index = -1;
    request->variant = variant;
    request->error = NULL;
    bool named = variant == MOVIE_LOOSE
        ? SDL_strlcpy(request->path, request->movie, sizeof(request->path)) < sizeof(request->path)
        : modern_media_movie_preset_path(request->movie, variant, request->path, sizeof(request->path));
    if (!named || movie_replacement_interrupted(request))
        return false;
    if (movie_open_replacement(request)) {
        const AVCodecParameters* video = request->format->streams[request->video_index]->codecpar;
        if (small && !modern_media_movie_covers(video->width, video->height,
                request->output_width, request->output_height)) {
            *small |= 1u << variant;
            return false;
        }
        if (movie_read_first(request))
            return true;
    }
    // A file cut short by the deadline is slow, not damaged.
    if (!movie_replacement_interrupted(request))
        SDL_SetAtomicPointer(&request->refused[variant], (void*)request->error);
    return false;
}

// Presets are ordered by size, so the first one that covers the output is the
// smallest and larger files stay unopened. Every attempt shares one deadline.
static bool movie_select_variant(MovieRequest* request)
{
    unsigned small = 0;
    for (unsigned i = 0; i < MODERN_MEDIA_MOVIE_PRESETS; i++)
        if (movie_try_variant(request, i, &small))
            return true;
    for (unsigned i = MODERN_MEDIA_MOVIE_PRESETS; i-- > 0;)
        if ((small & (1u << i)) && movie_try_variant(request, i, NULL))
            return true;
    if (movie_try_variant(request, MOVIE_LOOSE, NULL))
        return true;
    // A missing loose file must not hide why a preset was refused.
    for (unsigned i = 0; !request->error && i < MODERN_MEDIA_MOVIE_PRESETS; i++)
        request->error = SDL_GetAtomicPointer(&request->refused[i]);
    return false;
}

#ifdef _WIN32
static unsigned __stdcall movie_preflight_worker(void* context)
#else
static void* movie_preflight_worker(void* context)
#endif
{
    MovieRequest* request = context;
    if (!movie_replacement_interrupted(request))
        request->ok = movie_select_variant(request);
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
    if (SDL_strlcpy(request->movie, path, sizeof(request->movie)) >= sizeof(request->movie)) {
        av_free(request);
        SDL_SetAtomicInt(&movie_worker_busy, 0);
        return false;
    }
    request->deadline = now + 2 * SDL_NS_PER_SECOND;
    request->renderer_limit = movie->renderer_limit;
    request->sound_track = sound_track;
    // Window size changes, such as a new monitor, reach SDL through its events.
    // An unknown size counts as covered and selects the smallest file.
    SDL_PumpEvents();
    if (!SDL_GetRenderOutputSize(movie->renderer, &request->output_width, &request->output_height))
        request->output_width = request->output_height = 0;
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
    for (unsigned i = 0; i <= MOVIE_LOOSE; i++) {
        const char* refused = SDL_GetAtomicPointer(&request->refused[i]);
        if (refused)
            SDL_Log("Replacement movie variant refused: preset=%s reason=%s", modern_media_movie_preset(i), refused);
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
    SDL_Log("Replacement movie: preset=%s size=%dx%d output=%dx%d", modern_media_movie_preset(request->variant),
        movie->frame->width, movie->frame->height, request->output_width, request->output_height);
    return true;
}
// clang-format on
