/* The light around a magical or a cursed thing: the outline of its picture, a little wider and soft.
 * Included by modern_ui.c. It lies under all things of a field and fades out just outside the cells of its
 * own, so a neighbour is never covered and every light stays with its thing. Lengths are units of the canvas. */
enum { AURA_STEP = 3, /* one texel: the light has no detail that needs more */
    AURA_MARGIN = 15 }; /* how far its picture goes beyond the cells */

typedef struct {
    tig_art_id_t art;
    bool replacement;
    int w, h, inset;
    SDL_Texture* texture;
    Uint64 last_use;
} ItemAura;

static ItemAura auras[192];
static int aura_count;

/* The rule is that of the name in the message window of 2001, see intgame_examine_item(): one colour for a curse
 * that is known, another for magic of any kind, scrolls as well. A curse that is not known yet looks like magic. */
static bool item_aura_color(int64_t item, SDL_Color* color)
{
    if ((obj_field_int32_get(item, OBJ_F_ITEM_FLAGS) & OIF_HEXED) != 0 && item_is_identified(item)) *color = (SDL_Color) { 112, 20, 14, 153 };
    else if (obj_field_int32_get(item, OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY) > 0) *color = (SDL_Color) { 38, 66, 112, 148 };
    else return false;
    return true;
}

/* The mean of 2 * reach + 1 neighbours in every row. The rows become columns, so that the next call does the other way. */
static void aura_soften(const float* from, float* to, int w, int h, int reach)
{
    for (int y = 0; y < h; y++) {
        float sum = 0;
        for (int x = 0; x < reach && x < w; x++) sum += from[y * w + x];
        for (int x = 0; x < w; x++) {
            if (x + reach < w) sum += from[y * w + x + reach];
            to[x * h + y] = sum / (2 * reach + 1);
            if (x >= reach) sum -= from[y * w + x - reach];
        }
    }
}

/* 1 inside the cells, 0 at the margin. The corners are round: a light has none. x and y count from the
 * middle of the cells. */
static float aura_fade(float x, float y, float across, float along)
{
    const float corner = 18;
    float right = fabsf(x) - across / 2 - 3 + corner, low = fabsf(y) - along / 2 - 3 + corner;
    float beyond = hypotf(fmaxf(right, 0), fmaxf(low, 0)) + fminf(fmaxf(right, low), 0) - corner;
    return 1 / (1 + expf(.43f * beyond));
}

/* The picture of the light in white, w by h texels. across and along are the size of the cells, and the shape
 * lies in the middle of them, wide by tall. */
static void aura_pixels(const Uint8* shape, float across, float along, float wide, float tall, int w, int h, float* cover, float* other, Uint32* pixels)
{
    const float left = (across - wide) / 2 + AURA_MARGIN, top = (along - tall) / 2 + AURA_MARGIN;
    for (int y = 0; y < h; y++) {
        int y0 = (int)floorf((y * AURA_STEP - top) * ART_SHAPE / tall), y1 = (int)ceilf(((y + 1) * AURA_STEP - top) * ART_SHAPE / tall);
        for (int x = 0; x < w; x++) {
            int x0 = (int)floorf((x * AURA_STEP - left) * ART_SHAPE / wide), x1 = (int)ceilf(((x + 1) * AURA_STEP - left) * ART_SHAPE / wide);
            int sum = 0;
            for (int row = SDL_max(y0, 0); row < y1 && row < ART_SHAPE; row++)
                for (int col = SDL_max(x0, 0); col < x1 && col < ART_SHAPE; col++) sum += shape[row * ART_SHAPE + col];
            cover[y * w + x] = sum / (255.0f * (x1 - x0) * (y1 - y0));
        }
    }
    /* Three rounds are as good as a bell curve of 8.5 units. */
    for (int round = 0; round < 3; round++) {
        int reach = round < 2 ? 2 : 3;
        aura_soften(cover, other, w, h, reach);
        aura_soften(other, cover, h, w, reach);
    }
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) {
            /* Full up to five units beside the thing, then falling: 1 - (1 - cover) ^ 22. */
            float q = SDL_clamp(1 - cover[y * w + x], 0, 1), q2 = q * q, q4 = q2 * q2, q16 = q4 * q4 * q4 * q4;
            float light = (1 - q16 * q4 * q2) * aura_fade((x + .5f) * AURA_STEP - AURA_MARGIN - across / 2, (y + .5f) * AURA_STEP - AURA_MARGIN - along / 2, across, along);
            pixels[y * w + x] = (Uint32)(light * 255 + .5f) << 24 | 0xffffff;
        }
    }
}

