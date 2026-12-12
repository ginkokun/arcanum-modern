#ifndef MODERN_PANEL_H
#define MODERN_PANEL_H
#include <SDL3/SDL.h>

/* One immutable, optional background per UI lifetime. No world or input controls. */
const char *panel_prepare(SDL_Renderer *renderer, SDL_Surface *stock);
bool panel_draw_alternate(SDL_Renderer *renderer, const SDL_FRect *rect);
void panel_release(void);
#endif
