#ifndef ARCANUM_UI_MODERN_HD_SLIDE_H_
#define ARCANUM_UI_MODERN_HD_SLIDE_H_

#include <SDL3/SDL.h>

// The replacement in modern-ui/hd-slides for a slide of this module, or NULL
// to show the original. It must have the proportions of the original.
SDL_Surface* modern_hd_slide_load(const char* module, const char* bmp_path, int original_width, int original_height);

SDL_Surface* modern_hd_slide_load_bounded(const char* module, const char* bmp_path, int original_width, int original_height, size_t budget);

#endif
