#!/usr/bin/env python3
"""Show the first frame when an art ID names a frame its art does not have."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
art = (root / "source/first_party/tig/src/art.c").read_text(encoding="utf-8")


def function(name):
    start = re.search(rf"^(?:static )?\w+ {name}\([^;\n]*\)\n\{{", art, re.M).start()
    return art[start:art.index("\n}", start) + 2]


# Every function that reads a loaded art's frame table must bound the ID's frame.
for body in re.findall(r"^\w[^;\n]*\)\n\{\n.*?^\}", art, re.M | re.S):
    if "frames_tbl[" in body or "video_buffers[" in body:
        for unbounded in ("tig_art_id_frame_get(", "tig_art_roof_id_piece_get(", "[frame - 9]"):
            assert unbounded not in body, body.split("\n", 1)[0]

# The HD drawing code reads the same tables.
for path in sorted((root / "source/first_party/tig/src").glob("hd_*.inc")):
    text = path.read_text(encoding="utf-8")
    if "frames_tbl[" in text:
        assert "tig_art_id_frame_get(" not in text.replace("art_frame_bound(tig_art_id_frame_get(", ""), path.name

frame_data = art[art.index("typedef struct TigArtFileFrameData"):art.index("// Serializeable.")]
harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef uint32_t tig_art_id_t;
#define MAX_ROTATIONS 8
enum { TIG_OK, TIG_ERR_GENERIC, TIG_ERR_IO };
enum {
    TIG_ART_TYPE_WALL, TIG_ART_TYPE_PORTAL, TIG_ART_TYPE_CRITTER,
    TIG_ART_TYPE_MONSTER, TIG_ART_TYPE_UNIQUE_NPC, TIG_ART_TYPE_ROOF,
};
typedef struct { int width, height, hot_x, hot_y, offset_x, offset_y; } TigArtFrameData;
""" + frame_data + r"""
static struct {
    struct { int num_frames; TigArtFileFrameData* frames_tbl[MAX_ROTATIONS]; } hdr;
    uint8_t** pixels_tbl[MAX_ROTATIONS];
} tig_art_cache_entries[2];
typedef __typeof__(tig_art_cache_entries[0]) TigArtCacheEntry;
static bool tig_art_mirroring_enabled = true;

// The synthetic ID is the art index, rotation and frame in decimal digits.
static int sub_51AA90(tig_art_id_t id) { return id / 1000; }
static int tig_art_id_rotation_get(tig_art_id_t id) { return id / 100 % 10; }
static int tig_art_id_frame_get(tig_art_id_t id) { return id % 100; }
static int roof_flags;
static int tig_art_id_flags_get(tig_art_id_t id) { (void)id; return roof_flags; }
static int tig_art_type(tig_art_id_t id) { (void)id; return TIG_ART_TYPE_CRITTER; }
""" + "\n".join(function(name) for name in (
    "art_frame_bound", "art_frame_get", "art_roof_piece_get", "tig_art_frame_data", "sub_502FD0", "sub_5033E0",
)) + r"""

int main(void)
{
    TigArtFrameData data;

    // Frames an art has are unchanged; any other number means the first frame.
    for (int count = 1; count <= 32; count++) {
        for (int frame = 0; frame < 128; frame++)
            assert(art_frame_bound(frame, count) == (frame < count ? frame : 0));
        assert(art_frame_bound(-1, count) == 0);
    }

    // Art 0 has three frames and art 1, like the placeholder, has one.
    for (int entry = 0; entry < 2; entry++) {
        int count = entry ? 1 : 3;
        tig_art_cache_entries[entry].hdr.num_frames = count;
        for (int rotation = 0; rotation < MAX_ROTATIONS; rotation++) {
            TigArtFileFrameData* frames = calloc(count, sizeof(*frames));
            uint8_t** pixels = calloc(count, sizeof(*pixels));
            for (int frame = 0; frame < count; frame++) {
                frames[frame] = (TigArtFileFrameData) {
                    .width = 10 + frame, .height = 1, .hot_x = 2, .offset_x = 3 + frame,
                };
                pixels[frame] = calloc(10 + frame, 1);
                pixels[frame][1] = frame == 0 ? 9 : 0;
            }
            tig_art_cache_entries[entry].hdr.frames_tbl[rotation] = frames;
            tig_art_cache_entries[entry].pixels_tbl[rotation] = pixels;
        }
    }

    for (int entry = 0; entry < 2; entry++) {
        for (int rotation = 0; rotation < MAX_ROTATIONS; rotation++) {
            for (int frame = 0; frame < 32; frame++) {
                tig_art_id_t id = entry * 1000 + rotation * 100 + frame;
                int shown = frame < (entry ? 1 : 3) ? frame : 0;
                bool mirrored = rotation > 0 && rotation < 4;
                assert(tig_art_frame_data(id, &data) == TIG_OK && data.width == 10 + shown);
                // Pointing at the picture tests the frame that is drawn.
                int x = mirrored ? 10 + shown - 2 : 1;
                assert(sub_502FD0(id, x, 0) == (shown == 0 ? TIG_OK : TIG_ERR_GENERIC));
                sub_5033E0(id, 20, 0);
            }
        }
    }

    // Roof pieces a map can name are unchanged; the rest stay inside the 13 pieces.
    for (int count = 1; count <= 13; count++) {
        tig_art_cache_entries[0].hdr.num_frames = count;
        for (int frame = 0; frame < 32; frame++) {
            int shown = frame < count && frame < 9 ? frame : 0;
            roof_flags = 0;
            assert(art_roof_piece_get(0, frame) == shown);
            roof_flags = 1;
            assert(art_roof_piece_get(0, frame) == (shown < 4 ? shown + 9 : shown));
        }
    }
    return 0;
}
"""

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp, "missing_art_frame.c")
    binary = Path(tmp, "missing_art_frame")
    source.write_text(harness, encoding="utf-8")
    subprocess.run([
        *shlex.split(os.environ.get("CC", "cc")), "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-g",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all", source, "-o", binary,
    ], check=True)
    subprocess.run([binary], check=True, env={**os.environ, "ASAN_OPTIONS": "detect_leaks=0"})

print("Art IDs with a missing frame use the first frame")
