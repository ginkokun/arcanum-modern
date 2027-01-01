#ifndef LAUNCHER_WINDOW_FIT_H
#define LAUNCHER_WINDOW_FIT_H

#include <SDL3/SDL_rect.h>

// SDL window coordinates describe the client area. Reserve space for decorations
// even if the window manager cannot measure them before the first show.
static SDL_Rect launcher_client_area(SDL_Rect work, int top, int left, int bottom, int right)
{
    left = SDL_max(left, 10);
    top = SDL_max(top, 50);
    return (SDL_Rect){work.x + left, work.y + top,
        SDL_max(45, work.w - left - SDL_max(right, 10)),
        SDL_max(31, work.h - top - SDL_max(bottom, 10))};
}

// Keep the old center when possible, including on monitors left of the primary.
static SDL_Rect launcher_fit_window(SDL_Rect current, SDL_Point wanted, SDL_Rect area)
{
    if (wanted.x > area.w || wanted.y > area.h) {
        int units = SDL_min(area.w / 45, area.h / 31);
        wanted = (SDL_Point){45 * units, 31 * units};
    }
    int x = current.x + (current.w - wanted.x) / 2;
    int y = current.y + (current.h - wanted.y) / 2;
    return (SDL_Rect){SDL_clamp(x, area.x, area.x + area.w - wanted.x),
        SDL_clamp(y, area.y, area.y + area.h - wanted.y), wanted.x, wanted.y};
}

#endif
