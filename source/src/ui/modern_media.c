#include "ui/modern_media.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#define MEDIA_PREF "modern-ui/media.ini"
#define MEDIA_V2_PREF "modern-ui/media-v2.ini"
#define MEDIA_V2_VERSION "ReplacementPreferences=2\n"
#define VISUAL_PREF "modern-ui/visual.ini"
#define VISUAL_VERSION "VisualPreferences=1\n"
#define STILLS_PREF "modern-ui/stills.ini"
#define STILLS_VERSION "StillPreferences=1\n"
#define MEDIA_MOVIE_DIR "modern-ui/hd-movies/"
#define MEDIA_MIB (1024ULL * 1024)

enum {
    MEDIA_PORTRAITS = 1 << 0,
    MEDIA_ICONS = 1 << 1,
    MEDIA_MOVIES = 1 << 2,
    MEDIA_MASTER = 1 << 3,
    MEDIA_MAPS = 1 << 4,
    MEDIA_SLIDES = 1 << 5,
    MEDIA_WORLD_MAP = 1 << 6,
    MEDIA_LEGACY = MEDIA_PORTRAITS | MEDIA_ICONS | MEDIA_MOVIES,
    MEDIA_VISUAL = MEDIA_MASTER | MEDIA_MAPS,
    MEDIA_STILLS = MEDIA_SLIDES | MEDIA_WORLD_MAP,
    MEDIA_ALL = MEDIA_LEGACY | MEDIA_VISUAL | MEDIA_STILLS,
    MEDIA_PREFERENCE_CAPACITY = 96,
};

#ifndef ARC_MEDIA_RELEASE_DEFAULTS
#define ARC_MEDIA_RELEASE_DEFAULTS MEDIA_ALL
#endif

static const char* const preference_keys[] = {
    "CharacterPortraits=",
    "ItemIcons=",
    "HDVideos=",
    "ImprovedGraphics=",
    "DetailedMaps=",
    "StorySlides=",
    "WorldMap=",
};

typedef struct MediaPreferences {
    unsigned specified;
    unsigned enabled;
} MediaPreferences;

typedef struct PreferenceFile {
    const char* path;
    const char* version;
    unsigned mask;
} PreferenceFile;

/* Older receivers reject unknown keys, so new rows get a file of their own. */
static const PreferenceFile replacement_file = { MEDIA_V2_PREF, MEDIA_V2_VERSION, MEDIA_LEGACY };
static const PreferenceFile visual_file = { VISUAL_PREF, VISUAL_VERSION, MEDIA_VISUAL };
static const PreferenceFile stills_file = { STILLS_PREF, STILLS_VERSION, MEDIA_STILLS };

static bool loaded;
static MediaPreferences preferences;

static bool read_preference(const char* path, char* bytes, size_t capacity, size_t* length)
{
    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path, &info) || info.type != SDL_PATHTYPE_FILE || info.size >= capacity) {
        return false;
    }
    FILE* file = fopen(path, "rb");
    if (file == NULL) {
        return false;
    }
    *length = fread(bytes, 1, capacity, file);
    bool ok = !ferror(file) && feof(file);
    fclose(file);
    return ok;
}

static bool consume(const char** bytes, size_t* length, const char* field)
{
    size_t size = strlen(field);
    if (*length < size || memcmp(*bytes, field, size) != 0) {
        return false;
    }
    *bytes += size;
    *length -= size;
    return true;
}

static bool decode_preferences(const PreferenceFile* storage, const char* bytes, size_t length, MediaPreferences* result)
{
    if (!consume(&bytes, &length, storage->version)) {
        return false;
    }
    MediaPreferences next = { 0 };
    for (unsigned i = 0; i < sizeof(preference_keys) / sizeof(*preference_keys); ++i) {
        unsigned bit = 1u << i;
        if (!(storage->mask & bit) || !consume(&bytes, &length, preference_keys[i])) {
            continue;
        }
        next.specified |= bit;
        if (consume(&bytes, &length, "on\n")) {
            next.enabled |= bit;
        } else if (!consume(&bytes, &length, "off\n")) {
            return false;
        }
    }
    if (length != 0) {
        return false;
    }
    *result = next;
    return true;
}

static size_t encode_preferences(const PreferenceFile* storage, char* bytes, size_t capacity, MediaPreferences prefs)
{
    int header = snprintf(bytes, capacity, "%s", storage->version);
    if (header < 0 || (size_t)header >= capacity) {
        return 0;
    }
    size_t length = (size_t)header;
    for (unsigned i = 0; i < sizeof(preference_keys) / sizeof(*preference_keys); ++i) {
        unsigned bit = 1u << i;
        if ((storage->mask & prefs.specified & bit) != 0) {
            int field = snprintf(bytes + length, capacity - length, "%s%s\n",
                preference_keys[i], (prefs.enabled & bit) != 0 ? "on" : "off");
            if (field < 0 || (size_t)field >= capacity - length) {
                return 0;
            }
            length += (size_t)field;
        }
    }
    return length;
}

