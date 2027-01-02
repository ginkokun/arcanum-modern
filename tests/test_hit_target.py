#!/usr/bin/env python3
"""The bullseye shows the calculated chance, every condition, and stays readable."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = root / "source/src"


def read(name):
    return (source / name).read_text(encoding="utf-8")


def function(text, signature):
    start = text.index("\n" + signature + "\n{")
    return text[start:text.index("\n}", start) + 2] + "\n"


def compile_and_run(name, code):
    with tempfile.TemporaryDirectory(prefix="arcanum-hit-target-") as directory:
        path = Path(directory)
        (path / "test.c").write_text(code, encoding="utf-8")
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-variable",
                        "-Wno-misleading-indentation", "-Wno-format-truncation",
                        "test.c", "-lm", "-o", "test"], cwd=path, check=True)
        subprocess.run([path / "test"], cwd=path, check=True)
    print("PASS:", name)


skill, skill_h = read("game/skill.c"), read("game/skill.h")
intgame, header = read("ui/intgame.c"), read("ui/modern_ui.h")
details_type = header[header.index("enum {MODERN_HIT_STRENGTH"):header.index("} ModernDetails;")] + "} ModernDetails;\n"
prelude = r"""
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define MAX_STRING 2000
"""

# --- The calculation, its exposed parts and the details handed to the panel. ---
difficulty = function(skill, "int skill_difficulty_at(SkillInvocation* skill_invocation, int64_t from)")
assert "random" not in difficulty
# Only the parts that weapons use; the rest prices locks, pockets and medicine.
difficulty = difficulty[:difficulty.index("    // Apply skill-specific modifiers.")] + "    return difficulty;\n}\n"
chance = "static int intgame_hit_chance(int64_t a1, int64_t a2, int64_t weapon_obj, SkillInvocation* skill_invocation, int* interference)"
module = read("ui/modern_hit_details.inc")
engine = (difficulty + function(read("game/anim.c"), "bool attack_in_range(int64_t source_obj, int64_t target_obj)")
    + function(intgame, "static bool intgame_weapon_aims(int64_t weapon)") + function(intgame, chance) + module)
declared = "".join(re.findall(r"typedef enum (?:BasicSkill|TechSkill|Skill|Training) \{.*?\} \w+;\n", skill_h, re.S))
declared += "\n".join(re.findall(r"^#define (?:IS_TECH_SKILL|GET_\w+_SKILL|SKILL_INVOCATION_\w+ +0x).*", skill_h, re.M)) + "\n"
declared += "\n".join(re.findall(r"^#define SKILL_[A-Z_0-9]+ 0x.*", skill, re.M)) + "\n"
declared += "typedef struct { int64_t obj; } FollowerInfo;\n"
declared += re.search(r"typedef struct SkillInvocation \{.*?\} SkillInvocation;\n", skill_h, re.S)[0]
declared += re.search(r"static unsigned int skill_flags\[SKILL_COUNT\] = \{.*?\};\n", skill, re.S)[0]
known = set(re.findall(r"\b[A-Z][A-Z0-9_]+\b", declared + details_type)) | {"INT_MAX", "MAX_STRING", "OBJ_HANDLE_NULL", "ID"}
fields = sorted(set(re.findall(r"\bOBJ_F_\w+", engine)))
others = sorted(set(re.findall(r"\b(?:STAT_|OBJ_TYPE_|INTGAME_MODE_|HIT_LOC_|ITEM_INV_|TIG_ART_ANIM_)\w+", engine)) - {"HIT_LOC_TORSO"})
flags = sorted(set(re.findall(r"\b(?:OCF|OF|OWF)_[A-Z_]+", engine)))
kinds = re.search(r"static unsigned int intgame_penalty_flags\[.*?\};\n", intgame, re.S)[0].replace("INTGAME_PENALTY_COUNT", "MODERN_HIT_COUNT")
icons = re.search(r"static int intgame_penalty_icons\[.*?\};\n", intgame, re.S)[0].replace("INTGAME_PENALTY_COUNT", "MODERN_HIT_COUNT")

compile_and_run("one calculation, eight exact conditions, party and mode rules", prelude + declared + details_type + kinds + icons
    + "enum { HIT_LOC_TORSO, " + ", ".join(others) + ", TIG_ART_ANIM_OTHER };\n"
    + "enum { " + ", ".join(fields) + ", FIELD_COUNT };\n"
    + "enum { " + ", ".join(f"{f}=1<<{i}" for i, f in enumerate(flags)) + " };\n" + r"""
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define SDL_max(a,b) ((a)>(b)?(a):(b))
enum { HERO=1, ALLY, WOLF, WEAPON, WALL, OBJECTS, SDL_KMOD_ALT=1, SDL_KMOD_SHIFT };
static int64_t field[OBJECTS][FIELD_COUNT];
static int stats[OBJECTS][64], effectiveness, training, weapon_skill, reach, ac, minimum, cover, lum, opposed, called, mode;
static int64_t input, wielded, blocker;
static bool shift, in_turns; static bool dark, usable, alt, dead, writes, dagger, stuck;
#define ASSERT(x) assert(x)
static bool modern_equipped_throw(int64_t w){(void)w;return dagger;}
static bool item_check_remove(int64_t w){(void)w;return stuck;}
static int obj_field_int32_get(int64_t o,int f){assert(o>0 && o<OBJECTS);return (int)field[o][f];}
static int64_t obj_field_int64_get(int64_t o,int f){assert(o>0 && o<OBJECTS);return field[o][f];}
static int tech_skill_effectiveness_for_weapon(int64_t s,int k,int64_t t,int64_t i){(void)s;(void)k;(void)t;(void)i;return effectiveness;}
static int tech_skill_effectiveness(int64_t s,int k,int64_t t){(void)s;(void)k;(void)t;return effectiveness;}
static int basic_skill_effectiveness(int64_t s,int k,int64_t t){(void)s;(void)k;(void)t;return effectiveness;}
static int tech_skill_training_get(int64_t s,int k){(void)s;(void)k;return training;}
static int basic_skill_training_get(int64_t s,int k){(void)s;(void)k;return training;}
static int item_adjust_magic(int64_t i,int64_t o,int v){(void)i;(void)o;return v;}
static int stat_level_get(int64_t o,int s){return stats[o][s];}
static int item_weapon_min_strength(int64_t i,int64_t o){(void)o;return i?minimum:1;}
static bool obj_type_is_critter(int t){return t==0;}
static bool critter_is_unconscious(int64_t o){(void)o;return false;}
static int tig_art_id_anim_get(int a){(void)a;return TIG_ART_ANIM_OTHER;}
static bool combat_critter_is_combat_mode_active(int64_t o){(void)o;return true;}
static int ai_can_see(int64_t a,int64_t b){(void)a;(void)b;return 0;}
static int ai_can_hear(int64_t a,int64_t b,int l){(void)a;(void)b;(void)l;return 0;}
static int combat_hit_loc_penalty(int l){return l==HIT_LOC_TORSO?0:l==1?-50:-30;}
static int object_get_ac(int64_t o,bool d){(void)o;(void)d;return ac;}
static int64_t location_dist(int64_t a,int64_t b){return a>b?a-b:b-a;}
static int item_throwing_distance(int64_t i,int64_t o){(void)i;(void)o;return reach;}
static int item_weapon_range(int64_t i,int64_t o){assert(i && o);return reach;}
static int expert_ai_line(int64_t s,int64_t f,int64_t t,int64_t* b){(void)s;(void)f;(void)t;*b=blocker;return cover;}
static int sub_4ADE00(int64_t s,int64_t t,int64_t* b){(void)s;(void)t;*b=blocker;return cover;}
static unsigned sub_4DCE10(int64_t o){(void)o;return (unsigned)lum;}
static unsigned sub_4D9240(int64_t l,int x,int y){(void)l;(void)x;(void)y;return (unsigned)lum;}
static bool critter_has_dark_sight(int64_t o){(void)o;return dark;}
static void skill_invocation_init(SkillInvocation* s){memset(s,0,sizeof(*s));}
static void sub_4440E0(int64_t o,FollowerInfo* i){i->obj=o;}
static int item_weapon_skill(int64_t w){return w?weapon_skill:SKILL_MELEE;}
static int intgame_called_shot(int64_t t){(void)t;return called;}
static int64_t combat_critter_weapon(int64_t o){(void)o;return wielded;}
static int sub_461620(int64_t w,int64_t a,int64_t t){assert(w && a && t);return opposed;}
static int item_magic_tech_complexity(int64_t w){return w?-40:0;}
static int skill_invocation_difficulty(SkillInvocation* s);
static int64_t combat_input_actor(void){return input;}
static int intgame_mode_get(void){return mode;}
static bool critter_is_dead(int64_t o){(void)o;return dead;}
static bool tig_kb_get_modifier(int m){assert(m==SDL_KMOD_ALT || m==SDL_KMOD_SHIFT);return m==SDL_KMOD_ALT?alt:shift;}
static bool combat_turn_based_is_active(void){return in_turns;}
static bool modern_alt_key(bool companion){assert(!companion);return alt;}
static bool player_is_local_pc_obj(int64_t o){return o==HERO;}
static int64_t critter_pc_leader_get(int64_t o){return o==ALLY?HERO:0;}
static int64_t item_wield_get(int64_t o,int s){(void)s;assert(o==HERO || o==ALLY);return wielded;}
static bool modern_weapon_usable(int64_t a,int64_t w){(void)a;(void)w;return usable;}
static bool intgame_firearms_requirement(int64_t a,int64_t w,char* t,size_t n){(void)a;(void)w;snprintf(t,n,"requirement");return true;}
""" + engine + r"""
static int skill_invocation_difficulty(SkillInvocation* s){return skill_difficulty_at(s,0);}
static ModernDetails d;
static void reset(void)
{
    memset(field,0,sizeof(field));memset(stats,0,sizeof(stats));
    for(int o=0;o<OBJECTS;o++)field[o][OBJ_F_TYPE]=o==WEAPON?OBJ_TYPE_WEAPON:0;
    field[HERO][OBJ_F_LOCATION]=field[ALLY][OBJ_F_LOCATION]=100;field[WOLF][OBJ_F_LOCATION]=104;
    for(int o=HERO;o<=ALLY;o++){stats[o][STAT_STRENGTH]=10;stats[o][STAT_PERCEPTION]=8;}
    effectiveness=90;training=TRAINING_NONE;weapon_skill=SKILL_BOW;reach=20;ac=0;minimum=8;cover=0;lum=255;
    opposed=called=mode=0;input=HERO;wielded=WEAPON;blocker=0;dark=alt=dead=false;usable=true;
}
static void look(int64_t target){memset(&d,0,sizeof(d));modern_hit_details(HERO,target,&d);}
static int amount(int kind)
{
    for(int i=0;i<d.hit.count;i++)if(d.hit.penalties[i].kind==kind) {
        assert(d.hit.penalties[i].icon==intgame_penalty_icons[kind]);return d.hit.penalties[i].amount;
    }
    return -1;
}
static void only(int kind,int points,int chance)
{
    look(WOLF);assert(d.hit.shown && d.hit.count==1 && amount(kind)==points && d.hit.chance==chance);
}
int main(void)
{
    reset();look(WOLF);assert(d.hit.shown && !d.hit.count && d.hit.chance==90 && d.hit.actor==HERO);
    /* Each condition alone, with the size the calculation used. */
    reset();minimum=13;only(MODERN_HIT_STRENGTH,15,75);assert(d.hit.strength==10 && d.hit.minimum_strength==13);
    reset();reach=3;only(MODERN_HIT_RANGE,0,0);assert(d.hit.distance==4 && d.hit.range==3);
    reset();field[WOLF][OBJ_F_LOCATION]=107;only(MODERN_HIT_DISTANCE,15,75);assert(d.hit.clear_distance==4 && d.hit.distance==7);
    training=TRAINING_MASTER;look(WOLF);assert(!d.hit.count && d.hit.chance==90);
    reset();cover=20;only(MODERN_HIT_COVER,20,70);
    /* Heavy cover: the engine walks on instead of shooting, so the chance from here is none. */
    cover=26;only(MODERN_HIT_COVER,26,0);
    /* Out of reach the walk comes first, and the cover there is unknown. */
    reach=1;weapon_skill=SKILL_MELEE;cover=40;look(WOLF);assert(d.hit.distance>d.hit.range);
    /* With Shift nobody walks during turns: out of reach the chance is none, within reach it is what it was. */
    reset();reach=1;weapon_skill=SKILL_MELEE;look(WOLF);int walked=d.hit.chance;assert(walked>0);
    shift=true;look(WOLF);assert(d.hit.chance==walked);in_turns=true;look(WOLF);assert(d.hit.shown && !d.hit.chance);
    field[WOLF][OBJ_F_LOCATION]=field[HERO][OBJ_F_LOCATION]+1;look(WOLF);assert(d.hit.chance==walked);
    shift=in_turns=false;
    reset();lum=0;only(MODERN_HIT_LIGHT,30,60);assert(!d.hit.dark_sight);
    dark=true;look(WOLF);assert(!d.hit.count);lum=255;only(MODERN_HIT_LIGHT,30,60);assert(d.hit.dark_sight);
    reset();field[HERO][OBJ_F_CRITTER_FLAGS]=OCF_BLINDED;only(MODERN_HIT_INJURY,30,60);
    field[HERO][OBJ_F_CRITTER_FLAGS]=OCF_BLINDED|OCF_CRIPPLED_ARMS_ONE;only(MODERN_HIT_INJURY,50,40);
    field[HERO][OBJ_F_CRITTER_FLAGS]=OCF_CRIPPLED_ARMS_BOTH|OCF_CRIPPLED_LEGS_BOTH;only(MODERN_HIT_INJURY,50,40);
    assert(d.hit.injuries==OCF_CRIPPLED_ARMS_BOTH); /* Legs do not count for a weapon. */
    reset();blocker=WALL;only(MODERN_HIT_BLOCKED,0,0);
    reset();opposed=40;only(MODERN_HIT_INTERFERENCE,36,54);assert(d.hit.interference==40 && !d.hit.magic_weapon);
    opposed=20;look(WOLF);assert(!d.hit.count && d.hit.chance==72); /* Native threshold for the symbol. */
    /* Eight at once: none is dropped, whatever the original six places allowed. */
    reset();minimum=13;reach=3;cover=20;lum=0;blocker=WALL;opposed=40;effectiveness=250;
    field[WOLF][OBJ_F_LOCATION]=106;field[HERO][OBJ_F_CRITTER_FLAGS]=OCF_BLINDED;
    look(WOLF);assert(d.hit.count==7 && !d.hit.chance && amount(MODERN_HIT_COVER)==-1); /* A blocker replaces cover. */
    blocker=0;look(WOLF);assert(d.hit.count==7 && amount(MODERN_HIT_COVER)==20);
    for(int i=1;i<d.hit.count;i++)assert(d.hit.penalties[i].kind>d.hit.penalties[i-1].kind);
    /* The parts account for the whole difficulty, called shot and armour included. */
    for(int light=0;light<256;light+=51)for(int far=101;far<116;far+=3)for(int shot=0;shot<3;shot++)for(int skill=0;skill<2;skill++) {
        reset();minimum=12;cover=20;lum=light;called=shot;ac=30;field[WOLF][OBJ_F_LOCATION]=far;
        weapon_skill=skill?SKILL_FIREARMS:SKILL_BOW;training=skill?TRAINING_EXPERT:TRAINING_NONE;effectiveness=400;
        SkillInvocation s;int lost,result=intgame_hit_chance(HERO,WOLF,WEAPON,&s,&lost);look(WOLF);
        int parts=d.hit.armor+d.hit.aim;for(int i=0;i<d.hit.count;i++)parts+=d.hit.penalties[i].amount;
        assert(d.hit.chance==result && d.hit.armor==60 && parts==400-result);
        assert(d.hit.aim==(shot==0?0:shot==1?(skill?33:50):(skill?20:30)));
        SkillInvocation again=s;assert(skill_difficulty_at(&again,0)==400-result && !memcmp(&again,&s,sizeof(s)));
    }
    /* The acting companion, then the hero while an opponent acts. */
    reset();input=ALLY;stats[ALLY][STAT_STRENGTH]=5;minimum=8;look(WOLF);assert(d.hit.actor==ALLY && amount(MODERN_HIT_STRENGTH)==15);
    input=0;look(WOLF);assert(d.hit.actor==HERO && !d.hit.count);
    /* Unarmed attacks have no weapon to weigh or oppose. */
    reset();wielded=0;opposed=60;look(WOLF);assert(d.hit.shown && !d.hit.count && d.hit.range==1);
    /* A grenade is thrown at the ground: no part to aim at and no penalty for it. */
    reset();assert((look(WOLF),d.hit.aims));field[WEAPON][OBJ_F_WEAPON_FLAGS]=OWF_DEFAULT_THROWS;called=1;
    look(WOLF);assert(!d.hit.aims && !d.hit.aim && d.hit.chance==90);
    cover=40;look(WOLF);assert(d.hit.chance==50);cover=0; /* Cover makes a throw harder, it does not refuse it. */
    dagger=true;look(WOLF);assert(d.hit.aims && d.hit.aim==50);dagger=false;
    stuck=true;look(WOLF);assert(d.hit.aims);stuck=false;
    /* Only for somebody a click would attack with the weapon. */
    reset();look(ALLY);assert(!d.hit.shown);alt=true;look(ALLY);assert(d.hit.shown);look(HERO);assert(!d.hit.shown);
    reset();dead=true;look(WOLF);assert(!d.hit.shown);dead=false;
    for(int m=1;m<4;m++){mode=m==1?INTGAME_MODE_SPELL:m==2?INTGAME_MODE_SKILL:INTGAME_MODE_ITEM;look(WOLF);assert(!d.hit.shown);}
    reset();usable=false;look(WOLF);assert(!d.hit.shown && d.count==1 && !strcmp(d.lines[0],"requirement"));
}
""")

# --- Holding the panel, laying the symbols out and explaining them. ---
panel = read("ui/modern_hit_target.inc")
bottom = read("ui/modern_bottom_bar.inc")
subject = function(read("ui/modern_combat_panel.inc"), "static const ModernDetails* combat_panel_details(void)")
assert subject.index("modern_hover_details()") < subject.index("!hover_hold.object")
quote = function(read("ui/modern_combat.inc"), "static void draw_tactical_preview(void)")
cost = function(read("ui/modern_combat_panel.inc"), "static void draw_combat_cost(const ModernCombatPreview* p)")
assert "hit_hint" not in cost and "if(hud_hidden && !refused && p->chance>=0)" in cost # Otherwise the panel has it.
listed = "if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){b,COMBAT_AIM_ACTION+i,ready};"
aim_buttons = function(read("ui/modern_combat_panel.inc"), "static void draw_combat_aim(const struct ModernHit* hit,SDL_FRect r)")
assert listed in aim_buttons
aim_buttons = aim_buttons.replace(listed, "aims[aim_count].r=b;aims[aim_count].action=COMBAT_AIM_ACTION+i;aims[aim_count].enabled=ready;")
examine = function(intgame, "void intgame_examine_critter(int64_t pc_obj, int64_t critter_obj, char* str)")
assert examine.index("modern_details_capture = NULL;") < examine.index("sub_554830(") < examine.index("modern_details_capture = capture;")

compile_and_run("held target, named symbols, layout and explanations", prelude + details_type + r"""
typedef uint64_t Uint64;
typedef struct { int x,y,width,height; } TigRect;
typedef struct { float x,y,w,h; } SDL_FRect;
typedef struct { unsigned char r,g,b,a; } SDL_Color;
typedef struct { int value; } ObjectID;
typedef struct { int num; const char* str; } MesFileEntry;
typedef int mes_file_handle_t;
enum { OCF_BLINDED=128, OCF_CRIPPLED_ARMS_ONE=256, OCF_CRIPPLED_ARMS_BOTH=512, STAT_STRENGTH=0, STAT_PERCEPTION=5 };
static const SDL_Color GOLD={1,1,1,255},UI_RED={9,0,0,255};
static struct { bool active; } gamepad;
static float mouse_x,mouse_y,canvas_w=1600,canvas_h=900,scale=1; static void* renderer;
static Uint64 now=5000; static int buttons; static bool on_hud,panel_open,french,hidden,gone[9],dead[9]; static int64_t chosen; static int ids[9],art[600];
static Uint64 SDL_GetTicks(void){return now;}
static unsigned SDL_GetMouseState(float* x,float* y){assert(!x && !y);return (unsigned)buttons;}
static bool hud_fixed_region(float x,float y){(void)x;(void)y;return on_hud;}
static int64_t reached; /* The character a click would act on. */
static int64_t modern_click_character(int x,int y){assert(x==(int)(mouse_x/2) && y==(int)(mouse_y/2));return reached;}
static int hrp_iso_window_width_get(void){return 800;}
static int hrp_iso_window_height_get(void){return 450;}
enum { INTGAME_MODE_MAIN, INTGAME_MODE_DIALOG=9 };static int mode;static int intgame_mode_get(void){return mode;}
static int64_t locked;
static int64_t modern_portrait_target(void){return chosen;}
static int64_t pad_locked_portrait(void){return gamepad.active?locked:0;}
static int64_t modern_combat_subject(void){return chosen?chosen:pad_locked_portrait();}
static bool parked;static bool modern_gamepad_pointer_parked(void){return parked;}
static bool enabled=true,turns=true;static bool tactical_active(void){return turns;}
static bool combat_panel_active(void){return turns;}
enum { HIT_LOC_TORSO, SDL_SCANCODE_UNKNOWN=0, SDL_SCANCODE_COMMA=54, SDL_SCANCODE_PERIOD, SDL_SCANCODE_SLASH, SDL_KMOD_NONE=0 };
typedef int SDL_Scancode;
static int64_t actor=1;static int64_t combat_input_actor(void){return actor;}
static int round_number=1;static int combat_turn_based_turn_get(void){return round_number;}
static bool ready=true;static bool combat_input_ready(int64_t o){return ready && o==actor;}
static int SDL_GetKeyFromScancode(int s,int m,bool e){(void)m;(void)e;return s;}
static const char* key_aim_name(int location){static const char* names[]={", (comma)",".","/"};return names[location];}
static struct { SDL_FRect r; int action; char label[128]; bool lit,enabled; } aims[4];static int aim_count;
static SDL_FRect points_bar;
static SDL_FRect combat_points_rect(void){return points_bar;}
static bool native_panel(void){return panel_open;}
static bool obj_handle_is_valid(int64_t o){return o && !gone[o];}
static ObjectID obj_get_id(int64_t o){return (ObjectID){ids[o]};}
static bool objid_is_equal(ObjectID a,ObjectID b){return a.value==b.value;}
static bool critter_is_dead(int64_t o){return dead[o];}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static const char* tr(const char* fr,const char* en){return french?fr:en;}
static const char* game_text(const char* t){return t;}
static const char* stat_name(int s){return s==STAT_STRENGTH?"Strength":"Perception";}
static const char* modern_intgame_text(int n){return n==20?"To Hit:":"AC";}
static bool mes_load(const char* p,int* f){assert(!strcmp(p,"mes\\combat.mes"));*f=1;return true;}
static void mes_unload(int f){assert(f==1);}
static bool mes_get_msg(int f,MesFileEntry* e){assert(f==1);e->str=e->num==4?"Blinded":"Crippled arm";return true;}
static void from_game(const char* s,char* d,size_t n){snprintf(d,n,"%s",s);}
static size_t SDL_strlcpy(char* d,const char* s,size_t n){snprintf(d,n,"%s",s);return strlen(s);}
static size_t SDL_strlcat(char* d,const char* s,size_t n){size_t u=strlen(d);snprintf(d+u,n-u,"%s",s);return u+strlen(s);}
static int64_t player_get_local_pc_obj(void){return 1;}
static void object_examine_display(int64_t o,int64_t v,char* t,size_t n){(void)o;(void)v;snprintf(t,n,"Edwin");}
static float text_line_height(void){return 27*scale;}
static SDL_FRect button_text_bounds(int f,const char* t){(void)f;return (SDL_FRect){0,2,strlen(t)*10*scale,16*scale};}
static int text_paragraph(int f,float h,const char* t,SDL_FRect r,int o,SDL_Color c,bool m)
{(void)f;(void)o;(void)c;(void)m;int rows=(int)ceilf(button_text_bounds(0,t).w/r.w);if(r.h>0)assert(rows*h<=r.h+1);return rows;}
static int labels;static SDL_FRect label_area;
static void button_label(int f,const char* t,SDL_FRect r,bool c,SDL_Color k)
{(void)f;(void)c;(void)k;labels++;assert(button_text_bounds(0,t).w<=r.w && r.x>=label_area.x && r.x+r.w<=label_area.x+label_area.w+.1f);}
static void draw_art(int n,SDL_FRect r,bool fit){(void)r;assert(fit);if(n<600)art[n]++;}
static void ellipse(float x,float y,float a,float b,SDL_Color c){(void)x;(void)y;(void)a;(void)b;(void)c;}
static void SDL_GetRenderScale(void* r,float* x,float* y){(void)r;*x=*y=1;}
static void SDL_SetRenderScale(void* r,float x,float y){(void)r;assert(x>0 && y>0);}
static char bullseye[16];
static void text_draw(int f,const char* t,float x,float y,SDL_Color c){(void)f;(void)x;(void)y;(void)c;snprintf(bullseye,sizeof(bullseye),"%s",t);}
static SDL_FRect box;
static void hud_panel(SDL_FRect r){box=r;}
""" + panel.replace("static bool health_actor_visible(int64_t actor,TigRect* rect);",
                    "static bool health_actor_visible(int64_t o,TigRect* r){(void)r;return !hidden && !gone[o];}").replace("static bool tactical_active(void);\nstatic void tactical_button(SDL_FRect r,int action,const char* label,bool selected,bool available);\n", "") + r"""
