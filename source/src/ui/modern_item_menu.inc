/* Menu of an inventory item: right-click, or X on a controller. It keeps its own
 * rows outside buttons[], so the panel's focus order below does not change. */
enum { ITEM_MENU_USE = -1, ITEM_MENU_DROP = -2, ITEM_MENU_PREVIOUS = -3, ITEM_MENU_NEXT = -4, ITEM_MENU_NOTHING = -5, ITEM_MENU_ASSIGN = -6 };
enum { ITEM_MENU_ROWS = 8, ITEM_MENU_PARTY = 129 };

typedef struct ItemMenuRow {
    SDL_FRect rect;
    int choice; /* A party member's index or an ITEM_MENU_* value. */
    bool enabled;
} ItemMenuRow;

static struct {
    int64_t item, actor, to;
    float x, y, width, height;
    bool combat, pressed_down;
    bool pad, assign; /* Opened by the controller, which can also offer a quick slot. */
    int focus;        /* Its highlighted option, as in ItemMenuRow. */
    int page, pressed, choice; /* The option chosen, applied by the next tick to `to`. */
    Uint8 button;
} item_menu;
/* Set while the button that dismissed the menu is still held. */
static Uint8 item_menu_swallow;

static bool item_menu_combat(void)
{
    return combat_turn_based_is_active() || combat_realtime_active();
}

static void item_menu_close(void)
{
    item_menu.item = 0;
    item_menu.choice = ITEM_MENU_NOTHING;
    item_menu.pressed_down = false;
}

static bool item_menu_owned(int64_t item, int64_t actor)
{
    int64_t owner;
    return item && obj_handle_is_valid(item) && actor && obj_handle_is_valid(actor)
        && item_parent(item, &owner) && owner == actor;
}

/* Everything the open menu depends on. */
static bool item_menu_valid(void)
{
    ModernInventory inv;
    return item_menu.item && enabled && gamepad.active == item_menu.pad && native_panel() == 2 && !mainmenu_ui_is_active()
        && modern_inventory_state(&inv) && inv.mode == INVEN_UI_MODE_INVENTORY && inv.pc == item_menu.actor
        && intgame_mode_get() == INTGAME_MODE_INVEN && !inven_ui_drag_item_obj_get()
        && item_menu.combat == item_menu_combat()
        && item_menu.width == canvas_w && item_menu.height == canvas_h
        && item_menu_owned(item_menu.item, item_menu.actor);
}

static bool item_menu_open_with(int64_t item, bool pad)
{
    ModernInventory inv;
    item_menu_close();
    if (gamepad.active != pad || binding_pressed || mainmenu_ui_is_active() || tig_net_is_active()
        || intgame_mode_get() != INTGAME_MODE_INVEN || inven_ui_drag_item_obj_get()
        || !modern_inventory_state(&inv) || inv.mode != INVEN_UI_MODE_INVENTORY
        || !item_menu_owned(item, inv.pc)) return false;
    item_menu.item = item;
    item_menu.actor = inv.pc;
    item_menu.x = mouse_x;
    item_menu.y = mouse_y;
    item_menu.width = canvas_w;
    item_menu.height = canvas_h;
    item_menu.combat = item_menu_combat();
    item_menu.page = 0;
    item_menu.pad = pad;
    item_menu.assign = false;
    return true;
}

/* False leaves the click to the engine, as in trades and while aiming. */
static bool item_menu_open(int64_t item)
{
    return item_menu_open_with(item, false);
}

/* The hero first, then the companions, without the item's owner. */
static int item_menu_members(int64_t* members)
{
    int64_t list[ITEM_MENU_PARTY];
    list[0] = player_get_local_pc_obj();
    int total = 1 + modern_followers_get(list + 1, ITEM_MENU_PARTY - 1);
    int count = 0;
    for (int i = 0; i < total; i++) {
        if (list[i] && list[i] != item_menu.actor && obj_handle_is_valid(list[i])) members[count++] = list[i];
    }
    return count;
}

