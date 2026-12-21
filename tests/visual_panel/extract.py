# Mirror test_keyboard_capture.py: extract the actual dispatch branches, not a reimplementation.
from pathlib import Path
import re
import sys

ui = Path(__file__).resolve().parents[2] / "source/src/ui"
text = (ui / "modern_ui.c").read_text()
def function(signature):
    start = text.index("static " + signature + "\n{")
    return text[start:text.index("\n}", start)+2]

dispatch = function("bool handle_ui_event(SDL_Event* event)")
start = dispatch.index("    if(in_game && fonts[0].texture")
end = dispatch.index("    if(menu) {", start)
focus = re.search(r"^static int graphics_keyboard_focus\s*=[^;]+;", text, re.M)
assert focus is not None, "missing production graphics keyboard focus"
Path(sys.argv[1]).write_text("\n".join([
    function("bool inside(SDL_FRect r, float x, float y)"),
    '#include "ui/modern_top_bar.inc"',
    function("int hit(float x,float y)"),
    focus.group(),
    "static bool dispatch(SDL_Event* event) {", dispatch[start:end], "return false; }",
]))
