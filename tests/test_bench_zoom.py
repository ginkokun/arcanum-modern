#!/usr/bin/env python3
"""Check the zoom step recorder and its engine hooks: no SDL, display or game files."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
tig = root / 'source/first_party/tig'


def body(path, name):
    source = (root / 'source/src' / path).read_text()
    return re.search(rf'^\w[\w *]* {name}\([^;{{}}]*\)\n\{{.*?^\}}', source, re.M | re.S)[0]


ui = (root / 'source/src/ui/modern_ui.c').read_text()
state = ui[ui.index('static int zoom_base_width,zoom_base_height;'):ui.index('bool modern_follow_camera_active(void)')]
zoom = ui[ui.index('static float world_zoom_clamp(float zoom)'):ui.index('void modern_ui_menu_tick(void)')]

SDL = r'''
#pragma once
#include <stdint.h>
#include <stdlib.h>
extern uint64_t ticks;
#define SDL_GetTicksNS() ticks
#define SDL_getenv getenv
#define SDL_arraysize(a) (sizeof(a) / sizeof(a[0]))
'''
CODE = r'''
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <SDL3/SDL.h>
#include "tig/bench_zoom.h"
uint64_t ticks = 1000;

/* modern_ui.c */
#define SDL_EVENT_MOUSE_WHEEL 1
#define SDL_MOUSEWHEEL_FLIPPED 1
#define SDL_BUTTON_LMASK 1
#define SDL_BUTTON_RMASK 2
#define SDL_BUTTON_MMASK 4
#define INTGAME_MODE_MAIN 0
#define INTGAME_MODE_SPELL 1
#define INTGAME_MODE_SKILL 2
#define INTGAME_MODE_ITEM 3
#define SDL_Log(...) ((void)0)
#define world_zoom_log(...) ((void)0)
typedef struct { int type; struct { float mouse_x, mouse_y, y; int direction; } wheel; } SDL_Event;
typedef struct SDL_Renderer SDL_Renderer;
static bool enabled = true, in_game = true, journal, fail_resize;
static int logical_w = 1280, logical_h = 720;
static const float canvas_w = 1600, canvas_h = 900;
static void *window = (void*)1;
static SDL_Renderer* renderer;
static bool visible(void) { return true; }
static bool mainmenu_ui_is_active(void) { return false; }
static int native_panel(void) { return 0; }
static bool intgame_is_compact_interface(void) { return false; }
static int intgame_mode_get(void) { return INTGAME_MODE_MAIN; }
static int hrp_iso_window_width_get(void) { return logical_w; }
static int hrp_iso_window_height_get(void) { return logical_h; }
static bool SDL_GetWindowSize(void* win, int* w, int* h) { (void)win; *w = 1280; *h = 720; return true; }
static bool SDL_GetRenderOutputSize(void* r, int* w, int* h) { return SDL_GetWindowSize(r, w, h); }
static unsigned SDL_GetMouseState(float* x, float* y) { (void)x; (void)y; return 0; }
static bool SDL_RenderCoordinatesFromWindow(void* r, float x, float y, float* rx, float* ry)
{
    (void)r; *rx = x * logical_w / 1280; *ry = y * logical_h / 720; return true;
}
static bool hud_region(float x, float y) { (void)x; (void)y; return false; }

/* intgame.c and gamelib.c: each stub spends a distinct time */
typedef struct { int x, y, width, height; } TigRect;
typedef int tig_window_handle_t;
typedef struct { TigRect rect; } TigWindowData;
typedef struct { int window_handle; TigRect window_rect, content_rect; } GameResizeInfo;
enum { TIG_OK, TIG_ERR_GENERIC, PC_LENS_MODE_NONE, PC_LENS_MODE_PASSTHROUGH, OBJ_HANDLE_NULL = 0 };
static int dword_64C52C, intgame_pc_lens_mode = PC_LENS_MODE_NONE;
static TigRect intgame_pc_lens_dst_rect;
static int tig_window_data(int w, TigWindowData* d) { (void)w; d->rect = (TigRect) { 0, 0, logical_w, logical_h }; return TIG_OK; }
static int tig_window_resize_world(int w, int width, int height)
{
    (void)w; ticks += 100;
    if (fail_resize) return TIG_ERR_GENERIC;
    logical_w = width; logical_h = height;
    bench_zoom_count(BZ_ART_FLUSHES, 1);
    return TIG_OK;
}
static void gamelib_resize(GameResizeInfo* r) { (void)r; ticks += 20; }
static void target_resize(GameResizeInfo* r) { (void)r; }
static void iso_resize(GameResizeInfo* r) { (void)r; ticks += 3; }
static void sub_558130(TigRect* r) { (void)r; }
static void combat_ui_resize(GameResizeInfo* r) { (void)r; }
static void follower_ui_resize(GameResizeInfo* r) { (void)r; }
static bool tig_window_is_hidden(int w) { (void)w; return false; }
static void follower_ui_hide(void) { }
static void location_origin_reframe(int x, int y) { (void)x; (void)y; }
static void object_hover_obj_set(int64_t o) { (void)o; }
static void iso_invalidate_rect(TigRect* r) { (void)r; }
static int tig_video_renderer_get(SDL_Renderer** r) { (void)r; return TIG_ERR_GENERIC; }
static void tig_mouse_set_position(int x, int y) { (void)x; (void)y; }

typedef struct TigRectListNode { TigRect rect; struct TigRectListNode* next; } TigRectListNode;
typedef struct { int unused; } LocRect, SectorRect, SectorListNode;
typedef struct { TigRect* screen_rect; LocRect* loc_rect; SectorRect* sector_rect; SectorListNode* sectors; TigRectListNode** rects; } GameDrawInfo;
#define BENCH_BEGIN(name, stage) ((void)0)
#define BENCH_END(name) ((void)0)
#define bench_world(r) ((void)0)
#define bench_rect(a, b, c) ((void)0)
#define VIEW_TYPE_ISOMETRIC 0
static struct { int type; } gamelib_view_options;
static int gamelib_renderlock_cnt = 1, gamelib_window_rect_x, gamelib_window_rect_y;
static bool in_draw, gamelib_dirty;
static TigRect gamelib_iso_content_rect_ex;
static TigRectListNode *gamelib_dirty_rects_head, *gamelib_pending_dirty_rects_head;
static bool location_screen_rect_to_loc_rect(TigRect* r, LocRect* l) { (void)r; (void)l; return true; }
static bool sector_rect_from_loc_rect(LocRect* l, SectorRect* s) { (void)l; (void)s; return true; }
static SectorListNode* sector_list_create(LocRect* l) { (void)l; return NULL; }
static void sector_list_destroy(SectorListNode* n) { (void)n; }
static void tig_window_invalidate_rect(TigRect* r) { (void)r; }
static void tig_rect_node_destroy(TigRectListNode* n) { (void)n; }
static void draw(GameDrawInfo* d) { (void)d; ticks += 7; }
static void (*gamelib_draw_func)(GameDrawInfo*) = draw;
bool modern_world_resize(int width, int height, float anchor_x, float anchor_y);
@BODIES@

static void wheel(float y)
{
    SDL_Event e = { .type = SDL_EVENT_MOUSE_WHEEL, .wheel = { 640, 360, y, 0 } };
    assert(world_zoom_event(&e));
    ticks += 1;
}
static void redraw(void) { gamelib_dirty = true; assert(gamelib_draw()); }

int main(int argc, char** argv)
{
    assert(argc == 2);
    const char* mode = argv[1];
    /* Work outside a step is never charged, even to the next one. */
    bench_zoom_count(BZ_MOUNTS, 9);
    assert(!bench_zoom_clock());
    bench_zoom_present(true, 1, true);
    redraw();
    world_zoom_sync(); /* first sync: no resize, the wheel is now accepted */
    if (!strcmp(mode, "engine")) {
        wheel(1); wheel(1); wheel(1); /* one frame, one resize; the third is past the limit */
        world_zoom_sync();
        assert(!gamelib_draw()); /* a clean world is not a redraw */
        bench_zoom_present(false, 0, true); /* so this present does not end the step */
        redraw();
        uint64_t start = bench_zoom_clock();
        const char *bench = getenv("ARC_BENCH"), *attribute = getenv("ARC_BENCH_ZOOM");
        assert((start != 0) == (bench && attribute && *bench == '1' && *attribute == '1'));
        ticks += 5; bench_zoom_charge(BZ_LOAD, start);
        bench_zoom_charge(BZ_LOAD, 0);
        bench_zoom_count(BZ_DECODED_BYTES, UINT64_C(5000000000));
        ticks += 11; bench_zoom_present(true, 1, true);
        bench_zoom_count(BZ_MOUNTS, 9);
        redraw(); bench_zoom_present(true, 1, true);

        fail_resize = true; wheel(-1); world_zoom_sync(); world_zoom_sync();
        fail_resize = false; wheel(-1); world_zoom_sync();
        redraw(); bench_zoom_present(false, 3, false); /* still owes an HD frame */
        redraw(); bench_zoom_present(true, 1, true);

        /* A wheel event that ends in no resize must not label a later one. */
        bench_zoom_wheel(9); world_zoom_sync();
        assert(modern_world_resize(900, 700, .5f, .5f) && modern_world_resize(900, 700, .5f, .5f));
        redraw(); bench_zoom_present(true, 1, true);
        assert(modern_world_resize(910, 700, .5f, .5f));
        assert(modern_world_resize(920, 700, .5f, .5f)); /* left unfinished at exit */
    } else {
        assert(!strcmp(mode, "cap"));
        for (int i = 0; i < 5000; ++i) assert(modern_world_resize(900 + i % 2, 700, 0, 0));
    }
    puts("ok");
    return 0;
}
'''

# The end of the real tig_video_flip, from the present on, with a scripted SDL and HD state.
video = (tig / 'src/video.c').read_text()
flip = video[video.index('int tig_video_flip(void)'):]
flip = flip[flip.index('    BENCH_END(parent);\n#ifdef ARC_HD_SLICE\n    if (!hd_current(&next)'):flip.index('\n}\n') + 2]
publication = re.search(r'typedef struct(?: \w+)? \{[^}]*\{[^}]*HD_TEXTURE[^}]*\}[^}]*\} HdPublication;',
                        (tig / 'include/tig/video.h').read_text())[0]
PRESENT = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <SDL3/SDL.h>
#include "tig/bench_zoom.h"
uint64_t ticks = 1000;
enum { TIG_OK, TIG_ERR_GENERIC };
@PUBLICATION@
static struct { void* renderer; } tig_video_state;
static bool present_ok, resize_pending;
static bool SDL_RenderPresent(void* r) { (void)r; ticks += 5; return present_ok; }
#define BENCH_END(name) ((void)0)
#define BENCH_PRESENT(path, call) (call)
#ifdef ARC_HD_SLICE
static HdPublication published;
static struct { bool attempted; } live = { true };
static int device_lost;
#define SDL_GetAtomicInt(a) (*(a))
static bool hd_current(const HdPublication* next) { (void)next; return true; }
static bool tig_video_hd_resize_pending(void) { return resize_pending; }
static void hd_recovery_presented(const HdPublication* next) { (void)next; }
static void hd_targets_classic_presented(void) { }
static void hd_release_texture(void) { }
static void hd_switched(void) { }
#define hd_ambient_present(...) ((void)0)
#endif
static int flip(HdPublication next)
{
    (void)next;
@FLIP@
static int show(bool ok, int reason)
{
    present_ok = ok;
    return flip((HdPublication) { .hd = reason == HD_READY, .reason = reason });
}
static void step(void)
{
    bench_zoom_resize(900, 700);
    assert(bench_zoom_resized(true));
    bench_zoom_modules();
    ticks += 7;
    bench_zoom_redrawn(bench_zoom_clock());
}

int main(void)
{
#ifdef ARC_HD_SLICE
    /* What the next present retries, once and twice; a failed present counts for nothing. */
    static const int retried[] = { HD_INCOMPLETE, HD_REJECTED, HD_OUTPUT, HD_TEXTURE };
    for (int i = 0; i < 4; ++i) {
        step();
        assert(show(true, retried[i]) == TIG_OK && show(true, retried[i]) == TIG_OK);
        assert(show(false, HD_READY) == TIG_ERR_GENERIC);
        assert(show(true, HD_READY) == TIG_OK);
    }
    static const int lasting[] = { HD_CLASSIC, HD_PACK, HD_MEMORY };
    for (int i = 0; i < 3; ++i) {
        step();
        assert(show(true, lasting[i]) == TIG_OK);
        assert(show(true, HD_READY) == TIG_OK); /* after the step */
    }
    step();
    resize_pending = true;
    assert(show(true, HD_CLASSIC) == TIG_OK);
    resize_pending = false;
    assert(show(true, HD_READY) == TIG_OK);
    step();
    assert(show(true, HD_TEXTURE) == TIG_OK); /* never restored: the next size ends it */
    step();
    assert(show(true, HD_OUTPUT) == TIG_OK); /* never restored: the exit ends it */
#else
    step();
    assert(show(false, HD_CLASSIC) == TIG_OK); /* the engine ignores it, as before */
    assert(show(true, HD_CLASSIC) == TIG_OK);
    step();
    assert(show(false, HD_CLASSIC) == TIG_OK);
#endif
    puts("ok");
    return 0;
}
'''


def run(exe, mode, **switches):
    env = {k: v for k, v in os.environ.items() if not k.startswith('ARC_')} | switches
    result = subprocess.run([exe, mode], env=env, check=True, capture_output=True, text=True, timeout=30)
    assert result.stdout == 'ok\n'
    lines = result.stderr.splitlines()
    assert all(line.startswith('ARC_BENCH_ZOOM {') for line in lines), result.stderr
    return [json.loads(line.split(' ', 1)[1]) for line in lines]


ON = dict(ARC_BENCH='1', ARC_BENCH_ZOOM='1')
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'SDL3').mkdir()
    (tmp / 'SDL3/SDL.h').write_text(SDL)
    bodies = '\n'.join([state, body('ui/intgame.c', 'modern_world_resize'), body('game/gamelib.c', 'gamelib_draw'), zoom])
    (tmp / 'zoom.c').write_text(CODE.replace('@BODIES@', bodies))
    flags = [*os.environ.get('CC', 'cc').split(), '-std=c17', '-Wall', '-Wextra', '-Werror', '-Wno-unused',
             '-I', str(tmp), '-I', str(tig / 'include')]
    subprocess.run([*flags, '-DARC_BENCH', str(tmp / 'zoom.c'), str(tig / 'src/bench_zoom.c'),
                    '-lm', '-o', str(tmp / 'zoom')], check=True)

    steps = run(tmp / 'zoom', 'engine', **ON)
    assert [(s['step'], s['end']) for s in steps] == [
        (1, 'presented'), (2, 'failed'), (3, 'presented'), (4, 'presented'), (5, 'superseded'), (6, 'unfinished')]
    one, failed, late, resized, superseded, last = steps
    # The limit of this window is 1.2, so the third wheel event changes nothing.
    assert one['wheels'] == 2 and one['zoom_milli'] == 1200 and (one['width'], one['height']) == (1067, 600)
    assert one['start_ns'] - one['wheel_ns'] == 3
    assert (one['window_ns'], one['modules_ns'], one['first_redraw_ns'], one['redraw_ns']) == (100, 23, 7, 7)
    assert one['end_ns'] - one['start_ns'] == 100 + 23 + 7 + 5 + 11
    assert one['load_ns'] == 5 and one['pack_ns'] == 0 and one['decoded_bytes'] == 5000000000
    assert one['mounts'] == 0 and one['art_flushes'] == 1
    assert (one['redraws'], one['presents'], one['classic_presents'], one['hd'], one['reason']) == (1, 2, 1, 1, 1)
    assert failed['wheels'] == 1 and failed['window_ns'] == 100 and failed['modules_ns'] == 0
    assert failed['reason'] == -1 and failed['presents'] == 0 and failed['art_flushes'] == 0
    assert (late['redraws'], late['presents'], late['classic_presents'], late['hd']) == (2, 2, 1, 1)
    assert (late['first_redraw_ns'], late['redraw_ns']) == (7, 14)
    assert resized['wheels'] == resized['wheel_ns'] == resized['zoom_milli'] == 0 and resized['width'] == 900
    assert superseded['width'] == 910 and superseded['presents'] == 0
    assert last['width'] == 920 and last['modules_ns'] == 23

    capped = run(tmp / 'zoom', 'cap', **ON)
    assert len(capped) == 4097 and [s['step'] for s in capped[:-1]] == list(range(1, 4097))
    assert capped[-1] == {'v': 1, 'end': 'suppressed'}
    for switches in ({}, dict(ARC_BENCH='1'), dict(ARC_BENCH_ZOOM='1'), ON | dict(ARC_BENCH_ZOOM='0'), ON | dict(ARC_BENCH='0')):
        assert run(tmp / 'zoom', 'engine', **switches) == []

    (tmp / 'present.c').write_text(PRESENT.replace('@PUBLICATION@', publication).replace('@FLIP@', flip))
    shown = ('end', 'presents', 'classic_presents', 'hd', 'reason')
    HD_CLASSIC, HD_READY, HD_OUTPUT, HD_TEXTURE, HD_PACK, HD_MEMORY = 0, 1, 4, 5, 8, 9
    for name, define, wanted in (
            # A failed present shows nothing: it neither counts nor ends the step.
            ('classic', [], [('presented', 1, 1, 0, HD_CLASSIC), ('unfinished', 0, 0, 0, -1)]),
            ('hd', ['-DARC_HD_SLICE'],
             [('presented', 3, 2, 1, HD_READY)]*4
             + [('presented', 1, 1, 0, reason) for reason in (HD_CLASSIC, HD_PACK, HD_MEMORY)]
             + [('presented', 2, 1, 1, HD_READY), ('superseded', 1, 1, 0, HD_TEXTURE), ('unfinished', 1, 1, 0, HD_OUTPUT)])):
        subprocess.run([*flags, *define, '-DARC_BENCH', str(tmp / 'present.c'), str(tig / 'src/bench_zoom.c'),
                        '-o', str(tmp / name)], check=True)
        steps = run(tmp / name, name, **ON)
        assert [tuple(s[k] for k in shown) for s in steps] == wanted, (name, steps)
        assert run(tmp / name, name) == []
        if name == 'classic':
            assert steps[0]['end_ns'] - steps[0]['start_ns'] == 7 + 5 + 5  # up to the present that worked
        # The ordinary flip builds with the hooks compiled out.
        subprocess.run([*flags, *define, str(tmp / 'present.c'), '-c', '-o', str(tmp / 'plain-present.o')], check=True)

    # An ordinary build keeps no hook: every macro but the resize itself is empty.
    (tmp / 'plain.c').write_text('''#include "tig/bench_zoom.h"
bool resize(void);
bool hooks(void)
{
    BENCH_ZOOM_CLOCK(start);
    bench_zoom_wheel(undefined); bench_zoom_synced(); bench_zoom_resize(undefined, undefined);
    bench_zoom_modules(); bench_zoom_count(undefined, undefined); bench_zoom_charge(undefined, start);
    bench_zoom_redrawn(start); bench_zoom_present(undefined, undefined, undefined);
    return bench_zoom_resized(resize());
}
''')
    subprocess.run([*flags, '-c', str(tmp / 'plain.c'), '-o', str(tmp / 'plain.o')], check=True)
    symbols = subprocess.run(['nm', str(tmp / 'plain.o')], check=True, capture_output=True, text=True).stdout
    assert 'bench_zoom' not in symbols and 'resize' in symbols
print('PASS: zoom step recorder, wheel/resize/redraw/present hooks, failed and retried presents, failed, superseded, unfinished and capped steps, switches off')