static SDL_Texture* aura_texture(const ArtTexture* art, int across, int along, int inset)
{
    const int w = (across + 2 * AURA_MARGIN + AURA_STEP - 1) / AURA_STEP, h = (along + 2 * AURA_MARGIN + AURA_STEP - 1) / AURA_STEP;
    const float scale = fminf((float)(across - 2 * inset) / art->width, (float)(along - 2 * inset) / art->height);
    float* cover = malloc(2 * w * h * sizeof(*cover));
    Uint32* pixels = malloc(w * h * sizeof(*pixels));
    SDL_Texture* texture = NULL;
    if (cover && pixels) {
        aura_pixels(art->shape, (float)across, (float)along, art->width * scale, art->height * scale, w, h, cover, cover + w * h, pixels);
        texture = rgba_texture(w, h, pixels);
    }
    free(cover);
    free(pixels);
    return texture;
}

/* place: the cells of the thing, in which its picture keeps inset units to every side. framed: nothing is drawn
 * outside of place. */
static void item_aura_draw(int64_t item, tig_art_id_t id, SDL_FRect place, int inset, bool framed)
{
    static Uint64 stamp;
    SDL_Color color;
    if (!item_aura_color(item, &color)) return;
    const ArtTexture* art = art_get(id);
    const int w = (int)roundf(place.w), h = (int)roundf(place.h);
    if (!art || !art->texture || w <= 2 * inset || h <= 2 * inset) return;
    ItemAura* aura = NULL;
    for (int i = 0; i < aura_count && !aura; i++)
        if (auras[i].art == id && auras[i].replacement == art->replacement && auras[i].w == w && auras[i].h == h && auras[i].inset == inset) aura = &auras[i];
    if (!aura) {
        SDL_Texture* texture = aura_texture(art, w, h, inset);
        if (!texture) return;
        if (aura_count < (int)SDL_arraysize(auras)) aura = &auras[aura_count++];
        else {
            aura = &auras[0];
            for (int i = 1; i < aura_count; i++)
                if (auras[i].last_use < aura->last_use) aura = &auras[i];
            SDL_DestroyTexture(aura->texture);
        }
        *aura = (ItemAura) { id, art->replacement, w, h, inset, texture, 0 };
    }
    aura->last_use = ++stamp;
    SDL_SetTextureColorMod(aura->texture, color.r, color.g, color.b);
    SDL_SetTextureAlphaMod(aura->texture, color.a);
    SDL_FRect from = { 0 }, to = { place.x - AURA_MARGIN, place.y - AURA_MARGIN, 0, 0 };
    SDL_GetTextureSize(aura->texture, &from.w, &from.h);
    to.w = from.w * AURA_STEP;
    to.h = from.h * AURA_STEP;
    if (framed) {
        from = (SDL_FRect) { AURA_MARGIN / AURA_STEP, AURA_MARGIN / AURA_STEP, place.w / AURA_STEP, place.h / AURA_STEP };
        to = place;
    }
    SDL_RenderTexture(renderer, aura->texture, &from, &to);
}

/* In a field or on the figure, where the light may fall on the frame. */
static void item_aura(int64_t item, tig_art_id_t id, SDL_FRect place, int inset) { item_aura_draw(item, id, place, inset, false); }

/* In the small frame of a card: place is what its brass leaves free. */
static void item_aura_framed(int64_t item, tig_art_id_t id, SDL_FRect place, int inset) { item_aura_draw(item, id, place, inset, true); }

static void item_auras_release(void)
{
    for (int i = 0; i < aura_count; i++) SDL_DestroyTexture(auras[i].texture);
    aura_count = 0;
}
