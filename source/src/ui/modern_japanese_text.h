#ifndef MODERN_JAPANESE_TEXT_H
#define MODERN_JAPANESE_TEXT_H

/* Japanese has no spaces between words. Keep opening brackets with the
 * following text, and closing punctuation and small kana with the preceding
 * syllable. Break Latin words only at the usual space boundaries. */
static inline int japanese_break(int left, int right)
{
    if (!left || left == ' ' || right == ' ') return 0;
    if (!((left >= 0x3000 && left <= 0x9fff) || (left >= 0xff01 && left <= 0xff60)
        || (right >= 0x3000 && right <= 0x9fff) || (right >= 0xff01 && right <= 0xff60))) return 0;
    switch (left) {
    case 0x3008: case 0x300a: case 0x300c: case 0x300e: case 0x3010:
    case 0x3014: case 0xff08: case 0xff3b: case 0xff5b: return 0;
    }
    switch (right) {
    case 0x2026: case 0x3001: case 0x3002: case 0x3005: case 0x3009: case 0x300b:
    case 0x300d: case 0x300f: case 0x3011: case 0x3015: case 0x30fb: case 0x30fc:
    case 0xff01: case 0xff09: case 0xff0c: case 0xff0e: case 0xff1a: case 0xff1b:
    case 0xff1f: case 0xff3d: case 0xff5d: return 0;
    }
    if (right >= 0x30a1 && right <= 0x30f6) right -= 0x60; // Katakana to hiragana.
    switch (right) {
    case 0x3041: case 0x3043: case 0x3045: case 0x3047: case 0x3049:
    case 0x3063: case 0x3083: case 0x3085: case 0x3087: case 0x308e:
    case 0x3095: case 0x3096: return 0;
    }
    return 1;
}

#endif
