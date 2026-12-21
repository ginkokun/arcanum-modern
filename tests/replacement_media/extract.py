"""Extract the production request and drawing paths for the synthetic probe."""

import re
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2] / "source/src"
blocks = []
for path, entries in {
    "ui/modern_ui.c": ("rgba_texture", "art_evict", "art_png_room", "art_can_use_inventory_png", "art_inventory_png", "art_get", "hd_portrait",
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
# Restrict the check to one switch case; a refresh in another case or
# unconditionally after a failed write must not satisfy the invariant.
case = re.search(r"^\s*case 425:(.*?)(?=^\s*case \d+:)", ui, re.M | re.S)
assert case is not None
assert re.match(
    r"\s*if\s*\(type\s*==\s*MM_WINDOW_OPTIONS\s*&&\s*options_tab\s*<\s*0"
    r"\s*&&\s*!modern_graphics\.deadline\)\s*\{\s*if\s*"
    r"\(modern_media_set\(!modern_media_enabled\(\)\)\)\s*\{\s*refresh_media_art\(\);",
    case[1],
)
for action, setter, refresher in (
    (438, "modern_media_portraits_set", "refresh_media_portraits"),
    (435, "modern_media_movies_set", None),
):
    branch = re.search(rf"^\s*case {action}:(.*?)(?=^\s*case \d+:)", ui, re.M | re.S)
    assert branch and setter in branch[1] and "!modern_graphics.deadline" in branch[1]
    if refresher:
        assert refresher in branch[1] and "refresh_media_art" not in branch[1]
    else:
        assert "refresh_media_" not in branch[1]
Path(sys.argv[1]).write_text("\n\n".join(blocks) + "\n")
Path(sys.argv[2]).write_text(blocks[-1] + "\n")