static bool load_file_preferences(const PreferenceFile* storage, MediaPreferences* result)
{
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    size_t length;
    return read_preference(storage->path, bytes, sizeof(bytes), &length)
        && decode_preferences(storage, bytes, length, result);
}

static void load_legacy_preferences(void)
{
    /* A valid legacy player choice applies only to the three replacement rows. */
    char bytes[64];
    size_t length;
    if (read_preference(MEDIA_PREF, bytes, sizeof(bytes), &length)) {
        const char* cursor = bytes;
        if (consume(&cursor, &length, "ReplacementMedia=")) {
            bool enabled = consume(&cursor, &length, "on");
            bool valid_value = enabled || consume(&cursor, &length, "off");
            bool valid_ending = length == 0 || (length == 1 && cursor[0] == '\n')
                || (length == 2 && memcmp(cursor, "\r\n", 2) == 0);
            if (valid_value && valid_ending) {
                preferences = (MediaPreferences) { MEDIA_LEGACY, enabled ? MEDIA_LEGACY : 0 };
            }
        }
    }
}

static void load_preferences(void)
{
    if (loaded) {
        return;
    }
    loaded = true;
    if (!load_file_preferences(&replacement_file, &preferences)) {
        load_legacy_preferences();
    }
    const PreferenceFile* const files[] = { &visual_file, &stills_file };
    for (unsigned i = 0; i < sizeof(files) / sizeof(*files); ++i) {
        MediaPreferences part;
        if (load_file_preferences(files[i], &part)) {
            preferences.specified |= part.specified;
            preferences.enabled |= part.enabled;
        }
    }
}

static bool media_enabled(unsigned bit)
{
    load_preferences();
    unsigned enabled = (preferences.specified & bit) != 0 ? preferences.enabled : ARC_MEDIA_RELEASE_DEFAULTS;
    return (enabled & bit) != 0;
}

bool modern_visual_improvements_enabled(void)
{
    return media_enabled(MEDIA_MASTER);
}

bool modern_visual_maps_enabled(void)
{
    return media_enabled(MEDIA_MAPS);
}

bool modern_visual_maps_active(void)
{
    return modern_visual_improvements_enabled() && modern_visual_maps_enabled();
}

bool modern_media_enabled(void)
{
    return media_enabled(MEDIA_ICONS);
}

bool modern_media_portraits_enabled(void)
{
    return media_enabled(MEDIA_PORTRAITS);
}

bool modern_media_movies_enabled(void)
{
    return media_enabled(MEDIA_MOVIES);
}

bool modern_media_slides_enabled(void)
{
    return media_enabled(MEDIA_SLIDES);
}

bool modern_media_world_map_enabled(void)
{
    return media_enabled(MEDIA_WORLD_MAP);
}

static bool save_preferences(const PreferenceFile* storage, MediaPreferences next)
{
    /* Publish only this namespace with one atomic rename. */
    char temporary[64];
    unsigned long long stamp = (unsigned long long)SDL_GetPerformanceCounter();
    FILE* file = NULL;
    for (unsigned attempt = 0; attempt < 8; attempt++) {
        int length = snprintf(temporary, sizeof(temporary), "%s.tmp.%llu.%u", storage->path, stamp, attempt);
        if (length < 0 || (size_t)length >= sizeof(temporary)) {
            return false;
        }
        file = fopen(temporary, "wbx");
        if (file != NULL) break;
        if (errno != EEXIST) return false;
    }
    if (file == NULL) {
        return false;
    }
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    size_t length = encode_preferences(storage, bytes, sizeof(bytes), next);
    bool ok = length != 0 && fwrite(bytes, 1, length, file) == length;
    ok = fclose(file) == 0 && ok;
    if (!ok || !SDL_RenamePath(temporary, storage->path)) {
        remove(temporary);
        return false;
    }
    preferences = next;
    return true;
}

static bool media_set(unsigned bit, bool active)
{
    load_preferences();
    if ((preferences.specified & bit) != 0 && ((preferences.enabled & bit) != 0) == active) {
        return true;
    }
    MediaPreferences next = preferences;
    next.specified |= bit;
    next.enabled = active ? next.enabled | bit : next.enabled & ~bit;
    return save_preferences((bit & MEDIA_VISUAL) ? &visual_file
            : (bit & MEDIA_STILLS)               ? &stills_file
                                                 : &replacement_file,
        next);
}

bool modern_visual_improvements_set(bool active)
{
    return media_set(MEDIA_MASTER, active);
}

