/* Plays generated Bink files through the game's movie call, the real player,
 * FFmpeg and SDL. Only the game library is replaced, because it needs game
 * data to start. Run it in an empty directory. */
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include <libavformat/avformat.h>
#include <tig/tig.h>

static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options);
static void test_close(AVFormatContext** format);
static bool test_path_info(const char* path, SDL_PathInfo* info);
static Sint64 test_texture_limit(SDL_PropertiesID props, const char* name, Sint64 fallback);
static bool test_picture(SDL_Renderer* renderer, int width, int height, SDL_RendererLogicalPresentation mode);
static bool test_sound(SDL_AudioStream* stream, const void* data, int length);
static bool test_extract(const char* path, char* physical);

#define avformat_open_input test_open
#define avformat_close_input test_close
#define SDL_GetPathInfo test_path_info
#define SDL_GetNumberProperty test_texture_limit
#include "../source/src/ui/modern_movie_file.c"
#undef SDL_GetPathInfo
#undef SDL_GetNumberProperty
#define SDL_SetRenderLogicalPresentation test_picture
#define SDL_PutAudioStreamData test_sound
#include "../source/src/ui/modern_movie.c"
#undef SDL_SetRenderLogicalPresentation
#undef SDL_PutAudioStreamData
#undef avformat_open_input
#undef avformat_close_input
#define tig_file_extract test_extract
#include "../source/src/game/gmovie.c"
#undef tig_file_extract

enum { ORIGINAL_WIDTH = 320,
    ORIGINAL_HEIGHT = 240 };

typedef enum Damage {
    SOUND,
    TRUNCATED,
    BAD_AUDIO,
    NOT_BINK,
    EMPTY,
    TRAILING_DATA,
} Damage;

static SDL_ThreadID main_thread;
static SDL_Window* window;
static SDL_Renderer* window_renderer;
static int (*player)(const char*, TigMovieFlags, int);
static SDL_Semaphore* release;
static SDL_AtomicInt still_open, replacement_opens;
static const char* hang_open;
static const char* hang_lookup;
static const char* slow_open;
static Uint32 slow_ms;
static Sint64 texture_limit;
static bool original_missing, skip_movie;
static int shown_width, shown_height, pictures, sounds, extractions, gsound_locks, silences;

static bool in(const char* path, const char* part)
{
    return part != NULL && strstr(path, part) != NULL;
}

static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options)
{
    if (in(path, MODERN_MOVIE_DIR)) {
        assert(SDL_GetCurrentThreadID() != main_thread);
        SDL_AddAtomicInt(&replacement_opens, 1);
        if (in(path, hang_open)) {
            SDL_WaitSemaphore(release);
        }
        if (in(path, slow_open)) {
            SDL_Delay(slow_ms);
        }
    }
    int result = avformat_open_input(format, path, input, options);
    if (result >= 0) {
        SDL_AddAtomicInt(&still_open, 1);
    }
    return result;
}

static void test_close(AVFormatContext** format)
{
    if (*format != NULL) {
        SDL_AddAtomicInt(&still_open, -1);
    }
    avformat_close_input(format);
}

static bool test_path_info(const char* path, SDL_PathInfo* info)
{
    assert(SDL_GetCurrentThreadID() != main_thread);
    if (in(path, hang_lookup)) {
        SDL_WaitSemaphore(release);
    }
    return SDL_GetPathInfo(path, info);
}

static Sint64 test_texture_limit(SDL_PropertiesID props, const char* name, Sint64 fallback)
{
    return texture_limit != 0 ? texture_limit : SDL_GetNumberProperty(props, name, fallback);
}

static bool test_picture(SDL_Renderer* renderer, int width, int height, SDL_RendererLogicalPresentation mode)
{
    if (mode == SDL_LOGICAL_PRESENTATION_LETTERBOX) {
        shown_width = width;
        shown_height = height;
        pictures++;
    }
    return SDL_SetRenderLogicalPresentation(renderer, width, height, mode);
}

static bool test_sound(SDL_AudioStream* stream, const void* data, int length)
{
    sounds++;
    return SDL_PutAudioStreamData(stream, data, length);
}

static bool test_extract(const char* path, char* physical)
{
    assert(strcmp(path, "movies\\test.bik") == 0);
    strcpy(physical, "original.bik");
    extractions++;
    return !original_missing;
}

