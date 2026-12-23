#include "ui/modern_movie_file.h"

#include <SDL3/SDL.h>
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <tig/tig.h>

// Folders in ascending picture size. The first file that fills the output is
// therefore the smallest one that does.
static const char* const movie_presets[] = { "800/", "1080/", "1440/" };

struct MovieFile {
    char name[TIG_MAX_PATH];
    int sound_track;
    int output_width;
    int output_height;
    Sint64 texture_limit;

    // The worker owns everything here until `finished`. A caller that gives up
    // sets `abandoned` instead, and the worker frees the file.
    SDL_Mutex* lock;
    SDL_Condition* signal;
    bool finished;
    bool usable;
    SDL_AtomicInt abandoned;
    Uint64 deadline;

    AVFormatContext* format;
    // At most one sound and one picture packet, read during the check.
    AVPacket* packets[2];
    int packet_count;
    int packet_next;
};

// A system call that hangs cannot be cancelled. Keep one worker at most, so a
// dead disk costs the wait once and later movies go straight to the original.
static SDL_AtomicInt movie_file_busy;
static MovieFile* movie_file_prepared;

// An abandoned worker may outlive SDL_Quit, so it must not reach the SDL clock
// or log: check `abandoned` first, and log only when not interrupted.
static int movie_file_interrupted(void* context)
{
    MovieFile* file = context;
    return SDL_GetAtomicInt(&file->abandoned)
        || (file->deadline != 0 && SDL_GetTicksNS() >= file->deadline);
}

static void movie_file_clear(MovieFile* file)
{
    for (int i = 0; i < file->packet_count; i++) {
        av_packet_free(&file->packets[i]);
    }
    file->packet_count = 0;
    avformat_close_input(&file->format);
}

void movie_file_close(MovieFile* file)
{
    if (file == NULL) {
        return;
    }
    movie_file_clear(file);
    SDL_DestroyCondition(file->signal);
    SDL_DestroyMutex(file->lock);
    SDL_free(file);
}

// The first picture stream and the last matching sound stream, as in the player.
static AVStream* movie_file_stream(MovieFile* file, enum AVMediaType type)
{
    AVStream* found = NULL;
    for (unsigned i = 0; i < file->format->nb_streams; i++) {
        AVStream* stream = file->format->streams[i];
        if (stream->codecpar->codec_type == type
            && (type == AVMEDIA_TYPE_VIDEO ? found == NULL : stream->id == file->sound_track)) {
            found = stream;
        }
    }
    return found;
}

// Opens the file and checks its header. Returns why it is unusable, or NULL.
static const char* movie_file_header(MovieFile* file, const char* path)
{
    file->format = avformat_alloc_context();
    if (file->format == NULL) {
        return "memory";
    }
    file->format->interrupt_callback = (AVIOInterruptCB) { movie_file_interrupted, file };
    if (avformat_open_input(&file->format, path, NULL, NULL) < 0) {
        return "format";
    }

    AVStream* video = movie_file_stream(file, AVMEDIA_TYPE_VIDEO);
    if (video == NULL) {
        return "no picture";
    }
    if (file->texture_limit > 0
        && (video->codecpar->width > file->texture_limit || video->codecpar->height > file->texture_limit)) {
        return "too large for the renderer";
    }

    // The last picture must lie inside the file. The index counts from the
    // Bink header, which some files keep behind a prefix.
    int count = avformat_index_get_entries_count(video);
    const AVIndexEntry* first = avformat_index_get_entry(video, 0);
    const AVIndexEntry* last = avformat_index_get_entry(video, count - 1);
    int64_t prefix = first != NULL ? avio_tell(file->format->pb) - first->pos : 0;
    if (first == NULL || last == NULL || prefix < 0
        || last->pos + last->size > avio_size(file->format->pb) - prefix) {
        return "truncated";
    }
    return NULL;
}

