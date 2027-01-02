#!/usr/bin/env python3
"""The two combat toggles show the current settings, inside the panel in both modes."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / 'source/src/ui'
combat = (ui / 'modern_combat.inc').read_text()
panel = (ui / 'modern_combat_panel.inc').read_text()
bar = (ui / 'modern_bottom_bar.inc').read_text()
controls = (ui / 'modern_combat_controls.inc').read_text()


def function(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}\n', start) + 3]


def without(source, *signatures):
    for signature in signatures:
        source = source.replace(function(source, signature), '')
    return source


code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t Uint8;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {Uint8 r,g,b,a;} SDL_Color;
typedef struct {int icon;SDL_Color tint;} SDL_Texture;
enum {INTGAME_MODE_MAIN,INTGAME_MODE_DIALOG};
enum {KB_MODE,KB_COUNT};
static const SDL_Color GOLD={204,170,95,255};
static float canvas_w,canvas_h=900,mouse_x,mouse_y;
static void* renderer;
static struct {bool active;} gamepad;
static bool net,companion_ai,companion_pending,turns=true;static int mode;
static bool tactical_active(void){return turns;}
static int key_binding[KB_COUNT]={44};
static const char* key="Space";
static bool tig_net_is_active(void){return net;}
static int intgame_mode_get(void){return mode;}
static bool combat_companion_ai_get(void){return companion_ai;}
static bool combat_companion_ai_pending(void){return companion_pending;}
static const char* tr(const char* fr,const char* en){(void)fr;return en;}
static const char* key_name(int i){assert(i==KB_MODE);return key;}
static const char* combat_mode_text(int i){return i?"Turn-Based":"Real Time";}
static SDL_FRect bottom_bar_rect(float x,float y,float w,float h);
static bool inside(SDL_FRect r,float x,float y){return x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h;}
typedef struct {SDL_FRect r;int action;bool available;} Control;
static Control drawn[4];static int count,ellipses,icons;static SDL_Color tints[4];static char hint[512];
static void top_bar_native_button(SDL_FRect r,int action,int number,bool round,bool available)
{assert(number==357 && round);drawn[count++]=(Control){r,action,available};}
static void ellipse(float x,float y,float w,float h,SDL_Color c){(void)x;(void)y;(void)w;(void)h;(void)c;ellipses++;}
static void SDL_SetTextureColorMod(SDL_Texture* t,Uint8 r,Uint8 g,Uint8 b){t->tint=(SDL_Color){r,g,b,255};}
static void SDL_RenderTexture(void* r,SDL_Texture* t,const void* s,const SDL_FRect* d)
{(void)r;(void)s;assert(d->w<drawn[count-1].r.w && t->icon==icons);tints[icons++]=t->tint;}
static void hud_control_hint(const char* s,SDL_FRect anchor,float x,float w)
{(void)x;(void)w;assert(anchor.y==bottom_bar_rect(0,0,0,0).y && !*hint);snprintf(hint,sizeof(hint),"%s",s);}
''' + '\n'.join(line for line in bar.splitlines() if line.startswith('#define BOTTOM_BAR_')) + '\n' \
    + function(bar, 'static SDL_FRect bottom_bar_rect(float x,float y,float w,float h)') \
    + function(bar, 'static SDL_FRect bottom_bar_message_rect(void)') \
    + without(controls, 'static void combat_icons_load(void)', 'static void combat_icons_free(void)',
              'static void combat_end_turn_hint(SDL_FRect r)', 'static void draw_end_turn_button(SDL_FRect r,bool ready)') + r'''
static void draw(void)
{
    count=ellipses=icons=0;hint[0]=0;draw_combat_toggles(bottom_bar_message_rect());
    assert(count==2 && icons==2 && drawn[0].action==1109 && drawn[1].action==1112);
}
static void point(int i){mouse_x=drawn[i].r.x+19;mouse_y=drawn[i].r.y+19;}
static void over(int i){mouse_x=-1;draw();point(i);draw();}
static int brightness(SDL_Color c){return c.r+c.g+c.b;}
int main(void)
{
    SDL_Texture textures[2]={{0,{0}},{1,{0}}};
    for(int i=0;i<2;i++)combat_icons[i]=&textures[i];
    const int screens[][2]={{800,600},{1280,1024},{1280,720},{1920,1080},{3440,1440}};
    for(int s=0;s<5;s++) {
        canvas_w=screens[s][0]*900.f/screens[s][1];mouse_x=mouse_y=-1;
        SDL_FRect content=bottom_bar_message_rect();
        /* A column at the right, beside whoever is described. */
        draw();SDL_FRect first=drawn[0].r,second=drawn[1].r;
        assert(first.x==second.x && first.x+first.w<=content.x+content.w+.01f && first.y>=content.y);
        assert(first.y+first.h<second.y && second.y+second.h<=content.y+content.h && first.w==first.h);
    }
    /* Lit means on: manual companions and turn-based combat, each on its own. */
    companion_ai=false;draw();SDL_Color on=tints[1];int lit=ellipses;
    assert(!memcmp(&tints[0],&on,sizeof(on)) && drawn[0].available && drawn[1].available && !*hint);
    companion_ai=true;draw();SDL_Color off=tints[0];
    assert(brightness(off)<brightness(on) && on.r>2*on.g && !memcmp(&tints[1],&on,sizeof(on)) && ellipses<lit);
    /* Hover names the setting, its state and the key in use. It keeps the glyph's colour. */
    companion_ai=false;over(0);assert(!strcmp(hint,"Manual companions : On") && !memcmp(&tints[0],&on,sizeof(on)));
    companion_ai=true;draw();assert(!strcmp(hint,"Manual companions : Off") && !memcmp(&tints[0],&off,sizeof(off)));
    over(1);assert(!strcmp(hint,"Turn-Based : On  [Space]"));
    key="Shift + R";over(1);assert(!strcmp(hint,"Turn-Based : On  [Shift + R]"));
    gamepad.active=true;over(1);assert(!strcmp(hint,"Turn-Based : On"));gamepad.active=false;
    key_binding[KB_MODE]=0;draw();assert(!strcmp(hint,"Turn-Based : On"));
    /* A choice that waits for the current action is marked and explained. */
    mouse_x=-1;draw();int plain=ellipses;companion_pending=true;draw();assert(ellipses==plain+2);
    over(0);assert(!strcmp(hint,"Manual companions : Off  ·  Companions: change after the current action"));
    net=true;draw();assert(!drawn[0].available && !drawn[1].available);net=false;
    mode=INTGAME_MODE_DIALOG;draw();assert(!drawn[1].available);
    assert(combat_control_has_hint(1112) && !combat_control_has_hint(5));
    /* In real time the button for turns has no hint of its own, and the general one names its key. */
    turns=false;assert(!combat_control_has_hint(1112));turns=true;
    /* Both glyphs are drawn, stay inside their cell and differ. */
    int ink[2]={0},differ=0;
    for(int y=0;y<40;y++)for(int x=0;x<40;x++) {
        float u=(x+.5f)/20-1,v=(y+.5f)/20-1;bool a=combat_icon_ink(0,u,v),b=combat_icon_ink(1,u,v);
        ink[0]+=a;ink[1]+=b;differ+=a!=b;
        if(!x || !y || x==39 || y==39)assert(!a && !b);
    }
    assert(ink[0]>300 && ink[1]>300 && differ>300);
    puts("PASS: toggle states, positions, hints, bindings, pending and inactive looks");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-toggles-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)

# Each action still does what it did.
content = function(panel, 'static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)')
assert 'draw_combat_toggles(content);' in content and 'combat_toggle_hints(keys.allies, keys.mode, ai, pending);' in (ui / 'modern_combat_scale.inc').read_text()
# Real time keeps its original button.
assert 'if(!combat && combat_realtime_active()){\n        draw_combat_mode_button(content,false);' in bar
assert 'combat_companion_ai_set(!combat_companion_ai_get());return true;' in combat
main = (ui / 'modern_ui.c').read_text()
assert 'combat_turn_based_toggle();' in function(main, 'static void activate(int action)')
assert main.count('combat_icons_load();') == main.count('combat_icons_free();') == 1
# One hint at a time: the general key hint leaves these controls alone.
assert 'if(!combat_control_has_hint(action))action_binding_hint(' in main
# The tutorial points at the companion toggle.
assert 'target=1109;' in (ui / 'modern_tutorial_lessons.inc').read_text()
print('PASS: actions, tutorial target and texture lifetime')
