#ifndef ARCANUM_UI_MODERN_DEATH_SCENE_H_
#define ARCANUM_UI_MODERN_DEATH_SCENE_H_

#include <SDL3/SDL.h>

// The grave on a windy evening, in place of its still picture.

// Starts to read the pictures and to set the scene up beside the game, for a
// scene that is needed soon. Without it modern_death_scene_load() does it all.
void modern_death_scene_prepare(void);

// Gives the scene to the renderer and draws it once, unseen: the next frame has
// to clear the output. Nothing is kept when one of the pictures is missing or
// cannot be read, or when SDL draws without a graphics card.
void modern_death_scene_load(SDL_Renderer* renderer);

// Whether the scene is loaded.
bool modern_death_scene_ready(void);

// Draws the scene of this moment over the whole output, in its own pixels.
void modern_death_scene_draw(SDL_Renderer* renderer, int width, int height);

// Also ends a preparation that nobody used.
void modern_death_scene_release(void);

#endif
