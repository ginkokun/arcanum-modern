/* Shared by the game and the native launcher's SDL renderer.
 * Book.ttf includes ArcJP Serif. Keep one bounded, lazy texture, independent
 * of the number of point sizes and the number of characters in the font. */
#ifndef MODERN_JAPANESE_H
#define MODERN_JAPANESE_H

enum { JP_SIDE = 1024, JP_CELL = 48, JP_COLS = JP_SIDE / JP_CELL,
       JP_CAPACITY = JP_COLS * JP_COLS };
typedef struct JapaneseAtlas {
    SDL_Texture* texture;
    stbtt_fontinfo face;
    unsigned short lookup[65536], codes[JP_CAPACITY];
    stbtt_bakedchar glyphs[JP_CAPACITY];
    int next;
} JapaneseAtlas;

static JapaneseAtlas japanese;

static void japanese_clear(void)
{
    SDL_DestroyTexture(japanese.texture);
    SDL_memset(&japanese, 0, sizeof(japanese));
}

/* The caller retains the font bytes until japanese_clear(). A cache entry
 * is used immediately and never retained across another lookup. */
static const stbtt_bakedchar* japanese_glyph(SDL_Renderer* target, const unsigned char* bytes,
    unsigned code, float pixels)
{
    if (!bytes || code >= 65536) return NULL;
    int slot = japanese.lookup[code] - 1;
    if (slot >= 0) return &japanese.glyphs[slot];
    if (!japanese.texture) {
        if (!stbtt_InitFont(&japanese.face, bytes, 0)) return NULL;
        japanese.texture = SDL_CreateTexture(target, SDL_PIXELFORMAT_RGBA32,
            SDL_TEXTUREACCESS_STATIC, JP_SIDE, JP_SIDE);
        if (!japanese.texture) return NULL;
        SDL_SetTextureBlendMode(japanese.texture, SDL_BLENDMODE_BLEND);
        SDL_SetTextureScaleMode(japanese.texture, SDL_SCALEMODE_LINEAR);
    }
    const stbtt_fontinfo* face = &japanese.face;
    int index = stbtt_FindGlyphIndex(face, (int)code);
    if (!index) return NULL;
    int x0, y0, x1, y1, advance, bearing;
    float scale = stbtt_ScaleForPixelHeight(face, pixels);
    stbtt_GetGlyphBitmapBox(face, index, scale, scale, &x0, &y0, &x1, &y1);
    stbtt_GetGlyphHMetrics(face, index, &advance, &bearing);
    int w = x1 - x0, h = y1 - y0;
    if (w < 0 || h < 0 || w > JP_CELL-2 || h > JP_CELL-2) return NULL;
    unsigned char mask[JP_CELL*JP_CELL] = {0}, rgba[JP_CELL*JP_CELL*4];
    if (w && h) stbtt_MakeGlyphBitmap(face, mask+JP_CELL+1, w, h, JP_CELL, scale, scale, index);
    for (int p = 0; p < JP_CELL*JP_CELL; p++) {
        rgba[4*p] = rgba[4*p+1] = rgba[4*p+2] = 255;
        rgba[4*p+3] = mask[p];
    }
    slot = japanese.next;
    SDL_Rect tile = { (slot % JP_COLS)*JP_CELL, (slot / JP_COLS)*JP_CELL, JP_CELL, JP_CELL };
    if (!SDL_UpdateTexture(japanese.texture, &tile, rgba, JP_CELL*4)) return NULL;
    japanese.next = (slot+1) % JP_CAPACITY;
    japanese.lookup[japanese.codes[slot]] = 0;
    japanese.codes[slot] = (unsigned short)code;
    japanese.lookup[code] = (unsigned short)(slot + 1);
    stbtt_bakedchar* g = &japanese.glyphs[slot];
    g->x0 = (unsigned short)(tile.x + 1);
    g->y0 = (unsigned short)(tile.y + 1);
    g->x1 = (unsigned short)(g->x0 + w);
    g->y1 = (unsigned short)(g->y0 + h);
    g->xoff = (float)x0;
    g->yoff = (float)y0;
    g->xadvance = advance * scale;
    return g;
}
#endif
