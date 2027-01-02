/* All windows of the game have the wood and metal of the hero's side, and from 30 on a large case has its corners. In
 * the picture files every window has its plain colours: here are copies of their sheets in those of a side, which lie in
 * place of the plain ones while the game is drawn. So no window knows of it, and nothing is pressed or measured
 * differently. The main menu and its windows are drawn without them. The character sheet takes the side of the one
 * it shows (modern_aptitude_sheet.inc). tools/aptitude-look/export_windows.py and export_sheet.py make the pictures;
 * without one of them everything stays as it is. Included by modern_panels.inc. */
#include "modern_aptitude_sheet_pieces.inc"
enum { COAT_BOARD, COAT_PIECES, COAT_HERO, COAT_FITTINGS, COAT_PAPERS, COAT_SLIP, COAT_COUNT };
#include "modern_aptitude_windows_pieces.inc"

enum { TONE_BOARD, TONE_HERO, TONE_WINDOWS, TONE_COUNT };
enum { LOOK_HERO, LOOK_OTHER }; /* the suits: the hero's, and the sheet of a companion who leans otherwise */
static const int LOOK_SHEET_COATS = 1 << COAT_BOARD | 1 << COAT_PIECES | 1 << COAT_HERO | 1 << COAT_FITTINGS, LOOK_ALL_COATS = (1 << COAT_COUNT) - 1;
static const Uint64 LOOK_TONES_KEPT = 2000, LOOK_OTHER_KEPT = 60000; /* milliseconds after the last use */
static const float LOOK_PIXEL = 1 / 1.5f; /* one pixel of a fitting that lies on the case, in units of the screen */
static const float LOOK_BENCH = .942f; /* the same for a unit of the bench of tools/game-windows */
static const float LOOK_LARGE = 300; /* a lower case is a small one and keeps the corners it has */
static const float LOOK_LESS = .6f; /* the corners of a window beside those of the character sheet: each lies whole on the steel corner of its case */

typedef struct LookSuit {
    SDL_Texture* coats[COAT_COUNT]; /* the copies; those that are worn have changed places with the plain pictures */
    int value; /* what they show: 0, or from -100, all technology, to 100, all magick */
    Uint64 seen;
} LookSuit;
static LookSuit look_suits[2];
static LookSuit* look_worn; /* whose copies lie in place of the plain pictures, or NULL */
static int look_value; /* what is worn shows, 0 for the plain pictures */
static SDL_Texture* look_sheets[2]; /* by side: the fittings, the lights and the films */
static SDL_Texture* look_tones[2][TONE_COUNT]; /* by side: its wood and metal, needed only when a point changes */
static Uint64 look_laid; /* when they were needed last */
static SDL_Texture* look_sheet; /* that of the side which is worn */
static bool look_full; /* the case of the character sheet is being drawn: its corners have their full size */

static const SheetSide* look_side(void) { return &sheet_sides[look_value > 0]; }
static float look_power(int step) { return aptitude_power_at(look_value, step); }

static SDL_Texture** look_plain(int coat)
{
    SDL_Texture** plain[] = { &game_board, &game_sheet, &game_hero_sheet, &game_fittings_sheet, &game_papers_sheet, &slip_sheet };
    return plain[coat];
}

static void look_tones_release(void)
{
    for (int i = 0; i < 2 * TONE_COUNT; i++) {
        SDL_DestroyTexture(look_tones[i / TONE_COUNT][i % TONE_COUNT]);
        look_tones[i / TONE_COUNT][i % TONE_COUNT] = NULL;
    }
}

static void look_take_off(LookSuit* suit)
{
    for (int i = 0; i < COAT_COUNT; i++) {
        SDL_DestroyTexture(suit->coats[i]);
        suit->coats[i] = NULL;
    }
    suit->value = 0;
}

/* NULL, or a suit without copies: the plain pictures. */
static void look_wear(LookSuit* suit)
{
    if (suit && !suit->coats[COAT_BOARD]) suit = NULL;
    LookSuit* each[] = { look_worn, suit };
    for (int k = 0; k < 2; k++) {
        for (int i = 0; i < COAT_COUNT && each[k]; i++) {
            SDL_Texture *other = each[k]->coats[i], **plain = look_plain(i);
            if (!other) continue;
            each[k]->coats[i] = *plain;
            *plain = other;
        }
    }
    look_worn = suit;
    look_value = suit ? suit->value : 0;
    look_sheet = suit ? look_sheets[look_value > 0] : NULL;
}

