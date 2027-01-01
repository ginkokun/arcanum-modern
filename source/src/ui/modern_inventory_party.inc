/* The party above a character's own inventory: drop an item on a portrait to
 * give it, click one to see that inventory. Mouse only, so the tiles stay out of
 * buttons[] and the controller's focus order does not change. */
enum { INVENTORY_PARTY_TILES = 129 };
static struct {
    int count;
    bool names;
    float right; /* Where the controller tips end. */
    int64_t members[INVENTORY_PARTY_TILES];
    SDL_FRect tiles[INVENTORY_PARTY_TILES];
    int64_t pressed, show, give; /* The last two wait for the next tick, */
    bool released;               /* and so does this. */
} inventory_party;

static bool inventory_party_visible(void)
{
    int64_t hero = player_get_local_pc_obj();
    inventory_party.count = 0;
    return party_count > 0 && !mainmenu_ui_is_active() && hero && obj_handle_is_valid(hero);
}

static float pad_inventory_tips(float right,float y,bool draw);
static bool game_tips_fit(const ModernInventory* inv, float width, float height);
static bool game_tips_over;

/* Every member's place in the strip above the panel. Portraits alone when the
 * names do not fit beside the controller tips. */
static void inventory_party_layout(SDL_FRect panel)
{
    int64_t* members = inventory_party.members;
    members[0] = player_get_local_pc_obj();
    int count = 1 + modern_followers_get(members + 1, INVENTORY_PARTY_TILES - 1);

    const float gap = 6, height = fminf(52, panel.y - 8), portrait = height - 10;
    const float room = panel.w - 8;
    float widths[INVENTORY_PARTY_TILES], total = -gap;
    for (int i = 0; i < count; i++) {
        widths[i] = fmaxf(108, ceilf(portrait + button_text_bounds(BUTTON_FONT, actor_name(members[i])).w + 28));
        total += widths[i] + gap;
    }
    /* The painted window has a line of its own for the tips, unless the letters are large or
     * a lesson or a long message lies there. */
    ModernInventory inv;
    InventoryPlaces places;
    inventory_columns(&places, panel, true, 12, text_scale <= 100 ? 11 : 10);
    float tips = pad_inventory_tips(0, 0, false);
    if (tips > 0 && game_sheet && !game_tips_over && modern_inventory_state(&inv) && game_tips_fit(&inv, game_wood_width(&places, panel), GAME_WOOD)) tips = 0;
    inventory_party.right = panel.x + panel.w - 4;
    inventory_party.names = total <= room - (tips > 0 ? tips + 12 : 0);
    float x = panel.x + 4, y = panel.y - height - 4;
    for (int i = 0; i < count; i++) {
        float width = inventory_party.names ? widths[i] : height;
        if (x + width > panel.x + 4 + room) {
            count = i; /* Tab and the item menu still reach the others. */
            break;
        }
        inventory_party.tiles[i] = (SDL_FRect) { x, y, width, height };
        x += width + gap;
    }
    inventory_party.count = count;
}

/* The person under the pointer, or null. */
static int64_t inventory_party_at(float x, float y)
{
    ModernInventory inv;
    if (native_panel() != 2 || !modern_inventory_state(&inv) || inv.mode != INVEN_UI_MODE_INVENTORY
        || intgame_mode_get() != INTGAME_MODE_INVEN) return OBJ_HANDLE_NULL;
    for (int i = 0; i < inventory_party.count; i++) {
        if (inside(inventory_party.tiles[i], x, y)) return inventory_party.members[i];
    }
    return OBJ_HANDLE_NULL;
}

