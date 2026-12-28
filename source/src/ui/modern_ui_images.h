#ifndef MODERN_UI_IMAGES_H
#define MODERN_UI_IMAGES_H

#include <SDL3/SDL.h>

extern const unsigned char modern_gamepad_buttons_png[];
extern const size_t modern_gamepad_buttons_png_size;
extern const unsigned char modern_confirmation_png[], modern_gamepad_wheel_png[];
extern const size_t modern_confirmation_png_size, modern_gamepad_wheel_png_size;
extern const unsigned char modern_character_panels_png[], modern_character_sheet_png[];
extern const size_t modern_character_panels_png_size, modern_character_sheet_png_size;
extern const unsigned char modern_inventory_actions_png[], modern_inventory_rack_png[];
extern const size_t modern_inventory_actions_png_size, modern_inventory_rack_png_size;

// Keep custom artwork optional. The stock PNGs travel with the engine.
static inline SDL_Surface* modern_ui_image(const char* path, int width, int height,
    const unsigned char* png, size_t size)
{
    SDL_Surface* surface = SDL_LoadPNG(path);
    /* A proportional atlas can accept custom artwork at any resolution. */
    if (surface && ((!width && !height) || (surface->w == width && surface->h == height))) return surface;
    if (surface) SDL_DestroySurface(surface);
    SDL_IOStream* input = SDL_IOFromConstMem(png, size);
    return input ? SDL_LoadPNG_IO(input, true) : NULL;
}

#endif
