"""Extract the production request and drawing paths for the synthetic probe."""

import re
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2] / "source/src"
blocks = []
for path, entries in {
    "ui/modern_ui.c": ("rgba_texture", "art_evict", "art_png_room", "art_can_use_inventory_png", "art_inventory_png", "equipment_cover_pixel", "art_get", "hd_portrait",
                       "refresh_media_art", "refresh_media_portraits", "draw_portrait"),
    "game/gmovie.c": ("gmovie_play_path",),
}.items():
    source = (root / path).read_text()
    for entry in entries:
        pattern = rf"^\w[\w *]* {entry}\([^;{{}}]*\)\n\{{.*?^\}}"
        definition = re.search(pattern, source, re.M | re.S)
        if definition is None:
            raise ValueError(f"{path}: missing definition {entry}")
        blocks.append(definition[0])
ui = (root / "ui/modern_ui.c").read_text()
for label in ("Character portraits", "Item icons", "Videos"):
    assert ui.count(f'", "{label}")') == 1
# Restrict the check to the production dispatch: the common guard must use
# live prefs, and a refresh in another case must not satisfy the invariant.
dispatch = re.search(r"^static bool menu_media_action\([^;{}]*\)\n\{.*?^\}", ui, re.M | re.S)
assert dispatch
source = dispatch[0]
assert "type == MM_WINDOW_OPTIONS && options_tab < 0 && !modern_graphics.deadline" in source
assert "bool editable = graphics && modern_visual_improvements_enabled();" in source
for action, setter, refresher in (
    (425, "modern_media_set", "refresh_media_art"),
    (458, "modern_media_portraits_set", "refresh_media_portraits"),
    (459, "modern_media_movies_set", None),
):
    branch = re.search(rf"^\s*case {action}:(.*?)(?=^\s*(?:case \d+|default):)", source, re.M | re.S)
    assert branch and setter in branch[1] and "if (editable" in branch[1]
    if refresher:
        assert re.search(rf"if\s*\({setter}\([^{{]+\)\s*\{{\s*{refresher}\(\);", branch[1])
    else:
        assert "refresh_media_" not in branch[1]
Path(sys.argv[1]).write_text("\n\n".join(blocks) + "\n")
Path(sys.argv[2]).write_text(blocks[-1] + "\n")
