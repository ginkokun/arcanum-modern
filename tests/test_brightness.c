/* Brightness setting, from the settings file to the presented pixels.
 * Compiles the real video.c, brightness.c and settings.c against SDL's dummy
 * video driver and software renderer. Draws colour patches only.
 * Also checks that a fade covers a native slide in a window of another shape,
 * and that a slow slide does not make it longer.
 * Run it in an empty directory. */
#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) \
    do { \
        if (!(x)) { \
            fprintf(stderr, "%s:%d: %s (%s)\n", __FILE__, __LINE__, #x, SDL_GetError()); \
            exit(1); \
        } \
    } while (0)

static bool test_present(SDL_Renderer* renderer);
static bool test_fill(SDL_Renderer* renderer, const SDL_FRect* rect);
#define SDL_RenderPresent test_present
#define SDL_RenderFillRect test_fill
#include "../source/first_party/tig/src/video.c"
#undef SDL_RenderPresent
#undef SDL_RenderFillRect

#include "game/brightness.h"
#include "game/gamelib.h"
#include "game/settings.h"

enum { WIDTH = 800, HEIGHT = 600, ROWS = 4 };
#define CONFIG "brightness.cfg"

Settings settings;

/* Object ids are never stored by this test. */
void objid_id_to_str(char* str, ObjectID oid) { (void)str; (void)oid; abort(); }
bool objid_id_from_str(ObjectID* oid, const char* str) { (void)oid; (void)str; abort(); }

static SDL_Surface* presented;
static int fills;

static bool test_fill(SDL_Renderer* renderer, const SDL_FRect* rect)
{
    ++fills;
    return SDL_RenderFillRect(renderer, rect);
}

static SDL_Surface* read_output(SDL_Renderer* renderer)
{
    int w, h;
    SDL_RendererLogicalPresentation mode;
    CHECK(SDL_GetRenderLogicalPresentation(renderer, &w, &h, &mode));
    CHECK(SDL_SetRenderLogicalPresentation(renderer, 0, 0, SDL_LOGICAL_PRESENTATION_DISABLED));
    SDL_Surface* raw = SDL_RenderReadPixels(renderer, NULL);
    CHECK(raw);
    SDL_Surface* s = SDL_ConvertSurface(raw, SDL_PIXELFORMAT_XRGB8888);
    CHECK(s && SDL_SetRenderLogicalPresentation(renderer, w, h, mode));
    SDL_DestroySurface(raw);
    return s;
}

static bool test_present(SDL_Renderer* renderer)
{
    SDL_DestroySurface(presented);
    presented = read_output(renderer);
    return SDL_RenderPresent(renderer);
}

static Uint32 at(const SDL_Surface* s, int x, int y)
{
    return ((const Uint32*)((const Uint8*)s->pixels + y * s->pitch))[x] & 0xffffff;
}

static bool same(const SDL_Surface* a, const SDL_Surface* b)
{
    if (a->w != b->w || a->h != b->h) return false;
    for (int y = 0; y < a->h; ++y)
        for (int x = 0; x < a->w; ++x)
            if (at(a, x, y) != at(b, x, y)) return false;
    return true;
}

/* Every channel is min(255, in * gain) within one step, with the gain itself
 * rounded to 1/255. */
static void check_gain(const SDL_Surface* in, const SDL_Surface* out, float gain)
{
    CHECK(in->w == out->w && in->h == out->h);
    gain = 1.0f + SDL_roundf((gain - 1.0f) * 255.0f) / 255.0f;
    for (int y = 0; y < in->h; ++y)
        for (int x = 0; x < in->w; ++x)
            for (int shift = 0; shift < 24; shift += 8) {
                float want = SDL_min(255.0f, (at(in, x, y) >> shift & 255) * gain);
                CHECK(SDL_fabsf((at(out, x, y) >> shift & 255) - want) <= 1.0f);
            }
}

/* All 256 levels in grey, red, green and blue. */
static void draw_patches(void)
{
    for (int row = 0; row < ROWS; ++row)
        for (int level = 0; level < 256; ++level) {
            TigRect r = { level * 3, row * HEIGHT / ROWS, 3, HEIGHT / ROWS };
            Uint32 v = (Uint32)level;
            CHECK(tig_video_fill(&r, row == 0 ? v << 16 | v << 8 | v : v << (8 * (3 - row))) == TIG_OK);
        }
}

static void draw_mark(SDL_Renderer* renderer, float x, Uint8 r, Uint8 g, Uint8 b)
{
    SDL_FRect rect = { x, 40, 30, 30 };
    CHECK(SDL_SetRenderDrawColor(renderer, r, g, b, 255) && SDL_RenderFillRect(renderer, &rect));
}
static void draw_interface(SDL_Renderer* renderer) { draw_mark(renderer, 40, 60, 90, 120); }
static void draw_cursor(SDL_Renderer* renderer) { draw_mark(renderer, 140, 100, 50, 20); }

static void start(const char* line)
{
    settings_exit(&settings);
    settings = (Settings) { 0 };
    if (line != NULL) CHECK(SDL_SaveFile(CONFIG, line, strlen(line)));
    settings_init(&settings, CONFIG);
    settings_load(&settings);
    CHECK(brightness_init(NULL));
}

static SDL_Surface* flip(void)
{
    CHECK(tig_video_flip() == TIG_OK);
    SDL_Surface* s = SDL_DuplicateSurface(presented);
    CHECK(s);
    return s;
}

static SDL_Surface* screenshot(void)
{
    (void)SDL_RemovePath("screen0000.bmp");
    CHECK(tig_video_screenshot_make() == TIG_OK);
    SDL_Surface* raw = SDL_LoadBMP("screen0000.bmp");
    CHECK(raw);
    SDL_Surface* s = SDL_ConvertSurface(raw, SDL_PIXELFORMAT_XRGB8888);
    SDL_DestroySurface(raw);
    CHECK(s);
    return s;
}

static void check_values(const char* name)
{
    SDL_Surface* base = NULL;
    SDL_Surface* before = SDL_DuplicateSurface(tig_video_state.surface);
    for (int value = 0; value <= 9; ++value) {
        settings_set_value(&settings, BRIGHTNESS_KEY, value);
        SDL_Surface* direct = flip();
        settings_save(&settings);
        CHECK(tig_video_set_gamma(1.05f) == TIG_OK); /* No slider position gives this. */
        start(NULL);
        CHECK(settings_get_value(&settings, BRIGHTNESS_KEY) == value);
        SDL_Surface* reloaded = flip();
        CHECK(same(direct, reloaded));
        if (base == NULL) base = SDL_DuplicateSurface(direct);
        check_gain(base, direct, 1.0f + value * 0.1f);
        CHECK((value == 0) == same(base, direct));
        SDL_Surface* shot = screenshot();
        CHECK(same(before, shot) && same(before, tig_video_state.surface));
        SDL_DestroySurface(shot);
        SDL_DestroySurface(direct);
        SDL_DestroySurface(reloaded);
    }
    SDL_DestroySurface(base);
    SDL_DestroySurface(before);
    settings_set_value(&settings, BRIGHTNESS_KEY, 0);
    printf("%s: ok\n", name);
}

/* The default draws nothing, and the renderer state survives every gain. */
static void check_state(SDL_Renderer* renderer)
{
    static const float gains[] = { 1.0f, 1.9f, 0.5f, 0.0f };
    int w, h, w2, h2;
    SDL_RendererLogicalPresentation mode, mode2;
    CHECK(SDL_GetRenderLogicalPresentation(renderer, &w, &h, &mode));
    for (size_t i = 0; i < SDL_arraysize(gains); ++i) {
        CHECK(tig_video_set_gamma(1.0f) == TIG_OK);
        SDL_Surface* base = flip();
        CHECK(SDL_SetRenderDrawColor(renderer, 1, 2, 3, 4) && SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_ADD));
        CHECK(tig_video_set_gamma(gains[i]) == TIG_OK);
        fills = 0;
        tig_video_apply_gamma(renderer);
        CHECK(fills == (gains[i] == 1.0f ? 0 : 1));
        Uint8 r, g, b, a;
        SDL_BlendMode blend;
        CHECK(SDL_GetRenderDrawColor(renderer, &r, &g, &b, &a) && SDL_GetRenderDrawBlendMode(renderer, &blend));
        CHECK(r == 1 && g == 2 && b == 3 && a == 4 && blend == SDL_BLENDMODE_ADD);
        CHECK(SDL_GetRenderLogicalPresentation(renderer, &w2, &h2, &mode2) && w == w2 && h == h2 && mode == mode2);
        CHECK(SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_NONE));
        SDL_Surface* out = flip();
        check_gain(base, out, SDL_max(gains[i], 0.1f)); /* Never fully black. */
        SDL_DestroySurface(out);
        SDL_DestroySurface(base);
    }
    CHECK(tig_video_set_gamma(1.0f) == TIG_OK);
}

