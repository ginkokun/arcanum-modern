#!/usr/bin/env python3
"""Exercise resolved attack reporting. test_combat_log_panel.py covers the history."""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / 'source/src'
def function(file, name):
    source = (root / file).read_text()
    match = re.search(r'^(?:static )?(?:void|bool) ' + name + r'\([^;]*?\)\n\{', source, re.M)
    assert match, name
    return source[match.start():source.index('\n}', match.end()) + 2] + '\n'

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define CF_HIT 1
#define CF_CRITICAL 2
#define MES_FILE_HANDLE_INVALID -1
typedef int mes_file_handle_t;
typedef struct {int num;const char* str;} MesFileEntry;
typedef struct {unsigned flags;int64_t attacker_obj,target_obj;} CombatContext;
static int combat_mes_file=1, events,loads,unloads;
static bool active=true;
static int expected_penalty;
static char output[2048];
static bool realtime;
static bool combat_turn_based_is_active(void){return active;}
static bool combat_realtime_active(void){return realtime;}
static bool mes_load(const char* path,int* file){assert(!strcmp(path,"mes\\skill_ui.mes"));*file=2;loads++;return true;}
static void mes_unload(int file){assert(file==2);unloads++;}
static void mes_get_msg(int file,MesFileEntry* e){
    if(file==2)e->str=e->num==500?"native success":"native failure";
    else e->str=e->num==11?"native dodge":e->num==12?"native critical hit":"native critical miss";
}
static const char* modern_intgame_text(int id){return id==20?"native chance":"native armor";}
static int object_get_ac(int64_t target,bool ignored){assert(target==9);(void)ignored;return 20;}
static void modern_combat_event(int64_t actor,int64_t target,const char* raw){assert(actor==7&&target==9);snprintf(output,sizeof(output),"%s",raw);events++;}
static void combat_diagnostic_event(const char* event,const CombatContext* combat,const char* detail,const void* a,const void* t){
 assert(!strcmp(event,"attack")&&combat&&strstr(detail,"chance="));assert(!a&&!t);
 assert(strstr(detail,expected_penalty ? "aptitude_penalty=100" : "aptitude_penalty=0"));
}
'''
code += function('game/combat.c', 'combat_report_attack')
code += r'''
int main(void){
    CombatContext attack={0,7,9};
    combat_report_attack(&attack,35,72,10,0,0,false,0);
    assert(strstr(output,"native failure")&&strstr(output,"35% (72 > 35)")&&strstr(output,"native armor 20 (-10)"));
    attack.flags=CF_HIT;
    combat_report_attack(&attack,75,44,0,10,87,false,0);
    assert(strstr(output,"native success")&&strstr(output,"75% (44 <= 75)")&&strstr(output,"87 > 10"));
    attack.flags=0;
    combat_report_attack(&attack,75,44,0,60,12,true,0);
    assert(strstr(output,"native dodge")&&strstr(output,"12 <= 60"));
    attack.flags=CF_HIT|CF_CRITICAL;
    combat_report_attack(&attack,75,44,0,0,0,false,0);
    assert(strstr(output,"native critical hit"));
    attack.flags=CF_CRITICAL;
    expected_penalty=100;
    combat_report_attack(&attack,0,0,0,0,0,false,100);
    expected_penalty=0;
    assert(!strcmp(output,"native critical miss"));
    attack.flags=0;
    combat_report_attack(&attack,-100,99,0,0,0,false,0);
    assert(strstr(output,"0% (99 > -100)"));
    assert(loads==unloads&&events==6);
    active=false;combat_report_attack(&attack,0,0,0,0,0,false,0);assert(events==6);
    realtime=true;combat_report_attack(&attack,75,44,0,0,0,false,0);assert(events==7);
    puts("PASS: actual attack result, chance/roll, armor, dodge, critical/fumble in both modes");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-feedback-') as directory:
    path=Path(directory)
    (path/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra',str(path/'test.c'),'-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)

combat=(root/'game/combat.c').read_text()
attack=combat.split('int sub_4B3170(CombatContext* combat)')[1].split('\n// 0x')[0]
assert attack.count('combat_report_attack(')==1
assert attack.index('combat_report_attack(')<attack.index('combat_process_crit_miss(')
assert 'result_roll' in attack and 'result_chance' in attack
assert 'random_between' not in function('game/combat.c','combat_report_attack')
skill=(root/'game/skill.c').read_text()
assert 'skill_invocation->result_roll = rnd_difficulty_roll;' in skill
assert 'skill_invocation->result_chance = effectiveness - difficulty;' in skill
preview=(root/'ui/intgame.c').read_text().split('bool modern_combat_preview(')[1]
assert 'modern_combat_rejected(' not in preview
print('PASS: reporting uses existing rolls, precedes fumble retargeting and never emits from hover previews')

anim=(root/'game/anim.c').read_text()
for name in ['sub_426560','anim_preview_path']:
    assert 'modern_combat_rejected' not in function('game/anim.c',name)
assert 'modern_combat_rejected' in function('game/anim.c','sub_426040')
print('PASS: path rejection comes from execution after retry, never shared path queries')