static bool inventory_party_event(SDL_Event* event)
{
    if ((event->type != SDL_EVENT_MOUSE_BUTTON_DOWN && event->type != SDL_EVENT_MOUSE_BUTTON_UP)
        || event->button.button != SDL_BUTTON_LEFT) return false;
    int64_t over = inventory_party_at(mouse_x, mouse_y);
    if (event->type == SDL_EVENT_MOUSE_BUTTON_DOWN) {
        inventory_party.pressed = over;
        return over != OBJ_HANDLE_NULL;
    }
    int64_t pressed = inventory_party.pressed;
    inventory_party.pressed = OBJ_HANDLE_NULL;
    if (!over) return pressed != OBJ_HANDLE_NULL;
    inventory_party.released = true;
    /* On a quick gesture the engine has not picked the item up yet. */
    if (inven_ui_drag_item_obj_get() || (binding_pressed && binding_drag.type == HOTKEY_ITEM)) {
        inventory_party.give = over;
        binding_pressed = binding_moved = false;
        SDL_CaptureMouse(false);
    } else if (pressed == over) {
        inventory_party.show = over;
    }
    return true;
}

/* After the mouse events of the frame have reached the engine. */
static void inventory_party_tick(void)
{
    int64_t give = inventory_party.give, show = inventory_party.show;
    inventory_party.give = inventory_party.show = OBJ_HANDLE_NULL;
    /* The engine never sees a release over the row, and picks nothing up until it
     * has one, even when the press was on an empty cell. */
    if (inventory_party.released) sub_573730();
    inventory_party.released = false;
    if (give) modern_inventory_give_held(give);
    else if (show) inventory_show_party_member(show);
}

static void inventory_party_load(int64_t actor, SDL_FRect bar)
{
    int weight = item_total_weight(actor), capacity = stat_level_get(actor, STAT_CARRY_WEIGHT);
    float ratio = capacity > 0 ? SDL_clamp((float)weight / capacity, 0.0f, 1.0f) : weight > 0 ? 1.0f : 0.0f;
    fill(bar, (SDL_Color) { 72, 54, 33, 255 });
    bar.w *= ratio;
    if (ratio > 0) fill(bar, critter_encumbrance_level_get(actor) >= ENCUMBRANCE_LEVEL_SIGNIFICANT ? UI_RED : GOLD);
}

/* A plate stands on two pins that go down behind the case: none of them crosses its
 * edge or stands over its steel corners. */
static void inventory_party_pins(SDL_FRect r)
{
    const float corner = 44, width = 6.7f;
    float inset = r.w * .25f, left = r.x + inset, right = r.x + r.w - inset - width;
    float first = inventory_rect.x + corner, last = inventory_rect.x + inventory_rect.w - corner - width;
    left = fmaxf(left, first);
    right = fminf(right, last);
    SDL_Rect above = { 0, 0, (int)canvas_w + 1, (int)inventory_rect.y };
    SDL_SetRenderClipRect(renderer, &above);
    if (right - left < 24) {
        /* Without its name the plate is narrow: one pin in the middle. */
        left = SDL_clamp(r.x + (r.w - width) / 2, first, last);
        right = left;
    }
    game_piece(PIECE_PIN, (SDL_FRect) { left, r.y + r.h - 4, width, 20 });
    if (right > left) game_piece(PIECE_PIN, (SDL_FRect) { right, r.y + r.h - 4, width, 20 });
    SDL_SetRenderClipRect(renderer, NULL);
}

