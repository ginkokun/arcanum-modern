/* The inventory, trade and container windows on their walnut case. Included by
 * modern_panels.inc. Only the look and the places are here: what a control does is
 * the same with and without the pictures. */
enum { GAME_TRAY_RIM = 4, /* the brass around a field of cells */
    GAME_WOOD = 64, /* the free wood under the inventory */
    GAME_BESIDE = 68 }; /* and beside the quick slots, for two lines of a message */

static void inventory_stat_icon(int number, SDL_FRect rect);
static void inventory_value(SDL_FRect row, const char* label, const char* value, SDL_Color color);
static void draw_requirements(const ModernRequirements* req, SDL_FRect rect);

/* A thing lies on the wool: a tight shade under it and a softer one beside it, both to
 * the lower right. lift is how far the hand has raised it. */
static ArtDrawResult game_item(tig_art_id_t id, SDL_FRect rect, float lift)
{
    static const float away[] = { 5.4f, 4.2f, 3, 1.8f };
    static const Uint8 alpha[] = { 26, 38, 64, 120 };
    ArtTexture* art = art_get(id);
    if (art && art->texture) {
        SDL_SetTextureColorMod(art->texture, 0, 0, 0);
        for (int i = 0; i < SDL_arraysize(away); i++) {
            float step = away[i] * (1 + 2 * lift);
            SDL_SetTextureAlphaMod(art->texture, (Uint8)(alpha[i] * (1 - .35f * lift)));
            draw_art_id(id, (SDL_FRect) { rect.x + step, rect.y + step * 1.107f, rect.w, rect.h }, true);
        }
        SDL_SetTextureColorMod(art->texture, 255, 255, 255);
        SDL_SetTextureAlphaMod(art->texture, 255);
    }
    return draw_art_id(id, rect, true);
}

static ArtDrawResult inventory_item(tig_art_id_t id, SDL_FRect rect)
{
    return drawing_game_window ? game_item(id, rect, 0) : draw_art_id(id, rect, true);
}

static void inventory_item_light(SDL_FRect r)
{
    if (drawing_game_window) game_cell_light(r);
    else fill(r, (SDL_Color) { 150, 98, 30, 105 });
}

/* A field of cells: lines of chalk on the wool, one pixel wide at every size. */
static void inventory_cells(SDL_FRect r, int rows)
{
    float cell = r.w / 10;
    if (!drawing_game_window) {
        fill(r, (SDL_Color) { 3, 4, 5, 255 });
        outline(r, MUTED);
        for (int col = 1; col < 10; col++) fill((SDL_FRect) { r.x + col * cell, r.y, 1, r.h }, (SDL_Color) { 50, 52, 55, 255 });
        for (int row = 1; row < rows; row++) rule(r.x, r.y + row * cell, r.w, (SDL_Color) { 50, 52, 55, 255 });
        return;
    }
    const SDL_Color chalk = { 168, 148, 112, 62 };
    float thin = fmaxf(1, roundf(density)) / density;
    for (int col = 1; col < 10; col++) fill(menu_pixels(r.x + col * cell, r.y, r.x + col * cell + thin, r.y + r.h), chalk);
    for (int row = 1; row < rows; row++) fill(menu_pixels(r.x, r.y + row * cell, r.x + r.w, r.y + row * cell + thin), chalk);
}

/* The tray around a field, or around a list and its arrows. */
static void game_tray(SDL_FRect r)
{
    if (drawing_game_window) game_piece(PIECE_TRAY, (SDL_FRect) { r.x - GAME_TRAY_RIM, r.y - GAME_TRAY_RIM, r.w + 2 * GAME_TRAY_RIM, r.h + 2 * GAME_TRAY_RIM });
}

/* The case for what is worn. r is the square its nine places are counted in. */
static void game_doll(SDL_FRect r)
{
    float k = r.w / 621.6f; /* the drawing was made at 1920x1080 */
    game_piece(PIECE_DOLL, (SDL_FRect) { r.x - .7f * k, r.y - 5.1f * k, 622 * k, 634 * k });
}

/* An empty place shows a worn casting of what belongs there. */
static void game_casting(int slot, SDL_FRect r)
{
    static const int pieces[9] = { PIECE_HELM, PIECE_RING, PIECE_RING, PIECE_NECK, PIECE_SWORD, PIECE_SHIELD, PIECE_CUIRASS, PIECE_FIST, PIECE_BOOTS };
    static const float places[9][4] = { { 310.3f, 91.9f, 172, 184 }, { 472.3f, 57.9f, 80.6f, 80.6f }, { 546.3f, 57.9f, 80.6f, 80.6f },
        { 511.3f, 124.9f, 192, 116 }, { 104.3f, 292.9f, 203.8f, 301.8f }, { 515.3f, 286.9f, 207.4f, 311 }, { 310.3f, 292.9f, 257, 257 },
        { 121.3f, 90.9f, 124.8f, 178.9f }, { 311.3f, 516.9f, 228.9f, 236.7f } };
    float k = r.w / 621.6f, w = places[slot][2] * k, h = places[slot][3] * k;
    game_piece_tinted(pieces[slot], (SDL_FRect) { r.x + places[slot][0] * k - w / 2, r.y + places[slot][1] * k - h / 2, w, h }, (SDL_Color) { 255, 255, 255, 128 });
}

/* Whether the speed needs a line of its own, so that the level keeps its name or its letters. */
static bool game_load_splits(int64_t actor, float width)
{
    char label[256], speed[80];
    snprintf(label, sizeof(label), tr("%s : %s", "%s: %s"), game_text(modern_inventory_text(10)), game_text(critter_encumbrance_level_name(critter_encumbrance_level_get(actor))));
    float name = button_text_bounds(0, label).w;
    if (name > width) name = button_text_bounds(0, game_text(critter_encumbrance_level_name(critter_encumbrance_level_get(actor)))).w;
    snprintf(speed, sizeof(speed), "%s %d", game_text(stat_short_name(STAT_SPEED)), stat_level_get(actor, STAT_SPEED));
    return name + button_text_bounds(0, speed).w + 9 > width;
}

/* Whether the figures of the weight leave no room for its name beside them. */
static bool game_load_names(int64_t actor, float width)
{
    char value[80];
    snprintf(value, sizeof(value), "%d / %d", item_total_weight(actor), stat_level_get(actor, STAT_CARRY_WEIGHT));
    return button_text_bounds(0, game_text(modern_intgame_text(4))).w * fminf(1, 100.0f / text_scale) > width - ceilf(button_text_bounds(0, value).w) - 9;
}

/* Weight, a bar and the load's level, with the first line's middle at y. What finds no room
 * takes a line of its own: the name of the weight over the figures, the speed under the level. */
static void game_load(int64_t actor, float x, float y, float width, float pitch, bool named, bool split)
{
    int weight = item_total_weight(actor), capacity = stat_level_get(actor, STAT_CARRY_WEIGHT);
    int level = critter_encumbrance_level_get(actor);
    bool heavy = level >= ENCUMBRANCE_LEVEL_SIGNIFICANT;
    float line = game_line();
    char value[80], label[256];
    snprintf(value, sizeof(value), "%d / %d", weight, capacity);
    const char* name = game_text(modern_inventory_text(9));
    if (named) {
        button_label(0, name, (SDL_FRect) { x, y - line / 2, width, line }, false, GAME_QUIET);
        y += line;
    }
    /* "Weight" when there is no room for "Total weight". Large letters may make it smaller, but
     * no smaller than letters of 100 %; before a cut word the figures stand alone. */
    float room = width - ceilf(button_text_bounds(0, value).w) - 9;
    if (button_text_bounds(0, name).w > room) name = game_text(modern_intgame_text(4));
    if (button_text_bounds(0, name).w * fminf(1, 100.0f / text_scale) > room) {
        name = "";
        if (!named && inside((SDL_FRect) { x, y - line / 2, width, line }, mouse_x, mouse_y))
            SDL_strlcpy(button_overflow_hint, game_text(modern_inventory_text(9)), sizeof(button_overflow_hint));
    }
    /* Figures end where the bar ends. */
    inventory_value((SDL_FRect) { x, y - line / 2, width + 1.2f, line }, name, value, heavy ? GAME_BAD : GAME_TEXT);
    float ratio = capacity > 0 ? (float)weight / capacity : weight > 0 ? 1 : 0;
    game_gauge((SDL_FRect) { x, y + (pitch - 3.4f) / 2 - .5f, width, 3.4f }, ratio, heavy ? UI_RED : (SDL_Color) { 216, 180, 104, 255 });
    const char* level_name = game_text(critter_encumbrance_level_name(level));
    int speed = stat_level_get(actor, STAT_SPEED);
    snprintf(label, sizeof(label), tr("%s : %s", "%s: %s"), game_text(modern_inventory_text(10)), level_name);
    snprintf(value, sizeof(value), "%s %d", game_text(stat_name(STAT_SPEED)), speed);
    if (split) {
        if (button_text_bounds(0, value).w + 1 > width) snprintf(value, sizeof(value), "%s %d", game_text(stat_short_name(STAT_SPEED)), speed);
        button_label(0, button_text_bounds(0, label).w + 1 > width ? level_name : label, (SDL_FRect) { x, y + pitch - line / 2, width, line }, false, GAME_GOLD);
        button_label(0, value, (SDL_FRect) { x, y + pitch + line / 2, width, line }, false, GAME_GOLD);
        return;
    }
    if (button_text_bounds(0, label).w + button_text_bounds(0, value).w + 9 > width)
        snprintf(value, sizeof(value), "%s %d", game_text(stat_short_name(STAT_SPEED)), speed);
    const char* status = button_text_bounds(0, label).w + button_text_bounds(0, value).w + 9 <= width ? label : level_name;
    inventory_value((SDL_FRect) { x, y + pitch - line / 2, width + 1.2f, line }, status, value, GAME_GOLD);
}

