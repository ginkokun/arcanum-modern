/* Whoever is pointed at in a fight, in the painted panel: the cast-iron target with the chance and
 * the signs of whatever lowers it, the name, the gauges and the four aims. When nobody is pointed
 * at, whoever acts stands here. Nothing here is drawn without world_sheet. */

/* The target fills the window from edge to edge, so all of it begins a little above the former text. */
static const float COMBAT_TARGET_RISE = 1.65f;

/* At a larger size of text every line is as large as it was in the former panel, whose four rows were 24 high. */
static float combat_target_letters(float size)
{
    return text_scale > 100 ? fmaxf(size, fminf(30.2f, fonts[0].size)) : size;
}

/* The same for the places: 0 as drawn, 1 where the lines stand as far apart as large letters need. */
static float combat_target_spread(void)
{
    return fminf(1, (combat_target_letters(19.3f) - 19.3f) / 10.9f);
}

/* One line that ends before the edge. Long ones get smaller letters, down to a size that can still be read. */
static void combat_target_line(const char* text, float x, float baseline, float width, float size, SDL_Color color)
{
    float wide = combat_scale_width(0, text, size), least = fminf(size, fonts[0].size * COMBAT_TEXT_LEAST);
    if (wide > width) size = fmaxf(least, size * width / wide);
    combat_scale_word(0, text, x, baseline, width + .5f, size, color);
}

/* Where the light of a sign lies in its picture. Those of the game bring a black field of their own. */
static SDL_FRect combat_sign_ink(int number, tig_art_id_t id)
{
    static int known[8];
    static SDL_FRect inks[8];
    int i = 0;
    while (i < 7 && known[i] && known[i] != number) i++;
    if (known[i] == number) return inks[i];
    TigArtFrameData size = { 0 };
    Uint32* pixels = art_pixels(id, &size);
    if (!pixels) return (SDL_FRect) { 0 };
    int left = size.width, top = size.height, right = 0, bottom = 0;
    for (int y = 0; y < size.height; y++) for (int x = 0; x < size.width; x++) {
        Uint32 p = pixels[y * size.width + x];
        if (!(p >> 24) || (p & 0xC0C0C0) == 0) continue;
        left = SDL_min(left, x);
        top = SDL_min(top, y);
        right = SDL_max(right, x + 1);
        bottom = SDL_max(bottom, y + 1);
    }
    free(pixels);
    known[i] = number;
    inks[i] = right > left ? (SDL_FRect) { left, top, right - left, bottom - top } : (SDL_FRect) { 0, 0, size.width, size.height };
    return inks[i];
}

/* A sign of the game in its seat on the rim: as large as the round seat allows. */
static void draw_combat_sign(int number, float x, float y)
{
    const float across = 21;
    world_piece(PANEL_TARGET_SEAT, (SDL_FRect) { x - 13, y - 13, 26, 26 });
    tig_art_id_t id;
    if (tig_art_interface_id_create(number, 0, 0, 0, &id) != TIG_OK) return;
    SDL_FRect ink = combat_sign_ink(number, id);
    ArtTexture* art = art_get(id);
    if (!art || !art->texture) return;
    if (ink.w <= 0) ink = (SDL_FRect) { 0, 0, art->width, art->height };
    float scale = across / sqrtf(ink.w * ink.w + ink.h * ink.h);
    SDL_FRect at = { x - ink.w * scale / 2, y - ink.h * scale / 2, ink.w * scale, ink.h * scale };
    SDL_BlendMode blend;
    SDL_GetTextureBlendMode(art->texture, &blend);
    SDL_SetTextureBlendMode(art->texture, SDL_BLENDMODE_ADD);
    SDL_RenderTexture(renderer, art->texture, &ink, &at);
    SDL_SetTextureBlendMode(art->texture, blend);
}

