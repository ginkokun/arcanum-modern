/* The points of whoever acts, as a thermometer that lies on the board above the quick slots, and
 * the keys of a fight beside it. Nothing here is drawn without world_sheet. */

/* What an order leaves of the points, as the engine will spend them. */
typedef struct CombatSpending {
    int left, taken, missing;
    bool none; /* nothing will be spent */
} CombatSpending;

/* An attack or a spell that cannot be paid is refused as a whole. A walk, and the way to a thing,
 * is paid tile by tile, and who cannot pay for the next tile stops and keeps the rest. Who has
 * reached the thing and cannot pay for it loses what was left. Fatigue pays one step more than the
 * points do, for the player's own character only. */
static CombatSpending combat_spending(const ModernCombatPreview* p, int points, bool refused, bool fatigue)
{
    CombatSpending result = { points, 0, 0, true };
    if (refused || p->cost <= 0) return result;
    result.none = false;
    if (p->cost <= points) result.left = points - p->cost;
    else if (p->affordable || (p->kind == 3 && (p->count - 1) * p->step_cost <= points)) result.left = 0;
    else if (p->kind == 0 || p->kind == 3) result.left = fatigue || p->step_cost < 1 ? 0 : points % p->step_cost;
    else result.none = true;
    result.taken = points - result.left;
    result.missing = SDL_max(0, p->cost - points);
    return result;
}

/* Two marks that meet, one of the plate and one of the liquid, lie on the same pixel. */
static float combat_scale_pixel(float value)
{
    return roundf(value * density) / density;
}

static void combat_scale_mark(float x, float top, float bottom, float width)
{
    float one = 1 / density, left = combat_scale_pixel(x), y = combat_scale_pixel(top), wide = fmaxf(one, combat_scale_pixel(width));
    fill((SDL_FRect) { left, y, wide, combat_scale_pixel(bottom) - y }, (SDL_Color) { 18, 10, 6, 240 });
    fill((SDL_FRect) { left + wide, y, one, combat_scale_pixel(bottom) - y }, (SDL_Color) { 255, 232, 180, 45 });
}

/* One mark for every point and a figure for every five, or a mark for every five and a figure for
 * every ten when there are more than forty. The scale is as long as the points of a whole turn and
 * never longer: the printed price says what lies beyond it. */
static void draw_combat_scale(float x, float y, CombatSpending spending, int points, int maximum, bool mine)
{
    const float width = 230;
    int whole = SDL_max(1, SDL_max(maximum, points)), every = whole > 40 ? 5 : 1, figures = whole > 40 ? 10 : 5;
    float step = width / whole, from = (float)points / whole;
    SDL_FRect plate = { x - 11, y, 252, 31 }, tube = { x, y + 2.2f, width, 11.8f };
    world_piece(PANEL_SCALE, plate);
    if (mine) {
        float left = (float)spending.left / whole;
        world_part(PANEL_SCALE_STAYS, tube, 0, 0, left, 1, WORLD_LIGHT);
        world_part(PANEL_SCALE_TAKEN, tube, left, 0, from, 1, WORLD_LIGHT);
        world_part(PANEL_SCALE_MISSING, (SDL_FRect) { tube.x, tube.y, width, 15.4f }, from, 0,
            fminf(1, (float)(points + spending.missing) / whole), 1, WORLD_LIGHT);
    } else {
        world_part(PANEL_SCALE_WAITS, tube, 0, 0, from, 1, WORLD_LIGHT);
        if (points > 0 && points < whole) world_piece(PANEL_SCALE_BRIM, (SDL_FRect) { x + points * step - 2, tube.y, 3, tube.h });
    }
    world_piece(PANEL_SCALE_GLASS, (SDL_FRect) { plate.x, y, plate.w, 17 });
    for (int i = every; i <= whole; i += every) {
        bool figure = i % figures == 0;
        float at = x + i * step;
        if (figure) {
            char text[16];
            float scale = 18.2f / fonts[0].size, wide;
            snprintf(text, sizeof(text), "%d", i);
            wide = button_text_bounds(0, text).w * scale;
            world_piece(PANEL_SCALE_RUBBED, (SDL_FRect) { at - (i < 10 ? 6.5f : 10), y + 18.5f, i < 10 ? 13 : 20, 11.5f });
            text_draw_scaled(0, text, at - wide / 2 + .7f, y + 30.2f - 18.2f, (SDL_Color) { 255, 232, 180, 97 }, scale);
            /* Engraved figures are bolder than printed ones. */
            text_draw_scaled(0, text, at - wide / 2 - .25f, y + 29.2f - 18.2f, (SDL_Color) { 16, 8, 4, 255 }, scale);
            text_draw_scaled(0, text, at - wide / 2 + .25f, y + 29.2f - 18.2f, (SDL_Color) { 16, 8, 4, 255 }, scale);
        }
        combat_scale_mark(at, y + 14.8f, y + (figure ? 18.9f : 17.6f), figure ? 1.1f : .84f);
    }
    if (!mine) return;
    /* The index stands on what stays. */
    float at = combat_scale_pixel(x + spending.left * step) + .5f / density;
    if (spending.left > 0 && spending.left < whole) world_piece(PANEL_SCALE_INDEX, (SDL_FRect) { at - 1.5f, y + 1, 3, 14 });
    world_piece(PANEL_SCALE_POINT, (SDL_FRect) { at - 3.3f, y + 14.1f, 6.6f, 4.6f });
}

