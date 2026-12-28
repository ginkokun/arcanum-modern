#!/usr/bin/env python3
"""The world map must draw every tile its view touches.

wmap_world_refresh_rect counted columns as width / tile_width + 1 from the
first visible tile. When the view starts partway into a tile, one more column
is visible, and it stayed black at the right edge. Modern draws the world map
through this function at large sizes, so a black band appeared and disappeared
while the map scrolled during travel.

This builds wmap_visible_tile_end from wmap_ui.c and compares it with a
brute-force tile intersection for many offsets, sizes and tile sizes, then
checks that wmap_world_refresh_rect uses it for both axes.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
wmap = Path(os.environ.get('WMAP_UI_C', root / 'source/src/ui/wmap_ui.c')).read_text()


def fn(signature):
    marker = '\n' + signature + '\n{'
    assert marker in wmap, 'missing ' + signature
    start = wmap.index(marker) + 1
    return wmap[start:wmap.index('\n}\n', start) + 2] + '\n'


refresh = fn('void wmap_world_refresh_rect(TigRect* rect)')
assert 'max_x = wmap_visible_tile_end(offset_x, tmp_rect.width, v2->rect.width, wmap_info->num_hor_tiles);' in refresh, \
    'columns must come from the visible span'
assert 'max_y = wmap_visible_tile_end(offset_y, tmp_rect.height, v2->rect.height, wmap_info->num_vert_tiles);' in refresh, \
    'rows must come from the visible span'

assert 'wmap_world_tiles_log(&tmp_rect, offset_x, offset_y, v2->rect.width, v2->rect.height,' in refresh, \
    'the drawn tile range must be logged'

code = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t Uint64;
typedef struct { int x, y, width, height; } TigRect;
typedef struct { int num_hor_tiles, num_vert_tiles; } WmapInfo;
static Uint64 now_ms = 2000;
static Uint64 SDL_GetTicks(void) { return now_ms; }
static char last_line[256], last_path[64], last_previous[80]; static int log_lines;
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line)
{
    snprintf(last_path, sizeof(last_path), "%s", path); snprintf(last_previous, sizeof(last_previous), "%s", previous);
    snprintf(last_line, sizeof(last_line), "%s", line); log_lines++;
}
SHARED
TILES
HELPER
static int brute(int offset, int size, int tile, int count)
{
    int end = 0;
    for (int i = 0; i < count; i++) {
        int a = i * tile, b = a + tile;
        if (a < offset + size && b > offset) end = i + 1;
    }
    return end;
}
static int check_log(void)
{
    WmapInfo info = { 40, 30 };
    TigRect view = { 0, 0, 1000, 600 };
    /* 1000 px from offset 100 over 256 px tiles touches columns 0..4. */
    wmap_world_tiles_log(&view, 100, 0, 256, 256, 5, 3, &info);
    if (log_lines != 1 || strcmp(last_path, "ArcanumModern/world-map.log") || strcmp(last_previous, "ArcanumModern/world-map.previous.log")
        || strcmp(last_line, "ticks_ms=2000 event=tiles view=1000x600 tile=256x256 columns=5 rows=3 covered=1")) {
        fprintf(stderr, "unexpected tile record: %s\n", last_line); return 1;
    }
    wmap_world_tiles_log(&view, 120, 0, 256, 256, 5, 3, &info);
    if (log_lines != 1) { fprintf(stderr, "an unchanged range must not be logged\n"); return 1; }
    /* The old count (one column short) leaves the right edge uncovered: logged at once. */
    wmap_world_tiles_log(&view, 100, 0, 256, 256, 4, 3, &info);
    if (log_lines != 2 || !strstr(last_line, "columns=4 rows=3 covered=0")) { fprintf(stderr, "a short range must be logged: %s\n", last_line); return 1; }
    /* Covered changes within a second are dropped. */
    wmap_world_tiles_log(&view, 100, 0, 256, 256, 5, 3, &info);
    if (log_lines != 2) { fprintf(stderr, "covered records must be limited to one per second\n"); return 1; }
    /* The shared log keeps at most 20 records per second. */
    now_ms += 5000;
    for (int i = 0; i < 40; i++) modern_world_map_log("event=test");
    if (log_lines != 22) { fprintf(stderr, "world-map.log must hold at most 20 records per second\n"); return 1; }
    return 0;
}
int main(void)
{
    if (check_log()) return 1;
    long cases = 0;
    for (int tile = 1; tile <= 64; tile += 7)
        for (int count = 1; count <= 12; count++)
            for (int offset = -3 * tile; offset <= count * tile; offset++)
                for (int size = 1; size <= count * tile + tile; size += 3) {
                    /* A view past the last tile draws nothing: the caller's first
                     * tile, offset / tile, is already past the end. */
                    if (offset >= count * tile) continue;
                    int got = wmap_visible_tile_end(offset, size, tile, count);
                    int want = brute(offset, size, tile, count);
                    if (got != want) {
                        fprintf(stderr, "offset %d size %d tile %d count %d: %d tiles, expected %d\n",
                            offset, size, tile, count, got, want);
                        return 1;
                    }
                    cases++;
                }
    printf("PASS: world map draws every tile its view touches (%ld spans)\n", cases);
    return 0;
}
'''.replace('SHARED', fn('void modern_world_map_log(const char* line)')) \
   .replace('TILES', 'static ' + fn('static void wmap_world_tiles_log(const TigRect* view, int offset_x, int offset_y, int tile_width, int tile_height,\n    int columns, int rows, const WmapInfo* info)')).replace('HELPER', 'static ' + fn('static int wmap_visible_tile_end(int offset, int size, int tile_size, int count)').replace('static static', 'static'))

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'tiles.c'
    exe = Path(tmp) / 'tiles'
    src.write_text(code.replace('static static', 'static'))
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-g', '-fsanitize=address,undefined',
                         '-fno-sanitize-recover=all', str(src), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
