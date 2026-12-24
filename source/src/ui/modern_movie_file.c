#include "ui/modern_media.h"
#include "ui/modern_movie_worker.h"
#include <SDL3/SDL.h>
#include <tig/tig.h>

static MovieFile* movie_file_prepared;

bool movie_file_prepare(const char* path, int sound_track, uint64_t deadline)
{
    SDL_Renderer* renderer;
    // modern_movie_prepare_at has already disposed any previous file.
    if (tig_video_renderer_get(&renderer) != TIG_OK) return false;
    Sint64 texture_limit = SDL_GetNumberProperty(SDL_GetRendererProperties(renderer),
        SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 0);
    if (movie_file_is_busy()) {
        SDL_Log("Replacement movie refused: reason=preflight_busy");
        return false;
    }
    const char* paths[MOVIE_CANDIDATE_COUNT] = { NULL, NULL, NULL, path };
    int width = 0, height = 0;
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    _Static_assert(MOVIE_PRESET_COUNT == MODERN_MEDIA_MOVIE_PRESETS, "movie preset table mismatch");
    char presets[MOVIE_PRESET_COUNT][TIG_MAX_PATH];
    SDL_PumpEvents();
    if (!SDL_GetRenderOutputSize(renderer, &width, &height)) width = height = 0;
    for (unsigned i = 0; i < MOVIE_PRESET_COUNT; ++i)
        if (modern_media_movie_preset_path(path, i, presets[i], sizeof(presets[i]))) paths[i] = presets[i];
#endif
    MovieFile* file = movie_file_start_candidates(paths, sound_track, texture_limit, width, height);
    if (file == NULL) {
        SDL_Log("Replacement movie refused: reason=preflight_worker");
        return false;
    }

    MovieFileState state;
    // First observation at or after the one deadline is the decision point.
    // DONE still wins if the main thread was descheduled near the deadline.
    for (;;) {
        state = movie_file_poll(file, SDL_GetTicksNS() >= deadline);
        if (state != MOVIE_FILE_RUNNING) break;
        // Some controllers are only read when polled; preserve short presses.
        SDL_UpdateJoysticks();
        SDL_Delay(5);
    }
    for (unsigned i = 0; i < MOVIE_CANDIDATE_COUNT; ++i) {
        const char* reason = movie_file_refusal(i);
        if (reason) SDL_Log("Replacement movie variant refused: preset=%s reason=%s", modern_media_movie_preset(i), reason);
    }
    if (state == MOVIE_FILE_ABANDONED) {
        SDL_Log("Replacement movie refused: reason=timeout");
        return false;
    }
    if (!movie_file_usable(file)) {
        const char* problem = movie_file_problem(file);
        if (problem != NULL) SDL_Log("Replacement movie refused: reason=%s", problem);
        movie_file_close(file);
        return false;
    }
    movie_file_prepared = file;
    return true;
}

MovieFile* movie_file_take(void)
{
    MovieFile* file = movie_file_prepared;
    movie_file_prepared = NULL;
    return file;
}
