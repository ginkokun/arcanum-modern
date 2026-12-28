#!/usr/bin/env python3
"""World map labels must stay next to their markers at any map zoom.

gamearea.mes gives some areas a label offset, e.g. Arbalah's House -140, 0 and
The Poachers Camp -120, -15. These are label pixels at the original 1:1 map:
the name goes left of the marker, sized for the English text. Modern multiplied
them by the map zoom while the text keeps its size, so zoomed in the names
drifted hundreds of pixels away from their markers.

Zoomed out, crowded names also drifted many rows up or down on one side of
their marker (Ancient Shipwreck ended at the top edge of the map) because the
search for a free spot never tried the marker's other side.

This builds the label placement from modern_panels.inc and checks that
left-offset labels end just left of their marker at every zoom, other labels
start just right of it, y offsets do not grow with zoom, and a name blocked on
one side moves to the free other side at the same height.
"""
from pathlib import Path
import os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
panels = Path(os.environ.get('PANELS_INC', root / 'source/src/ui/modern_panels.inc')).read_text()

start = panels.index('static void draw_travel_labels(const ModernMap* map,SDL_FRect dest,float scale)\n{')
body = panels[start:panels.index('\n}\n', start)]
assert 'offset_x*scale' not in body and 'offset_y*scale' not in body, 'label offsets must not scale with the map'
# The placement lines, from the label x/y up to the right-edge fallback.
place = body[body.index('        float full='):body.index('        x=fmaxf(dest.x+4')]
place = re.sub(r'text_measure\(0,name\)', 'text_width', place)
define = re.search(r'#define MAP_LABEL_LEFT_OFFSET .*', panels)
assert define, 'missing MAP_LABEL_LEFT_OFFSET'

search_start = body.index('        x=fmaxf(dest.x+4,fminf(x,dest.x+dest.w-width-4));\n') + len('        x=fmaxf(dest.x+4,fminf(x,dest.x+dest.w-width-4));\n')
search = body[search_start:body.index('        if(!placed){hidden++;continue;}')]
assert 'travel_labels_log(scale,visible,moved,flipped,hidden);' in body, 'label placement must be logged'
log_start = panels.index('static void travel_labels_log(float scale,int visible,int moved,int flipped,int hidden)\n{')
log_fn = panels[log_start:panels.index('\n}\n', log_start) + 3]

code = r'''
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t Uint64;
static Uint64 now_ms = 3000;
static Uint64 SDL_GetTicks(void) { return now_ms; }
static char last_line[160]; static int log_lines;
static void modern_world_map_log(const char* line) { snprintf(last_line, sizeof(last_line), "%s", line); log_lines++; }
LOG
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { int offset_x, offset_y; } ModernMapLabel;
static bool map_camera_local;
DEFINE
static int check(int ox, int oy, float scale, float px, float py)
{
    SDL_FRect dest = { 0, 0, 4000, 3000 };
    ModernMapLabel l = { ox, oy }, *label = &l;
    float height = 20, text_width = 140;
    (void)scale;
PLACE
    if (ox <= MAP_LABEL_LEFT_OFFSET) {
        if (fabsf(x + width - (px - 14)) > 0.5f) { fprintf(stderr, "offset %d zoom %.1f: left label ends at %.1f, marker %.1f\n", ox, scale, x + width, px); return 1; }
    } else if (fabsf(x - (px + 14)) > 0.5f) { fprintf(stderr, "offset %d zoom %.1f: label starts at %.1f, marker %.1f\n", ox, scale, x, px); return 1; }
    if (fabsf(y - (py - height / 2 + oy)) > 0.5f) { fprintf(stderr, "y offset %d grew with zoom %.1f\n", oy, scale); return 1; }
    return 0;
}
static SDL_FRect map_marker_rects[8], map_label_rects[8];
static int map_marker_count, map_label_count;
/* A name whose usual right-hand spot is taken must use the free left side at
 * the same height instead of drifting rows away. */
static int check_other_side(void)
{
    SDL_FRect dest = { 0, 0, 2000, 1500 };
    float px = 1000, py = 700, height = 20, width = 150, x = px + 14, y = py - height / 2;
    map_marker_count = 1;
    map_marker_rects[0] = (SDL_FRect){ px - 12, py - 12, 24, 24 };
    map_label_count = 1;
    map_label_rects[0] = (SDL_FRect){ px + 10, py - 120, 200, 240 }; /* right side fully taken */
SEARCH
    if (!placed || fabsf(rect.y - y) > 0.5f || rect.x + rect.w > px - 13) {
        fprintf(stderr, "blocked label went to %.1f,%.1f instead of the free left side at %.1f\n", rect.x, rect.y, y);
        return 1;
    }
    return 0;
}
int main(void)
{
    if (check_other_side()) return 1;
    /* Placement summary: logged on change, at most once per second. */
    travel_labels_log(0.25f, 40, 6, 3, 2);
    if (log_lines != 1 || strcmp(last_line, "event=labels scale_milli=250 visible=40 placed=38 moved=6 other_side=3 hidden=2")) {
        fprintf(stderr, "unexpected label record: %s\n", last_line); return 1;
    }
    travel_labels_log(0.25f, 40, 6, 3, 2);
    now_ms += 200; travel_labels_log(0.5f, 30, 1, 1, 0);
    if (log_lines != 1) { fprintf(stderr, "label records must be deduplicated and limited to one per second\n"); return 1; }
    now_ms += 1000; travel_labels_log(0.5f, 30, 1, 1, 0);
    if (log_lines != 2 || !strstr(last_line, "scale_milli=500")) { fprintf(stderr, "changed placement must be logged\n"); return 1; }
    const int offsets[][2] = { { -140, 0 }, { -120, -15 }, { -80, 10 }, { -60, 10 }, { -40, -15 }, { -5, 15 }, { 0, 0 }, { 0, -15 } };
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++)
        for (float scale = 0.5f; scale <= 4.0f; scale += 0.5f)
            if (check(offsets[i][0], offsets[i][1], scale, 2000, 1500)) return 1;
    puts("PASS: world map labels stay next to their markers at every zoom and use the free side before moving rows");
    return 0;
}
'''.replace('LOG', log_fn).replace('DEFINE', define.group(0)).replace('PLACE', place).replace('SEARCH', search)

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'labels.c'
    exe = Path(tmp) / 'labels'
    src.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-variable', '-g', '-fsanitize=address,undefined',
                         '-fno-sanitize-recover=all', str(src), '-o', str(exe), '-lm'], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