static bool movie_file_decodes(AVStream* stream, const AVPacket* packet)
{
    const AVCodec* codec = avcodec_find_decoder(stream->codecpar->codec_id);
    AVCodecContext* context = codec != NULL ? avcodec_alloc_context3(codec) : NULL;
    AVFrame* frame = av_frame_alloc();
    bool ok = false;
    if (context != NULL && frame != NULL
        && avcodec_parameters_to_context(context, stream->codecpar) >= 0
        && avcodec_open2(context, codec, NULL) >= 0
        && avcodec_send_packet(context, packet) >= 0) {
        int result = avcodec_receive_frame(context, frame);
        ok = result >= 0
            || (result == AVERROR(EAGAIN) && stream->codecpar->codec_type == AVMEDIA_TYPE_AUDIO);
    }
    av_frame_free(&frame);
    avcodec_free_context(&context);
    return ok;
}

// Decodes up to the first picture and keeps those packets for playback, so the
// player neither reopens nor rereads the file.
static bool movie_file_first_picture(MovieFile* file)
{
    AVStream* video = movie_file_stream(file, AVMEDIA_TYPE_VIDEO);
    AVStream* audio = movie_file_stream(file, AVMEDIA_TYPE_AUDIO);
    while (file->packet_count < (int)SDL_arraysize(file->packets)) {
        AVPacket* packet = av_packet_alloc();
        if (packet == NULL) {
            return false;
        }
        file->packets[file->packet_count++] = packet;

        AVStream* stream;
        do {
            av_packet_unref(packet);
            if (av_read_frame(file->format, packet) < 0) {
                return false;
            }
            stream = file->format->streams[packet->stream_index];
        } while (stream != video && stream != audio);

        if ((packet->flags & AV_PKT_FLAG_CORRUPT) != 0 || !movie_file_decodes(stream, packet)) {
            return false;
        }
        if (stream == video) {
            return true;
        }
    }
    return false;
}

// Leaves a usable file open. When `small` is given, a file that does not fill
// the output is closed again and reported there.
static bool movie_file_try(MovieFile* file, const char* folder, bool* small)
{
    char path[TIG_MAX_PATH];
    SDL_PathInfo info;
    int length = SDL_snprintf(path, sizeof(path), MODERN_MOVIE_DIR "%s%s", folder, file->name);
    if (length < 0 || (size_t)length >= sizeof(path) || movie_file_interrupted(file)
        || !SDL_GetPathInfo(path, &info) || info.type != SDL_PATHTYPE_FILE) {
        return false;
    }

    const char* problem = movie_file_header(file, path);
    if (problem == NULL && small != NULL) {
        const AVCodecParameters* picture = movie_file_stream(file, AVMEDIA_TYPE_VIDEO)->codecpar;
        *small = picture->width < file->output_width && picture->height < file->output_height;
        if (*small) {
            movie_file_clear(file);
            return false;
        }
    }
    if (problem == NULL && !movie_file_first_picture(file)) {
        problem = "first picture";
    }
    if (movie_file_interrupted(file)) {
        problem = NULL;
    } else if (problem == NULL) {
        SDL_Log("Replacement movie: %s", path);
        return true;
    }
    if (problem != NULL) {
        SDL_Log("Replacement movie skipped: %s: %s", path, problem);
    }
    movie_file_clear(file);
    return false;
}

// The smallest size that fills the output, else the largest one below it, else
// the file directly in the movie folder.
static bool movie_file_choose(MovieFile* file)
{
    bool small[SDL_arraysize(movie_presets)] = { false };
    for (int i = 0; i < (int)SDL_arraysize(movie_presets); i++) {
        if (movie_file_try(file, movie_presets[i], &small[i])) {
            return true;
        }
    }
    for (int i = (int)SDL_arraysize(movie_presets) - 1; i >= 0; i--) {
        if (small[i] && movie_file_try(file, movie_presets[i], NULL)) {
            return true;
        }
    }
    return movie_file_try(file, "", NULL);
}

