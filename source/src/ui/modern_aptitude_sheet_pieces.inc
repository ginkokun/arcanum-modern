/* Written by tools/aptitude-look/export_sheet.py: where the finish of the character sheet lies for both sides. */
enum {
    LOOK_CORNER = HERO_COUNT, /* four: the corners of the case */
    LOOK_NUT = LOOK_CORNER + 4,
    LOOK_CREST, /* two: the middle of the upper and of the lower edge */
    LOOK_STEM = LOOK_CREST + 2, /* three: pipes or roots between the columns */
    LOOK_COUPLING = LOOK_STEM + 3, /* two: on the upper and on the lower rim of the black field */
    LOOK_ENGINE = LOOK_COUPLING + 2, /* the governor or the large ball, from its middle */
    LOOK_GOVERNOR,
    LOOK_SPHERE,
    LOOK_PEARL,
    LOOK_SPARK,
    LOOK_DARK,
    LOOK_LAMP_FRAME, /* light of the lower number, or of the upper, on the frame of a skill */
    LOOK_ENGINE_FRAME, /* and that of the large ball */
};
typedef enum SheetLayer {
    LOOK_LAID,
    LOOK_ABOVE, /* over what moves */
    LOOK_LIT, /* adds light */
    LOOK_FILM,
} SheetLayer;
typedef struct SheetLook {
    short owner, layer, step, x, y, w, h;
    float left, top; /* from the place of its owner, in pixels of the picture */
} SheetLook;
typedef struct SheetSide {
    const char *hero, *board, *look; /* the first two are as large as game-hero.png and game-board.png */
    int height;
    const SheetLook* rows;
    int count;
} SheetSide;
static const SheetLook technology_sheet[] = {
    { LOOK_CORNER + 0, LOOK_LAID, 2, 725, 518, 102, 102, 0, 0 },
    { LOOK_CORNER + 1, LOOK_LAID, 2, 828, 518, 102, 102, -102, 0 },
    { LOOK_CORNER + 2, LOOK_LAID, 2, 931, 518, 102, 102, 0, -102 },
    { LOOK_CORNER + 3, LOOK_LAID, 2, 1034, 518, 102, 102, -102, -102 },
    { LOOK_NUT, LOOK_LAID, 5, 2023, 1, 16, 16, -8, -8 },
    { HERO_SCALE, LOOK_LAID, 1, 1687, 518, 91, 57, 17, 689 },
    { HERO_SCALE, LOOK_LIT, 1, 30, 518, 263, 275, -109, 525 },
    { LOOK_LAMP_FRAME, LOOK_LIT, 1, 648, 518, 76, 145, -103, 594 },
    { HERO_PANEL, LOOK_LAID, 3, 1137, 518, 549, 101, 0, 4 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 243, 14, 13, 0, 148 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 257, 14, 13, 535, 148 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 271, 14, 13, 0, 204 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 285, 14, 13, 535, 204 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 299, 14, 13, 0, 260 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 18, 14, 14, 535, 260 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 33, 14, 14, 0, 316 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 48, 14, 14, 535, 316 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 63, 14, 14, 0, 372 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 78, 14, 14, 535, 372 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 93, 14, 14, 0, 428 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 108, 14, 14, 535, 428 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 123, 14, 14, 0, 484 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 138, 14, 14, 535, 484 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 153, 14, 14, 0, 540 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 168, 14, 14, 535, 540 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 183, 14, 14, 0, 596 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 198, 14, 14, 535, 596 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 213, 14, 14, 0, 652 },
    { HERO_PANEL, LOOK_LAID, 3, 2023, 228, 14, 14, 535, 652 },
    { HERO_PANEL, LOOK_LAID, 3, 1137, 620, 549, 49, 0, 708 },
    { LOOK_STEM + 0, LOOK_LAID, 3, 1994, 1, 28, 352, -14, -4 },
    { LOOK_STEM + 1, LOOK_LAID, 3, 1994, 354, 28, 352, -14, -4 },
    { LOOK_STEM + 2, LOOK_LAID, 3, 1, 518, 28, 352, -14, -4 },
    { HERO_NAMES, LOOK_LAID, 4, 1779, 518, 25, 29, 272, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 1805, 518, 25, 29, 522, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 1831, 518, 25, 29, 711, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 1857, 518, 25, 29, 272, 191 },
    { HERO_NAMES, LOOK_LAID, 4, 1883, 518, 25, 29, 522, 191 },
    { HERO_NAMES, LOOK_LAID, 4, 1909, 518, 25, 29, 711, 191 },
    { HERO_TABLE, LOOK_LAID, 4, 1935, 518, 25, 29, 139, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1961, 518, 25, 29, 529, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1779, 548, 25, 29, 918, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1805, 548, 25, 29, 139, 250 },
    { HERO_TABLE, LOOK_LAID, 4, 1831, 548, 25, 29, 529, 250 },
    { HERO_TABLE, LOOK_LAID, 4, 1857, 548, 25, 29, 918, 250 },
    { LOOK_COUPLING + 0, LOOK_LAID, 4, 1883, 548, 26, 29, -13, -10 },
    { LOOK_COUPLING + 1, LOOK_LAID, 4, 1910, 548, 26, 29, -13, -19 },
    { LOOK_ENGINE, LOOK_LAID, 4, 294, 518, 353, 164, -176.6f, -81.9f },
    { LOOK_GOVERNOR, LOOK_FILM, 4, 1, 1, 1992, 516, 0, 0 },
};
static const SheetLook magick_sheet[] = {
    { LOOK_CORNER + 0, LOOK_LAID, 2, 1396, 1770, 102, 102, 0, 0 },
    { LOOK_CORNER + 0, LOOK_ABOVE, 2, 831, 1801, 41, 32, 4, 13 },
    { LOOK_CORNER + 0, LOOK_LIT, 2, 717, 1672, 129, 128, 0, 0 },
    { LOOK_CORNER + 1, LOOK_LAID, 2, 1499, 1770, 102, 102, -102, 0 },
    { LOOK_CORNER + 1, LOOK_ABOVE, 2, 873, 1801, 41, 32, -44, 13 },
    { LOOK_CORNER + 1, LOOK_LIT, 2, 1894, 1766, 127, 124, -127, 0 },
    { LOOK_CORNER + 2, LOOK_LAID, 2, 1602, 1770, 102, 102, 0, -102 },
    { LOOK_CORNER + 2, LOOK_ABOVE, 2, 1036, 1806, 41, 32, 4, -35 },
    { LOOK_CORNER + 2, LOOK_LIT, 2, 1894, 1634, 122, 131, 0, -131 },
    { LOOK_CORNER + 3, LOOK_LAID, 2, 1705, 1770, 102, 102, -102, -102 },
    { LOOK_CORNER + 3, LOOK_ABOVE, 2, 443, 1808, 41, 32, -44, -35 },
    { LOOK_CORNER + 3, LOOK_LIT, 2, 958, 1640, 126, 130, -126, -130 },
    { LOOK_CREST + 0, LOOK_LAID, 5, 485, 1838, 284, 26, -142, -12 },
    { LOOK_CREST + 0, LOOK_LIT, 5, 2022, 1497, 24, 12, -12, -6 },
    { LOOK_CREST + 1, LOOK_LAID, 5, 186, 1854, 284, 26, -142, -14 },
    { LOOK_CREST + 1, LOOK_LIT, 5, 2022, 1510, 24, 12, -12, -6 },
    { HERO_SCALE, LOOK_LAID, 1, 186, 1796, 91, 57, 17, -5 },
    { HERO_SCALE, LOOK_LIT, 1, 1715, 1, 257, 298, -103, -140 },
    { LOOK_LAMP_FRAME, LOOK_LIT, 1, 770, 1838, 49, 24, -76, 134 },
    { HERO_PANEL, LOOK_LAID, 3, 1, 1, 532, 707, 9, 9 },
    { HERO_PANEL, LOOK_LIT, 3, 534, 1, 532, 707, 9, 9 },
    { LOOK_STEM + 0, LOOK_LAID, 3, 1634, 1, 26, 359, -13, -8 },
    { LOOK_STEM + 1, LOOK_LAID, 3, 1661, 1, 26, 359, -13, -8 },
    { LOOK_STEM + 2, LOOK_LAID, 3, 1688, 1, 26, 359, -13, -8 },
    { HERO_NAMES, LOOK_LAID, 4, 1973, 1, 68, 195, -5, 3 },
    { HERO_NAMES, LOOK_LAID, 4, 1973, 197, 68, 195, 799, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 1085, 1640, 68, 128, -5, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 847, 1672, 69, 128, 1019, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 1808, 1770, 54, 68, 2, 189 },
    { HERO_TABLE, LOOK_LAID, 4, 1, 1796, 54, 68, 1026, 189 },
    { HERO_WORKS0 + 0, LOOK_LAID, 3, 419, 1322, 538, 174, -15, -15 },
    { HERO_WORKS0 + 0, LOOK_ABOVE, 3, 1036, 1771, 45, 34, 261, 17 },
    { HERO_WORKS0 + 0, LOOK_ABOVE, 3, 865, 1834, 33, 25, 346, 22 },
    { HERO_WORKS0 + 0, LOOK_LIT, 3, 1176, 1634, 356, 135, 144, 4 },
    { HERO_WORKS0 + 1, LOOK_LAID, 3, 958, 1322, 538, 174, -15, -15 },
    { HERO_WORKS0 + 1, LOOK_ABOVE, 3, 278, 1796, 45, 34, 247, 17 },
    { HERO_WORKS0 + 1, LOOK_ABOVE, 3, 831, 1834, 33, 26, 330, 19 },
    { HERO_WORKS0 + 1, LOOK_LIT, 3, 1533, 1634, 360, 135, 126, 4 },
    { HERO_WORKS0 + 2, LOOK_LAID, 3, 1497, 1322, 538, 174, -15, -15 },
    { HERO_WORKS0 + 2, LOOK_ABOVE, 3, 717, 1801, 113, 36, 275, 17 },
    { HERO_WORKS0 + 2, LOOK_LIT, 3, 1, 1660, 355, 135, 145, 4 },
    { HERO_WORKS0 + 3, LOOK_LAID, 3, 419, 1497, 538, 174, -15, -15 },
    { HERO_WORKS0 + 3, LOOK_ABOVE, 3, 324, 1808, 118, 34, 254, 17 },
    { HERO_WORKS0 + 3, LOOK_LIT, 3, 357, 1672, 359, 135, 127, 4 },
    { LOOK_ENGINE, LOOK_LAID, 4, 1085, 1770, 310, 126, -155, -63 },
    { LOOK_ENGINE, LOOK_ABOVE, 4, 917, 1771, 118, 88, -59, -28 },
    { LOOK_ENGINE, LOOK_LIT, 4, 1, 1322, 417, 337, -223, -217 },
    { LOOK_ENGINE_FRAME, LOOK_LIT, 4, 958, 1497, 217, 142, -204, -234 },
    { LOOK_SPHERE, LOOK_FILM, 4, 1, 709, 1632, 612, 0, 0 },
    { LOOK_PEARL, LOOK_FILM, 2, 1176, 1497, 816, 136, 0, 0 },
    { LOOK_SPARK, LOOK_FILM, 1, 56, 1796, 64, 64, 0, 0 },
    { LOOK_DARK, LOOK_FILM, 1, 121, 1796, 64, 64, 0, 0 },
};
static const SheetSide sheet_sides[] = {
    { "modern-ui/aptitude-technology-hero.png", "modern-ui/aptitude-technology-board.png", "modern-ui/aptitude-technology-sheet.png", 872, technology_sheet, SDL_arraysize(technology_sheet) },
    { "modern-ui/aptitude-magick-hero.png", "modern-ui/aptitude-magick-board.png", "modern-ui/aptitude-magick-sheet.png", 1900, magick_sheet, SDL_arraysize(magick_sheet) },
};
