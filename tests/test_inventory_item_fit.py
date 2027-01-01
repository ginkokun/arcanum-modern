#!/usr/bin/env python3
"""Marks, reasons and refusals for items that do not suit a character."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / "source/src"
item = (source / "game/item.c").read_text(encoding="utf-8")
inven = (source / "ui/inven_ui.c").read_text(encoding="utf-8")
panels = (source / "ui/modern_panels.inc").read_text(encoding="utf-8")
fit = (source / "ui/modern_item_fit.inc").read_text(encoding="utf-8")
give = re.search(r"enum \{ ITEM_GIVE_REFUSED[^}]*\};", (source / "ui/modern_ui.h").read_text(encoding="utf-8"))
cannot = re.search(r"typedef enum ItemCannot \{.*?\} ItemCannot;", (source / "game/item.h").read_text(encoding="utf-8"), re.S)


def function(text, name):
    match = re.search(r"^\w[\w ]*[ *]" + name + r"\([^;{]*\)\n\{", text, re.M)
    assert match, name
    return text[match.start():text.index("\n}", match.end()) + 2] + "\n"


# Each refused drop goes through the message that also covers companions.
assert inven.count("inven_ui_refused(") >= 7 and "item_error_msg(" not in inven.replace("/* item_error_msg", "")

code = r'''
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
''' + cannot.group(0) + give.group(0) + r'''
#define OBJ_HANDLE_NULL 0
#define TIG_OK 0
enum { OSF_POLYMORPHED=1, OSF_BODY_OF_WATER=2, OSF_BODY_OF_FIRE=4, OSF_BODY_OF_EARTH=8, OSF_BODY_OF_AIR=16 };
enum { OWF_TWO_HANDED=4, OWF_HAND_COUNT_FIXED=8, OCF_CRIPPLED_ARMS_ONE=1, OCF_CRIPPLED_ARMS_BOTH=2 };
enum { OARF_SIZE_SMALL=1, OARF_SIZE_MEDIUM=2, OARF_SIZE_LARGE=4, OARF_MALE_ONLY=8, OARF_FEMALE_ONLY=16 };
enum { OBJ_F_TYPE, OBJ_F_SPELL_FLAGS, OBJ_F_CRITTER_FLAGS, OBJ_F_CURRENT_AID, OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY,
    OBJ_F_WEAPON_FLAGS, OBJ_F_WEAPON_MIN_STRENGTH, OBJ_F_WEAPON_MAGIC_MIN_STRENGTH_ADJ, OBJ_F_ARMOR_FLAGS,
    OBJ_F_ITEM_USE_AID_FRAGMENT, OBJ_F_ITEM_SPELL_1, OBJ_F_ITEM_INV_AID, SLOT, OWNER, BACKGROUND, IDENTIFIED, FIREARMS, FIELDS };
enum { OBJ_TYPE_WEAPON=1, OBJ_TYPE_ARMOR, OBJ_TYPE_SCROLL, OBJ_TYPE_GENERIC, OBJ_TYPE_CONTAINER, OBJ_TYPE_PC, OBJ_TYPE_NPC };
enum { STAT_STRENGTH, STAT_INTELLIGENCE, STAT_RACE, STAT_GENDER, STATS };
enum { GENDER_FEMALE, GENDER_MALE, BACKGROUND_MAGICK_ALLERGY=7, TECH_SKILL_FIREARMS=2 };
enum { ITEM_INV_LOC_WEAPON=1004, ITEM_INV_LOC_SHIELD=1005, ITEM_INV_LOC_ARMOR=1006 };
#define IS_WEAR_INV_LOC(x) ((x)>=1000 && (x)<=1008)
enum { TIG_ART_TYPE_CRITTER=1, TIG_ART_TYPE_UNIQUE_NPC=2, TIG_ART_WEAPON_TYPE_UNARMED=1, TIG_ART_WEAPON_TYPE_SWORD=3 };
typedef unsigned int tig_art_id_t;
enum { HERO=1, VIRGIL, CHEST, UNIQUE, BOW, DAGGER, SPEAR, MAIL, DRESS, PLATE, SCROLL, SHIELD, GUN, CLUB, OBJECTS };
static int f[OBJECTS][FIELDS], stats[OBJECTS][STATS], art_checks;
static const char* names[]={"","Merwin","Virgil"};
static int obj_field_int32_get(int64_t o,int field){assert(o>0 && o<OBJECTS);return f[o][field];}
static bool obj_handle_is_valid(int64_t o){return o>0 && o<OBJECTS;}
static bool obj_type_is_critter(int type){return type>=OBJ_TYPE_PC;}
static int stat_level_get(int64_t o,int stat){assert(o>0 && o<OBJECTS);return stats[o][stat];}
static int background_get(int64_t o){return f[o][BACKGROUND];}
static int spell_min_intelligence(int spell){return spell;}
static bool item_is_identified(int64_t o){return f[o][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]<=0 || f[o][IDENTIFIED];}
static int item_inventory_location_get(int64_t o){return f[o][SLOT];}
static bool item_parent(int64_t o,int64_t* owner){*owner=f[o][OWNER];return *owner!=0;}
static int64_t follower, dog;
#define BP_BRUTE_FANG 28344
#define sub_49B290(o) ((o)==dog ? BP_BRUTE_FANG : 0)
static int64_t critter_pc_leader_get(int64_t c){return c==follower?1:0;}
static bool player_is_local_pc_obj(int64_t o){return o==1;}
static int item_adjust_magic(int64_t o,int64_t owner,int value){(void)o;(void)owner;return value;}
static int item_location_get(int64_t o){switch(f[o][OBJ_F_TYPE]){case OBJ_TYPE_WEAPON:return ITEM_INV_LOC_WEAPON;
    case OBJ_TYPE_ARMOR:return o==SHIELD?ITEM_INV_LOC_SHIELD:ITEM_INV_LOC_ARMOR;}return -1;}
static int64_t item_wield_get(int64_t critter,int slot)
{for(int o=BOW;o<OBJECTS;o++)if(f[o][OWNER]==critter && f[o][SLOT]==slot)return o;return 0;}
/* Art ids: type*100 + shield*50 + weapon. 40 marks a broken item. */
static int tig_art_type(tig_art_id_t a){return a/100;}
static int tig_art_item_id_destroyed_get(tig_art_id_t a){return a==40;}
static int tig_art_item_id_subtype_get(tig_art_id_t a){return a;}
static tig_art_id_t tig_art_critter_id_weapon_set(tig_art_id_t a,int w){return a-a%50+w;}
static int tig_art_critter_id_weapon_get(tig_art_id_t a){return a%50;}
static tig_art_id_t tig_art_critter_id_shield_set(tig_art_id_t a,int s){return a/100*100+a%50+(s?50:0);}
static tig_art_id_t sub_4650D0(int64_t c)
{return tig_art_critter_id_shield_set(f[c][OBJ_F_CURRENT_AID],item_wield_get(c,ITEM_INV_LOC_SHIELD)!=0);}
static bool sub_465AE0(int64_t armor,int64_t c,tig_art_id_t* a){(void)armor;(void)c;(void)a;return true;}
static int tig_art_exists(tig_art_id_t a){art_checks++;return tig_art_critter_id_weapon_get(a)==9 && a%100>=50;} /* a bow leaves no arm for a shield */
''' + "".join([item[item.index("static unsigned int item_race_to_armor_size_tbl"):item.index("};", item.index("static unsigned int item_race_to_armor_size_tbl")) + 3]
      .replace("[RACE_COUNT]", "[11]")] + [function(item, name) for name in (
    "item_armor_size", "item_weapon_min_strength", "item_critter_transformed", "item_repels_critter", "item_weapon_art_usable",
    "item_armor_fit", "item_armor_art_usable", "item_is_party_dog", "sub_464D20", "item_unsuited", "item_weapon_known_min_strength")]) + r'''
typedef uint64_t Uint64;typedef uint8_t Uint8;
typedef struct {float x,y,w,h;} SDL_FRect;typedef struct {float x,y;} SDL_FPoint;
typedef struct {Uint8 r,g,b,a;} SDL_Color;typedef struct {float r,g,b,a;} SDL_FColor;
typedef struct {SDL_FPoint position;SDL_FColor color;SDL_FPoint tex_coord;} SDL_Vertex;
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
static size_t SDL_strlcpy(char* d,const char* s,size_t n){snprintf(d,n,"%s",s);return strlen(s);}
static size_t SDL_strlcat(char* d,const char* s,size_t n){size_t u=strlen(d);snprintf(d+u,n-u,"%s",s);return u+strlen(s);}
static const SDL_Color GOLD={210,178,105,255},SHEET_GOLD={0},SHEET_IVORY={1,1,1,255},MUTED={0};
static void *renderer,*sheet_panels;
static bool enabled=true;
static float canvas_w=1280,canvas_h=720,mouse_x=240,mouse_y=370,line=20;
static Uint64 ticks=1000,message_time;
static char message_text[1024];
static int64_t held;
static int triangles,quads,discs,panels_drawn;
static SDL_FRect panel;
static Uint64 SDL_GetTicks(void){return ticks;}
static int64_t inven_ui_drag_item_obj_get(void){return held;}
static const char* tr(const char* fr,const char* en){(void)fr;return en;}
static const char* game_text(const char* s){return s;}
static const char* actor_name(int64_t o){return o<=VIRGIL?names[o]:"Other";}
static const char* stat_name(int s){return s==STAT_STRENGTH?"Strength":"Intelligence";}
static const char* tech_skill_name(int s){(void)s;return "Firearms";}
static int modern_firearms_minimum(int64_t o){return f[o][FIREARMS];}
static int tech_skill_level_for_weapon(int64_t c,int s,int64_t o){(void)c;(void)s;(void)o;return 5;}
static bool modern_weapon_usable(int64_t c,int64_t o){return tech_skill_level_for_weapon(c,0,o)>=f[o][FIREARMS];}
static char* item_error_str(int reason)
{
    switch(reason){case 0:return NULL;case ITEM_CANNOT_WRONG_WEARABLE_SIZE:return "Wrong size.";
    case ITEM_CANNOT_NO_FREE_HAND:return "No free hand.";case ITEM_CANNOT_BROKEN:return "Broken.";case ITEM_CANNOT_DUMB:return "Needs 5.";}
    return "Refused.";
}
static float text_line_height(void){return line;}
/* The ground under the thing on a card is brown. */
static void fill(SDL_FRect r,SDL_Color c){if(r.w==77 && r.h==92)assert(c.r==22 && c.g==15 && c.b==9 && c.a==255);}
static void outline(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void ellipse(float x,float y,float a,float b,SDL_Color c){(void)x;(void)y;(void)a;(void)b;(void)c;discs++;}
static bool SDL_RenderGeometry(void* r,void* t,const SDL_Vertex* v,int n,const int* i,int m)
{(void)r;(void)t;(void)v;(void)m;if(i){assert(n==4);quads++;}else{assert(n==3);triangles++;}return true;}
static void* slip_sheet;static const SDL_Color GAME_TEXT={240,230,204,255};
static void hud_slip(SDL_FRect r){panel=r;panels_drawn++;}
enum {PIECE_MARK_NO=1,PIECE_MARK_LOW};static bool drawing_game_window;static int cast_piece;
static void game_piece(int piece,SDL_FRect r){assert(drawing_game_window && r.w==r.h && r.w>=14);cast_piece=piece;}
/* Ten pixels a character; records which rows were drawn, by color. */
static int reason_rows,body_rows,overflow;
static int menu_paragraph(const char* s,SDL_FRect r,int offset,SDL_Color c)
{
    int rows=0;
    for(const char* p=s;*p;){size_t n=strcspn(p,"\n");rows+=n?(int)ceilf((float)n*10/r.w):0;p+=n+(p[n]!=0);}
    if(r.h>0){
        int visible=(int)(r.h/line);if(visible<1){visible=1;overflow++;}
        int drawn=rows-offset;if(drawn<0)drawn=0;if(drawn>visible)drawn=visible;
        if(c.r==1)body_rows+=drawn;else reason_rows+=drawn;
    }
    return rows;
}
''' + fit + r'''
typedef struct {int count,icon;char lines[20][2000];} ModernDetails;
typedef struct {int count;} ModernRequirements;
static ModernRequirements modern_written_requirements(int64_t a,int64_t b){(void)a;(void)b;return (ModernRequirements){0};}
static void draw_requirements(const ModernRequirements* r,SDL_FRect b){(void)r;(void)b;}
static void texture_frame(void* t,SDL_FRect a,SDL_FRect b,int c,int d,int e){(void)t;(void)a;(void)b;(void)c;(void)d;(void)e;}
/* On a card the light lies inside the frame, which is 77 by 92, and the thing on the light. */
static int card_light;
static void item_aura_framed(int64_t o,tig_art_id_t a,SDL_FRect r,int inset){(void)o;(void)a;assert(r.w==71 && r.h==86 && inset==1 && !card_light);card_light=1;}
static void draw_art_id(tig_art_id_t a,SDL_FRect r,bool b){(void)a;(void)b;assert(card_light && r.w==69 && r.h==84);card_light=0;}
static void draw_art(int a,SDL_FRect r,bool b){(void)a;(void)b;assert(r.w==34 && r.h==34);}
static void button_label(int a,const char* s,SDL_FRect r,bool b,SDL_Color c){(void)a;(void)s;(void)r;(void)b;(void)c;}
static SDL_FRect button_text_bounds(int a,const char* s){(void)a;return (SDL_FRect){0,0,strlen(s)*10,20};}
static void inventory_delta(SDL_FRect r,int a,int b,bool c){(void)r;(void)a;(void)b;(void)c;}
static int item_weapon_magic_speed(int64_t a,int64_t b){(void)a;(void)b;return 0;}
static int item_weight(int64_t a,int64_t b){(void)a;(void)b;return 0;}
static void rule(float x,float y,float w,SDL_Color c){(void)x;(void)y;(void)w;(void)c;}
static void menu_button(SDL_FRect r,int a,const char* s,bool b){(void)r;(void)a;(void)s;(void)b;}
''' + function(panels, "inventory_detail_card") + r'''
enum { UI_MSG_TYPE_EXCLAMATION=3 };
typedef struct {int type;char* str;} UiMessage;
static int engine_messages;static int64_t inven_ui_pc_obj;
static void ui_display_msg(UiMessage* m){assert(m->type==UI_MSG_TYPE_EXCLAMATION && m->str);engine_messages++;}
''' + function(inven, "inven_ui_refused") + function(inven, "inven_ui_scroll_refused") + r'''
static void reset(void)
{
    memset(f,0,sizeof(f));memset(stats,0,sizeof(stats));
    for(int c=HERO;c<=UNIQUE;c++){f[c][OBJ_F_TYPE]=c==HERO?OBJ_TYPE_PC:c==CHEST?OBJ_TYPE_CONTAINER:OBJ_TYPE_NPC;
        f[c][OBJ_F_CURRENT_AID]=c==UNIQUE?201:101;stats[c][STAT_STRENGTH]=9;stats[c][STAT_INTELLIGENCE]=8;stats[c][STAT_GENDER]=GENDER_MALE;}
    stats[HERO][STAT_RACE]=1; /* dwarf */
    for(int o=BOW;o<OBJECTS;o++){f[o][OBJ_F_TYPE]=o==SCROLL?OBJ_TYPE_SCROLL:o>=MAIL && o<=PLATE?OBJ_TYPE_ARMOR:OBJ_TYPE_WEAPON;
        f[o][OWNER]=HERO;f[o][OBJ_F_ITEM_USE_AID_FRAGMENT]=2;}
    f[SHIELD][OBJ_F_TYPE]=OBJ_TYPE_ARMOR;
    f[BOW][OBJ_F_WEAPON_MIN_STRENGTH]=12;f[BOW][OBJ_F_WEAPON_FLAGS]=OWF_TWO_HANDED|OWF_HAND_COUNT_FIXED;f[BOW][OBJ_F_ITEM_USE_AID_FRAGMENT]=9;
    f[SPEAR][OBJ_F_WEAPON_MIN_STRENGTH]=8;f[SPEAR][OBJ_F_WEAPON_FLAGS]=OWF_TWO_HANDED;
    f[MAIL][OBJ_F_ARMOR_FLAGS]=OARF_SIZE_MEDIUM;f[DRESS][OBJ_F_ARMOR_FLAGS]=OARF_SIZE_SMALL|OARF_FEMALE_ONLY;
    f[PLATE][OBJ_F_ARMOR_FLAGS]=OARF_SIZE_SMALL|OARF_SIZE_LARGE;
    f[SCROLL][OBJ_F_ITEM_SPELL_1]=9;f[SCROLL][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=5;
    f[GUN][FIREARMS]=8;
    f[CLUB][OBJ_F_ITEM_MAGIC_TECH_COMPLEXITY]=20;f[CLUB][OBJ_F_WEAPON_MIN_STRENGTH]=9;f[CLUB][OBJ_F_WEAPON_MAGIC_MIN_STRENGTH_ADJ]=5;
    f[CLUB][OBJ_F_WEAPON_FLAGS]=OWF_HAND_COUNT_FIXED;
}
static ItemFitMark mark(int64_t o,int64_t who){return item_fit(o,who).mark;}
static const char* why(int64_t o,int64_t who)
{static char text[4096];ItemFit fit=item_fit(o,who);item_fit_text(o,&fit,text,sizeof(text));return text;}
#define HAS(text,part) assert(strstr(text,part))
int main(void)
{
    reset();
    /* A recruited Dog can carry gear, but neither an empty nor an occupied slot accepts it. */
    dog=VIRGIL;
    assert(sub_464D20(MAIL,ITEM_INV_LOC_ARMOR,VIRGIL)==ITEM_CANNOT_OK);
    follower=VIRGIL;
    for(int slot=1000;slot<=1008;slot++)assert(sub_464D20(DAGGER,slot,VIRGIL)==ITEM_CANNOT_NOT_WIELDABLE);
    f[PLATE][OWNER]=VIRGIL;f[PLATE][SLOT]=ITEM_INV_LOC_ARMOR;
    assert(sub_464D20(MAIL,ITEM_INV_LOC_ARMOR,VIRGIL)==ITEM_CANNOT_NOT_WIELDABLE);
    assert(item_unsuited(MAIL,VIRGIL)==ITEM_CANNOT_NOT_WIELDABLE);
    assert(item_unsuited(DAGGER,VIRGIL)==ITEM_CANNOT_NOT_WIELDABLE);
    dog=0;follower=0;reset();
    /* Strength: a penalty, with the figures of skill.c. */
    assert(mark(BOW,HERO)==FIT_PENALTY && mark(DAGGER,HERO)==FIT_GOOD);
    assert(!strncmp(why(BOW,HERO),"Low strength -15",16));HAS(why(BOW,HERO),"Strength: 9. The weapon needs 12.");
    stats[HERO][STAT_STRENGTH]=12;assert(mark(BOW,HERO)==FIT_GOOD && !*why(BOW,HERO));reset();
    /* The other hand changes a two-handed requirement. */
    assert(mark(SPEAR,HERO)==FIT_GOOD);f[SHIELD][SLOT]=ITEM_INV_LOC_SHIELD;assert(mark(SPEAR,HERO)==FIT_PENALTY);
    /* A full hand is not a property of the item: refusal only. */
    assert(sub_464D20(BOW,ITEM_INV_LOC_WEAPON,HERO)==ITEM_CANNOT_NO_FREE_HAND && !item_unsuited(BOW,HERO));
    f[SHIELD][SLOT]=0;f[HERO][OBJ_F_CRITTER_FLAGS]=OCF_CRIPPLED_ARMS_BOTH;
    assert(sub_464D20(BOW,ITEM_INV_LOC_WEAPON,HERO)==ITEM_CANNOT_CRIPPLED && !item_unsuited(BOW,HERO));reset();

    /* Size and gender, for whoever is shown. */
    assert(mark(MAIL,HERO)==FIT_UNUSABLE && mark(MAIL,VIRGIL)==FIT_GOOD);
    HAS(why(MAIL,HERO),"Size: medium. Size worn by Merwin: small.");
    HAS(why(PLATE,VIRGIL),"Size: small, large. Size worn by Virgil: medium.");
    assert(item_fit(DRESS,HERO).reason==ITEM_CANNOT_WRONG_WEARABLE_GENDER);
    f[MAIL][OBJ_F_ARMOR_FLAGS]=0;assert(!strcmp(why(MAIL,VIRGIL),"Wrong size."));reset();
    /* Equipping keeps giving the same answers, in the same order. */
    assert(sub_464D20(MAIL,ITEM_INV_LOC_ARMOR,HERO)==ITEM_CANNOT_WRONG_WEARABLE_SIZE);
    assert(sub_464D20(DRESS,ITEM_INV_LOC_ARMOR,HERO)==ITEM_CANNOT_WRONG_WEARABLE_GENDER);
    assert(sub_464D20(MAIL,ITEM_INV_LOC_ARMOR,VIRGIL)==ITEM_CANNOT_OK);
    assert(sub_464D20(MAIL,ITEM_INV_LOC_WEAPON,VIRGIL)==ITEM_CANNOT_WRONG_TYPE);
    assert(sub_464D20(MAIL,ITEM_INV_LOC_ARMOR,UNIQUE)==ITEM_CANNOT_NOT_WIELDABLE);
    assert(mark(MAIL,UNIQUE)==FIT_UNUSABLE);HAS(why(MAIL,UNIQUE),"cannot use this item");
    /* Something already worn is not second-guessed. */
    f[MAIL][OWNER]=UNIQUE;f[MAIL][SLOT]=ITEM_INV_LOC_ARMOR;assert(mark(MAIL,HERO)==FIT_GOOD);reset();
    f[HERO][OBJ_F_SPELL_FLAGS]=OSF_POLYMORPHED;f[HERO][OBJ_F_CURRENT_AID]=201;
    assert(sub_464D20(DAGGER,ITEM_INV_LOC_WEAPON,HERO)==ITEM_CANNOT_NOT_WIELDABLE && mark(DAGGER,HERO)==FIT_GOOD);reset();

    /* Allergy, broken, firearms, scrolls. */
    f[HERO][BACKGROUND]=BACKGROUND_MAGICK_ALLERGY;
    assert(item_fit(CLUB,HERO).reason==ITEM_CANNOT_WIELD_MAGIC_ITEMS && sub_464D20(CLUB,ITEM_INV_LOC_WEAPON,HERO)==ITEM_CANNOT_WIELD_MAGIC_ITEMS);reset();
    f[DAGGER][OBJ_F_CURRENT_AID]=40;assert(mark(DAGGER,HERO)==FIT_UNUSABLE);f[DAGGER][SLOT]=ITEM_INV_LOC_WEAPON;assert(mark(DAGGER,HERO)==FIT_UNUSABLE);reset();
    assert(mark(GUN,HERO)==FIT_UNUSABLE);HAS(why(GUN,HERO),"Requires Firearms 2/5 (Merwin has 1.25/5).");
    f[GUN][OBJ_F_WEAPON_MIN_STRENGTH]=20;HAS(why(GUN,HERO),"Low strength");reset();
    assert(mark(SCROLL,HERO)==FIT_GOOD);f[SCROLL][IDENTIFIED]=1;assert(mark(SCROLL,HERO)==FIT_UNUSABLE);
    HAS(why(SCROLL,HERO),"Requires Intelligence 9 (Merwin has 8).");reset();

    /* Unidentified magic stays hidden until the weapon is wielded, by its wearer's figures. */
    assert(mark(CLUB,HERO)==FIT_GOOD);
    f[CLUB][SLOT]=ITEM_INV_LOC_WEAPON;f[CLUB][OWNER]=VIRGIL;stats[HERO][STAT_STRENGTH]=20;
    assert(mark(CLUB,HERO)==FIT_PENALTY);HAS(why(CLUB,HERO),"Virgil · Low strength -25");
    f[CLUB][SLOT]=0;f[CLUB][IDENTIFIED]=1;assert(mark(CLUB,HERO)==FIT_GOOD && mark(CLUB,VIRGIL)==FIT_PENALTY);
    /* What a companion carries is judged for the companion. */
    follower=VIRGIL;assert(mark(CLUB,HERO)==FIT_PENALTY);HAS(why(CLUB,HERO),"Virgil · Low strength -25");follower=0;reset();
    assert(mark(BOW,CHEST)==FIT_GOOD && mark(0,HERO)==FIT_GOOD && mark(BOW,0)==FIT_GOOD);

    /* Marks: distinct shapes, cached, renewed for another character. */
    draw_item_fit(BOW,HERO,(SDL_FRect){0,0,40,120});assert(triangles==2 && !discs);
    int checks=art_checks;for(int i=0;i<60;i++)draw_item_fit(MAIL,HERO,(SDL_FRect){0,0,80,80});
    assert(discs==180 && quads==60 && art_checks==checks);
    draw_item_fit(MAIL,VIRGIL,(SDL_FRect){0,0,80,80});assert(quads==60);
    /* A painted window has the same two marks, cast. */
    drawing_game_window=true;draw_item_fit(MAIL,HERO,(SDL_FRect){0,0,80,80});assert(cast_piece==PIECE_MARK_NO);
    draw_item_fit(BOW,HERO,(SDL_FRect){0,0,40,120});assert(cast_piece==PIECE_MARK_LOW);
    cast_piece=0;draw_item_fit(MAIL,VIRGIL,(SDL_FRect){0,0,80,80});assert(!cast_piece && quads==60 && triangles==2);
    drawing_game_window=false;
    stats[HERO][STAT_STRENGTH]=15;ticks+=250;triangles=0;draw_item_fit(BOW,HERO,(SDL_FRect){0,0,40,120});assert(!triangles);reset();

    /* The reason comes first and every row can be reached, even in a short card. */
    static ModernDetails d;d.count=9;d.icon=676;strcpy(d.lines[0],"Bow");for(int i=1;i<9;i++)strcpy(d.lines[i],"line");
    for(line=20;line<=41;line+=10)for(float h=265;h<=600;h+=335) {
        SDL_FRect card={0,0,260,h};
        reason_rows=body_rows=overflow=0;int maximum=inventory_detail_card(card,&d,0,770,HERO,BOW,0);
        assert(reason_rows>0 && !overflow);
        if(maximum){reason_rows=body_rows=0;assert(inventory_detail_card(card,&d,maximum+9,770,HERO,BOW,0)==maximum);assert(body_rows>0 && !overflow);}
        reason_rows=body_rows=0;inventory_detail_card(card,&d,0,770,HERO,DAGGER,0);assert(!reason_rows && body_rows>0);
    }
    line=20;

    /* Refusals speak for companions as for the hero, then go away. */
    /* Reasons of the item menu that the game has no sentence for. */
    modern_ui_item_refused(BOW,VIRGIL,ITEM_GIVE_REFUSED);assert(!strcmp(item_refusal.text,"Virgil cannot take this item."));
    modern_ui_item_refused(BOW,VIRGIL,ITEM_GIVE_COMBAT);assert(!strcmp(item_refusal.text,"Not during combat."));
    modern_ui_item_moved();
    held=MAIL;inven_ui_refused(PLATE,VIRGIL,ITEM_CANNOT_WRONG_WEARABLE_SIZE);
    assert(engine_messages==1 && message_time==item_refusal.shown);HAS(message_text,"Wrong size. Size: small, large. Size worn by Virgil: medium.");
    held=0;assert(item_refusal_visible(VIRGIL));
    line=40;canvas_w=960;draw_item_refusal();line=20;canvas_w=1280;
    assert(panels_drawn==1 && panel.x>=0 && panel.x+panel.w<=960 && panel.y>=0 && panel.y+panel.h<=720);
    assert(panel.y>mouse_y || panel.y+panel.h<mouse_y);
    held=BOW;assert(!item_refusal_visible(VIRGIL));held=0;
    inven_ui_refused(BOW,HERO,ITEM_CANNOT_NO_FREE_HAND);assert(!strcmp(item_refusal.text,"No free hand."));
    assert(item_refusal_visible(HERO) && !item_refusal_visible(VIRGIL));
    inven_ui_refused(BOW,HERO,ITEM_CANNOT_NO_FREE_HAND);
    for(int i=0;i<89;i++){ticks+=100;assert(item_refusal_visible(HERO));}ticks+=100;assert(!item_refusal_visible(HERO));
    inven_ui_refused(BOW,HERO,ITEM_CANNOT_NO_FREE_HAND);assert(item_refusal_visible(HERO));ticks+=600;assert(!item_refusal_visible(HERO));
    /* A successful move clears it at once, here and in the message area, but no later message. */
    inven_ui_refused(BOW,HERO,ITEM_CANNOT_NO_FREE_HAND);assert(item_refusal_visible(HERO) && *message_text);
    modern_ui_item_moved();assert(!item_refusal_visible(HERO) && !*message_text);
    inven_ui_refused(BOW,HERO,ITEM_CANNOT_NO_FREE_HAND);ticks+=50;strcpy(message_text,"Later.");message_time=ticks;
    modern_ui_item_moved();assert(!item_refusal_visible(HERO) && !strcmp(message_text,"Later."));
    /* An item given up by a chest, and an unknown scroll, use the game's sentence alone. */
    inven_ui_refused(MAIL,CHEST,ITEM_CANNOT_NO_ROOM);assert(!strcmp(item_refusal.text,"Refused."));
    inven_ui_pc_obj=VIRGIL;assert(inven_ui_scroll_refused(SCROLL) && !strcmp(item_refusal.text,"Needs 5."));
    stats[VIRGIL][STAT_INTELLIGENCE]=9;assert(!inven_ui_scroll_refused(SCROLL) && !inven_ui_scroll_refused(BOW));
    enabled=false;item_refusal.text[0]=0;inven_ui_refused(MAIL,HERO,ITEM_CANNOT_WRONG_WEARABLE_SIZE);assert(!*item_refusal.text);
    puts("PASS: item marks, reasons, hidden magic, unchanged equip rules, scrolling and refusals");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-item-fit-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu11", "-Wall", "-Wextra", "-Wno-unused-parameter",
                    str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
