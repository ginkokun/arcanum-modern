"""Extract the production request and drawing paths for the synthetic probe."""

import re
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2] / "source/src"
blocks = []
for path, entries in {
    "ui/modern_ui.c": ("rgba_texture", "art_evict", "art_png_room", "art_can_use_png", "art_png_pixels", "equipment_cover_pixel", "art_get", "hd_portrait",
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
assert ui.count("#define ART_PNG_BUDGET ((size_t)64 * 1024 * 1024)\n") == 1
assert ui.count('", "Improved graphics")') == 1
for label in ("Character portraits", "Item icons", "Videos", "Story slides", "Detailed local maps"):
    assert f'", "{label}")' not in ui
# Restrict the check to the production dispatch: the common guard must use
# live prefs, and a refresh in another case must not satisfy the invariant.
dispatch = re.search(r"^static bool menu_media_action\([^;{}]*\)\n\{.*?^\}", ui, re.M | re.S)
assert dispatch
source = dispatch[0]
assert "type == MM_WINDOW_OPTIONS && options_tab < 0 && !modern_graphics.deadline" in source
assert re.findall(r"^\s*case (\w+):", source, re.M) == ["VISUAL_MASTER_ACTION"]
assert "if (graphics) {" in source
assert "switch_improved_graphics();" in source
applied = re.search(r"^static void switch_improved_graphics\(void\)\n\{.*?^\}", ui, re.M | re.S)[0]
assert applied.index("return;") < applied.index("refresh_media_art();") # nothing changes when the choice was not saved
for refresher in ("apply_world_graphics();", "refresh_media_art();", "refresh_media_portraits();"):
    assert refresher in applied
# The retired replacement world-map reader must not return through the switch.
assert "world_map_clear();" not in applied
Path(sys.argv[1]).write_text("#define ART_PNG_BUDGET ((size_t)16 * 1024 * 1024)\n" + "\n\n".join(blocks) + "\n")
Path(sys.argv[2]).write_text(blocks[-1] + "\n")