/* A sign of the game with its figure to the right. */
static void game_coins(int64_t owner, SDL_FRect r)
{
    char value[24];
    snprintf(value, sizeof(value), "%d", item_gold_get(owner));
    float width = ceilf(button_text_bounds(1, value).w) + 2, side = 48;
    int64_t coin = sub_4685A0(BP_GOLD);
    button_label(1, value, (SDL_FRect) { r.x + r.w - width, r.y, width, r.h }, true, GAME_TEXT);
    if (coin) inventory_item(obj_field_int32_get(coin, OBJ_F_ITEM_INV_AID), (SDL_FRect) { r.x + r.w - width - 12 - side, r.y + (r.h - side) / 2, side, side });
}

/* Money and ammunition: the signs lie on the wood, the figures stand in one window. */
static void game_purse(int64_t pc, SDL_FRect r)
{
    static const int prototypes[] = { BP_GOLD, BP_ARROW, BP_BULLET, BP_BATTERY, BP_FUEL };
    const int count = SDL_arraysize(prototypes);
    char value[24];
    const float rim = 3.4f;
    float widest = 0, row = (r.h - 2 * rim) / count;
    for (int i = 0; i < count; i++) {
        snprintf(value, sizeof(value), "%d", i ? item_ammo_quantity_get(pc, i - 1) : item_gold_get(pc));
        widest = fmaxf(widest, button_text_bounds(1, value).w);
    }
    /* Large letters may leave the signs less room beside the counter than they had. They
     * then lie in it, each in the space that its own figure leaves. */
    bool tight = widest + 15 > r.w * .6f + 5;
    float width = tight ? r.w : fmaxf(widest + 15, r.w * .56f);
    SDL_FRect counter = { r.x + r.w - width, r.y, width, r.h };
    game_piece(PIECE_COUNTER, counter);
    for (int i = 0; i < count; i++) {
        float y = r.y + rim + i * row, side = fminf(50, fminf(row + 7, r.w - width + 5)), x = r.x + (r.w - width - 4 - side) / 2;
        int64_t proto = sub_4685A0(prototypes[i]);
        if (i) game_seam((SDL_FRect) { counter.x + 7, y - 1, width - 14, 2 });
        SDL_FRect figure = { counter.x + 5, y + 2, width - 10, row - 4 };
        snprintf(value, sizeof(value), "%d", i ? item_ammo_quantity_get(pc, i - 1) : item_gold_get(pc));
        if (tight) {
            float digits = button_text_bounds(1, value).w;
            side = SDL_clamp(r.w - digits - 11, 0, r.w * .4f);
            x = r.x + SDL_clamp(r.w - 8 - digits - side, 3, 5);
            figure.x = x + side;
            figure.w = r.x + r.w - 6.6f - figure.x;
        }
        if (proto && side > 12) inventory_item(obj_field_int32_get(proto, OBJ_F_ITEM_INV_AID), (SDL_FRect) { x, y + (row - side) / 2 + 1, side, side });
        button_label(1, value, figure, true, GAME_TEXT);
    }
}

/* Attack or defence. In the case both lie in the painted corners; beside an open bag
 * they are two rows of one window. */
static void game_total(SDL_FRect bounds, SDL_FRect stat, bool on_rack, int row, const char* value, int action)
{
    bool hover = inside(stat, mouse_x, mouse_y);
    SDL_Color color = hover ? GAME_NAME : GAME_TEXT;
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { stat, action, true };
    if (on_rack) {
        float k = bounds.w / 621.6f, side = 93 * k, y = bounds.y + 552 * k;
        int font = button_text_bounds(3, value).w < 54 * k ? 3 : 2;
        inventory_stat_icon(676 + row, (SDL_FRect) { bounds.x + (row ? 560.5f : 59.5f) * k - side / 2, y - side / 2, side, side });
        button_label(font, value, (SDL_FRect) { bounds.x + (row ? 499 : 121) * k - 40 * k, y - 25 + 2.5f * k, 80 * k, 50 }, true, color);
        return;
    }
    float end = stat.x + stat.w - 6.5f, wide = ceilf(button_text_bounds(2, value).w) + 2;
    SDL_FRect cloth = { stat.x + 5, stat.y + (row ? 1 : 5), SDL_clamp(end - wide - 2 - stat.x - 5, 24, 35), stat.h - 6 };
    if (!row) game_piece(PIECE_COUNTER, (SDL_FRect) { stat.x, stat.y, stat.w, stat.h * 2 });
    game_piece(row ? PIECE_BLUE : PIECE_RED, cloth);
    if (row) game_seam((SDL_FRect) { stat.x + 6, stat.y - 1, stat.w - 12, 2 });
    float side = fminf(32, cloth.w + 2), left = cloth.x + cloth.w + 2;
    int font = wide <= end - left ? 2 : 1;
    float width = ceilf(button_text_bounds(font, value).w) + 2;
    inventory_stat_icon(676 + row, (SDL_FRect) { cloth.x + (cloth.w - side) / 2, cloth.y + (cloth.h - side) / 2, side, side });
    left = fmaxf(left, end - 7 - width);
    button_label(font, value, (SDL_FRect) { left, stat.y, fminf(width, end - left), stat.h }, true, color);
}

/* Light on a total in a corner of the doll: on the quarter of a circle that is painted there,
 * in strips of whole pixels. stat is the place of the total in game_total(). */
static void game_corner_light(SDL_FRect stat, int row)
{
    const GamePiece* p = &game_pieces[PIECE_DOLL];
    float k = stat.w / 165, left = stat.x - (row ? 441.7f : 13.2f) * k, top = stat.y - 460.6f * k;
    float wide = p->w / (622 * k), high = p->h / (634 * k), bottom = stat.y + stat.h;
    SDL_BlendMode blend;
    SDL_GetTextureBlendMode(game_sheet, &blend);
    SDL_SetTextureBlendMode(game_sheet, SDL_BLENDMODE_ADD);
    SDL_SetTextureAlphaMod(game_sheet, 150);
    for (float y = stat.y; y < bottom - .5f; y += 3) {
        if (tutorial_note.h > 0 && y + 3 > tutorial_note.y) break; /* a lesson covers the rest */
        float up = bottom - y - 1.5f, reach = fminf(stat.w, sqrtf(171 * 171 * k * k - up * up)); /* it bulges a little */
        SDL_FRect dst = menu_pixels(row ? stat.x + stat.w - reach : stat.x, y, row ? stat.x + stat.w : stat.x + reach, fminf(bottom, y + 3));
        SDL_FRect src = { p->x + (dst.x - left) * wide, p->y + (dst.y - top) * high, dst.w * wide, dst.h * high };
        SDL_RenderTexture(renderer, game_sheet, &src, &dst);
    }
    SDL_SetTextureAlphaMod(game_sheet, 255);
    SDL_SetTextureBlendMode(game_sheet, blend);
}

/* The one or the other person of an exchange: who, their money and their load. The
 * place grows with the letters; the list below begins where it ends. */
static float game_coins_width(int64_t owner)
{
    char value[24];
    snprintf(value, sizeof(value), "%d", item_gold_get(owner));
    return ceilf(button_text_bounds(1, value).w) + 62;
}

/* The room for the name of the other party. A long name takes two lines. */
static float game_partner_name(const ModernInventory* inv, float width)
{
    if (inv->merchant) width -= game_coins_width(inv->target) + 6;
    return fonts[2].size * (button_text_bounds(2, actor_name(inv->target)).w <= width ? 1.1f : 2.1f);
}

/* The picture of the other party is a cell of the header: their brass is one frame. In an
 * exchange it is as large as it was. */
enum { GAME_FACE = 101 };
static float game_partner_face(float width, float height)
{
    return fminf(height, width * .23f + 7);
}