static void aptitude_sheet_release(void)
{
    look_wear(NULL);
    look_tones_release();
    for (int i = 0; i < 2; i++) {
        look_take_off(&look_suits[i]);
        SDL_DestroyTexture(look_sheets[i]);
        look_sheets[i] = NULL;
    }
}

/* Lays one picture in the metal of a side. An outline never changes, as on the panels. */
static bool look_lay(LookSuit* suit, int coat, SDL_BlendMode tone)
{
    const int of = suit->value > 0;
    SDL_Texture *plain = *look_plain(coat), **tones = look_tones[of];
    const WindowSide* side = &window_sides[of];
    float width, height;
    SDL_GetTextureSize(plain, &width, &height);
    if (!suit->coats[coat]) suit->coats[coat] = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_TARGET, (int)width, (int)height);
    SDL_Texture* copy = suit->coats[coat];
    if (!copy || !SDL_SetRenderTarget(renderer, copy)) return false;
    const SDL_FRect all = { 0, 0, width, height };
    SDL_SetTextureBlendMode(plain, SDL_BLENDMODE_NONE);
    bool whole = SDL_RenderTexture(renderer, plain, &all, &all);
    SDL_SetTextureBlendMode(plain, SDL_BLENDMODE_BLEND);
    const float strength = (abs(suit->value) - APTITUDE_CALM) / (100.0f - APTITUDE_CALM);
    if (coat == COAT_BOARD || coat == COAT_HERO) {
        SDL_Texture* picture = tones[coat == COAT_BOARD ? TONE_BOARD : TONE_HERO];
        whole &= SDL_SetTextureBlendMode(picture, tone);
        SDL_SetTextureAlphaModFloat(picture, strength);
        whole &= SDL_RenderTexture(renderer, picture, &all, &all);
    } else {
        whole &= SDL_SetTextureBlendMode(tones[TONE_WINDOWS], tone);
        SDL_SetTextureAlphaModFloat(tones[TONE_WINDOWS], strength);
        for (int i = 0; i < side->count; i++) {
            const WindowTone* t = &side->rows[i];
            if (t->coat != coat) continue;
            const SDL_FRect src = { t->x, t->y, t->w, t->h }, dst = { t->left, t->top, t->w, t->h };
            whole &= SDL_RenderTexture(renderer, tones[TONE_WINDOWS], &src, &dst);
        }
    }
    /* roots take the whole place of the wheels behind a skill */
    const SheetSide* sheet = &sheet_sides[of];
    for (int i = 0; coat == COAT_HERO && i < sheet->count; i++) {
        const SheetLook* l = &sheet->rows[i];
        if (l->layer != LOOK_LAID || l->owner < HERO_WORKS0 || l->owner > HERO_WORKS3 || aptitude_power_at(suit->value, l->step) <= 0) continue;
        const GamePiece* p = &game_hero[l->owner];
        const SDL_FRect src = { l->x, l->y, p->w + 2 * p->edge, p->h + 2 * p->edge }, dst = { p->x - p->edge, p->y - p->edge, src.w, src.h };
        SDL_SetTextureBlendMode(look_sheets[of], SDL_BLENDMODE_NONE);
        SDL_SetTextureColorMod(look_sheets[of], 255, 255, 255);
        SDL_SetTextureAlphaMod(look_sheets[of], 255);
        whole &= SDL_RenderTexture(renderer, look_sheets[of], &src, &dst);
        SDL_SetTextureBlendMode(look_sheets[of], SDL_BLENDMODE_BLEND);
    }
    SDL_SetTextureBlendMode(copy, SDL_BLENDMODE_BLEND);
    SDL_SetTextureScaleMode(copy, SDL_SCALEMODE_LINEAR);
    return whole;
}

