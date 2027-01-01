/* The finish of the character sheet follows whose sheet it is: pipes, a governor and a lamp for technology,
 * roots, balls and blue mist for magick. Wood and metal change with every point, as on the panels; only the frames
 * of the skills wait for the roots. Included by modern_panels.inc before modern_sheet_window.inc, which draws the
 * sheet: that calls draw_aptitude_case() in place of game_case(), aptitude_on_piece() after each piece and
 * draw_aptitude_end() before its tips. Only the look is here. tools/aptitude-look/export_sheet.py makes the
 * pictures. Without them the sheet stays as it is.
 *
 * While the sheet is drawn its four pictures give way to copies in the wood and metal of the side. */
#include "modern_aptitude_sheet_pieces.inc"

enum { COAT_BOARD, COAT_PIECES, COAT_HERO, COAT_FITTINGS, COAT_COUNT };
static const float LOOK_PIXEL = 1 / 1.5f; /* one pixel of a fitting that lies on the case, in units of the screen */
static const float LOOK_BENCH = .942f; /* the same for a unit of the bench of tools/game-windows */
static const float LOOK_SHEET = 2.3229f; /* pixels of a picture in one unit of the old sheet */
static const float LOOK_STEMS[] = { 116, 257, 399.5f };
/* The two balls in the roots behind a skill: middle and radius, in units of the old sheet. */
static const float LOOK_ROOT_BALLS[4][2][3] = { { { 120, 10, 9 }, { 154, 11, 6.5f } }, { { 114, 10, 9 }, { 147, 10, 6.5f } }, { { 126, 11, 9 }, { 158, 9, 6.5f } }, { { 117, 10, 9 }, { 151, 11, 6.5f } } };
/* The roots beside the large ball, from its middle, in units of the bench. The left one is mirrored. */
static const SDL_FPoint LOOK_SIDE_ROOT[] = { { 104, 18 }, { 84, 24 }, { 64, 14 }, { 50, -2 }, { 38, -4 } };
/* Three signs on each side of the large ball, from below: numbers of APTITUDE_SIGNS and their places. */
static const int LOOK_SIGNS[2][3] = { { 3, 0, 1 }, { 4, 5, 2 } };
static const SDL_FPoint LOOK_SIGN_PLACES[] = { { 93, -14 }, { 72, -27 }, { 49, -39 } };

static SDL_Texture* look_coats[COAT_COUNT]; /* the copies, or NULL */
static SDL_Texture* look_tones[2]; /* wood and metal of the side for the case and for the sheet, while it is open */
static SDL_Texture* look_sheet; /* the fittings, the lights and the films */
static int look_value; /* what the copies show: 0, or from -100, all technology, to 100, all magick */
static bool look_worn; /* the copies lie in place of the plain pictures */
static Uint64 look_seen;
static SDL_FRect look_scale, look_engine; /* where both lights lie that fall on other pieces; h is 0 without one */
static SDL_FRect look_box; /* the case */

static const SheetSide* look_side(void) { return &sheet_sides[look_value > 0]; }
static float look_power(int step) { return aptitude_power_at(look_value, step); }

static SDL_Texture** look_plain(int coat)
{
    return coat == COAT_BOARD ? &game_board : coat == COAT_PIECES ? &game_sheet : coat == COAT_HERO ? &game_hero_sheet : &game_fittings_sheet;
}

static void look_tones_release(void)
{
    for (int i = 0; i < 2; i++) SDL_DestroyTexture(look_tones[i]);
    look_tones[0] = look_tones[1] = NULL;
}

static void aptitude_sheet_release(void)
{
    look_tones_release();
    for (int i = 0; i < COAT_COUNT; i++) {
        SDL_DestroyTexture(look_coats[i]);
        look_coats[i] = NULL;
    }
    SDL_DestroyTexture(look_sheet);
    look_sheet = NULL;
    look_value = 0;
}

/* The copies stay for the next time. Their colours are needed only when a point changes. */
static void aptitude_sheet_rest(void)
{
    if (look_tones[0] && SDL_GetTicks() - look_seen > 2000) look_tones_release();
}

