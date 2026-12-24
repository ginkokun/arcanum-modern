#include "ui/modern_movie_worker.h"

#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <windows.h>
#include <process.h>
#else
#include <pthread.h>
#endif
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>

struct MovieFile {
    const char* path;
    char* paths[MOVIE_CANDIDATE_COUNT];
    unsigned variant;
    int output_width, output_height;
    int64_t expected_packets;
    int sound_track;
    int64_t texture_limit;

    atomic_int state;
    bool usable;
    const char* problem;

    AVFormatContext* format;
    // At most one sound and one picture packet, read during the check.
    AVPacket* packets[2];
    int packet_count;
    int packet_next;
};

// A blocked system call cannot be cancelled. No SDL code or state belongs to
// this worker, which may outlive SDL_Quit. Only a terminal CAS transfers ownership.
static atomic_bool movie_file_busy;
// Static literal reasons only. Main can snapshot these even after abandoning
// a file; it never dereferences the abandoned request.
static _Atomic(const char*) movie_refusals[MOVIE_CANDIDATE_COUNT];
const char* movie_file_refusal(unsigned variant) { return atomic_load(&movie_refusals[variant]); }
bool movie_file_is_busy(void) { return atomic_load(&movie_file_busy); }
void movie_file_selection(MovieFile* file, unsigned* variant, int* output_width, int* output_height)
{
    *variant = file->variant;
    *output_width = file->output_width;
    *output_height = file->output_height;
}
int64_t movie_file_packet_count(MovieFile* file) { return file->expected_packets; }

static int movie_file_interrupted(void* context)
{
    MovieFile* file = context;
    return atomic_load(&file->state) == MOVIE_FILE_ABANDONED;
}

static void movie_file_clear(MovieFile* file)
{
    if (file == NULL) {
        return;
    }
    for (int i = 0; i < file->packet_count; i++) {
        av_packet_free(&file->packets[i]);
    }
    avformat_close_input(&file->format);
    file->packet_count = file->packet_next = 0;
}

