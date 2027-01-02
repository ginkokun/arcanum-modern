#!/usr/bin/env python3
"""The bottom bar in combat: whose purse and ammunition, where they are drawn,
the hint of the initiative bar, and the name of a hovered object."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / "source/src/ui"
bottom = (ui / "modern_bottom_bar.inc").read_text(encoding="utf-8")
combat = (ui / "modern_combat.inc").read_text(encoding="utf-8")
main = (ui / "modern_ui.c").read_text(encoding="utf-8")
header = (ui / "modern_ui.h").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}", start) + 2] + "\n"


def between(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


types = re.search(r"typedef struct ModernDetails \{.*?\} ModernDetails;", header, re.S)[0]
bar = function(bottom, "static void draw_bottom_bar(int64_t pc,bool available,bool combat"
    + (",int64_t vitals)" if ",int64_t vitals)\n{" in bottom else ")"))
owners = between(bar, "    /* During turns the purse", "    int64_t weapon=")
purse = "    {\n" + between(bar, "        draw_art(474,", "    draw_aptitude_faces(")
assert "draw_bottom_bar_pieces(purse,owner,available,combat,ammo_type);" in bar and "item_wield_get(owner,ITEM_INV_LOC_WEAPON)" in bar
pieces = function(bottom, "static void draw_bottom_bar_pieces(int64_t purse,int64_t owner,bool available,bool combat,int ammo_type)")
assert "item_gold_get(purse)" in pieces and "item_ammo_quantity_get(owner,ammo_type)" in pieces
ammunition = between(bar, "    /* Ammunition stays visible", "    draw_experience_gauge(")
owner = function(bottom, "static int64_t bottom_bar_ammo_owner(int64_t actor)")
ammo = function(bottom, "static void bottom_bar_ammo(int64_t owner,bool combat)")
panel = (ui / "modern_combat_panel.inc").read_text(encoding="utf-8")
hover = function(panel, "static void hover_description(const ModernDetails* detail,const char* separator,char* description,size_t capacity)")
hover = function(bottom, """static void draw_hover_text(const ModernDetails* detail, int font, float step,
    const char* text, SDL_FRect rect, int offset, bool has_title)""") + hover
hover += function(panel, "static void draw_panel_text(const ModernDetails* detail,SDL_FRect text,float line_height)")
paragraph = function(main, "static const char* text_line_end(int font,const char* start,float room)") + function(main, "static int text_paragraph(int font,float line_height,const char* text,SDL_FRect rect,int offset,SDL_Color color,bool align_center)")
order_rect = function(combat, "static bool tactical_order_wide(void)") + function(combat, "static SDL_FRect tactical_order_rect(int column)")
order_hint = function(combat, "static void draw_tactical_order_hint(void)")

# Whatever is drawn after the bars must not cover the name of a fighter.
gameplay = function(main, "static void draw_gameplay_hud(void)")
assert gameplay.index("draw_maintained_spells();") < gameplay.index("draw_tactical_order_hint();")
assert "hud_control_hint(game_text(name)" not in function(combat, "static void draw_tactical_hud(void)")

code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define SDL_strlcpy(d,s,n) snprintf(d,n,"%s",s)
#define OBJ_HANDLE_NULL 0
#define GAME_TEXT_PRESENTATION_CAPACITY 8192
#define ITEM_INV_LOC_WEAPON 1004
#define TIG_ART_AMMO_TYPE_COUNT 4
typedef uint64_t Uint64;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
static SDL_Color GOLD;
""" + types + r"""
""" + (ui / "modern_glyphs.h").read_text(encoding="utf-8") + (ui / "modern_japanese_text.h").read_text(encoding="utf-8") + r"""
static struct {struct {float xadvance;} glyphs[GLYPH_COUNT];float density;} fonts[2];
enum {HERO=1,ALLY,WOLF,BANDIT,LAST};
static Uint64 now;
static float canvas_w=1600,mouse_x,mouse_y;
static int tactical_page;
static const int purse_of[LAST]={0,405,30,0,999},ammo_of[LAST]={0,12,7,3,88};
static bool armed[LAST];
static bool parked;
static int64_t aimed;
static int gold_shown,ammo_shown,ammo_art,hints;
static char hint[64],drawn[4096];
static SDL_FRect gold_rect,ammo_rect,art_rect;
static Uint64 SDL_GetTicks(void){return now;}
static const char* game_text(const char* s){return s;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static float text_measure(int f,const char* s){(void)f;return 10*(float)strlen(s);}
static void text_draw(int f,const char* s,float x,float y,SDL_Color c){(void)f;(void)x;(void)y;(void)c;strcat(drawn,s);strcat(drawn,"\n");}
static bool modern_gamepad_pointer_parked(void){return parked;}
static int64_t player_get_local_pc_obj(void){return HERO;}
static bool player_is_local_pc_obj(int64_t o){return o==HERO;}
static int64_t critter_pc_leader_get(int64_t o){assert(o>0 && o<LAST);return o==ALLY?HERO:0;}
static int item_gold_get(int64_t o){assert(o);return purse_of[o];}
static int64_t item_wield_get(int64_t o,int slot){assert(o && slot==ITEM_INV_LOC_WEAPON);return armed[o]?o:0;}
static int item_weapon_ammo_type(int64_t o){return o==HERO?1:o==ALLY?0:2;}
static int item_ammo_quantity_get(int64_t o,int t){assert(t==item_weapon_ammo_type(o));return ammo_of[o];}
/* Unscaled: the coordinates are those of the drawing itself. */
static SDL_FRect bottom_bar_rect(float x,float y,float w,float h){return (SDL_FRect){x,y,w,h};}
static void draw_art(int n,SDL_FRect r,bool fit){assert(fit);if(n!=474){ammo_art=n;art_rect=r;}}
static void bottom_bar_number(const char* s,SDL_FRect r)
{
    int value;assert(sscanf(s,"%d",&value)==1);
    if(gold_shown<0){gold_shown=value;gold_rect=r;}else {ammo_shown=value;ammo_rect=r;}
}
static int64_t tactical_order_actor(int i){return i>=0 && i<12?i+1:0;}
static void object_examine_display(int64_t o,int64_t pc,char* s,size_t n){assert(pc==HERO);snprintf(s,n,"Fighter %d",(int)o);}
static int64_t modern_portrait_target(void){return aimed;}
static void hud_control_hint(const char* s,SDL_FRect r,float x,float w){assert(x>r.x && x<r.x+r.w && w>100);snprintf(hint,sizeof(hint),"%s",s);hints++;}
static void* world_sheet; /* the painted look names its fighters in tests/world_panels */
static int tactical_count=12;
static void draw_tactical_name(void){assert(world_sheet);}
""" + paragraph + hover + owner + ammo + order_rect + order_hint + r"""
static void bar(int64_t pc,bool combat)
{
    gold_shown=ammo_shown=ammo_art=-1;
    int64_t vitals=HERO;(void)vitals;(void)pc; /* The flasks can stay on someone else. */
""" + owners + purse + ammunition + r"""
}
static bool apart(SDL_FRect a,SDL_FRect b){return a.x+a.w<=b.x || b.x+b.w<=a.x || a.y+a.h<=b.y || b.y+b.h<=a.y;}
static bool in_recess(float x,float y){return hypotf(x-1841,y-326)<=51;}
static void details(ModernDetails* d,const char* title,const char* a,const char* b,const char* c)
{
    memset(d,0,sizeof(*d));snprintf(d->title,sizeof(d->title),"%s",title);
    const char* lines[]={title,a,b,c};
    for(int i=0;i<4;i++)if(lines[i])snprintf(d->lines[d->count++],sizeof(d->lines[0]),"%s",lines[i]);
}
static bool seen(ModernDetails* d,int rows,const char* text)
{
    bool found=false;
    for(int i=0;i<12;i++) {
        drawn[0]=0;now+=1750;draw_panel_text(d,(SDL_FRect){0,0,300,rows*27.0f+3},27);
        assert(!strncmp(drawn,"Wood Chest\n",11)); /* the name never goes away */
        int count=0;for(const char* p=drawn;*p;p++)count+=*p=='\n';
        assert(count<=rows);
        if(strstr(drawn,text))found=true;
    }
    return found;
}
int main(void)
{
    for(int i=0;i<LAST;i++)armed[i]=true;
    /* The hero's money, whoever is acting. The ammunition of the party only. */
    /* Outside fights the bar shows whoever is led, as it always did. */
    for(int64_t o=HERO;o<=ALLY;o++){bar(o,false);assert(gold_shown==purse_of[o] && ammo_shown==ammo_of[o]);}
    for(int turns=0;turns<2;turns++)for(int64_t o=HERO;o<LAST;o++) {
        if(!turns)continue;
        bar(o,turns);assert(gold_shown==405);
        assert(ammo_shown==(o==ALLY?7:12) && ammo_art==(o==ALLY?250:251));
    }
    armed[HERO]=false;bar(BANDIT,true);assert(ammo_shown==-1 && ammo_art==-1);armed[HERO]=true;
    /* In combat nothing touches the purse, the character buttons or the recent actions. */
    const SDL_FRect taken[]={{165,190,255,65},{174,294,90,96},{280,294,90,96},{1682,26,90,96},{1682,294,90,96},{1657,138,134,136},{1928,12,142,412}};
    bar(HERO,true);
    for(int i=0;i<7;i++)assert(apart(art_rect,taken[i]) && apart(ammo_rect,taken[i]));
    assert(apart(art_rect,ammo_rect) && art_rect.y<ammo_rect.y && art_rect.h>=40 && ammo_rect.h>=30);
    assert(in_recess(art_rect.x+4,art_rect.y+4) && in_recess(art_rect.x+art_rect.w-4,art_rect.y+4));
    assert(in_recess(ammo_rect.x+4,ammo_rect.y+ammo_rect.h-4) && in_recess(ammo_rect.x+ammo_rect.w-4,ammo_rect.y+ammo_rect.h-4));
    bar(HERO,false);assert(apart(art_rect,taken[0]) && apart(ammo_rect,taken[0]));

    /* The name under the pointer, on the page being shown, and nothing between portraits. */
    SDL_FRect second=tactical_order_rect(1);mouse_x=second.x+5;mouse_y=second.y+5;
    draw_tactical_order_hint();assert(hints==1 && !strcmp(hint,"Fighter 2"));
    parked=true;draw_tactical_order_hint();assert(hints==1);parked=false; /* A hidden pointer names nobody. */
    aimed=2;draw_tactical_order_hint();assert(hints==1);aimed=0; /* An opponent is described by the panel. */
    tactical_page=1;draw_tactical_order_hint();assert(hints==2 && !strcmp(hint,"Fighter 12"));
    mouse_x=tactical_order_rect(2).x+5;draw_tactical_order_hint();assert(hints==2);
    mouse_x=second.x+second.w+1;tactical_page=0;draw_tactical_order_hint();assert(hints==2);

    for(int i=0;i<GLYPH_COUNT;i++)fonts[0].glyphs[i].xadvance=10;
    fonts[0].density=1;
    ModernDetails d;
    /* Two rows in combat: name, then state and value together. */
    details(&d,"Wood Chest","Unlocked","89/100",NULL);
    assert(seen(&d,2,"Unlocked   |   89/100"));
    assert(seen(&d,3,"Unlocked\n89/100"));
    details(&d,"Wood Chest","89/100",NULL,NULL);assert(seen(&d,2,"89/100"));
    details(&d,"Wood Chest",NULL,NULL,NULL);assert(seen(&d,2,"Wood Chest"));
    /* Longer texts still cycle, under the name. */
    details(&d,"Wood Chest","A long description from a script that fills several rows","Locked","89/100");
    assert(seen(&d,2,"89/100") && seen(&d,2,"A long") && seen(&d,3,"89/100"));
    puts("PASS: hero's purse, party ammunition, free recess, initiative hints and named objects");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-combat-bar-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu17", "-Wall", "-Wextra", "-Werror",
        "-Wno-misleading-indentation", "-Wno-format-truncation", str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
