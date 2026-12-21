#include "ui/modern_media.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#define MEDIA_PREF "modern-ui/media.ini"
#define MEDIA_TEMP MEDIA_PREF ".tmp"
#define MEDIA_OFF "ReplacementMedia=off"
#define MEDIA_ON "ReplacementMedia=on"
#define MEDIA_MOVIE_DIR "modern-ui/hd-movies/"
#define MEDIA_MIB (1024ULL * 1024)

static bool loaded;
static bool enabled = true;

bool modern_media_enabled(void)
{
    if (!loaded) {
        loaded = true;
        SDL_PathInfo info;
        if (!SDL_GetPathInfo(MEDIA_PREF, &info) || info.type != SDL_PATHTYPE_FILE || info.size > 64) {
            return enabled;
        }

        FILE* file = fopen(MEDIA_PREF, "rb");
        if (file != NULL) {
            char value[64];
            size_t length = fread(value, 1, sizeof(value), file);
            if (!ferror(file) && feof(file)) {
                enabled = !((length == sizeof(MEDIA_OFF) - 1 && memcmp(value, MEDIA_OFF, length) == 0)
                    || (length == sizeof(MEDIA_OFF "\n") - 1 && memcmp(value, MEDIA_OFF "\n", length) == 0)
                    || (length == sizeof(MEDIA_OFF "\r\n") - 1 && memcmp(value, MEDIA_OFF "\r\n", length) == 0));
            }
            fclose(file);
        }
    }
    return enabled;
}

bool modern_media_set(bool active)
{
    if (modern_media_enabled() == active) {
        return true;
    }

    /* Do not reuse or remove a previous writer's temporary file. Keep the
     * new file in the preference directory so the rename can stay atomic. */
    char temporary[sizeof(MEDIA_TEMP) + 32];
    unsigned long long stamp = (unsigned long long)SDL_GetPerformanceCounter();
    FILE* file = NULL;
    for (unsigned attempt = 0; attempt < 8; attempt++) {
        snprintf(temporary, sizeof(temporary), MEDIA_TEMP ".%llu.%u", stamp, attempt);
        file = fopen(temporary, "wbx");
        if (file != NULL) break;
        if (errno != EEXIST) return false;
    }
    if (file == NULL) {
        return false;
    }
    bool ok = fputs(active ? MEDIA_ON "\n" : MEDIA_OFF "\n", file) >= 0;
    ok = fclose(file) == 0 && ok;
    if (!ok || !SDL_RenamePath(temporary, MEDIA_PREF)) {
        remove(temporary);
        return false;
    }
    enabled = active;
    return true;
}

bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity)
{
    if (!modern_media_enabled() || !filename || SDL_strchr(filename, '/')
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