/* The board of the order of turns, shorter and with two pointed ends. Its wood has no seats here. */
static void world_strip(SDL_FRect rect)
{
    const GamePiece* p = &world_pieces[PANEL_ORDER];
    const float scale = p->h / rect.h, edge = 18, end = 86, tip = end / scale, out = edge / scale;
    float top = rect.y - out, bottom = rect.y + rect.h + out, high = p->h + 2 * edge;
    SDL_FRect wood = { p->x + 260, p->y - edge, 1480, high }, point = { p->x + p->w - end, p->y - edge, end + edge, high };
    SDL_FRect middle = menu_pixels(rect.x + tip, top, rect.x + rect.w - tip, bottom);
    SDL_FRect left = menu_pixels(rect.x - out, top, rect.x + tip, bottom), right = menu_pixels(rect.x + rect.w - tip, top, rect.x + rect.w + out, bottom);
    SDL_RenderTexture(renderer, world_sheet, &wood, &middle);
    SDL_RenderTextureRotated(renderer, world_sheet, &point, &left, 0, NULL, SDL_FLIP_HORIZONTAL);
    SDL_RenderTexture(renderer, world_sheet, &point, &right);
}

/* ---- the keys ---- */

typedef struct CombatKeys {
    SDL_FRect end, allies, mode;
    bool named; /* there is room for the key that ends the turn */
} CombatKeys;

static const char* combat_end_key(void)
{
    return gamepad.active ? "L3" : key_binding[KB_END] ? key_name(KB_END) : "";
}

/* The two keys beside the board have letters a little smaller than the one on it. */
static const float COMBAT_SIDE_LETTERS = .92f;