static float game_header_height(const ModernInventory* inv, float width, bool loaded)
{
    if (!loaded) return 82;
    float line = game_line(), load = line + fmaxf(27.5f, line + 7) + 7;
    float low = fmaxf(game_partner_face(width, GAME_FACE), fonts[2].size * 1.1f + load + 8);
    return fmaxf(low, game_partner_name(inv, width - game_partner_face(width, low) - 26) + load + 8);
}

/* The signs that intgame_examine_portrait() chooses for the kinds of containers, by their number in
 * interface.mes, and the pictures of tools/game-signs for them. A number that is not here, or all of
 * them without game-signs.png, shows the sign of the game. */
static const struct {
    short number, sign;
} container_signs[] = {
    { 435, SIGN_CHEST }, /* containericon.art: chests, barrels, crates, whatever has no sign of its own */
    { 832, SIGN_JUNK },
    { 833, SIGN_BODY },
    { 834, SIGN_SAFE },
    { 835, SIGN_BIN },
    { 836, SIGN_PLANT },
    { 837, SIGN_ALTAR_GOOD },
    { 838, SIGN_ALTAR_NEUTRAL },
    { 839, SIGN_ALTAR_EVIL },
};

static bool container_sign(int number, SDL_FRect rect)
{
    for (int i = 0; game_signs_sheet && i < (int)SDL_arraysize(container_signs); i++) {
        if (container_signs[i].number != number) continue;
        game_sheet_piece(game_signs_sheet, &game_signs[container_signs[i].sign], rect, (SDL_Color) { 255, 255, 255, 255 });
        return true;
    }
    return false;
}

static void game_portrait(int64_t viewer, int64_t obj, SDL_FRect face)
{
    int number = obj_type_is_critter(obj_field_int32_get(obj, OBJ_F_TYPE)) ? portrait_get(obj) : 0;
    if (number > 0 && draw_portrait(number, face)) return;
    if (intgame_examine_portrait(viewer, obj, &number)) {
        draw_portrait(number, face);
        return;
    }
    game_piece(PIECE_FACE, face);
    SDL_FRect sign = { face.x + 3, face.y + 3, face.w - 6, face.h - 6 };
    if (!container_sign(number, sign)) draw_art(number, sign, true);
}

static void game_partner(const ModernInventory* inv, SDL_FRect r, bool loaded)
{
    game_piece(PIECE_WELL, r);
    if (!inv->target) return;
    float line = game_line();
    const float rim = 3.3f; /* the brass of a picture stands around it, that of the header inside */
    SDL_FRect face = { r.x + rim, r.y + rim, game_partner_face(r.w, r.h) - 2 * rim, r.h - 2 * rim };
    game_portrait(inv->pc, inv->target, face);
    float x = face.x + face.w + rim + 13, width = r.x + r.w - 13 - x, coins = inv->merchant ? game_coins_width(inv->target) : 0;
    float pitch = loaded ? fmaxf(27.5f, line + 7) : 0, name = game_partner_name(inv, width);
    float top = r.y + (r.h - (loaded ? name + line + pitch : name)) / 2;
    button_label(2, actor_name(inv->target), (SDL_FRect) { x, top, width - (coins ? coins + 6 : 0), name }, false, GAME_NAME);
    if (coins) game_coins(inv->target, (SDL_FRect) { x + width - coins, top, coins, name });
    if (loaded) game_load(inv->target, x, top + name + line / 2, width, pitch, false, false);
}

/* The person whose bag is on the right. toggle is the button under the name. */
static void game_owner(const ModernInventory* inv, SDL_FRect r, SDL_FRect toggle)
{
    float line = game_line(), pitch = fmaxf(29, line + 4), x = toggle.x + toggle.w + 10, end = r.x + r.w - 8;
    if (r.h > 82 && !game_load_splits(inv->pc, end - x - 18)) x += 13, end -= 5;
    game_piece(PIECE_WELL, r);
    button_label(2, actor_name(inv->pc), (SDL_FRect) { toggle.x + 6, r.y + (r.h < 82 ? 2 : 5), toggle.w, 32 }, false, GAME_NAME);
    game_load(inv->pc, x, r.y + (fminf(r.h, 82) - pitch) / 2, end - x, pitch, false, false);
}

/* Who the inventory belongs to: a view of them in the world, and their name plate. */
static void game_identity(const ModernInventory* inv, SDL_FRect r)
{
    /* The glass has its former size. */
    float lens = fminf(129, r.w * .254f), glass = lens * .86f, line = game_line();
    /* The curls of the frame stand near the glass, and level with those of the case below. */
    float more = text_scale > 100 ? 7 : 0; /* large letters need some of the wood beside it */
    SDL_FRect round = { r.x + r.w * .1403f - lens / 2 - more * .7f, r.y + (r.h - lens) / 2 + 2, lens, lens };
    game_piece(PIECE_LENS, round);
    SDL_FRect view = { round.x + (lens - glass) / 2, round.y + (lens - glass) / 2, glass, glass };
    /* The lens counts its place from the old sheet: 88 of its units are the glass. */
    if (mainmenu_ui_is_active() || !sheet_draw_lens(inv->pc, (SDL_FRect) { view.x - 12 * glass / 88, view.y - 9 * glass / 88, glass / 88 * 800, 0 })) {
        tig_art_id_t art = obj_field_int32_get(inv->pc, OBJ_F_CURRENT_AID);
        if (tig_art_type(art) == TIG_ART_TYPE_CRITTER)
            draw_art_id(tig_art_id_frame_set(tig_art_id_rotation_set(art, 4), 0),
                (SDL_FRect) { view.x + glass * .18f, view.y + glass * .08f, glass * .64f, glass * .84f }, true);
    }
    float beside = r.x + r.w * .2979f - more;
    SDL_FRect plate = { beside, r.y, r.x + r.w - 3 - beside, r.h };
    game_piece(PIECE_NAME, plate);
    float side = fminf(87, plate.w * .245f);
    SDL_FRect face = { plate.x + 12.8f, r.y + (r.h - side) / 2 - .5f, side, side };
    /* The curls of the frame leave this much between them. */
    const char* who = actor_name(inv->pc);
    float x = face.x + side + side * .06f, width = plate.x + plate.w - 41 - x, name = fonts[2].size * 1.1f, room = r.h - 14;
    float lines = name + 2 * line + 7; /* without what takes one more */
    bool split = game_load_splits(inv->pc, width) && (r.h > 123 || lines + line <= room);
    if (split) room -= line;
    bool named = game_load_names(inv->pc, width) && lines + line <= room;
    if (named) room -= line;
    SDL_FRect title = { x, 0, width, name };
    if (button_text_bounds(2, who).w > width) {
        /* A long name takes two lines, or, where they find no room, the place over the picture too. */
        ButtonTextLayout layout;
        if (room >= fonts[2].size * 2.1f + 2 * line + 10 && button_label_scale(2, who, width, fonts[2].size * 2.1f, &layout) == 1 && !layout.shortened)
            title.h = name = fonts[2].size * 2.1f;
        else if (r.h > 123) {
            title.x = plate.x + 47;
            title.w = plate.w - 94;
        }
    }
    float pitch = SDL_clamp(room - name - line - 3, line + 7, 35.8f), gap = SDL_clamp(room - name - line - pitch, 0, 3);
    float top = title.y = r.y + fminf(10.5f, (r.h - name - gap - (1 + split + named) * line - pitch) / 2);
    if (title.x < x) face.y = fmaxf(face.y, top + name + 2);
    draw_portrait(portrait_get(inv->pc), face);
    inventory_face = (SDL_FRect) { 0 };
    if (inventory_can_switch_member(inv)) {
        inventory_face = (SDL_FRect) { face.x - 2, face.y - 2, side + 4, side + 4 };
        if (inside(inventory_face, mouse_x, mouse_y)) outline(face, GAME_NAME);
        if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { inventory_face, 2420, true };
    }
    button_label(2, who, title, false, GAME_NAME);
    game_load(inv->pc, x, top + name + gap + line / 2, width, pitch, named, split);
}

/* ---- the card of an item ---- */

/* What the engine says about an item, sorted by how it is read: short figures stand in
 * four columns under their names (five, when that saves a row) or, in a card without room
 * for that, beside them in one line; longer ones stand at the end of their own line, a share
 * of the whole has a bar, and everything else is text. No word is left out. */
typedef enum { CARD_FIGURES,
    CARD_LINE,
    CARD_PAIR,
    CARD_POWER,
    CARD_WEAR,
    CARD_NEED,
    CARD_REASON,
    CARD_TEXT } CardKind;
enum { CARD_ROWS = 96,
    CARD_COLUMNS = 5,
    CARD_PAIRS = 64 };
