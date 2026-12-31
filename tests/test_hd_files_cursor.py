"""Exercise the direct-present cursor and its lifetime in the manual HD files dialog."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_map_startup.inc').read_text()


def function(signature):
    start = source.index(signature)
    opening = source.index('{', start)
    depth, end = 1, opening + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


# The real loop presents with the same helper, including the deferred removal
# wait; the independent local map UI keeps its original SDL cursor.
dialog = function('static bool hd_dialog(')
assert 'hd_present(d->manual);' in dialog
assert 'if (!d->manual) SDL_ShowCursor();' in dialog
assert 'hd_wait(d->task, 60000, tr("Suppression…", "Deleting…"), d->manual)' in dialog
assert 'if (!d->manual && !cursor_visible) SDL_HideCursor();' in dialog
assert 'hd_present(manual_cursor);' in function('static bool hd_wait(')
assert 'hd_wait(process, timeout, tr("Vérification…", "Checking…"), manual_cursor)' in function('static bool hd_status_wait(')
local = function('static bool prepare_local_map_for(')
assert 'SDL_ShowCursor();' in local and 'hd_present(' not in local

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
typedef int tig_art_id_t;
typedef unsigned long long Uint64;
typedef struct { float x,y,w,h; } SDL_FRect;
typedef enum { ART_DRAW_SUBMITTED, ART_DRAW_ARTWORK_UNAVAILABLE, ART_DRAW_SUBMISSION_REFUSED } ArtDrawResult;
enum { TIG_OK, TIG_ERR };
static void* renderer = (void*)1;
static void* window = (void*)2;
static struct { bool active; } gamepad;
static bool focused=true, visible=false, coords=true, make_art=true;
static ArtDrawResult draw_result=ART_DRAW_SUBMITTED;
static int show_calls, hide_calls, draw_calls, coordinates_calls, render_step;
static float px=100,py=150;
static SDL_FRect drawn;
static void* SDL_GetMouseFocus(void) { return focused ? window : NULL; }
static int SDL_GetMouseState(float* x,float* y) {*x=px;*y=py;return 0;}
static bool SDL_CursorVisible(void) {return visible;}
static bool SDL_ShowCursor(void) {visible=true;show_calls++;return true;}
static bool SDL_HideCursor(void) {visible=false;hide_calls++;return true;}
static bool SDL_RenderCoordinatesFromWindow(void* r,float x,float y,float* outx,float* outy)
{
    assert(r==renderer);coordinates_calls++;*outx=x*2+10;*outy=y*3-20;return coords;
}
static int tig_art_interface_id_create(int n,int a,int b,int c,tig_art_id_t* id)
{
    assert(n==0 && !a && !b && !c);*id=123;return make_art ? TIG_OK : TIG_ERR;
}
static ArtDrawResult draw_art_id(tig_art_id_t id,SDL_FRect r,bool fit)
{
    assert(id==123 && fit && render_step==0);draw_calls++;drawn=r;render_step=1;return draw_result;
}
static void tig_video_apply_gamma(void* r) {assert(r==renderer && render_step<2);render_step=2;}
static bool SDL_RenderPresent(void* r) {assert(r==renderer && render_step==2);render_step=0;return true;}
'''
code += function('static void hd_present(')
code += r'''
typedef struct { int unused; } ModernHdFiles;
typedef struct { bool manual,maps_ready,media_on,maps_offered; ModernHdFiles files; Uint64 retry_at; } HdDialog;
static HdDialog state;
static bool enabled=true,skip_map_generation,proceed=true,wait_draws=true,ready=false;
static int waits,dialogs,refreshes;
static HdDialog* hd_dialog_new(bool manual) {state=(HdDialog){.manual=manual};return &state;}
static bool modern_maps_cached_ready(void){return ready;}
static bool modern_maps_ready(void){return ready;}
static Uint64 SDL_GetTicks(void){return 1;}
static bool hd_status_wait(bool refresh,Uint64 timeout,ModernHdFiles* files,bool manual_cursor)
{
    assert(!refresh && timeout==3000 && files==&state.files && manual_cursor==state.manual);
    waits++;if(wait_draws)hd_present(manual_cursor);return true;
}
static void hd_refresh(HdDialog* d){assert(d==&state);refreshes++;}
static bool hd_offer_media(HdDialog* d){(void)d;return false;}
static bool hd_dialog(HdDialog* d,const char* exe)
{
    assert(d==&state && exe);dialogs++;
    if(!d->manual) return proceed;
    // Mouse hover, then controller, then mouse again while this dialog owns the cursor.
    gamepad.active=false;px=15;py=23;hd_present(true);
    assert(drawn.x==40 && drawn.y==49 && visible==(draw_result!=ART_DRAW_SUBMITTED));
    gamepad.active=true;hd_present(true);assert(!visible);
    gamepad.active=false;hd_present(true);assert(visible==(draw_result!=ART_DRAW_SUBMITTED));
    return proceed;
}
'''
code += function('static bool prepare_maps(')
code += r'''
int main(void)
{
    // Direct present: same interface art and coordinates; no system pointer.
    visible=true;hd_present(true);
    assert(draw_calls==1 && coordinates_calls==1 && drawn.x==210 && drawn.y==430);
    assert(drawn.w==28 && drawn.h==35 && !visible && hide_calls==1);
    hd_present(true);assert(draw_calls==2 && hide_calls==1);
    // Controller mode and other windows do not render a pointer.
    gamepad.active=true;hd_present(true);assert(draw_calls==2 && !visible);
    gamepad.active=false;focused=false;hd_present(true);assert(draw_calls==2 && !visible);
    focused=true;hd_present(true);assert(draw_calls==3 && !visible);
    // Missing art / failed submission / coordinate conversion: never lose pointer.
    draw_result=ART_DRAW_ARTWORK_UNAVAILABLE;hd_present(true);assert(visible);
    draw_result=ART_DRAW_SUBMISSION_REFUSED;hd_present(true);assert(visible);
    draw_result=ART_DRAW_SUBMITTED;coords=false;hd_present(true);assert(visible);
    coords=true;make_art=false;hd_present(true);assert(visible);
    make_art=true;hd_present(true);assert(!visible);
    // Nonmanual paths never change cursor visibility nor draw interface art.
    int before=draw_calls,shows=show_calls,hides=hide_calls;
    hd_present(false);assert(!visible && draw_calls==before && shows==show_calls && hides==hide_calls);
    visible=true;hd_present(false);assert(visible && draw_calls==before && shows==show_calls && hides==hide_calls);
    // Back/close/reopen restore the caller's exact state across wait and dialog,
    // including art fallback. Stub dialog exercises hover and input switching.
    for(int old=0;old<=1;old++)for(int result=0;result<=1;result++)for(int fail=0;fail<=1;fail++) {
        visible=old;proceed=result;draw_result=fail ? ART_DRAW_ARTWORK_UNAVAILABLE : ART_DRAW_SUBMITTED;
        assert(prepare_maps("fixture",true)==proceed);assert(visible==old);
    }
    assert(waits==8 && dialogs==8 && refreshes==8);
    // Startup path remains independent and uses no manual cursor.
    visible=true;ready=true;assert(prepare_maps("fixture",false));assert(visible);
    puts("PASS: direct presentation, pointer art and letterbox coordinates, mouse/controller/focus transitions, fallback, wait/back/close/reopen lifetime, unchanged startup/local-map scope");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-hd-cursor-') as tmp:
    path = Path(tmp) / 'probe.c'
    binary = Path(tmp) / 'probe'
    path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    str(path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
