/* What a fight lays over the world: the order of the fighters, the points of action and the
 * keys on the bottom panel, the log. Only pictures and their places. Who fights and what a
 * key does stays in modern_combat.inc. Nothing here is called without world_sheet. */

/* As much of a piece as its place is long: both ends, and the middle from its beginning.
 * The wood and the brass are cut, never drawn out. */
static void world_length(int piece, SDL_FRect rect, SDL_Color tint)
{
    const GamePiece* p = &world_pieces[piece];
    float scale = p->h / rect.h, edge = p->edge / scale, first = p->ends[0] / scale, last = p->ends[2] / scale;
    float from[3] = { p->x - p->edge, p->x + p->ends[0], p->x + p->w - p->ends[2] };
    float line[4] = { rect.x - edge, rect.x + first, rect.x + rect.w - last, rect.x + rect.w + edge };
    SDL_SetTextureColorMod(world_sheet, tint.r, tint.g, tint.b);
    SDL_SetTextureAlphaMod(world_sheet, tint.a);
    for (int i = 0; i < 3; i++) {
        float most = i == 1 ? p->w - p->ends[0] - p->ends[2] : p->w, size = fminf(most, (line[i + 1] - line[i]) * scale);
        if (size <= 0) continue;
        SDL_FRect src = { from[i], p->y - p->edge, size, p->h + 2 * p->edge };
        SDL_FRect dst = menu_pixels(line[i], rect.y - edge, line[i + 1], rect.y + rect.h + edge);
        SDL_RenderTexture(renderer, world_sheet, &src, &dst);
    }
    SDL_SetTextureColorMod(world_sheet, 255, 255, 255);
    SDL_SetTextureAlphaMod(world_sheet, 255);
}

/* One line whose letters stand on y. Returns how long it is; what was cut shows under the pointer. */
static float world_line(int font, const char* label, float x, float y, float width, float scale, bool right, SDL_Color color)
{
    char line[1024];
    SDL_utf8strlcpy(line, label, sizeof(line) - 4);
    float size = fonts[font].size * scale;
    bool cut = button_text_fit(font, line, width / scale);
    float length = button_text_bounds(font, line).w * scale;
    text_draw_scaled(font, line, right ? x + width - length : x, y - size, color, scale);
    if (cut && inside((SDL_FRect) { x, y - size, width, size * 1.3f }, mouse_x, mouse_y))
        SDL_strlcpy(button_overflow_hint, label, sizeof(button_overflow_hint));
    return length;
}

/* ---- the order of the fight ---- */

static void world_order(float x, const char* round)
{
    world_piece(PANEL_ORDER, (SDL_FRect) { x, 10, 930, 66 });
    world_number(0, round, (SDL_FRect) { x + 31.75f, 19.4f, 71.5f, 16.2f }, GAME_GOLD);
}

/* The place of one fighter, r as tactical_order_rect gives it. */
static void world_seat(SDL_FRect r, int action, bool chosen)
{
    bool wide = r.w > 100, hover = !pad_focus_shown() && inside(r, mouse_x, mouse_y);
    int on = wide ? PANEL_SEAT_WIDE_ON : PANEL_SEAT_ON;
    Uint8 shade = hover && pressed_action == action ? 170 : 255;
    world_part(chosen ? on : wide ? PANEL_SEAT_WIDE : PANEL_SEAT, r, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 255 });
    if (hover && !chosen) world_part(on, r, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 105 });
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { r, action, true };
}

static SDL_FRect world_seat_eye(SDL_FRect r)
{
    return r.w > 100 ? (SDL_FRect) { r.x + 6.17f, r.y + 6.17f, 30, 40.67f } : (SDL_FRect) { r.x + 5.5f, r.y + 6.17f, 29, 40.67f };
}

static void world_seat_name(SDL_FRect r, const char* name, bool chosen)
{
    bool wide = r.w > 100;
    float y = r.y + (wide ? 21.7f : 20) + fonts[0].size * .25f;
    text_compact(name, r.x + (wide ? 43.3f : 38), y - fonts[0].size, wide ? 101 : 32, false,
        chosen || inside(r, mouse_x, mouse_y) ? GAME_CHOSEN : GAME_TEXT);
}

/* Who still lives shows at least a trace of it. */
static void world_seat_health(SDL_FRect r, float health, bool ally)
{
    bool wide = r.w > 100;
    if (health > 0) world_piece(ally ? PANEL_TUBE_ALLY : PANEL_TUBE_FOE, (SDL_FRect) { r.x + (wide ? 44.1f : 38.7f),
        r.y + (wide ? 38.75f : 37.4f), fmaxf(2, (wide ? 100 : 30.6f) * fminf(1, health)), wide ? 5 : 4.4f });
}