static const char* item_menu_action_text(ModernItemAction action)
{
    switch (action) {
    case ITEM_ACTION_EQUIP: return tr("Équiper", "Equip");
    case ITEM_ACTION_TAKE_OFF: return tr("Retirer", "Take off");
    case ITEM_ACTION_READ: return tr("Lire", "Read");
    case ITEM_ACTION_USE: return tr("Utiliser", "Use");
    default: return "";
    }
}

typedef struct ItemMenuLayout {
    SDL_FRect box, header, line;
    ItemMenuRow rows[ITEM_MENU_ROWS + 4];
    int row_count, count, pages, page, per_page;
    int64_t members[ITEM_MENU_PARTY];
    int reasons[ITEM_MENU_ROWS], blocked, drop;
    ModernItemAction action;
    float row_height;
} ItemMenuLayout;

static void item_menu_row(ItemMenuLayout* menu, SDL_FRect rect, int choice, bool enabled)
{
    menu->rows[menu->row_count++] = (ItemMenuRow) { rect, choice, enabled };
}

static SDL_FRect game_tips;

/* The controller's menu ends over the tips on the wood of the window. */
static float item_menu_floor(void)
{
    return item_menu.pad && game_tips.w > 0 && game_tips.y > canvas_h / 2 ? game_tips.y - 4 : canvas_h;
}

/* The first option lies under the pointer that opened the menu. Near the
 * bottom the menu is reversed, so this holds there too. Without one, no other
 * option takes its place: a second click must never give or drop the item. */
