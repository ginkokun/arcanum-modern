#!/usr/bin/env python3
"""Town maps without HD tiles must not stall or hoard memory when zoomed out.

Without the generated HD map cache, town maps are drawn from the game's own
256 x 256 tiles; Caladon has 3193 and Tarant 6191. Zooming out brought all of
them into view, and each was read, decoded and uploaded on the UI thread in
that one frame, then kept at full size (hundreds of megabytes).

This builds map_bitmap_texture and map_bitmap_evict_full from
modern_map_bitmap.inc with stubs and checks the 1/4-size box filter and the
least-recently-drawn eviction, then checks in the source that tile
conversion is bounded per frame and that zoomed-out views use the small
copies.
"""
from pathlib import Path
import os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get('MAP_BITMAP_INC', root / 'source/src/ui/modern_map_bitmap.inc')).read_text()


def fn(signature):
    marker = '\n' + signature + '\n{'
    assert marker in src, 'missing ' + signature
    start = src.index(marker) + 1
    return src[start:src.index('\n}\n', start) + 2] + '\n'


draw = fn('static bool map_bitmap_draw(const ModernMap* map,SDL_FRect dest,float scale)')
assert 'SDL_GetTicksNS()-budget_start<MAP_BITMAP_FRAME_BUDGET_NS' in draw, 'tile conversion must be bounded per frame'
assert 'bool small=' in draw and 'map_bitmap_small[index]' in draw, 'zoomed-out views must use small copies'
assert 'map_bitmap_evict_full();' in draw, 'full-size tiles must be capped'
defines = ''.join(l + '\n' for l in src.splitlines() if l.startswith('#define MAP_BITMAP_'))
statics = re.search(r'static SDL_Texture \*\*map_bitmap_tiles.*?map_bitmap_pending;\n', src, re.S).group(0)
assert 'if(pending)map_bitmap_log("budget"' in draw and 'map_bitmap_log("complete"' in draw, 'tile loading must be logged'

code = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t Uint32; typedef uint64_t Uint64;
typedef struct SDL_Texture { int w, h; Uint32* pixels; } SDL_Texture;
typedef struct { int width, height, pitch; void* pixels; } TigVideoBufferData;
typedef struct { TigVideoBufferData data; } TigVideoBuffer;
#define TIG_OK 0
static int destroyed;
static int tig_video_buffer_lock(TigVideoBuffer* b) { (void)b; return TIG_OK; }
static int tig_video_buffer_unlock(TigVideoBuffer* b) { (void)b; return TIG_OK; }
static int tig_video_buffer_data(TigVideoBuffer* b, TigVideoBufferData* d) { *d = b->data; return TIG_OK; }
static SDL_Texture* rgba_texture(int w, int h, Uint32* pixels)
{
    SDL_Texture* t = malloc(sizeof(*t));
    t->w = w; t->h = h; t->pixels = malloc((size_t)w * h * 4);
    memcpy(t->pixels, pixels, (size_t)w * h * 4);
    return t;
}
static void SDL_DestroyTexture(SDL_Texture* t) { if (t) { free(t->pixels); free(t); destroyed++; } }
static Uint64 now_ms = 5000;
static Uint64 SDL_GetTicks(void) { return now_ms; }
static char last_line[256], last_path[64], last_previous[80]; static int lines;
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line)
{ snprintf(last_path, sizeof(last_path), "%s", path); snprintf(last_previous, sizeof(last_previous), "%s", previous);
  snprintf(last_line, sizeof(last_line), "%s", line); lines++; }
DEFINES
STATICS
TEXTURE
EVICT
LOG