/* Each is as long as its words, and both words of a key count, so that a click moves nothing. */
static CombatKeys combat_keys(void)
{
    SDL_FRect bar = combat_points_rect();
    CombatKeys keys = { 0 };
    if (bar.w <= 0) return keys;
    char text[160];
    const char* key = combat_end_key();
    const float air = 14, most = 128;
    snprintf(text, sizeof(text), "%s [%s]", tactical_text(TC_END), key);
    float wide = button_text_bounds(BUTTON_FONT, text).w + air;
    keys.named = *key && wide <= most;
    if (!keys.named) wide = button_text_bounds(BUTTON_FONT, tactical_text(TC_END)).w + air;
    wide = SDL_clamp(wide, 110, most);
    keys.end = (SDL_FRect) { bar.x + 606 - wide, bar.y + 4, wide, 30 };
    float allies = fmaxf(button_text_bounds(BUTTON_FONT, combat_allies_text(true)).w, button_text_bounds(BUTTON_FONT, combat_allies_text(false)).w) * COMBAT_SIDE_LETTERS + 9;
    float mode = button_text_bounds(BUTTON_FONT, combat_mode_text(0)).w * COMBAT_SIDE_LETTERS + 9, x = bar.x + bar.w + 10, room = canvas_w - 6 - x - 3;
    allies = fmaxf(82, allies);
    mode = fmaxf(73, mode);
    if (allies + mode > room) {
        /* The longer one gives way. */
        if (allies > mode) allies = fmaxf(room / 2, room - mode);
        else mode = fmaxf(room / 2, room - allies);
        if (allies + mode > room) allies = mode = room / 2;
    }
    keys.allies = (SDL_FRect) { x, bar.y + 4, allies, 30 };
    keys.mode = (SDL_FRect) { x + allies + 3, bar.y + 4, mode, 30 };
    return keys;
}

/* From the board to the end of the keys, and down to the panel. */
static bool combat_keys_region(float x, float y)
{
    SDL_FRect bar = combat_points_rect();
    CombatKeys keys = combat_keys();
    return bar.w > 0 && inside((SDL_FRect) { bar.x, bar.y, keys.mode.x + keys.mode.w - bar.x, bar.h }, x, y);
}

/* Words too long for their key get smaller letters: they stay whole and in one line. */
static void combat_row_key(SDL_FRect r, int action, const char* label, bool available, float most)
{
    SDL_FRect ink = button_text_bounds(BUTTON_FONT, label), capital = button_text_bounds(BUTTON_FONT, "H");
    float scale = fminf(most, (r.w - 8.5f) / fmaxf(1, ink.w));
    SDL_Color color = world_slat_face(r, action, false, available);
    text_draw_scaled(BUTTON_FONT, label, r.x + (r.w - ink.w * scale) / 2 - ink.x * scale, r.y + (r.h - capital.h * scale) / 2 - capital.y * scale, color, scale);
}

static void draw_combat_keys(void)
{
    CombatKeys keys = combat_keys();
    bool available = !tig_net_is_active(), ai = combat_companion_ai_get(), pending = combat_companion_ai_pending();
    SDL_FRect row = keys.allies;
    row.w = keys.mode.x + keys.mode.w - row.x;
    world_rail(row);
    combat_row_key(keys.allies, 1109, combat_allies_text(ai), available, COMBAT_SIDE_LETTERS);
    world_piece(PANEL_POST, (SDL_FRect) { keys.allies.x + keys.allies.w, row.y + 1.75f, 3, 26.5f });
    combat_row_key(keys.mode, 1112, combat_mode_text(0), available && intgame_mode_get() != INTGAME_MODE_DIALOG, COMBAT_SIDE_LETTERS);
    if (pending) {
        /* The choice waits for the action in progress. */
        float x = keys.allies.x + keys.allies.w - 5, y = keys.allies.y + 6;
        ellipse(x, y, 5, 5, (SDL_Color) { 20, 14, 8, 255 });
        ellipse(x, y, 3.5f, 3.5f, GOLD);
    }
    combat_toggle_hints(keys.allies, keys.mode, ai, pending);
}

/* ---- the whole row ---- */

/* A word on the wood, with its shade. */
static float combat_scale_word(int font, const char* text, float x, float baseline, float width, float size, SDL_Color color)
{
    float scale = size / fonts[font].size;
    world_line(font, text, x + .8f, baseline + 1.1f, width, scale, false, (SDL_Color) { 0, 0, 0, 190 });
    return world_line(font, text, x, baseline, width, scale, false, color);
}

