#ifndef ARCANUM_UI_MODERN_SUBTITLES_H_
#define ARCANUM_UI_MODERN_SUBTITLES_H_

#include <SDL3/SDL.h>

#define MODERN_SUBTITLES_KEY "modern subtitles"
#define MODERN_SUBTITLES_BUNDLED "modern-ui/subtitles/en"

typedef struct ModernSubtitles ModernSubtitles;

/* Loads the SubRip file beside `media_path`: the selected language pack's
 * file if it has one, otherwise the campaign's through the game file system,
 * otherwise the English file bundled under MODERN_SUBTITLES_BUNDLED. Track 0 uses
 * NAME.srt, another audio track NAME.TRACK.srt. Returns NULL when subtitles
 * are disabled or no usable file exists. `kind` names the media in the log. */
ModernSubtitles* modern_subtitles_open(const char* media_path, int track, const char* kind);
/* Sets the playback position; returns true when the visible line changed. */
bool modern_subtitles_update(ModernSubtitles* subtitles, Uint64 ms);
/* Draws the current line in output pixels at the bottom of the screen. */
void modern_subtitles_draw(ModernSubtitles* subtitles, SDL_Renderer* renderer);
void modern_subtitles_close(ModernSubtitles* subtitles);

/* Movies: the game path is known before the native player receives the
 * extracted file, so the subtitles are handed over. */
void modern_subtitles_prepare_movie(const char* media_path, int track);
ModernSubtitles* modern_subtitles_take_movie(void);

#endif /* ARCANUM_UI_MODERN_SUBTITLES_H_ */
