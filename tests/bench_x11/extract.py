"""Compile the two actual welcome branches, not a simulated dismissal."""
from pathlib import Path
import sys

ui = Path(__file__).resolve().parents[2] / "source/src/ui"
dispatch = (ui / "modern_ui.c").read_text()
tick = (ui / "modern_tutorial.inc").read_text()
a = dispatch.index("        if(type==MM_WINDOW_MAINMENU && tutorial_invite &&")
b = dispatch.index("        if(background_editor", a)
c = tick.index("    if (type==MM_WINDOW_MAINMENU && tutorial_invite) {", tick.index("static bool tutorial_menu_tick("))
d = tick.index("    if (type==MM_WINDOW_SINGLE_PLAYER", c)
Path(sys.argv[1]).write_text("\n".join([
    "static bool welcome_key(int type, SDL_Event* event) {", dispatch[a:b], "return false; }",
    "static bool welcome_tick(int type) {", tick[c:d], "return false; }",
]))
