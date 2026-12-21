#include "ui/modern_media.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#define MEDIA_PREF "modern-ui/media.ini"
#define MEDIA_V2_PREF "modern-ui/media-v2.ini"
#define MEDIA_OFF "ReplacementMedia=off"
#define MEDIA_V2_VERSION "ReplacementPreferences=2\n"
#define MEDIA_V2_PORTRAITS "CharacterPortraits="
#define MEDIA_V2_ICONS "ItemIcons="
#define MEDIA_V2_MOVIE "HDVideos="
#define MEDIA_MOVIE_DIR "modern-ui/hd-movies/"
#define MEDIA_MIB (1024ULL * 1024)

typedef struct MediaPreferences {
    bool portraits;
    bool icons;
    bool movies;
} MediaPreferences;

static bool loaded;
static MediaPreferences preferences = { true, true, true };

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

static size_t encode_preferences(char* bytes, size_t capacity, MediaPreferences prefs)
{
    return (size_t)snprintf(bytes, capacity,
        MEDIA_V2_VERSION MEDIA_V2_PORTRAITS "%s\n" MEDIA_V2_ICONS "%s\n" MEDIA_V2_MOVIE "%s\n",
        prefs.portraits ? "on" : "off", prefs.icons ? "on" : "off", prefs.movies ? "on" : "off");
}

static void load_preferences(void)
{
    if (loaded) {
        return;
    }
    loaded = true;
    char bytes[96];
    size_t length;
    if (read_preference(MEDIA_V2_PREF, bytes, sizeof(bytes), &length)) {
        for (unsigned option = 0; option < 8; ++option) {
            MediaPreferences candidate = { (option & 1) != 0, (option & 2) != 0, (option & 4) != 0 };
            char canonical[96];
            size_t size = encode_preferences(canonical, sizeof(canonical), candidate);
            if (size == length && memcmp(bytes, canonical, size) == 0) {
                preferences = candidate;
                return;
            }
        }
    }

    /* Old versions still read exactly this file. Never rewrite it. */
    if (read_preference(MEDIA_PREF, bytes, 64, &length)) {
        bool legacy = !((length == sizeof(MEDIA_OFF) - 1 && memcmp(bytes, MEDIA_OFF, length) == 0)
            || (length == sizeof(MEDIA_OFF "\n") - 1 && memcmp(bytes, MEDIA_OFF "\n", length) == 0)
            || (length == sizeof(MEDIA_OFF "\r\n") - 1 && memcmp(bytes, MEDIA_OFF "\r\n", length) == 0));
        preferences = (MediaPreferences) { legacy, legacy, legacy };
    }
}

bool modern_media_enabled(void)
{
    load_preferences();
    return preferences.icons;
}

bool modern_media_portraits_enabled(void)
{
    load_preferences();
    return preferences.portraits;
}

bool modern_media_movies_enabled(void)
{
    load_preferences();
    return preferences.movies;
}

static bool save_preferences(MediaPreferences next)
{
    /* A failed write cannot change either value; both use one atomic rename. */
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
    char bytes[96];
    size_t length = encode_preferences(bytes, sizeof(bytes), next);
    bool ok = fwrite(bytes, 1, length, file) == length;
    ok = fclose(file) == 0 && ok;
    if (!ok || !SDL_RenamePath(temporary, MEDIA_V2_PREF)) {
        remove(temporary);
        return false;
    }
    preferences = next;
    return true;
}

bool modern_media_set(bool active)
{
    return modern_media_enabled() == active
        || save_preferences((MediaPreferences) { preferences.portraits, active, preferences.movies });
}

bool modern_media_portraits_set(bool active)
{
    return modern_media_portraits_enabled() == active
        || save_preferences((MediaPreferences) { active, preferences.icons, preferences.movies });
}

bool modern_media_movies_set(bool active)
{
    return modern_media_movies_enabled() == active
        || save_preferences((MediaPreferences) { preferences.portraits, preferences.icons, active });
}

bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity)
{
    bool active = kind == MODERN_MEDIA_MOVIE ? modern_media_movies_enabled()
        : kind == MODERN_MEDIA_PORTRAIT      ? modern_media_portraits_enabled()
                                             : modern_media_enabled();
    if (!active || !filename || SDL_strchr(filename, '/')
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
