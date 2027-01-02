#!/usr/bin/env python3
"""Check the inventory, map and journal toggles and the production settings file across launches."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

from player_text_fixture import legacy_setting_source

src = Path(__file__).resolve().parents[1] / "source/src"
ui = (src / "ui/modern_ui.c").read_text()
panels = (src / "ui/modern_panels.inc").read_text()
notebook = (src / "ui/modern_notebook.inc").read_text()
journal_open = ui[ui.index("void modern_ui_journal_open(void)"):ui.index("void modern_ui_journal_close(void)")]
journal_actions = notebook[notebook.index("static void notebook_action("):notebook.index("    int index=(action-2000)")]
map_toggle = panels[panels.index("    if(action==2191)"):panels.index("    if(action>=2200")]
# Compile only the two functions under test, not unrelated APIs between them.
def settings_function(name):
    start = ui.index(f"static void {name}(void)\n{{")
    return ui[start:ui.index("\n}", start) + 2]


settings = "\n".join(settings_function(name) for name in ("save_settings", "load_settings"))
toggle = panels[panels.index("    if(p==2 && action>=2400"):panels.index("    if(p==2 && (action==776")]

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <strings.h>
#include <string.h>
#define SDL_strcasecmp strcasecmp
#define SDL_getenv getenv
static bool SDL_RenamePath(const char* from, const char* to) { return rename(from, to) == 0; }
#include "game/text_encoding_selection.h"

#include "game/modern_progression.h"
static ProgressionRules rules;
#define modern_progression_rules(defaults) rules
#define modern_progression_set_rules(value,defaults) (rules=(value))
static int log_width, log_height;
static int text_scale, button_scale, game_encoding, inventory_compare_scroll, inventory_filter, stock_first;
static bool follow_camera, skip_map_generation, skip_hd_offer, settings_loaded;
static int hd_presets_offered;
enum { MODERN_HD_PRESETS = 3 };
static bool inventory_searching, inventory_compare=true, memos_visible=true;
static bool map_exits_visible;
static bool journal, dirty, journal_favorites, journal_favorites_default;
static int spread, chapter, quest_filter, journal_jump=-1, tracked_quest=42;
static char search[64];
#define tig_mouse_set_button(button,down) ((void)0)
#define modern_intgame_action(action) modern_ui_journal_open()
static char configured_encoding[GAME_TEXT_ENCODING_NAME_CAPACITY];
static const char* encoding_source;
typedef enum { GAME_TEXT_CP1252, GAME_TEXT_CP1250, GAME_TEXT_CP1251, GAME_TEXT_UTF8 } GameTextEncoding;
#define parse_game_encoding(name) game_text_encoding_is_utf8(name)
#define inventory_search_focus(on) (inventory_searching=(on))
''' + legacy_setting_source(src / 'ui') + settings + r'''
static bool inventory_action(int action) {
    int p=2;
''' + toggle + r'''
    return false;
}

static bool map_action(int action) {
''' + map_toggle + r'''
    return false;
}
''' + journal_open + journal_actions + r'''
}

int main(int argc, char** argv) {
    assert(argc==5);
    load_settings();
    modern_ui_journal_open();
    assert(inventory_compare==atoi(argv[1]));
    assert(memos_visible==atoi(argv[2]));
    assert(journal_favorites==atoi(argv[3]));
    const char* action=argv[4];
    assert(map_exits_visible == (strcmp(action,"exits_hidden")!=0));
    if (!strncmp(action,"exits",5)) {
        assert(map_action(752));
    } else if (!strcmp(action,"rate")) {
        assert(rules.rate==atoi(getenv("EXPECTED_RATE")));
        save_settings();
    } else if (!strcmp(action,"compare")) {
        assert(text_scale==125 && button_scale==150 && follow_camera && skip_map_generation);
        assert(rules.cap==100 && rules.rate==75 && game_encoding);
        stock_first=3;
        inventory_compare_scroll=4;
        assert(inventory_action(2406) && stock_first==3);
        assert(inventory_action(2402) && stock_first==0);
        assert(inventory_compare!=atoi(argv[1]) && inventory_compare_scroll==0);
    } else if (!strcmp(action,"notes")) {
        assert(map_action(2191));
        assert(memos_visible!=atoi(argv[2]));
    } else if (!strcmp(action,"favorites")) {
        spread=3;
        dirty=false;
        notebook_action(2300);
        assert(journal_favorites!=atoi(argv[3]) && dirty && spread==0);
    } else if (!strcmp(action,"tracked")) {
        notebook_action(2301);
        assert(!journal_favorites && journal_jump==42 && chapter==1);
        save_settings();
        modern_ui_journal_open();
        assert(journal_favorites);
    } else if (!strcmp(action,"save")) {
        save_settings();
    } else {
        assert(!strcmp(action,"check"));
    }
    const char* legacy=getenv("EXPECT_LEGACY");
    static const char* const names[]={"windows-1252","windows-1250","windows-1251"};
    if(legacy)assert(!strcmp(legacy_encoding_known?names[legacy_encoding]:"none",legacy));
    return 0;
}
'''

with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    ini = folder / "modern-ui/settings.ini"
    ini.parent.mkdir()
    exe = folder / "panels"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-I", str(src), "-x", "c", "-", "-o", str(exe)],
                   input=code, text=True, check=True)

    def launch(compare=True, notes=True, favorites=False, action="check", **extra):
        env = os.environ.copy()
        env.pop("ARCANUM_GAME_ENCODING", None)
        env.pop("ARCANUM_LEGACY_GAME_ENCODING", None)
        env.update(extra)
        flags = [str(int(value)) for value in (compare, notes, favorites)]
        subprocess.run([exe, *flags, action], cwd=folder, env=env, check=True)

    launch()
    for rate in (25, 50, 75, 100, 125, 150, 175, 200, 201, 225, "125junk"):
        ini.write_text(f"XPGain={rate}\n")
        expected = 100 if rate in (201, 225, "125junk") else rate
        launch(action="rate", EXPECTED_RATE=str(expected))
        assert f"XPGain={expected}\n" in ini.read_text()
    ini.write_text("TextScale=125\nButtonTextScale=150\nFollowCamera=1\nSkipMapGeneration=1\n"
                   "LevelCap=100\nXPGain=75\nGameEncoding=utf-8\n")
    launch(action="compare")
    launch(False, True, False, "notes")
    launch(False, False, False, "favorites")
    launch(False, False, True, "tracked")
    launch(False, False, True, "compare")
    launch(True, False, True, "notes")
    launch(True, True, True, "favorites")
    launch(action="exits")
    launch(action="exits_hidden")
    launch()
    for invalid in ("2", "0invalid", "1invalid", ""):
        ini.write_text(f"CompareEquipment={invalid}\nShowMapNotes={invalid}\nShowMapExits={invalid}\nJournalFavoritesOnly={invalid}\n")
        launch()

    # The code page of older saves survives every rewrite of the file. The
    # variable wins for one launch and is never stored.
    base = "TextScale=125\nGameEncoding=utf-8\n"
    for line, override, used in (
            ("windows-1252", None, "windows-1252"), ("CP1250", None, "windows-1250"),
            ("Windows-1251", None, "windows-1251"), ("windows-1252", "windows-1251", "windows-1251"),
            ("windows-1252", "utf-8", "none"), ("windows-1252", "", "windows-1252"),
            ("utf-8", None, "none"), ("latin1", None, "none"), (None, None, "none"),
            (None, "cp1251", "windows-1251")):
        ini.write_text(base + (f"LegacyGameEncoding={line}\n" if line else ""))
        extra = {} if override is None else {"ARCANUM_LEGACY_GAME_ENCODING": override}
        launch(action="save", EXPECT_LEGACY=used, **extra)
        saved = ini.read_text().splitlines()
        assert [x for x in saved if "Legacy" in x] == ([f"LegacyGameEncoding={line}"] if line else []), saved
        assert "GameEncoding=utf-8" in saved and "TextScale=125" in saved, saved
    ini.write_text("LegacyGameEncoding=windows-1251\nLegacyGameEncoding=windows-1252\n")
    launch(action="save", EXPECT_LEGACY="windows-1252")
    assert not [x for x in ini.read_text().splitlines() if x.startswith("GameEncoding")]
