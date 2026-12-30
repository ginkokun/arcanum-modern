#!/usr/bin/env python3
"""Switch between party character sheets, keeping points, rights and control."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
inventory = (ui / "modern_inventory_members.inc").read_text(encoding="utf-8")
step = inventory[inventory.index("static bool inventory_member_ready("):inventory.index("/* Look through the party's inventories")]
members = (ui / "modern_sheet_members.inc").read_text(encoding="utf-8")
sheet = (ui / "modern_sheet.inc").read_text(encoding="utf-8")
face = sheet[sheet.index("    bool switches=playing"):sheet.index("    char name[MAX_STRING];sub_57CD60")]

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum { OBJ_F_CRITTER_FLAGS, OBJ_F_SPELL_FLAGS, OBJ_F_LOCATION, OCF_FLEEING = 1, OCF_SPELL_FLEE = 2,
    OCF_SURRENDERED = 4, OSF_MIND_CONTROLLED = 8, TUTORIAL_IDLE = 0, TUTORIAL_PORTRAIT = 30 };
typedef enum { CHAREDIT_MODE_CREATE, CHAREDIT_MODE_ACTIVE, CHAREDIT_MODE_PASSIVE } ChareditMode;
#define OBJ_HANDLE_NULL 0
enum { HERO = 1, ANNA, BORIS, CARL, STRANGER };
static struct { bool active; } portrait_editor;
static int64_t selected, opened, camera, refuse, turn_actor;
static ChareditMode charedit_mode;
static int party_count = 3, tutorial_step, closes, points[8] = { 0, 5, 5, 5, 5, 5 }, strength[8], baseline;
static bool turns, menu, network, dialog, dead[8], fleeing[8], manual[8];
static char message_text[8];
static bool mainmenu_ui_is_active(void) { return menu; }
static bool charedit_is_created(void) { return opened != 0; }
static bool play_sheet(void) { return !menu && charedit_is_created(); }
static int64_t modern_charedit_object(void) { return opened; }
static bool tig_net_is_active(void) { return network; }
static bool dialog_ui_is_local_pc_in_dialog(void) { return dialog; }
static bool combat_turn_based_is_active(void) { return turns; }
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
static int64_t combat_input_actor(void) { return turns ? turn_actor : selected ? selected : HERO; }
static void modern_pad_log(const char* event, int a, int b) { (void)event; (void)a; (void)b; }
/* The engine spends points at once; the sheet only remembers where it started. */
static bool charedit_open(int64_t obj, ChareditMode mode)
{
    assert(!opened);
    if (obj == refuse || dead[HERO]) return false;
    if (obj != HERO) mode = manual[obj] ? CHAREDIT_MODE_ACTIVE : CHAREDIT_MODE_PASSIVE;
    opened = obj; charedit_mode = mode; baseline = strength[obj]; camera = obj * 100;
    return true;
}
static void charedit_close(void) { assert(opened); opened = 0; closes++; }
static void adjust(int amount)
{
    if (charedit_mode == CHAREDIT_MODE_PASSIVE || strength[opened] + amount < baseline) return;
    strength[opened] += amount; points[opened] -= amount;
}
""" + step + members + r"""
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { unsigned char r, g, b, a; } SDL_Color;
static const SDL_Color SHEET_GOLD = { 255, 220, 101, 255 }, GOLD = { 220, 190, 100, 255 };
static float mouse_x, mouse_y;
static struct { SDL_FRect rect; int action; } regions[4];
static int region_count;
static const char* hint;
static bool inside(SDL_FRect r, float x, float y) { return x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h; }
static void outline(SDL_FRect r, SDL_Color c) { (void)r; (void)c; }
static void fill(SDL_FRect r, SDL_Color c) { (void)r; (void)c; }
static void sheet_region(SDL_FRect r, int action) { regions[region_count].rect = r; regions[region_count++].action = action; }
static void button(SDL_FRect r, int action, const char* label, int icon, bool active, bool available)
{ (void)label; (void)icon; (void)active; assert(available); sheet_region(r, action); }
static void sheet_hint(SDL_FRect r, const char* text) { if (inside(r, mouse_x, mouse_y)) hint = text; }
static const char* tr(const char* fr, const char* en) { (void)fr; return en; }
static int click(float x, float y)
{
    int64_t obj = opened;
    bool playing = play_sheet();
    SDL_FRect portrait = { 100, 100, 90, 90 };
    mouse_x = x; mouse_y = y; region_count = 0; hint = "";
""" + face + r"""
    for (int i = region_count - 1; i >= 0; i--) if (inside(regions[i].rect, x, y)) return regions[i].action;
    return -1;
}
static void open(int64_t who) { charedit_open(who, CHAREDIT_MODE_ACTIVE); sheet_member_tick(1); }
static void shut(void) { charedit_close(); sheet_member_tick(0); }
static void blocked(void) { int64_t who = opened; int count = closes; sheet_switch_member(true); sheet_switch_member(false); assert(opened == who && closes == count); }
int main(void)
{
    /* Same order as the inventory, in both directions. Control never moves. */
    open(HERO); strcpy(message_text, "x");
    sheet_switch_member(true); assert(opened == ANNA && camera == 200 && !selected && !*message_text);
    sheet_switch_member(true); assert(opened == BORIS);
    sheet_switch_member(true); assert(opened == CARL);
    sheet_switch_member(true); assert(opened == HERO);
    sheet_switch_member(false); assert(opened == CARL);
    sheet_member_tick(1); assert(camera == 400);
    shut(); assert(camera == 100 && !selected);
    camera = 7; sheet_member_tick(0); assert(camera == 7);
    selected = BORIS; open(BORIS); sheet_switch_member(true); shut(); assert(selected == BORIS && camera == 300); selected = 0;

    /* Allocated points stay with their character, exactly as after closing. */
    manual[ANNA] = true;
    open(HERO); adjust(2); sheet_switch_member(true);
    assert(strength[HERO] == 2 && points[HERO] == 3 && !strength[ANNA] && points[ANNA] == 5);
    adjust(1); assert(strength[ANNA] == 1 && points[ANNA] == 4);
    sheet_switch_member(true); adjust(1); assert(!strength[BORIS] && points[BORIS] == 5);
    sheet_switch_member(false); sheet_switch_member(false);
    adjust(-1); assert(opened == HERO && strength[HERO] == 2 && points[HERO] == 3 && strength[ANNA] == 1);
    assert(charedit_mode == CHAREDIT_MODE_ACTIVE); shut();

    /* In turns the hero's sheet is read-only, and only opens on the hero's turn. */
    turns = true; turn_actor = HERO; charedit_open(HERO, CHAREDIT_MODE_PASSIVE);
    sheet_switch_member(true); sheet_switch_member(false); assert(opened == HERO && charedit_mode == CHAREDIT_MODE_PASSIVE);
    sheet_switch_member(true); turn_actor = ANNA;
    sheet_switch_member(false); assert(opened == CARL); sheet_switch_member(true); assert(opened == ANNA);
    party_count = 1; blocked(); party_count = 3; shut(); assert(camera == 200); turns = false;

    dead[ANNA] = fleeing[BORIS] = true; open(HERO); sheet_switch_member(true); assert(opened == CARL); shut();
    dead[ANNA] = fleeing[BORIS] = false;
    open(HERO); refuse = ANNA; sheet_switch_member(true); assert(opened == HERO && charedit_mode == CHAREDIT_MODE_ACTIVE); refuse = 0;

    portrait_editor.active = true; blocked(); portrait_editor.active = false;
    network = true; blocked(); network = false;
    dialog = true; blocked(); dialog = false;
    menu = true; blocked(); menu = false;
    dead[HERO] = true; blocked(); dead[HERO] = false;
    party_count = 0; blocked(); assert(click(110, 110) == 3000 && !strcmp(hint, "Change portrait")); party_count = 3;
    /* The portrait goes to the next character and its corner changes the picture. */
    assert(click(110, 110) == 2420 && strstr(hint, "Next character"));
    assert(click(185, 185) == 3000 && !strcmp(hint, "Change portrait"));
    tutorial_step = TUTORIAL_PORTRAIT; assert(click(110, 110) == 3000); tutorial_step = TUTORIAL_IDLE;
    sheet_switch_member(true); assert(click(185, 185) == 2420); shut();
    /* A sheet shown by somebody outside the party. */
    open(STRANGER); blocked(); assert(click(110, 110) == -1); shut();
    puts("PASS: party sheet order, kept points, rights, combat turns, returned view, portrait clicks and blocked states");
}
"""

with tempfile.TemporaryDirectory(prefix="arcanum-sheet-members-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], cwd=path, check=True)
