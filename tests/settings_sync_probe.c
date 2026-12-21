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
static bool follow_camera, skip_map_generation, settings_loaded;
static char configured_encoding[32];
static const char* encoding_source;
enum { GAME_TEXT_CP1252,
    PROBE_ENCODING };
static ProgressionRules config;
static bool hd;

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
static bool tig_video_hd_desired(void) { return hd; }

#include "settings_sync.inc"

int main(void)
{
    hd = true; /* Missing/invalid mode must reset the previous session to Classic. */
    load_settings();
    assert(settings_loaded);
    printf("%d %d %d %d %d %d %d %s %d\n", text_scale, button_scale, follow_camera,
        skip_map_generation, config.cap, config.rate, hd, encoding_source, game_encoding);
    save_settings();
    return 0;
}
