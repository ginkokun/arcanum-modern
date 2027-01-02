#ifndef MODERN_GLYPHS_H
#define MODERN_GLYPHS_H

#define GLYPH_FIRST 32
#define LATIN_COUNT 352
#define CYRILLIC_FIRST 0x0400
#define CYRILLIC_COUNT 0x92
/* Private glyphs exist only in the display copy of controller prompts.
 * They occupy normal character cells for clipping, wrapping and ellipses. */
enum PadMark {
    PAD_SOUTH, PAD_EAST, PAD_WEST, PAD_NORTH, PAD_LB, PAD_RB, PAD_LT, PAD_RT,
    PAD_L3, PAD_R3, PAD_MENU, PAD_VIEW, PAD_LS, PAD_RS, PAD_CROSS,
    PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT, PAD_STEAM, PAD_DECK_X, PAD_MARK_COUNT
};

#define PAD_MARK_FIRST 0xe000
#define TEXT_GLYPHS (LATIN_COUNT + CYRILLIC_COUNT + 2)
#define JP_GLYPH (TEXT_GLYPHS + PAD_MARK_COUNT)
#define GLYPH_COUNT (JP_GLYPH + 1)

/* Japanese text shares one full-width metric cell. Its ink is cached
 * separately on demand, independently of the packed atlas. */
static inline int japanese_character(int c)
{
    return (c >= 0x3000 && c <= 0x30ff) || (c >= 0x3400 && c <= 0x9fff)
        || (c >= 0xff01 && c <= 0xff60) || (c >= 0xffe0 && c <= 0xffe6)
        || (c >= 0x2015 && c <= 0x2016) || (c >= 0x2160 && c <= 0x217f)
        || (c >= 0x2190 && c <= 0x266f) || c == 0x203b;
}

static inline float pad_mark_aspect(int mark)
{
    if (mark == PAD_LB || mark == PAD_RB || mark == PAD_STEAM) return 1.5f;
    return 1.0f;
}

/* Compact atlas order shared by font packing, measurement and drawing. */
static int glyph_index(int c)
{
    if (c >= GLYPH_FIRST && c < GLYPH_FIRST + LATIN_COUNT) return c - GLYPH_FIRST;
    if (c >= CYRILLIC_FIRST && c < CYRILLIC_FIRST + CYRILLIC_COUNT)
        return LATIN_COUNT + c - CYRILLIC_FIRST;
    if (c == 0x2026) return TEXT_GLYPHS - 2; // Ellipsis
    if (c == 0x2116) return TEXT_GLYPHS - 1; // Numero sign
    if (c >= PAD_MARK_FIRST && c < PAD_MARK_FIRST + PAD_MARK_COUNT)
        return TEXT_GLYPHS + c - PAD_MARK_FIRST;
    if (japanese_character(c)) return JP_GLYPH;
    return -1;
}

static int codepoint(const char** text)
{
    const unsigned char* p = (const unsigned char*)*text;
    int c = *p++;
    if (c >= 0xC2 && c < 0xE0 && (*p & 0xC0) == 0x80) {
        c = ((c & 31) << 6) | (*p++ & 63);
    } else if (c >= 0xE0 && c < 0xF0 && p[0] && p[1]
        && (p[0] & 0xC0) == 0x80 && (p[1] & 0xC0) == 0x80) {
        c = ((c & 15) << 12) | ((p[0] & 63) << 6) | (p[1] & 63);
        p += 2;
    } else if (c >= 0xF0 && c <= 0xF4 && (p[0] & 0xC0) == 0x80
        && (p[1] & 0xC0) == 0x80 && (p[2] & 0xC0) == 0x80) {
        p += 3;
        c = '?';
    }
    *text = (const char*)p;
    if (c == 0x2018 || c == 0x2019) c = '\'';
    if (c == 0x201C || c == 0x201D) c = '"';
    if (c == 0x2013 || c == 0x2014 || c == 0x2212) c = '-';
    if (glyph_index(c) < 0) c = '?';
    return c;
}

#endif
