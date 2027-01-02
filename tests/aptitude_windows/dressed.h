/* The hero of a probe that draws windows leans as far as check.py says, and everything is drawn in the wood and
 * metal of that side. Included after the probe of the windows, whose screens, things and texts are used. One line
 * more is written:
 *   L x y w h             a case with the corners of the side
 */
#include "../aptitude_look/fakes.h"

/* Only the hero counts, whoever stands on the other side of a trade. */
static int probe_points(int64_t object, int stat)
{
    const int value = atoi(getenv("PROBE_APTITUDE"));
    assert(object == player_get_local_pc_obj());
    if (stat == STAT_MAGICK_POINTS) return value > 0 ? (value * 10 + 49) / 50 : 0;
    assert(stat == STAT_TECH_POINTS);
    return value < 0 ? (-value * 10 + 54) / 55 : 0;
}

static void probe_corners(SDL_FRect box) { probe_line('L', box); putchar('\n'); }

/* render_overlay() does this before it draws, and aptitude_undress() after it. The screens are drawn one after the
 * other here, and what is worn stays on. */
static void probe_dress(void)
{
    if (!game_sheet) return;
    if (!game_fittings_sheet) work_windows_load();
    if (!slip_sheet) slip_load();
    /* Laying a copy is not drawing a window. */
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    aptitude_dress();
    fclose(stdout);
    stdout = lines;
}
