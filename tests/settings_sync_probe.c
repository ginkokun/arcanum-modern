/* E2: compile the production INI routines without launching the game.
   Rendering and progression state have observable, in-memory substitutes. */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "game/modern_progression.h"

#define SDL_getenv getenv
#define SDL_strcasecmp strcasecmp
#define SDL_RenamePath rename
#include "game/text_encoding_selection.h"

static int text_scale, button_scale, game_encoding;
static bool follow_camera, skip_map_generation, skip_hd_offer, settings_loaded;
static int hd_presets_offered;
enum { MODERN_HD_PRESETS = 3 };
static bool inventory_compare, memos_visible, map_exits_visible, journal_favorites_default;
static char configured_encoding[32];
static const char* encoding_source;
typedef enum { GAME_TEXT_CP1252,
    PROBE_ENCODING,
    GAME_TEXT_CP1251 = PROBE_ENCODING,
    GAME_TEXT_CP1250,
    GAME_TEXT_UTF8 } GameTextEncoding;
static ProgressionRules config;
static bool hd;
/* The actual Audio option uses the settings service; observe only this key,
 * and distinguish its save from the Graphics INI persistence. */
#define MODERN_SUBTITLES_KEY "modern subtitles"
typedef struct SubtitleSettings {
    int enabled;
    unsigned saves;
} SubtitleSettings;
static SubtitleSettings settings = { 1, 0 };
static int settings_get_value(SubtitleSettings* state, const char* key)
{
    assert(state == &settings && !strcmp(key, MODERN_SUBTITLES_KEY));
    return state->enabled;
}
static void settings_set_value(SubtitleSettings* state, const char* key, int value)
{
    assert(state == &settings && !strcmp(key, MODERN_SUBTITLES_KEY));
    assert(value == 0 || value == 1);
    state->enabled = value;
}
static void settings_save(SubtitleSettings* state)
{
    assert(state == &settings);
    ++state->saves;
}

static int parse_game_encoding(const char* encoding)
{
    return !strcmp(encoding, "windows-1251") ? PROBE_ENCODING : GAME_TEXT_CP1252;
}

ProgressionRules modern_progression_rules(bool defaults)
{
    assert(defaults);
    return config;
}

void modern_progression_set_rules(ProgressionRules settings, bool defaults)
{
    assert(defaults);
    config = settings;
}

static void tig_video_hd_request(bool requested) { hd = requested; }

enum { MM_WINDOW_OPTIONS = 1,
    SDL_EVENT_KEY_DOWN,
    SDL_EVENT_KEY_UP,
    SDL_EVENT_WINDOW_FOCUS_LOST,
    KB_GRAPHICS,
    VISUAL_WORLD_ORIGINAL_ACTION = 449,
    VISUAL_WORLD_HD_ACTION = 645,
    SDL_SCANCODE_UNKNOWN = 0,
    SDL_SCANCODE_F5 = 62,
    SDL_SCANCODE_COUNT = 512,
    SDL_KMOD_SHIFT = 1,
    SDL_KMOD_CTRL = 2,
    SDL_KMOD_ALT = 4,
    SDL_KMOD_GUI = 8 };
typedef int SDL_Scancode;
typedef struct SDL_Event {
    int type;
    struct {
        SDL_Scancode scancode;
        int mod;
        bool repeat;
    } key;
} SDL_Event;

static int options_tab = -1;
static bool safe = true, panel, dialog, menu, improved = true;
static int notices;
static bool modern_visual_improvements_enabled(void) { return improved; }
static const char* tr(const char* fr, const char* en)
{
    (void)fr;
    return en;
}
static void to_game(const char* src, char* dst, size_t capacity) { snprintf(dst, capacity, "%s", src); }
static void intgame_message_window_display_str(int target, char* msg)
{
    assert(target == -1 && strstr(msg, "Improved graphics"));
    ++notices;
}
static bool modern_graphics_safe(void) { return safe; }
static bool graphics_key_context(void) { return !panel && !dialog && !menu; }
static bool key_is(int binding, SDL_Scancode key, int mods)
{
    return binding == KB_GRAPHICS && key == SDL_SCANCODE_F5 && mods == SDL_KMOD_SHIFT;
}

#include "settings_sync.inc"

int main(int argc, char** argv)
{
    assert(argc == 2);
    const char* flow = argv[1];
    improved = strstr(flow, "master-off") == NULL;
    hd = true; /* Loading resets any previous live mode to the stored or default value. */
    load_settings();
    assert(settings_loaded);
    if (strncmp(flow, "menu", 4) == 0) {
        safe = strstr(flow, "blocked") == NULL;
        options_tab = strstr(flow, "wrong-tab") != NULL ? 0 : -1;
        menu_dispatch(MM_WINDOW_OPTIONS, strstr(flow, "original") != NULL ? VISUAL_WORLD_ORIGINAL_ACTION : VISUAL_WORLD_HD_ACTION);
        assert(settings.enabled == 1 && settings.saves == 0);
    } else if (strncmp(flow, "audio", 5) == 0) {
        bool before = hd;
        options_tab = 1;
        bool correct_window = strcmp(flow, "audio-subtitles") == 0;
        menu_dispatch(correct_window ? MM_WINDOW_OPTIONS : 0, VISUAL_WORLD_ORIGINAL_ACTION);
        assert(hd == before);
        assert(settings.enabled == !correct_window && settings.saves == (unsigned)correct_window);
        if (correct_window) {
            menu_dispatch(MM_WINDOW_OPTIONS, VISUAL_WORLD_ORIGINAL_ACTION);
            assert(hd == before && settings.enabled == 1 && settings.saves == 2);
        }
    } else if (strncmp(flow, "key", 3) == 0) {
        panel = strcmp(flow, "key-panel") == 0;
        dialog = strcmp(flow, "key-dialog") == 0;
        menu = strcmp(flow, "key-menu") == 0;
        SDL_Event event = {
            .type = strcmp(flow, "key-up") == 0 ? SDL_EVENT_KEY_UP : SDL_EVENT_KEY_DOWN,
            .key = {
                .scancode = SDL_SCANCODE_F5,
                .mod = SDL_KMOD_SHIFT,
                .repeat = strcmp(flow, "key-repeat") == 0,
            },
        };
        bool accepted = event.type == SDL_EVENT_KEY_DOWN && !event.key.repeat && graphics_key_context();
        assert(handle_graphics_key_event(&event) == accepted);
        key_tick();
        assert(!graphics_key);
        assert(notices == (!improved && accepted));
    } else {
        assert(strcmp(flow, "save") == 0);
        save_settings();
    }
    printf("%d %d %d %d %d %d %d %s %d\n", text_scale, button_scale, follow_camera,
        skip_map_generation, config.cap, config.rate, hd, encoding_source, game_encoding);
    return 0;
}
