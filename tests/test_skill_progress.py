"""Exercise the sheet's purchase preview, confirmation and refund with real skill caps."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

src = Path(__file__).resolve().parents[1] / "source/src"
engine = (src / "game/skill.c").read_text()
header = (src / "game/skill.h").read_text()
ui = (src / "ui/skill_ui.c").read_text()
sheet = (src / "ui/modern_sheet.inc").read_text()


def block(text, start, end="\n}"):
    pos = text.index(start)
    return text[pos:text.index(end, pos) + len(end)] + "\n"


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t Uint64;
''' + block(header, "typedef enum BasicSkill", "#define GET_TECH_SKILL(sk) ((sk) - BASIC_SKILL_COUNT)") + block(
    header, "typedef struct SkillProgress", "} SkillProgress;") + r'''
enum { OBJ_HANDLE_NULL, STAT_INTELLIGENCE, STAT_UNSPENT_POINTS, STAT_TECH_POINTS };
static int stats[4],field[SKILL_COUNT],bonus[SKILL_COUNT],writes;
static int64_t actor=1;
static Uint64 now;
static char message_text[8];
static int sheet_detail_category,sheet_detail_index,sheet_degree,description_scroll;
static int sheet_skills[SKILL_COUNT]={[SKILL_HEAL]=BASIC_SKILL_HEAL,[SKILL_REPAIR]=TECH_SKILL_REPAIR};
#define obj_type_is_critter(t) true
#define obj_arrayfield_int32_get(o,f,i) field[i]
#define obj_arrayfield_int32_set(o,f,i,v) (writes++,field[i]=(v))
#define stat_level_get(o,s) stats[s]
#define stat_base_get(o,s) stats[s]
#define stat_base_set(o,s,v) (stats[s]=(v))
#define modern_native_firearms_floor(o,w,s) ((void)(w),0)
#define critter_is_monstrous(o) false
#define effect_adjust_basic_skill_level(o,s,v) ((v)+bonus[s])
#define effect_adjust_tech_skill_level(o,s,v) ((v)+bonus[BASIC_SKILL_COUNT+s])
#define basic_skill_stat(s) STAT_INTELLIGENCE
#define tech_skill_stat(s) STAT_INTELLIGENCE
#define charedit_is_created() true
#define player_is_local_pc_obj(o) ((o)==actor)
#define charedit_refresh() ((void)0)
#define intgame_message_window_clear() ((void)0)
#define charedit_error_skill_at_min() ((void)0)
#define charedit_error_skill_is_zero() ((void)0)
#define charedit_error_skill_at_max() ((void)0)
#define charedit_error_not_enough_stat(s) ((void)0)
#define charedit_error_not_enough_character_points() ((void)0)
#define modern_charedit_object() actor
#define modern_charedit_editable() true
#define SDL_GetTicks() now
#define tr(fr,en) en
#define game_text(t) t
#define stat_name(s) "Intelligence"
'''
code += block(engine, "static int max_skill_level_tbl[", "};")
code += block(engine, "int max_skill_for_stat_level(int stat_level)\n{")
code += block(engine, "static int skill_rank(")
for kind in ("basic", "tech"):
    for name in ("points_get", "points_set", "base", "min_stat_level_required", "cost_inc", "cost_dec"):
        code += block(engine, "int " + kind + "_skill_" + name + "(")
for name in ("basic_skill_level", "tech_skill_level_for_weapon", "tech_skill_level"):
    code += block(engine, "int " + name + "(")
code += block(engine, "SkillProgress skill_progress(")
code += block(ui, "void skill_ui_inc_skill(") + block(ui, "void skill_ui_dec_skill(")
code += r'''
static void modern_charedit_adjust(int category,int index,int direction) {
    assert(category==1);
    if(direction>0)skill_ui_inc_skill(actor,index);
    else skill_ui_dec_skill(actor,index);
}
'''
code += sheet[sheet.index("typedef struct SheetDetail {"):sheet.index("/* Keep the description while")]
code += sheet[sheet.index("static SkillProgress sheet_progress("):sheet.index("/* What a skill, a degree or a spell asks")]
code += r'''
static void buy(int sk) {sheet_adjust_selected(1,sk,1);}
static void refund(int sk) {sheet_adjust_selected(1,sk,-1);}
static void display(int sk) {
    char text[1024];
    sheet_skill_detail(actor,sk,"Skill","Description",text,sizeof(text));
    assert(strstr(text,"No immediate gain.") && strstr(text,"Gain +0"));
}
int main(void) {
    for(int k=0;k<2;k++){
        int sk=k?SKILL_REPAIR:SKILL_HEAL;
        int id=k?TECH_SKILL_REPAIR:BASIC_SKILL_HEAL;
        int *cp=&stats[STAT_UNSPENT_POINTS], *in=&stats[STAT_INTELLIGENCE];
        *cp=2; *in=17; field[id]=64+4; bonus[sk]=2; writes=0;
        SkillProgress p=sheet_progress(actor,sk);
        assert(p.rank==18 && p.points==4 && p.modifier==2 && p.required==18 && p.gain==2 && !writes);
        buy(sk);assert(!sheet_warning.obj && !writes && *cp==2);
        *in=18;buy(sk);p=sheet_progress(actor,sk);
        assert(p.rank==20 && p.modifier==2 && !p.required && field[id]==69 && *cp==1);
        buy(sk);assert(*cp==1 && !sheet_warning.obj);
        refund(sk);assert(field[id]==68 && *cp==2);
        bonus[sk]=4;
        buy(sk);buy(sk);assert(field[id]==68 && *cp==2); /* No frame yet. */
        display(sk);sheet_select_detail(0,6);assert(!sheet_warning.obj && *cp==2);
        buy(sk);display(sk);now+=9000;buy(sk);assert(*cp==2);
        display(sk);actor++;buy(sk);assert(*cp==2);
        display(sk);buy(sk);assert(*cp==1 && field[id]==69 && !sheet_warning.obj);
        refund(sk);assert(*cp==2 && field[id]==68 && sheet_progress(actor,sk).rank==20);
        buy(sk);display(sk);buy(sk);bonus[sk]=0;
        assert(sheet_progress(actor,sk).rank==20 && *cp==1);
        refund(sk);bonus[sk]=-2;p=sheet_progress(actor,sk);
        assert(p.rank==14 && p.modifier==-2 && p.gain==4);
        buy(sk);assert(sheet_progress(actor,sk).rank==18 && *cp==1);
        refund(sk);*cp=0;bonus[sk]=4;buy(sk);assert(!sheet_warning.obj && field[id]==68);
        *in=17;p=sheet_progress(actor,sk);assert(p.rank==19 && p.gain==0);
        field[id]=64;*in=6;bonus[sk]=0;
        const int req[]={6,9,12,15,18};
        for(int i=0;i<5;i++){field[id]=64+i;assert(sheet_progress(actor,sk).required==req[i]);}
    }
    puts("PASS: skill previews, thresholds, modifiers, confirmation, purchases and refunds");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "skill-progress"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Werror",
                    "-x", "c", "-", "-o", exe], input=code, text=True, check=True)
    subprocess.run([exe], timeout=5, check=True)
