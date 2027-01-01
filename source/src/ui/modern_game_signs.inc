/* Written by tools/game-signs/export.py: where every piece lies on game-signs.png. */
enum {
    GAME_SIGNS_WIDTH = 508,
    GAME_SIGNS_HEIGHT = 508,
};
enum {
    SIGN_CHEST,
    SIGN_JUNK,
    SIGN_SAFE,
    SIGN_BIN,
    SIGN_BODY,
    SIGN_PLANT,
    SIGN_ALTAR_GOOD,
    SIGN_ALTAR_NEUTRAL,
    SIGN_ALTAR_EVIL,
    SIGN_COUNT
};
static const GamePiece game_signs[SIGN_COUNT] = {
    [SIGN_CHEST] = { 1, 1, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_JUNK] = { 170, 1, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_SAFE] = { 339, 1, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_BIN] = { 1, 170, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_BODY] = { 170, 170, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_PLANT] = { 339, 170, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_ALTAR_GOOD] = { 1, 339, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_ALTAR_NEUTRAL] = { 170, 339, 168, 168, 0, { 0, 0, 0, 0 } },
    [SIGN_ALTAR_EVIL] = { 339, 339, 168, 168, 0, { 0, 0, 0, 0 } },
};
