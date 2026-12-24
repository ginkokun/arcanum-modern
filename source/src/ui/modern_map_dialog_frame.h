#ifndef UI_MODERN_MAP_DIALOG_FRAME_H_
#define UI_MODERN_MAP_DIALOG_FRAME_H_

#include <SDL3/SDL.h>

static inline void modern_map_dialog_clear_frame(SDL_Renderer* renderer)
{
    // This modal presents directly, without TIG's full-target clear. A logical
    // background fill may leave the output gutters from a previous frame.
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, SDL_ALPHA_OPAQUE);
    SDL_RenderClear(renderer);
}

#endif /* UI_MODERN_MAP_DIALOG_FRAME_H_ */
