#!/usr/bin/env python3
"""Quickslot labels use actual objects, identified names and localized actions."""
from pathlib import Path
import os, re, shlex, subprocess, tempfile
root=Path(__file__).resolve().parents[1]
s=(root/'source/src/ui/modern_ui.c').read_text()
a=s.rindex('static void quickslot_hint(');body=s[a:s.index('\n}',a)+2]
def definition(source,name):
 a=source.index(name);return source[a:source.index('\n}',a)+2]
action_hint=definition(s,'static void action_binding_hint(')
wheel=(root/'source/src/ui/modern_gamepad_wheel.inc').read_text()
bank_hint=definition(wheel,'static const char* pad_quickslot_bank_prompt(')
pad=(root/'source/src/ui/modern_gamepad_ui.inc').read_text()
assert 'quickslot_hint(slot,hint,sizeof(hint),!gamepad.active)' in s
assert 'action_binding_hint(binding,!gamepad.active,hint,sizeof(hint))' in s
assert 'pad_format_prompt(line, sizeof(line), pad_quickslot_bank_prompt(offset))' in wheel and 'offset?"Alt + "' not in wheel
assert re.search(r'tr\("Raccourcis",\s*"Quick slots"\)',pad) and '"LB / LB + LT"' in pad and 'Alt bar' not in pad+wheel

code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#define SPELL_COUNT 80
enum {HOTKEY_NONE,HOTKEY_ITEM,HOTKEY_SKILL,HOTKEY_SPELL,HOTKEY_ITEM_SPELL};
typedef struct {int type,data;struct {int64_t obj;} item_obj;int count;} Hotkey;
static int modern_hotkey_stock_description(int slot){return slot==0?12:-1;}
static const char* description_get(int id){assert(id==12);return "Potion épuisée";}
static Hotkey slots[20];
static bool french=true;
static const char* tr(const char* fr,const char* en){return french?fr:en;}
static const char* rebound="I";
static const char* key_label(int i){assert(i==3);return tr("Inventaire","Inventory");}
static const char* key_name(int i){assert(i==3);return rebound;}
static Hotkey* modern_hotkey_get(int n){return &slots[n];}
static bool obj_handle_is_valid(int64_t o){return o==1||o==2;}
static int64_t combat_input_actor(void){return 42;}
static void object_examine(int64_t o,int64_t pc,char* name){assert(pc==42);strcpy(name,o==1?"Potion identifiée":"Potion inconnue");}
static const char* spell_name(int n){assert(n>=0&&n<80);return "Soin léger";}
static const char* sub_57A700(int n){assert(n>=0&&n<4);return "Discrétion";}
static const char* game_text(const char* s){return s;}
static void SDL_strlcpy(char* d,const char* s,size_t n){snprintf(d,n,"%s",s);}
static void SDL_strlcat(char* d,const char* s,size_t n){size_t k=strlen(d);if(k<n)snprintf(d+k,n-k,"%s",s);}
'''+body+'\n'+action_hint+'\n'+bank_hint+r'''
int main(void){
 char hint[4096];quickslot_hint(-1,hint,sizeof(hint),true);assert(!*hint);
 quickslot_hint(0,hint,sizeof(hint),true);assert(!*hint);
 slots[0]=(Hotkey){.type=HOTKEY_ITEM,.item_obj={1}};quickslot_hint(0,hint,sizeof(hint),true);assert(!strcmp(hint,"[1] Potion identifiée"));
 slots[0].item_obj.obj=2;quickslot_hint(0,hint,sizeof(hint),true);assert(strstr(hint,"inconnue"));
 slots[0].item_obj.obj=3;quickslot_hint(0,hint,sizeof(hint),true);assert(!*hint);
 slots[0].item_obj.obj=0;quickslot_hint(0,hint,sizeof(hint),true);assert(!strcmp(hint,"[1] Potion épuisée"));
 slots[9]=(Hotkey){.type=HOTKEY_SPELL,.data=2};quickslot_hint(9,hint,sizeof(hint),true);assert(!strcmp(hint,"[0] Soin léger"));
 slots[9].data=80;quickslot_hint(9,hint,sizeof(hint),true);assert(!*hint);
 slots[9]=(Hotkey){.type=HOTKEY_SKILL,.data=0};quickslot_hint(9,hint,sizeof(hint),true);assert(strstr(hint,"Discrétion"));
 slots[9]=(Hotkey){.type=HOTKEY_ITEM_SPELL,.data=2,.item_obj={1}};quickslot_hint(9,hint,sizeof(hint),true);assert(strstr(hint,"Potion identifiée")&&strstr(hint,"Soin léger"));
 slots[10]=slots[9];quickslot_hint(10,hint,sizeof(hint),false);assert(!strcmp(hint,"Potion identifiée · Soin léger"));
 quickslot_hint(10,hint,sizeof(hint),true);assert(!strcmp(hint,"[Maj + 1] Potion identifiée · Soin léger"));
 /* Mouse/keyboard shows actual rebound chord; controller focus names
    the existing action without claiming a keyboard shortcut. */
 action_binding_hint(-1,true,hint,sizeof(hint));assert(!*hint);
 action_binding_hint(3,true,hint,sizeof(hint));assert(!strcmp(hint,"Inventaire [I]"));
 rebound="Shift + K";action_binding_hint(3,true,hint,sizeof(hint));assert(!strcmp(hint,"Inventaire [Shift + K]"));
 action_binding_hint(3,false,hint,sizeof(hint));assert(!strcmp(hint,"Inventaire"));
 french=false;action_binding_hint(3,true,hint,sizeof(hint));assert(!strcmp(hint,"Inventory [Shift + K]"));
 action_binding_hint(3,false,hint,sizeof(hint));assert(!strcmp(hint,"Inventory"));
 quickslot_hint(10,hint,sizeof(hint),true);assert(!strncmp(hint,"[Shift + 1]",11));
 quickslot_hint(10,hint,sizeof(hint),false);assert(!strcmp(hint,"Potion identifiée · Soin léger"));
 assert(!strcmp(pad_quickslot_bank_prompt(0),"1/2 · LT")&&!strcmp(pad_quickslot_bank_prompt(10),"2/2 · LT"));
 puts("PASS: existing keyboard/gamepad input-specific hints, bank labels, localized names and rebound action");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-hints-') as folder:
 p=Path(folder);(p/'test.c').write_text(code)
 subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
