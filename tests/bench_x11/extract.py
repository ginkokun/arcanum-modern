"""Compile the actual welcome event gate, keyboard helper and tick branch."""
from pathlib import Path
import re
import sys

ui = Path(__file__).resolve().parents[2] / "source/src/ui"
dispatch = (ui / "modern_ui.c").read_text()
startup = (ui / "modern_startup.inc").read_text()
tick = (ui / "modern_tutorial.inc").read_text()


def gate(source):
    # Match the leading native-menu dispatch, not another call to the helper.
    # Require the guards and the real expert-selection argument, ignoring layout.
    signature = "static bool handle_ui_event(SDL_Event* event)"
    body = source[source.index(signature + "\n{"):]
    body = body[:body.index("\n}")]
    tokens = (
        "if", "(", "menu", ")", "{", "MainMenuWindowType", "type", "=",
        "mainmenu_ui_window_type_get", "(", ")", ";",
    )
    condition = (
        "if", "(", "type", "==", "MM_WINDOW_MAINMENU", "&&", "!", "confirming_menu",
        "&&", "!", "tutorial_choosing", "&&", "(", "expert_invite", "||",
        "tutorial_invite", ")", "&&", "startup_key_event", "(", "event", ",",
        "expert_invite", ")", ")", "return", "true", ";",
    )
    pattern = r"\s*".join(map(re.escape, tokens)) + r"\s*(" + r"\s*".join(map(re.escape, condition)) + ")"
    matches = list(re.finditer(pattern, body))
    if len(matches) != 1:
        raise ValueError("expected exactly one guarded startup keyboard dispatch in handle_ui_event")
    return matches[0][1]


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}", start) + 2]


c = tick.index("    if (type==MM_WINDOW_MAINMENU && tutorial_invite) {", tick.index("static bool tutorial_menu_tick("))
d = tick.index("    if (type==MM_WINDOW_SINGLE_PLAYER", c)
Path(sys.argv[1]).write_text("\n".join([
    function(startup, "static bool startup_key_event(const SDL_Event* event,bool expert)"),
    "static bool welcome_key(int type, SDL_Event* event) {", gate(dispatch), "return false; }",
    "static bool welcome_tick(int type) {", tick[c:d], "return false; }",
]))
