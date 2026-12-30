#!/usr/bin/env python3
"""Which controller button does what with an inventory item: X, Y, A, B and the directions."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
pad = (ui / "modern_gamepad_ui.inc").read_text(encoding="utf-8")


def function(signature):
    start = pad.index(signature)
    return pad[start:pad.index("\n}", start) + 3]


start = pad.index("    if(modal && (native_panel()==2 || native_panel()==5) && (pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_WEST))) {")
west = pad[start:pad.index("\n    }\n", start) + 7]
tick = pad[pad.index("static void pad_ui_tick(void)"):]
# B closes the menu first, and an open menu takes every other button.
cancel = function("static void pad_cancel(void)")
assert "".join(cancel.split()).index("item_menu_close();return;") < "".join(cancel.split()).index("inven_ui_drag_item_obj_get()")
tick_tokens = "".join(tick.split())
assert tick_tokens.index("pad_cancel();return;") < tick_tokens.index("if(item_menu_valid()){pad_item_menu_tick(pressed,now);return;}") \
    < tick_tokens.index("if(pad_binding.type){") < tick_tokens.index("SDL_GAMEPAD_BUTTON_WEST")
# Y still acts at once.
assert "SDL_GAMEPAD_BUTTON_NORTH) && native_panel()==2)pad_activate_focus(true);" in tick
assert "modern_inventory_gamepad_equip(item)" in function("static void pad_activate_focus(bool secondary)")

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define PAD_BUTTON(b) (1u << (b))
typedef unsigned Uint32;
typedef uint64_t Uint64;
enum { SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_WEST, SDL_GAMEPAD_BUTTON_NORTH, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,
    SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, SDL_GAMEPAD_BUTTON_DPAD_UP, SDL_GAMEPAD_BUTTON_DPAD_DOWN };
enum { HOTKEY_NONE, HOTKEY_ITEM, HOTKEY_SPELL };
enum { ITEM_MENU_USE = -1, ITEM_MENU_ASSIGN = -6 };
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { int kind, x, y, w, h; SDL_FRect rect; } PanelRegion;
typedef struct { int type, data, slot; int64_t item, actor; } QuickBinding;
static struct { Uint32 held; struct { float x, y, length; } left; } gamepad;
static struct { int64_t item, actor; int focus, choice; } item_menu;
static struct { SDL_FRect rect; } pad_focus_nodes[1] = { { { 100, 100, 40, 40 } } };
static PanelRegion panel_regions[1] = { { 2, 0, 0, 10, 10, { 0, 0, 400, 400 } } };
static int panel_region_count = 1, pad_focus_index, pad_repeat_direction = -1, pad_binding_slot, panel = 2, barriers, moved, turned;
static Uint64 pad_repeat_at;
static bool pad_cursor_mode, own_inventory = true, matches = true, grey, offered;
static float mouse_x, mouse_y;
static int64_t under = 50, carried;
static QuickBinding pad_binding, hover = { HOTKEY_ITEM, 0, -1, 50, 1 };
static int native_panel(void) { return panel; }
static int pad_screen(void) { return 1; }
static bool inside(SDL_FRect r, float x, float y) { return x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h; }
static int64_t modern_inventory_at(int x, int y) { assert(x == 3 && y == 3); return under; }
static bool inventory_match(int64_t item) { (void)item; return matches; }
static int modern_pad_confirm(void* pad) { (void)pad; return SDL_GAMEPAD_BUTTON_SOUTH; }
static void modern_pad_barrier(void* pad) { (void)pad; barriers++; }
static void modern_pad_log(const char* event, int a, int b) { (void)event; (void)a; (void)b; }
static QuickBinding binding_hover(void) { return hover; }
static int64_t inven_ui_drag_item_obj_get(void) { return carried; }
static int64_t combat_input_actor(void) { return 1; }
static bool item_parent(int64_t item, int64_t* owner) { *owner = 1; return item != 0; }
static void item_menu_close(void) { item_menu.item = 0; item_menu.choice = 0; }
static void item_menu_step(int step) { moved += step; }
static void item_menu_turn(int step) { turned += step; }
static bool item_menu_confirm(void) { if (grey) return false; item_menu.choice = item_menu.focus; return true; }
static bool item_menu_open_pad(int64_t item, bool assign)
{
    if (!item || carried || !own_inventory) return false;
    item_menu.item = item; item_menu.actor = 1; item_menu.focus = ITEM_MENU_USE; offered = assign;
    return true;
}
""" + function("static int64_t pad_inventory_item(void)") + function("static void pad_item_menu_tick(Uint32 pressed, Uint64 now)") + r"""
static void press_x(void)
{
    const bool modal = true;
    const int screen = 1;
    const Uint32 pressed = PAD_BUTTON(SDL_GAMEPAD_BUTTON_WEST);
    pad_binding.type = HOTKEY_NONE; barriers = 0; item_menu_close();
""" + west + r"""
}
static void tick(int button, Uint64 now) { pad_item_menu_tick(button < 0 ? 0 : PAD_BUTTON(button), now); }
int main(void)
{
    /* X opens the item's menu, which offers the quick slot. */
    press_x(); assert(item_menu.item == 50 && offered && !pad_binding.type && barriers == 1);
    /* Gold and ammunition have a menu, without a quick slot. */
    hover.type = HOTKEY_NONE; press_x(); assert(item_menu.item == 50 && !offered);
    /* An empty cell or an item hidden by the filter has none. */
    matches = false; press_x(); assert(!item_menu.item && !pad_binding.type); matches = true;
    under = 0; press_x(); assert(!item_menu.item && !pad_binding.type); under = 50;
    /* Trades and containers, a carried item, spells and skills: the quick slot at once. */
    hover.type = HOTKEY_ITEM; own_inventory = false; press_x(); assert(!item_menu.item && pad_binding.type == HOTKEY_ITEM); own_inventory = true;
    carried = 60; press_x(); assert(!item_menu.item && pad_binding.type == HOTKEY_ITEM && pad_binding.item == 60); carried = 0;
    hover.type = HOTKEY_SPELL; panel = 5; press_x(); assert(!item_menu.item && pad_binding.type == HOTKEY_SPELL); panel = 2; hover.type = HOTKEY_ITEM;

    /* One step per press, then a delay before it repeats. */
    press_x(); tick(SDL_GAMEPAD_BUTTON_DPAD_DOWN, 1000); assert(moved == 1);
    gamepad.held = PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN);
    tick(-1, 1200); assert(moved == 1); tick(-1, 1350); assert(moved == 2); tick(-1, 1400); assert(moved == 2); tick(-1, 1460); assert(moved == 3);
    gamepad.held = 0; tick(-1, 1470); tick(SDL_GAMEPAD_BUTTON_DPAD_UP, 1480); assert(moved == 2); tick(-1, 1490);
    gamepad.left.y = 1; gamepad.left.length = 1; tick(-1, 1500); assert(moved == 3); tick(-1, 1510); assert(moved == 3);
    gamepad.left.x = 1; gamepad.left.y = .2f; tick(-1, 3000); assert(moved == 3); gamepad.left.x = gamepad.left.y = gamepad.left.length = 0;
    tick(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, 3100); assert(turned == 1); tick(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, 3200); assert(!turned);
    /* Y waits, X closes, and a greyed option does nothing. */
    tick(SDL_GAMEPAD_BUTTON_NORTH, 3300); assert(item_menu.item && !item_menu.choice);
    grey = true; tick(SDL_GAMEPAD_BUTTON_SOUTH, 3400); assert(item_menu.item && !item_menu.choice); grey = false;
    tick(SDL_GAMEPAD_BUTTON_WEST, 3500); assert(!item_menu.item);
    /* A leaves the option for the next frame; the quick slot opens its wheel. */
    press_x(); tick(SDL_GAMEPAD_BUTTON_SOUTH, 3600); assert(item_menu.item && item_menu.choice == ITEM_MENU_USE && !pad_binding.type && barriers == 2);
    press_x(); item_menu.focus = ITEM_MENU_ASSIGN; pad_binding_slot = 4; tick(SDL_GAMEPAD_BUTTON_SOUTH, 3700);
    assert(!item_menu.item && pad_binding.type == HOTKEY_ITEM && pad_binding.item == 50 && pad_binding.actor == 1 && !pad_binding_slot && barriers == 2);
    puts("PASS: controller item menu, quick slots, directions and unchanged buttons");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-pad-item-menu-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
