/* Plays generated Bink files through the game's movie call, the real player,
 * FFmpeg and SDL. Only the game library is replaced, because it needs game
 * data to start. Run it in an empty directory. */
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <time.h>
#endif

#include <libavformat/avformat.h>
#include <tig/tig.h>

#include "movie_test_subtitles.inc"

static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options);
static void test_close(AVFormatContext** format);
static bool test_regular(const char* path, int64_t* size);
static Sint64 test_texture_limit(SDL_PropertiesID props, const char* name, Sint64 fallback);
static bool test_output(SDL_Renderer* renderer, int* width, int* height);
static bool test_picture(SDL_Renderer* renderer, int width, int height, SDL_RendererLogicalPresentation mode);
static bool test_sound(SDL_AudioStream* stream, const void* data, int length);
static bool test_extract(const char* path, char* physical);
static SDL_Window* test_focus(void);
static void test_poll(void);

#define avformat_open_input test_open
#define avformat_close_input test_close
#define MOVIE_FILE_REGULAR test_regular
#include "../source/src/ui/modern_movie_worker.c"
#undef MOVIE_FILE_REGULAR
#define SDL_UpdateJoysticks test_poll
#define SDL_GetNumberProperty test_texture_limit
#define SDL_GetRenderOutputSize test_output
#include "../source/src/ui/modern_movie_file.c"
#undef SDL_UpdateJoysticks
#undef SDL_GetNumberProperty
#undef SDL_GetRenderOutputSize
#define SDL_SetRenderLogicalPresentation test_picture
#define SDL_PutAudioStreamData test_sound
#define SDL_GetKeyboardFocus test_focus
#include "../source/src/ui/modern_movie.c"
#undef SDL_SetRenderLogicalPresentation
#undef SDL_PutAudioStreamData
#undef SDL_GetKeyboardFocus
#undef avformat_open_input
#undef avformat_close_input
#define tig_file_extract test_extract
#include "../source/src/game/gmovie.c"
#undef tig_file_extract

enum { ORIGINAL_WIDTH = 320,
    ORIGINAL_HEIGHT = 240,
    WIDTH = 1600,
    HEIGHT = 800 };

typedef enum Damage {
    INTACT,
    TRUNCATED,
    BAD_AUDIO,
    NOT_BINK,
    EMPTY,
    TRAILING_DATA,
} Damage;

static SDL_Window* window;
static SDL_Renderer* window_renderer;
static int (*player)(const char*, TigMovieFlags, int);
static atomic_int still_open, replacement_opens;
static atomic_bool released;
/* A worker that was given up may still read these. */
static atomic_int hang_open, hang_lookup, slow_ms;
static Sint64 texture_limit;
static int output_width, output_height;
static bool original_missing, skip_movie;
static int track;
static void (*observe_input)(void*, const SDL_Event*);
static void* observe_context;
static SDL_Joystick* pad;
static atomic_int press_while_opening, poll_press;
static Uint64 preparation_ms, preparation_start;
static bool hold_button;
static int shown_width, shown_height, pictures, sounds, extractions, gsound_locks, silences;

static void press(bool down)
{
    assert(SDL_SetJoystickVirtualButton(pad, SDL_GAMEPAD_BUTTON_SOUTH, down));
}

static void test_poll(void)
{
    // All SDL operations are on main. Worker waits for this acknowledgement
    // rather than depending on scheduler speed.
    int requested = atomic_load(&poll_press);
    if (requested == 1 || requested == 3) {
        press(requested == 1);
        SDL_UpdateJoysticks();
        atomic_store(&poll_press, requested + 1);
    } else {
        SDL_UpdateJoysticks();
    }
}

static void native_delay(int ms)
{
#ifdef _WIN32
    Sleep((DWORD)ms);
#else
    struct timespec delay = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&delay, NULL);
#endif
}

static void wait_release(void)
{
    while (!atomic_load(&released)) native_delay(5);
}