/* Lays one picture in the metal of the side. An outline never changes, as on the panels. */
static bool look_lay(int coat, SDL_BlendMode tone)
{
    SDL_Texture* plain = *look_plain(coat);
    const SheetSide* side = look_side();
    float width, height;
    SDL_GetTextureSize(plain, &width, &height);
    /* the sheet uses little of the fittings, and that lies in their upper half */
    if (coat == COAT_FITTINGS) height = game_fittings[FITTING_NEXT].y + game_fittings[FITTING_NEXT].h + game_fittings[FITTING_NEXT].edge + 1;
    if (!look_coats[coat]) look_coats[coat] = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_TARGET, (int)width, (int)height);
    if (!look_coats[coat] || !SDL_SetRenderTarget(renderer, look_coats[coat])) return false;
    const SDL_FRect all = { 0, 0, width, height };
    SDL_SetTextureBlendMode(plain, SDL_BLENDMODE_NONE);
    bool whole = SDL_RenderTexture(renderer, plain, &all, &all);
    SDL_SetTextureBlendMode(plain, SDL_BLENDMODE_BLEND);
    const float strength = (abs(look_value) - APTITUDE_CALM) / (100.0f - APTITUDE_CALM);
    if (coat == COAT_BOARD || coat == COAT_HERO) {
        SDL_Texture* picture = look_tones[coat == COAT_HERO];
        whole &= SDL_SetTextureBlendMode(picture, tone);
        SDL_SetTextureAlphaModFloat(picture, strength);
        whole &= SDL_RenderTexture(renderer, picture, &all, &all);
    }
    for (int i = 0; i < side->count; i++) {
        const SheetLook* l = &side->rows[i];
        const bool roots = coat == COAT_HERO && l->layer == LOOK_LAID && l->owner >= HERO_WORKS0 && l->owner <= HERO_WORKS3;
        if (!(roots && look_power(l->step) > 0) && !(coat == COAT_PIECES && l->layer == LOOK_PIECE) && !(coat == COAT_FITTINGS && l->layer == LOOK_FITTING)) continue;
        /* roots take the whole place of the wheels behind a skill */
        const GamePiece* p = roots ? &game_hero[l->owner] : coat == COAT_PIECES ? &game_pieces[l->owner] : &game_fittings[l->owner];
        whole &= SDL_SetTextureBlendMode(look_sheet, roots ? SDL_BLENDMODE_NONE : tone);
        SDL_SetTextureColorMod(look_sheet, 255, 255, 255);
        SDL_SetTextureAlphaModFloat(look_sheet, roots ? 1 : strength);
        const SDL_FRect src = { l->x, l->y, p->w + 2 * p->edge, p->h + 2 * p->edge }, dst = { p->x - p->edge, p->y - p->edge, src.w, src.h };
        whole &= SDL_RenderTexture(renderer, look_sheet, &src, &dst);
    }
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_BLEND);
    SDL_SetTextureBlendMode(look_coats[coat], SDL_BLENDMODE_BLEND);
    SDL_SetTextureScaleMode(look_coats[coat], SDL_SCALEMODE_LINEAR);
    return whole;
}

static void look_update(int64_t obj)
{
    const int value = aptitude_own(obj);
    look_seen = SDL_GetTicks();
    if (look_lost || (value < 0) != (look_value < 0) || (value > 0) != (look_value > 0)) aptitude_sheet_release();
    look_lost = false;
    if (value == look_value) return;
    look_value = value;
    aptitude_listen();
    const SheetSide* side = look_side();
    float width, height;
    SDL_GetTextureSize(game_board, &width, &height);
    if (!look_sheet) look_sheet = game_sheet_load(side->look, GAME_HERO_WIDTH, side->height);
    if (!look_tones[0]) look_tones[0] = game_sheet_load(side->board, (int)width, (int)height);
    if (!look_tones[1]) look_tones[1] = game_sheet_load(side->hero, GAME_HERO_WIDTH, GAME_HERO_HEIGHT);
    bool whole = look_sheet && look_tones[0] && look_tones[1];
    SDL_BlendMode tone = SDL_ComposeCustomBlendMode(SDL_BLENDFACTOR_SRC_ALPHA, SDL_BLENDFACTOR_ONE_MINUS_SRC_ALPHA, SDL_BLENDOPERATION_ADD,
        SDL_BLENDFACTOR_ZERO, SDL_BLENDFACTOR_ONE, SDL_BLENDOPERATION_ADD);
    SDL_Texture* target = SDL_GetRenderTarget(renderer);
    for (int i = 0; i < COAT_COUNT && whole; i++) whole = look_lay(i, tone);
    SDL_SetRenderTarget(renderer, target);
    if (whole) return;
    aptitude_sheet_release();
    look_value = value; /* the sheet stays plain, and nothing is tried again before a point changes */
}

