"""Extract the production request and drawing paths for the synthetic probe."""

import re
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2] / "source/src"
blocks = []
for path, entries in {
    "ui/modern_ui.c": ("rgba_texture", "art_evict", "art_png_room", "art_inventory_png", "art_get", "hd_portrait",
                       "refresh_media_art", "draw_portrait"),
    "game/gmovie.c": ("gmovie_play_path",),
}.items():
    source = (root / path).read_text()
    for entry in entries:
        pattern = rf"^\w[\w *]* {entry}\([^;{{}}]*\)\n\{{.*?^\}}"
        definition = re.search(pattern, source, re.M | re.S)
        if definition is None:
            raise ValueError(f"{path}: missing definition {entry}")
        blocks.append(definition[0])
Path(sys.argv[1]).write_text("\n\n".join(blocks) + "\n")
Path(sys.argv[2]).write_text(blocks[-1] + "\n")

ui = (root / "ui/modern_ui.c").read_text()
assert ui.count('tr("Médias de remplacement", "Replacement media")') == 1
assert re.search(r"case 424:\s*if .*?modern_media_set\(!modern_media_enabled\(\)\).*?refresh_media_art", ui, re.S)
