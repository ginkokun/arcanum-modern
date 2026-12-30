/* Race ownership checks without SDL. The real native worker checks an actual
 * candidate list of tiny generated Binks; a hook delays terminal publication. */
#undef NDEBUG
#include "ui/modern_movie_worker.h"
#include <assert.h>
#include <libavformat/avformat.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <time.h>
#endif

static void test_before_publish(MovieFile* file);
static bool test_regular(const char* path, int64_t* size);
static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options);
static void test_close(AVFormatContext** format);
#define MOVIE_FILE_BEFORE_PUBLISH test_before_publish
#define MOVIE_FILE_REGULAR test_regular
#define avformat_open_input test_open
#define avformat_close_input test_close
#include "../source/src/ui/modern_movie_worker.c"
#undef avformat_close_input
#undef avformat_open_input
#undef MOVIE_FILE_BEFORE_PUBLISH
#undef MOVIE_FILE_REGULAR

static atomic_bool entered, release_probe;
static atomic_int opens, closes;
static _Atomic(AVFormatContext*) opened_context;
static bool all_missing;
static int missing_lookups; /* worker only, read by main after DONE */

static void delay(void)
{
#ifdef _WIN32
    Sleep(1);
#else
    struct timespec time = { 0, 1000000 };
    nanosleep(&time, NULL);
#endif
}

static bool test_regular(const char* path, int64_t* size)
{
    if (all_missing) {
        atomic_store(&entered, true);
        while (!atomic_load(&release_probe))
            delay();
        static const char* const expected[] = { "800/missing.bik", "1080/missing.bik", "1440/missing.bik", "missing.bik" };
        assert(missing_lookups < 4 && !strcmp(path, expected[missing_lookups++]));
    }
    return movie_file_regular(path, size);
}

static void test_before_publish(MovieFile* file)
{
    if (all_missing) return;
    assert(file->usable && file->variant == 1 && file->packet_count == 1);
    assert(file->format == atomic_load(&opened_context));
    atomic_store(&entered, true);
    while (!atomic_load(&release_probe)) delay();
}

static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options)
{
    assert(!strcmp(path, "n6-1080.bik")); // prior missing and later valid paths must not open
    assert(atomic_fetch_add(&opens, 1) == 0);
    int result = avformat_open_input(format, path, input, options);
    assert(result == 0 && *format != NULL);
    atomic_store(&opened_context, *format);
    return result;
}

static void test_close(AVFormatContext** format)
{
    if (*format) {
        assert(*format == atomic_load(&opened_context));
        assert(atomic_fetch_add(&closes, 1) == 0);
    }
    avformat_close_input(format);
}

// Two constant-plane BIKk pictures, no audio, no external/game data.
static void put32(FILE* file, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i)
        assert(fputc((value >> (8 * i)) & 255, file) != EOF);
}
static void make_fixture(const char* path)
{
    FILE* file = fopen(path, "wb");
    assert(file && fwrite("BIKk", 1, 4, file) == 4);
    const uint32_t words[] = { 80, 2, 16, 2, 16, 16, 30, 1, 0, 0, 0, 57, 73,
        0, 81, 257, 257, 0, 83, 257, 257 };
    for (unsigned i = 0; i < sizeof(words) / sizeof(words[0]); ++i)
        put32(file, words[i]);
    assert(fclose(file) == 0);
}

static void wait_true(atomic_bool* value, bool target)
{
    for (int i = 0; i < 5000 && atomic_load(value) != target; ++i)
        delay();
    assert(atomic_load(value) == target);
}

int main(void)
{
    make_fixture("n6-1080.bik");
    make_fixture("n6-1440.bik");
    for (int i = 0; i < 30; ++i) {
        atomic_store(&entered, false);
        atomic_store(&release_probe, false);
        atomic_store(&opens, 0);
        atomic_store(&closes, 0);
        atomic_store(&opened_context, NULL);
        const char* paths[MOVIE_CANDIDATE_COUNT] = { "missing-800.bik", "n6-1080.bik", "n6-1440.bik", NULL };
        MovieFile* file = movie_file_start_candidates(paths, 0, 1024, 16, 16);
        assert(file);
        wait_true(&entered, true);
        assert(movie_file_poll(file, false) == MOVIE_FILE_RUNNING);
        assert(atomic_load(&opens) == 1 && atomic_load(&closes) == 0);
        assert(!movie_file_start("second.bik", 0, 1024));
        if (i % 2 == 0) {
            // Main wins terminal CAS; no subsequent access to file.
            assert(movie_file_poll(file, true) == MOVIE_FILE_ABANDONED);
            assert(!movie_file_start("second.bik", 0, 1024));
            atomic_store(&release_probe, true);
            wait_true(&movie_file_busy, false);
        } else {
            // Worker wins terminal CAS; main owns the same open context and
            // cached first picture packet, and frees them exactly once.
            atomic_store(&release_probe, true);
            for (int n = 0; n < 5000 && atomic_load(&file->state) != MOVIE_FILE_DONE; ++n)
                delay();
            assert(movie_file_poll(file, true) == MOVIE_FILE_DONE);
            assert(movie_file_usable(file) && movie_file_format(file) == atomic_load(&opened_context));
            assert(file->packet_next == 0 && file->packet_count == 1);
            AVPacket* packet = av_packet_alloc();
            assert(packet && movie_file_read(file, packet) == 0 && packet->size == 16 && file->packet_next == 1);
            av_packet_free(&packet);
            movie_file_close(file);
        }
        assert(!movie_file_is_busy() && atomic_load(&opens) == 1 && atomic_load(&closes) == 1);
    }
    assert(remove("n6-1080.bik") == 0 && remove("n6-1440.bik") == 0);
    puts("PASS: 30 actual candidate-list Bink races, both terminal CAS orders, one open/close/owner/worker each");
    /* Preserve upstream's all-missing four-variant ordering and native race
     * coverage using the fork's existing explicit candidate-list API. */
    all_missing = true;
    for (int i = 0; i < 30; ++i) {
        atomic_store(&entered, false);
        atomic_store(&release_probe, false);
        atomic_store(&opens, 0);
        atomic_store(&closes, 0);
        atomic_store(&opened_context, NULL);
        missing_lookups = 0;
        const char* paths[MOVIE_CANDIDATE_COUNT] = { "800/missing.bik", "1080/missing.bik", "1440/missing.bik", "missing.bik" };
        MovieFile* file = movie_file_start_candidates(paths, 0, 1024, 800, 600);
        assert(file);
        wait_true(&entered, true);
        assert(movie_file_poll(file, false) == MOVIE_FILE_RUNNING);
        assert(!movie_file_start("second.bik", 0, 1024));
        if (i % 2 == 0) {
            assert(movie_file_poll(file, true) == MOVIE_FILE_ABANDONED);
            assert(!movie_file_start("second.bik", 0, 1024));
            atomic_store(&release_probe, true);
            wait_true(&movie_file_busy, false);
        } else {
            atomic_store(&release_probe, true);
            for (int n = 0; n < 5000 && atomic_load(&file->state) != MOVIE_FILE_DONE; ++n)
                delay();
            assert(movie_file_poll(file, true) == MOVIE_FILE_DONE);
            assert(!movie_file_usable(file) && missing_lookups == 4);
            movie_file_close(file);
        }
        assert(!movie_file_is_busy() && atomic_load(&opens) == 0 && atomic_load(&closes) == 0);
    }
    puts("PASS: 30 all-missing candidate-list races, each size once and loose last, both terminal CAS orders and one worker maximum");
    return 0;
}