static ItemMenuLayout item_menu_layout(void)
{
    ItemMenuLayout menu = { 0 };
    const float pad = 8, separator = 11;
    float row = ceilf(fmaxf(36, fmaxf(fonts[BUTTON_FONT].size, text_line_height()) + 10));
    float header = ceilf(text_line_height() + 4);
    menu.row_height = row;
    menu.action = modern_inventory_item_action(item_menu.item);
    menu.count = item_menu_members(menu.members);
    menu.blocked = modern_inventory_give_blocked(item_menu.item);
    menu.drop = modern_inventory_drop_reason(item_menu.item);

    /* As many members per page as fit on one side of the pointer, eight at most. */
    float fixed = 2 * pad + (menu.action ? row : 0) + (item_menu.assign ? row : 0) + header + separator + row;
    float below = canvas_h - 8 - (item_menu.y - pad - row / 2), above = item_menu.y + pad + row / 2 - 8;
    /* The controller has its own highlight, so its menu keeps one order and may move. */
    if (item_menu.pad) below = item_menu_floor() - 16;
    bool reversed = !item_menu.pad && above > below && fixed + SDL_min(menu.count, ITEM_MENU_ROWS) * row > below;
    int per_page = SDL_clamp((int)(((reversed ? above : below) - fixed) / row), 2, ITEM_MENU_ROWS);
    menu.pages = 1;
    if (menu.count > per_page) {
        per_page--; /* The arrows take a row. */
        menu.pages = (menu.count + per_page - 1) / per_page;
    }
    int page = SDL_clamp(item_menu.page, 0, menu.pages - 1);
    int first = page * per_page;
    menu.page = page;
    menu.per_page = per_page;
    int shown = SDL_min(per_page, menu.count - first);
    /* Every page has the same height, so the arrows stay in place. */
    int slots = menu.pages > 1 ? per_page + 1 : shown;

    float width = 230;
    char text[2048];
    if (menu.action) width = fmaxf(width, button_text_bounds(BUTTON_FONT, item_menu_action_text(menu.action)).w + 2 * pad + 56);
    if (item_menu.assign) width = fmaxf(width, button_text_bounds(BUTTON_FONT, tr("Affecter un raccourci", "Assign quick slot")).w + 2 * pad + 56);
    for (int i = 0; i < shown; i++) {
        int64_t to = menu.members[first + i];
        menu.reasons[i] = menu.blocked ? menu.blocked : modern_inventory_give_reason(item_menu.item, to, 1);
        float need = button_text_bounds(BUTTON_FONT, actor_name(to)).w + 2 * pad + row + 14;
        if (!menu.blocked && menu.reasons[i]) {
            item_reason_text(item_menu.item, to, menu.reasons[i], false, text, sizeof(text));
            need += button_text_bounds(0, text).w + 20;
        }
        width = fmaxf(width, need);
    }
    if (menu.blocked && menu.count) {
        item_reason_text(item_menu.item, item_menu.actor, menu.blocked, false, text, sizeof(text));
        width = fmaxf(width, button_text_bounds(0, tr("Envoyer à", "Send to")).w + button_text_bounds(0, text).w + 2 * pad + 32);
    }
    if (menu.drop) {
        item_reason_text(item_menu.item, item_menu.actor, menu.drop, false, text, sizeof(text));
        width = fmaxf(width, button_text_bounds(BUTTON_FONT, tr("Déposer", "Drop")).w + button_text_bounds(0, text).w + 2 * pad + row + 34);
    }
    width = ceilf(fminf(width, fminf(600, canvas_w - 16)));

    bool actions = menu.action || item_menu.assign;
    float height = 2 * pad + (menu.action ? row : 0) + (item_menu.assign ? row : 0) + (menu.count ? header + slots * row : 0)
        + (actions || menu.count ? separator : 0) + row;
    float lead = menu.action ? row : menu.count && !reversed ? header : -pad;
    float x = SDL_clamp(item_menu.x - 22, 8.f, fmaxf(8, canvas_w - width - 8));
    float y = item_menu.y - pad - lead / 2;
    if (reversed) y = item_menu.y + pad + lead / 2 - height;
    y = SDL_clamp(y, 8.f, fmaxf(8, item_menu_floor() - height - 8));
    menu.box = (SDL_FRect) { x, y, width, height };

    float inner = width - 2 * pad, at = y + pad;
    SDL_FRect action = { x + pad, at, inner, row }, drop = action;
    if (reversed) {
        drop.y = at;
        at += row;
        menu.line = (SDL_FRect) { x + pad + 4, at + 5, inner - 8, 2 };
        if (menu.action || menu.count) at += separator;
    } else {
        if (menu.action) at += row;
        if (item_menu.assign) {
            item_menu_row(&menu, (SDL_FRect) { x + pad, at, inner, row }, ITEM_MENU_ASSIGN, true);
            at += row;
        }
    }
    if (menu.count) {
        menu.header = (SDL_FRect) { x + pad + 6, at, inner - 12, header };
        at += header;
        for (int i = 0; i < shown; i++) {
            item_menu_row(&menu, (SDL_FRect) { x + pad, at + i * row, inner, row }, first + i, menu.reasons[i] == 0);
        }
        if (menu.pages > 1) {
            float pager = at + per_page * row;
            item_menu_row(&menu, (SDL_FRect) { x + pad, pager, 48, row }, ITEM_MENU_PREVIOUS, page > 0);
            item_menu_row(&menu, (SDL_FRect) { x + pad + inner - 48, pager, 48, row }, ITEM_MENU_NEXT, page + 1 < menu.pages);
        }
        at += slots * row;
    }
    if (reversed) {
        action.y = at;
    } else {
        if (actions || menu.count) {
            menu.line = (SDL_FRect) { x + pad + 4, at + 5, inner - 8, 2 };
            at += separator;
        }
        drop.y = at;
    }
    if (menu.action) item_menu_row(&menu, action, ITEM_MENU_USE, true);
    item_menu_row(&menu, drop, ITEM_MENU_DROP, menu.drop == 0);
    return menu;
}

static int item_menu_hit(const ItemMenuLayout* menu, float x, float y)
{
    for (int i = 0; i < menu->row_count; i++) {
        if (inside(menu->rows[i].rect, x, y)) return menu->rows[i].enabled ? menu->rows[i].choice : ITEM_MENU_NOTHING;
    }
    return ITEM_MENU_NOTHING;
}