/* Words of one line that keep their proportion when they have to give way. */
static void combat_scale_words(const char* const* texts, const int* fonts_used, const float* sizes, const float* gaps, const SDL_Color* colors,
    int count, SDL_FRect place)
{
    float total = 0, large = SDL_clamp(text_scale / 100.0f, 1, 1.25f), air = 0;
    for (int i = 0; i < count; i++) {
        total += button_text_bounds(fonts_used[i], texts[i]).w * sizes[i] / fonts[fonts_used[i]].size;
        air += gaps[i];
    }
    if (total <= 0) return;
    float scale = fmaxf(.62f, fminf(large, (place.w - air) / total)), x = place.x;
    for (int i = 0; i < count; i++) {
        x += gaps[i];
        x += combat_scale_word(fonts_used[i], texts[i], x, place.y, place.x + place.w - x, sizes[i] * scale, colors[i]);
    }
}

static void draw_combat_row(int64_t actor, bool ready)
{
    SDL_FRect r = combat_points_rect();
    if (r.w <= 0) return;
    bool mine = combat_player_controls(actor), quoted = mine && combat_quoted(actor) && combat_cost_known(), refused = quoted && combat_refused();
    const ModernCombatPreview* p = &tactical_preview;
    int points = combat_action_points_get(), maximum = SDL_max(5, stat_level_get(actor, STAT_SPEED));
    CombatSpending spending = { points, 0, 0, true };
    if (quoted) spending = combat_spending(p, points, refused, player_is_local_pc_obj(actor) && critter_fatigue_current(actor) > 1);
    CombatKeys keys = combat_keys();
    char have[16], most[16], price[16], left[64];
    SDL_Color light = mine ? GAME_CHOSEN : GAME_QUIET;
    world_strip(r);
    world_piece(PANEL_EYE, (SDL_FRect) { r.x + 24.8f, r.y + 3.3f, 25.4f, 31.4f });
    tactical_portrait_framed(actor, (SDL_FRect) { r.x + 27, r.y + 5.5f, 21, 27 });
    snprintf(have, sizeof(have), "%d", points);
    snprintf(most, sizeof(most), "/ %d", maximum);
    combat_scale_words((const char*[]) { tactical_text(TC_AP), have, most }, (int[]) { 0, 3, 0 }, (float[]) { 19, 27, 19 }, (float[]) { 0, 2, 2.5f },
        (SDL_Color[]) { GAME_QUIET, light, GAME_QUIET }, 3, (SDL_FRect) { r.x + 55, r.y + 25.5f, 79, 0 });
    draw_combat_scale(r.x + 148, r.y + 3.5f, spending, points, maximum, mine);
    if (quoted && p->cost > 0) {
        bool over = !refused && p->cost > points;
        if (refused) snprintf(price, sizeof(price), "(%d)", p->cost);
        else snprintf(price, sizeof(price), "−%d", p->cost);
        snprintf(left, sizeof(left), tr("reste %d", "%d left"), spending.left);
        combat_scale_words((const char*[]) { price, left }, (int[]) { 2, 0 }, (float[]) { 24.5f, 19 }, (float[]) { 0, 7 },
            (SDL_Color[]) { refused ? GAME_QUIET : over ? GAME_BAD : GAME_GOLD, over ? GAME_BAD : GAME_TEXT }, spending.none ? 1 : 2,
            (SDL_FRect) { r.x + 399, r.y + 26, keys.end.x - r.x - 399 - 5, 0 });
    }
    char end[160];
    if (keys.named) snprintf(end, sizeof(end), "%s [%s]", tactical_text(TC_END), combat_end_key());
    else SDL_strlcpy(end, tactical_text(TC_END), sizeof(end));
    world_rail(keys.end);
    combat_row_key(keys.end, 1100, end, ready, 1);
    combat_end_turn_hint(keys.end);
    draw_combat_keys();
}
