#include "ui/modern_media.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#define MEDIA_PREF "modern-ui/media.ini"
#define MEDIA_V2_PREF "modern-ui/media-v2.ini"
#define MEDIA_V2_VERSION "ReplacementPreferences=2\n"
#define MEDIA_MOVIE_DIR "modern-ui/hd-movies/"
#define MEDIA_MIB (1024ULL * 1024)

enum {
    MEDIA_PORTRAITS = 1 << 0,
    MEDIA_ICONS = 1 << 1,
    MEDIA_MOVIES = 1 << 2,
    MEDIA_MASTER = 1 << 3,
    MEDIA_MAPS = 1 << 4,
    MEDIA_LEGACY = MEDIA_PORTRAITS | MEDIA_ICONS | MEDIA_MOVIES,
    MEDIA_ALL = MEDIA_LEGACY | MEDIA_MASTER | MEDIA_MAPS,
    MEDIA_PREFERENCE_CAPACITY = 144,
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
};

typedef struct MediaPreferences {
    unsigned specified;
    unsigned enabled;
} MediaPreferences;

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

static bool decode_preferences(const char* bytes, size_t length, MediaPreferences* result)
{
    if (!consume(&bytes, &length, MEDIA_V2_VERSION)) {
        return false;
    }
    MediaPreferences next = { 0 };
    for (unsigned i = 0; i < sizeof(preference_keys) / sizeof(*preference_keys); ++i) {
        unsigned bit = 1u << i;
        if (!consume(&bytes, &length, preference_keys[i])) {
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

static size_t encode_preferences(char* bytes, size_t capacity, MediaPreferences prefs)
{
    int header = snprintf(bytes, capacity, "%s", MEDIA_V2_VERSION);
    if (header < 0 || (size_t)header >= capacity) {
        return 0;
    }
    size_t length = (size_t)header;
    for (unsigned i = 0; i < sizeof(preference_keys) / sizeof(*preference_keys); ++i) {
        unsigned bit = 1u << i;
        if ((prefs.specified & bit) != 0) {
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

static void load_preferences(void)
{
    if (loaded) {
        return;
    }
    loaded = true;
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    size_t length;
    if (read_preference(MEDIA_V2_PREF, bytes, sizeof(bytes), &length)
        && decode_preferences(bytes, length, &preferences)) {
        return;
    }

    /* A legacy player choice applies to every row. Do not rewrite that file. */
    if (read_preference(MEDIA_PREF, bytes, 64, &length)) {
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

static bool save_preferences(MediaPreferences next)
{
    /* Publish all explicit choices with one atomic rename, or leave them unchanged. */
    char temporary[sizeof(MEDIA_V2_PREF) + 32];
    unsigned long long stamp = (unsigned long long)SDL_GetPerformanceCounter();
    FILE* file = NULL;
    for (unsigned attempt = 0; attempt < 8; attempt++) {
        snprintf(temporary, sizeof(temporary), MEDIA_V2_PREF ".tmp.%llu.%u", stamp, attempt);
        file = fopen(temporary, "wbx");
        if (file != NULL) break;
        if (errno != EEXIST) return false;
    }
    if (file == NULL) {
        return false;
    }
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    size_t length = encode_preferences(bytes, sizeof(bytes), next);
    bool ok = length != 0 && fwrite(bytes, 1, length, file) == length;
    ok = fclose(file) == 0 && ok;
    if (!ok || !SDL_RenamePath(temporary, MEDIA_V2_PREF)) {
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
    return save_preferences(next);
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

bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity)
{
    bool active = kind == MODERN_MEDIA_MOVIE ? modern_media_movies_enabled()
        : kind == MODERN_MEDIA_PORTRAIT      ? modern_media_portraits_enabled()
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
        if (SDL_strcasecmp(ext, ".bmp") != 0)
            return false;
        written = SDL_snprintf(path, capacity, "modern-ui/hd-portraits/%.*s.png", (int)length - 4, filename);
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
    if (kind == MODERN_MEDIA_ICON) {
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
