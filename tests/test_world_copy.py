#!/usr/bin/env python3
"""Exercise the guarded world copy (world_copy.inc) against a fake SDL renderer.

Run: python3 tests/test_world_copy.py
Uses a C11 compiler ($CC, may include flags) and boundary doubles, no display.
"""
from pathlib import Path
import os, shlex, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
inc = root / 'source/first_party/tig/src/world_copy.inc'
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef enum { SDL_LOGICAL_PRESENTATION_DISABLED, SDL_LOGICAL_PRESENTATION_STRETCH,
    SDL_LOGICAL_PRESENTATION_LETTERBOX } SDL_RendererLogicalPresentation;
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct SDL_Texture SDL_Texture;
typedef struct {
    int width, height; SDL_RendererLogicalPresentation mode;
    void* target; bool clip, viewport; float scale;
    /* Fault injection: fail the Nth call of a kind (0 = never); bad_rect corrupts the restored rect. */
    int fail_disable, fail_restore, fail_draw, bad_rect;
    bool fail_draw_always, lying;
    int sets, draws, pixel_draws;
    int output_w, output_h; /* View state SDL caches; rect and current size use it. */
    int phys_w, phys_h; /* Size the backend reports. */
} SDL_Renderer;
static SDL_Renderer R;
static int logs;
static void SDL_Log(const char* fmt, ...) { (void)fmt; logs++; }
static bool SDL_GetRenderLogicalPresentation(SDL_Renderer* r, int* w, int* h, SDL_RendererLogicalPresentation* m)
{ *w = r->width; *h = r->height; *m = r->mode; return true; }
static bool SDL_GetRenderLogicalPresentationRect(SDL_Renderer* r, SDL_FRect* rect)
{
    *rect = (SDL_FRect){0, 0, r->output_w, r->output_h};
    if (r->lying) rect->w = 1919; /* True result, wrong state. */
    return true;
}
static bool SDL_SetRenderLogicalPresentation(SDL_Renderer* r, int w, int h, SDL_RendererLogicalPresentation m)
{
    r->sets++;
    if (m == SDL_LOGICAL_PRESENTATION_DISABLED) {
        if (r->fail_disable && !--r->fail_disable) return false;
    } else if (r->fail_restore && !--r->fail_restore) {
        r->mode = SDL_LOGICAL_PRESENTATION_DISABLED; /* Half-applied failure. */
        return false;
    }
    r->width = w; r->height = h; r->mode = m;
    r->lying = m != SDL_LOGICAL_PRESENTATION_DISABLED && r->bad_rect && r->bad_rect--;
    return true;
}
static bool SDL_RenderTexture(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* s, const SDL_FRect* d)
{
    (void)t; (void)s; (void)d;
    r->draws++;
    if (r->mode == SDL_LOGICAL_PRESENTATION_DISABLED) r->pixel_draws++;
    if (r->fail_draw_always && r->mode == SDL_LOGICAL_PRESENTATION_DISABLED) return false;
    return !(r->fail_draw && !--r->fail_draw);
}
static bool SDL_GetCurrentRenderOutputSize(SDL_Renderer* r, int* w, int* h)
{ *w = r->output_w; *h = r->output_h; return true; }
static bool SDL_GetRenderOutputSize(SDL_Renderer* r, int* w, int* h)
{ *w = r->phys_w; *h = r->phys_h; return true; }
static void* SDL_GetRenderTarget(SDL_Renderer* r) { return r->target; }
static bool SDL_RenderClipEnabled(SDL_Renderer* r) { return r->clip; }
static bool SDL_RenderViewportSet(SDL_Renderer* r) { return r->viewport; }
static bool SDL_GetRenderScale(SDL_Renderer* r, float* x, float* y) { *x = *y = r->scale; return true; }
#include "world_copy.inc"

static void reset(SDL_RendererLogicalPresentation mode)
{
    R = (SDL_Renderer){.width = 1670, .height = 940, .mode = mode, .scale = 1, .output_w = 1920, .output_h = 1080,
        .phys_w = 1920, .phys_h = 1080};
    memset(&world_copy_state, 0, sizeof(world_copy_state));
    logs = 0;
}
static void logical_intact(void) { assert(R.width == 1670 && R.height == 940 && R.mode == SDL_LOGICAL_PRESENTATION_STRETCH); }