/* Gold around those who may act now, two red lines around the target. */
static void world_seat_light(SDL_FRect r, bool may_act, bool target)
{
    bool wide = r.w > 100;
    SDL_FRect around = { r.x - 5, r.y - 5, r.w + 10, r.h + 10 };
    if (may_act) world_piece(wide ? PANEL_SEAT_CAN_WIDE : PANEL_SEAT_CAN, around);
    if (target) world_piece(wide ? PANEL_SEAT_AIM_WIDE : PANEL_SEAT_AIM, around);
}

/* ---- the keys: each one lies on a rail of brass and answers over the whole height of its place ---- */

/* row is the place of all keys that lie on this rail. */
static void world_rail(SDL_FRect row)
{
    world_length(PANEL_RAIL, (SDL_FRect) { row.x - 2.65f, row.y + row.h / 2 - 15.75f, row.w + 5.3f, 31.5f }, WORLD_LIGHT);
}

/* Between two keys, in the gap of three units. */
static void world_post(float x, SDL_FRect row)
{
    world_piece(PANEL_POST, (SDL_FRect) { x, row.y + row.h / 2 - 13.25f, 3, 26.5f });
}

static void world_slat(SDL_FRect r, int action, const char* label, bool chosen, bool available)
{
    /* The picture whose length is nearest. */
    int length = r.w < 62 ? 0 : r.w < 92 ? 1 : r.w < 136 ? 2 : r.w < 199 ? 3 : 4;
    bool hover = available && !pad_focus_shown() && inside(r, mouse_x, mouse_y);
    Uint8 shade = !available ? WORLD_DIM : hover && pressed_action == action ? 170 : 255;
    SDL_FRect face = { r.x, r.y + r.h / 2 - 11.7f, r.w, 23.4f };
    SDL_Color color = chosen ? GAME_CHOSEN : game_control_color(false, hover, available);
    world_part((chosen ? PANEL_SLAT_ON_0 : PANEL_SLAT_0) + length, face, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 255 });
    if (hover && !chosen) world_part(PANEL_SLAT_ON_0 + length, face, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 150 });
    /* The turn may be ended: the key waits in a thread of light. */
    if (action == 1100 && available) {
        world_length(PANEL_KEY_LIGHT, face, WORLD_LIGHT);
        if (!hover) color = (SDL_Color) { 255, 227, 168, 255 };
    }
    /* A label is cut at whole units: between two of them large letters would lose their tails. */
    float top = floorf(r.y + 3), low = ceilf(r.y + r.h - 3);
    button_label(BUTTON_FONT, label, (SDL_FRect) { r.x + 3.5f, top, r.w - 7, low - top }, true, color);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { r, action, available };
}

/* ---- the points of action ---- */

/* So many cells: first those that stay, then up to left those the order under the pointer
 * would cost, then the spent ones. */
static void world_points(float x, float y, int cells, int stay, int left)
{
    float pitch = 378.8f / cells;
    SDL_FRect glass = { x + 3.9f, y + 3.3f, 381, 8.1f };
    world_piece(PANEL_POINTS, (SDL_FRect) { x, y, 386, 14.5f });
    for (int i = 0; i < cells; i++) {
        world_part(i < stay ? PANEL_POINTS_LEFT : i < left ? PANEL_POINTS_SPENT : PANEL_POINTS_NONE, glass,
            i * pitch / 381, 0, ((i + 1) * pitch - 2.83f) / 381, 1, WORLD_LIGHT);
    }
}

/* ---- what only tells something ---- */

/* The thread of a slip in the colour of what the slip says. */
static void world_thread(SDL_FRect r, SDL_Color color)
{
    world_part(PANEL_THREAD_STATE, r, 0, 0, 1, 1, color);
}

/* One entry of the log in its row, the middle line of it in the middle. Two lines at any
 * size of the letters; a third one where it still fits. */
static void world_entry(const char* text, SDL_FRect row, SDL_Color color)
{
    float size = fonts[1].size;
    int lines = text_paragraph(1, size, text, (SDL_FRect) { 0, 0, row.w, 0 }, 0, color, false);
    lines = SDL_max(1, SDL_min(lines, (int)(row.h / size)));
    float step = fminf(text_line_height() * .77f, row.h / lines);
    /* A letter stands three quarters of its size above its line. */
    text_paragraph(1, step, text, (SDL_FRect) { row.x, row.y + (row.h - lines * step) / 2, row.w, lines * step + .01f }, 0, color, false);
}