bool modern_visual_maps_set(bool active)
{
    return media_set(MEDIA_MAPS, active);
}

bool modern_media_set(bool active)
{
    return media_set(MEDIA_ICONS, active);
}

bool modern_media_portraits_set(bool active)
{
    return media_set(MEDIA_PORTRAITS, active);
}

bool modern_media_movies_set(bool active)
{
    return media_set(MEDIA_MOVIES, active);
}

bool modern_media_slides_set(bool active)
{
    return media_set(MEDIA_SLIDES, active);
}

bool modern_media_world_map_set(bool active)
{
    return media_set(MEDIA_WORLD_MAP, active);
}

bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity)
{
    bool active = kind == MODERN_MEDIA_MOVIE ? modern_media_movies_enabled()
        : kind == MODERN_MEDIA_PORTRAIT      ? modern_media_portraits_enabled()
        : kind == MODERN_MEDIA_SLIDE         ? modern_media_slides_enabled()
        : kind == MODERN_MEDIA_WORLD_MAP     ? modern_media_world_map_enabled()
                                             : modern_media_enabled();
    if (!modern_visual_improvements_enabled() || !active || !filename || SDL_strchr(filename, '/')
        || SDL_strchr(filename, '\\'))
        return false;
    size_t length = SDL_strlen(filename);
    if (length <= 4 || length > 255)
        return false;

    const char* ext = filename + length - 4;
    int written;
    Uint64 limit;
    switch (kind) {
    case MODERN_MEDIA_PORTRAIT:
    case MODERN_MEDIA_SLIDE:
    case MODERN_MEDIA_WORLD_MAP:
        if (SDL_strcasecmp(ext, ".bmp") != 0)
            return false;
        written = SDL_snprintf(path, capacity, "modern-ui/hd-%s/%.*s.png",
            kind == MODERN_MEDIA_PORTRAIT ? "portraits" : kind == MODERN_MEDIA_SLIDE ? "slides"
                                                                                     : "worldmap",
            (int)length - 4, filename);
        limit = 64 * MEDIA_MIB;
        break;
    case MODERN_MEDIA_ICON:
        if (SDL_strcasecmp(ext, ".art") != 0)
            return false;
        written = palette == 0
            ? SDL_snprintf(path, capacity, "modern-ui/hd-icons/%.*s.png", (int)length - 4, filename)
            : SDL_snprintf(path, capacity, "modern-ui/hd-icons/%.*s.p%d.png", (int)length - 4, filename, palette);
        limit = MEDIA_MIB;
        break;
    case MODERN_MEDIA_MOVIE:
        if (SDL_strcasecmp(ext, ".bik") != 0)
            return false;
        written = SDL_snprintf(path, capacity, MEDIA_MOVIE_DIR "%s", filename);
        return written >= 0 && (size_t)written < capacity;
    default:
        return false;
    }
    if (written < 0 || (size_t)written >= capacity)
        return false;
    if (kind != MODERN_MEDIA_PORTRAIT) {
        for (char* ch = path; *ch; ch++)
            *ch = (char)SDL_tolower((unsigned char)*ch);
    }

    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path, &info) || info.type != SDL_PATHTYPE_FILE)
        return false;
    return info.size > 0 && info.size <= limit;
}

bool modern_media_movie_path(const char* path)
{
    return path && SDL_strncmp(path, MEDIA_MOVIE_DIR, sizeof(MEDIA_MOVIE_DIR) - 1) == 0;
}

bool modern_media_movie_size(int width, int height)
{
    return width > 0 && height > 0
        && width <= MODERN_MEDIA_MOVIE_MAX_WIDTH && height <= MODERN_MEDIA_MOVIE_MAX_HEIGHT;
}

static const char* const movie_presets[MODERN_MEDIA_MOVIE_PRESETS] = { "800", "1080", "1440" };

const char* modern_media_movie_preset(unsigned preset)
{
    return preset < MODERN_MEDIA_MOVIE_PRESETS ? movie_presets[preset] : "loose";
}

bool modern_media_movie_preset_path(const char* movie, unsigned preset, char* path, size_t capacity)
{
    if (preset >= MODERN_MEDIA_MOVIE_PRESETS || !modern_media_movie_path(movie))
        return false;
    int written = SDL_snprintf(path, capacity, MEDIA_MOVIE_DIR "%s/%s",
        movie_presets[preset], movie + sizeof(MEDIA_MOVIE_DIR) - 1);
    return written >= 0 && (size_t)written < capacity;
}

bool modern_media_movie_covers(int width, int height, int output_width, int output_height)
{
    /* Letterboxing scales by the smaller of the two ratios. */
    return width >= output_width || height >= output_height;
}
