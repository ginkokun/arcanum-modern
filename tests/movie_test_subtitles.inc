/* The standalone movie players have no campaign, font or settings.
 * Track the subtitle handoff without loading game resources. */
#include "ui/modern_subtitles.h"

struct ModernSubtitles {
    int track;
    int frames;
    bool open;
};

static ModernSubtitles test_captions;
static ModernSubtitles* pending_captions;

void modern_subtitles_prepare_movie(const char* path, int track)
{
    assert(path && !test_captions.open);
    test_captions = (ModernSubtitles){ .track = track, .open = true };
    pending_captions = &test_captions;
}

ModernSubtitles* modern_subtitles_take_movie(void)
{
    ModernSubtitles* result = pending_captions;
    pending_captions = NULL;
    return result;
}

bool modern_subtitles_update(ModernSubtitles* subtitles, Uint64 ms)
{
    (void)ms;
    assert(subtitles == &test_captions && subtitles->open);
    return false;
}

void modern_subtitles_draw(ModernSubtitles* subtitles, SDL_Renderer* renderer)
{
    assert(renderer && subtitles == &test_captions && subtitles->open);
    subtitles->frames++;
}

void modern_subtitles_close(ModernSubtitles* subtitles)
{
    if (!subtitles) return;
    assert(subtitles == &test_captions && subtitles->open);
    subtitles->open = false;
}