void movie_file_close(MovieFile* file)
{
    if (!file) return;
    movie_file_clear(file);
    for (unsigned i = 0; i < MOVIE_CANDIDATE_COUNT; ++i)
        free(file->paths[i]);
    free(file);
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
static const char* movie_file_header(MovieFile* file)
{
    file->format = avformat_alloc_context();
    if (file->format == NULL) {
        return "memory";
    }
    file->format->interrupt_callback = (AVIOInterruptCB) { movie_file_interrupted, file };
    const AVInputFormat* input = av_find_input_format("bink");
    if (!input || avformat_open_input(&file->format, file->path, input, NULL) < 0) {
        return "open_or_format";
    }
    AVStream* video = movie_file_stream(file, AVMEDIA_TYPE_VIDEO);
    if (!video || video->codecpar->codec_id != AV_CODEC_ID_BINKVIDEO
        || (video->codecpar->codec_tag & 0xFFFFFF) != MKTAG('B', 'I', 'K', 0)) return "format";
    int w = video->codecpar->width, h = video->codecpar->height;
    if (w <= 0 || h <= 0 || w > 3840 || h > 2160
        || (file->texture_limit > 0 && (w > file->texture_limit || h > file->texture_limit))) return "dimensions";
    int count = avformat_index_get_entries_count(video);
    if (count <= 0 || video->duration != count) return "index";
    const AVIndexEntry* first = avformat_index_get_entry(video, 0);
    const AVIndexEntry* last = avformat_index_get_entry(video, count - 1);
    int64_t pos = avio_tell(file->format->pb), size = avio_size(file->format->pb);
    if (!first || !last || first->pos < 0 || pos < first->pos || last->pos < first->pos
        || last->size <= 0 || size < pos) return "index";
    int64_t extent = size - (pos - first->pos);
    if (last->pos > extent || last->size > extent - last->pos) return "truncated";
    file->expected_packets = count;
    return NULL;
}

static bool movie_file_decodes(MovieFile* file, AVStream* stream, const AVPacket* packet)
{
    const AVCodec* codec = avcodec_find_decoder(stream->codecpar->codec_id);
    AVCodecContext* context = codec != NULL ? avcodec_alloc_context3(codec) : NULL;
    AVFrame* frame = av_frame_alloc();
    bool ok = false;
    if (context) {
        context->err_recognition = AV_EF_EXPLODE;
        if (stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO) context->max_pixels = 3840 * 2160;
    }
    if (context != NULL && frame != NULL
        && avcodec_parameters_to_context(context, stream->codecpar) >= 0
        && avcodec_open2(context, codec, NULL) >= 0
        && avcodec_send_packet(context, packet) >= 0) {
        int result = avcodec_receive_frame(context, frame);
        ok = (result >= 0 && !(frame->flags & AV_FRAME_FLAG_CORRUPT))
            || (result == AVERROR(EAGAIN) && stream->codecpar->codec_type == AVMEDIA_TYPE_AUDIO);
        if (ok && stream->codecpar->codec_type == AVMEDIA_TYPE_VIDEO)
            ok = frame->width > 0 && frame->height > 0 && frame->width <= 3840 && frame->height <= 2160
                && (file->texture_limit <= 0 || (frame->width <= file->texture_limit && frame->height <= file->texture_limit));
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
    if (audio && audio->codecpar->sample_rate <= 0) {
        file->problem = "first_audio";
        return false;
    }
    while (file->packet_count < (int)(sizeof(file->packets) / sizeof(file->packets[0]))) {
        AVPacket* packet = av_packet_alloc();
        if (packet == NULL) {
            return false;
        }
        file->packets[file->packet_count++] = packet;

        AVStream* stream;
        do {
            av_packet_unref(packet);
            if (movie_file_interrupted(file) || av_read_frame(file->format, packet) < 0) {
                return false;
            }
            stream = file->format->streams[packet->stream_index];
            if (packet->flags & AV_PKT_FLAG_CORRUPT) {
                file->problem = stream == audio ? "first_audio" : "first_frame";
                return false;
            }
        } while (stream != video && stream != audio);

        if ((packet->flags & AV_PKT_FLAG_CORRUPT) != 0 || !movie_file_decodes(file, stream, packet)) {
            file->problem = stream == audio ? "first_audio" : "first_frame";
            return false;
        }
        if (stream == video) {
            return true;
        }
    }
    return false;
}

// Probe regular files only, including UTF-8 paths on Windows.
static bool movie_file_regular(const char* path, int64_t* size)
{
#ifdef _WIN32
    int length = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, NULL, 0);
    if (!length) return false;
    wchar_t* wide = malloc((size_t)length * sizeof(*wide));
    struct _stat64 info;
    bool regular = wide != NULL
        && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, length)
        && _wstat64(wide, &info) == 0 && (info.st_mode & _S_IFMT) == _S_IFREG;
    free(wide);
    if (regular) *size = info.st_size;
    return regular;
#else
    struct stat info;
    bool regular = stat(path, &info) == 0 && S_ISREG(info.st_mode);
    if (regular) *size = info.st_size;
    return regular;
#endif
}

#ifndef MOVIE_FILE_REGULAR
#define MOVIE_FILE_REGULAR movie_file_regular
#endif

// A refused candidate is cleaned on the worker, before it publishes DONE.
static bool movie_file_try(MovieFile* file, unsigned variant, unsigned* small)
{
    if (!file->paths[variant] || movie_file_interrupted(file)) return false;
    file->path = file->paths[variant];
    file->variant = variant;
    file->problem = NULL;
    int64_t size;
    if (!MOVIE_FILE_REGULAR(file->path, &size) || movie_file_interrupted(file)) return false;
    file->problem = size == 0 ? "empty" : movie_file_header(file);
    if (!file->problem) {
        AVCodecParameters* video = movie_file_stream(file, AVMEDIA_TYPE_VIDEO)->codecpar;
        if (small && video->width < file->output_width && video->height < file->output_height) {
            *small |= 1u << variant;
        } else if (movie_file_first_picture(file)) {
            return true;
        } else {
            if (!file->problem) file->problem = "first_frame";
        }
    }
    if (file->problem && !movie_file_interrupted(file)) atomic_store(&movie_refusals[variant], file->problem);
    movie_file_clear(file);
    return false;
}

