/* Written by tools/game-book/export.py: where every piece lies on game-book.png. */
enum {
    GAME_BOOK_WIDTH = 128,
    GAME_BOOK_HEIGHT = 752,
};
enum {
    BOOK_RIBBON,
    BOOK_STAR,
    BOOK_STAR_FULL,
    BOOK_PIN,
    BOOK_PIN_FULL,
    BOOK_COUNT
};
static const GamePiece game_book[BOOK_COUNT] = {
    [BOOK_RIBBON] = { 13, 13, 34, 726, 12, { 0, 0, 0, 0 } },
    [BOOK_STAR] = { 60, 1, 66, 66, 0, { 0, 0, 0, 0 } },
    [BOOK_STAR_FULL] = { 60, 68, 66, 66, 0, { 0, 0, 0, 0 } },
    [BOOK_PIN] = { 60, 135, 66, 66, 0, { 0, 0, 0, 0 } },
    [BOOK_PIN_FULL] = { 60, 202, 66, 66, 0, { 0, 0, 0, 0 } },
};