typedef struct CardRow {
    int kind, count, lines, number;
    const char *label[CARD_COLUMNS], *value[CARD_COLUMNS];
} CardRow;
static struct {
    char text[48000];
    size_t used;
    const char *label[CARD_PAIRS], *value[CARD_PAIRS]; /* figures in the order of the engine */
    int pairs;
    CardRow rows[CARD_ROWS];
    int count, lines;
    float width, column;
} card;
static bool card_columns = true; /* figures under their names, not beside them */

static char* card_copy(const char* text)
{
    size_t length = strlen(text), room = sizeof(card.text) - card.used - 1;
    char* copy = card.text + card.used;
    if (length > room) length = room;
    memcpy(copy, text, length);
    copy[length] = 0;
    card.used += SDL_min(length + 1, room);
    return copy;
}

/* Lines of a card stand as close as its letters allow. */
static float card_line(void)
{
    return fonts[0].size * 1.04f;
}

/* The sign beside a reason, as large as it was. */
static float card_mark_side(void)
{
    return fminf(26, text_line_height());
}

static int card_wrap(const char* text, float width)
{
    return text_paragraph(0, card_line(), text, (SDL_FRect) { 0, 0, width, 0 }, 0, GAME_TEXT, false);
}

/* The narrowest width that needs no more lines: the lines come out even. */
static float card_even(const char* text, float width)
{
    int lines = card_wrap(text, width);
    if (lines == 2)
        for (float less = width - 8; less > width / 2 && card_wrap(text, less) == 2; less -= 8) width = less;
    return width;
}

static CardRow* card_row(CardKind kind, int lines)
{
    if (card.count == CARD_ROWS) card.count--;
    CardRow* row = &card.rows[card.count++];
    *row = (CardRow) { .kind = kind, .lines = lines };
    card.lines += lines;
    return row;
}

/* Adds the figures of "D:1-5  TH:-10  Weight: 80 stone". False, and nothing added, when
 * the line is anything else; it is then shown as it is. */
static bool card_figures(const char* line)
{
    char* text = card_copy(line);
    int count = card.pairs;
    while (*text == ' ') text++;
    while (*text) {
        char* colon = strpbrk(text, ":[;\n");
        if (!colon || *colon != ':' || colon == text || count == CARD_PAIRS) return false;
        char* value = colon + 1;
        while (*value == ' ') value++;
        if (!*value || !strchr("0123456789+-?", *value)) return false;
        char* end = value + strcspn(value, " \n");
        /* One short word after the last figure is its unit. */
        if (*end == ' ' && end[1] != ' ' && !strpbrk(end, ":\n") && strlen(end) <= 14) end += strlen(end);
        char* next = end + strspn(end, " \n");
        *colon = *end = 0;
        card.label[count] = text;
        card.value[count++] = value;
        text = next;
    }
    bool found = count > card.pairs;
    card.pairs = count;
    return found;
}

/* The per cent of "50%", or -1. */
static int card_percent(const char* text)
{
    int value = 0, used = 0;
    return *text >= '0' && *text <= '9' && sscanf(text, "%d%%%n", &value, &used) == 1 && used && !text[used] ? value : -1;
}

/* How whole the thing is, from "80/80", or -1. */
static int card_wear(const char* text)
{
    int now = 0, full = 0, used = 0;
    if (sscanf(text, "%d/%d%n", &now, &full, &used) != 2 || text[used] || full <= 0) return -1;
    return SDL_clamp(100 * now / full, 0, 100);
}

/* What the name of a figure has left of a line this wide. */
static float card_name_width(const char* value, float width)
{
    return width - ceilf(button_text_bounds(1, value).w) - 14;
}

/* Whether a word of the name is wider than that. The figure then gets a line of its own. */
static bool card_figure_under(const char* label, const char* value, float width)
{
    float room = card_name_width(value, width);
    char word[256];
    while (*label) {
        size_t length = strcspn(label, " ");
        snprintf(word, sizeof(word), "%.*s", (int)length, label);
        float w = button_text_bounds(0, word).w;
        if (w > room && w <= width) return true;
        label += length + (label[length] == ' ');
    }
    return false;
}

/* "(free/occupied" may be cut after its stroke rather than inside a word. */
static const char* card_strokes(const char* text, float width)
{
    char apart[1024];
    size_t used = 0;
    bool cut = false;
    for (const char* word = text; *word;) {
        size_t length = strcspn(word, " ");
        char one[256];
        SDL_strlcpy(one, word, SDL_min(length + 1, sizeof(one)));
        bool wide = strchr(one, '/') && button_text_bounds(0, one).w > width;
        length += strspn(word + length, " ");
        for (; length; length--, word++) {
            if (used + 3 > sizeof(apart)) return text;
            apart[used++] = *word;
            if (wide && *word == '/') {
                apart[used++] = ' ';
                cut = true;
            }
        }
    }
    apart[used] = 0;
    return cut ? card_copy(apart) : text;
}

/* One enlarged word that is too long for its line gets smaller letters, not a cut. */
static bool card_shrinks(const char* text, float width)
{
    float full = button_text_bounds(0, text).w;
    return text_scale > 100 && !strchr(text, ' ') && full > width && full * 100 / text_scale + 1 <= width;
}

static void card_pair(const char* label, const char* value)
{
    label = card_strokes(label, card_name_width(value, card.width));
    int percent = card_percent(value);
    bool bar = percent >= 0 && button_text_bounds(0, label).w + 110 * fonts[0].size / 20 < card.width;
    CardRow* row = card_row(bar ? CARD_POWER : CARD_PAIR, 1);
    row->label[0] = label;
    row->value[0] = value;
    row->number = percent;
    if (bar) return;
    row->count = card_shrinks(label, card_name_width(value, card.width));
    if (row->count) return;
    bool under = card_figure_under(label, value, card.width);
    row->lines = SDL_max(1, card_wrap(label, under ? card.width : card_name_width(value, card.width))) + under;
    card.lines += row->lines - 1;
}

/* A figure and its name fit in one column. The last one has no neighbour to keep away
 * from, but only a full row knows which that is. */
static bool card_fits(int i, int columns, bool last)
{
    float column = card.width / columns - (last ? 0 : 6);
    return card_percent(card.value[i]) < 0 && button_text_bounds(0, card.label[i]).w <= column && button_text_bounds(1, card.value[i]).w <= column;
}

/* How many figures stand in columns when there are so many of them. */
static int card_stacked(int columns, bool* placed)
{
    int count = 0, last = -1;
    for (int i = 0; i < card.pairs; i++) {
        placed[i] = card_fits(i, columns, false);
        count += placed[i];
    }
    /* One more may fit at the end of a single row. */
    for (int i = 0; i < card.pairs && count == columns - 1; i++)
        if (!placed[i] && card_fits(i, columns, true)) last = i;
    for (int i = last + 1; last >= 0 && i < card.pairs; i++)
        if (placed[i]) last = -1;
    if (last < 0) return count;
    placed[last] = true;
    return count + 1;
}

/* Short figures beside their names, as many as one line holds. */
static void card_lines(bool* placed)
{
    CardRow* row = NULL;
    float used = 0;
    for (int i = 0; i < card.pairs; i++) {
        float width = ceilf(button_text_bounds(0, card.label[i]).w) + 6 + ceilf(button_text_bounds(1, card.value[i]).w);
        placed[i] = card_percent(card.value[i]) < 0 && width <= card.width * .6f;
        if (!placed[i]) continue;
        if (!row || row->count == CARD_COLUMNS || used + width > card.width) {
            row = card_row(CARD_LINE, 1);
            used = 0;
        }
        row->label[row->count] = card.label[i];
        row->value[row->count++] = card.value[i];
        used += width + 16;
    }
}

