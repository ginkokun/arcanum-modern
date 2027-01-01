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
    LOOK_PIECE, /* a piece of game-pieces.png in the metal of the side */
    LOOK_FITTING, /* the same of game-fittings.png */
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
    { PIECE_BUTTON, LOOK_PIECE, 0, 619, 1213, 605, 100, -15, -15 },
    { PIECE_BUTTON_ON, LOOK_PIECE, 0, 1225, 1254, 605, 100, -15, -15 },
    { PIECE_WELL, LOOK_PIECE, 0, 619, 1049, 555, 163, -15, -15 },
    { PIECE_CARD, LOOK_PIECE, 0, 1, 1, 580, 530, -15, -15 },
    { PIECE_SEAM, LOOK_PIECE, 0, 815, 1355, 660, 13, -5, -5 },
    { PIECE_UP, LOOK_PIECE, 0, 1932, 1060, 89, 97, -15, -15 },
    { PIECE_DOWN, LOOK_PIECE, 0, 1831, 1150, 89, 97, -15, -15 },
    { FITTING_SIGN, LOOK_FITTING, 0, 1831, 1049, 100, 100, -15, -15 },
    { FITTING_PREVIOUS, LOOK_FITTING, 0, 1921, 1158, 85, 85, -15, -15 },
    { FITTING_NEXT, LOOK_FITTING, 0, 265, 1214, 85, 85, -15, -15 },
    { LOOK_CORNER + 0, LOOK_LAID, 2, 1252, 1049, 102, 102, 0, 0 },
    { LOOK_CORNER + 1, LOOK_LAID, 2, 1355, 1049, 102, 102, -102, 0 },
    { LOOK_CORNER + 2, LOOK_LAID, 2, 1458, 1049, 102, 102, 0, -102 },
    { LOOK_CORNER + 3, LOOK_LAID, 2, 1561, 1049, 102, 102, -102, -102 },
    { LOOK_NUT, LOOK_LAID, 5, 2026, 1270, 16, 16, -8, -8 },
    { HERO_SCALE, LOOK_LAID, 1, 351, 1214, 91, 57, 17, 689 },
    { HERO_SCALE, LOOK_LIT, 1, 1, 1049, 263, 275, -109, 525 },
    { LOOK_LAMP_FRAME, LOOK_LIT, 1, 1175, 1049, 76, 145, -103, 594 },
    { HERO_PANEL, LOOK_LAID, 3, 1252, 1152, 549, 101, 0, 4 },
    { HERO_PANEL, LOOK_LAID, 3, 1966, 1289, 14, 13, 0, 148 },
    { HERO_PANEL, LOOK_LAID, 3, 1981, 1289, 14, 13, 535, 148 },
    { HERO_PANEL, LOOK_LAID, 3, 1831, 1293, 14, 13, 0, 204 },
    { HERO_PANEL, LOOK_LAID, 3, 1846, 1293, 14, 13, 535, 204 },
    { HERO_PANEL, LOOK_LAID, 3, 1861, 1293, 14, 13, 0, 260 },
    { HERO_PANEL, LOOK_LAID, 3, 1910, 1274, 14, 14, 535, 260 },
    { HERO_PANEL, LOOK_LAID, 3, 1925, 1274, 14, 14, 0, 316 },
    { HERO_PANEL, LOOK_LAID, 3, 1940, 1274, 14, 14, 535, 316 },
    { HERO_PANEL, LOOK_LAID, 3, 1955, 1274, 14, 14, 0, 372 },
    { HERO_PANEL, LOOK_LAID, 3, 1970, 1274, 14, 14, 535, 372 },
    { HERO_PANEL, LOOK_LAID, 3, 1831, 1278, 14, 14, 0, 428 },
    { HERO_PANEL, LOOK_LAID, 3, 1846, 1278, 14, 14, 535, 428 },
    { HERO_PANEL, LOOK_LAID, 3, 1861, 1278, 14, 14, 0, 484 },
    { HERO_PANEL, LOOK_LAID, 3, 1876, 1278, 14, 14, 535, 484 },
    { HERO_PANEL, LOOK_LAID, 3, 1891, 1278, 14, 14, 0, 540 },
    { HERO_PANEL, LOOK_LAID, 3, 2026, 1287, 14, 14, 535, 540 },
    { HERO_PANEL, LOOK_LAID, 3, 1906, 1289, 14, 14, 0, 596 },
    { HERO_PANEL, LOOK_LAID, 3, 1921, 1289, 14, 14, 535, 596 },
    { HERO_PANEL, LOOK_LAID, 3, 1936, 1289, 14, 14, 0, 652 },
    { HERO_PANEL, LOOK_LAID, 3, 1951, 1289, 14, 14, 535, 652 },
    { HERO_PANEL, LOOK_LAID, 3, 265, 1314, 549, 49, 0, 708 },
    { LOOK_STEM + 0, LOOK_LAID, 3, 1994, 1, 28, 352, -14, -4 },
    { LOOK_STEM + 1, LOOK_LAID, 3, 1994, 354, 28, 352, -14, -4 },
    { LOOK_STEM + 2, LOOK_LAID, 3, 1994, 707, 28, 352, -14, -4 },
    { HERO_NAMES, LOOK_LAID, 4, 2022, 1060, 25, 29, 272, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 2022, 1090, 25, 29, 522, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 2022, 1120, 25, 29, 711, -13 },
    { HERO_NAMES, LOOK_LAID, 4, 2022, 1150, 25, 29, 272, 191 },
    { HERO_NAMES, LOOK_LAID, 4, 2007, 1180, 25, 29, 522, 191 },
    { HERO_NAMES, LOOK_LAID, 4, 2007, 1210, 25, 29, 711, 191 },
    { HERO_TABLE, LOOK_LAID, 4, 2007, 1240, 25, 29, 139, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1921, 1244, 25, 29, 529, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1947, 1244, 25, 29, 918, -13 },
    { HERO_TABLE, LOOK_LAID, 4, 1973, 1244, 25, 29, 139, 250 },
    { HERO_TABLE, LOOK_LAID, 4, 1831, 1248, 25, 29, 529, 250 },
    { HERO_TABLE, LOOK_LAID, 4, 1857, 1248, 25, 29, 918, 250 },
    { LOOK_COUPLING + 0, LOOK_LAID, 4, 1883, 1248, 26, 29, -13, -10 },
    { LOOK_COUPLING + 1, LOOK_LAID, 4, 1999, 1270, 26, 29, -13, -19 },
    { LOOK_ENGINE, LOOK_LAID, 4, 265, 1049, 353, 164, -176.6f, -81.9f },
    { LOOK_GOVERNOR, LOOK_FILM, 4, 1, 532, 1992, 516, 0, 0 },
};
static const SheetLook magick_sheet[] = {
    { PIECE_BUTTON, LOOK_PIECE, 0, 1103, 2120, 605, 100, -15, -15 },
    { PIECE_BUTTON_ON, LOOK_PIECE, 0, 1, 2217, 605, 100, -15, -15 },
    { PIECE_WELL, LOOK_PIECE, 0, 582, 1847, 555, 163, -15, -15 },
    { PIECE_CARD, LOOK_PIECE, 0, 1, 1322, 580, 530, -15, -15 },
    { PIECE_SEAM, LOOK_PIECE, 0, 1092, 2281, 660, 13, -5, -5 },
    { PIECE_UP, LOOK_PIECE, 0, 1958, 2115, 89, 97, -15, -15 },
    { PIECE_DOWN, LOOK_PIECE, 0, 872, 2136, 89, 97, -15, -15 },
    { FITTING_SIGN, LOOK_FITTING, 0, 1709, 2120, 100, 100, -15, -15 },
    { FITTING_PREVIOUS, LOOK_FITTING, 0, 726, 2138, 85, 85, -15, -15 },
    { FITTING_NEXT, LOOK_FITTING, 0, 1958, 2213, 85, 85, -15, -15 },
    { LOOK_CORNER + 0, LOOK_LAID, 2, 1000, 2011, 102, 102, 0, 0 },
    { LOOK_CORNER + 0, LOOK_ABOVE, 2, 1371, 2221, 41, 32, 4, 13 },
    { LOOK_CORNER + 0, LOOK_LIT, 2, 361, 1985, 129, 128, 0, 0 },
    { LOOK_CORNER + 1, LOOK_LAID, 2, 361, 2114, 102, 102, -102, 0 },
    { LOOK_CORNER + 1, LOOK_ABOVE, 2, 1413, 2221, 41, 32, -44, 13 },
    { LOOK_CORNER + 1, LOOK_LIT, 2, 872, 2011, 127, 124, -127, 0 },
    { LOOK_CORNER + 2, LOOK_LAID, 2, 1000, 2114, 102, 102, 0, -102 },
    { LOOK_CORNER + 2, LOOK_ABOVE, 2, 1455, 2221, 41, 32, 4, -35 },
    { LOOK_CORNER + 2, LOOK_LIT, 2, 361, 1853, 122, 131, 0, -131 },
    { LOOK_CORNER + 3, LOOK_LAID, 2, 1855, 2115, 102, 102, -102, -102 },
    { LOOK_CORNER + 3, LOOK_ABOVE, 2, 1497, 2221, 41, 32, -44, -35 },
    { LOOK_CORNER + 3, LOOK_LIT, 2, 1855, 1984, 126, 130, -126, -130 },
    { LOOK_CREST + 0, LOOK_LAID, 5, 1371, 2254, 284, 26, -142, -12 },
    { LOOK_CREST + 0, LOOK_LIT, 5, 1774, 2221, 24, 12, -12, -6 },
    { LOOK_CREST + 1, LOOK_LAID, 5, 607, 2276, 284, 26, -142, -14 },
    { LOOK_CREST + 1, LOOK_LIT, 5, 892, 2234, 24, 12, -12, -6 },
    { HERO_SCALE, LOOK_LAID, 1, 1810, 2218, 91, 57, 17, -5 },
    { HERO_SCALE, LOOK_LIT, 1, 1715, 1, 257, 298, -103, -140 },
    { LOOK_LAMP_FRAME, LOOK_LIT, 1, 1724, 2221, 49, 24, -76, 134 },
    { HERO_PANEL, LOOK_LAID, 3, 1, 1, 532, 707, 9, 9 },
    { HERO_PANEL, LOOK_LIT, 3, 534, 1, 532, 707, 9, 9 },
    { LOOK_STEM + 0, LOOK_LAID, 3, 1634, 1, 26, 359, -13, -8 },
    { LOOK_STEM + 1, LOOK_LAID, 3, 1661, 1, 26, 359, -13, -8 },
    { LOOK_STEM + 2, LOOK_LAID, 3, 1688, 1, 26, 359, -13, -8 },
    { HERO_NAMES, LOOK_LAID, 4, 1973, 1, 68, 195, -5, 3 },
    { HERO_NAMES, LOOK_LAID, 4, 1973, 197, 68, 195, 799, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 491, 1853, 68, 128, -5, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 491, 1982, 69, 128, 1019, 3 },
    { HERO_TABLE, LOOK_LAID, 4, 812, 2138, 54, 68, 2, 189 },
    { HERO_TABLE, LOOK_LAID, 4, 812, 2207, 54, 68, 1026, 189 },
    { HERO_WORKS0 + 0, LOOK_LAID, 3, 1000, 1322, 538, 174, -15, -15 },
    { HERO_WORKS0 + 0, LOOK_ABOVE, 3, 1902, 2218, 45, 34, 261, 17 },
    { HERO_WORKS0 + 0, LOOK_ABOVE, 3, 1690, 2221, 33, 25, 346, 22 },
    { HERO_WORKS0 + 0, LOOK_LIT, 3, 1, 1853, 356, 135, 144, 4 },
    { HERO_WORKS0 + 1, LOOK_LAID, 3, 1000, 1497, 538, 174, -15, -15 },
    { HERO_WORKS0 + 1, LOOK_ABOVE, 3, 1206, 2221, 45, 34, 247, 17 },
    { HERO_WORKS0 + 1, LOOK_ABOVE, 3, 1656, 2221, 33, 26, 330, 19 },
    { HERO_WORKS0 + 1, LOOK_LIT, 3, 1138, 1984, 360, 135, 126, 4 },
    { HERO_WORKS0 + 2, LOOK_LAID, 3, 582, 1672, 538, 174, -15, -15 },
    { HERO_WORKS0 + 2, LOOK_ABOVE, 3, 1092, 2221, 113, 36, 275, 17 },
    { HERO_WORKS0 + 2, LOOK_LIT, 3, 1499, 1984, 355, 135, 145, 4 },
    { HERO_WORKS0 + 3, LOOK_LAID, 3, 1121, 1672, 538, 174, -15, -15 },
    { HERO_WORKS0 + 3, LOOK_ABOVE, 3, 1252, 2221, 118, 34, 254, 17 },
    { HERO_WORKS0 + 3, LOOK_LIT, 3, 1, 1989, 359, 135, 127, 4 },
    { LOOK_ENGINE, LOOK_LAID, 4, 561, 2011, 310, 126, -155, -63 },
    { LOOK_ENGINE, LOOK_ABOVE, 4, 607, 2138, 118, 88, -59, -28 },
    { LOOK_ENGINE, LOOK_LIT, 4, 582, 1322, 417, 337, -223, -217 },
    { LOOK_ENGINE_FRAME, LOOK_LIT, 4, 1715, 300, 217, 142, -204, -234 },
    { LOOK_SPHERE, LOOK_FILM, 4, 1, 709, 1632, 612, 0, 0 },
    { LOOK_PEARL, LOOK_FILM, 2, 1138, 1847, 816, 136, 0, 0 },
    { LOOK_SPARK, LOOK_FILM, 1, 962, 2217, 64, 64, 0, 0 },
    { LOOK_DARK, LOOK_FILM, 1, 1027, 2217, 64, 64, 0, 0 },
};
static const SheetSide sheet_sides[] = {
    { "modern-ui/aptitude-technology-hero.png", "modern-ui/aptitude-technology-board.png", "modern-ui/aptitude-technology-sheet.png", 1372, technology_sheet, SDL_arraysize(technology_sheet) },
    { "modern-ui/aptitude-magick-hero.png", "modern-ui/aptitude-magick-board.png", "modern-ui/aptitude-magick-sheet.png", 2320, magick_sheet, SDL_arraysize(magick_sheet) },
};
