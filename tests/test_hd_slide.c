// Replacement story slides: which file is taken, and what sends the game back to the original.
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "ui/modern_hd_slide.h"
#include "ui/modern_media.h"

#define SLIDE "modern-ui/hd-slides/arcanum-tale.png"

static int refusals;

static void SDLCALL count_refusals(void* userdata, int category, SDL_LogPriority priority, const char* message)
{
    (void)userdata;
    (void)category;
    (void)priority;
    if (strstr(message, "HD slide: " SLIDE " is not usable") != NULL) refusals++;
}

static void save(const char* path, int width, int height)
{
    SDL_Surface* surface = SDL_CreateSurface(width, height, SDL_PIXELFORMAT_RGB24);
    assert(surface != NULL && SDL_FillSurfaceRect(surface, NULL, SDL_MapSurfaceRGB(surface, 0x11, 0x22, 0x33)));
    assert(SDL_SavePNG(surface, path));
    SDL_DestroySurface(surface);
}

static bool shown(const char* module, const char* bmp, int width, int height)
{
    SDL_Surface* image = modern_hd_slide_load(module, bmp, 8, 6);
    if (image == NULL) return false;
    Uint8 r, g, b;
    assert(image->w == width && image->h == height);
    assert(SDL_ReadSurfacePixel(image, width / 2, height / 2, &r, &g, &b, NULL));
    assert(r == 0x11 && g == 0x22 && b == 0x33);
    SDL_DestroySurface(image);
    return true;
}

static void refused(const char* why)
{
    int before = refusals;
    if (shown("Arcanum", "slide\\Tale.BMP", 16, 12) || refusals != before + 1) {
        fprintf(stderr, "not refused once: %s\n", why);
        assert(false);
    }
}

// Run it in an empty folder: it writes to modern-ui there.
int main(void)
{
    assert(!SDL_GetPathInfo("modern-ui", NULL));
    SDL_SetLogOutputFunction(count_refusals, NULL);

    assert(!shown("Arcanum", "slide\\Tale.BMP", 16, 12) && refusals == 0);
    assert(SDL_CreateDirectory("modern-ui/hd-slides"));
    save(SLIDE, 16, 12);
    assert(shown("Arcanum", "slide\\Tale.BMP", 16, 12));
    assert(modern_hd_slide_load_bounded("Arcanum", "slide\\Tale.BMP", 8, 6, 16 * 12 * 4 - 1) == NULL);
    SDL_Surface* exact = modern_hd_slide_load_bounded("Arcanum", "slide\\Tale.BMP", 8, 6, 16 * 12 * 4);
    assert(exact != NULL);
    SDL_DestroySurface(exact);
    refusals = 0;
    assert(!shown("Vormantown", "slide\\Tale.BMP", 16, 12));
    assert(!shown("Arcanum", "slide\\Other.bmp", 16, 12) && refusals == 0);
    assert(modern_hd_slide_load("Arcanum", "slide\\Tale.bmp", 0, 0) == NULL && refusals == 0);

    // "Originals only" hides the file and keeps it.
    assert(modern_visual_improvements_set(false) && !shown("Arcanum", "slide\\Tale.BMP", 16, 12));
    assert(modern_visual_improvements_set(true) && shown("Arcanum", "slide\\Tale.BMP", 16, 12) && refusals == 0);

    save(SLIDE, 16, 13);
    refused("other proportions");
    save(SLIDE, 4100, 3075);
    refused("too large");

    // A small file whose header promises a huge picture is not decoded.
    save(SLIDE, 16, 12);
    size_t length;
    Uint8* bytes = SDL_LoadFile(SLIDE, &length);
    assert(bytes != NULL);
    bytes[16] = bytes[20] = 0x40;
    assert(SDL_SaveFile(SLIDE, bytes, length));
    refused("huge header");
    bytes[16] = bytes[20] = 0;
    assert(SDL_SaveFile(SLIDE, bytes, 40));
    refused("cut short");
    assert(SDL_SaveFile(SLIDE, bytes, 12));
    refused("cut inside the header");
    SDL_free(bytes);
    assert(SDL_SaveFile(SLIDE, "BM", 2));
    refused("not a PNG");
    assert(SDL_RemovePath(SLIDE) && SDL_CreateDirectory(SLIDE));
    refused("a folder");

    puts("PASS: HD story slides are taken by module and name, and unusable files leave the original");
    return 0;
}