static void look_wear(void)
{
    for (int i = 0; i < COAT_COUNT; i++) {
        SDL_Texture** plain = look_plain(i);
        SDL_Texture* other = *plain;
        *plain = look_coats[i];
        look_coats[i] = other;
    }
    look_worn = !look_worn;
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

static void look_dot(float x, float y, float r, float strength)
{
    const SDL_FRect src = look_find(LOOK_SPARK), dst = { x - r, y - r, 2 * r, 2 * r };
    aptitude_draw_from(look_sheet, src, dst, 1, strength);
}

/* Light that runs along a root with a tail behind it, like aptitude_comet(). unit is that of the bench. */
static void look_comet(const SDL_FPoint* points, int count, float unit, float phase, float strength)
{
    float length = 0;
    for (int i = 1; i < count; i++) length += hypotf(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y);
    const float whole = length / unit, head = fmodf(look_seconds() * 60 + phase * 53, whole + 70 + 40 * aptitude_chance(phase));
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_ADD);
    for (int i = 0; i < 26; i++) {
        const float u = head - i * 1.7f;
        if (u < 0 || u > whole) continue;
        float left = u * unit;
        int n = 0;
        for (; n < count - 2; n++) {
            const float part = hypotf(points[n + 1].x - points[n].x, points[n + 1].y - points[n].y);
            if (left <= part) break;
            left -= part;
        }
        const SDL_FPoint a = points[n], b = points[n + 1];
        const float t = left / hypotf(b.x - a.x, b.y - a.y), ends = fminf(1, fminf(u / 14, (whole - u) / 10 + .15f));
        look_dot(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, (i ? 2.9f : 3.9f) * unit, strength * ends * (i ? .34f * powf(1 - i / 26.0f, 1.6f) : .85f));
    }
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_BLEND);
}

/* ---- on the case ---- */

static void look_case(SDL_FRect box)
{
    const float s = box.w / 818;
    const SDL_FRect whole = menu_pixels(box.x, box.y, box.x + box.w, box.y + box.h);
    for (int i = 0; i < 4; i++) {
        const bool right = i % 2, low = i / 2;
        const SDL_FRect at = { right ? whole.x + whole.w : whole.x, low ? whole.y + whole.h : whole.y, LOOK_PIXEL, LOOK_PIXEL };
        const float inset = 17 * LOOK_BENCH;
        look_rows(LOOK_CORNER + i, LOOK_LAID, at, NULL);
        if (look_value < 0 || look_power(2) <= 0) continue;
        look_ball(false, at.x + (right ? -inset : inset), at.y + (low ? -inset : inset), 10.95f * LOOK_BENCH, i * 23, 2);
        look_rows(LOOK_CORNER + i, LOOK_ABOVE, at, NULL);
        look_rows(LOOK_CORNER + i, LOOK_LIT, at, NULL);
    }
    /* nuts all around on the brass edge, or a twisted crest above and below */
    for (int low = 0; low < 2; low++) {
        const float x = whole.x + whole.w / 2, y = low ? whole.y + whole.h - 8 : whole.y + 8;
        if (look_value > 0) {
            look_rows(LOOK_CREST + low, LOOK_LAID, (SDL_FRect) { x, y, LOOK_PIXEL, LOOK_PIXEL }, NULL);
            look_rows(LOOK_CREST + low, LOOK_LIT, (SDL_FRect) { x, y, LOOK_PIXEL, LOOK_PIXEL }, NULL);
            continue;
        }
        for (int i = 1; i <= 17; i++) look_rows(LOOK_NUT, LOOK_LAID, (SDL_FRect) { whole.x + 68 + i * (whole.w - 136) / 18, y, LOOK_PIXEL, LOOK_PIXEL }, NULL);
        for (int i = 1; i <= 8; i++) look_rows(LOOK_NUT, LOOK_LAID, (SDL_FRect) { low ? whole.x + whole.w - 8 : whole.x + 8, whole.y + 75 + i * (whole.h - 150) / 9, LOOK_PIXEL, LOOK_PIXEL }, NULL);
    }
    for (int i = 0; i < 3; i++) {
        /* enlarged letters have wider plates to the right of the first two, which leave them less room */
        const bool narrow = i < 2 && text_scale > 100;
        /* the thorns of a root reach further than a pipe, and the first one stands nearest to its plates */
        const float aside = (narrow ? 6 : 0) + (!i && look_value > 0 ? 1.2f : 0), x = box.x + (9 + LOOK_STEMS[i] - aside) * s, y = box.y + 9 * s;
        const SDL_FPoint way[] = { { x, y + 260 * s }, { x, y + 112 * s } };
        look_rows(LOOK_STEM + i, LOOK_LAID, (SDL_FRect) { x, way[1].y, (!narrow ? 1 : look_value > 0 ? .72f : .8f) * s / LOOK_SHEET, s / LOOK_SHEET }, NULL);
        if (look_value > 0 && look_power(3) > 0) look_comet(way, 2, s / 1.644f, i * 1.37f, look_power(3));
    }
}