#define COMBAT_TEXT_LEAST .62f
static const SDL_Color PANEL_LIGHT={247,230,194,255},MUTED={3,3,3,255};
static void fill(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void outline(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void combat_text(int f,const char* t,SDL_FRect r,int align,SDL_Color c,float size)
{(void)f;assert(align==1 && size>=COMBAT_TEXT_LEAST && button_text_bounds(0,t).w*size<=r.w+.1f);
 aims[aim_count].lit=c.r==PANEL_LIGHT.r;snprintf(aims[aim_count++].label,128,"%s",t);}
""" + aim_buttons + r"""
static bool covers(int64_t under){reached=under;return hover_panel_covers(mouse_x,mouse_y);}
static const SDL_FRect card={440,560,744,170};
static bool explained=true;
static void drawn(void){hover_panel_drawn(card,explained);}
static int64_t at(float x,float y,int64_t picked,int wait)
{
    /* Frames keep coming while the pointer waits. */
    mouse_x=x;mouse_y=y;int64_t result=0;
    do{int step=wait>50?50:wait;now+=(Uint64)step;wait-=step;result=modern_hover_hold(picked);if(result)drawn();}while(wait>0);
    return result;
}
static void aim(void){on_hud=panel_open=hidden=gamepad.active=parked=false;chosen=locked=0;buttons=0;memset(gone,0,sizeof(gone));memset(dead,0,sizeof(dead));
    now+=10000;at(100,100,0,0);assert(at(800,300,3,16)==3 && at(800,300,3,16)==3);}
int main(void)
{
    for(int i=0;i<9;i++)ids[i]=i;
    /* Straight to the panel, over the ground and over another opponent, then rest there. */
    aim();for(int y=310;y<560;y+=10)assert(at(800,y,y>400 && y<480?4:0,16)==3);
    for(int i=0;i<50;i++)assert(at(700+i,620,i%2?4:0,200)==3);
    assert(at(800,500,0,16)==3); /* Leaving it: a short grace, then nothing. */
    assert(at(800,480,0,300)==3 && !at(800,480,0,400));
    /* A slow hand still gets there. */
    aim();for(int y=302;y<560;y+=2)assert(at(800,y,0,16)==3);
    /* Another opponent the pointer goes to, or stops on, replaces the first at once. */
    aim();assert(at(800,200,4,16)==4);
    aim();assert(at(800,320,4,16)==3 && at(800,320,4,200)==4);
    /* Neither the ground nor a crossing holds for ever. */
    aim();assert(at(900,300,0,500)==3 && !at(900,300,0,200));
    aim();for(int i=0;i<250;i++)at(800,302+i,4,16);
    assert(hover_hold.object==4);
    /* Clicking in the world is a new intention; the button over the panel is not. */
    aim();buttons=1;assert(at(800,320,4,16)==4);
    aim();assert(at(800,555,0,16)==3 && at(800,600,0,16)==3);buttons=1;assert(at(800,600,4,16)==3);
    /* A panel that opens under the pointer does not hide the characters behind it. */
    /* Outside turns nothing is held and nothing covers the ground. */
    aim();turns=false;assert(!at(800,600,0,16) && !hover_hold.object && !covers(0) && at(800,600,4,16)==4 && !covers(4));turns=true;
    aim();now+=5000;at(10,10,0,0);assert(at(800,620,5,16)==5 && at(790,620,4,16)==4 && at(780,620,0,16)==4);
    /* Nothing stale. */
    aim();dead[3]=true;assert(!at(800,320,0,16));
    aim();gone[3]=true;assert(!at(800,320,0,16));
    aim();ids[3]=77;assert(!at(800,320,0,16));ids[3]=3;
    aim();hidden=true;assert(!at(800,320,0,16));
    aim();panel_open=true;assert(!at(800,320,0,16));
    aim();gamepad.active=parked=true;assert(!at(800,320,0,16));
    /* Whoever walks under a pointer put away is not pointed at. */
    assert(!at(800,320,4,16) && !at(800,320,4,500));locked=5;assert(at(800,320,4,16)==5);locked=0;
    aim();now+=1000;assert(!modern_hover_hold(0)); /* The panel is no longer on screen. */
    assert(now+1000>now && hover_panel_rect().h==0);
    /* The interface hides whoever stands behind it, except the opponent of the portrait pointed at. */
    aim();on_hud=true;assert(at(800,320,4,16)==3);assert(!at(100,20,4,700));
    chosen=6;assert(at(100,20,6,16)==6);
    /* That one replaces a held panel at once, and is held for the way to the panel, past others too. */
    on_hud=false;chosen=0;aim();chosen=6;assert(at(100,20,6,16)==6 && !covers(0));
    chosen=0;for(int i=0;i<=26;i++)assert(at(100+27*i,40+21*i,i%3?0:4,16)==6);
    assert(at(800,600,0,5000)==6 && covers(0) && combat_panel_held()==6);
    /* Going elsewhere leaves it, and a portrait off screen is described only while pointed at. */
    aim();chosen=6;at(100,20,6,16);chosen=0;at(100,10,0,16);assert(!at(100,5,0,700) && !covers(0));
    aim();chosen=6;gone[6]=true;assert(at(100,20,6,16)==6);chosen=0;assert(!at(120,40,0,16));gone[6]=false;
    /* A target locked with the controller is held for the right stick's way to its panel. */
    aim();gamepad.active=parked=true;locked=6;assert(at(20,20,0,5000)==6 && !covers(0));
    locked=0;parked=false;for(int i=0;i<=26;i++)assert(at(20+30*i,20+22*i,0,16)==6);
    assert(at(800,600,0,5000)==6 && covers(0) && combat_panel_held()==6);

    /* Held open, the panel owns every point of it, whatever is behind. */
    aim();for(int y=310;y<560;y+=10){at(800,y,0,16);assert(!covers(0));}
    for(int i=0;i<20;i++){assert(at(500+30*i,600+5*i,i%2?4:0,16)==3 && covers(0) && covers(4));}
    /* The character it describes is no obstacle to its own attack. */
    assert(!covers(3));
    /* A click between two frames is judged where it lands. */
    aim();at(800,555,0,16);mouse_y=600;assert(covers(0));mouse_y=555;assert(!covers(0));
    /* Opened under the pointer: characters behind stay in reach, the ground never. */
    aim();now+=5000;at(10,10,0,0);assert(at(800,620,5,16)==5 && !covers(5) && !covers(4) && covers(0));
    assert(at(780,620,0,16)==5 && covers(0) && !covers(4));
    /* Coming back to it from outside is a way to the panel again. */
    at(780,540,5,16);assert(at(780,620,4,16)==5 && covers(4));
    /* Nothing is left once the panel closes, nor for a controller without its pointer. */
    aim();assert(at(800,600,0,16)==3 && covers(0));mode=INTGAME_MODE_DIALOG;assert(!covers(0));mode=INTGAME_MODE_MAIN;
    now+=600;assert(covers(0) && modern_hover_hold(0)==3); /* One slow frame does not open the way to the ground. */
    now+=1000;assert(!covers(0));
    aim();at(800,555,0,16);at(800,600,0,16);assert(covers(0));gamepad.active=true;assert(covers(0));parked=true;assert(!covers(0));parked=false;
    aim();at(800,555,0,16);at(800,600,0,16);dead[3]=true;assert(!at(800,600,0,16) && covers(0));
    /* It died under the pointer: the clicks meant for its panel are still caught for a
       moment, whoever stands behind, but not beside the panel and not for long. */
    at(800,600,4,500);assert(covers(0) && covers(4));
    mouse_y=555;assert(!covers(0));mouse_y=600;
    hover_hold.object=0;now=hover_hold.vacated_at+999;assert(covers(0));mode=INTGAME_MODE_DIALOG;assert(!covers(0));mode=INTGAME_MODE_MAIN;
    now+=1;assert(!covers(0) && !covers(4));
    aim();gone[3]=true;assert(!at(800,320,0,16));mouse_y=600;assert(!covers(0)); /* The pointer was elsewhere. */
    /* A notice clears the panel, the explanation standing on it and the quote, in turn. */
    aim();tactical_has_preview=false;const SDL_FRect notice={740,665,120,40};
    assert(hover_panel_clear(notice)==card.y-46);
    hit_hint_visible=true;hit_hint_rect=(SDL_FRect){500,496,400,60};assert(hover_panel_clear(notice)==450);
    hit_hint_visible=false;tactical_has_preview=true;tactical_quote_rect=(SDL_FRect){600,490,400,60};assert(hover_panel_clear(notice)==444);
    tactical_quote_rect=(SDL_FRect){20,490,400,60};assert(hover_panel_clear(notice)==card.y-46);
    /* The points of a turn stand between the panel and the notice. */
    points_bar=(SDL_FRect){480,card.y-44,640,38};assert(hover_panel_clear(notice)==points_bar.y-46);points_bar=(SDL_FRect){0};
    now+=1000;assert(hover_panel_clear(notice)==665);tactical_quote_rect=(SDL_FRect){600,640,400,60};assert(hover_panel_clear(notice)==594);
    tactical_has_preview=false;

    /* A panel without symbols (a companion, the hero) gives the ground back at once. */
    aim();explained=false;assert(at(800,300,3,16)==3);
    for(int y=310;y<560;y+=10)assert(!at(800,y,0,16));
    assert(!at(800,600,0,16) && !covers(0) && at(800,600,4,16)==4);
    explained=true;

    /* The part chosen in the panel aims at that target only, until the turn or the character changes. */
    const struct ModernHit aimed={.shown=true,.location=2};const SDL_FRect row={500,690,640,30};
    for(int pad=0;pad<2;pad++) {
        aim();assert(at(800,555,0,16)==3);gamepad.active=pad;aim_count=0;draw_combat_aim(&aimed,row);assert(aim_count==4);
        for(int i=0;i<4;i++) {
            assert(aims[i].action==COMBAT_AIM_ACTION+i && aims[i].enabled && aims[i].lit==(i==2));
            assert(aims[i].r.x>=row.x && aims[i].r.x+aims[i].r.w<=row.x+row.w+.1f && (!i || aims[i].r.x>=aims[i-1].r.x+aims[i-1].r.w));
            assert((i && !pad)==(strchr(aims[i].label,'[')!=NULL));
        }
        assert(!strcmp(aims[1].label,pad?"Head":"Head [,]"));
        /* The buttons win over the character they stand on, but not when the panel opened under the pointer. */
        assert(at(800,700,0,16)==3 && covers(3) && combat_panel_held()==3);
        combat_aim_set(combat_panel_held(),1);
        assert(modern_aim_choice(3)==1 && !modern_aim_choice(4) && !modern_aim_choice(0) && modern_hover_target()==3);
        aim();assert(modern_aim_choice(3)==1);
        actor=2;assert(!modern_aim_choice(3));actor=1;round_number++;assert(!modern_aim_choice(3));round_number--;
        turns=false;assert(!modern_aim_choice(3) && !combat_panel_held());turns=true;
        ids[3]=77;assert(!modern_aim_choice(3));ids[3]=3;assert(modern_aim_choice(3)==1);
        combat_aim_clear();assert(!modern_aim_choice(3));
    }
    aim();now+=5000;at(10,10,0,0);assert(at(800,700,5,16)==5 && !covers(5));
    ready=false;aim_count=0;draw_combat_aim(&aimed,row);assert(!aims[0].enabled);ready=true;combat_aim_rect=(SDL_FRect){0};

    /* Every condition: a name, an amount when there is one, and an explanation in two languages. */
    struct ModernHit hit={.shown=true,.chance=0,.aim=50,.armor=6,.actor=1,.count=8,.strength=9,.minimum_strength=13,
        .distance=12,.range=10,.clear_distance=4,.interference=40,.injuries=OCF_BLINDED|OCF_CRIPPLED_ARMS_BOTH};
    const int icons[]={586,588,587,583,585,584,845,846},amounts[]={20,0,40,20,12,80,0,24};
    for(int i=0;i<8;i++){hit.penalties[i].kind=i;hit.penalties[i].icon=icons[i];hit.penalties[i].amount=amounts[i];}
    char text[2048],other[2048];
    for(int k=0;k<8;k++)for(french=false;;french=true) {
        hit_penalty_help(&hit,k,text,sizeof(text));assert(strlen(text)>40);
        snprintf(other,sizeof(other),"%s",hit_penalty_name(k));assert(*other);
        if(french){french=false;break;}
    }
    hit_penalty_help(&hit,MODERN_HIT_STRENGTH,text,sizeof(text));assert(strstr(text,"Strength: 9.") && strstr(text,"needs 13."));
    hit_penalty_help(&hit,MODERN_HIT_RANGE,text,sizeof(text));assert(strstr(text,"12 tiles") && strstr(text,"reaches 10"));
    hit_penalty_help(&hit,MODERN_HIT_DISTANCE,text,sizeof(text));assert(strstr(text,"Beyond 4 (half of: Perception)"));
    hit_penalty_help(&hit,MODERN_HIT_INJURY,text,sizeof(text));assert(!strncmp(text,"Blinded -30. Crippled arm (×2) -50. ",37));
    hit.injuries=OCF_CRIPPLED_ARMS_ONE;hit_penalty_help(&hit,MODERN_HIT_INJURY,text,sizeof(text));assert(!strncmp(text,"Crippled arm -20. The",21));
    hit_penalty_help(&hit,MODERN_HIT_INTERFERENCE,text,sizeof(text));assert(strstr(text,"40% risk") && strstr(text,"Technological weapon"));
    hit.magic_weapon=true;hit_penalty_help(&hit,MODERN_HIT_INTERFERENCE,text,sizeof(text));assert(strstr(text,"Magickal weapon"));
    hit_penalty_help(&hit,MODERN_HIT_LIGHT,text,sizeof(text));hit.dark_sight=true;hit_penalty_help(&hit,MODERN_HIT_LIGHT,other,sizeof(other));assert(strcmp(text,other));
    hit_target_help(&hit,text,sizeof(text));assert(!strcmp(text,"Edwin  ·  To Hit: 0%  ·  Called shot -50  ·  AC -6"));

    /* Each explanation stands above the panel at every text size, in both languages. */
    for(scale=.75f;scale<=1.5f;scale+=.25f)for(int l=0;l<2;l++) {
        french=l;mouse_x=700;
        for(int i=-1;i<8;i++){hit_hint_visible=false;draw_hit_hint(&hit,i,card);assert(hit_hint_visible && box.y>=8 && box.y+box.h<=card.y && box.x>=card.x-.1f && box.x+box.w<=card.x+card.w+.1f);}
    }
}
""")

# --- Clicks and the preview around the panel, with the production event code. ---
modern, combat = read("ui/modern_ui.c"), read("ui/modern_combat.inc")
region = function(modern, "static bool hud_region(float x,float y)")
hint = function(modern, "static void hud_control_hint(const char* label,SDL_FRect anchor,float center_x,float max_width)")
assert hint.index("tip.y=hover_panel_clear(tip);") < hint.index("hud_panel(tip);")
assert quote.index("tactical_quote_rect=(SDL_FRect){0};") < quote.index("return;") < quote.index("draw_combat_cost(p);")
assert "tactical_quote_rect=(SDL_FRect){x,y,w,h};" in cost
assert "hover_panel_covers" not in function(modern, "static bool hud_fixed_region(float x,float y)")
handler = function(modern, "static bool handle_ui_event(SDL_Event* event)")
buttons = handler[handler.index("    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {\n        mouse_x="):]
buttons = buttons[:buttons.index("\n    }\n") + 7]
gate = function(modern, "static bool handle_event(SDL_Event* event)")
assert gate.index("handle_ui_event(event)") < gate.index("world_button_press(event, consumed);")
assert "if(hud_region(x*canvas_w,y*canvas_h))return true;" in function(modern, "static bool world_zoom_event(SDL_Event* event)")
assert "|| tactical_preview_over_hud())return;" in quote
compile_and_run("clicks on and around the panel", prelude + r"""
typedef unsigned Uint32;
enum { SDL_EVENT_MOUSE_BUTTON_DOWN=1, SDL_EVENT_MOUSE_BUTTON_UP, SDL_BUTTON_LEFT=1, SDL_BUTTON_MIDDLE, SDL_BUTTON_RIGHT,
    TIG_BUTTON_STATE_PRESSED=0, TIG_BUTTON_STATE_RELEASED };
#define SDL_BUTTON_MASK(b) (1u<<((b)-1))
typedef struct { int type; struct { float x,y; bool down; int button; } button; } SDL_Event;
static float mouse_x,mouse_y,canvas_w=1600,canvas_h=900; static int ww=1600,wh=900;
static bool menu,journal,hud=true,hud_hidden,bar,panel,click_captured,locked,portrait;
static Uint32 world_buttons,hud_buttons;
static int pressed_action=-1,pressed_button,pending_action=-1,button=-1; static int64_t tactical_pressed_actor;
static int maintained_pressed_id,maintained_page,maintained_count,maintained_ids[5]; static int64_t maintained_pressed_actor,maintained_actor;
static bool hud_fixed_region(float x,float y){(void)x;(void)y;return bar;}
static bool hover_panel_covers(float x,float y){(void)x;(void)y;return panel;}
static bool pad_target_locked(void){return locked;}
static struct {bool active;} gamepad;static bool modern_gamepad_pointer_parked(void){return gamepad.active;}
static int64_t modern_portrait_target(void){return portrait;}
static int64_t combat_panel_held(void){return 0;}
static int64_t tactical_aimed;
static bool portrait_target_press(int which,int action){(void)action;return which==SDL_BUTTON_LEFT;}
static int64_t combat_input_actor(void){return 1;}
static bool tactical_active(void){return true;}
static int hit(float x,float y){(void)x;(void)y;return button;}
static int hotbar_offset(void){return 0;}
static void menu_button_sound(int a,int s){(void)a;(void)s;}
static int64_t modern_combat_subject(void){return portrait?portrait:tactical_aimed;}
""" + region + function(combat, "static bool tactical_preview_over_hud(void)")
    + function(modern, "static void world_button_press(const SDL_Event* event,bool consumed)") + r"""
static bool handle(SDL_Event* event)
{
""" + buttons + r"""
    return false;
}
/* True when the game world receives the event. */
static bool world(int button,bool down)
{
    SDL_Event event={down?SDL_EVENT_MOUSE_BUTTON_DOWN:SDL_EVENT_MOUSE_BUTTON_UP,{800,600,down,button}};
    bool consumed=handle(&event);world_button_press(&event,consumed);return !consumed;
}
int main(void)
{
    for(int b=SDL_BUTTON_LEFT;b<=SDL_BUTTON_RIGHT;b++) {
        /* The whole click is swallowed, wherever it is released, and gives no order. */
        panel=true;assert(!world(b,true) && !world(b,false));
        assert(!world(b,true));panel=false;assert(!world(b,false));
        /* A press in the world gets its release, over the panel too. */
        assert(world(b,true) && world(b,false));
        assert(world(b,true));panel=true;assert(world(b,false));panel=false;
        assert(pending_action==-1 && !click_captured && !world_buttons && !hud_buttons);
    }
    /* Two buttons at once keep their own owners, in either order. */
    for(int first=0;first<2;first++) {
        assert(world(SDL_BUTTON_LEFT,true));panel=true;assert(!world(SDL_BUTTON_RIGHT,true));panel=false;
        for(int i=0;i<2;i++){int b=(i==first)?SDL_BUTTON_LEFT:SDL_BUTTON_RIGHT;assert(world(b,false)==(b==SDL_BUTTON_LEFT));}
        panel=true;assert(!world(SDL_BUTTON_LEFT,true) && !world(SDL_BUTTON_RIGHT,true));panel=false;
        assert(!world(first?SDL_BUTTON_LEFT:SDL_BUTTON_RIGHT,false) && !world(first?SDL_BUTTON_RIGHT:SDL_BUTTON_LEFT,false));
    }
    /* Buttons of the bar still act. */
    bar=true;button=1100;assert(!world(SDL_BUTTON_LEFT,true) && !world(SDL_BUTTON_LEFT,false) && pending_action==1100);bar=false;button=-1;
    /* No movement or attack is quoted under the panel; explicit targets are. */
    assert(!tactical_preview_over_hud());panel=true;assert(tactical_preview_over_hud());
    locked=true;assert(!tactical_preview_over_hud());locked=false;portrait=true;assert(!tactical_preview_over_hud());
    hud_hidden=true;assert(!hud_region(1,1));
    /* The bar keeps the active character unless the description is drawn there. */
}
""")