static void card_sort(const ModernDetails* details, int first, const ModernRequirements* requirements, const char* reason, ItemFitMark mark, float width)
{
    const char* texts[20];
    bool placed[CARD_PAIRS] = { false };
    int text_count = 0;
    const char* worn = NULL;
    card.used = 0;
    card.count = card.lines = card.pairs = 0;
    card.width = width;
    int columns = SDL_clamp((int)(width / (74 * fonts[0].size / 20)), 2, CARD_COLUMNS - 1);

    for (int i = 0; i < requirements->count; i++) card_row(CARD_NEED, 1)->number = i;
    if (*reason) {
        CardRow* why = card_row(CARD_REASON, card_wrap(reason, width - card_mark_side() - 8));
        why->label[0] = card_copy(reason);
        why->number = mark;
    }
    if (!first) { /* the name that is cut over the text */
        const char* name = card_copy(game_text(details->lines[first++]));
        card_row(CARD_TEXT, card_wrap(name, width))->label[0] = name;
    }
    for (int i = first; i < details->count && i < SDL_arraysize(details->lines); i++) {
        const char* line = card_copy(game_text(details->lines[i]));
        if (!*line) continue;
        if (!worn && card_wear(line) >= 0) worn = line;
        else if (!card_figures(line) && text_count < SDL_arraysize(texts)) texts[text_count++] = line;
    }
    int figures = card_stacked(columns, placed);
    if (figures == columns + 1 && columns < CARD_COLUMNS && card_stacked(columns + 1, placed) == figures) columns++;
    else card_stacked(columns, placed);
    card.column = width / columns;
    CardRow* row = NULL;
    /* Two columns of names over figures take as many lines as plain rows. */
    bool stacked = card_columns && columns > 2;
    if (!stacked) card_lines(placed);
    /* One figure alone in its row would take two lines: it stands on one of its own. */
    for (int i = card.pairs - 1; stacked && figures > 1 && figures % columns == 1 && i >= 0; i--) {
        if (!placed[i]) continue;
        placed[i] = false;
        break;
    }
    for (int i = 0; stacked && i < card.pairs; i++) {
        if (!placed[i]) continue;
        if (!row || row->count == columns) row = card_row(CARD_FIGURES, 2);
        row->label[row->count] = card.label[i];
        row->value[row->count++] = card.value[i];
    }
    for (int i = 0; i < card.pairs; i++) {
        if (!placed[i]) card_pair(card.label[i], card.value[i]);
    }
    if (worn) {
        CardRow* wear = card_row(CARD_WEAR, 1);
        wear->value[0] = worn;
        wear->number = card_wear(worn);
    }
    for (int i = 0; i < text_count; i++) card_row(CARD_TEXT, card_wrap(texts[i], width))->label[0] = texts[i];
}

static void card_need(const ModernRequirements* requirements, int index, SDL_FRect row)
{
    ModernRequirements one = { 0 };
    one.count = 1;
    one.entries[0] = requirements->entries[index];
    draw_requirements(&one, row);
}

/* A paragraph writes from the top of its lines, a label in the middle of its place. */
static void card_paragraph(const char* text, SDL_FRect rect, int skip, SDL_Color color)
{
    rect.y -= fonts[0].size * .25f;
    text_paragraph(0, card_line(), text, rect, skip, color, false);
}

/* A figure and its name begin on one line, whatever letters they begin with. */
static void card_label(int font, const char* text, SDL_FRect r, SDL_Color color)
{
    const char* first = text;
    float empty = fmaxf(0, fonts[font].glyphs[glyph_index(codepoint(&first))].xoff / fonts[font].density);
    button_label(font, text, (SDL_FRect) { r.x - empty, r.y, r.w + empty, r.h }, false, color);
}

/* Draws the rows that are inside the content, beginning with line number scroll. */
static void card_draw(SDL_FRect content, int scroll, const ModernRequirements* requirements)
{
    float line = card_line();
    int visible = (int)(content.h / line + .01f), at = -scroll;
    for (int i = 0; i < card.count && at < visible; at += card.rows[i++].lines) {
        const CardRow* row = &card.rows[i];
        float y = content.y + at * line, last = y + (row->lines - 1) * line;
        int skip = at < 0 ? -at : 0;
        if (skip >= row->lines) continue;
        SDL_FRect rest = { content.x, y + skip * line, content.w, (SDL_min(visible, at + row->lines) - at - skip) * line + .5f };
        bool ends = at + row->lines <= visible; /* its last line is inside */
        switch (row->kind) {
        case CARD_FIGURES:
            /* A name without its figure would mislead; the arrows bring the whole row. */
            if ((skip || !ends) && visible > 3) break;
            for (int k = 0; k < row->count; k++) {
                float x = content.x + k * card.column, width = card.column - (k + 1 < row->count ? 4 : 0);
                if (!skip) card_label(0, row->label[k], (SDL_FRect) { x, y, width, line }, GAME_QUIET);
                /* Nearer to its name than to the next one. */
                if (ends) card_label(1, row->value[k], (SDL_FRect) { x, last - 3, width, line }, GAME_TEXT);
            }
            break;
        case CARD_LINE:
            for (int k = 0; k < row->count; k++) {
                float width = ceilf(button_text_bounds(0, row->label[k]).w) + 1;
                button_label(0, row->label[k], (SDL_FRect) { rest.x, y, width, line }, false, GAME_QUIET);
                rest.x += width + 5;
                width = ceilf(button_text_bounds(1, row->value[k]).w) + 1;
                button_label(1, row->value[k], (SDL_FRect) { rest.x, y, width, line }, false, GAME_TEXT);
                rest.x += width + 15;
            }
            break;
        case CARD_NEED:
            card_need(requirements, row->number, (SDL_FRect) { content.x, y, content.w, line });
            break;
        case CARD_REASON:
            if (!skip) draw_item_mark((ItemFitMark)row->number, content.x, y + fmaxf(0, (line - card_mark_side()) / 2), card_mark_side());
            rest.x += card_mark_side() + 8;
            rest.w -= card_mark_side() + 8;
            card_paragraph(row->label[0], rest, skip, row->number == FIT_PENALTY ? (SDL_Color) { 246, 190, 82, 255 } : GAME_BAD);
            break;
        case CARD_TEXT:
            card_paragraph(row->label[0], rest, skip, GAME_TEXT);
            break;
        default: {
            float width = row->value[0] ? ceilf(button_text_bounds(1, row->value[0]).w) + 2 : 0;
            if (row->kind == CARD_WEAR) {
                button_label(1, row->value[0], (SDL_FRect) { content.x, y, width, line }, false, GAME_TEXT);
                game_gauge((SDL_FRect) { content.x + width + 12, y + line / 2 - 1.7f, content.w - width - 12, 3.4f }, row->number / 100.f, (SDL_Color) { 216, 180, 104, 255 });
                break;
            }
            if (row->count || !card_figure_under(row->label[0], row->value[0], rest.w)) rest.w = card_name_width(row->value[0], rest.w);
            /* A whole name without its figure would mislead; the beginning of a long one does not. */
            if (!ends && at + card_wrap(row->label[0], rest.w) <= visible) break;
            if (row->count) button_label(0, row->label[0], (SDL_FRect) { rest.x, y, rest.w, line }, false, GAME_QUIET);
            else {
                rest.w = card_even(row->label[0], rest.w);
                card_paragraph(row->label[0], rest, skip, GAME_QUIET);
            }
            if (ends) button_label(1, row->value[0], (SDL_FRect) { content.x + content.w - width, last, width, line }, true, GAME_TEXT);
            if (row->kind == CARD_POWER) {
                float x = content.x + ceilf(button_text_bounds(0, row->label[0]).w) + 10;
                game_gauge((SDL_FRect) { x, y + line / 2 - 1.7f, content.x + content.w - width - 12 - x, 3.4f }, row->number / 100.f, (SDL_Color) { 111, 143, 196, 255 });
            }
        }
        }
    }
}

/* Whether each difference fits on a line this wide. Enlarged letters may shrink to 100 %. */
static bool game_deltas_fit(float width, bool weapons, int speed, int weight)
{
    char figure[24];
    float least = fminf(1, 100.f / text_scale);
    snprintf(figure, sizeof(figure), "%+d", weight);
    if (button_text_bounds(0, game_text(modern_intgame_text(4))).w * least + button_text_bounds(1, figure).w + 12 > width) return false;
    snprintf(figure, sizeof(figure), "%+d", speed);
    return !weapons || button_text_bounds(0, game_text(stat_short_name(STAT_SPEED))).w * least + button_text_bounds(1, figure).w + 12 <= width;
}

/* The differences to what is worn: names over their figures, or, when the names are too
 * long to stand side by side, one line for each. */
static void game_deltas(SDL_FRect r, bool weapons, int speed, int weight)
{
    const int labels[] = { 8, 4 }, differences[] = { speed, weight };
    char figure[24];
    float widths[2], line = card_line(), pitch = r.h / 2, total = 0;
    int first = weapons ? 0 : 1;
    for (int i = first; i < 2; i++) {
        snprintf(figure, sizeof(figure), "%+d", differences[i]);
        widths[i] = ceilf(fmaxf(button_text_bounds(0, game_text(modern_intgame_text(labels[i]))).w, button_text_bounds(1, figure).w)) + 2;
        total += widths[i] + (i > first ? 18 : 0);
    }
    for (int i = first; i < 2; i++) {
        const char* name = game_text(modern_intgame_text(labels[i]));
        int difference = differences[i];
        snprintf(figure, sizeof(figure), "%+d", difference);
        SDL_Color color = !difference ? GAME_TEXT : (difference > 0) == !i ? GAME_GOOD : GAME_BAD;
        SDL_FRect label = { r.x, r.y, widths[i], line }, value = { r.x, r.y + pitch - 1, widths[i], line };
        if (total > r.w) {
            value.w = ceilf(button_text_bounds(1, figure).w) + 2;
            if (!i && button_text_bounds(0, name).w + 8 + value.w > r.w) name = game_text(stat_short_name(STAT_SPEED));
            label.w = fminf(ceilf(button_text_bounds(0, name).w) + 2, r.w - 8 - value.w);
            value.x += label.w + 8;
            value.y = r.y;
            r.y += pitch;
        } else r.x += widths[i] + 18;
        card_label(0, name, label, GAME_QUIET);
        card_label(1, figure, value, color);
    }
}