/* Lays the copies that are wanted when a point has changed. Called while the plain pictures are in their places. */
static void look_fit(LookSuit* suit, int value, int coats)
{
    if (look_lost) aptitude_sheet_release();
    look_lost = false;
    suit->seen = SDL_GetTicks();
    if (value == suit->value) return;
    if (!value || !game_board || !game_sheet || !game_hero_sheet || !game_fittings_sheet || !game_papers_sheet || !slip_sheet) {
        look_take_off(suit);
        return;
    }
    suit->value = value;
    look_laid = suit->seen;
    aptitude_listen();
    const int of = value > 0;
    const SheetSide* side = &sheet_sides[of];
    SDL_Texture** tones = look_tones[of];
    float width, height;
    SDL_GetTextureSize(game_board, &width, &height);
    if (!look_sheets[of]) look_sheets[of] = game_sheet_load(side->look, GAME_HERO_WIDTH, side->height);
    if (!tones[TONE_BOARD]) tones[TONE_BOARD] = game_sheet_load(side->board, (int)width, (int)height);
    if (!tones[TONE_HERO]) tones[TONE_HERO] = game_sheet_load(side->hero, GAME_HERO_WIDTH, GAME_HERO_HEIGHT);
    if (!tones[TONE_WINDOWS]) tones[TONE_WINDOWS] = game_sheet_load(window_sides[of].path, GAME_PIECES_WIDTH, window_sides[of].height);
    bool whole = look_sheets[of] && tones[TONE_BOARD] && tones[TONE_HERO] && tones[TONE_WINDOWS];
    SDL_BlendMode tone = SDL_ComposeCustomBlendMode(SDL_BLENDFACTOR_SRC_ALPHA, SDL_BLENDFACTOR_ONE_MINUS_SRC_ALPHA, SDL_BLENDOPERATION_ADD,
        SDL_BLENDFACTOR_ZERO, SDL_BLENDFACTOR_ONE, SDL_BLENDOPERATION_ADD);
    SDL_Texture* target = SDL_GetRenderTarget(renderer);
    for (int i = 0; i < COAT_COUNT && whole; i++)
        if (coats >> i & 1) whole = look_lay(suit, i, tone);
    SDL_SetRenderTarget(renderer, target);
    if (whole) return;
    look_take_off(suit);
    look_tones_release();
    suit->value = value; /* the windows stay plain, and nothing is tried again before a point changes */
}

/* What the sheet of this one wears. Somebody who leans like the hero shares the hero's copies. */
static LookSuit* look_suit(int64_t obj)
{
    const int value = aptitude_own(obj);
    LookSuit* suit = &look_suits[obj != player_get_local_pc_obj() && value != look_suits[LOOK_HERO].value ? LOOK_OTHER : LOOK_HERO];
    look_fit(suit, value, suit == look_suits ? LOOK_ALL_COATS : LOOK_SHEET_COATS);
    look_laid = suit->seen;
    return suit;
}

/* Called before anything of the game is drawn, and after all of it. */
static void aptitude_dress(void)
{
    look_wear(NULL);
    look_fit(&look_suits[LOOK_HERO], aptitude_own(player_get_local_pc_obj()), LOOK_ALL_COATS);
    look_wear(&look_suits[LOOK_HERO]);
}

static void aptitude_undress(void)
{
    const Uint64 now = SDL_GetTicks();
    look_wear(NULL);
    if (now - look_laid > LOOK_TONES_KEPT) look_tones_release();
    if (now - look_suits[LOOK_OTHER].seen > LOOK_OTHER_KEPT) look_take_off(&look_suits[LOOK_OTHER]);
    for (int i = 0; i < 2; i++) {
        bool used = false;
        for (int k = 0; k < 2; k++) used |= look_suits[k].coats[COAT_BOARD] && (look_suits[k].value > 0) == i;
        if (used) continue;
        SDL_DestroyTexture(look_sheets[i]);
        look_sheets[i] = NULL;
    }
}

/* What is drawn without a picture, in the metal of the side. */
static SDL_Color aptitude_metal(SDL_Color brass)
{
    const float part = look_value ? (abs(look_value) - APTITUDE_CALM) / (100.0f - APTITUDE_CALM) : 0, grey = (brass.r + brass.g + brass.b) / 3.0f;
    const float r = look_value > 0 ? grey * 1.02f : fminf(255, brass.r * 1.04f), g = look_value > 0 ? grey * 1.04f : brass.g * .82f, b = look_value > 0 ? grey * 1.10f : brass.b * .72f;
    return (SDL_Color) { (Uint8)(brass.r + (r - brass.r) * part), (Uint8)(brass.g + (g - brass.g) * part), (Uint8)(brass.b + (b - brass.b) * part), brass.a };
}

