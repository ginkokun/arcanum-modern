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
#define MEDIA_MOVIE_DIR "modern-ui/hd-movies/"
#define MEDIA_MIB (1024ULL * 1024)

enum { MEDIA_PREFERENCE_CAPACITY = 96 };

static bool loaded;
static bool improved = true;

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

/* Reads "<field>on" or "<field>off" and says whether the field was there. */
static bool consume_switch(const char** bytes, size_t* length, const char* field, bool* enabled)
{
    if (!consume(bytes, length, field)) return false;
    *enabled = consume(bytes, length, "on\n");
    return *enabled || consume(bytes, length, "off\n");
}

/* Earlier versions also kept a choice for detailed maps in this file. */
static bool load_choice(bool* enabled)
{
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    const char* cursor = bytes;
    size_t length;
    bool maps;
    if (!read_preference(VISUAL_PREF, bytes, sizeof(bytes), &length) || !consume(&cursor, &length, VISUAL_VERSION)
        || !consume_switch(&cursor, &length, "ImprovedGraphics=", enabled)) {
        return false;
    }
    return length == 0 || (consume_switch(&cursor, &length, "DetailedMaps=", &maps) && length == 0);
}

/* Earlier versions had a switch for each kind of replacement. Whoever turned
 * all of them off wants the original look; a single one no longer counts,
 * because nothing on the screen could turn it on again. */
static bool replacements_were_off(void)
{
    static const char* const kinds[] = { "CharacterPortraits=", "ItemIcons=", "HDVideos=" };
    char bytes[MEDIA_PREFERENCE_CAPACITY];
    const char* cursor = bytes;
    size_t length;
    if (read_preference(MEDIA_V2_PREF, bytes, sizeof(bytes), &length) && consume(&cursor, &length, MEDIA_V2_VERSION)) {
        for (unsigned i = 0; i < sizeof(kinds) / sizeof(*kinds); ++i) {
            bool enabled;
            if (!consume_switch(&cursor, &length, kinds[i], &enabled) || enabled) return false;
        }
        return length == 0;
    }
    cursor = bytes;
    if (!read_preference(MEDIA_PREF, bytes, sizeof(bytes), &length) || !consume(&cursor, &length, "ReplacementMedia=off")) {
        return false;
    }
    return length == 0 || (length == 1 && cursor[0] == '\n') || (length == 2 && memcmp(cursor, "\r\n", 2) == 0);
}

bool modern_visual_improvements_enabled(void)
{
    if (!loaded) {
        loaded = true;
        bool enabled;
        improved = load_choice(&enabled) ? enabled : !replacements_were_off();
    }
    return improved;
}

bool modern_visual_improvements_set(bool active)
{
    /* One atomic rename. The files of the earlier switches stay as they are. */
    char temporary[64];
    unsigned long long stamp = (unsigned long long)SDL_GetPerformanceCounter();
    FILE* file = NULL;
    for (unsigned attempt = 0; attempt < 8; attempt++) {
        int length = snprintf(temporary, sizeof(temporary), "%s.tmp.%llu.%u", VISUAL_PREF, stamp, attempt);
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
    bool ok = fprintf(file, VISUAL_VERSION "ImprovedGraphics=%s\n", active ? "on" : "off") > 0;
    ok = fclose(file) == 0 && ok;
    if (!ok || !SDL_RenamePath(temporary, VISUAL_PREF)) {
        remove(temporary);
        return false;
    }
    loaded = true;
    improved = active;
    return true;
}

bool modern_media_path(ModernMediaKind kind, const char* filename, int palette,
    char* path, size_t capacity)
{
    if (!modern_visual_improvements_enabled() || !filename || SDL_strchr(filename, '/')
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
    case MODERN_MEDIA_INTERFACE: {
        const char* folder = kind == MODERN_MEDIA_ICON ? "icons" : "interface";
        if (SDL_strcasecmp(ext, ".art") != 0)
            return false;
        written = palette == 0
            ? SDL_snprintf(path, capacity, "modern-ui/hd-%s/%.*s.png", folder, (int)length - 4, filename)
            : SDL_snprintf(path, capacity, "modern-ui/hd-%s/%.*s.p%d.png", folder, (int)length - 4, filename, palette);
        limit = 8 * MEDIA_MIB;
        break;
    }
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