static void draw_slide(SDL_Renderer* renderer)
{
    int w, h;
    SDL_RendererLogicalPresentation mode;
    CHECK(SDL_GetRenderLogicalPresentation(renderer, &w, &h, &mode));
    CHECK(SDL_SetRenderLogicalPresentation(renderer, 0, 0, SDL_LOGICAL_PRESENTATION_DISABLED));
    CHECK(SDL_SetRenderDrawColor(renderer, 200, 160, 120, 255) && SDL_RenderFillRect(renderer, NULL));
    CHECK(SDL_SetRenderLogicalPresentation(renderer, w, h, mode));
}

static int slow_frames;
static Uint8 last_alpha;
static void draw_slow(SDL_Renderer* renderer)
{
    (void)renderer;
    ++slow_frames;
    last_alpha = tig_fade_state.color.a;
    SDL_Delay(50);
}

static void set_window(int width, int height)
{
    CHECK(SDL_SetWindowSize(tig_video_state.window, width, height) && SDL_SyncWindow(tig_video_state.window));
    SDL_PumpEvents();
}

int main(void)
{
    CHECK(!SDL_GetPathInfo(CONFIG, NULL));
    /* The engine asks for OpenGL on macOS. */
    CHECK(SDL_SetHintWithPriority(SDL_HINT_VIDEO_DRIVER, "dummy", SDL_HINT_OVERRIDE)
        && SDL_SetHintWithPriority(SDL_HINT_RENDER_DRIVER, "software", SDL_HINT_OVERRIDE));
    CHECK(SDL_Init(SDL_INIT_VIDEO));
    CHECK(tig_file_repository_add("."));
    TigInitInfo info = { .flags = TIG_INITIALIZE_WINDOWED, .width = WIDTH, .height = HEIGHT, .bpp = 32 };
    CHECK(tig_video_init(&info) == TIG_OK);
    SDL_Renderer* renderer = tig_video_state.renderer;
    CHECK(!strcmp(SDL_GetRendererName(renderer), "software"));
    draw_patches();
    tig_video_set_overlay(draw_interface);
    tig_video_set_cursor_overlay(draw_cursor);

    /* Before the game has read its settings the picture is unchanged. */
    SDL_Surface* early = flip();
    settings_init(&settings, CONFIG);
    start(NULL);
    SDL_Surface* first = flip();
    CHECK(same(early, first));
    CHECK(at(first, 766, 10) == 0xffffff && at(first, 193, 10) == 0x404040 && at(first, 50, 50) == 0x3c5a78);
    SDL_DestroySurface(early);
    SDL_DestroySurface(first);

    check_values("letterbox");
    check_state(renderer);

    /* Zoomed worlds use the stretch presentation, here at a fractional scale. */
    set_window(1920, 1440);
    CHECK(tig_video_resize_logical(1670, 1252) == TIG_OK);
    TigRect all = { 0, 0, 1670, 1252 };
    CHECK(tig_video_fill(&all, 0x406080) == TIG_OK);
    check_values("stretch");
    check_state(renderer);
    CHECK(tig_video_resize_logical(WIDTH, HEIGHT) == TIG_OK);
    set_window(WIDTH, HEIGHT);
    draw_patches();

    /* Settings files may hold anything. */
    static const struct { const char* text; const char* value; } files[] = {
        { "brightness=-11\n", "0" }, { "brightness=-10\n", "0" }, { "brightness=-1\n", "0" },
        { "brightness=10\n", "9" }, { "brightness=bright\n", "0" }, { "brightness=07\n", "7" },
        { "brightness=5\n", "5" }, { "other=1\n", "0" },
    };
    for (size_t i = 0; i < SDL_arraysize(files); ++i) {
        for (int again = 0; again < 2; ++again) { /* The second pass reads what the first wrote. */
            start(again ? NULL : files[i].text);
            CHECK(!strcmp(settings_get_str_value(&settings, BRIGHTNESS_KEY), files[i].value));
            CHECK(tig_video_gamma == (files[i].value[0] - '0') * 0.1f + 1.0f);
            settings_save(&settings);
        }
        size_t size;
        char* text = SDL_LoadFile(CONFIG, &size);
        char line[32];
        SDL_snprintf(line, sizeof(line), "brightness=%s", files[i].value);
        CHECK(text && strstr(text, line));
        SDL_free(text);
    }
    puts("settings: ok");

    /* A change while the screen is faded out keeps it black. */
    settings_set_value(&settings, BRIGHTNESS_KEY, 0);
    tig_video_set_overlay(NULL);
    tig_video_set_cursor_overlay(NULL);
    tig_video_fade(0, 1, 0, 0);
    tig_fade_state.color.a = 255;
    settings_set_value(&settings, BRIGHTNESS_KEY, 9);
    CHECK(tig_fade_state.enabled);
    SDL_Surface* black = flip();
    for (int y = 0; y < black->h; ++y)
        for (int x = 0; x < black->w; ++x) CHECK(at(black, x, y) == 0);
    SDL_DestroySurface(black);

    /* A window of another shape than the world: a native slide fills it, and gets dark as a whole. */
    settings_set_value(&settings, BRIGHTNESS_KEY, 0);
    static const int shapes[][2] = { { 800, 900 }, { 1400, 600 }, { WIDTH, HEIGHT } };
    for (size_t i = 0; i < SDL_arraysize(shapes); ++i) {
        set_window(shapes[i][0], shapes[i][1]);
        CHECK(SDL_SetRenderLogicalPresentation(renderer, WIDTH, HEIGHT, SDL_LOGICAL_PRESENTATION_LETTERBOX));
        tig_video_set_slide_overlay(draw_slide);
        for (int alpha = 0; alpha <= 255; alpha += 51) {
            tig_fade_state.color.a = (Uint8)alpha;
            SDL_Surface* s = flip();
            CHECK(s->w == shapes[i][0] && s->h == shapes[i][1]);
            Uint32 middle = at(s, s->w / 2, s->h / 2);
            CHECK(SDL_abs((int)(middle >> 16) - 200 * (255 - alpha) / 255) <= 1);
            for (int y = 0; y < s->h; ++y)
                for (int x = 0; x < s->w; ++x) CHECK(at(s, x, y) == middle);
            SDL_DestroySurface(s);
        }
        /* Without a slide the bars keep the clear colour under any fade. */
        tig_video_set_slide_overlay(NULL);
        tig_fade_state.color.r = tig_fade_state.color.a = 255;
        SDL_Surface* s = flip();
        CHECK(at(s, s->w / 2, s->h / 2) == 0xff0000 && at(s, 0, 0) == (i == 2 ? 0xff0000 : 0));
        SDL_DestroySurface(s);
        tig_fade_state.color.r = 0;
        int w, h;
        SDL_RendererLogicalPresentation mode;
        CHECK(SDL_GetRenderLogicalPresentation(renderer, &w, &h, &mode));
        CHECK(w == WIDTH && h == HEIGHT && mode == SDL_LOGICAL_PRESENTATION_LETTERBOX);
    }
    /* 48 steps take 0.8 seconds, also when a picture takes 0.05. */
    tig_video_set_slide_overlay(draw_slow);
    for (int in = 0; in < 2; ++in) {
        slow_frames = 0;
        CHECK(tig_video_fade(0, 48, 0, TIG_FADE_ON_TIME | (in ? TIG_FADE_IN : 0)) == TIG_OK);
        CHECK(slow_frames > 1 && slow_frames <= 17 && last_alpha == (in ? 6 : 249) && tig_fade_state.enabled == !in);
    }
    slow_frames = 0;
    CHECK(tig_video_fade(0, 4, 0, 0) == TIG_OK && slow_frames == 4);
    tig_video_set_slide_overlay(NULL);
    puts("fade: ok");

    settings_exit(&settings);
    SDL_DestroySurface(presented);
    tig_video_exit();
    SDL_Quit();
    return 0;
}
