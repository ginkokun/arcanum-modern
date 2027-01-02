#!/usr/bin/env python3
"""Using or picking up shows its cost, and the points left to whoever acts."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
intgame = (ui / "intgame.c").read_text(encoding="utf-8")
panel = (ui / "modern_combat_panel.inc").read_text(encoding="utf-8")

start = intgame.index("bool modern_combat_preview_at(")
begin = intgame.index("        p->reachable = thrown || (p->in_range && !p->blocked);\n    } else", intgame.index("p->kind = 1;", start))
begin = intgame.index("    } else", begin)
quote = "    if (attack) {\n" + intgame[begin:intgame.index("    int steps = p->count", begin)]

start = panel.index("static bool combat_quoted(int64_t actor)")
shown = panel[start:panel.index("/* Text that shrinks", start)]

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
enum { GROUND, DOOR, ITEM, WALL, LOG };
typedef struct { int max; unsigned char rotations[200]; } AnimPath;
typedef struct { int64_t actor, target, location, path[201]; int kind, cost, count, step_cost, range, rise; bool reachable, resources, skill_blocked; } ModernCombatPreview;
static bool alt, open = true, tactical_has_preview = true, panel, over_hud;
static ModernCombatPreview tactical_preview;
enum { SDL_KMOD_ALT = 1, SDL_KMOD_SHIFT };
static bool shift;
static bool tig_kb_get_modifier(int m) { assert(m == SDL_KMOD_ALT || m == SDL_KMOD_SHIFT); return m == SDL_KMOD_ALT ? alt : shift; }
static bool modern_alt_key(bool companion) { assert(!companion); return alt; }
static bool obj_type_is_item(int type) { return type == ITEM; }
static bool anim_has_interaction_path(int64_t o) { return o == DOOR; }
/* The hero stands at 100. A walk ends on the tile, a use one tile before. */
static bool steps(AnimPath* path, int64_t n) { memset(path, 0, sizeof(*path)); path->max = open ? (int)n : 0; return open; }
static bool anim_quote_interaction_path(int64_t a, int64_t t, AnimPath* path) { assert(a == 1 && t == DOOR); return steps(path, 4); }
static bool anim_preview_interaction_path(int64_t a, int64_t t, AnimPath* path) { (void)a; (void)t; (void)path; assert(!"logs each time"); return false; }
static bool anim_preview_full_path(int64_t a, int64_t to, int64_t attack, AnimPath* path)
{ assert(a == 1); return steps(path, to - 100 - (attack != OBJ_HANDLE_NULL)); }
static bool location_in_dir(int64_t loc, int rot, int64_t* out) { (void)rot; *out = loc + 1; return true; }
static bool prone, aims = true, dagger;
enum { ITEM_INV_LOC_WEAPON };
static bool critter_is_prone(int64_t a) { (void)a; return prone; }
static int64_t item_wield_get(int64_t a, int slot) { (void)slot; return a + 10; }
static bool intgame_weapon_aims(int64_t w) { assert(w == 11); return aims; }
static bool modern_equipped_throw(int64_t w) { assert(w == 11); return dagger; }
static bool native_panel(void) { return panel; }
static bool tactical_preview_over_hud(void) { return over_hud; }
static int attack; /* an attack or a spell, whose price is settled before this */
static bool quote(ModernCombatPreview* p, int target, int64_t location, int step, bool through)
{
    int target_type = target; int64_t from = 100; bool needs_path = false;
    *p = (ModernCombatPreview){ .actor = 1, .target = target, .location = location, .step_cost = step, .kind = attack, .cost = attack ? 7 : 0 };
    (void)through;
""" + quote + r"""
    return true;
}
""" + shown + r"""
int main(void)
{
    ModernCombatPreview p;
    for (int step = 1; step <= 2; step++) {
        assert(quote(&p, DOOR, 105, step, false) && p.reachable && p.kind == 3 && p.cost == 2 + 4 * step && p.count == 5);
        /* An item is taken from its own tile. */
        assert(quote(&p, ITEM, 103, step, false) && p.kind == 3 && p.cost == 1 + 3 * step);
        assert(quote(&p, ITEM, 100, step, false) && p.reachable && p.cost == 1 && !p.count);
        assert(quote(&p, GROUND, 103, step, true) && p.kind == 0 && p.cost == 3 * step);
    }
    /* Nothing is promised for a wall, an inspection or the tile the character stands on. */
    assert(!quote(&p, WALL, 103, 2, false));
    alt = true; assert(!quote(&p, DOOR, 105, 2, false)); alt = false;
    assert(!quote(&p, GROUND, 100, 2, true));
    /* Who lies on the ground gets up first, unless the thing is within reach or something is thrown. */
    prone = true;
    assert(quote(&p, DOOR, 105, 2, false) && p.rise == 5 && p.cost == 5 + 2 + 8);
    assert(quote(&p, GROUND, 103, 1, true) && p.rise == 5 && p.cost == 5 + 3);
    assert(quote(&p, ITEM, 100, 2, false) && !p.rise && p.cost == 1);
    attack = 1; assert(quote(&p, WALL, 101, 2, false) && p.rise == 5 && p.cost == 12);
    /* With Shift the blow lands from the ground; a way to the enemy still begins on one's feet. */
    shift = true; assert(quote(&p, WALL, 101, 2, false) && !p.rise && p.cost == 7);
    attack = 0; assert(quote(&p, GROUND, 103, 2, true) && p.rise == 5 && p.cost == 5 + 6); attack = 1; shift = false;
    aims = false; assert(quote(&p, WALL, 101, 2, false) && !p.rise && p.cost == 7); aims = true;
    dagger = true; assert(quote(&p, WALL, 101, 2, false) && !p.rise && p.cost == 7); dagger = false;
    attack = 2; assert(quote(&p, WALL, 101, 2, false) && p.rise == 5 && p.cost == 12);
    attack = 0; prone = false;
    open = false; assert(quote(&p, DOOR, 105, 2, false) && !p.reachable); open = true;

    /* Only whoever acts has a price, and only for something in the world or a chosen target. */
    tactical_preview = (ModernCombatPreview){ .actor = 1, .reachable = true, .resources = true };
    assert(combat_quoted(1) && !combat_quoted(2) && !combat_refused() && combat_cost_known());
    panel = true; assert(!combat_quoted(1)); panel = false;
    over_hud = true; assert(!combat_quoted(1)); over_hud = false;
    /* A refused order spends nothing, and without a route the approach has no price. */
    tactical_preview.reachable = false; assert(combat_refused() && !combat_cost_known());
    tactical_preview.kind = 2; tactical_preview.range = 9; assert(combat_refused() && combat_cost_known());
    puts("PASS: every order shown has its cost, for whoever acts");
}
"""

with tempfile.TemporaryDirectory(prefix="arcanum-cost-quote-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], cwd=path, check=True)
