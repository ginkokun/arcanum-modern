/* Draws the inventory, the trades and the containers for a hero of magick or of technology: ../dressed.h. */
#include <SDL3/SDL.h>
#include <stdint.h>
static int probe_points(int64_t object, int stat);
static Uint32* probe_icon_pixels(int id, void* size);
static void probe_dress(void);
static void probe_corners(SDL_FRect box);
#include "../../game_windows/probe.c"
#include "../dressed.h"
