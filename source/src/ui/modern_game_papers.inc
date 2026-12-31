/* Written by tools/game-papers/export.py: where every piece lies on game-papers.png. */
enum {
    GAME_PAPERS_WIDTH = 2048,
    GAME_PAPERS_HEIGHT = 2056,
};
enum {
    PAPER_BOOK,
    PAPER_SHEET,
    PAPER_PLAQUE,
    PAPER_PAD,
    PAPER_HOLDER_LEFT,
    PAPER_HOLDER_RIGHT,
    PAPER_HOLDER_LOW_LEFT,
    PAPER_HOLDER_LOW_RIGHT,
    PAPER_STITCH,
    PAPER_STITCH_DOWN,
    PAPER_FOLD,
    PAPER_LOZENGES,
    PAPER_LOZENGES_DOWN,
    PAPER_ORNAMENT,
    PAPER_COUNT
};
static const GamePiece game_papers[PAPER_COUNT] = {
    [PAPER_BOOK] = { 13, 13, 1548, 954, 12, { 90, 90, 90, 90 } },
    [PAPER_SHEET] = { 13, 992, 1120, 938, 12, { 60, 60, 60, 60 } },
    [PAPER_PLAQUE] = { 1158, 992, 876, 918, 12, { 90, 90, 90, 90 } },
    [PAPER_PAD] = { 1586, 13, 448, 950, 12, { 40, 40, 40, 40 } },
    [PAPER_HOLDER_LEFT] = { 1202, 1935, 66, 66, 12, { 0, 0, 0, 0 } },
    [PAPER_HOLDER_RIGHT] = { 1293, 1935, 66, 66, 12, { 0, 0, 0, 0 } },
    [PAPER_HOLDER_LOW_LEFT] = { 1384, 1935, 66, 66, 12, { 0, 0, 0, 0 } },
    [PAPER_HOLDER_LOW_RIGHT] = { 1475, 1935, 66, 66, 12, { 0, 0, 0, 0 } },
    [PAPER_STITCH] = { 1566, 1935, 98, 4, 12, { 0, 0, 0, 0 } },
    [PAPER_STITCH_DOWN] = { 1173, 1935, 4, 98, 12, { 0, 0, 0, 0 } },
    [PAPER_FOLD] = { 1, 1943, 1100, 28, 0, { 8, 0, 8, 0 } },
    [PAPER_LOZENGES] = { 1677, 1923, 130, 14, 0, { 0, 0, 0, 0 } },
    [PAPER_LOZENGES_DOWN] = { 1146, 1923, 14, 130, 0, { 0, 0, 0, 0 } },
    [PAPER_ORNAMENT] = { 1808, 1923, 16, 10, 0, { 0, 0, 0, 0 } },
};
