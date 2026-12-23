#ifndef ARCANUM_UI_SLIDE_UI_H_
#define ARCANUM_UI_SLIDE_UI_H_

#include <SDL3/SDL.h>

#include "game/context.h"

typedef enum SlideUiType {
    SLIDE_UI_TYPE_END_GAME,
    SLIDE_UI_TYPE_DEATH,
    SLIDE_UI_TYPE_CREDITS,
} SlideUiType;

bool slide_ui_mod_load(void);
void slide_ui_mod_unload(void);
bool slide_ui_is_active(void);
void slide_ui_start(int type);
void slide_ui_enqueue(int slide);
/* The replacement for "slide\\<name>.bmp", or NULL to show the original. */
SDL_Surface* slide_ui_hd_image(const char* bmp_path, int original_width, int original_height, size_t budget);

#endif /* ARCANUM_UI_SLIDE_UI_H_ */