/* The governor of a steam engine, or a large ball with the signs of six colleges. */
static void look_engine_draw(void)
{
    const SDL_FRect at = look_engine;
    const float now = look_seconds();
    if (at.h <= 0 || look_power(4) <= 0) return;
    if (look_value < 0) {
        look_rows(LOOK_ENGINE, LOOK_LAID, at, NULL);
        aptitude_frames(look_sheet, look_find(LOOK_GOVERNOR), 12, 48, 164, 127, now * 16, (SDL_FRect) { at.x - 62.2f * at.w, at.y - 82 * at.h, 164 * at.w, 127 * at.h }, 1);
        return;
    }
    const float r = 35 * LOOK_BENCH;
    aptitude_signs_load(); /* the panels may have given them back */
    for (int i = 0; i < 6 && aptitude_signs; i++) {
        /* cut into the wood, as on the bottom panel: a dark cut, and its lower edge catches the light */
        const int k = i % 3, sign = i < 3 ? 0 : 1;
        const float size = 20 * LOOK_BENCH, x = at.x + (sign ? 1 : -1) * LOOK_SIGN_PLACES[k].x * LOOK_BENCH, y = at.y + LOOK_SIGN_PLACES[k].y * LOOK_BENCH;
        const float angle = (sign ? 1 : -1) * (.34f - .10f * k) * 180 / SDL_PI_F, wave = fmaxf(0, sinf(now * 1.25f - k * .9f));
        const SDL_FRect src = { LOOK_SIGNS[sign][k] * COLLEGE_SIGN_SIDE, 0, COLLEGE_SIGN_SIDE, COLLEGE_SIGN_SIDE };
        for (int layer = 0; layer < 3; layer++) {
            const float off = layer ? 0 : .5f;
            const SDL_FRect dst = { x - size / 2 + off, y - size / 2 + off, size, size };
            if (layer == 2) SDL_SetTextureBlendMode(aptitude_signs, SDL_BLENDMODE_ADD);
            SDL_SetTextureColorMod(aptitude_signs, layer == 2 ? 26 : layer ? 7 : 120, layer == 2 ? 92 : layer ? 9 : 92, layer == 2 ? 250 : layer ? 20 : 78);
            SDL_SetTextureAlphaModFloat(aptitude_signs, layer == 2 ? look_power(4) * (.42f + .58f * wave * wave) : layer ? .9f : .45f);
            SDL_RenderTextureRotated(renderer, aptitude_signs, &src, &dst, angle, NULL, SDL_FLIP_NONE);
        }
        SDL_SetTextureBlendMode(aptitude_signs, SDL_BLENDMODE_BLEND);
    }
    look_rows(LOOK_ENGINE, LOOK_LAID, at, NULL);
    look_ball(true, at.x, at.y, r, 11, 4);
    look_rows(LOOK_ENGINE, LOOK_ABOVE, at, NULL);
    look_rows(LOOK_ENGINE, LOOK_LIT, at, NULL);
    for (int side = -1; side <= 1; side += 2) {
        SDL_FPoint way[SDL_arraysize(LOOK_SIDE_ROOT)];
        for (int i = 0; i < (int)SDL_arraysize(way); i++) way[i] = (SDL_FPoint) { at.x + side * LOOK_SIDE_ROOT[i].x * LOOK_BENCH, at.y + LOOK_SIDE_ROOT[i].y * LOOK_BENCH };
        look_comet(way, SDL_arraysize(way), LOOK_BENCH, 5 + side * 1.37f, look_power(4));
    }
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_ADD);
    for (int i = 0; i < 9; i++) {
        /* small sparks that leave the ball and go up, like aptitude_motes() */
        const float turn = now / (3.6f + 2 * aptitude_chance(i + 3)) + aptitude_chance(i * 5 + 3), n = floorf(turn), age = turn - n, a = (aptitude_chance(n * 7 + i + 3) - .5f) * 2.4f;
        look_dot(at.x + sinf(a) * r * .9f + sinf(age * 7 + i) * 2, at.y - cosf(a) * r * .8f - age * 25, (.8f + .9f * aptitude_chance(n + i)) * (1 - .4f * age), look_power(4) * sinf(age * SDL_PI_F) * .85f);
    }
    SDL_SetTextureBlendMode(look_sheet, SDL_BLENDMODE_BLEND);
}

