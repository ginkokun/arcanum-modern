#!/usr/bin/env python3
"""Town map notes and crosses must show across the whole modern camera view.

The native town window covers only the 800 x 600 area around the player.
The modern map zooms out to the whole town but used that window as its
overlay, so quest notes ("?") and party crosses outside it were missing,
while hovering there still found the note's address.

This builds modern_map_local_markers from wmap_ui.c and draw_local_markers
from modern_panels.inc with stubs, puts notes and a follower far outside the
native window, and checks they are exported and drawn at native size in a
zoomed-out view. It also checks in the source that the native window stops
drawing these marks while the modern map draws them, so they are not doubled.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
wmap = Path(os.environ.get('WMAP_UI_C', root / 'source/src/ui/wmap_ui.c')).read_text()
panels = Path(os.environ.get('PANELS_INC', root / 'source/src/ui/modern_panels.inc')).read_text()


def fn(src, signature):
    marker = '\n' + signature + '\n{'
    assert marker in src, 'missing ' + signature
    start = src.index(marker) + 1
    return src[start:src.index('\n}\n', start) + 2] + '\n'


refresh = fn(wmap, 'void wmap_town_refresh_rect(TigRect* rect)')
skip = refresh.find('if (modern_map_hd) {\n        return;')
notes = refresh.find('for (note = 0;')
assert 0 <= skip < notes, 'native town window must not draw notes and crosses under the modern map'

marker = fn(wmap, 'static int modern_map_local_marker(ModernMapMarker* markers, int count, int capacity,\n    int x, int y, WmapNoteType type)')
markers = fn(wmap, 'int modern_map_local_markers(ModernMapMarker* markers, int capacity)')
draw = fn(panels, 'static void draw_local_markers(const ModernMap* map,SDL_FRect dest,float scale)')
assert 'if(local)draw_local_markers(&map,dest,scale);' in panels, 'town markers must be drawn'

code = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a) / sizeof((a)[0]))
typedef int tig_art_id_t;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { int offset_x, offset_y; } ModernMap;
typedef struct ModernMapMarker { int x, y; tig_art_id_t art_id; bool selectable; int width, height; } ModernMapMarker;
typedef enum { WMAP_NOTE_TYPE_QUEST, WMAP_NOTE_TYPE_CROSS, WMAP_NOTE_TYPE_COUNT } WmapNoteType;
typedef enum { WMAP_UI_MODE_WORLD, WMAP_UI_MODE_TOWN } WmapUiMode;
typedef struct { tig_art_id_t art_id; int width, height; } WmapNoteTypeInfo;
typedef struct { int x, y; } WmapCoords;
typedef struct { WmapCoords coords; } WmapNote;
typedef struct { WmapCoords field_3C; WmapNote* notes; int* num_notes; } WmapInfo;
typedef struct ObjectNode { int64_t obj; struct ObjectNode* next; } ObjectNode;
typedef struct { ObjectNode* head; } ObjectList;
static WmapNoteTypeInfo wmap_note_type_info[WMAP_NOTE_TYPE_COUNT] = { { 101, 20, 24 }, { 102, 16, 16 } };
static WmapInfo wmap_ui_mode_info[2];
static bool wmap_ui_created = true;
static WmapUiMode wmap_ui_mode = WMAP_UI_MODE_TOWN;
static int dword_66D878 = 7, wmap_ui_townmap = 7, wmap_ui_tmi, lists;
static ObjectNode follower = { 1, NULL };
static int64_t player_get_local_pc_obj(void) { return 99; }
static bool player_is_local_pc_obj(int64_t obj) { return obj == 99; }
static bool tig_net_is_active(void) { return false; }
static void object_list_all_followers(int64_t obj, ObjectList* l) { (void)obj; l->head = &follower; lists++; }
static void object_list_party(int64_t obj, ObjectList* l) { (void)obj; l->head = NULL; lists++; }
static void object_list_destroy(ObjectList* l) { l->head = NULL; lists--; }
static int64_t obj_field_int64_get(int64_t obj, int field) { (void)field; return obj; }
#define OBJ_F_LOCATION 0
static int logs, log_count, log_city;
static void town_notes_log(const char* event, int previous, int selected, int count, const char* outcome)
{ (void)previous; if (strcmp(event, "markers") || strcmp(outcome, "modern_view")) abort(); logs++; log_count = count; log_city = selected; }
static void townmap_loc_to_coords(int* tmi, int64_t loc, int* x, int* y) { (void)tmi; (void)loc; *x = 9000; *y = 7000; }
static SDL_FRect drawn[16]; static tig_art_id_t drawn_art[16]; static int drawn_count;
static int draw_art_id(tig_art_id_t id, SDL_FRect rect, bool fit) { (void)fit; drawn_art[drawn_count] = id; drawn[drawn_count++] = rect; return 0; }
MARKER
MARKERS
DRAW
int main(void)
{
    /* Player at (1000,1000); notes far outside the 800x600 native window. */
    WmapNote notes[3] = { { { 1100, 1050 } }, { { 12000, 9000 } }, { { 200, 15000 } } };
    int count = 3;
    WmapInfo* info = &wmap_ui_mode_info[WMAP_UI_MODE_TOWN];
    info->field_3C = (WmapCoords){ 1000, 1000 }; info->notes = notes; info->num_notes = &count;
    ModernMapMarker m[8];
    int n = modern_map_local_markers(m, 8);
    if (n != 5 || lists) { printf("expected 5 markers and no leaked lists, got %d/%d\n", n, lists); return 1; }
    if (m[1].x != 12000 || m[1].y != 9000 || m[1].art_id != 101 || m[1].width != 20 || m[1].height != 24
        || m[3].art_id != 102 || m[4].x != 9000 || m[4].y != 7000) { printf("wrong markers\n"); return 1; }
    if (logs != 1 || log_count != 5 || log_city != 7) { printf("first marker set must be logged\n"); return 1; }
    modern_map_local_markers(m, 8);
    if (logs != 1) { printf("an unchanged marker set must not be logged again\n"); return 1; }
    if (modern_map_local_markers(m, 2) != 2) { printf("capacity not respected\n"); return 1; }
    dword_66D878 = 3;
    if (modern_map_local_markers(m, 8) != 2) { printf("notes of another town must be skipped\n"); return 1; }
    dword_66D878 = 7;
    /* Whole 16000x16000 town in a 1280x1280 view: scale 0.08. */
    ModernMap map = { 0, 0 };
    draw_local_markers(&map, (SDL_FRect){ 100, 50, 1280, 1280 }, 0.08f);
    if (drawn_count != 5) { printf("expected 5 drawn markers, got %d\n", drawn_count); return 1; }
    SDL_FRect r = drawn[1];
    if (r.w != 20 || r.h != 24 || r.x != 100 + 960 - 10 || r.y != 50 + 720 - 12) {
        printf("far note drawn at %g,%g %gx%g\n", r.x, r.y, r.w, r.h); return 1;
    }
    /* Zoomed in on the player: far notes are culled. */
    drawn_count = 0;
    map = (ModernMap){ 800, 800 };
    draw_local_markers(&map, (SDL_FRect){ 0, 0, 800, 600 }, 1.0f);
    if (drawn_count != 2) { printf("expected 2 visible markers near the player, got %d\n", drawn_count); return 1; }
    puts("ok");
    return 0;
}
'''
code = code.replace('MARKERS', markers).replace('MARKER', marker).replace('DRAW', draw)
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / 't.c'; exe = Path(tmp) / 't'
    c.write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-Wno-unused-function', '-fsanitize=address,undefined',
                    '-o', str(exe), str(c)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
print('PASS town map markers cover the whole camera view')