static int test_open(AVFormatContext** format, const char* path, const AVInputFormat* input, AVDictionary** options)
{
    bool replacement = strcmp(path, "original.bik") != 0;
    if (replacement) {
        atomic_fetch_add(&replacement_opens, 1);
        if (atomic_load(&press_while_opening)) {
            atomic_store(&poll_press, 1);
            while (atomic_load(&poll_press) != 2) native_delay(1);
            if (!hold_button) {
                atomic_store(&poll_press, 3);
                while (atomic_load(&poll_press) != 4) native_delay(1);
            }
        }
        if (atomic_load(&hang_open)) wait_release();
        native_delay(atomic_load(&slow_ms));
    }
    int result = avformat_open_input(format, path, input, options);
    if (replacement && result >= 0) atomic_fetch_add(&still_open, 1);
    return result;
}

static void test_close(AVFormatContext** format)
{
    if (*format != NULL && strcmp((*format)->url, "original.bik") != 0) atomic_fetch_sub(&still_open, 1);
    avformat_close_input(format);
}

static bool test_regular(const char* path, int64_t* size)
{
    if (atomic_load(&hang_lookup)) wait_release();
    if (!strcmp(path, "modern-ui/hd-movies/test.bik")) native_delay(atomic_load(&slow_ms));
    return movie_file_regular(path, size);
}

static Sint64 test_texture_limit(SDL_PropertiesID props, const char* name, Sint64 fallback)
{
    return texture_limit != 0 ? texture_limit : SDL_GetNumberProperty(props, name, fallback);
}