/* The panel below neither follows the pointer nor loses the item's highlight. */
static void item_menu_hold_pointer(void)
{
    if (!item_menu_valid()) return;
    mouse_x = item_menu.x;
    mouse_y = item_menu.y;
}

static void item_menu_page(const ItemMenuLayout* menu, int step)
{
    item_menu.page = SDL_clamp(item_menu.page + step, 0, menu->pages - 1);
}

/* The controller's order, from the top: the actions, everyone on every page, Drop. */
static void item_menu_step(int step)
{
    ItemMenuLayout menu = item_menu_layout();
    int order[ITEM_MENU_PARTY + 3], count = 0, at = 0;
    if (menu.action) order[count++] = ITEM_MENU_USE;
    if (item_menu.assign) order[count++] = ITEM_MENU_ASSIGN;
    for (int i = 0; i < menu.count; i++) order[count++] = i;
    order[count++] = ITEM_MENU_DROP;
    for (int i = 0; i < count; i++) {
        if (order[i] == item_menu.focus) at = i;
    }
    item_menu.focus = order[SDL_clamp(at + step, 0, count - 1)];
    if (item_menu.focus >= 0) item_menu.page = item_menu.focus / menu.per_page;
}

/* To the first person on the next or previous page. */
static void item_menu_turn(int step)
{
    ItemMenuLayout menu = item_menu_layout();
    int page = SDL_clamp(menu.page + step, 0, menu.pages - 1);
    if (page == menu.page) return;
    item_menu.page = page;
    item_menu.focus = page * menu.per_page;
}

/* Puts the highlighted option in item_menu.choice, unless it is greyed. */
static bool item_menu_confirm(void)
{
    ItemMenuLayout menu = item_menu_layout();
    for (int i = 0; i < menu.row_count; i++) {
        if (menu.rows[i].choice != item_menu.focus || !menu.rows[i].enabled) continue;
        item_menu.choice = item_menu.focus;
        item_menu.to = item_menu.focus >= 0 ? menu.members[item_menu.focus] : 0;
        return true;
    }
    return false;
}

/* Starts on the first option. */
static bool item_menu_open_pad(int64_t item, bool assign)
{
    if (!item_menu_open_with(item, true)) return false;
    item_menu.assign = assign;
    ItemMenuLayout menu = item_menu_layout();
    item_menu.focus = menu.action ? ITEM_MENU_USE : assign ? ITEM_MENU_ASSIGN : menu.count ? 0 : ITEM_MENU_DROP;
    return true;
}

