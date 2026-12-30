/* What the item menu does with an item of the inventory shown. Included by
 * inven_ui.c. Every action checks again, since a menu or the amount window may
 * have been open for a while. */
enum { INVENTORY_GIVE = 0x40 }; /* The amount window counts a gift. */

static bool inventory_item_owned(int64_t item)
{
    int64_t owner;
    return inven_ui_created && inven_ui_mode == INVEN_UI_MODE_INVENTORY && !tig_net_is_active()
        && item != OBJ_HANDLE_NULL && obj_handle_is_valid(item)
        && item_parent(item, &owner) && owner == inven_ui_pc_obj;
}

ModernItemAction modern_inventory_item_action(int64_t item)
{
    if (!inventory_item_owned(item)) return ITEM_ACTION_NONE;
    int from = item_inventory_location_get(item);
    if (IS_WEAR_INV_LOC(from)) return ITEM_ACTION_TAKE_OFF;
    if (IS_WEAR_INV_LOC(item_location_get(item))) {
        return from >= 0 && !IS_HOTKEY_INV_LOC(from) ? ITEM_ACTION_EQUIP : ITEM_ACTION_NONE;
    }
    if (sub_462C30(inven_ui_pc_obj, item) != ITEM_CANNOT_OK) return ITEM_ACTION_NONE;
    return obj_field_int32_get(item, OBJ_F_TYPE) == OBJ_TYPE_WRITTEN ? ITEM_ACTION_READ : ITEM_ACTION_USE;
}

static void inventory_item_refresh(void)
{
    if (!inven_ui_created) return;
    item_inventory_slots_get(inven_ui_pc_obj, dword_68111C);
    redraw_inven(false);
    if (inven_ui_drag_item_obj == OBJ_HANDLE_NULL) intgame_refresh_cursor();
}

/* As in the use box, grenades are thrown and an item that needs a target asks
 * for one. Food, potions and the rest act on their owner. */
static void inventory_item_use(int64_t item)
{
    if (combat_turn_based_is_active() && combat_turn_based_whos_turn_get() != inven_ui_pc_obj) return;
    if (inven_ui_scroll_refused(item)) return;
    unsigned int flags = obj_field_int32_get(item, OBJ_F_ITEM_FLAGS);
    if ((flags & OIF_USE_IS_THROW) != 0) {
        qword_681450 = inven_ui_pc_obj;
        sub_5788C0(item, OBJ_HANDLE_NULL, -1, 0x4);
        return;
    }
    bool aimed = (flags & OIF_NEEDS_TARGET) != 0 && obj_field_int32_get(item, OBJ_F_TYPE) != OBJ_TYPE_FOOD;
    item_use_on_obj(inven_ui_pc_obj, item, aimed ? OBJ_HANDLE_NULL : inven_ui_pc_obj);
}

void modern_inventory_item_act(int64_t item)
{
    if (inven_ui_drag_item_obj != OBJ_HANDLE_NULL) return;
    switch (modern_inventory_item_action(item)) {
    case ITEM_ACTION_EQUIP:
    case ITEM_ACTION_TAKE_OFF:
        modern_inventory_gamepad_equip(item);
        break;
    case ITEM_ACTION_READ:
    case ITEM_ACTION_USE:
        inventory_item_use(item);
        inventory_item_refresh();
        break;
    case ITEM_ACTION_NONE:
        break;
    }
}

/* What keeps the item from going to anyone, or ITEM_CANNOT_OK. */
int modern_inventory_give_blocked(int64_t item)
{
    if (!inventory_item_owned(item)) return ITEM_GIVE_REFUSED;
    if (combat_turn_based_is_active() || combat_realtime_active()) return ITEM_GIVE_COMBAT;
    return item_check_remove(item);
}

/* Read-only. A stack is judged for the amount given, one unit until it is known. */
int modern_inventory_give_reason(int64_t item, int64_t to, int quantity)
{
    int64_t hero = player_get_local_pc_obj();
    int reason = modern_inventory_give_blocked(item);
    if (reason != ITEM_CANNOT_OK) return reason;
    if (to == OBJ_HANDLE_NULL || to == inven_ui_pc_obj || !obj_handle_is_valid(to)
        || (to != hero && critter_pc_leader_get(to) != hero)
        || (obj_field_int32_get(to, OBJ_F_FLAGS) & (OF_OFF | OF_DESTROYED)) != 0) return ITEM_GIVE_REFUSED;
    /* A summoned creature vanishes with everything it carries. */
    if (critter_is_dead(to) || (obj_field_int32_get(to, OBJ_F_SPELL_FLAGS) & OSF_SUMMONED) != 0) return ITEM_GIVE_REFUSED;

    int quantity_field;
    if (sub_462410(item, &quantity_field) == -1) return item_check_insert(item, to, NULL);
    int owned = obj_field_int32_get(item, quantity_field);
    if (quantity < 1 || quantity > owned) return ITEM_GIVE_REFUSED;
    obj_field_int32_set(item, quantity_field, quantity);
    reason = item_check_insert(item, to, NULL);
    obj_field_int32_set(item, quantity_field, owned);
    return reason;
}

