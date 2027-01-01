#include <assert.h>
#include <stdio.h>
#include "../tools/launcher-ui/window_fit.h"

static void check_fit(SDL_Rect current, SDL_Point wanted, SDL_Rect area, int width, int height)
{
    SDL_Rect next = launcher_fit_window(current,wanted,area);
    assert(next.w == width && next.h == height);
    assert(next.x >= area.x && next.y >= area.y);
    assert(next.x + next.w <= area.x + area.w);
    assert(next.y + next.h <= area.y + area.h);
}

int main(void)
{
    SDL_Rect screen = {0,0,1920,1040}; // 1080p less a 40-pixel taskbar
    SDL_Rect area = launcher_client_area(screen,64,16,16,16);
    assert(area.x == 16 && area.y == 64 && area.w == 1888 && area.h == 960);
    SDL_Rect normal = {510,230,900,620};
    check_fit(normal,(SDL_Point){1800,1240},area,1350,930);
    check_fit((SDL_Rect){0,0,1350,930},(SDL_Point){2025,1395},area,1350,930);

    // A portrait display to the left of the primary, with a dock at the left.
    area = launcher_client_area((SDL_Rect){-1020,-300,1020,1920},0,0,0,0);
    check_fit((SDL_Rect){-450,1450,900,620},(SDL_Point){1800,1240},area,990,682);
    check_fit((SDL_Rect){-1200,-400,900,620},(SDL_Point){900,620},area,900,620);

    // Keep an unconstrained window centered at the same point.
    SDL_Rect large = launcher_client_area((SDL_Rect){0,0,3840,2160},0,0,0,0);
    SDL_Rect next = launcher_fit_window(normal,(SDL_Point){1800,1240},large);
    assert(next.x == 60 && next.y == large.y && next.w == 1800 && next.h == 1240);
    next = launcher_fit_window((SDL_Rect){800,600,900,620},(SDL_Point){1350,930},large);
    assert(next.x == 575 && next.y == 445);
    puts("PASS launcher fit across display sizes, origins, borders and taskbars");
    return 0;
}