void tig_movie_set_player(int (*function)(const char*, TigMovieFlags, int)) { player = function; }
int tig_movie_play(const char* path, TigMovieFlags flags, int sound_track) { return player(path, flags, sound_track); }
int tig_video_renderer_get(SDL_Renderer** result)
{
    *result = window_renderer;
    return TIG_OK;
}
int tig_video_fade(tig_color_t color, int steps, float duration, TigFadeFlags flags)
{
    (void)color;
    (void)steps;
    (void)duration;
    (void)flags;
    return TIG_OK;
}
void tig_ping(void) { SDL_PumpEvents(); }
int tig_message_dequeue(TigMessage* message)
{
    (void)message;
    return TIG_ERR_GENERIC;
}
int tig_message_post_quit(int code)
{
    (void)code;
    return TIG_OK;
}
bool tig_kb_is_key_pressed(SDL_Scancode key)
{
    (void)key;
    return false;
}
void tig_window_invalidate_rect(TigRect* rect) { (void)rect; }
bool mes_load(const char* path, mes_file_handle_t* handle)
{
    (void)path;
    (void)handle;
    return false;
}
bool mes_unload(mes_file_handle_t handle)
{
    (void)handle;
    return true;
}
bool mes_search(mes_file_handle_t handle, MesFileEntry* entry)
{
    (void)handle;
    (void)entry;
    return false;
}
void gsound_lock(void)
{
    assert(gsound_locks++ == 0);
    silences++;
}
void gsound_unlock(void) { assert(--gsound_locks == 0); }
bool modern_tutorial_skip_movie(const char* path)
{
    (void)path;
    return skip_movie;
}
void modern_ui_gamepad_barrier(void) { }

static void put(Uint8** out, Uint32 value)
{
    for (int i = 0; i < 4; i++) {
        *(*out)++ = (Uint8)(value >> 8 * i);
    }
}

/* Two pictures of one colour each, with an optional sound block in front. */
static void write_movie(const char* path, int width, int height, bool sound, Damage damage)
{
    enum { COUNT = 2 };
    Uint8 data[512] = { 0 };
    Uint8* out = data;
    /* A sound block states its decoded size; without the rest it is damaged. */
    Uint32 sound_size = !sound ? 0 : damage == BAD_AUDIO ? 4
                                                         : 72;
    Uint32 frame_size = 16 + (sound ? 4 : 0);
    Uint32 header = 48 + (sound ? 12 : 0) + 4 * COUNT;
    Uint32 total = header + COUNT * frame_size + sound_size;
    put(&out, MKTAG('B', 'I', 'K', 'k'));
    put(&out, total - 8);
    put(&out, COUNT);
    put(&out, frame_size + sound_size);
    put(&out, COUNT);
    put(&out, width);
    put(&out, height);
    put(&out, 30);
    put(&out, 1);
    put(&out, 0);
    put(&out, sound);
    put(&out, 0);
    if (sound) {
        put(&out, 1920);
        put(&out, 8000);
        put(&out, 0);
    }
    put(&out, header | 1);
    put(&out, (header + frame_size + sound_size) | 1);
    for (int i = 0; i < COUNT; i++) {
        if (sound) {
            put(&out, i == 0 ? sound_size : 0);
        }
        if (sound && i == 0) {
            put(&out, 1920);
            out += sound_size - 4;
        }
        put(&out, 0);
        put(&out, 1 | (100 << 1));
        put(&out, 257);
        put(&out, 257);
    }
    assert((Uint32)(out - data) == total);

    if (damage == NOT_BINK) {
        memset(data, 'x', total);
    }
    size_t length = damage == EMPTY ? 0 : damage == TRUNCATED ? total - 1
        : damage == TRAILING_DATA                             ? total + 9
                                                              : total;
    assert(SDL_SaveFile(path, data, length));
}

typedef struct Variant {
    const char* folder;
    int width, height;
} Variant;

static const Variant v800 = { "800/", 1600, 800 };
static const Variant v1080 = { "1080/", 2160, 1080 };
static const Variant v1440 = { "1440/", 2880, 1440 };
static const Variant loose = { "", 1000, 500 };

static void add(Variant variant, bool sound, Damage damage)
{
    char path[128];
    SDL_snprintf(path, sizeof(path), "modern-ui/hd-movies/%stest.bik", variant.folder);
    write_movie(path, variant.width, variant.height, sound, damage);
}

