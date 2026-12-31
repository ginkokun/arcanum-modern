"""Extract the production bounded slide and game map paths for the synthetic probe."""

import re
from pathlib import Path
import sys


root = Path(__file__).resolve().parents[2] / "source/src/ui"
blocks = []
blocks.append((root / "modern_hd_slide.c").read_text())


def function(path, name, end=r"^\}"):
    match = re.search(rf"^\w[\w *]*?\b{name}\([^;{{}}]*\)\n\{{.*?{end}", (root / path).read_text(), re.M | re.S)
    if match is None:
        raise ValueError(f"{path}: missing definition {name}")
    return match[0]


slide = (root / "slide_ui.c").read_text()
blocks.append(slide[slide.index("static SDL_Texture* slide_ui_native_texture;"):
                    slide.index("/**\n * Called when a module is being loaded.")])
credits = (root / "modern_credits.inc").read_text()
blocks.append(credits[:credits.index("/* Compare a coarse grid")])
blocks.append(function("modern_credits.inc", "credit_load_page_image"))
blocks.append(function("modern_ui.c", "rgba_texture"))
blocks.append(function("modern_map_cache.inc", "map_overlay_texture"))
# The retired replacement must not be reachable from the game-map path.
for name in ("modern_media.h", "modern_media.c", "modern_panels.inc", "modern_ui.c", "wmap_ui.c"):
    source = (root / name).read_text()
    assert "hd-worldmap" not in source and "MODERN_MEDIA_WORLD_MAP" not in source, name
    assert "world_map_ready(" not in source and "world_map_draw(" not in source, name
# Keep the real tile bounds and diagnostics used by the extracted draw path.
for name in ("modern_world_map_log", "wmap_world_tiles_log", "wmap_visible_tile_end"):
    blocks.append(function("wmap_ui.c", name))
# Terrain and continent marks; the rest of the travel map needs game art.
overview = r"    if \(modern_map_render_pass == 2\) \{.*?^    \}\n"
blocks.append(function("wmap_ui.c", "wmap_world_refresh_rect", overview) + "}")
Path(sys.argv[1]).write_text("\n\n".join(blocks) + "\n")
