#!/usr/bin/env python3
"""End turn is a momentary arrow button at the end of the points bar, turn-based only."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / 'source/src/ui'
combat = (ui / 'modern_combat.inc').read_text()
controls = (ui / 'modern_combat_controls.inc').read_text()
panel = (ui / 'modern_combat_panel.inc').read_text()
main = (ui / 'modern_ui.c').read_text()


def function(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}\n', start) + 3]


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
enum {KB_END,KB_COUNT};enum {TC_END};
static const SDL_Color GOLD={204,170,95,255};
static struct {bool active;} gamepad;
static int key_binding[KB_COUNT]={8};static const char* key="E";
static float mouse_x=-1,mouse_y=-1;
static const char* tactical_text(int i){assert(i==TC_END);return "End turn";}
static const char* key_name(int i){assert(i==KB_END);return key;}
static SDL_FRect bottom_bar_rect(float x,float y,float w,float h){return (SDL_FRect){x,y+685,w,h};}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h;}
static int pressed_action=-1,arrow;enum {COMBAT_ICON_END=2};
static void combat_icon_draw(int icon,SDL_FRect r,SDL_Color c){assert(icon==COMBAT_ICON_END && r.w>20);arrow=c.g;assert(c.g>c.r && c.g>c.b);}
static int rims,buttons;static bool enabled;static SDL_FRect place;static char hint[256];
static void ellipse(float x,float y,float w,float h,SDL_Color c){(void)x;(void)y;(void)w;(void)h;if(!memcmp(&c,&GOLD,sizeof(c)))rims++;}
static void top_bar_native_button(SDL_FRect r,int action,int number,bool round,bool available)
{assert(action==1100 && number==357 && round);buttons++;enabled=available;place=r;}
static void hud_control_hint(const char* s,SDL_FRect a,float x,float w){(void)x;(void)w;assert(a.y==685);snprintf(hint,sizeof(hint),"%s",s);}
''' + '\n'.join(line for line in controls.splitlines() if line.startswith('#define COMBAT_CONTROL')) + '\n' \
    + function(controls, 'static void combat_end_turn_hint(SDL_FRect r)') \
    + function(controls, 'static void draw_end_turn_button(SDL_FRect r,bool ready)') + r'''
static void draw(bool ready){rims=buttons=0;arrow=0;hint[0]=0;draw_end_turn_button((SDL_FRect){870,645,42,42},ready);assert(buttons==1);}
int main(void)
{
    /* A gold rim and a bright arrow mark a turn that can be ended; otherwise it is inactive. */
    draw(true);assert(enabled && rims==1 && arrow>200 && !*hint);
    draw(false);assert(!enabled && !rims && arrow && arrow<100);
    assert(place.x==870 && place.y==645 && place.w==42);
    /* The hint reads the real binding. */
    mouse_x=place.x+5;mouse_y=place.y+5;
    draw(true);assert(!strcmp(hint,"End turn  [E]"));
    key="Shift + F";draw(true);assert(!strcmp(hint,"End turn  [Shift + F]"));
    gamepad.active=true;draw(true);assert(!strcmp(hint,"End turn  [L3]"));gamepad.active=false;
    key_binding[KB_END]=0;draw(false);assert(!strcmp(hint,"End turn"));
    puts("PASS: End turn position, ready and inactive looks, hint and binding");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-end-turn-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)

# Drawn only by the turn-based panel, with the same action, key and conditions.
assert 'draw_end_turn_button(combat_end_turn_rect(),ready);' in function(panel, 'static void draw_combat_points(int64_t actor,bool ready)')
assert 'draw_combat_points(actor,ready);' in function(panel, 'static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)')
assert (panel + combat + (ui / 'modern_bottom_bar.inc').read_text()).count('draw_end_turn_button(') == 1
assert 'if(action==1100){if(actor==tactical_pressed_actor)combat_input_end_turn(actor);return true;}' in combat
assert 'case 1100:return KB_END;' in (ui / 'modern_keys.inc').read_text()
assert 'target=1100;' in (ui / 'modern_tutorial_lessons.inc').read_text()
assert 'if(tactical_active())pending_action=1100;' in (ui / 'modern_gamepad_ui.inc').read_text()
print('PASS: turn-based only, unchanged action, key, gamepad shortcut and tutorial target')