static bool item_menu_event(SDL_Event* event)
{
    if (event->type == SDL_EVENT_WINDOW_FOCUS_LOST) {
        item_menu_close();
        item_menu_swallow = 0;
        return false;
    }
    bool down = event->type == SDL_EVENT_MOUSE_BUTTON_DOWN, up = event->type == SDL_EVENT_MOUSE_BUTTON_UP;
    if (item_menu_swallow && up && event->button.button == item_menu_swallow) {
        item_menu_swallow = 0;
        return true;
    }
    if (down) item_menu_swallow = 0;
    if (!item_menu.item) return false;
    if (!item_menu_valid()) {
        item_menu_close();
        return false;
    }
    if (event->type == SDL_EVENT_KEY_DOWN) {
        item_menu_close();
        /* Escape only closes the menu. Other keys keep their meaning. */
        return event->key.scancode == SDL_SCANCODE_ESCAPE;
    }
    /* Moving the mouse hands over to it, which closes the controller's menu. */
    if (item_menu.pad) return false;

    int ww, wh;
    SDL_GetWindowSize(window, &ww, &wh);
    if (ww <= 0 || wh <= 0) return false;
    if (event->type == SDL_EVENT_MOUSE_MOTION) {
        mouse_x = event->motion.x * canvas_w / ww;
        mouse_y = event->motion.y * canvas_h / wh;
        return true;
    }
    if (event->type == SDL_EVENT_MOUSE_WHEEL) {
        ItemMenuLayout menu = item_menu_layout();
        float delta = event->wheel.direction == SDL_MOUSEWHEEL_FLIPPED ? -event->wheel.y : event->wheel.y;
        if (delta) item_menu_page(&menu, delta > 0 ? -1 : 1);
        return true;
    }
    if (!down && !up) return false;
    mouse_x = event->button.x * canvas_w / ww;
    mouse_y = event->button.y * canvas_h / wh;
    ItemMenuLayout menu = item_menu_layout();
    int choice = item_menu_hit(&menu, mouse_x, mouse_y);
    if (down) {
        item_menu.pressed_down = false;
        if (!inside(menu.box, mouse_x, mouse_y)) {
            item_menu_close();
            item_menu_swallow = event->button.button;
        } else if (event->button.button == SDL_BUTTON_LEFT || event->button.button == SDL_BUTTON_RIGHT) {
            item_menu.pressed_down = true;
            item_menu.pressed = choice;
            item_menu.button = event->button.button;
        }
    } else if (item_menu.pressed_down && event->button.button == item_menu.button) {
        item_menu.pressed_down = false;
        if (choice != item_menu.pressed) return true;
        if (choice == ITEM_MENU_PREVIOUS || choice == ITEM_MENU_NEXT) item_menu_page(&menu, choice == ITEM_MENU_NEXT ? 1 : -1);
        else {
            item_menu.choice = choice;
            item_menu.to = choice >= 0 ? menu.members[choice] : 0;
        }
    }
    return true;
}

/* The engine moves objects between frames, not inside the event filter. */
static void item_menu_tick(void)
{
    if (!item_menu.item) return;
    if (!item_menu_valid()) {
        item_menu_close();
        return;
    }
    int choice = item_menu.choice;
    if (choice == ITEM_MENU_NOTHING) return;
    int64_t item = item_menu.item, to = item_menu.to;
    item_menu_close();
    if (choice == ITEM_MENU_USE) modern_inventory_item_act(item);
    else if (choice == ITEM_MENU_DROP) modern_inventory_drop(item);
    else if (choice >= 0) modern_inventory_give(item, to);
}

static void item_menu_portrait(int64_t to, SDL_FRect rect, bool available)
{
    if (drawing_game_window) game_piece(PIECE_SMALL_FACE, rect);
    else fill(rect, (SDL_Color) { 12, 9, 6, 255 });
    float inset = drawing_game_window ? 2.5f : 1;
    tactical_portrait(to, (SDL_FRect) { rect.x + inset, rect.y + inset, rect.w - 2 * inset, rect.h - 2 * inset });
    if (!available) fill(rect, (SDL_Color) { 12, 9, 6, 150 });
    if (!drawing_game_window) outline(rect, MUTED);
}

static void item_menu_reason(int reason, int64_t to, SDL_FRect area)
{
    char text[2048];
    item_reason_text(item_menu.item, to, reason, false, text, sizeof(text));
    float width = fminf(area.w, button_text_bounds(0, text).w + 1);
    button_label(0, text, (SDL_FRect) { area.x + area.w - width, area.y, width, area.h }, false, (SDL_Color) { 214, 96, 74, 255 });
}

static void item_menu_line(SDL_FRect line)
{
    if (slip_sheet) hud_slip_line(line.x, line.y, line.w);
    else fill(line, (SDL_Color) { 122, 92, 48, 255 });
}

