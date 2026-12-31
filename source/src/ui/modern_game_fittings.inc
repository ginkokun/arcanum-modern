/* Written by tools/game-fittings/export.py: where every piece lies on game-fittings.png. */
enum {
    GAME_FITTINGS_WIDTH = 2048,
    GAME_FITTINGS_HEIGHT = 816,
};
enum {
    FITTING_PAPER,
    FITTING_FIELD,
    FITTING_PLATE,
    FITTING_TITLE,
    FITTING_SIGN,
    FITTING_SKILL,
    FITTING_SLATE,
    FITTING_KEY,
    FITTING_BAR,
    FITTING_SCREW,
    FITTING_PLUS,
    FITTING_PREVIOUS,
    FITTING_NEXT,
    FITTING_GEARS,
    FITTING_COUNT
};
static const GamePiece game_fittings[FITTING_COUNT] = {
    [FITTING_PAPER] = { 597, 16, 1305, 365, 15, { 50, 50, 50, 50 } },
    [FITTING_FIELD] = { 16, 641, 1375, 156, 15, { 11, 11, 11, 11 } },
    [FITTING_PLATE] = { 597, 412, 970, 198, 15, { 18, 18, 18, 18 } },
    [FITTING_TITLE] = { 1422, 641, 450, 83, 15, { 25, 15, 25, 15 } },
    [FITTING_SIGN] = { 1933, 195, 70, 70, 15, { 13, 13, 13, 13 } },
    [FITTING_SKILL] = { 1598, 412, 115, 115, 15, { 33, 33, 33, 33 } },
    [FITTING_SLATE] = { 16, 16, 550, 375, 15, { 18, 18, 18, 18 } },
    [FITTING_KEY] = { 1744, 412, 120, 105, 15, { 18, 18, 18, 18 } },
    [FITTING_BAR] = { 1933, 16, 3, 148, 15, { 0, 0, 0, 0 } },
    [FITTING_SCREW] = { 1989, 532, 10, 10, 15, { 0, 0, 0, 0 } },
    [FITTING_PLUS] = { 1989, 478, 23, 23, 15, { 0, 0, 0, 0 } },
    [FITTING_PREVIOUS] = { 1933, 392, 55, 55, 15, { 0, 0, 0, 0 } },
    [FITTING_NEXT] = { 1903, 478, 55, 55, 15, { 0, 0, 0, 0 } },
    [FITTING_GEARS] = { 1933, 296, 80, 65, 15, { 0, 0, 0, 0 } },
};
