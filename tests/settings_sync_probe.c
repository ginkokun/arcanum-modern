/* E2: compile the production INI routines without launching the game.
   Rendering and progression state have observable, in-memory substitutes. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "game/modern_progression.h"

#define SDL_getenv getenv
#define SDL_strcasecmp strcasecmp
static bool fail_rename;
static bool fail_open;
static unsigned close_countdown, collisions, exclusive_calls;
static unsigned long long SDL_GetPerformanceCounter(void)
{
    return 17;
}

static FILE* probe_fopen(const char* path, const char* mode)
{
    if (!strcmp(mode, "wbx")) {
        assert(strstr(path, "settings.ini.tmp."));
        ++exclusive_calls;
        if (fail_open || collisions) {
            errno = fail_open ? EACCES : EEXIST;
            if (collisions)
                --collisions;
            return NULL;
        }
    }
    return fopen(path, mode);
}
static bool SDL_RenamePath(const char* a, const char* b)
{
    return !fail_rename && rename(a, b) == 0;
}

static int probe_fclose(FILE* file)
{
    int status = fclose(file);
    return close_countdown && --close_countdown == 0 ? EOF : status;
}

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

#ifdef ARC_HD_SLICE
static void tig_video_hd_request(bool requested) { hd = requested; }
static bool tig_video_hd_desired(void) { return hd; }
#endif

#define fopen probe_fopen
#define fclose probe_fclose
#include "ui/modern_ini.inc"
#undef fclose
#undef fopen

#include "settings_sync.inc"

int main(int argc, char** argv)
{
#ifdef ARC_HD_SLICE
    hd = true; /* Missing/invalid mode must reset the previous session to Classic.
                */
#endif
    load_settings();
    assert(settings_loaded);
    printf("%d %d %d %d %d %d %d %s %d\n", text_scale, button_scale,
        follow_camera, skip_map_generation, config.cap, config.rate, hd,
        encoding_source, game_encoding);
    unsigned expected_opens = 1;
    if (argc == 2) {
        text_scale = 150;
        fail_rename = !strcmp(argv[1], "--fail-rename");
        fail_open = !strcmp(argv[1], "--fail-open");
        if (!strcmp(argv[1], "--retry-open")) {
            collisions = 1;
            expected_opens = 2;
        }
        if (!strcmp(argv[1], "--open-exhausted")) {
            collisions = MODERN_INI_TEMP_TRIES + 1;
            expected_opens = MODERN_INI_TEMP_TRIES;
        }
        if (!strcmp(argv[1], "--fail-close"))
            close_countdown = 2; /* Existing input first, then the temporary output. */
    }
    save_settings();
    assert(!close_countdown);
    assert(exclusive_calls == expected_opens);
    return 0;
}