static void draw_item_menu(void)
{
    ItemMenuLayout menu = item_menu_layout();
    const SDL_Color ivory = MENU_IVORY, faded = { 128, 114, 88, 255 };
    /* The wood alone would let the item grid show through. */
    if (!slip_sheet) fill(menu.box, (SDL_Color) { 14, 9, 6, 255 });
    hud_slip(menu.box);
    if (menu.line.w > 0) item_menu_line(menu.line);
    if (menu.count) {
        const char* title = tr("Envoyer à", "Send to");
        SDL_FRect head = menu.header;
        float width = fminf(head.w, button_text_bounds(0, title).w + 1);
        button_label(0, title, (SDL_FRect) { head.x, head.y, width, head.h }, false, MUTED);
        SDL_FRect rest = { head.x + width + 12, head.y, head.w - width - 12, head.h };
        if (menu.blocked) item_menu_reason(menu.blocked, item_menu.actor, rest);
        else item_menu_line((SDL_FRect) { rest.x, rest.y + rest.h / 2, rest.w, 2 });
    }
    int member = 0;
    for (int i = 0; i < menu.row_count; i++) {
        const ItemMenuRow* row = &menu.rows[i];
        SDL_FRect r = row->rect;
        bool over = item_menu.pad ? row->choice == item_menu.focus : row->enabled && inside(r, mouse_x, mouse_y);
        bool turn = row->choice == ITEM_MENU_PREVIOUS || row->choice == ITEM_MENU_NEXT;
        /* Red light from thread to thread, as on the slip of any menu. */
        if (over && slip_sheet && row->enabled) game_row_light(turn ? r : (SDL_FRect) { menu.box.x + 4, r.y, menu.box.w - 8, r.h });
        else if (over) {
            fill(r, row->enabled ? (SDL_Color) { 112, 24, 18, 235 } : (SDL_Color) { 46, 34, 24, 235 });
            outline(r, row->enabled ? UI_RED : MUTED);
        }
        SDL_Color color = row->enabled ? slip_sheet && over ? GAME_CHOSEN : ivory : faded;
        if (turn) {
            control_symbol(r, row->choice == ITEM_MENU_NEXT ? ">" : "<", row->enabled, over);
            continue;
        }
        float side = menu.row_height - 6;
        SDL_FRect label = { r.x + side + 14, r.y + 2, r.w - side - 20, r.h - 4 };
        const char* text;
        int reason = 0;
        int64_t who = item_menu.actor;
        char name[1024];
        if (row->choice >= 0) {
            who = menu.members[row->choice];
            /* A shared reason is written once, beside the title. */
            reason = menu.blocked ? 0 : menu.reasons[member];
            member++;
            SDL_FRect portrait = { r.x + 4, r.y + 3, side, side };
            item_menu_portrait(who, portrait, row->enabled);
            if (!row->enabled) draw_item_mark(FIT_UNUSABLE, portrait.x + side - side * .4f, portrait.y - 1, face_mark_side(side));
            SDL_strlcpy(name, actor_name(who), sizeof(name));
            text = name;
        } else if (row->choice == ITEM_MENU_DROP) {
            text = tr("Déposer", "Drop");
            reason = menu.drop;
        } else if (row->choice == ITEM_MENU_ASSIGN) {
            text = tr("Affecter un raccourci", "Assign quick slot");
        } else {
            text = item_menu_action_text(menu.action);
        }
        if (reason) {
            float width = fminf(button_text_bounds(BUTTON_FONT, text).w + 1, label.w * .5f);
            item_menu_reason(reason, who, (SDL_FRect) { label.x + width + 16, label.y, label.w - width - 16, label.h });
            label.w = width;
        }
        button_label(BUTTON_FONT, text, label, false, color);
    }
    if (menu.pages > 1) {
        char pages[32];
        snprintf(pages, sizeof(pages), "%d / %d", SDL_clamp(item_menu.page, 0, menu.pages - 1) + 1, menu.pages);
        for (int i = 0; i < menu.row_count; i++) {
            if (menu.rows[i].choice != ITEM_MENU_PREVIOUS) continue;
            SDL_FRect r = menu.rows[i].rect;
            button_label(0, pages, (SDL_FRect) { r.x + r.w, r.y, menu.box.w - 16 - 2 * r.w, r.h }, true, MUTED);
        }
    }
}