/* Draws the case of the sheet. playing: a hero in the game, with one key to close beside the black field. */
static void draw_aptitude_case(int64_t obj, SDL_FRect box, bool playing)
{
    look_update(obj);
    if (look_coats[0] && !look_worn) look_wear();
    game_case(box);
    if (!look_worn) return;
    /* in the middle between the panel and the key; a lesson needs the place for the key itself */
    const float s = box.w / 818, top = box.y + 398 * s, key = box.y + box.h - 23 - 54;
    const bool lesson = tutorial_note_height > 0 && key + 54 > canvas_h - tutorial_note_height - 13;
    look_engine = (SDL_FRect) { box.x + box.w - 30 - 99, (top + key) / 2, LOOK_PIXEL, playing && !lesson ? LOOK_PIXEL : 0 };
    look_scale = (SDL_FRect) { 0 };
    look_box = box;
    look_case(box);
}

/* Light on the frame of a key alone: none falls on its sign or its word. */
static void look_rim(int owner, SDL_FRect at, SDL_FRect r, float wide)
{
    const SDL_FRect rim[] = { { r.x, r.y, r.w, wide }, { r.x, r.y + r.h - wide, r.w, wide }, { r.x, r.y + wide, wide, r.h - 2 * wide }, { r.x + r.w - wide, r.y + wide, wide, r.h - 2 * wide } };
    for (int i = 0; i < 4 && at.h > 0; i++) look_rows(owner, LOOK_LIT, at, &rim[i]);
}

static void draw_aptitude_end(void)
{
    if (!look_worn) return;
    /* the key of the schemes lies over the scale, and the one to close under the engine */
    const float s = look_box.w / 818;
    look_rim(HERO_SCALE, look_scale, (SDL_FRect) { look_box.x + 762 * s, look_box.y + 29 * s, 34 * s, 34 * s }, 4 * s);
    look_rim(LOOK_ENGINE, look_engine, (SDL_FRect) { look_box.x + look_box.w - 30 - 198, look_box.y + look_box.h - 23 - 54, 198, 54 }, 7);
    look_wear();
}

/* ---- on the pieces ---- */

/* Roots lie behind the skills, and the wheels are gone. */
static bool aptitude_rooted(void) { return look_worn && look_value > 0 && look_power(3) > 0; }

