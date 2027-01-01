/* Written by tools/game-windows/export.py: where every piece lies on game-pieces.png. */
enum {
    GAME_PIECES_WIDTH = 2048,
    GAME_PIECES_HEIGHT = 2152,
};
enum {
    PIECE_TRAY,
    PIECE_SHIELD,
    PIECE_DOLL,
    PIECE_CUIRASS,
    PIECE_BOOTS,
    PIECE_SWORD,
    PIECE_HELM,
    PIECE_NECK,
    PIECE_RING,
    PIECE_FIST,
    PIECE_STEEL,
    PIECE_CARD,
    PIECE_WELL,
    PIECE_COUNTER,
    PIECE_NAME,
    PIECE_FACE,
    PIECE_LENS,
    PIECE_STRIP,
    PIECE_STRIP_ON,
    PIECE_STRIP_CUT,
    PIECE_SEAM,
    PIECE_BUTTON,
    PIECE_BUTTON_ON,
    PIECE_UP,
    PIECE_DOWN,
    PIECE_GROOVE,
    PIECE_THUMB,
    PIECE_SLOT,
    PIECE_SORT,
    PIECE_DROP,
    PIECE_USE,
    PIECE_GAMBLE,
    PIECE_ART,
    PIECE_RED,
    PIECE_BLUE,
    PIECE_PLATE,
    PIECE_PLATE_ON,
    PIECE_SMALL_FACE,
    PIECE_PIN,
    PIECE_SMALL_BOARD,
    PIECE_SMALL_ON,
    PIECE_MARK_NO,
    PIECE_MARK_LOW,
    PIECE_MARK_GOLD,
    PIECE_HALO,
    PIECE_CHEST,
    PIECE_COUNT
};
typedef struct GamePiece {
    short x, y, w, h, edge; /* the edge of shade lies around it */
    short ends[4]; /* left, top, right, bottom: these keep their shape */
} GamePiece;
static const GamePiece game_pieces[PIECE_COUNT] = {
    [PIECE_TRAY] = { 16, 16, 753, 896, 15, { 18, 18, 18, 18 } },
    [PIECE_SHIELD] = { 413, 929, 240, 360, 0, { 0, 0, 0, 0 } },
    [PIECE_DOLL] = { 800, 16, 778, 793, 15, { 0, 0, 0, 0 } },
    [PIECE_CUIRASS] = { 1363, 1356, 315, 315, 0, { 0, 0, 0, 0 } },
    [PIECE_BOOTS] = { 1679, 1356, 295, 305, 0, { 0, 0, 0, 0 } },
    [PIECE_SWORD] = { 152, 929, 260, 385, 0, { 0, 0, 0, 0 } },
    [PIECE_HELM] = { 1679, 1662, 215, 230, 0, { 0, 0, 0, 0 } },
    [PIECE_NECK] = { 772, 1716, 240, 145, 0, { 0, 0, 0, 0 } },
    [PIECE_RING] = { 289, 1986, 90, 90, 0, { 0, 0, 0, 0 } },
    [PIECE_FIST] = { 1, 1327, 150, 215, 0, { 0, 0, 0, 0 } },
    [PIECE_STEEL] = { 800, 840, 546, 625, 15, { 28, 28, 28, 28 } },
    [PIECE_CARD] = { 1378, 840, 550, 500, 15, { 20, 20, 20, 20 } },
    [PIECE_WELL] = { 231, 1731, 525, 133, 15, { 18, 18, 18, 18 } },
    [PIECE_COUNTER] = { 16, 944, 120, 366, 15, { 15, 15, 15, 15 } },
    [PIECE_NAME] = { 621, 1506, 541, 184, 25, { 125, 88, 125, 88 } },
    [PIECE_FACE] = { 1373, 1687, 124, 124, 15, { 15, 15, 15, 15 } },
    [PIECE_LENS] = { 16, 1686, 184, 184, 15, { 0, 0, 0, 0 } },
    [PIECE_STRIP] = { 485, 2074, 715, 55, 15, { 11, 11, 11, 11 } },
    [PIECE_STRIP_ON] = { 289, 2077, 175, 45, 0, { 10, 8, 10, 8 } },
    [PIECE_STRIP_CUT] = { 1884, 2064, 3, 43, 5, { 0, 5, 0, 5 } },
    [PIECE_SEAM] = { 1221, 2140, 650, 3, 5, { 10, 0, 10, 0 } },
    [PIECE_BUTTON] = { 843, 1973, 575, 70, 15, { 15, 15, 15, 15 } },
    [PIECE_BUTTON_ON] = { 1449, 1973, 575, 70, 15, { 15, 15, 15, 15 } },
    [PIECE_UP] = { 124, 2001, 59, 66, 15, { 0, 0, 0, 0 } },
    [PIECE_DOWN] = { 214, 2001, 59, 66, 15, { 0, 0, 0, 0 } },
    [PIECE_GROOVE] = { 1959, 16, 15, 500, 15, { 6, 10, 6, 10 } },
    [PIECE_THUMB] = { 1616, 1687, 25, 75, 15, { 0, 0, 0, 0 } },
    [PIECE_SLOT] = { 16, 2001, 76, 68, 15, { 13, 13, 13, 13 } },
    [PIECE_SORT] = { 16, 1901, 165, 69, 15, { 0, 0, 0, 0 } },
    [PIECE_DROP] = { 1028, 1838, 165, 100, 15, { 0, 0, 0, 0 } },
    [PIECE_USE] = { 1224, 1842, 165, 100, 15, { 0, 0, 0, 0 } },
    [PIECE_GAMBLE] = { 1420, 1842, 165, 100, 15, { 0, 0, 0, 0 } },
    [PIECE_ART] = { 1204, 1496, 120, 141, 15, { 9, 9, 9, 9 } },
    [PIECE_RED] = { 1763, 2059, 56, 56, 0, { 0, 0, 0, 0 } },
    [PIECE_BLUE] = { 1821, 2059, 56, 56, 0, { 0, 0, 0, 0 } },
    [PIECE_PLATE] = { 231, 1895, 275, 75, 15, { 13, 13, 13, 13 } },
    [PIECE_PLATE_ON] = { 537, 1895, 275, 75, 15, { 13, 13, 13, 13 } },
    [PIECE_SMALL_FACE] = { 395, 2001, 59, 59, 15, { 8, 8, 8, 8 } },
    [PIECE_PIN] = { 1898, 2064, 10, 30, 5, { 0, 5, 0, 5 } },
    [PIECE_SMALL_BOARD] = { 167, 1330, 413, 325, 15, { 33, 33, 33, 33 } },
    [PIECE_SMALL_ON] = { 1449, 2064, 308, 50, 5, { 18, 6, 18, 6 } },
    [PIECE_MARK_NO] = { 1231, 2074, 45, 45, 15, { 0, 0, 0, 0 } },
    [PIECE_MARK_LOW] = { 1307, 2074, 45, 45, 15, { 0, 0, 0, 0 } },
    [PIECE_MARK_GOLD] = { 1383, 2074, 45, 45, 15, { 0, 0, 0, 0 } },
    [PIECE_HALO] = { 1895, 1662, 120, 120, 0, { 56, 56, 56, 56 } },
    [PIECE_CHEST] = { 1189, 1654, 168, 168, 0, { 0, 0, 0, 0 } },
};