/* The target, 96 units wide. Returns the sign under the pointer, -1 for the target itself and -2 for none. */
static int draw_combat_target(const struct ModernHit* hit, float x, float y)
{
    /* Two low at the sides, two at the bottom, then up along the rim. */
    const float turn[8] = { 2.55f, .59f, 1.99f, 1.15f, 3.3f, -.16f, 4, -.86f };
    SDL_FRect r = { x, y, 96, 96 };
    float mx = x + 48, my = y + 48, nearest = 1e6f;
    bool pointing = !modern_gamepad_pointer_parked();
    int hovered = pointing && inside(r, mouse_x, mouse_y) ? -1 : -2;
    char text[16];
    snprintf(text, sizeof(text), "%d%%", hit->chance);
    world_piece(PANEL_TARGET, r);
    /* Larger letters may reach the rim while no sign sits at the sides. */
    float size = fmaxf(33.3f, 27.4f * text_scale / 100), wide = combat_scale_width(3, text, size);
    float most = text_scale > 100 && hit->count <= 4 ? 76 : 59.5f;
    if (wide > most) size *= most / wide, wide = most;
    combat_scale_word(3, text, mx - wide / 2, my + fmaxf(8.2f, 8.2f * size / 33.3f), wide + 1, size, GAME_CHOSEN);
    for (int i = 0; i < hit->count && i < 8; i++) {
        float at = mx + cosf(turn[i]) * 42.2f, on = my + sinf(turn[i]) * 42.2f, away = hypotf(mouse_x - at, mouse_y - on);
        draw_combat_sign(hit->penalties[i].icon, at, on);
        /* A sign answers on more than its seat; where two would, the nearer one does. */
        if (pointing && away < nearest && inside((SDL_FRect) { at - 16, on - 13, 32, 26 }, mouse_x, mouse_y)) hovered = i, nearest = away;
    }
    return hovered;
}

/* Gauges with the same room for their figures, side by side or one under the other. */
static void draw_combat_gauges(const ModernDetails* details, float x, float y, float width, bool below)
{
    const SDL_Color colors[3] = { { 232, 112, 95, 255 }, { 143, 176, 238, 255 }, { 139, 196, 118, 255 } };
    float size = combat_target_letters(19.9f), each = below ? width : (width - 18) / 2, room = 39;
    for (int i = 0; i < details->bar_count; i++) {
        int line = details->bar_lines[i];
        if (line >= 0 && line < details->count) room = fmaxf(room, ceilf(combat_scale_width(0, game_text(details->lines[line]), size)));
    }
    room = fminf(room, each * .48f);
    for (int i = 0; i < details->bar_count; i++) {
        int kind = SDL_clamp(details->bar_kinds[i], 0, 2), line = details->bar_lines[i];
        if (line < 0 || line >= details->count) continue;
        float left = below ? x : x + i * (each + 18), middle = below ? y + i * (22 + 2 * combat_target_spread()) : y;
        bottom_hover_gauge((SDL_FRect) { left + .2f, middle - 4.5f, each - room - 7, 9 }, kind, fmaxf(0, fminf(1, details->bar_values[i] / 100.0f)), colors[kind]);
        const char* value = game_text(details->lines[line]);
        float wide = combat_scale_width(0, value, size), fit = fminf(1, room / fmaxf(1, wide));
        combat_scale_word(0, value, left + each - room, middle + 5.2f * size * fit / 19.9f, room + 1, size * fit, colors[kind]);
    }
}

/* The four aims are keys on one rail. All share the largest letters that fit. */
static void draw_combat_aims(const struct ModernHit* hit, SDL_FRect r)
{
    bool ready = combat_input_ready(combat_input_actor());
    char text[4][128];
    float ink[4], all = 0, room = r.w - 9, x = r.x;
    combat_aim_rect = r;
    for (int i = 0; i < 4; i++) {
        combat_aim_label(i, text[i], sizeof(text[i]));
        ink[i] = button_text_bounds(BUTTON_FONT, text[i]).w;
        all += ink[i];
    }
    /* They follow the size of the buttons, and that of the text when it is larger. */
    float most = fonts[0].size / fmaxf(1, fonts[BUTTON_FONT].size);
    if (text_scale <= 100 && most <= 1) most = .985f;
    float letters = fminf(fmaxf(most, .985f), (room - 4 * COMBAT_SIDE_AIR) / fmaxf(1, all)), even = (room - .6f * all * letters) / 4;
    bool tight = false;
    for (int i = 0; i < 4; i++) if (even + .6f * ink[i] * letters < ink[i] * letters + COMBAT_SIDE_AIR) tight = true;
    float air = (room - all * letters) / 4;
    world_rail(r);
    for (int i = 0; i < 4; i++) {
        SDL_FRect key = { x, r.y, tight ? ink[i] * letters + air : even + .6f * ink[i] * letters, r.h };
        combat_row_key(key, COMBAT_AIM_ACTION + i, text[i], hit->location == i, ready, letters);
        x += key.w + 3;
        if (i < 3) world_piece(PANEL_POST, (SDL_FRect) { x - 3, r.y + 1.75f, 3, 26.5f });
    }
}