static void inventory_give_refused(int64_t item, int64_t to, int reason)
{
    if (reason > 0) inven_ui_refused(item, to, reason);
    else modern_ui_item_refused(item, to, reason);
}

/* The dragging code cannot do this: outside a trade its target is nobody. */
static void inventory_give_now(int64_t item, int64_t to, int quantity)
{
    int64_t from = inven_ui_pc_obj;
    int reason = modern_inventory_give_reason(item, to, quantity);
    if (reason == ITEM_CANNOT_OK) {
        /* The item may be merged into a stack or a key ring. */
        int sound_id = sfx_item_sound(item, to, OBJ_HANDLE_NULL, ITEM_SOUND_DROP);
        bool given;
        switch (obj_field_int32_get(item, OBJ_F_TYPE)) {
        case OBJ_TYPE_GOLD:
            given = item_gold_transfer(from, to, quantity, item);
            break;
        case OBJ_TYPE_AMMO:
            given = item_ammo_transfer(from, to, quantity, obj_field_int32_get(item, OBJ_F_AMMO_TYPE), item);
            break;
        default:
            given = item_transfer_ex(item, to, -1);
            break;
        }
        if (given) {
            gsound_play_sfx(sound_id, 1);
            modern_ui_item_moved();
        } else {
            /* An item script can say no without a word. */
            reason = modern_inventory_give_reason(item, to, quantity);
            if (reason == ITEM_CANNOT_OK) reason = ITEM_GIVE_REFUSED;
        }
    }
    if (reason != ITEM_CANNOT_OK) inventory_give_refused(item, to, reason);
    inventory_item_refresh();
}

/* Gives the item shown to another party member, however far away. */
void modern_inventory_give(int64_t item, int64_t to)
{
    if (inven_ui_drag_item_obj != OBJ_HANDLE_NULL || intgame_mode_get() != INTGAME_MODE_INVEN) return;
    int reason = modern_inventory_give_reason(item, to, 1);
    if (reason != ITEM_CANNOT_OK) {
        inventory_give_refused(item, to, reason);
        return;
    }
    int quantity_field;
    if (sub_462410(item, &quantity_field) != -1 && obj_field_int32_get(item, quantity_field) > 1) {
        qword_739F68 = item;
        qword_739F70 = inven_ui_pc_obj;
        qword_739F78 = to;
        dword_739F80 = -1;
        dword_739F84 = -1;
        dword_739F60 = INVENTORY_GIVE;
        intgame_mode_set(INTGAME_MODE_QUANTITY);
        iso_interface_window_set(ROTWIN_TYPE_QUANTITY);
        intgame_refresh_cursor();
        return;
    }
    inventory_give_now(item, to, 1);
}

/* The item in hand goes back to its place first, so a refusal leaves it there. */
void modern_inventory_give_held(int64_t to)
{
    int64_t item = inven_ui_drag_item_obj;
    if (!inventory_item_owned(item) || intgame_mode_get() != INTGAME_MODE_INVEN) return;
    dword_68346C = false;
    sub_575770();
    inventory_item_refresh();
    if (to != inven_ui_pc_obj) modern_inventory_give(item, to);
}

/* True when the amount window counted a gift. */
static bool inventory_give_amount(int quantity)
{
    if ((dword_739F60 & INVENTORY_GIVE) == 0) return false;
    dword_739F60 = 0;
    if (quantity > 0 && inven_ui_created && inven_ui_pc_obj == qword_739F70) {
        inventory_give_now(qword_739F68, qword_739F78, quantity);
    }
    return true;
}

int modern_inventory_drop_reason(int64_t item)
{
    return inventory_item_owned(item) ? item_check_remove(item) : ITEM_GIVE_REFUSED;
}

/* The same as releasing the item over the drop box. */
void modern_inventory_drop(int64_t item)
{
    if (inven_ui_drag_item_obj != OBJ_HANDLE_NULL) return;
    int reason = modern_inventory_drop_reason(item);
    if (reason == ITEM_CANNOT_OK) {
        qword_681450 = inven_ui_pc_obj;
        sub_5788C0(item, OBJ_HANDLE_NULL, -1, 0x2);
        if (intgame_mode_get() == INTGAME_MODE_QUANTITY) return;
        /* A script keeps it; nothing else can by now. */
        if (inventory_item_owned(item)) reason = ITEM_CANNOT_NOT_DROPPABLE;
    }
    if (reason != ITEM_CANNOT_OK) inventory_give_refused(item, inven_ui_pc_obj, reason);
    inventory_item_refresh();
}
