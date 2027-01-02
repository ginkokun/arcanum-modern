#!/usr/bin/env python3
"""The information panel and AP preview must name whoever an attack click hits."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/src/ui/intgame.c").read_text(encoding="utf-8")
hover = (root / "source/src/ui/modern_combat_hover.inc").read_text(encoding="utf-8")
header = (root / "source/src/ui/modern_ui.h").read_text(encoding="utf-8")
target = (root / "source/src/game/target.h").read_text(encoding="utf-8")

picker = (root / "source/src/game/target.c").read_text(encoding="utf-8")
start = picker.index("static bool target_pick_excludes(")
exclude = picker[start:picker.index("\n}", start) + 2]

def function(signature):
    start = source.index("\n" + signature + "\n{")
    return source[start:source.index("\n}", start) + 2] + "\n"

flags = "\n".join(re.findall(r"^#define TGT_\w+\s+SDL_UINT64_C\(\w+\)", target, re.M)) + "\n"
attack = re.search(r"^#define INTGAME_ATTACK_TGT (?:.*\\\n)*.*\n", source, re.M)
pick = "static bool intgame_combat_pick(int x, int y, TargetDescriptor* td, uint64_t inspect_tgt)"
rules = (attack[0] if attack else "") + function("void sub_551F80(void)") \
    + (function(pick) if pick in source else "")
rules += function("int64_t modern_click_character(int x, int y)")
start = source.index("    TargetDescriptor td;", source.index("bool modern_combat_preview_at("))
end = source.index("    p->location =", start)
preview = ("static bool preview_target(ModernCombatPreview* p,int x,int y,int64_t target)\n{\n"
    + source[start:end] + "    return true;\n}\n")

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SDL_UINT64_C UINT64_C
#define MAX_STRING 2000
#define OBJ_HANDLE_NULL 0
typedef uint64_t Uint64;
enum { TIG_OK, OBJ_F_TYPE, INTGAME_MODE_MAIN = 0, INTGAME_MODE_SPELL, INTGAME_MODE_DIALOG, SDL_KMOD_ALT = 1 };
enum { HERO = 1, ALLY, WOLF, BODY, DOOR, OTHER_WOLF, COUNT };
typedef struct { int x, y; } TigMouseState;
typedef struct { bool is_loc; int64_t obj, loc; } TargetDescriptor;
typedef struct { int64_t actor, target; } ModernCombatPreview;
''' + flags + re.search(r"typedef struct ModernDetails \{.*?\} ModernDetails;", header, re.S)[0] + r'''
static ModernDetails* modern_details_capture;
static ModernDetails modern_hover_snapshot;
static bool modern_details_passthrough, intgame_fullscreen = true, combat = true, alt;
static int64_t modern_hover_object, portrait, stack[4];
static int64_t modern_combat_subject(void) { return portrait; }
static bool modern_combat_panel(void) { return true; }
static int64_t modern_hover_hold(int64_t picked) { return picked; }
static void modern_hit_details(int64_t viewer, int64_t o, ModernDetails* d) { (void)viewer; (void)o; (void)d; }
static bool modern_alt_key(bool companion) { assert(!companion); return alt; }
static uint64_t qword_5C7280, target_flags;
static int mode;
static Uint64 ticks;
static Uint64 SDL_GetTicks(void) { return ticks += 100; }
static bool map_is_clearing_objects(void) { return false; }
static int intgame_mode_get(void) { return mode; }
static int tig_mouse_get_state(TigMouseState* m) { *m = (TigMouseState){ 400, 300 }; return TIG_OK; }
static bool sub_5518C0(int x, int y) { return x == 400 && y == 300; }
static bool tig_kb_get_modifier(int m) { assert(m == SDL_KMOD_ALT); return alt; }
static int64_t player_get_local_pc_obj(void) { return HERO; }
static bool player_is_local_pc_obj(int64_t o) { return o == HERO; }
static int64_t critter_pc_leader_get(int64_t o) { return o == ALLY ? HERO : 0; }
static bool combat_critter_is_combat_mode_active(int64_t o) { assert(o == HERO); return combat; }
static bool critter_is_dead(int64_t o) { return o == BODY; }
static bool obj_handle_is_valid(int64_t o) { return o > 0 && o < COUNT; }
static int obj_field_int32_get(int64_t o, int f) { assert(f == OBJ_F_TYPE); return o != DOOR; }
static bool obj_type_is_critter(int type) { return type == 1; }
static void target_flags_set(uint64_t t) { target_flags = t; }
static struct { uint64_t tgt; } stru_603D20;
static bool tig_net_is_host(void) { return false; }
''' + exclude + r'''
/* Feed overlapping pixels to the engine's actual exclusion predicate. */
static bool target_pick_at_screen_xy_ex(int x, int y, TargetDescriptor* td, uint64_t tgt, bool fullscreen)
{
    assert(x == 400 && y == 300 && fullscreen);
    stru_603D20.tgt = tgt;
    for (int i = 0; i < 4 && stack[i]; i++) {
        if (target_pick_excludes(stack[i], HERO)) continue;
        *td = (TargetDescriptor){ .obj = stack[i] };
        return true;
    }
    *td = (TargetDescriptor){ .is_loc = (tgt & TGT_TILE) != 0, .loc = 7 };
    return td->is_loc;
}
static void object_examine_display(int64_t o, int64_t viewer, char* name, size_t size)
{ assert(viewer == HERO); snprintf(name, size, "%d", (int)o); }
static void intgame_examine_critter(int64_t viewer, int64_t o, char* name)
{ (void)viewer; (void)o; (void)name; modern_details_capture->count = 1; }
''' + rules + hover + preview + r'''
static void under(int64_t a, int64_t b, int64_t c) { stack[0] = a; stack[1] = b; stack[2] = c; }
static int64_t click(void)
{ TargetDescriptor td; sub_551F80(); return target_pick_at_screen_xy_ex(400, 300, &td, target_flags, true) && !td.is_loc ? td.obj : 0; }
static int64_t ring(void)
{ TargetDescriptor td; sub_551F80(); return target_pick_at_screen_xy_ex(400, 300, &td, qword_5C7280, true) ? td.obj : 0; }
static int64_t panel(void)
{ const ModernDetails* d = modern_combat_hover_details(HERO); int o = 0; if (d) sscanf(d->title, "%d", &o); return o; }
static int64_t quote(void)
{ ModernCombatPreview p = { .actor = HERO }; return preview_target(&p, 400, 300, portrait) ? p.target : -1; }
int main(void)
{
    /* A companion, or the hero, in front of an opponent: everything names the opponent. */
    const int64_t front[] = { ALLY, HERO };
    for (int i = 0; i < 2; i++) {
        under(front[i], WOLF, 0);
        assert(click() == WOLF && ring() == WOLF && panel() == WOLF && quote() == WOLF);
        under(front[i], HERO + ALLY - front[i], WOLF);
        assert(click() == WOLF && ring() == WOLF && panel() == WOLF && quote() == WOLF);
    }
    /* An explicit initiative target wins over the overlapping actors until released. */
    under(ALLY, WOLF, 0);
    portrait = OTHER_WOLF; assert(panel() == OTHER_WOLF && quote() == OTHER_WOLF);
    portrait = 0; assert(panel() == WOLF && quote() == WOLF);
    under(BODY, ALLY, WOLF);
    assert(click() == WOLF && ring() == WOLF && panel() == WOLF && quote() == WOLF);
    under(BODY, 0, 0); assert(!click() && panel() == BODY);
    /* Opponents still go front to back. */
    under(WOLF, ALLY, OTHER_WOLF); assert(click() == WOLF && panel() == WOLF && quote() == WOLF);
    /* Alone, party members can be inspected but not attacked: the click walks to
     * the ground behind them, so its cost is quoted. */
    under(ALLY, 0, 0); assert(!click() && panel() == ALLY && quote() == 0);
    under(HERO, 0, 0); assert(!click() && panel() == HERO && quote() == 0);
    /* A door or a body behind a companion does not replace them, but the click uses the door. */
    under(ALLY, DOOR, 0); assert(panel() == ALLY && click() == DOOR && quote() == DOOR);
    under(ALLY, BODY, 0); assert(panel() == ALLY);
    /* Alt targets whoever is in front, companions included. */
    under(ALLY, WOLF, 0); alt = true; assert(click() == ALLY && ring() == ALLY && panel() == ALLY && quote() == ALLY); alt = false;
    /* Helpful spells and items still reach the companion in front. */
    mode = INTGAME_MODE_SPELL; assert(ring() == ALLY && panel() == ALLY && quote() == ALLY); mode = INTGAME_MODE_MAIN;
    /* Outside combat nothing changes. */
    combat = false; assert(click() == ALLY && panel() == ALLY); combat = true;
    /* Behind an open panel, a character counts only when the click would stop at it. */
    const int64_t behind[] = { HERO, ALLY, WOLF, DOOR, 0 };
    for (int i = 0; i < 100; i++) {
        alt = i & 1; combat = i < 50; under(behind[i / 2 % 5], behind[i / 10 % 5], 0);
        int64_t reached = click();
        assert(modern_click_character(400, 300) == (reached == DOOR ? 0 : reached));
    }
    alt = false; combat = true;
    under(ALLY, 0, 0); assert(!modern_click_character(400, 300));
    under(ALLY, WOLF, 0); assert(modern_click_character(400, 300) == WOLF && !modern_click_character(1, 1));
    mode = INTGAME_MODE_SPELL; assert(modern_click_character(400, 300) == ALLY); mode = INTGAME_MODE_MAIN;
    puts("PASS: click, ring, information panel and preview agree when characters overlap");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-combat-overlap-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], cwd=path, check=True)