static void drop(Variant variant)
{
    char path[128];
    SDL_snprintf(path, sizeof(path), "modern-ui/hd-movies/%stest.bik", variant.folder);
    SDL_RemovePath(path);
}

static void reset(void)
{
    drop(v800);
    drop(v1080);
    drop(v1440);
    drop(loose);
    hang_open = hang_lookup = slow_open = NULL;
    texture_limit = 0;
}

static void screen(int width, int height)
{
    assert(SDL_SetWindowSize(window, width, height) && SDL_SyncWindow(window));
}

/* Shows the movie once and returns how long it took, in milliseconds. */
static Uint64 play(void)
{
    shown_width = shown_height = pictures = sounds = extractions = silences = 0;
    SDL_SetAtomicInt(&replacement_opens, 0);
    Uint64 start = SDL_GetTicks();
    gmovie_play_path("movies\\test.bik", GAME_MOVIE_NO_FINAL_FLIP, 0);
    assert(gsound_locks == 0);
    return SDL_GetTicks() - start;
}

static void expect(int line, int width, int height, int opens)
{
    play();
    bool original = width == ORIGINAL_WIDTH;
    if (shown_width != width || shown_height != height || pictures != 2 || extractions != original
        || SDL_GetAtomicInt(&replacement_opens) != opens || SDL_GetAtomicInt(&still_open) != 0) {
        fprintf(stderr, "line %d: showed %dx%d, %d pictures, %d opens, %d extractions; expected %dx%d, %d opens\n",
            line, shown_width, shown_height, pictures, SDL_GetAtomicInt(&replacement_opens), extractions,
            width, height, opens);
        abort();
    }
}

#define EXPECT(variant, opens) expect(__LINE__, (variant).width, (variant).height, opens)
#define EXPECT_ORIGINAL(opens) expect(__LINE__, ORIGINAL_WIDTH, ORIGINAL_HEIGHT, opens)

static void check_choice(void)
{
    /* Without files, or with the setting off, only the original plays. */
    reset();
    EXPECT_ORIGINAL(0);
    add(v800, false, SOUND);
    assert(modern_media_set(false));
    EXPECT_ORIGINAL(0);
    assert(modern_media_set(true));
    reset();

    /* A missing original leaves the game's sound alone; a replacement plays. */
    original_missing = true;
    play();
    assert(pictures == 0 && silences == 0);
    add(v800, false, SOUND);
    play();
    assert(pictures == 2 && silences == 1 && extractions == 0);
    original_missing = false;

    /* A replacement prepared for a skipped movie is closed. */
    skip_movie = true;
    play();
    assert(pictures == 0 && SDL_GetAtomicInt(&still_open) == 0);
    skip_movie = false;

    /* The smallest file that fills the screen, following a resized window. */
    add(v1080, false, SOUND);
    add(v1440, false, SOUND);
    add(loose, false, SOUND);
    screen(1280, 800);
    EXPECT(v800, 1);
    screen(1920, 1080);
    EXPECT(v1080, 2);
    screen(2560, 1440);
    EXPECT(v1440, 3);
    screen(3440, 1440);
    EXPECT(v1440, 3);
    screen(1280, 800);
    EXPECT(v800, 1);

    /* Nothing fills the screen: the largest, opened again after the search. */
    screen(3840, 2160);
    EXPECT(v1440, 4);
    drop(v1440);
    EXPECT(v1080, 3);
    drop(v1080);
    EXPECT(v800, 2);

    /* Only a file directly in the folder, as in earlier versions. */
    drop(v800);
    EXPECT(loose, 1);
    screen(1280, 800);
    EXPECT(loose, 1);
    add(loose, false, TRAILING_DATA);
    EXPECT(loose, 1);
}