/* ---- fittings and their light ---- */

static float look_seconds(void) { return SDL_GetTicks() % 3600000 / 1000.0f; }

/* How bright the lamps burn, or how the balls breathe. */
static float look_glow(int step)
{
    const float now = look_seconds();
    return look_power(step) * (look_value < 0 ? .95f + .035f * sinf(now * 9.1f + step) * sinf(now * 2.3f) + .02f * sinf(now * 23) : .66f + .34f * aptitude_breath(now, 0));
}

/* What belongs to one owner, in one layer. at is the place its rows are counted from, and w and h are one pixel
 * of them on the screen. Light falls no further than within. */
static void look_rows(int owner, int layer, SDL_FRect at, const SDL_FRect* within)
{
    const SheetSide* side = look_side();
    SDL_SetTextureColorMod(look_sheet, 255, 255, 255);
    SDL_SetTextureBlendMode(look_sheet, layer == LOOK_LIT ? SDL_BLENDMODE_ADD : SDL_BLENDMODE_BLEND);
    for (int i = 0; i < side->count; i++) {
        const SheetLook* l = &side->rows[i];
        if (l->owner != owner || l->layer != layer || look_power(l->step) <= 0) continue;
        SDL_FRect src = { l->x, l->y, l->w, l->h }, dst = { at.x + l->left * at.w, at.y + l->top * at.h, l->w * at.w, l->h * at.h };
        if (within) {
            SDL_FRect part;
            if (!SDL_GetRectIntersectionFloat(&dst, within, &part)) continue;
            src = (SDL_FRect) { src.x + (part.x - dst.x) / at.w, src.y + (part.y - dst.y) / at.h, part.w / at.w, part.h / at.h };
            dst = part;
        }
        SDL_SetTextureAlphaModFloat(look_sheet, layer == LOOK_LIT ? fminf(1, look_glow(l->step)) : 1);
        SDL_RenderTexture(renderer, look_sheet, &src, &dst);
    }
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_BLEND);
}

static SDL_FRect look_find(int owner)
{
    const SheetSide* side = look_side();
    int i = 0;
    while (side->rows[i].owner != owner || side->rows[i].layer != LOOK_FILM) i++;
    const SheetLook* l = &side->rows[i];
    return (SDL_FRect) { l->x, l->y, l->w, l->h };
}

/* A ball with what moves in it. The large one and the small ones have films of their own. */
static void look_ball(bool large, float x, float y, float r, float phase, int step)
{
    const float when = look_seconds() * 9 + phase, light = .38f + .62f * look_power(step);
    const SDL_FRect dst = { x - r, y - r, 2 * r, 2 * r };
    if (large) aptitude_frames(look_sheet, look_find(LOOK_SPHERE), 16, 96, 100, 100, when, dst, light);
    else aptitude_frames(look_sheet, look_find(LOOK_PEARL), 24, 96, 32, 32, when, dst, light);
}

/* The corners of a large case. Its pieces are laid later, above them. */
static void draw_aptitude_corners(SDL_FRect box)
{
    if (!look_worn || box.h < LOOK_LARGE || look_power(2) <= 0) return;
    const SDL_FRect whole = menu_pixels(box.x, box.y, box.x + box.w, box.y + box.h);
    const float size = look_full ? 1 : LOOK_LESS, inset = 17 * LOOK_BENCH * size;
    for (int i = 0; i < 4; i++) {
        const bool right = i % 2, low = i / 2;
        const SDL_FRect at = { right ? whole.x + whole.w : whole.x, low ? whole.y + whole.h : whole.y, LOOK_PIXEL * size, LOOK_PIXEL * size };
        look_rows(LOOK_CORNER + i, LOOK_LAID, at, NULL);
        if (look_value < 0) continue;
        look_ball(false, at.x + (right ? -inset : inset), at.y + (low ? -inset : inset), 10.95f * LOOK_BENCH * size, i * 23, 2);
        look_rows(LOOK_CORNER + i, LOOK_ABOVE, at, NULL);
        look_rows(LOOK_CORNER + i, LOOK_LIT, at, NULL);
    }
}