/* What a card shows above its text, and where. The text keeps room for as many lines as
 * the former card had, and for both arrows: then the name and the differences stand close, beside the picture. */
typedef struct GameCard {
    SDL_FRect art, title, deltas, content;
    float seam;
    int first, speed, weight;
    bool weapons;
} GameCard;

static GameCard game_card_places(SDL_FRect r, const ModernDetails* details, int64_t pc, int64_t item, int64_t equipped)
{
    GameCard c = { 0 };
    const float pad = 11.5f;
    const char* name = game_text(details->lines[0]);
    float line = card_line(), size = fonts[2].size;
    int lines = (int)(135 / text_line_height() + .01f);
    /* One of them repeated a name that was cut. */
    if (!item_fit(item, pc).mark && button_text_bounds(2, name).w > r.w - 113) lines--;
    float need = fmaxf(99.5f, 17 + lines * line);
    c.art = (SDL_FRect) { r.x + pad - 2, r.y + 7, 80, 94 };
    float beside = (r.w > 333 ? 12 : 11) + (text_scale > 100 ? 0 : 1.2f); /* large letters need the room */
    SDL_FRect art = c.art, title = { art.x + art.w + beside, art.y, r.x + r.w - pad - art.x - art.w - beside, art.h };
    float top = art.y + art.h, high = size * (button_text_bounds(2, name).w > title.w ? 1.95f : 1.1f), full = r.w - 2 * pad;
    float pitch = line, end = r.y + r.h;
    bool deltas_under = false, close = false;
    if (equipped) {
        c.weapons = obj_field_int32_get(item, OBJ_F_TYPE) == OBJ_TYPE_WEAPON && obj_field_int32_get(equipped, OBJ_F_TYPE) == OBJ_TYPE_WEAPON;
        c.speed = c.weapons ? item_weapon_magic_speed(item, pc) - item_weapon_magic_speed(equipped, pc) : 0;
        c.weight = item_weight(item, pc) - item_weight(equipped, pc);
        deltas_under = !game_deltas_fit(title.w, c.weapons, c.speed, c.weight);
        close = end - (deltas_under ? top + 3 + 2 * line : fmaxf(top, art.y + high + 2 + 2 * line)) < need;
        if (close) {
            deltas_under = false;
            high = size * 1.1f;
            pitch = fminf(line, (art.h - high) / 2);
        }
    }
    /* A name that would be cut beside the picture, or smaller than the text, goes under it. */
    ButtonTextLayout layout;
    float letters = button_label_scale(2, name, title.w, equipped ? high : title.h, &layout) * size, below = deltas_under ? 3 + 2 * line : 0;
    bool under = (layout.shortened || letters < fonts[0].size)
        && end - top - 4 - fonts[0].size * (button_text_bounds(2, name).w > full ? 1.95f : 1.1f) - below >= need;
    if (equipped && !deltas_under) {
        float above = under ? 0 : high + (close ? 0 : high > size * 1.5f ? 2 : 6);
        title.y = art.y + fmaxf(0, (art.h - above - 2 * pitch) / 2 - 3);
        title.h = high;
        c.deltas = (SDL_FRect) { title.x, title.y + above, title.w, 2 * pitch };
        top = fmaxf(top, title.y + above + 2 * pitch);
    }
    if (under) {
        /* Its letters may come down to the size of the text to leave that room. */
        high = size * (button_text_bounds(2, name).w > full ? 1.95f : 1.1f);
        high = SDL_clamp(end - top - 4 - below - need, high * fonts[0].size / size, high);
        title = (SDL_FRect) { r.x + pad, top + 4, full, high };
        top += 4 + high;
    }
    if (deltas_under) {
        c.deltas = (SDL_FRect) { r.x + pad, top + 3, full, 2 * line };
        top += below;
    }
    c.title = title;
    button_label_scale(2, name, title.w, title.h, &layout);
    c.first = layout.shortened ? 0 : 1; /* a name that is cut begins the text as well */
    c.seam = top + 7.5f;
    c.content = (SDL_FRect) { r.x + pad, top + 10, full, end - 6.5f - top - 10 };
    return c;
}

/* Sorts the text of a card and makes room for the arrows when it needs them. Returns how
 * far it can be scrolled, in lines. */
static int game_card_text(const ModernDetails* details, const GameCard* c, SDL_FRect* content, const ModernRequirements* requirements, int64_t pc, int64_t item)
{
    ItemFit fit = item_fit(item, pc);
    char reason[4096] = "";
    if (fit.mark) item_fit_text(item, &fit, reason, sizeof(reason));
    int visible = (int)(content->h / card_line() + .01f);
    card_sort(details, c->first, requirements, reason, fit.mark, content->w);
    if (card.lines > visible) {
        content->w -= 36.4f;
        card_sort(details, c->first, requirements, reason, fit.mark, content->w);
    }
    return SDL_max(0, card.lines - visible);
}

/* Figures stand under their names in both cards, or, when that would hide lines of one of
 * them, beside their names in both. */
static void game_cards_figures(const InventoryPlaces* p, const ModernDetails* details, int64_t item, const ModernDetails* comparison, int64_t equipped, int64_t pc)
{
    card_columns = true;
    for (int i = 0; i < (equipped ? 2 : 1); i++) {
        const ModernDetails* shown = i ? comparison : details;
        int64_t object = i ? equipped : item;
        if (!shown->count) continue;
        GameCard c = game_card_places(i ? p->second : p->first, shown, pc, object, i ? 0 : equipped);
        ModernRequirements requirements = modern_written_requirements(pc, object);
        if (game_card_text(shown, &c, &c.content, &requirements, pc, object)) {
            card_columns = false;
            return;
        }
    }
}

/* Returns how far the card can be scrolled, in lines. */
static int game_card(SDL_FRect r, ModernDetails* details, int scroll, int action, int64_t pc, int64_t item, int64_t equipped)
{
    game_piece(PIECE_CARD, r);
    if (!details->count) return 0;
    GameCard c = game_card_places(r, details, pc, item, equipped);
    if (item && obj_handle_is_valid(item)) {
        /* The brown ground of the fields, and on it the light that the thing has there. */
        const tig_art_id_t id = obj_field_int32_get(item, OBJ_F_ITEM_INV_AID);
        const SDL_FRect place = { c.art.x + GAME_TRAY_RIM, c.art.y + GAME_TRAY_RIM, c.art.w - 2 * GAME_TRAY_RIM, c.art.h - 2 * GAME_TRAY_RIM };
        game_tray(place);
        item_aura_framed(item, id, place, 1);
        inventory_item(id, (SDL_FRect) { place.x + 1, place.y + 1, place.w - 2, place.h - 2 });
        /* The examine icon includes the item's affinity and identified curses. */
        if (details->icon >= 0) {
            SDL_FRect icon = { c.art.x + c.art.w - 36, c.art.y + c.art.h - 36, 34, 34 };
            fill((SDL_FRect) { icon.x - 1, icon.y - 1, icon.w + 1, icon.h + 1 }, (SDL_Color) { 0, 0, 0, 153 });
            draw_art(details->icon, icon, true);
        }
    } else if (details->icon >= 0) draw_art(details->icon, (SDL_FRect) { c.art.x + 4, c.art.y + 4, c.art.w - 8, c.art.h - 8 }, true);
    if (equipped) game_deltas(c.deltas, c.weapons, c.speed, c.weight);
    button_label(2, game_text(details->lines[0]), c.title, false, GAME_NAME);
    game_rule((SDL_FRect) { c.content.x, c.seam, c.content.w, 2 });

    ModernRequirements requirements = modern_written_requirements(pc, item);
    int maximum = game_card_text(details, &c, &c.content, &requirements, pc, item);
    scroll = SDL_min(scroll, maximum);
    /* A wide card that has room to spare gives some of it to its first line. */
    if (r.w > 333) c.content.y += SDL_clamp(c.content.h - card.lines * card_line(), 0, 6.5f);
    card_draw(c.content, scroll, &requirements);
    if (maximum) {
        const float w = 34, h = 39, x = r.x + r.w - 11.5f - w + 3;
        const float down = r.y + r.h - 9 - h;
        game_arrow((SDL_FRect) { x, fminf(c.content.y, down - h), w, h }, action, true, scroll > 0);
        game_arrow((SDL_FRect) { x, down, w, h }, action + 1, false, scroll < maximum);
    }
    return maximum;
}

/* ---- places and controls ---- */