/* Blue mist behind the upper number of the scale. at is the scale, as in look_rows(). */
static void look_mist(SDL_FRect at)
{
    const float unit = LOOK_SHEET, power = look_power(1), now = look_seconds();
    /* the glass is 29 x 18 units at 755.5, 67, and its rim is one; the scale begins at 743, 66 */
    const SDL_FRect glass = { at.x + 14.5f * unit * at.w, at.y + 2 * unit * at.h, 25 * unit * at.w, 16 * unit * at.h };
    if (power <= 0) return;
    const float cut = 100 * glass.h / (1.35f * glass.w), from = 50 - cut / 2;
    SDL_FRect film = look_find(LOOK_SPHERE);
    for (int i = 0; i < 2; i++) {
        const float when = now * 7;
        const int n = ((int)when + i) % 96;
        const SDL_FRect src = { film.x + n % 16 * 102 + 1 + 13, film.y + n / 16 * 102 + 1 + from, 74, cut };
        aptitude_draw_from(look_sheet, src, glass, 1, .62f * power * (i ? when - (int)when : 1));
    }
    const float w = .96f * glass.w, h = 1.3f * glass.h;
    SDL_FRect dark = { glass.x + (glass.w - w) / 2, glass.y + (glass.h - h) / 2, w, h }, part, src = look_find(LOOK_DARK);
    SDL_GetRectIntersectionFloat(&dark, &glass, &part);
    src = (SDL_FRect) { src.x, src.y + (part.y - dark.y) / h * src.h, src.w, part.h / h * src.h };
    aptitude_draw_from(look_sheet, src, part, 1, power);
}

/* Called when a piece of the sheet has been laid, before its letters. rect is where it lies. */
static void aptitude_on_piece(int piece, SDL_FRect rect)
{
    if (!look_worn) return;
    const bool works = piece >= HERO_WORKS0 && piece <= HERO_WORKS3;
    if (!works && piece != HERO_SCALE && piece != HERO_PANEL && piece != HERO_NAMES && piece != HERO_TABLE && piece != HERO_WORDS) return;
    const GamePiece* p = &game_hero[piece];
    const float x = p->edge * rect.w / p->w, y = p->edge * rect.h / p->h;
    const SDL_FRect whole = menu_pixels(rect.x - x, rect.y - y, rect.x + rect.w + x, rect.y + rect.h + y);
    SDL_FRect at = { 0, 0, whole.w / (p->w + 2 * p->edge), whole.h / (p->h + 2 * p->edge) };
    at.x = whole.x + p->edge * at.w;
    at.y = whole.y + p->edge * at.h;
    if (piece == HERO_WORDS) {
        /* couplings on the rim of the black field, each between two of those on the frame above it */
        static const float places[] = { .24f, .5f, .76f };
        if (look_engine.h > 0) look_rows(LOOK_ENGINE, LOOK_LIT, look_engine, &rect);
        for (int i = 0; i < 6; i++)
            look_rows(LOOK_COUPLING + i / 3, LOOK_LAID, (SDL_FRect) { rect.x + rect.w * places[i % 3], i / 3 ? rect.y + rect.h : rect.y, LOOK_PIXEL, LOOK_PIXEL }, NULL);
        return;
    }
    if (!works) look_rows(piece, LOOK_LAID, at, NULL);
    if (works && aptitude_rooted()) {
        for (int i = 0; i < 2; i++) {
            const float* ball = LOOK_ROOT_BALLS[piece - HERO_WORKS0][i];
            look_ball(false, at.x + (5.09f + ball[0] * LOOK_SHEET) * at.w, at.y + (5.09f + ball[1] * LOOK_SHEET) * at.h, ball[2] * .77f * LOOK_SHEET * at.w, piece * 17 + i * 41, 3);
        }
    }
    look_rows(piece, LOOK_ABOVE, at, NULL);
    if (piece == HERO_SCALE) {
        look_scale = at;
        if (look_value > 0) look_mist(at);
    }
    look_rows(piece, LOOK_LIT, at, &look_box);
    if (piece == HERO_SCALE) look_engine_draw();
    if (works || piece == HERO_PANEL) {
        /* the lamp beside the panel and the large ball under it shine on it too, and on the frames of the skills */
        if (look_scale.h > 0) look_rows(works ? LOOK_LAMP_FRAME : HERO_SCALE, LOOK_LIT, look_scale, &rect);
        if (look_engine.h > 0) look_rows(works ? LOOK_ENGINE_FRAME : LOOK_ENGINE, LOOK_LIT, look_engine, &rect);
    }
}
