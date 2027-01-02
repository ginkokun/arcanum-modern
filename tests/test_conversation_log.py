#!/usr/bin/env python3
"""Every line said to the player and every chosen answer reaches the log once."""
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

src = Path(__file__).resolve().parents[1] / 'source/src'
ui = (src / 'ui/dialog_ui.c').read_text()
tb = (src / 'ui/tb_ui.c').read_text()


def function(text, name):
    found = re.findall(rf'(?ms)^[^;{{}}\n]*\b{re.escape(name)}\([^;{{}}]*\)\n\{{\n.*?^\}}', text)
    assert len(found) == 1, (name, len(found))
    return found[0] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define TIG_MAX_PATH 260
#define DIALOG_CLASSIC_TEXT_CAPACITY 1000
#define DIALOG_MODERN_TEXT_CAPACITY 8192
enum {HERO=1,GUARD,COMPANION,REMOTE};
enum {TB_TYPE_WHITE,TB_TYPE_GREEN,TB_EXPIRE_DEFAULT,TB_EXPIRE_NEVER,AI_SPEAK_OK=0,INTGAME_MODE_MAIN=0,INTGAME_MODE_DIALOG,
    OBJ_F_TYPE,OBJ_TYPE_PC,OBJ_TYPE_NPC,SAP_DIALOG,INVEN_UI_MODE_BARTER,INVEN_UI_MODE_NPC_REPAIR,CHAREDIT_MODE_PASSIVE};
typedef struct {int unused;} TigMessage;
typedef int tig_sound_handle_t;
typedef struct {
    int dlg;int64_t pc_obj,npc_obj;int num,script_num,field_17E8,field_17EC,num_options,speech_id;
    char reply[DIALOG_CLASSIC_TEXT_CAPACITY],options[5][DIALOG_CLASSIC_TEXT_CAPACITY];
} DialogState;
static size_t SDL_strlcpy(char* d,const char* s,size_t n){return (size_t)snprintf(d,n,"%s",s);}

/* The log: "=" for a new conversation, then who, how and what. */
static char heard[4096];
static void modern_conversation_begin(void){strcat(heard,"=");}
static void modern_conversation_line(int64_t speaker,const char* raw,const char* full,bool answer)
{sprintf(heard+strlen(heard),"[%d%s%s]",(int)speaker,answer?"> ":": ",full?full:raw);}
static void expect(const char* text){if(strcmp(heard,text)){printf("got  %s\nwant %s\n",heard,text);assert(false);}heard[0]=0;}