/* Filters whose names need more room take it from the others in their row. These give
 * up no more than the gap that stood between the former filters. */
static void game_filter_widths(SDL_FRect* tabs, int count, int first)
{
    float need[5], lack = 0, spare = 0, x = tabs[0].x;
    for (int i = 0; i < count; i++) {
        need[i] = button_text_bounds(BUTTON_FONT, inventory_filter_name(first + i)).w + 10.5f;
        if (tabs[i].w < need[i]) lack += need[i] - tabs[i].w;
        else spare += fminf(3.5f, tabs[i].w - need[i]);
    }
    if (lack <= 0 || spare <= 0) return;
    for (int i = 0; i < count; i++) {
        float more = need[i] - tabs[i].w;
        tabs[i].w += more > 0 ? more * fminf(1, spare / lack) : fmaxf(-3.5f, more) * fminf(1, lack / spare);
        tabs[i].x = x;
        x += tabs[i].w;
    }
}

/* The width of the free wood under the fields: the whole window, or up to the long cards. */
static float game_wood_width(const InventoryPlaces* p, SDL_FRect r)
{
    return (p->compact ? p->detail - 15 : r.x + r.w - 24) - p->left;
}

/* The columns are those of the former window; only their edges have moved to make
 * room for the brass. No control is smaller than it was. */
static InventoryPlaces game_inventory_places(const ModernInventory* inv, bool single, SDL_FRect r)
{
    InventoryPlaces p = { 0 };
    float x = r.x, w = r.w;
    /* Letters of 100 % leave the fields of a merchant some of the wood under them, and a
     * wide window some of its width for the wood before the cards. */
    bool lesson = tutorial_note.h > 0; /* it lies on the lowest wood, where the former window had nothing */
    float low = inv->merchant && text_scale <= 100 && !lesson ? 12 : 0, air = low ? SDL_clamp((r.w - 1450) / 100, 0, 1) : 0;
    float y = r.y + (low ? .8f : 0);
    inventory_columns(&p, r, single, 12 + 9.5f * air, single && text_scale <= 100 ? 11 : 10 + 6.7f * air);
    p.compare.w = p.dw - 32 + 16.2f * air; /* as wide as the former button */
    if (p.compact || text_scale > 110) p.rail -= 2, p.rw += 6; /* large figures need a sign beside them */
    const float left = p.left, cw = p.cw, right = p.right, bag = p.bag, rail = p.rail, rw = p.rw;
    const float top = single ? 23 : 18, bottom = single ? 684.5f : lesson ? 690 : 703 + low, rim = GAME_TRAY_RIM - .4f;
    bool loaded = inv->mode == INVEN_UI_MODE_BARTER && inv->target && obj_type_is_critter(obj_field_int32_get(inv->target, OBJ_F_TYPE));
    /* A lesson begins over the last row of the field. What stands over the field closes up then,
     * so that no less of that row is in sight than in the former window. */
    float row = single ? y + 22.5f : lesson ? y + 97 : y + 107 + (low ? 10 : 0);
    /* What stands over and under a list is as wide as its tray; over a chest's field, as wide
     * as the field and its arrows. */
    float side = single ? left : left - rim, wide = single ? cw : cw + rim - (inv->merchant ? 0 : 2);

    /* A narrow window has room over its square case: the plate takes a line of it. */
    float plate_high = 122.5f + SDL_clamp(518 - cw, 0, game_line());
    p.identity = (SDL_FRect) { side, y + top, wide, single ? plate_high : game_header_height(inv, wide, loaded) };
    p.player = (SDL_FRect) { right - rim, y + top, rail + rw - right + rim, low ? 88.3f : lesson ? 75 : 82 };
    p.own_toggle = (SDL_FRect) { p.player.x + 7.5f, p.player.y + (low ? 45 : lesson ? 34 : 39), (p.player.w - 5 - 9.5f * air) * .43f, 36 };
    p.target_toggle = (SDL_FRect) { side, fmaxf(row, p.identity.y + p.identity.h + 7), wide, 37 };
    bool dressed = !single && inventory_target_dressed(inv);
    float list = single ? y + 41.5f + plate_high : dressed ? p.target_toggle.y + p.target_toggle.h + 8 : p.target_toggle.y + rim;
    p.rack = (SDL_FRect) { left, list, cw, y + (single ? 686 : dressed ? bottom : bottom - rim) - list };
    if (inv->merchant) p.rack.w -= rim;

    /* Search and filters: two or three strips as wide as the field under them. */
    SDL_FRect strip = { right - rim, row, bag + 2 * rim, 37 };
    p.query = strip;
    if (inv->merchant && !p.compact) {
        p.sale = (SDL_FRect) { right + bag * .68f, row, bag * .32f + rim, 37 };
        p.query.w = p.sale.x - 7.5f - p.query.x;
    }
    strip.y = row + (single ? 44.5f : low ? 43.3f : lesson ? 40.6f : 42);
    const float under = single || !lesson ? 41 : 40; /* the second strip of a narrow field */
    const float cuts[] = { 0, .152f, .342f, .5605f, .8095f, 1 };
    for (int i = 0; i < 5; i++) {
        bool second = p.compact && i >= 3;
        float from = p.compact ? (second ? (i - 3) * (inv->merchant ? 1 / 3.f : .5f) : i / 3.f) : cuts[i];
        float to = p.compact ? (second ? (i - 2) * (inv->merchant ? 1 / 3.f : .5f) : (i + 1) / 3.f) : cuts[i + 1];
        p.tabs[i] = (SDL_FRect) { strip.x + from * strip.w, strip.y + (second ? under : 0), (to - from) * strip.w, 37 };
    }
    game_filter_widths(p.tabs, p.compact ? 3 : 5, 0);
    if (p.compact) game_filter_widths(p.tabs + 3, 2, 3);
    if (p.compact && inv->merchant) {
        p.sale = (SDL_FRect) { p.tabs[4].x + p.tabs[4].w, p.tabs[4].y, strip.x + strip.w - p.tabs[4].x - p.tabs[4].w, 37 };
        /* It has a frame of its own: the two filters stand back from it. */
        p.tabs[3].w -= 1.5f;
        p.tabs[4].x -= 1.5f;
        p.tabs[4].w -= 1.5f;
    }
    p.grid = (SDL_FRect) { right, strip.y + (p.compact ? under : 0) + 37 + (!single && lesson ? 6.4f : p.compact ? 8.6f : single ? 14 : low ? 10.4f : 8.6f), bag, 0 };

    p.purse = (SDL_FRect) { rail, single ? y + 68 : row + (low ? 1 : 0), rw, single ? 244.3f : low ? 223.5f : 239 };
    p.arrange = (SDL_FRect) { rail, y + (single ? 349 : lesson ? 350 : 352), rw, 46 };
    p.totals = (SDL_FRect) { rail, y + (low ? 408.5f : lesson ? 400 : 404), rw, low ? 41 : lesson ? 38 : 40 };
    float plate = fminf(rw * 100 / 165, 66.7f);
    p.plate = (SDL_FRect) { rail, y + bottom - plate, rw, plate };
    p.plate_step = plate + (single ? 10 : low ? 8.5f : lesson ? 4.5f : 6.5f);
    /* Narrow cards, and large letters, take the wood over the button as well. */
    p.inspector = (SDL_FRect) { p.detail, y + top + (single ? .5f : 0), p.dw - 2, (p.compact ? 750 : bottom) - top };
    /* A lesson lies on that wood. It may ask for the button of the cards, so they end over it; only the rim of the steel lies under it. */
    if (lesson) p.inspector.h = fminf(p.inspector.h, tutorial_note.y + 12 - p.inspector.y);
    p.feedback = (SDL_FRect) { left, y + (single ? 700 : low ? 714.5f : 706), game_wood_width(&p, r), single ? GAME_WOOD : low ? 54 : 58 };
    /* Two lines of large letters stand clear of the brass. */
    float taller = text_scale > 100 ? 14 : 0;
    p.take = (SDL_FRect) { side, y + 709 - taller, wide / 2 - 3, 42 + taller };
    p.give = (SDL_FRect) { side + wide / 2 + 3, p.take.y, p.take.w, p.take.h };
    p.accept = (SDL_FRect) { x + w - 266, r.y + 766, 240, 48 };
    return p;
}

