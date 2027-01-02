#!/usr/bin/env python3
"""The tactical move preview must quote the whole route, not its first eight steps."""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
anim = (root / 'source/src/game/anim.c').read_text()
intgame = (root / 'source/src/ui/intgame.c').read_text()
combat_ui = (root / 'source/src/ui/modern_combat_panel.inc').read_text()


def fn(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}', start) + 2] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define PATH_FLAG_0x0001 1u
enum {OBJ_HANDLE_NULL, OBJ_F_LOCATION};
static int64_t final_blocker;
static int expert_ai_line(int64_t actor, int64_t from, int64_t to, int64_t* blocker)
{
    assert(actor == 1 && from == to - 1);
    *blocker = final_blocker;
    return 0;
}
typedef enum {ANIM_PATH_EXECUTE, ANIM_PATH_PREVIEW, ANIM_PATH_PREVIEW_CENTERED} AnimPathMode;
typedef struct {int8_t rotations[200]; int max; int field_CC;} AnimPath;
/* One row of tiles: rotation 0 steps east. A wall can stop the route. */
static int64_t start = 100, wall = -1, calls;
static int64_t obj_field_int64_get(int64_t obj, int field) {(void)obj; (void)field; return start;}
static bool location_in_dir(int64_t loc, int rot, int64_t* out) {*out = loc + (rot == 0 ? 1 : -1); return true;}
static int64_t location_dist(int64_t a, int64_t b) {return a > b ? a - b : b - a;}
/* The engine plans at most eight steps; PATH_FLAG_0x0001 stops next to the goal. */
static int segment(int64_t from, int64_t to, AnimPath* path, unsigned flags)
{
    int steps = 0;
    for (int64_t loc = from; loc != to && steps < 8; loc++) {
        if (loc + 1 == wall) return 0;
        path->rotations[steps++] = 0;
    }
    if ((flags & PATH_FLAG_0x0001) && from + steps == to) steps--;
    return steps;
}
static bool anim_find_path(int64_t obj, int64_t from, int64_t to, AnimPath* path, unsigned flags, AnimPathMode mode)
{
    (void)obj; assert(mode == ANIM_PATH_PREVIEW_CENTERED); calls++;
    path->max = segment(from, to, path, flags);
    return path->max > 0;
}
static bool anim_preview_path(int64_t obj, int64_t to, bool adjacent, AnimPath* path)
{
    (void)obj; memset(path, 0, sizeof(*path));
    path->max = segment(start, to, path, adjacent ? PATH_FLAG_0x0001 : 0);
    return path->max > 0;
}
''' + fn(anim, 'bool anim_preview_full_path(int64_t obj, int64_t to, int64_t attack_target, AnimPath* path)') + r'''
static int quote(int64_t to, bool adjacent)
{
    AnimPath path; calls = 0;
    return anim_preview_full_path(1, to, adjacent ? 9 : 0, &path) ? path.max : -1;
}
int main(void)
{
    AnimPath first; assert(anim_preview_path(1, start + 20, false, &first) && first.max == 8);
    assert(quote(start + 5, false) == 5 && calls == 0);
    assert(quote(start + 8, false) == 8 && calls == 0);
    assert(quote(start + 20, false) == 20 && calls == 2);
    assert(quote(start + 20, true) == 19);
    assert(quote(start + 2, true) == 1);
    final_blocker = 8; assert(quote(start + 20, true) == -1);
    final_blocker = 9; assert(quote(start + 20, true) == 19);
    final_blocker = 0;
    assert(quote(start + 200, false) == 200);
    assert(quote(start + 201, false) == -1);
    wall = start + 12; assert(quote(start + 20, false) == -1);
    assert(quote(start + 11, false) == 11);
    puts("PASS: preview chains eight-step segments to the goal, stops beside attack targets, and rejects blocked or oversized routes");
    return 0;
}
'''

assert 'p->reachable = anim_preview_full_path(p->actor, p->location, p->target, &path);' in intgame, \
    'the tactical preview must quote the full route'
assert 'if((refused && !reason) || (!refused && p->cost<=0 && p->kind!=1)' in combat_ui and 'if(!refused)snprintf(text' in combat_ui, \
    'a blocked preview must not quote a cost'

with tempfile.TemporaryDirectory(prefix='arcanum-move-preview-') as d:
    src = os.path.join(d, 'test.c'); exe = os.path.join(d, 'test')
    Path(src).write_text(code)
    subprocess.run(['cc', '-std=c17', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', src, '-o', exe], check=True)
    subprocess.run([exe], check=True)
