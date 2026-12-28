/* Look through the party's character sheets without closing the panel. Reading a
 * sheet needs no control of its character: only the view moves, and it returns
 * when the panel closes. */
static bool sheet_member_return;

/* The character whose sheet comes next, or null when switching is unavailable. */
static int64_t sheet_member_next(bool next, int* slot, int* count)
{
    int64_t hero = player_get_local_pc_obj();
    int64_t shown = modern_charedit_object();
    if (!play_sheet() || !shown || !hero || critter_is_dead(hero) || portrait_editor.active
        || tig_net_is_active() || dialog_ui_is_local_pc_in_dialog()) return OBJ_HANDLE_NULL;
    int64_t target = party_member_step(shown, next, slot, count);
    /* In turns, the hero's sheet only opens during the hero's own turn. */
    if (target == hero && combat_turn_based_is_active() && combat_input_actor() != hero)
        target = party_member_step(hero, next, slot, count);
    return target == shown ? OBJ_HANDLE_NULL : target;
}

/* The lesson on portraits has the player click the hero's face to change it. */
static bool sheet_face_switches(void)
{
    int slot, count;
    return tutorial_step != TUTORIAL_PORTRAIT && sheet_member_next(true, &slot, &count);
}

/* The same rights as when opening each sheet: read-only for the hero in turns,
 * and charedit_open decides for companions. */
static bool sheet_member_open(int64_t obj)
{
    return charedit_open(obj, obj == player_get_local_pc_obj() && !combat_turn_based_is_active()
        ? CHAREDIT_MODE_ACTIVE : CHAREDIT_MODE_PASSIVE);
}

/* Points are spent as they are allocated. Closing the sheet keeps them, so
 * switching closes it in the same way before opening the next one. */
static void sheet_switch_member(bool next)
{
    int slot, count;
    int64_t shown = modern_charedit_object();
    int64_t target = sheet_member_next(next, &slot, &count);
    if (!target) return;
    message_text[0] = 0;
    charedit_close();
    if (!sheet_member_open(target) && !sheet_member_open(shown)) return;
    sheet_member_return = true;
    modern_pad_log("sheet-member", slot, count);
}

static void sheet_member_tick(int panel)
{
    if (!sheet_member_return || panel == 1) return;
    sheet_member_return = false;
    if (mainmenu_ui_is_active()) return;
    int64_t actor = combat_input_actor();
    if (actor) location_origin_set(obj_field_int64_get(actor, OBJ_F_LOCATION));
}