static void game_inventory_cards(InventoryPlaces* p, bool two)
{
    SDL_FRect r = p->inspector;
    /* A merchant's panel is higher: most of that goes to what is worn. Large letters need
     * all of it for the lines of both cards and for the two lines of the caption. */
    bool large = text_scale > 100;
    float more = r.h > 690 && !large ? 1.5f : 0;
    p->first = (SDL_FRect) { r.x + 16.3f, r.y + 16.3f, r.w - 32.6f, two ? (r.h - (large ? 135.8f : 137.4f)) / 2 - more : r.h - 90.3f };
    float wide = fmaxf(p->first.w + 9.4f, p->compare.w);
    p->compare = (SDL_FRect) { p->first.x + (p->first.w - wide) / 2, p->first.y + p->first.h + 15, wide, 42 };
    p->caption = (SDL_FRect) { p->first.x, p->compare.y + 42, p->first.w, large ? 46.2f : 44 };
    float second = p->first.h + (large ? 0 : 1.6f + 2 * more);
    if (two && tutorial_note.h > 0) {
        /* Lower cards: the one with the differences keeps the lines that the former one had. */
        float keep = SDL_clamp(273.6f - p->first.h, 0, 18);
        p->first.h += keep;
        p->compare.y += keep;
        p->caption.y += keep;
        second -= keep;
    }
    p->second = (SDL_FRect) { p->first.x, r.y + r.h - 16.3f - second, p->first.w, second };
}

/* A lesson takes a wider box only where that saves it a line: over the worn figure, whose corners
 * it would reach, and never over the case of the window. beside: what its text leaves free. */
static float game_lesson_width(const char* lesson, float beside)
{
    ModernInventory inv;
    const float width = fminf(1050, canvas_w - 32), wide = fminf(1400, inventory_rect.w - 60);
    if (text_scale <= 100 || !modern_inventory_state(&inv) || inv.mode != INVEN_UI_MODE_INVENTORY) return width;
    int rows = menu_paragraph(lesson, (SDL_FRect) { 0, 0, width - beside, 0 }, 0, GOLD);
    return menu_paragraph(lesson, (SDL_FRect) { 0, 0, wide - beside, 0 }, 0, GOLD) < rows ? wide : width;
}

static void game_control(SDL_FRect rect, int action, bool available)
{
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, action, available };
}

/* What is typed stands in a dark window; the lamp falls on it while it is in use. */
static void game_search(SDL_FRect r, int action, const char* text, bool empty, bool active)
{
    game_piece(PIECE_COUNTER, r);
    if (active || (inside(r, mouse_x, mouse_y) && !pad_focus_shown())) game_piece_light(PIECE_COUNTER, r, active ? 200 : 90);
    button_label(0, text, (SDL_FRect) { r.x + 14, r.y + 2, r.w - 28, r.h - 4 }, false, active || !empty ? GAME_TEXT : GAME_QUIET);
    game_control(r, action, true);
}

/* Filters in one strip, the chosen one lit. first and last are of one row. */
static void game_filters(const InventoryPlaces* p, int first, int last, int action, int chosen)
{
    SDL_FRect strip = p->tabs[first];
    strip.w = p->tabs[last].x + p->tabs[last].w - strip.x;
    game_piece(PIECE_STRIP, strip);
    for (int i = first; i <= last; i++) {
        /* The red ends at the brass of the strip and at the lines between the names. */
        SDL_FRect r = p->tabs[i];
        float from = r.x + (i > first ? 1 : 3.4f), to = r.x + r.w - (i < last ? 1 : 3.4f);
        SDL_FRect lit = { from, r.y + 3.4f, to - from, r.h - 6.8f };
        bool hover = inside(r, mouse_x, mouse_y) && !pad_focus_shown();
        if (i == chosen) game_piece(PIECE_STRIP_ON, lit);
        else if (hover) game_piece_tinted(PIECE_STRIP_ON, lit, (SDL_Color) { 255, 255, 255, 105 });
        if (i > first) game_piece(PIECE_STRIP_CUT, (SDL_FRect) { r.x - 1, r.y + 4, 2, r.h - 8 });
        float margin = SDL_clamp((lit.w - button_text_bounds(BUTTON_FONT, inventory_filter_name(i)).w * fminf(1, 100.f / button_scale) - 1) / 2, -1, 4);
        button_label(BUTTON_FONT, inventory_filter_name(i), (SDL_FRect) { lit.x + margin, r.y + 2, lit.w - 2 * margin, r.h - 4 }, true,
            i == chosen || hover ? GAME_CHOSEN : (SDL_Color) { 220, 205, 170, 255 });
        game_control(r, action + i, true);
    }
}

/* A cast plate: hand, dice, arrow, or the sign for sorting. */
static void game_cast_plate(int piece, SDL_FRect r, bool pressed)
{
    game_piece(piece, r);
    if (inside(r, mouse_x, mouse_y) && !pad_focus_shown())
        game_piece_tinted(piece, r, pressed ? (SDL_Color) { 150, 105, 90, 255 } : (SDL_Color) { 255, 190, 165, 255 });
}

/* One thing of a merchant's list: its look, name and price. The look fits its place in the row, but is no
 * larger than its own pixels, unless the bag beside the list, whose cells are this wide, has it larger.
 * A picture painted anew may always have the former place, 60 to 77. */
static void game_stock_row(SDL_FRect r, int64_t item, const char* label, int cost, float cell)
{
    int64_t coin = cost > 0 ? sub_4685A0(BP_GOLD) : 0;
    char price[32];
    bool tight = r.w < 400, below = false; /* then the margins go to the name */
    float edge = tight ? 8 : 14, art = tight ? 60 : 68, end = r.x + r.w - (tight ? 10 : 22);
    tig_art_id_t id = obj_field_int32_get(item, OBJ_F_ITEM_INV_AID);
    const ArtTexture* look = art_get(id);
    float wide = art, tall = SDL_clamp(77, r.h - 20, r.h - 4);
    if (look) {
        int across, along;
        item_inv_icon_size(item, &across, &along);
        float most = fmaxf(1 / density, fminf(across * cell / look->width, along * cell / look->height));
        if (look->replacement) most = fmaxf(most, fminf(60.0f / look->width, 77.0f / look->height));
        float scale = fminf(most, fminf(wide / look->width, tall / look->height));
        wide = look->width * scale;
        tall = look->height * scale;
    }
    inventory_item(id, (SDL_FRect) { r.x + edge + (art - wide) / 2, r.y + (r.h - tall) / 2, wide, tall });
    SDL_FRect name = { r.x + edge + art + (tight ? 8 : 21), r.y, 0, r.h };
    if (cost > 0) {
        snprintf(price, sizeof(price), "%d", cost);
        float width = ceilf(button_text_bounds(1, price).w) + 2;
        /* A long name in large letters needs the whole row: the price goes under it. */
        ButtonTextLayout layout;
        float room = end - 36 - width - (tight ? 8 : 16) - name.x;
        below = button_label_scale(1, label, room, r.h, &layout) < 1 || layout.shortened;
        float high = below ? fmaxf(28, fonts[1].size) : r.h, y = r.y + (r.h - high) - (below ? 4 : 0);
        if (coin) inventory_item(obj_field_int32_get(coin, OBJ_F_ITEM_INV_AID), (SDL_FRect) { end - 30, y + (high - 28) / 2, 30, 28 });
        button_label(1, price, (SDL_FRect) { end - 36 - width, y, width, high }, true, GAME_GOLD);
        name.w = below ? end - name.x : room;
        if (below) name.y += 2, name.h -= high + 6;
    } else name.w = end - name.x;
    /* Enlarged names have the size they had, so that all of the list are alike. */
    button_label(text_scale <= 100 && button_text_bounds(2, label).w <= name.w ? 2 : 1, label, name, false, GAME_TEXT);
}

/* A quick slot. While a thing is carried, the slot under it lights up. */
static void game_slot(SDL_FRect r, bool carrying)
{
    game_piece(PIECE_SLOT, r);
    if (inside(r, mouse_x, mouse_y) && (carrying || !pad_focus_shown())) game_piece_light(PIECE_SLOT, r, carrying ? 160 : 70);
}

static void game_header(const ModernInventory* inv, bool single, const InventoryPlaces* p)
{
    if (single) {
        game_identity(inv, p->identity);
        return;
    }
    inventory_face = (SDL_FRect) { 0 };
    game_partner(inv, p->identity, inv->mode == INVEN_UI_MODE_BARTER && inv->target && obj_type_is_critter(obj_field_int32_get(inv->target, OBJ_F_TYPE)));
    game_owner(inv, p->player, p->own_toggle);
}

static int inventory_detail_card(SDL_FRect r, ModernDetails* details, int scroll, int action, int64_t pc, int64_t item, int64_t equipped);

static int inventory_card(SDL_FRect r, ModernDetails* details, int scroll, int action, int64_t pc, int64_t item, int64_t equipped)
{
    return drawing_game_window ? game_card(r, details, scroll, action, pc, item, equipped)
        : inventory_detail_card(r, details, scroll, action, pc, item, equipped);
}

/* Finds the line for the controller's tips, which pad_draw writes, and returns what is
 * left for a message. */
static SDL_FRect game_tips_place(const ModernInventory* inv, SDL_FRect wood, SDL_FRect beside, const char* message);
static void game_tips_draw(const ModernInventory* inv);