static int mode,next_mode,script_result,surrendered;
static int64_t speaker;
static const char* next_reply;
static void (*script)(void);
#define player_is_local_pc_obj(o) ((o)==HERO)
#define player_get_local_pc_obj() HERO
#define modern_party_selected() COMPANION
static void dialog_speaker_set(int64_t obj,int64_t npc){(void)npc;speaker=obj;}
static int64_t dialog_speaker_get(int64_t pc){return speaker?speaker:pc;}
#define critter_is_dead(o) false
#define critter_is_unconscious(o) false
#define critter_is_concealed(o) false
#define critter_set_concealed(o,c) ((void)0)
#define ai_can_speak(n,p,x) AI_SPEAK_OK
#define combat_critter_is_combat_mode_active(o) false
#define combat_can_exit_combat_mode(o) true
#define combat_critter_deactivate_combat_mode(o) ((void)0)
#define intgame_mode_get() mode
static bool intgame_dialog_begin(bool (*f)(TigMessage*)){(void)f;mode=INTGAME_MODE_DIALOG;return true;}
#define intgame_dialog_end() (mode=INTGAME_MODE_MAIN)
#define intgame_is_compact_interface() true
#define sub_57CD60(p,n,s) ((void)(s))
#define intgame_examine_object(p,n,s) ((void)0)
#define object_hover_obj_set(n) ((void)0)
#define intgame_dialog_clear() ((void)0)
#define intgame_dialog_set_option(i,s) ((void)0)
#define script_name_build_dlg_name(n,p,s) ((n)==1 && snprintf(p,s,"test")>0)
static bool dialog_load(const char* path,int* dlg){(void)path;*dlg=1;return true;}
#define sub_413280(s) ((void)0)
#define sub_424070(o,a,b,c) ((void)0)
#define anim_goal_rotate(o,r) ((void)0)
#define object_rot(a,b) 0
#define tb_expire_in(o,e) ((void)0)
#define tb_remove(o) ((void)0)
#define dialog_ui_speech_stop() ((void)0)
#define dialog_ui_npc_say(npc,pc,type,expiry,text,speech) ((void)(type),(void)(speech))
#define dialog_ui_pc_say(...) ((void)0)
#define charedit_open(...) ((void)0)
#define wmap_ui_open() ((void)0)
#define schematic_ui_toggle(...) ((void)0)
#define ui_show_inven_npc_identify(...) ((void)0)
#define inven_ui_open(...) (mode=9)
#define obj_field_int32_get(o,f) ((o)==HERO?OBJ_TYPE_PC:OBJ_TYPE_NPC)
#define ai_surrendered(n,o) (*(o)=HERO,surrendered)
#define critter_party_same(a,b) true
#define ai_flee(a,b) ((void)0)
static void sub_4132A0(int64_t npc,int64_t pc,char* text){(void)npc;(void)pc;strcpy(text,"Good day.");}
static int object_script_execute(int64_t pc,int64_t npc,int64_t extra,int point,int line)
{(void)pc;(void)npc;(void)extra;(void)point;(void)line;if(script)script();return script_result;}
'''
code += ui[ui.index('#define MAX_ENTRIES'):ui.index('// 0x567330')].replace('static void dialog_ui_speech_stop(void);\n', '')
code += ui[ui.index('/* Depth of calls that answer'):ui.index('// 0x', ui.index('static void dialog_ui_log_reply('))]
code = re.sub(r'(?m)^static void dialog_ui_(?:npc_say|pc_say|speech_start)\([^\n]*;\n', '', code)
code += r'''
static bool dialog_ui_message_filter(TigMessage* m){(void)m;return true;}
static DialogUiEntry* sub_567420(int64_t obj){return &stru_66DAB8[obj==HERO?0:1];}
static bool dialog_ui_release_file(DialogUiEntry* entry){bool owned=entry->owns_dialog;entry->owns_dialog=false;return owned;}
static bool dialog_ui_is_local_pc_in_dialog(void){return dialog_ui_local_pc_dialog_active;}
/* The dialogue engine writes the next page through these. */
static void page(DialogState* s)
{
    strcpy(s->reply,next_reply);dialog_ui_text_written(s,0);
    strcpy(s->options[0],"Yes.");strcpy(s->options[1],"No.");
    dialog_ui_text_written(s,1);dialog_ui_text_written(s,2);
    s->num_options=2;s->field_17E8=next_mode;
}
static bool sub_412FD0(DialogState* s){page(s);return true;}
static void sub_413130(DialogState* s,int option)
{(void)option;if(next_mode==0 || next_mode==4)page(s);else s->field_17E8=next_mode;}
void dialog_ui_start_dialog(int64_t,int64_t,int,int,int);
void dialog_ui_end_dialog(int64_t,int);
void dialog_ui_float_line(int64_t,int64_t,const char*,int);
void sub_5681C0(int64_t,int64_t);
'''
for name in ('dialog_ui_start_dialog', 'dialog_ui_close', 'dialog_ui_end_dialog', 'dialog_ui_notify_dialog_started',
             'dialog_ui_process_option', 'sub_5681C0', 'dialog_ui_float_line', 'dialog_ui_execute_script', 'dialog_ui_display'):
    code += function(ui, name)
code += function(tb, 'sub_57CC70')
code += r'''
static void opens(void){dialog_ui_start_dialog(HERO,GUARD,1,0,0);}
static void floats(void){dialog_ui_float_line(GUARD,HERO,"Not now.",-1);}
int main(void)
{
    for(int i=0;i<MAX_ENTRIES;i++)stru_66DAB8[i].slot=i;
    dialog_ui_ready=true;
    DialogUiEntry* entry=sub_567420(HERO);

    /* Clicking someone whose script opens a dialogue: one conversation, one line. */
    script=opens;next_reply="Halt!";next_mode=0;
    sub_57CC70(HERO,GUARD);expect("=[2: Halt!]");
    /* Showing the same page again adds nothing; the same words said again do. */
    dialog_ui_display(entry);dialog_ui_display(entry);expect("");
    dialog_ui_process_option(entry,1);expect("[1> No.][2: Halt!]");
    /* The full Modern text replaces the shortened one, for lines and answers. */
    next_reply="Short";page(&entry->state);
    dialog_ui_publish_text(&entry->state,0,"The whole reply");dialog_ui_publish_text(&entry->state,1,"The whole answer");
    dialog_ui_display(entry);next_reply="Go on.";
    dialog_ui_process_option(entry,0);expect("[2: The whole reply][1> The whole answer][2: Go on.]");
    /* Trading suspends the dialogue; coming back repeats nothing. */
    next_mode=3;dialog_ui_process_option(entry,0);expect("[1> Yes.]");
    mode=INTGAME_MODE_MAIN;dialog_ui_notify_dialog_started(HERO);expect("");
    /* An answer that runs a script which continues the same conversation. */
    mode=INTGAME_MODE_MAIN;dialog_ui_talking=0;next_mode=1;script=NULL;
    dialog_ui_process_option(entry,0);expect("[1> Yes.]");
    next_mode=0;next_reply="One more thing.";opens();expect("=[2: One more thing.]");
    script=opens;entry->state.field_17E8=1;
    dialog_ui_close(HERO,true);dialog_ui_execute_script(entry,0);expect("[2: One more thing.]");
    script=floats;dialog_ui_execute_script(entry,0);expect("[2: Not now.]");
    /* A last reply without answers closes the dialogue and is kept. */
    next_mode=4;next_reply="Farewell.";
    dialog_ui_process_option(entry,0);expect("[1> Yes.][2: Farewell.]");
    assert(mode==INTGAME_MODE_MAIN && !dialog_ui_talking);
    opens();expect("=[2: Farewell.]");

    /* Answers without a dialogue: a floating line or the usual greeting. */
    script=floats;script_result=0;sub_57CC70(HERO,GUARD);expect("=[2: Not now.]");
    script=NULL;script_result=1;sub_57CC70(HERO,GUARD);expect("=[2: Good day.]");
    surrendered=1;sub_57CC70(HERO,GUARD);expect("=");surrendered=0;
    dialog_ui_start_dialog(HERO,GUARD,0,0,0);expect("=[2: Good day.]");
    /* Lines nobody asked for stay out. */
    floats();expect("");

    /* The companion who talks is the one who answers. */
    script=opens;script_result=0;next_mode=0;next_reply="And you?";
    sub_57CC70(COMPANION,GUARD);dialog_ui_process_option(entry,0);expect("=[2: And you?][3> Yes.][2: And you?]");
    dialog_ui_end_dialog(HERO,0);

    /* Other players' conversations are not shown here. */
    dialog_ui_start_dialog(REMOTE,GUARD,1,0,0);dialog_ui_process_option(sub_567420(REMOTE),0);
    sub_5681C0(REMOTE,GUARD);
    assert(!strchr(heard,'['));
    puts("PASS: replies, answers, last words, greetings and script lines are logged once, chatter is not");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-conversation-log-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-function', '-Wno-unused-variable', '-Wno-format-truncation',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