int main(void)
{
    SDL_Texture* t = NULL;
    /* Default view: one pixel copy, presentation restored, nothing counted. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH);
    assert(world_copy(&R, t) && R.pixel_draws == 1 && R.draws == 1 && world_copy_state.pixel == 1);
    logical_intact(); assert(!world_copy_state.skipped && !world_copy_state.failed && !logs);

    /* Not STRETCH (e.g. letterboxed menus): plain copy, untouched, uncounted. */
    reset(SDL_LOGICAL_PRESENTATION_LETTERBOX);
    assert(world_copy(&R, t) && R.draws == 1 && !R.pixel_draws && !R.sets && !world_copy_state.skipped);

    /* Each non-default view state selects the logical copy, counted as a skip. */
    for (int k = 0; k < 4; k++) {
        reset(SDL_LOGICAL_PRESENTATION_STRETCH);
        if (k == 0) R.target = &R; else if (k == 1) R.clip = true; else if (k == 2) R.viewport = true; else R.scale = 2;
        assert(world_copy(&R, t) && R.draws == 1 && !R.pixel_draws && !R.sets);
        logical_intact(); assert(world_copy_state.skipped == 1 && !world_copy_state.failed && logs == 1);
    }

    /* Disable refused, original mode verified: logical copy this frame, counted as a refusal. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_disable = 1;
    assert(world_copy(&R, t) && R.draws == 1 && !R.pixel_draws);
    logical_intact(); assert(world_copy_state.refused == 1 && !world_copy_state.skipped && !world_copy_state.failed);

    /* Pixel draw fails: withheld with the mode restored; next frame logical, then pixels. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_draw = 1;
    assert(!world_copy(&R, t)); logical_intact(); assert(world_copy_state.failed == 1 && !world_copy_state.restore_pending);
    assert(world_copy(&R, t) && R.pixel_draws == 1 && R.draws == 2 && world_copy_state.skipped == 1);
    assert(world_copy(&R, t) && R.pixel_draws == 2 && world_copy_state.pixel == 1);

    /* Restore refused (false result, half-applied): withheld; next frame re-asserts, logical; then pixels. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_restore = 1;
    assert(!world_copy(&R, t) && R.mode == SDL_LOGICAL_PRESENTATION_DISABLED);
    assert(world_copy_state.restore_pending && world_copy_state.failed == 1);
    assert(world_copy(&R, t)); logical_intact();
    assert(!world_copy_state.restore_pending && R.pixel_draws == 1 && R.draws == 2 && world_copy_state.skipped == 1);
    assert(world_copy(&R, t) && R.pixel_draws == 2);

    /* Restore reports success, getter returns another rectangle: same sequence. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.bad_rect = 1;
    assert(!world_copy(&R, t) && world_copy_state.restore_pending && world_copy_state.failed == 1);
    R.bad_rect = 0;
    assert(world_copy(&R, t) && R.draws == 2 && R.pixel_draws == 1 && world_copy_state.skipped == 1);
    assert(world_copy(&R, t) && R.pixel_draws == 2);

    /* Restore refused, then the window is resized with the same aspect: the
     * re-assert checks the current output, not the rectangle saved before. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_restore = 1;
    assert(!world_copy(&R, t));
    R.output_w = R.phys_w = 2560; R.output_h = R.phys_h = 1440;
    assert(world_copy(&R, t) && !world_copy_state.restore_pending && R.draws == 2 && R.pixel_draws == 1);
    assert(world_copy(&R, t) && R.pixel_draws == 2 && world_copy_state.failed == 1);

    /* Re-assert with a stale view: the window grew but SDL's cached view (rectangle and
     * current size) still has the old output. Withheld until it is current. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_restore = 1;
    assert(!world_copy(&R, t));
    R.phys_w = 2560; R.phys_h = 1440;
    assert(!world_copy(&R, t) && world_copy_state.restore_pending && world_copy_state.failed == 2 && R.draws == 1);
    R.output_w = 2560; R.output_h = 1440;
    assert(world_copy(&R, t) && !world_copy_state.restore_pending && R.draws == 2);

    /* Re-assert fails: frame withheld and counted, nothing drawn over the unverified mode. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_restore = 1;
    assert(!world_copy(&R, t)); R.fail_restore = 1;
    assert(!world_copy(&R, t) && world_copy_state.restore_pending && world_copy_state.failed == 2 && R.draws == 1);
    assert(world_copy(&R, t) && R.draws == 2); logical_intact();
    assert(world_copy_state.failures_in_row == 1); /* Re-asserts are not pixel attempts. */

    /* Persistent draw failure: exactly three withheld frames, then logical until a resize. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.fail_draw_always = true;
    int dropped = 0;
    for (int i = 0; i < 20; i++) dropped += !world_copy(&R, t);
    assert(dropped == 3 && world_copy_state.latched && world_copy_state.failed == 3);
    assert(R.pixel_draws == 3 && R.draws == 20); logical_intact();
    R.fail_draw_always = false;
    assert(world_copy(&R, t) && R.pixel_draws == 3); /* Still latched. */
    world_copy_rearm();
    assert(world_copy(&R, t) && R.pixel_draws == 4 && world_copy_state.pixel == 1);

    /* Failures separated by a successful pixel frame do not latch. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH);
    for (int i = 0; i < 5; i++) {
        R.fail_draw = 1; assert(!world_copy(&R, t));
        assert(world_copy(&R, t)); assert(world_copy(&R, t)); /* Logical, then pixels. */
    }
    assert(!world_copy_state.latched && world_copy_state.failed == 5 && world_copy_state.pixel == 5);

    /* Logging is bounded: 1, 2, 4, 8... of each kind. */
    reset(SDL_LOGICAL_PRESENTATION_STRETCH); R.clip = true;
    for (int i = 0; i < 1000; i++) assert(world_copy(&R, t));
    assert(world_copy_state.skipped == 1000 && logs == 10);
    puts("PASS: world copy default view, skip/refusal/failure classes, recovery, latch and resize, bounded log");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-world-copy-') as d:
    p = Path(d); (p / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                    '-I', str(inc.parent), str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
