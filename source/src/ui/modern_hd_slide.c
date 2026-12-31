#include "ui/modern_hd_slide.h"

#include "ui/modern_media.h"

#define MAX_BYTES (64 << 20)
#define MAX_SIDE 4096

// The size is read from the header before the decoder may allocate the picture.
static bool header_fits(const Uint8* bytes, size_t length, int original_width, int original_height, size_t budget)
{
    static const Uint8 start[] = { 137, 'P', 'N', 'G', 13, 10, 26, 10, 0, 0, 0, 13, 'I', 'H', 'D', 'R' };
    if (length < sizeof(start) + 8 || SDL_memcmp(bytes, start, sizeof(start)) != 0) return false;

    Uint32 width = 0, height = 0;
    for (int i = 0; i < 4; i++) {
        width = (width << 8) | bytes[sizeof(start) + i];
        height = (height << 8) | bytes[sizeof(start) + 4 + i];
    }
    return width > 0 && height > 0 && width <= MAX_SIDE && height <= MAX_SIDE
        && (Uint64)width * height * 4 <= budget
        && (Uint64)width * original_height == (Uint64)height * original_width;
}

SDL_Surface* modern_hd_slide_load_bounded(const char* module, const char* bmp_path, int original_width, int original_height, size_t budget)
{
    if (!modern_visual_improvements_enabled() || !module || original_width <= 0 || original_height <= 0 || budget < 4) return NULL;

    // Modules reuse slide names for different pictures.
    const char* name = SDL_strrchr(bmp_path, '\\');
    name = name != NULL ? name + 1 : bmp_path;
    const char* dot = SDL_strrchr(name, '.');
    int stem = (int)(dot != NULL ? (size_t)(dot - name) : SDL_strlen(name));
    char path[512];
    int written = SDL_snprintf(path, sizeof(path), "modern-ui/hd-slides/%s-%.*s.png", module, stem, name);
    if (written < 0 || written >= (int)sizeof(path)) return NULL;
    SDL_strlwr(path);

    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path, &info)) return NULL;

    SDL_Surface* image = NULL;
    if (info.type == SDL_PATHTYPE_FILE && info.size <= MAX_BYTES) {
        size_t length;
        Uint8* bytes = SDL_LoadFile(path, &length);
        if (bytes != NULL && header_fits(bytes, length, original_width, original_height, budget)) {
            image = SDL_LoadPNG_IO(SDL_IOFromConstMem(bytes, length), true);
        }
        SDL_free(bytes);
    }
    if (image == NULL) SDL_Log("HD slide: %s is not usable; showing the original", path);
    return image;
}

SDL_Surface* modern_hd_slide_load(const char* module, const char* bmp_path, int original_width, int original_height)
{
    return modern_hd_slide_load_bounded(module, bmp_path, original_width, original_height, MAX_BYTES);
}
