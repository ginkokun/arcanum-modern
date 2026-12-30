"""Extract the production UI icon cache (types, state, functions and the top-bar clock) for probe.c."""

from pathlib import Path
import re
import sys


ui = Path(__file__).resolve().parents[2] / "source/src/ui"
source = (ui / "modern_ui.c").read_text()
top_bar = (ui / "modern_top_bar.inc").read_text()


def definition(name, text=source, file="modern_ui.c"):
    match = re.search(rf"^static [^\n;=]*\b{name}\([^\n;]*\)\n\{{.*?^\}}", text, re.M | re.S)
    if match is None:
        raise ValueError(f"{file}: missing definition {name}")
    return match


def declaration(pattern):
    match = re.search(pattern, source, re.M | re.S)
    if match is None:
        raise ValueError(f"modern_ui.c: missing declaration {pattern}")
    return match[0]


# The live renderer opens each frame before it draws any icon.
overlay = definition("render_overlay")[0]
if not re.match(r"static void render_overlay\(SDL_Renderer\* target\)\n\{\n\s*art_frame_begin\(\);", overlay):
    raise ValueError("render_overlay must call art_frame_begin() first")

names = ("rgba_texture", "art_frame_begin", "art_evict", "art_png_room", "art_can_use_png", "art_png_pixels", "equipment_cover_pixel", "art_get",
         "draw_art_id", "refresh_media_art")
functions = sorted((definition(name) for name in names), key=lambda match: match.start())
blocks = [
    declaration(r"^typedef enum \{\n    ART_DRAW_SUBMITTED,.*?^\} ArtDrawResult;"),
    declaration(r"^typedef struct ArtTexture \{.*?\} ArtTexture;"),
    declaration(r"^typedef struct HdPortrait \{.*?\} HdPortrait;"),
    declaration(r"^static ArtTexture arts\[\d+\];"),
    declaration(r"^static int art_count;"),
    declaration(r"^static size_t art_png_bytes;"),
    declaration(r"^static Uint64 art_frame = 1;"),
    declaration(r"^static size_t art_png_staging_bytes;[^\n]*"),
    declaration(r"^static unsigned art_png_texture_failures;"),
    declaration(r"^static unsigned art_reclaim_logs;"),
    declaration(r"^static HdPortrait hd_portraits\[\d+\];"),
    declaration(r"^static Uint64 hd_portrait_clock;"),
] + [match[0] for match in functions] + [definition("top_bar_clock", top_bar, "modern_top_bar.inc")[0]]
Path(sys.argv[1]).write_text("#define ART_PNG_BUDGET ((size_t)16 * 1024 * 1024)\n#define ART_PNG_STAGING 1\n#define ART_PNG_TEXTURE_FAILURES 1\n" + "\n\n".join(blocks) + "\n")
