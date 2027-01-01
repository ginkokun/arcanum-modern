#!/usr/bin/env python3
"""Exercise the inventory headers and the schematic preview without game data."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
header = (ui / "modern_ui.h").read_text()
book = (ui / "schematic_ui.c").read_text()
panels = (ui / "modern_panels.inc").read_text()


def function(source, name):
    start = re.search(r"^\w[\w ]+ " + name + r"\([^;\n]*\)\n\{", source, re.M)
    assert start, name
    return source[start.start():source.index("\n}", start.end()) + 2] + "\n"


code = r'''
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
''' + header[header.index('typedef struct ModernInventory'):header.index('bool modern_inventory_state')] + \
    header[header.index('typedef struct ModernExpertise'):header.index('typedef struct ModernSchematic')] + r'''
enum { OBJ_HANDLE_NULL, OBJ_F_TYPE, OBJ_F_WRITTEN_SUBTYPE, OBJ_F_WRITTEN_TEXT_START_LINE,
       OBJ_F_ITEM_DISCIPLINE, OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY, OBJ_TYPE_WRITTEN,
       WRITTEN_TYPE_SCHEMATIC, NPC, CONTAINER, INVEN_UI_MODE_BARTER, STAT_CARRY_WEIGHT, STAT_SPEED };
enum { SCHEMATIC_F_ITEM_1=3, SCHEMATIC_F_ITEM_2=4, TECH_COUNT=8, ENCUMBRANCE_LEVEL_SIGNIFICANT=4 };
static int fields[16][16], owned, lookups, weights[16], levels[16];
static bool obj_handle_is_valid(int64_t o) {return o>0 && o<16;}
static int obj_field_int32_get(int64_t o,int field) {assert(obj_handle_is_valid(o));return fields[o][field];}
static bool obj_type_is_critter(int type) {return type==NPC;}
static int64_t sub_4685A0(int id) {return id>=10 && id<=13?id:0;}
static int64_t sub_462540(int64_t actor,int64_t proto,unsigned flags) {
    assert(actor==2 && flags==7 && proto); return proto==owned?1:0;
}
static int tech_degree_level_get(int64_t actor,int discipline) {
    assert(actor==2 && discipline>=0 && discipline<TECH_COUNT); return levels[discipline];
}
typedef struct {int num;const char* str;} MesFileEntry;
static int schematic_ui_rules_mes_file;
static const char* rules[]={"10 11 12","13"};
static bool mes_search(int file,MesFileEntry* entry) {
    assert(file==0); lookups++;
    if(entry->num!=4013 && entry->num!=4014)return false;
    entry->str=rules[entry->num-4013];return entry->str!=NULL;
}
''' + ''.join(function(book, name) for name in (
    'schematic_ui_parse_items', 'schematic_component', 'schematic_requirements',
    'modern_written_requirements')) + r'''
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int r,g,b,a;} SDL_Color;
static const SDL_Color UI_RED={1,0,0,0}, MENU_IVORY={2,0,0,0}, GOLD={3,0,0,0}, MUTED={4,0,0,0}, GAME_QUIET={5,0,0,0}, GAME_BAD={6,0,0,0};
static bool drawing_game_window;
#define SDL_clamp(v,min,max) fminf(max,fmaxf(min,v))
static SDL_FRect identity={25,30,360,32},player={440,17,540,69};
static char button_overflow_hint[1024], labels[24][256];
static int colors[24], count, fills, mouse_x, mouse_y;
static float bars[8];
static int item_total_weight(int64_t actor){assert(actor==2 || actor==3);return weights[actor];}
static int stat_level_get(int64_t actor,int stat){return stat==STAT_CARRY_WEIGHT?actor*100:8;}
static int critter_encumbrance_level_get(int64_t actor){return weights[actor]>=actor*75?4:0;}
static const char* critter_encumbrance_level_name(int level){return level?"heavy":"none";}
static const char* actor_name(int64_t actor){return actor==2?"Selected":"Partner";}
static const char* stat_name(int id){assert(id==STAT_SPEED);return "Speed";}
static const char* stat_short_name(int id){assert(id==STAT_SPEED);return "SP";}
static const char* game_text(const char* s){return s;}
static const char* modern_inventory_text(int n){return n==9?"Total weight":"Encumbrance";}
static const char* tech_discipline_name_get(int n){return n==0?"Herbology":"Electric";}
static SDL_FRect button_text_bounds(int font,const char* s){
    (void)font;return (SDL_FRect){0,0,strlen(s)*9,20};
}
static bool inside(SDL_FRect r,int x,int y){return x>=r.x&&y>=r.y&&x<r.x+r.w&&y<r.y+r.h;}
static void button_label(int font,const char* s,SDL_FRect r,bool center,SDL_Color color){
    (void)font;(void)center;assert(count<24 && r.w>0 && r.h>0);
    snprintf(labels[count],sizeof(labels[count]),"%s",s);colors[count++]=color.r;
}
static void fill(SDL_FRect r,SDL_Color c){(void)c;assert(fills<8 && r.w<=360);bars[fills++]=r.w;}
static int find(const char* s){for(int i=0;i<count;i++)if(!strcmp(labels[i],s))return colors[i];return 0;}
''' + ''.join(function(panels, name) for name in (
    'inventory_value', 'inventory_load', 'inventory_header', 'draw_requirements')) + r'''
int main(void) {
    ModernInventory inv={.pc=2,.target=3,.owner=4,.mode=INVEN_UI_MODE_BARTER};
    fields[3][OBJ_F_TYPE]=NPC; fields[4][OBJ_F_TYPE]=CONTAINER;
    weights[2]=100; weights[3]=320;
    inventory_header(&inv,false,identity,player);
    assert(find("100 / 200")==MENU_IVORY.r && find("320 / 300")==UI_RED.r);
    assert(find("Encumbrance : heavy") && find("Speed 8") && bars[1]==360 && bars[3]==(player.w-player.w*.43f-12)/2);
    count=fills=0;weights[2]=150;weights[3]=270;
    inventory_header(&inv,false,identity,player);
    assert(find("150 / 200")==UI_RED.r && find("270 / 300") && !find("320 / 300"));
    count=fills=0;inv.target=4;
    inventory_header(&inv,false,identity,player);
    assert(fills==2 && find("150 / 200"));
    count=fills=0;inv.mode=0;inv.target=0;
    inventory_header(&inv,true,identity,player);
    assert(fills==2 && find("Selected") && !find("Partner"));

    assert(!modern_written_requirements(2,0).count && !modern_written_requirements(2,1).count);
    fields[1][OBJ_F_TYPE]=OBJ_TYPE_WRITTEN;
    assert(!modern_written_requirements(2,1).count);
    fields[1][OBJ_F_WRITTEN_SUBTYPE]=WRITTEN_TYPE_SCHEMATIC;
    fields[1][OBJ_F_WRITTEN_TEXT_START_LINE]=2000;
    assert(!modern_written_requirements(2,1).count && !lookups);
    fields[1][OBJ_F_WRITTEN_TEXT_START_LINE]=4010;
    fields[10][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=-90;
    fields[11][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=-20;
    fields[12][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=-70;
    fields[13][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=-40;
    fields[13][OBJ_F_ITEM_DISCIPLINE]=2;
    levels[0]=90;levels[2]=39;
    ModernRequirements r=modern_written_requirements(2,1);
    assert(r.count==2 && r.entries[0].minimum==90 && r.entries[1].minimum==40);
    count=0;mouse_y=38;
    draw_requirements(&r,(SDL_FRect){0,0,340,36});
    assert(find("Herbology") && find("Electric") && find("90 / 90+")==MENU_IVORY.r && find("39 / 40+")==UI_RED.r);
    assert(strstr(button_overflow_hint,"39 / 40+"));
    /* With no hover the two actual current / minimum values remain visible. */
    count=0;mouse_y=-1;button_overflow_hint[0]=0;
    draw_requirements(&r,(SDL_FRect){0,0,340,36});
    assert(find("90 / 90+")==MENU_IVORY.r && find("39 / 40+")==UI_RED.r);
    assert(!*button_overflow_hint);
    /* A narrow detail card keeps the same numeric meaning but removes
       separator spaces, leaving more room for the localized discipline. */
    count=0;mouse_y=38;
    draw_requirements(&r,(SDL_FRect){0,0,145,36});
    assert(find("90/90+")==MENU_IVORY.r && find("39/40+")==UI_RED.r);
    assert(strstr(button_overflow_hint,"39 / 40+"));
    owned=12;
    r=modern_written_requirements(2,1);
    assert(r.entries[0].minimum==70);
    fields[13][OBJ_F_ITEM_DISCIPLINE]=0;
    assert(modern_written_requirements(2,1).count==1);
    assert(modern_written_requirements(2,1).entries[0].minimum==70);
    owned=11;
    assert(modern_written_requirements(2,1).entries[0].minimum==40);
    fields[11][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=5;
    fields[13][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=0;
    assert(!modern_written_requirements(2,1).count);
    fields[13][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=-55;
    fields[13][OBJ_F_ITEM_DISCIPLINE]=TECH_COUNT;
    assert(!modern_written_requirements(2,1).count);
    fields[13][OBJ_F_ITEM_DISCIPLINE]=0;
    rules[0]="99999999999999999999999";
    assert(!modern_written_requirements(2,1).count);
    rules[0]="10";rules[1]=NULL;
    assert(!modern_written_requirements(2,1).count);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'requirements'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-Werror', '-x', 'c', '-', '-lm', '-o', str(exe)], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