static void check_damage(void)
{
    static const Damage kinds[] = { TRUNCATED, BAD_AUDIO, NOT_BINK, EMPTY };
    screen(1280, 800);
    for (size_t i = 0; i < SDL_arraysize(kinds); i++) {
        reset();
        add(v800, true, kinds[i]);
        EXPECT_ORIGINAL(1);
        add(loose, false, SOUND);
        EXPECT(loose, 2);
        add(v1080, false, SOUND);
        EXPECT(v1080, 2);
        add(loose, true, kinds[i]);
        drop(v1080);
        EXPECT_ORIGINAL(2);
    }

    /* A damaged larger file gives way to the next one below the screen size. */
    reset();
    screen(3840, 2160);
    add(v800, false, SOUND);
    add(v1080, false, SOUND);
    add(v1440, true, BAD_AUDIO);
    EXPECT(v1080, 5);

    /* The sound block read for the check is played, not lost. */
    reset();
    add(v1440, true, SOUND);
    EXPECT(v1440, 2);
    assert(sounds == 1);

    /* The renderer cannot show the larger files. */
    add(v1080, false, SOUND);
    texture_limit = 2200;
    EXPECT(v1080, 3);
    texture_limit = 400;
    EXPECT_ORIGINAL(2);
}

static void wait_for_worker(void)
{
    for (int i = 0; i < 500 && SDL_GetAtomicInt(&movie_file_busy); i++) {
        SDL_Delay(10);
    }
    assert(!SDL_GetAtomicInt(&movie_file_busy) && !SDL_GetAtomicInt(&still_open));
}

static void expect_timeout(void)
{
    Uint64 elapsed = play();
    fprintf(stderr, "fallback after %d ms\n", (int)elapsed);
    assert(shown_width == ORIGINAL_WIDTH && pictures == 2);
    assert(elapsed >= 2000 && elapsed < 3500);
}

static void check_time_limit(void)
{
    screen(1280, 800);
    for (int lookup = 0; lookup < 3; lookup++) {
        reset();
        /* The last round has no replacement at all. */
        if (lookup < 2) {
            add(v800, false, SOUND);
            add(loose, false, SOUND);
        }
        if (lookup) {
            hang_lookup = "/800/";
        } else {
            hang_open = "/800/";
        }
        expect_timeout();
        /* The disk still hangs: later movies do not wait again. */
        assert(play() < 1500 && shown_width == ORIGINAL_WIDTH && pictures == 2);
        SDL_SignalSemaphore(release);
        wait_for_worker();
        hang_lookup = hang_open = NULL;
        if (lookup < 2) {
            EXPECT(v800, 1);
        } else {
            EXPECT_ORIGINAL(0);
        }
    }

    /* All files share the limit: neither of these is too slow by itself. */
    reset();
    add(v800, false, TRUNCATED);
    add(v1080, false, SOUND);
    slow_open = "test.bik";
    slow_ms = 1200;
    expect_timeout();
    wait_for_worker();
    slow_ms = 300;
    EXPECT(v1080, 2);
}

/* The worker ends at once when there are no files. */
static void check_short_workers(void)
{
    reset();
    for (int i = 0; i < 20000; i++) {
        assert(!movie_file_prepare(MODERN_MOVIE_DIR "test.bik", 0));
    }
}

/* The player quits while a file still hangs, and the disk answers later. */
static void check_quit(void)
{
    reset();
    add(v800, false, SOUND);
    hang_open = "/800/";
    expect_timeout();
    SDL_DestroyRenderer(window_renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    SDL_SignalSemaphore(release);
    wait_for_worker();
}

int main(void)
{
    static const char* const folders[] = {
        "modern-ui",
        "modern-ui/hd-movies",
        "modern-ui/hd-movies/800",
        "modern-ui/hd-movies/1080",
        "modern-ui/hd-movies/1440",
    };
    for (size_t i = 0; i < SDL_arraysize(folders); i++) {
        assert(SDL_CreateDirectory(folders[i]));
    }
    write_movie("original.bik", ORIGINAL_WIDTH, ORIGINAL_HEIGHT, false, SOUND);

    main_thread = SDL_GetCurrentThreadID();
    release = SDL_CreateSemaphore(0);
    assert(release != NULL);
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    SDL_SetHintWithPriority(SDL_HINT_RENDER_DRIVER, "software", SDL_HINT_OVERRIDE);
    SDL_SetHint(SDL_HINT_AUDIO_DRIVER, "dummy");
    assert(SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO));
    assert(SDL_CreateWindowAndRenderer("movies", 800, 600, SDL_WINDOW_RESIZABLE, &window, &window_renderer));
    modern_movie_init();

    check_choice();
    check_damage();
    check_time_limit();
    check_short_workers();
    check_quit();

    reset();
    SDL_DestroySemaphore(release);
    puts("PASS: movie size choice, damaged files, shared time limit and fallback");
    return 0;
}
