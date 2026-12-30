#include "game/gmovie.h"

#include <stdio.h>

#include "game/gsound.h"
#include "game/mes.h"
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
#include "ui/modern_media.h"
#include "ui/modern_movie.h"
#endif
#include "ui/modern_subtitles.h"

/**
 * "movies.mes"
 *
 * 0x59F02C
 */
static mes_file_handle_t movies_mes_file = MES_FILE_HANDLE_INVALID;

/**
 * Called when a module is being loaded.
 *
 * 0x40DE20
 */
bool gmovie_mod_load(void)
{
    // Load "movies.mes" (might be absent).
    if (!mes_load("movies\\movies.mes", &movies_mes_file)) {
        movies_mes_file = MES_FILE_HANDLE_INVALID;
    }

    return true;
}

/**
 * Called when a module is being unloaded.
 *
 * 0x40DE50
 */
void gmovie_mod_unload(void)
{
    // Unload "movies.mes".
    if (movies_mes_file != MES_FILE_HANDLE_INVALID) {
        mes_unload(movies_mes_file);
        movies_mes_file = MES_FILE_HANDLE_INVALID;
    }
}

/**
 * Plays a game movie specified by ID (from "movies.mes" file).
 *
 * 0x40DE70
 */
void gmovie_play(int movie, GameMovieFlags flags, int sound_track)
{
    MesFileEntry mes_file_entry;
    char path[TIG_MAX_PATH];

    // Check if "movies.mes" was successfully initialized.
    if (movies_mes_file == MES_FILE_HANDLE_INVALID) {
        return;
    }

    // Search for file name in "movies.mes".
    mes_file_entry.num = movie;
    if (!mes_search(movies_mes_file, &mes_file_entry)) {
        return;
    }

    // Build a full movie path and play it.
    snprintf(path, sizeof(path), "movies\\%s", mes_file_entry.str);
    gmovie_play_path(path, flags, sound_track);
}

/**
 * Plays a game movie specified by its file path.
 *
 * 0x40DEE0
 */
void gmovie_play_path(const char* path, GameMovieFlags flags, int sound_track)
{
    char temp_path[TIG_MAX_PATH];
    unsigned int movie_flags;

#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    // Presentation-only replacements live outside the campaign data and map cache.
    uint64_t deadline = SDL_GetTicksNS() + 2 * SDL_NS_PER_SECOND;
    char replacement[TIG_MAX_PATH];
    bool replaced = SDL_strncasecmp(path, "movies\\", 7) == 0
        && modern_media_path(MODERN_MEDIA_MOVIE, path + 7, 0, replacement, sizeof(replacement))
        && modern_movie_prepare_at(replacement, sound_track, deadline);
    if (!replaced && !tig_file_extract(path, temp_path)) {
        modern_movie_cancel();
        return;
    }
#else
    if (!tig_file_extract(path, temp_path)) return;
#endif

    // Lock game sound system to ensure exclusive audio access during movie
    // playback.
    gsound_lock();

    // Convert game movie flags to TIG movie flags.
    movie_flags = 0;

    if ((flags & GAME_MOVIE_FADE_IN) != 0) {
        movie_flags |= TIG_MOVIE_FADE_IN;
    }

    if ((flags & GAME_MOVIE_FADE_OUT) != 0) {
        movie_flags |= TIG_MOVIE_FADE_OUT;
    }

    if ((flags & GAME_MOVIE_IGNORE_KEYBOARD) != 0) {
        movie_flags |= TIG_MOVIE_IGNORE_KEYBOARD;
    }

    if ((flags & GAME_MOVIE_NO_FINAL_FLIP) != 0) {
        movie_flags |= TIG_MOVIE_NO_FINAL_FLIP;
    }

    // Play the movie. This is a blocking call, which will return when movie
    // playback ends.
    // Subtitles follow the original game path, whichever file is played.
    modern_subtitles_prepare_movie(path, sound_track);
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    if (!replaced) {
        tig_movie_play(temp_path, movie_flags, sound_track);
    } else if (tig_movie_play(replacement, movie_flags, sound_track) != TIG_OK
        && tig_file_extract(path, temp_path)) {
        modern_subtitles_prepare_movie(path, sound_track);
        tig_movie_play(temp_path, movie_flags, sound_track);
    }
#else
    tig_movie_play(temp_path, movie_flags, sound_track);
#endif
    modern_subtitles_close(modern_subtitles_take_movie());

    // Resume sound system.
    gsound_unlock();
}