static int SDLCALL movie_file_worker(void* context)
{
    MovieFile* file = context;
    bool usable = movie_file_choose(file);

    SDL_LockMutex(file->lock);
    bool abandoned = SDL_GetAtomicInt(&file->abandoned) != 0;
    file->usable = usable;
    file->finished = true;
    if (!abandoned) {
        SDL_SetAtomicInt(&movie_file_busy, 0);
    }
    SDL_SignalCondition(file->signal);
    SDL_UnlockMutex(file->lock);

    if (abandoned) {
        movie_file_close(file);
        SDL_SetAtomicInt(&movie_file_busy, 0);
    }
    return 0;
}

bool movie_file_prepare(const char* path, int sound_track)
{
    SDL_Renderer* renderer;
    if (tig_video_renderer_get(&renderer) != TIG_OK) {
        return false;
    }
    Uint64 deadline = SDL_GetTicksNS() + 2 * SDL_NS_PER_SECOND;
    if (!SDL_CompareAndSwapAtomicInt(&movie_file_busy, 0, 1)) {
        SDL_Log("Replacement movie skipped: an earlier file is still blocked");
        return false;
    }

    MovieFile* file = SDL_calloc(1, sizeof(*file));
    SDL_Thread* thread = NULL;
    if (file != NULL) {
        SDL_strlcpy(file->name, path + sizeof(MODERN_MOVIE_DIR) - 1, sizeof(file->name));
        file->sound_track = sound_track;
        file->deadline = deadline;
        file->texture_limit = SDL_GetNumberProperty(SDL_GetRendererProperties(renderer),
            SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 0);
        // A window moved to another screen reports its size through events. An
        // unknown size stays zero, which every file fills.
        SDL_PumpEvents();
        if (!SDL_GetRenderOutputSize(renderer, &file->output_width, &file->output_height)) {
            file->output_width = file->output_height = 0;
        }
        file->lock = SDL_CreateMutex();
        file->signal = SDL_CreateCondition();
        if (file->lock != NULL && file->signal != NULL) {
            // Hold the lock until the wait below. SDL_DetachThread still uses
            // the thread after marking it detached, and a worker that ended in
            // between would have freed it. The worker needs the lock to end.
            // SDL_CreateThread waits for the thread to start, not for files.
            SDL_LockMutex(file->lock);
            thread = SDL_CreateThread(movie_file_worker, "movie-file", file);
            if (thread == NULL) {
                SDL_UnlockMutex(file->lock);
            }
        }
    }
    if (thread == NULL) {
        movie_file_close(file);
        SDL_SetAtomicInt(&movie_file_busy, 0);
        return false;
    }
    SDL_DetachThread(thread);

    for (Uint64 now = SDL_GetTicksNS(); !file->finished && now < deadline; now = SDL_GetTicksNS()) {
        SDL_WaitConditionTimeout(file->signal, file->lock, (Sint32)SDL_NS_TO_MS(deadline - now) + 1);
    }
    bool finished = file->finished;
    if (!finished) {
        SDL_SetAtomicInt(&file->abandoned, 1);
    }
    SDL_UnlockMutex(file->lock);

    if (!finished) {
        SDL_Log("Replacement movie skipped: not ready within two seconds");
        return false;
    }
    if (!file->usable) {
        movie_file_close(file);
        return false;
    }
    file->deadline = 0;
    movie_file_close(movie_file_prepared);
    movie_file_prepared = file;
    return true;
}

MovieFile* movie_file_take(void)
{
    MovieFile* file = movie_file_prepared;
    movie_file_prepared = NULL;
    return file;
}

AVFormatContext* movie_file_format(MovieFile* file)
{
    return file->format;
}

int movie_file_read(MovieFile* file, AVPacket* packet)
{
    if (file->packet_next < file->packet_count) {
        av_packet_move_ref(packet, file->packets[file->packet_next++]);
        return 0;
    }
    return av_read_frame(file->format, packet);
}
