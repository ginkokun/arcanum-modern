#!/usr/bin/env python3
"""Lights must never be left dangling in sector light lists, and zoomed-out light
drawing must not start from an unset location.

1. sub_4DD320 moves a light between sectors. The original tested the sectors
   crossed: an object light leaving a loaded sector for an unloaded one stayed
   in the old list, and locking the new sector loaded it, which lists object
   lights, before the light was added again. Freeing the light later removed one
   entry and left the rest dangling (heap-use-after-free on teleport, crash in
   light_draw).
2. Freeing an object light sweeps every loaded sector list, so no entry survives
   however it got there.
3. light_anchor_xy replaces a location_at() whose failure (corner off the map
   when zoomed out) left the location unset and hung light_render_internal.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
light = (root / 'source/src/game/light.c').read_text()


def fn(signature):
    start = light.index('\n' + signature + '\n{') + 1
    return light[start:light.index('\n}\n', start) + 2] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t Uint64;
static Uint64 now_ms = 10000;
static Uint64 SDL_GetTicks(void) { return now_ms; }
static char last_line[192], last_path[64], last_previous[80]; static int log_lines;
static void modern_diagnostic_log_append(const char* path, const char* previous, const char* line)
{
    snprintf(last_path, sizeof(last_path), "%s", path); snprintf(last_previous, sizeof(last_previous), "%s", previous);
    snprintf(last_line, sizeof(last_line), "%s", line); log_lines++;
}
struct Light;
static void light_sectors_log(const char* event, const struct Light* light, int count);
#define OBJ_HANDLE_NULL 0
#define LF_MODIFIED 0x80000000u

#define LOCATION_MAKE(x, y) ((int64_t)(x) | (int64_t)(y) << 32)
typedef struct { int x, y, width, height; } TigRect;
typedef struct Light { int64_t obj; int64_t loc; unsigned int flags; } Light;
typedef struct { Light* items[16]; int count; } SectorLightList;
typedef struct Sector { int64_t id; SectorLightList lights; } Sector;
typedef bool (*SectorEnumerateFunc)(Sector* sector);

/* Sector n holds locations n*100 .. n*100+99. */
static Sector sectors[4];
static bool loaded[4];
static Light* indexed_light;      /* object light the object index lists ... */
static int64_t indexed_sector;    /* ... in this sector, as the move updated it */
static int64_t sector_id_from_loc(int64_t loc) { return loc / 100; }
static bool sector_loaded(int64_t id) { return loaded[id]; }
static bool sector_light_list_add(SectorLightList* list, Light* light) { list->items[list->count++] = light; return true; }
static bool sector_light_list_remove(SectorLightList* list, Light* light)
{
    for (int i = 0; i < list->count; i++) {
        if (list->items[i] == light) {
            list->items[i] = list->items[--list->count];
            return true;
        }
    }
    return false;
}
static void light_set_location(Light* light, int64_t loc) { light->loc = loc; }
static void light_set_offset(Light* light, int x, int y) { (void)light; (void)x; (void)y; }
static bool sector_light_list_update(SectorLightList* list, Light* light, int64_t loc, int x, int y)
{
    (void)list; light_set_location(light, loc); light_set_offset(light, x, y); return true;
}
/* Locking an unloaded sector loads it, and loading lists the object lights the
 * object index places there (sector_light_list_fold). */
static bool sector_lock(int64_t id, Sector** sector)
{
    if (!loaded[id]) {
        loaded[id] = true;
        sectors[id].lights.count = 0;
        if (indexed_light && indexed_sector == id) sector_light_list_add(&sectors[id].lights, indexed_light);
    }
    *sector = &sectors[id];
    return true;
}
static bool sector_unlock(int64_t id) { (void)id; return true; }
static void sector_enumerate(SectorEnumerateFunc func)
{
    for (int i = 0; i < 4; i++) if (loaded[i] && !func(&sectors[i])) break;
}
static bool sub_4DD110(Light* light) { return light->obj == OBJ_HANDLE_NULL; }
static void light_get_rect_internal(Light* light, TigRect* rect) { (void)light; *rect = (TigRect){0}; }
static void tig_rect_union(TigRect* a, TigRect* b, TigRect* out) { (void)a; (void)b; *out = (TigRect){0}; }
static void light_invalidate_rect(TigRect* rect, bool objects) { (void)rect; (void)objects; }
static void sub_4DE4F0(Light* light, int x, int y) { (void)light; (void)x; (void)y; }

static int location_ok = 1;
static int64_t location_origin_x = 7, location_origin_y = 3;
static bool location_at(int64_t sx, int64_t sy, int64_t* loc)
{
    (void)sx; (void)sy;
    if (!location_ok) return false; /* leaves *loc unset, as the engine does */
    *loc = LOCATION_MAKE(2, 5);
    return true;
}
static void location_xy(int64_t loc, int64_t* sx, int64_t* sy)
{
    int64_t x = (int32_t)(loc & 0xffffffff), y = loc >> 32;
    *sx = location_origin_x + 40 * (y - x - 1);
    *sy = location_origin_y + 20 * (y + x);
}
''' + fn('void sub_4DD320(Light* light, int64_t loc, int offset_x, int offset_y)') \
    + fn('static void light_anchor_xy(int64_t sx, int64_t sy, int64_t* x, int64_t* y)') \
    + 'static Light* light_detach_target;\nstatic int light_detach_count;\n' \
    + fn('static void light_sectors_log(const char* event, const Light* light, int count)') \
    + fn('static bool light_detach_from_sector(Sector* sector)') \
    + fn('static void light_detach_everywhere(Light* light)') + r'''
static int entries(Light* light)
{
    int n = 0;
    for (int s = 0; s < 4; s++)
        if (loaded[s]) for (int i = 0; i < sectors[s].lights.count; i++) n += sectors[s].lights.items[i] == light;
    return n;
}
static int in_sector(int64_t s, Light* light)
{
    int n = 0;
    for (int i = 0; i < sectors[s].lights.count; i++) n += sectors[s].lights.items[i] == light;
    return n;
}
static void reset(bool l1, bool l2)
{
    for (int i = 0; i < 4; i++) { sectors[i].id = i; sectors[i].lights.count = 0; loaded[i] = false; }
    loaded[1] = l1; loaded[2] = l2;
    indexed_light = NULL;
}

int main(void)
{
    Light torch = { .obj = 42, .loc = 150 };

    /* Loaded sector -> unloaded sector, object already indexed in the new one. */
    reset(true, false);
    sector_light_list_add(&sectors[1].lights, &torch);
    indexed_light = &torch; indexed_sector = 2;
    sub_4DD320(&torch, 250, 0, 0);
    assert(in_sector(1, &torch) == 0);           /* left the old list */
    assert(entries(&torch) <= 1);                 /* never listed twice */
    assert(torch.loc == 250);

    /* Both loaded: moved exactly once. */
    torch.loc = 150; reset(true, true);
    sector_light_list_add(&sectors[1].lights, &torch);
    sub_4DD320(&torch, 250, 0, 0);
    assert(in_sector(1, &torch) == 0 && in_sector(2, &torch) == 1);

    /* Unloaded -> loaded: listed once in the new sector. */
    torch.loc = 150; reset(false, true);
    sub_4DD320(&torch, 250, 0, 0);
    assert(in_sector(2, &torch) == 1 && entries(&torch) == 1);

    /* Static lights still move between lists as before. */
    Light lamp = { .obj = 0, .loc = 150 };
    reset(true, true);
    sector_light_list_add(&sectors[1].lights, &lamp);
    sub_4DD320(&lamp, 250, 0, 0);
    assert(in_sector(1, &lamp) == 0 && in_sector(2, &lamp) == 1);

    /* Freeing sweeps every stale entry from every loaded sector. */
    reset(true, true);
    sector_light_list_add(&sectors[1].lights, &torch);
    sector_light_list_add(&sectors[2].lights, &torch);
    sector_light_list_add(&sectors[2].lights, &torch);
    sector_light_list_add(&sectors[2].lights, &lamp);
    log_lines = 0;
    light_detach_everywhere(&torch);
    assert(entries(&torch) == 0 && in_sector(2, &lamp) == 1);
    /* ... and logs how many it found, with the runtime handle only. */
    char expected[160];
    snprintf(expected, sizeof(expected), "ticks_ms=10000 event=stale_entries light=%p count=3", (void*)&torch);
    assert(log_lines == 1 && !strcmp(last_line, expected));
    assert(!strcmp(last_path, "ArcanumModern/light-sectors.log") && !strcmp(last_previous, "ArcanumModern/light-sectors.previous.log"));
    /* A clean free (sub_4D9510 already removed its only entry) logs nothing. */
    reset(true, true);
    light_detach_everywhere(&torch);
    assert(log_lines == 1);

    /* Anchor: a valid corner keeps the engine's tile anchor ... */
    int64_t x, y, tx, ty;
    location_ok = 1;
    light_anchor_xy(500, 300, &x, &y);
    location_xy(LOCATION_MAKE(2, 5), &tx, &ty);
    assert(x == tx && y == ty);
    assert(log_lines == 1);
    /* ... and an off-map corner aligns to the 40x20 tile lattice at or before it,
     * logging at most once per second. */
    location_ok = 0;
    for (int64_t sx = -100000; sx <= 100000; sx += 997) {
        for (int64_t sy = -50000; sy <= 50000; sy += 499) {
            light_anchor_xy(sx, sy, &x, &y);
            assert(x <= sx && sx - x < 40 && y <= sy && sy - y < 20);
            assert((x - location_origin_x) % 40 == 0 && (y - location_origin_y) % 20 == 0);
        }
    }
    assert(log_lines == 2 && strstr(last_line, "event=off_map_anchor"));
    now_ms += 1000; light_anchor_xy(-5, -5, &x, &y);
    assert(log_lines == 3);
    /* At most 20 records per second overall. */
    for (int i = 0; i < 40; i++) light_sectors_log("stale_entries", &torch, 1);
    assert(log_lines == 3 + 19);
    puts("PASS: lights leave their old sector list, are never listed twice, freeing sweeps stale entries, off-map corners stay on the tile lattice");
    return 0;
}
'''

render = light[light.index('\nvoid light_render_internal('):]
render = render[:render.index('\n}\n')]
assert 'location_at(' not in render, 'light_render_internal must not use an unchecked location_at()'
draw = fn('void light_draw(GameDrawInfo* draw_info)')
assert 'location_at(' not in draw, 'light_draw must not use an unchecked location_at()'
free = fn('void sub_4D93B0(Light* light)')
assert free.count('light_detach_everywhere(light);\n') == 2, 'both object-light free paths must sweep stale entries'
for part in free.split('sub_4D9570(light);')[:2]:
    assert part.rstrip().endswith('light_detach_everywhere(light);'), 'sweep must run right before the light is freed'
roof = (root / 'source/src/game/roof.c').read_text()
assert 'if (!location_at(x, y, &loc)) return false;' in roof

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'light_lists.c'
    exe = Path(tmp) / 'light_lists'
    src.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-function', '-g',
                         '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                         str(src), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
