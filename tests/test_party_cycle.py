#!/usr/bin/env python3
"""Exercise keyboard and L3 party cycling with a synthetic hero and companions."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / 'source/src/ui'
party = (root / 'modern_party.inc').read_text(encoding='utf-8')
pad = (root / 'modern_gamepad_ui.inc').read_text(encoding='utf-8')

def function(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}', start) + 2] + '\n'

# The world-only L3 block, and the loot-panel one that must win before it.
start = pad.index('        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_STICK)) {')
world = pad[start:pad.index('        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP))', start)]
assert pad.rindex('if(!modal && pad_world_ready()) {', 0, start) > pad.index('modern_pad_log("loot-all"')
# Deferred HUD actions must reach party_action.
ui = (root / 'modern_ui.c').read_text(encoding='utf-8')
assert 'if(party_action(action))return;' in function(ui, 'static void activate(int action)')
start = party.index('    if(action==1113 || action==1114){')
dispatch = party[start:party.index('\n    }\n', start) + 7]

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum {OBJ_HANDLE_NULL,HERO,VIRGIL,SOGG,MAGNUS,DOG};
enum {INTGAME_MODE_MAIN,INTGAME_MODE_SPELL,INTGAME_MODE_SKILL,INTGAME_MODE_ITEM,INTGAME_MODE_DIALOG};
enum {OBJ_F_LOCATION};
enum {SDL_GAMEPAD_BUTTON_LEFT_STICK=7};
#define PAD_BUTTON(b) (1u<<(b))
static int64_t party_members[128]={VIRGIL,SOGG,MAGNUS,DOG};
static int party_count=4,party_page,rows=2,mode,stops,pulses,logs,centered,pending_action=-1,gamepad;
static int64_t selected;
static bool blocked[8],inactive[8],busy[8],turns,tactical,realtime,panel;
static bool tactical_active(void){return tactical;}
static bool combat_turn_based_is_active(void){return turns;}
static bool combat_realtime_active(void){return realtime;}
static int intgame_mode_get(void){return mode;}
static int party_companion_rows(void){return rows;}
static bool party_active(void){return !panel;}
static int64_t modern_party_selected(void){return selected;}
/* Inactive: dead or unconscious. Blocked: also fleeing, surrendered or mind-controlled. */
static bool critter_is_active(int64_t obj){return !inactive[obj];}
static bool modern_party_can_control(int64_t obj){return critter_is_active(obj) && !blocked[obj];}
static bool modern_party_select(int64_t obj)
{
    assert(!turns && !realtime);
    if(obj && (busy[obj] || !modern_party_can_control(obj)))return false;
    selected=obj;return true;
}
static int64_t combat_input_actor(void){return selected?selected:HERO;}
static void combat_log_control(int64_t from,int64_t to,const char* why){(void)from;(void)to;(void)why;}
static int64_t obj_field_int64_get(int64_t obj,int field){(void)field;return obj;}
static void location_origin_set(int64_t loc){centered=(int)loc;}
static void follow_walk_stop(void){stops++;}
static void modern_pad_menu_pulse(int* pad){(void)pad;pulses++;}
static void modern_pad_log(const char* event,int a,int b){assert(!strcmp(event,"party-cycle"));(void)a;(void)b;logs++;}
'''
code += function(party, 'static void party_control_portrait(int64_t obj)')
code += function(party, 'static void party_cycle(int direction)')
code += 'static bool party_action(int action)\n{\n' + dispatch + '    return false;\n}\n'
code += 'static void press_l3(void)\n{\n    unsigned pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_STICK);\n' + world + '}\n'
code += r'''
static void previous(void){assert(party_action(1113));}
static void next(void){assert(party_action(1114));}
static void l3(void){press_l3();}
static void expect(void (*step)(void),const int64_t* order,int count)
{
    for(int i=0;i<count;i++){
        int walks=stops;step();
        assert(combat_input_actor()==order[i] && centered==order[i] && stops==walks+1);
        /* Handles follow portrait order from Virgil. */
        if(order[i]!=HERO)assert(party_page==(order[i]-VIRGIL)/rows);
    }
}
#define EXPECT(step,...) do{const int64_t order[]={__VA_ARGS__};expect(step,order,sizeof(order)/sizeof(*order));}while(0)
static void ignored(void)
{
    int64_t before=selected;int walks=stops,buzz=pulses,page=party_page;
    void (*steps[])(void)={previous,next,l3};
    for(int i=0;i<3;i++){steps[i]();assert(selected==before && stops==walks && pulses==buzz && party_page==page);}
}
int main(void)
{
    /* Full circle both ways. The portrait page follows the selection. */
    EXPECT(next,VIRGIL,SOGG,MAGNUS);assert(party_page==1);
    EXPECT(next,DOG,HERO,VIRGIL);assert(party_page==0);
    EXPECT(previous,HERO,DOG,MAGNUS,SOGG,VIRGIL,HERO);
    assert(!pulses);
    EXPECT(l3,VIRGIL,SOGG,MAGNUS,DOG,HERO);
    assert(pulses==5 && logs==5);

    /* Fleeing, unconscious or mind-controlled companions are passed over. */
    blocked[VIRGIL]=blocked[MAGNUS]=true;
    EXPECT(next,SOGG,DOG,HERO);
    EXPECT(previous,DOG,SOGG,HERO);
    /* L3 keeps its original rule: it stops at an active companion who refuses control. */
    l3();assert(!selected && pulses==6 && logs==6);
    selected=SOGG;l3();assert(selected==SOGG && pulses==7);selected=0;
    memset(blocked,true,sizeof(blocked));previous();next();assert(!selected);
    memset(blocked,false,sizeof(blocked));
    /* Everyone passes over dead or unconscious companions. */
    inactive[VIRGIL]=inactive[MAGNUS]=true;
    EXPECT(next,SOGG,DOG,HERO);
    EXPECT(previous,DOG,SOGG,HERO);
    EXPECT(l3,SOGG,DOG,HERO);
    memset(inactive,true,sizeof(inactive));ignored();
    memset(inactive,false,sizeof(inactive));

    /* A companion who cannot be interrupted keeps the current selection. */
    busy[VIRGIL]=true;next();assert(!selected);busy[VIRGIL]=false;

    /* Hero and Virgil alone alternate. A hero without companions has nothing to select. */
    party_count=1;EXPECT(next,VIRGIL,HERO,VIRGIL);EXPECT(previous,HERO,VIRGIL,HERO);
    party_count=0;ignored();party_count=4;

    /* Combat, aiming and conversations never change the selection. */
    selected=SOGG;
    turns=true;previous();assert(selected==SOGG);next();assert(selected==SOGG);turns=false;
    realtime=true;ignored();realtime=false;
    for(mode=INTGAME_MODE_SPELL;mode<=INTGAME_MODE_DIALOG;mode++)ignored();
    mode=INTGAME_MODE_MAIN;
    /* A panel opened before the deferred dispatch. */
    panel=true;previous();assert(selected==SOGG);next();assert(selected==SOGG);panel=false;
    /* L3 still ends a tactical turn. The keyboard does not. */
    turns=tactical=true;next();assert(selected==SOGG);previous();assert(selected==SOGG && pending_action==-1);
    l3();assert(pending_action==1100 && selected==SOGG);
    assert(!party_action(1112) && !party_action(1115));
    puts("PASS: both directions, wrapping, unavailable companions, combat, panels and contextual L3");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-party-cycle-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