int main(void)
{
    /* Box filter: a 256x256 tile of 4x4 blocks averages exactly. */
    static Uint32 tile[256 * 256];
    for (int y = 0; y < 256; y++) for (int x = 0; x < 256; x++)
        tile[y * 256 + x] = (Uint32)(((x / 4) & 0xFF) << 16 | ((y / 4) & 0xFF) << 8 | ((x + y) % 2 ? 40 : 20));
    TigVideoBuffer buffer = { { 256, 256, 256 * 4, tile } };
    SDL_Texture* small = map_bitmap_texture(&buffer, MAP_BITMAP_SMALL_DIVISOR);
    if (!small || small->w != 256 / MAP_BITMAP_SMALL_DIVISOR || small->h != 256 / MAP_BITMAP_SMALL_DIVISOR) {
        fprintf(stderr, "small copy has the wrong size\n"); return 1;
    }
    for (int y = 0; y < small->h; y++) for (int x = 0; x < small->w; x++) {
        Uint32 c = small->pixels[y * small->w + x];
        if (((c >> 16) & 0xFF) != (Uint32)(x * MAP_BITMAP_SMALL_DIVISOR / 4) || ((c >> 8) & 0xFF) != (Uint32)(y * MAP_BITMAP_SMALL_DIVISOR / 4)
            || (c & 0xFF) != 30 || (c >> 24) != 0xFF) {
            fprintf(stderr, "box filter wrong at %d,%d: %08x\n", x, y, c); return 1;
        }
    }
    SDL_Texture* full = map_bitmap_texture(&buffer, 1);
    if (!full || full->w != 256 || memcmp(full->pixels + 1, &(Uint32){ tile[1] | 0xFF000000u }, 4)) {
        fprintf(stderr, "full copy must keep every pixel\n"); return 1;
    }
    SDL_DestroyTexture(small); SDL_DestroyTexture(full); destroyed = 0;

    /* Eviction: at the limit, the least recently drawn tile not used this frame goes. */
    map_bitmap_count = MAP_BITMAP_FULL_LIMIT + 8;
    map_bitmap_tiles = calloc(map_bitmap_count, sizeof(*map_bitmap_tiles));
    map_bitmap_used = calloc(map_bitmap_count, sizeof(*map_bitmap_used));
    map_bitmap_frame = 1000;
    for (int i = 0; i < MAP_BITMAP_FULL_LIMIT; i++) {
        map_bitmap_tiles[i] = rgba_texture(1, 1, &(Uint32){ 0 });
        map_bitmap_used[i] = 500 + i;
    }
    map_bitmap_used[0] = map_bitmap_frame;  /* drawn this frame: must stay */
    map_bitmap_full_count = MAP_BITMAP_FULL_LIMIT;
    map_bitmap_evict_full();
    if (destroyed != 1 || !map_bitmap_tiles[0] || map_bitmap_tiles[1] || map_bitmap_full_count != MAP_BITMAP_FULL_LIMIT - 1) {
        fprintf(stderr, "eviction must drop the oldest tile not drawn this frame\n"); return 1;
    }
    map_bitmap_evict_full(); /* below the limit: nothing happens */
    if (destroyed != 1) { fprintf(stderr, "evicted below the limit\n"); return 1; }
    /* Diagnostics: budget frames at most once per second, completion always. */
    map_bitmap_log("budget", 7, true, 12, 300, 4100000);
    if (lines != 1 || strcmp(last_path, "ArcanumModern/map-tiles.log") || strcmp(last_previous, "ArcanumModern/map-tiles.previous.log")
        || strcmp(last_line, "ticks_ms=5000 event=budget townmap=7 size=small converted=12 pending=300 elapsed_us=4100 full=511 evicted=1")) {
        fprintf(stderr, "unexpected log record: %s\n", last_line); return 1;
    }
    now_ms += 500; map_bitmap_log("budget", 7, true, 12, 280, 4000000);
    if (lines != 1) { fprintf(stderr, "budget records must be limited to one per second\n"); return 1; }
    map_bitmap_log("complete", 7, false, 3, 0, 900000);
    if (lines != 2 || !strstr(last_line, "event=complete") || !strstr(last_line, "size=full")) {
        fprintf(stderr, "completion must always be logged: %s\n", last_line); return 1;
    }
    now_ms += 1000; map_bitmap_log("budget", 8, false, 1, 5, 0);
    if (lines != 3) { fprintf(stderr, "budget logging must resume after a second\n"); return 1; }
    puts("PASS: town map tiles convert within a per-frame budget, shrink when zoomed out, and full-size tiles stay capped");
    return 0;
}
'''.replace('DEFINES', defines).replace('STATICS', statics) \
   .replace('TEXTURE', fn('static SDL_Texture* map_bitmap_texture(TigVideoBuffer* buffer,int divisor)')) \
   .replace('EVICT', fn('static void map_bitmap_evict_full(void)')) \
   .replace('LOG', fn('static void map_bitmap_log(const char* event,int townmap,bool small,int converted,int pending,Uint64 elapsed_ns)'))

with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / 'bitmap.c'
    exe = Path(tmp) / 'bitmap'
    c.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-variable', '-Wno-unused-function', '-g',
                         '-fsanitize=address,undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True,
                         env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'}).stdout.strip())
