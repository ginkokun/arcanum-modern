#ifndef ARCANUM_UI_MODERN_MEDIA_H_
#define ARCANUM_UI_MODERN_MEDIA_H_

#include <stdbool.h>
#include <stddef.h>

typedef enum ModernMediaKind {
    MODERN_MEDIA_PORTRAIT,
    MODERN_MEDIA_ICON,
    MODERN_MEDIA_MOVIE,
    MODERN_MEDIA_SLIDE,
    MODERN_MEDIA_WORLD_MAP,
} ModernMediaKind;

/* Remembered choices are distinct from the master-gated asset lookup. */
bool modern_visual_improvements_enabled(void);
bool modern_visual_improvements_set(bool enabled);
bool modern_visual_maps_enabled(void);
bool modern_visual_maps_set(bool enabled);
bool modern_visual_maps_active(void);

/* Controls optional replacement inventory icons.
 * Safe before UI initialization, including the first startup logo. */
bool modern_media_enabled(void);
bool modern_media_set(bool enabled);
bool modern_media_portraits_enabled(void);
bool modern_media_portraits_set(bool enabled);
bool modern_media_movies_enabled(void);
bool modern_media_movies_set(bool enabled);
bool modern_media_slides_enabled(void);
bool modern_media_slides_set(bool enabled);
bool modern_media_world_map_enabled(void);
bool modern_media_world_map_set(bool enabled);
/* Slides and world maps belong to one module: name them "<module>-<file>.bmp".
 * Movie lookup maps the selected name only; the player's timed preflight does all movie I/O. */
bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity);
bool modern_media_movie_path(const char* path);
enum {
    MODERN_MEDIA_MOVIE_MAX_WIDTH = 3840,
    MODERN_MEDIA_MOVIE_MAX_HEIGHT = 2160,
    MODERN_MEDIA_MOVIE_PRESETS = 3,
};
bool modern_media_movie_size(int width, int height);
/* Height presets in ascending order, each a folder beside the loose movies.
 * Names only: like the movie lookup above, these never touch the disk. */
const char* modern_media_movie_preset(unsigned preset);
bool modern_media_movie_preset_path(const char* movie, unsigned preset, char* path, size_t capacity);
/* Whether letterboxing this picture into the output needs no enlargement. */
bool modern_media_movie_covers(int width, int height, int output_width, int output_height);

#endif /* ARCANUM_UI_MODERN_MEDIA_H_ */