static bool movie_file_check(MovieFile* file)
{
    unsigned small = 0;
    for (unsigned i = 0; i < MOVIE_PRESET_COUNT; ++i)
        if (movie_file_try(file, i, &small)) return true;
    for (unsigned i = MOVIE_PRESET_COUNT; i-- > 0;)
        if ((small & (1u << i)) && movie_file_try(file, i, NULL)) return true;
    if (movie_file_try(file, MOVIE_PRESET_COUNT, NULL)) return true;
    for (unsigned i = 0; !file->problem && i < MOVIE_CANDIDATE_COUNT; ++i)
        file->problem = movie_file_refusal(i);
    return false;
}

// Test-only observation point, immediately before terminal publication.
#ifndef MOVIE_FILE_BEFORE_PUBLISH
#define MOVIE_FILE_BEFORE_PUBLISH(file) ((void)0)
#endif
static void movie_file_worker(MovieFile* file)
{
    file->usable = movie_file_check(file);
    MOVIE_FILE_BEFORE_PUBLISH(file);
    int expected = MOVIE_FILE_RUNNING;
    if (atomic_compare_exchange_strong(&file->state, &expected, MOVIE_FILE_DONE)) {
        // The main thread owns the file now. Do not even read it hereafter.
        return;
    }
    // Main already chose the original; this worker owns the abandoned file.
    movie_file_close(file);
    atomic_store(&movie_file_busy, false);
}

#ifdef _WIN32
static unsigned __stdcall movie_file_thread(void* context)
{
    movie_file_worker(context);
    return 0;
}
#else
static void* movie_file_thread(void* context)
{
    movie_file_worker(context);
    return NULL;
}
#endif

MovieFile* movie_file_start_candidates(const char* const paths[MOVIE_CANDIDATE_COUNT],
    int sound_track, int64_t texture_limit, int output_width, int output_height)
{
    bool expected = false;
    if (!atomic_compare_exchange_strong(&movie_file_busy, &expected, true)) return NULL;
    for (unsigned i = 0; i < MOVIE_CANDIDATE_COUNT; ++i)
        atomic_store(&movie_refusals[i], NULL);
    MovieFile* file = calloc(1, sizeof(*file));
    if (file != NULL) {
        atomic_init(&file->state, MOVIE_FILE_RUNNING);
        file->sound_track = sound_track;
        file->texture_limit = texture_limit;
        file->output_width = output_width;
        file->output_height = output_height;
        for (unsigned i = 0; i < MOVIE_CANDIDATE_COUNT; ++i) {
            if (!paths[i]) continue;
            size_t length = strlen(paths[i]) + 1;
            file->paths[i] = malloc(length);
            if (!file->paths[i]) goto failed;
            memcpy(file->paths[i], paths[i], length);
        }
        {
#ifdef _WIN32
            uintptr_t thread = _beginthreadex(NULL, 0, movie_file_thread, file, 0, NULL);
            if (thread) {
                CloseHandle((HANDLE)thread);
                return file;
            }
#else
            pthread_attr_t attr;
            if (pthread_attr_init(&attr) == 0) {
                pthread_t thread;
                int result = pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
                if (result == 0) result = pthread_create(&thread, &attr, movie_file_thread, file);
                pthread_attr_destroy(&attr);
                if (result == 0) return file;
            }
#endif
        }
    }
failed:
    movie_file_close(file);
    atomic_store(&movie_file_busy, false);
    return NULL;
}

MovieFile* movie_file_start(const char* path, int sound_track, int64_t texture_limit)
{
    const char* paths[MOVIE_CANDIDATE_COUNT] = { NULL, NULL, NULL, path };
    return movie_file_start_candidates(paths, sound_track, texture_limit, 0, 0);
}

MovieFileState movie_file_poll(MovieFile* file, bool deadline)
{
    int expected = MOVIE_FILE_RUNNING;
    if (deadline) {
        if (atomic_compare_exchange_strong(&file->state, &expected, MOVIE_FILE_ABANDONED)) {
            // The worker owns the file; do not touch it after this CAS.
            return MOVIE_FILE_ABANDONED;
        }
    } else {
        expected = atomic_load(&file->state);
    }
    if (expected == MOVIE_FILE_DONE) atomic_store(&movie_file_busy, false);
    return expected;
}

bool movie_file_usable(MovieFile* file) { return file->usable; }
const char* movie_file_problem(MovieFile* file) { return file->problem; }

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
