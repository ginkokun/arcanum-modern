#!/usr/bin/env python3
"""Switch between party inventories, then give control back on closing."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
members = (ui / "modern_inventory_members.inc").read_text(encoding="utf-8")

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum { INVEN_UI_MODE_INVENTORY, INVEN_UI_MODE_BARTER, INTGAME_MODE_MAIN = 0, INTGAME_MODE_QUANTITY, INTGAME_MODE_INVEN,
    INTGAME_MODE_ITEM, OBJ_F_CRITTER_FLAGS, OBJ_F_SPELL_FLAGS, OBJ_F_LOCATION, OCF_FLEEING = 1, OCF_SPELL_FLEE = 2,
    OCF_SURRENDERED = 4, OSF_MIND_CONTROLLED = 8 };
#define OBJ_HANDLE_NULL 0
typedef struct { int64_t pc; int mode; } ModernInventory;
enum { HERO = 1, ANNA, BORIS, CARL };
static int64_t selected, opened, held, camera, refuse;
static int mode, party_count = 3, party_page, inventory_detail_scroll, inventory_compare_scroll, opens;
static int64_t inventory_detail_object;
static int inventory_details;
static bool turns, realtime, menu, dead[8], fleeing[8], searching;
static bool modern_inventory_state(ModernInventory* inv)
{ if (!opened) return false; inv->pc = opened; inv->mode = mode == INTGAME_MODE_ITEM ? INVEN_UI_MODE_BARTER : INVEN_UI_MODE_INVENTORY; return true; }
static int intgame_mode_get(void) { return mode; }
static int64_t inven_ui_drag_item_obj_get(void) { return held; }
static bool combat_turn_based_is_active(void) { return turns; }
static bool combat_realtime_active(void) { return realtime; }
static bool mainmenu_ui_is_active(void) { return menu; }
static int64_t player_get_local_pc_obj(void) { return HERO; }
static bool obj_handle_is_valid(int64_t obj) { return obj != 0; }
static int modern_followers_get(int64_t* list, int limit)
{ assert(limit >= 3); for (int i = 0; i < party_count; i++) list[i] = ANNA + i; return party_count; }
static bool critter_is_dead(int64_t obj) { return dead[obj]; }
static bool critter_is_active(int64_t obj) { return !dead[obj]; }
static bool critter_can_command_familiar(int64_t obj) { (void)obj; return false; }
static int obj_field_int32_get(int64_t obj, int field) { return field == OBJ_F_CRITTER_FLAGS && fleeing[obj] ? OCF_FLEEING : 0; }
static int64_t obj_field_int64_get(int64_t obj, int field) { assert(field == OBJ_F_LOCATION); return obj * 100; }
static void location_origin_set(int64_t loc) { camera = loc; }
static int64_t modern_party_selected(void) { return turns ? 0 : selected; }
static bool modern_party_select(int64_t obj) { if (obj && obj == refuse) return false; selected = obj; return true; }
static int64_t combat_input_actor(void) { return selected ? selected : HERO; }
static void inventory_search_focus(bool on) { searching = on; }
static void modern_inventory_action(int action) { assert(action == 0 && !held); opened = 0; mode = INTGAME_MODE_MAIN; }
static bool inven_ui_open(int64_t obj, int64_t target, int kind)
{ assert(!target && kind == INVEN_UI_MODE_INVENTORY && !opened && obj == combat_input_actor()); opened = obj; mode = INTGAME_MODE_INVEN; opens++; return true; }
static int party_companion_rows(void) { return 2; }
static void modern_pad_log(const char* event, int a, int b) { (void)event; (void)a; (void)b; }
""" + members + r"""
static void open(int64_t who) { selected = who == HERO ? 0 : who; opened = who; mode = INTGAME_MODE_INVEN; inventory_member_tick(2); }
static void shut(void) { modern_inventory_action(0); inventory_member_tick(0); }
static void blocked(void)
{
    ModernInventory inv;
    int64_t who = opened, was = selected; int count = opens;
    assert(!modern_inventory_state(&inv) || !inventory_can_switch_member(&inv));
    inventory_switch_member(true, true);
    assert(opened == who && selected == was && opens == count);
}
int main(void)
{
    ModernInventory inv;
    /* Round trip in both directions, then control returns to the hero. */
    open(HERO); searching = true;
    assert(modern_inventory_state(&inv) && inventory_can_switch_member(&inv));
    assert(inventory_switch_member(true, true) && opened == ANNA && selected == ANNA && camera == 200 && !searching);
    inventory_member_tick(2);
    inventory_switch_member(true, true); assert(opened == BORIS);
    inventory_switch_member(true, true); assert(opened == CARL && party_page == 1);
    inventory_switch_member(true, true); assert(opened == HERO && !selected);
    inventory_switch_member(false, true); assert(opened == CARL);
    shut(); assert(!selected && camera == 100);

    /* A companion who was in control gets it back; a later choice wins. */
    open(BORIS); inventory_switch_member(true, true); shut(); assert(selected == BORIS && camera == 300);
    open(HERO); inventory_switch_member(true, true); selected = CARL; shut(); assert(selected == CARL);
    open(BORIS); inventory_switch_member(true, true); inventory_switch_member(false, true); assert(opened == BORIS);
    camera = 0; shut(); assert(selected == BORIS && camera == 0);

    /* Choosing a target for an item keeps its user in control until it ends. */
    open(HERO); inventory_switch_member(true, true); opened = 0; mode = INTGAME_MODE_ITEM;
    inventory_member_tick(0); assert(selected == ANNA);
    opened = ANNA; mode = INTGAME_MODE_INVEN; inventory_member_tick(2); assert(selected == ANNA);
    shut(); assert(!selected);

    /* The gamepad keeps the character it ends on. */
    open(HERO); inventory_switch_member(true, true); inventory_switch_member(true, false); shut(); assert(selected == BORIS);

    /* Combat and menus take over control on their own terms. */
    open(HERO); inventory_switch_member(true, true); opened = 0; mode = INTGAME_MODE_MAIN; realtime = true;
    inventory_member_tick(0); realtime = false; inventory_member_tick(0); assert(selected == ANNA);
    open(HERO); inventory_switch_member(true, true); opened = 0; mode = INTGAME_MODE_MAIN; turns = true;
    inventory_member_tick(0); turns = false; inventory_member_tick(0); assert(selected == ANNA);

    /* Unavailable members are skipped; a refusal reopens the same inventory. */
    open(HERO); dead[ANNA] = fleeing[BORIS] = true;
    inventory_switch_member(true, true); assert(opened == CARL); shut();
    dead[ANNA] = fleeing[BORIS] = false;
    open(HERO); refuse = ANNA; inventory_switch_member(true, true); assert(opened == HERO && !selected); refuse = 0;

    /* Straight to one person, with the same limits, then control returns. */
    open(HERO); inventory_show_party_member(CARL); assert(opened == CARL && selected == CARL && party_page == 1);
    inventory_show_party_member(HERO); assert(opened == HERO && !selected);
    inventory_show_party_member(BORIS); opens = 0; inventory_show_party_member(BORIS); assert(!opens);
    shut(); assert(!selected);
    open(HERO); fleeing[ANNA] = true; inventory_show_party_member(ANNA); assert(opened == HERO); fleeing[ANNA] = false;
    inventory_show_party_member(7); assert(opened == HERO);
    held = 9; inventory_show_party_member(ANNA); held = 0; turns = true; inventory_show_party_member(ANNA); turns = false;
    mode = INTGAME_MODE_QUANTITY; inventory_show_party_member(ANNA); mode = INTGAME_MODE_INVEN; assert(opened == HERO);

    held = 9; blocked(); held = 0;
    turns = true; blocked(); turns = false;
    realtime = true; blocked(); realtime = false;
    mode = INTGAME_MODE_QUANTITY; blocked(); mode = INTGAME_MODE_INVEN;
    party_count = 0; blocked(); party_count = 3;
    mode = INTGAME_MODE_ITEM; assert(!inventory_switch_member(true, true)); blocked();
    opened = 0; assert(!inventory_switch_member(true, true));
    puts("PASS: party inventory order, returned control, item targeting, gamepad, combat, refusals and blocked states");
}
"""

with tempfile.TemporaryDirectory(prefix="arcanum-members-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], cwd=path, check=True)