static void draw_inventory_party(const ModernInventory* inv)
{
    int64_t held = inven_ui_drag_item_obj_get();
    for (int i = 0; i < inventory_party.count; i++) {
        int64_t member = inventory_party.members[i];
        SDL_FRect r = inventory_party.tiles[i];
        bool shown = member == inv->pc, over = inside(r, mouse_x, mouse_y);
        int reason = held && !shown ? modern_inventory_give_reason(held, member, 1) : 0;
        bool available = held ? !reason : shown || (inventory_can_switch_member(inv) && inventory_member_ready(member));
        if (drawing_game_window) {
            inventory_party_pins(r);
            game_piece(shown ? PIECE_PLATE_ON : PIECE_PLATE, r);
            if (over && available && !shown) game_piece_tinted(PIECE_PLATE_ON, r, (SDL_Color) { 255, 255, 255, 105 });
        } else if (hud_atlas) hud_button_surface(r, shown, available, false);
        else {
            fill(r, (SDL_Color) { 24, 17, 11, 255 });
            outline(r, shown || (over && available) ? UI_RED : MUTED);
        }
        float side = r.h - 10;
        SDL_FRect portrait = { r.x + 5, r.y + 5, side, side };
        if (!inventory_party.names) portrait.h -= 5;
        if (drawing_game_window) game_piece(PIECE_SMALL_FACE, portrait);
        else fill(portrait, (SDL_Color) { 12, 9, 6, 255 });
        float inset = drawing_game_window ? 2.5f : 1;
        tactical_portrait(member, (SDL_FRect) { portrait.x + inset, portrait.y + inset, portrait.w - 2 * inset, portrait.h - 2 * inset });
        if (!available) fill(portrait, (SDL_Color) { 12, 9, 6, 150 });
        else if (over && held && !shown) fill(portrait, (SDL_Color) { 240, 190, 90, 60 });
        if (!drawing_game_window) outline(portrait, shown || (over && available) ? UI_RED : MUTED);
        if (reason) draw_item_mark(FIT_UNUSABLE, portrait.x + portrait.w - side * .36f, portrait.y - 2, face_mark_side(side));
        const char* name = actor_name(member);
        if (inventory_party.names) {
            SDL_FRect label = { portrait.x + side + 9, r.y + 4, r.w - side - 24, r.h - 18 };
            button_label(BUTTON_FONT, name, label, false,
                available ? drawing_game_window ? shown || over ? GAME_CHOSEN : GAME_TEXT : shown || over ? UI_RED : MENU_IVORY : (SDL_Color) { 128, 114, 88, 255 });
            inventory_party_load(member, (SDL_FRect) { label.x, r.y + r.h - 12, label.w, 4 });
        } else inventory_party_load(member, (SDL_FRect) { portrait.x, r.y + r.h - 9, portrait.w, 4 });
    }
}

/* Drawn last, over the panel. */
static void draw_inventory_party_hint(const ModernInventory* inv)
{
    int64_t held = inven_ui_drag_item_obj_get(), member = inventory_party_at(mouse_x, mouse_y);
    if (!member) return;
    char text[2048];
    SDL_strlcpy(text, actor_name(member), sizeof(text));
    if (held && member != inv->pc) {
        int reason = modern_inventory_give_reason(held, member, 1);
        if (reason) item_reason_text(held, member, reason, false, text, sizeof(text));
        else snprintf(text, sizeof(text), tr("Donner à %s", "Give to %s"), actor_name(member));
    } else if (inventory_party.names) return;
    SDL_FRect last = inventory_party.tiles[inventory_party.count - 1], tile = last;
    for (int i = 0; i < inventory_party.count; i++) {
        if (inventory_party.members[i] == member) tile = inventory_party.tiles[i];
    }
    /* Beside the portraits there is no panel to hide, if it fits. */
    SDL_FRect beside = { last.x + last.w + 16, last.y, inventory_rect.x + inventory_rect.w - last.x - last.w - 20, last.h };
    float width = ceilf(button_text_bounds(0, text).w) + 26, height = fminf(last.h, ceilf(text_line_height()) + 16);
    if (drawing_game_window && width <= beside.w) {
        SDL_FRect tip = { beside.x, beside.y + (beside.h - height) / 2, width, height };
        hud_slip(tip);
        button_label(0, text, (SDL_FRect) { tip.x + 12, tip.y + 4, tip.w - 24, tip.h - 8 }, true, slip_sheet ? GAME_TEXT : GOLD);
    } else if (!inventory_party.names && button_text_bounds(BUTTON_FONT, text).w + 2 <= beside.w)
        button_label(BUTTON_FONT, text, beside, false, MENU_IVORY);
    else {
        float center = tile.x + tile.w / 2;
        if (held) {
            /* Clear of the item, drawn below and to the right of the pointer. */
            float half = fminf(510, ceilf(button_text_bounds(0, text).w) + 24) / 2;
            center = mouse_x + 92 + half;
            if (center + half > canvas_w - 8) center = mouse_x - half;
        }
        hud_control_hint(text, tile, center, 510);
    }
}
