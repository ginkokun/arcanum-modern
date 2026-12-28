#!/usr/bin/env python3
"""LB and RB change member on the character sheet, RT section; alone, LB and RB change section."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

pad = (Path(__file__).resolve().parents[1] / "source/src/ui/modern_gamepad_ui.inc").read_text()
section = pad[pad.index("static void pad_sheet_section(bool next)"):]
section = section[:section.index("\n}") + 2]
start = pad.index("        if(pressed&(PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER)|PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER))) {\n            bool next=")
shoulders = pad[start:pad.index("\n        }\n", start) + 11]
start = pad.index("    } else if(!pad_radial && native_panel()==1 && rt_edge")
trigger = pad[start + len("    } else "):pad.index("    } else if(", start + 10)] + "    }\n"
panels = (Path(__file__).resolve().parents[1] / "source/src/ui/modern_panels.inc").read_text()
# The totals of a companion's equipment take 2410 and 2411 in the same panel.
assert "INVENTORY_TARGET_ATTACK=2410 " in panels and "(p==2 && (action==2420 || action==2421))" in panels
assert "On the sheet the shoulder buttons change section" not in pad

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#define PAD_BUTTON(b) (1u << (b))
enum { SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, SDL_EVENT_KEY_DOWN, SDL_SCANCODE_PAGEDOWN, SDL_SCANCODE_PAGEUP };
typedef struct { int type; struct { int scancode; } key; } SDL_Event;
static struct { int action; } pad_focus_nodes[] = { { 2420 }, { 692 }, { 696 }, { 651 } };
static int pad_focus_index, pad_focus_count = 4, pending_action, panel = 1, pad_draw_context = 5, screen = 5, gamepad, pages, scrolls;
static bool pad_cursor_mode, members, sheet = true, pad_radial;
static void modern_pad_menu_pulse(int* pad) { (void)pad; }
static void modern_pad_log(const char* event, int a, int b) { (void)event; (void)a; (void)b; }
static int native_panel(void) { return panel; }
static bool pad_sheet(void) { return sheet; }
static bool pad_action_available(int action) { return action == 2420 && members; }
static bool pad_cycle_menu(int step) { (void)step; return false; }
static bool pad_inventory_switch_member(bool next) { (void)next; return false; }
static void inventory_scroll(int step) { scrolls += step; }
static void handle_ui_event(SDL_Event* event) { (void)event; pages++; }
""" + section + r"""
static void press(unsigned pressed)
{
""" + shoulders + r"""
}
static void squeeze(bool rt_edge)
{
""" + trigger + r"""
}
static int focused(void) { return pad_focus_nodes[pad_focus_index].action; }
int main(void)
{
    unsigned lb = PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER), rb = PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER);
    members = true;
    pad_focus_index = 1; press(rb); assert(pending_action == 2420 && pad_focus_index == -1);
    pad_focus_index = 1; press(lb); assert(pending_action == 2421 && pad_focus_index == -1);
    pending_action = 0; pad_focus_index = 1;
    squeeze(false); assert(focused() == 692);
    squeeze(true); assert(focused() == 696);
    squeeze(true); assert(focused() == 651);
    squeeze(true); assert(focused() == 692 && !pending_action);
    /* Nobody to change to, or a sheet not drawn yet. */
    members = false;
    press(rb); assert(focused() == 696); press(lb); assert(focused() == 692 && !pending_action);
    squeeze(true); assert(focused() == 692);
    members = true; pad_draw_context = 4; press(rb); assert(focused() == 696 && !pending_action); pad_draw_context = 5;
    /* Other panels are as before. */
    panel = 2; sheet = false; press(rb); assert(scrolls == 1 && !pending_action);
    panel = 4; press(lb); assert(pages == 1 && !pending_action);
    puts("PASS: member and section buttons of the character sheet");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-sheet-shoulders-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