static bool test_output(SDL_Renderer* renderer, int* width, int* height)
{
    if (output_width == 0) return SDL_GetRenderOutputSize(renderer, width, height);
    *width = output_width;
    *height = output_height;
    return true;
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
    preparation_ms = SDL_GetTicks() - preparation_start;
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
void tig_video_apply_gamma(SDL_Renderer* renderer)
{
    assert(renderer == window_renderer);
}
void tig_ping(void)
{
    SDL_Event event;
    while (SDL_PollEvent(&event)) {
        if (observe_input != NULL) {
            observe_input(observe_context, &event);
        }
    }
    /* The player waits for a held button to come up after a skip. */
    if (pad != NULL && observe_input != NULL && atomic_load(&press_while_opening)) {
        press(false);
    }
}
void tig_message_set_movie_input(void (*observe)(void*, const SDL_Event*), void* context)
{
    observe_input = observe;
    observe_context = context;
}
static SDL_Window* test_focus(void) { return window; }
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

/* Two pictures of one colour each, with one sound block per track in front.
 * Tracks are numbered from 0, and only the first one is ever damaged. */
static void write_movie(const char* path, int width, int height, int tracks, Damage damage)
{
    enum { COUNT = 2 };
    Uint8 data[512] = { 0 };
    Uint8* out = data;
    /* A sound block states its decoded size; without the rest it is damaged. */
    Uint32 sound_size[2] = { damage == BAD_AUDIO ? 4 : 72, 72 };
    Uint32 all_sound = 0;
    for (int i = 0; i < tracks; i++) {
        all_sound += sound_size[i];
    }
    Uint32 frame_size = 16 + 4 * tracks;
    Uint32 header = 48 + 12 * tracks + 4 * COUNT;
    Uint32 total = header + COUNT * frame_size + all_sound;
    put(&out, MKTAG('B', 'I', 'K', 'k'));
    put(&out, total - 8);
    put(&out, COUNT);
    put(&out, frame_size + all_sound);
    put(&out, COUNT);
    put(&out, width);
    put(&out, height);
    put(&out, 30);
    put(&out, 1);
    put(&out, 0);
    put(&out, tracks);
    put(&out, 0);
    for (int i = 0; i < tracks; i++) {
        put(&out, 1920);
    }
    for (int i = 0; i < tracks; i++) {
        put(&out, 8000);
    }
    for (int i = 0; i < tracks; i++) {
        put(&out, i);
    }
    put(&out, header | 1);
    put(&out, (header + frame_size + all_sound) | 1);
    for (int i = 0; i < COUNT; i++) {
        for (int j = 0; j < tracks; j++) {
            put(&out, i == 0 ? sound_size[j] : 0);
            if (i == 0) {
                put(&out, 1920);
                out += sound_size[j] - 4;
            }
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

#define REPLACEMENT "modern-ui/hd-movies/test.bik"

static void add(int tracks, Damage damage)
{
    write_movie(REPLACEMENT, WIDTH, HEIGHT, tracks, damage);
}

/* One generated movie per size folder. */
static const struct {
    const char* path;
    int width, height;
} sizes[] = {
    { "modern-ui/hd-movies/800/test.bik", 1600, 800 },
    { "modern-ui/hd-movies/1080/test.bik", 2160, 1080 },
    { "modern-ui/hd-movies/1440/test.bik", 2880, 1440 },
};

static void add_size(int size, Damage damage)
{
    write_movie(sizes[size].path, sizes[size].width, sizes[size].height, 1, damage);
}

static void reset(void)
{
    SDL_RemovePath(REPLACEMENT);
    for (size_t i = 0; i < SDL_arraysize(sizes); i++) {
        SDL_RemovePath(sizes[i].path);
    }
    output_width = output_height = 0;
    atomic_store(&hang_open, 0);
    atomic_store(&hang_lookup, 0);
    atomic_store(&released, false);
    texture_limit = 0;
    track = 0;
}

/* Shows the movie once and returns how long it took, in milliseconds. */
static Uint64 play(void)
{
    shown_width = shown_height = pictures = sounds = extractions = silences = 0;
    atomic_store(&replacement_opens, 0);
    Uint64 start = SDL_GetTicks();
    preparation_start = start;
    preparation_ms = 0;
    gmovie_play_path("movies\\test.bik", GAME_MOVIE_NO_FINAL_FLIP, track);
    assert(gsound_locks == 0 && prepared_start == 0);
    assert(!test_captions.open && !pending_captions);
    return SDL_GetTicks() - start;
}

static void expect(int line, bool original, int opens)
{
    int width = original ? ORIGINAL_WIDTH : WIDTH;
    play();
    assert(test_captions.track == track && test_captions.frames > 0);
    if (shown_width != width || pictures != 2 || extractions != original
        || atomic_load(&replacement_opens) != opens || atomic_load(&still_open) != 0) {
        fprintf(stderr, "line %d: showed %dx%d, %d pictures, %d opens, %d extractions; expected width %d, %d opens\n",
            line, shown_width, shown_height, pictures, atomic_load(&replacement_opens), extractions,
            width, opens);
        abort();
    }
}

/* A replacement is opened exactly once. */
#define EXPECT_REPLACEMENT() expect(__LINE__, false, 1)
#define EXPECT_ORIGINAL(opens) expect(__LINE__, true, opens)

static void check_choice(void)
{
    /* Without a file, or with the setting off, only the original plays. */
    reset();
    EXPECT_ORIGINAL(0);
    add(0, INTACT);
    EXPECT_REPLACEMENT();
    assert(modern_visual_improvements_set(false));
    EXPECT_ORIGINAL(0);
    assert(modern_visual_improvements_set(true));
    reset();

    /* A missing original leaves the game's sound alone; a replacement plays. */
    original_missing = true;
    play();
    assert(pictures == 0 && silences == 0);
    add(0, INTACT);
    play();
    assert(pictures == 2 && silences == 1 && extractions == 0);
    original_missing = false;

    /* A replacement prepared for a skipped movie is closed. */
    skip_movie = true;
    play();
    assert(pictures == 0 && atomic_load(&still_open) == 0);
    skip_movie = false;
}

static void check_damage(void)
{
    static const Damage kinds[] = { TRUNCATED, BAD_AUDIO, NOT_BINK, EMPTY };
    for (size_t i = 0; i < SDL_arraysize(kinds); i++) {
        reset();
        add(1, kinds[i]);
        EXPECT_ORIGINAL(kinds[i] == EMPTY ? 0 : 1);
    }
    add(0, TRAILING_DATA);
    EXPECT_REPLACEMENT();

    /* The renderer cannot show the replacement. */
    texture_limit = 400;
    EXPECT_ORIGINAL(1);
}

static void expect_width(int line, int screen_width, int screen_height, int width)
{
    output_width = screen_width;
    output_height = screen_height;
    play();
    if (shown_width != width || pictures != 2 || extractions != (width == ORIGINAL_WIDTH)
        || atomic_load(&still_open) != 0) {
        fprintf(stderr, "line %d: a %dx%d screen showed %dx%d, %d pictures; expected width %d\n",
            line, screen_width, screen_height, shown_width, shown_height, pictures, width);
        abort();
    }
}
#define EXPECT_WIDTH(screen_width, screen_height, width) expect_width(__LINE__, screen_width, screen_height, width)

/* The size follows the screen, and every unusable file leads to the next one. */
static void check_sizes(void)
{
    enum { LOOSE_WIDTH = 640 };
    reset();
    write_movie(REPLACEMENT, LOOSE_WIDTH, 320, 1, INTACT);
    EXPECT_WIDTH(1280, 800, LOOSE_WIDTH);
    for (int i = 0; i < 3; i++) add_size(i, INTACT);
    EXPECT_WIDTH(1280, 800, 1600); /* Steam Deck */
    assert(atomic_load(&replacement_opens) == 1);
    EXPECT_WIDTH(1600, 1000, 1600); /* the width alone is filled */
    EXPECT_WIDTH(3440, 800, 1600); /* the height alone is filled */
    EXPECT_WIDTH(1601, 801, 2160);
    EXPECT_WIDTH(1920, 1080, 2160);
    EXPECT_WIDTH(2560, 1440, 2880);
    EXPECT_WIDTH(3840, 2160, 2880); /* nothing fills it: the largest */
    EXPECT_WIDTH(1280, 800, 1600); /* chosen anew for each movie */

    /* A damaged size: the next larger one, then the largest smaller one. */
    add_size(0, TRUNCATED);
    EXPECT_WIDTH(1280, 800, 2160);
    add_size(0, INTACT);
    add_size(2, BAD_AUDIO);
    EXPECT_WIDTH(2560, 1440, 2160);
    add_size(1, NOT_BINK);
    EXPECT_WIDTH(2560, 1440, 1600);
    add_size(0, EMPTY);
    EXPECT_WIDTH(2560, 1440, LOOSE_WIDTH);
    SDL_RemovePath(REPLACEMENT);
    EXPECT_WIDTH(2560, 1440, ORIGINAL_WIDTH);

    /* A size that the renderer cannot show is passed over. */
    for (int i = 0; i < 3; i++) add_size(i, INTACT);
    texture_limit = 2160;
    EXPECT_WIDTH(2560, 1440, 2160);
    texture_limit = 0;

    /* "Originals only" covers the sizes too. */
    assert(modern_visual_improvements_set(false));
    EXPECT_WIDTH(1280, 800, ORIGINAL_WIDTH);
    assert(modern_visual_improvements_set(true));
}

/* Only the requested sound track is checked and played. */
static void check_sound_track(void)
{
    reset();
    add(1, INTACT);
    EXPECT_REPLACEMENT();
    assert(sounds == 1);
    track = 1;
    EXPECT_REPLACEMENT();
    assert(sounds == 0);
    add(2, BAD_AUDIO);
    EXPECT_REPLACEMENT();
    assert(sounds == 1);
    track = 0;
    EXPECT_ORIGINAL(1);
}

/* A button pressed while the replacement opens skips the movie that follows. */
static void check_skip(void)
{
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.button_mask = (1u << SDL_GAMEPAD_BUTTON_COUNT) - 1;
    desc.name = "Movie skip test";
    desc.vendor_id = 0x1209;
    desc.product_id = 0xa11c;
    assert(SDL_InitSubSystem(SDL_INIT_GAMEPAD));
    SDL_JoystickID id = SDL_AttachVirtualJoystick(&desc);
    pad = SDL_OpenJoystick(id);
    assert(pad != NULL);

    /* Tapped or held, and with the original after a damaged replacement. */
    atomic_store(&press_while_opening, 1);
    for (int i = 0; i < 4; i++) {
        reset();
        add(0, i & 1 ? TRUNCATED : INTACT);
        hold_button = i & 2;
        play();
        assert(pictures < 2 && extractions == (i & 1));
        press(false);
        tig_ping();
    }
    atomic_store(&press_while_opening, 0);

    /* A button held since the previous screen does not. */
    reset();
    add(0, INTACT);
    press(true);
    tig_ping();
    EXPECT_REPLACEMENT();

    SDL_CloseJoystick(pad);
    pad = NULL;
    assert(SDL_DetachVirtualJoystick(id));
    SDL_QuitSubSystem(SDL_INIT_GAMEPAD);
}

static void wait_for_worker(void)
{
    for (int i = 0; i < 500 && atomic_load(&movie_file_busy); i++) {
        SDL_Delay(10);
    }
    assert(!atomic_load(&movie_file_busy) && !atomic_load(&still_open));
}

static void expect_timeout(void)
{
    Uint64 elapsed = play();
    fprintf(stderr, "fallback after %d ms (preparation %d ms)\n", (int)elapsed, (int)preparation_ms);
    assert(shown_width == ORIGINAL_WIDTH && pictures == 2);
    assert(preparation_ms >= 1999 && preparation_ms <= 2100);
    assert(elapsed < 3500);
}

static void check_time_limit(void)
{
    enum { OPEN, LOOKUP, MISSING, ROUNDS };
    for (int round = 0; round < ROUNDS; round++) {
        reset();
        if (round != MISSING) {
            add(0, INTACT);
        }
        atomic_store(&hang_open, round == OPEN);
        atomic_store(&hang_lookup, round != OPEN);
        expect_timeout();
        /* The disk still hangs: later movies do not wait again. */
        assert(play() < 1500 && shown_width == ORIGINAL_WIDTH && pictures == 2);
        atomic_store(&released, true);
        wait_for_worker();
        atomic_store(&hang_open, 0);
        atomic_store(&hang_lookup, 0);
        if (round != MISSING) {
            EXPECT_REPLACEMENT();
        } else {
            EXPECT_ORIGINAL(0);
        }
    }

    /* Lookup and opening share the limit: neither is too slow by itself. */
    reset();
    add(0, INTACT);
    atomic_store(&slow_ms, 450);
    expect_timeout();
    wait_for_worker();
    atomic_store(&slow_ms, 200);
    EXPECT_REPLACEMENT();
    atomic_store(&slow_ms, 0);
}

/* The player quits while a file still hangs, and the disk answers later. */
static void check_quit(bool never_return)
{
    reset();
    add(0, INTACT);
    atomic_store(&hang_open, 1);
    expect_timeout();
    assert(atomic_load(&replacement_opens) == 1 && atomic_load(&movie_file_busy));
    if (never_return) { puts("BEGIN SHUTDOWN"); fflush(stdout); }
    SDL_DestroyRenderer(window_renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    if (never_return) {
        puts("PASS: process exits with permanently blocked movie worker");
        fflush(stdout);
        return;
    }
    atomic_store(&released, true);
    wait_for_worker();
}

int main(int argc, char** argv)
{
    assert(SDL_CreateDirectory("modern-ui/hd-movies/800"));
    assert(SDL_CreateDirectory("modern-ui/hd-movies/1080"));
    assert(SDL_CreateDirectory("modern-ui/hd-movies/1440"));
    write_movie("original.bik", ORIGINAL_WIDTH, ORIGINAL_HEIGHT, 0, INTACT);

    /* Only the virtual controller sends the test skip, even on a connected handheld. */
    SDL_SetHint(SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT, "0x1209/0xa11c");
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    SDL_SetHintWithPriority(SDL_HINT_RENDER_DRIVER, "software", SDL_HINT_OVERRIDE);
    SDL_SetHint(SDL_HINT_AUDIO_DRIVER, "dummy");
    /* The running game keeps its input subsystem alive between movies. */
    assert(SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_GAMEPAD));
    assert(SDL_CreateWindowAndRenderer("movies", 800, 600, SDL_WINDOW_RESIZABLE, &window, &window_renderer));
    modern_movie_init();

    if (argc == 2 && strcmp(argv[1], "--never-return") == 0) {
        check_quit(true);
        return 0;
    }
    check_choice();
    check_damage();
    check_sizes();
    check_sound_track();
    check_skip();
    check_time_limit();
    check_quit(false);

    reset();
    puts("PASS: replacement movies, screen sizes, damaged files, sound tracks, skipping, shared time limit and fallback");
    return 0;
}