static void draw_combat_frame(SDL_FRect face)
{
    world_piece(PANEL_EYE, (SDL_FRect) { face.x - 2.2f, face.y - 2.2f, face.w + 4.4f, face.h + 4.4f });
}

static void draw_combat_painted(const ModernDetails* details, const char* reason, SDL_FRect r)
{
    const struct ModernHit* hit = &details->hit;
    SDL_FRect frame = combat_points_rect(); /* Explanations stand on it. */
    r.y -= COMBAT_TARGET_RISE;
    float x = r.x, width = r.w, size = combat_target_letters(19.3f), spread = combat_target_spread();
    int hovered = -2;
    if (hit->shown) {
        hovered = draw_combat_target(hit, r.x + 1, r.y + 1);
        x += 112;
        width -= 112;
    } else if (details->portrait >= 0 || details->icon >= 0) {
        SDL_FRect face = { r.x + 2.3f, r.y + 12, 52, 68 };
        if (details->portrait >= 0) {
            draw_combat_frame(face);
            portrait_laid(details->portrait, face, true);
        } else draw_art(details->icon, face, true);
        x += 70;
        width -= 70;
    }
    char description[sizeof(details->lines) + 128] = "";
    if (!reason) hover_description(details, "   ·   ", description, sizeof(description));
    const char* facts = game_text(description);
    if (reason || (details->bar_count && !strchr(facts, '\n') && button_text_bounds(0, facts).w * COMBAT_TEXT_LEAST <= width)) {
        combat_target_line(game_text(details->title), x, r.y + 18 - 1.5f * spread, width, combat_target_letters(22.6f), GAME_CHOSEN);
        combat_target_line(reason ? reason : facts, x, r.y + 38 + 2 * spread, width, size, reason ? GAME_BAD : GAME_QUIET);
    } else {
        /* Items and long descriptions fill their rows and cycle, like everywhere else. */
        float row = details->bar_count ? 24 : r.h / 4, k = fminf(1, row / text_line_height()), sx, sy;
        SDL_GetRenderScale(renderer, &sx, &sy);
        SDL_SetRenderScale(renderer, sx * k, sy * k);
        draw_panel_text(details, (SDL_FRect) { x / k, r.y / k, width / k, (details->bar_count ? 2 : 4) * row / k }, row / k);
        SDL_SetRenderScale(renderer, sx, sy);
    }
    draw_combat_gauges(details, x, r.y + (hit->shown ? 52 + 4.5f * spread : 57 + 6 * spread), width, !hit->shown);
    if (!hit->shown) return;
    if (hit->aims) draw_combat_aims(hit, (SDL_FRect) { x, r.y + 66 + 2.5f * spread, width, 30 });
    if (hovered > -2) draw_hit_hint(hit, hovered, frame);
}

/* Whoever the panel returns to when nobody is pointed at. */
static void draw_combat_painted_actor(int64_t actor, const char* status, bool refused, SDL_FRect r)
{
    r.y -= COMBAT_TARGET_RISE;
    SDL_FRect face = { r.x + 2.3f, r.y + 12, 52, 68 };
    float spread = combat_target_spread();
    char name[1024];
    object_examine_display(actor, player_get_local_pc_obj(), name, sizeof(name));
    draw_combat_frame(face);
    tactical_portrait_framed(actor, face);
    combat_target_line(game_text(name), r.x + 70, r.y + 42 - 4 * spread, r.w - 70, combat_target_letters(24.5f), GAME_CHOSEN);
    combat_target_line(status, r.x + 70, r.y + 66 + 4 * spread, r.w - 70, combat_target_letters(21.2f), refused ? GAME_BAD : GAME_QUIET);
}
