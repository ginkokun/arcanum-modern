#!/usr/bin/env python3
"""Exercise persisted bindings and character-separated notes using production C."""
from pathlib import Path
import os, shlex, subprocess, tempfile
root=Path(__file__).resolve().parents[1]/'source/src/ui'
keys=(root/'modern_keys.inc').read_text()
notes=(root/'modern_notebook.inc').read_text()
pad=(root/'modern_gamepad_ui.inc').read_text()
companions=(root.parent/'game/modern_companions.inc').read_text()
def function(source,name):
    start=source.index('static ',source.rfind('\n',0,source.index(name+'('))+1)
    end=source.index('\n}',source.index('{',start))+2
    return source[start:end]
prelude=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sys/stat.h>
#define OID_STR_LEN 100
enum {SDL_BUTTON_MIDDLE=2,SDL_BUTTON_X1=4,SDL_BUTTON_X2=5};
typedef uint64_t Uint64;
typedef struct ModernMap { int mode,map,townmap; } ModernMap;
static Uint64 SDL_GetTicks(void){return 0;}
#define SDL_isalnum(c) isalnum((unsigned char)(c))
static void SDL_strlcpy(char* dst,const char* src,size_t size){snprintf(dst,size,"%s",src);}
static const char* tr(const char* fr,const char* en){(void)en;return fr;}
static const char* key_label(int i){(void)i;return "Other action";}
static bool SDL_RenamePath(const char* a,const char* b){return rename(a,b)==0;}
static bool dirty;
static int64_t pc=1;
static int64_t player_get_local_pc_obj(void){return pc;}
static bool obj_handle_is_valid(int64_t o){return o>0;}
static int64_t obj_get_id(int64_t o){return o;}
static void objid_id_to_str(char* s,int64_t id){sprintf(s,"PC:%ld",(long)id);}
'''
prelude+='enum {'+','.join('SDL_SCANCODE_'+chr(65+i)+'='+str(i+4) for i in range(26))+',SDL_SCANCODE_SPACE=44,SDL_SCANCODE_RIGHT=79,SDL_SCANCODE_LEFT=80,SDL_SCANCODE_DOWN=81,SDL_SCANCODE_UP=82};\n'
prelude+=r"""
typedef int SDL_Keycode;
enum {SDL_KMOD_NONE=0,SDLK_A=97,SDLK_Z=122};
static bool azerty;
static int SDL_GetScancodeFromKey(int key,void* mods){
 (void)mods;
 if(azerty){if(key=='m')return 51;if(key=='a')key='q';else if(key=='q')key='a';else if(key=='z')key='w';else if(key=='w')key='z';}
 return key-'a'+SDL_SCANCODE_A;
}
static SDL_Keycode SDL_GetKeyFromScancode(int key,int mods,bool event){(void)mods;(void)event;return azerty&&key==51?'m':key>=4&&key<=29?key-4+'a':0;}
"""
code=prelude+keys[keys.index('enum {KB_'):keys.index('static const char* tr(')]
code+='\n'.join(function(keys,n) for n in ['key_default','key_reset_defaults','key_save','key_allowed','key_load','key_assign'])
code+=notes[notes.index('typedef struct JournalMark'):notes.index('static void notebook_action')]
code+=r'''
struct { bool enabled, rumble; int deadzone, cursor_speed; } gamepad;
#define SDL_clamp(v,lo,hi) ((v)<(lo)?(lo):(v)>(hi)?(hi):(v))
static bool pad_read_unavailable;
static char* preference_fgets(char* line,int length,FILE* stream){
    return pad_read_unavailable?NULL:fgets(line,length,stream);
}
#define fgets preference_fgets
'''
code+=function(pad,'pad_save')+'\n'+function(pad,'pad_load')
code+=r'''
#undef fgets
typedef FILE TigFile;
enum {OID_TYPE_GUID=2,OID_TYPE_P=3,OBJ_HANDLE_NULL=0};
enum {COMPANION_PRESENT,COMPANION_WAITING,COMPANION_UNAVAILABLE};
typedef struct { int32_t type; int32_t words[5]; } ObjectID;
typedef struct { ObjectID id; int description,map,state,recovered; int64_t location; } CompanionEntry;
_Static_assert(sizeof(ObjectID)==24,"test IDs must have the persisted width");
static int64_t registry_pc=1;
static int64_t registry_player(void){return registry_pc;}
static bool gamelib_in_load(void){return false;}
static bool gamelib_in_reset(void){return false;}
static ObjectID registry_id(int64_t obj){return (ObjectID){OID_TYPE_GUID,{(int32_t)obj}};}
static bool objid_is_equal(ObjectID a,ObjectID b){return memcmp(&a,&b,sizeof(a))==0;}
static bool map_get_name(int map,char** name){static char map_name[]="fixture map";*name=map_name;return map==1;}
static FILE* tig_file_fopen(const char* path,const char* mode){
    assert(!strcmp(path,"Save\\Current\\renaissance-companions.dat"));
    return fopen("companions.dat",mode);
}
static bool registry_read_unavailable;
static size_t tig_file_fread(void* value,size_t size,size_t count,TigFile* stream){
    return registry_read_unavailable?0:fread(value,size,count,stream);
}
#define tig_file_fwrite fwrite
#define tig_file_fclose fclose
static long tig_file_ftell(FILE* stream){return ftell(stream);}
static long tig_file_filelength(FILE* stream){
    long position=ftell(stream);
    assert(position>=0 && fseek(stream,0,SEEK_END)==0);
    long length=ftell(stream);
    assert(length>=0 && fseek(stream,position,SEEK_SET)==0);
    return length;
}
#define player_get_local_pc_obj registry_player
#define obj_get_id registry_id
'''
code+=companions[companions.index('#define COMPANION_LIMIT'):companions.index('static int companion_index')]
code+=r'''
/* Only the stored registry is under test; do not run map scanning. */
static void modern_companions_refresh(void){}
'''
code+=companions[companions.index('bool modern_companions_save('):companions.index('int modern_companions_count(')]
code+=r'''
#undef obj_get_id
#undef player_get_local_pc_obj

static void check_optional_preferences(void){
    gamepad.enabled=true;gamepad.rumble=true;gamepad.deadzone=17;gamepad.cursor_speed=104;
    pad_load();assert(gamepad.enabled && gamepad.rumble && gamepad.deadzone==17 && gamepad.cursor_speed==104);
    gamepad.enabled=false;gamepad.rumble=false;gamepad.deadzone=25;gamepad.cursor_speed=150;
    pad_save();
    gamepad.enabled=true;gamepad.rumble=true;gamepad.deadzone=17;gamepad.cursor_speed=104;
    pad_read_unavailable=true;pad_load();pad_read_unavailable=false;
    assert(gamepad.enabled && gamepad.rumble && gamepad.deadzone==17 && gamepad.cursor_speed==104);
    pad_load();assert(!gamepad.enabled && !gamepad.rumble && gamepad.deadzone==25 && gamepad.cursor_speed==150);

    assert(companion_begin() && companion_loaded && companion_count==0);
    companion_entries[0]=(CompanionEntry){.id=registry_id(2),.description=3,.map=1,
        .state=COMPANION_WAITING,.recovered=1,.location=42};
    companion_count=1;assert(modern_companions_save());modern_companions_reset();
    registry_read_unavailable=true;
    assert(companion_begin() && companion_loaded && companion_count==0);
    registry_read_unavailable=false;modern_companions_reset();
    assert(companion_begin() && companion_count==1);
    assert(objid_is_equal(companion_entries[0].id,registry_id(2)));
    assert(companion_entries[0].description==3 && companion_entries[0].map==1
        && companion_entries[0].state==COMPANION_WAITING && companion_entries[0].recovered==1
        && companion_entries[0].location==42);
    registry_pc=3;
    assert(companion_begin() && companion_loaded && companion_count==0);
}

int main(void){
    assert(mkdir("modern-ui",0700)==0);
    check_optional_preferences();
    key_load();assert(key_binding[KB_INVENTORY]==SDL_SCANCODE_I && key_binding[KB_SORT]==(KEY_MOUSE|SDL_BUTTON_MIDDLE));
    assert(KB_COMBAT==15 && key_binding[KB_COMBAT]==SDL_SCANCODE_R);
    assert(!key_assign(KB_INVENTORY,SDL_SCANCODE_L));
    assert(key_binding[KB_INVENTORY]==SDL_SCANCODE_I && *key_status);
    assert(!key_assign(KB_INVENTORY,40)); /* Return belongs to modal controls. */
    assert(key_assign(KB_INVENTORY,SDL_SCANCODE_B));
    assert(key_assign(KB_COMBAT,SDL_SCANCODE_E|KEY_SHIFT));
    assert(!key_assign(KB_INVENTORY,SDL_SCANCODE_E|KEY_SHIFT));
    assert(!key_assign(KB_COMBAT,SDL_SCANCODE_E|(1<<20)));
    assert(key_assign(KB_UP,0)); /* An unbound camera direction must stay unbound. */
    assert(KB_SORT==16);
    assert(key_assign(KB_SORT,SDL_SCANCODE_B|KEY_SHIFT));
    assert(!key_assign(KB_SORT,SDL_SCANCODE_L));
    memset(key_binding,0,sizeof(key_binding));key_load();assert(key_binding[KB_SORT]==(SDL_SCANCODE_B|KEY_SHIFT));
    assert(key_assign(KB_SORT,KEY_MOUSE|SDL_BUTTON_X1|KEY_SHIFT));
    key_load();assert(key_binding[KB_SORT]==(KEY_MOUSE|SDL_BUTTON_X1|KEY_SHIFT));
    assert(!key_assign(KB_COMBAT,KEY_MOUSE|SDL_BUTTON_MIDDLE));
    assert(!key_assign(KB_SORT,KEY_MOUSE|1));
    assert(key_assign(KB_SORT,0));key_load();assert(!key_binding[KB_SORT]);
    assert(key_binding[KB_INVENTORY]==SDL_SCANCODE_B && key_binding[KB_UP]==0);
    assert(key_binding[KB_END]==SDL_SCANCODE_E && key_binding[KB_COMBAT]==(SDL_SCANCODE_E|KEY_SHIFT));
    FILE* f=fopen("modern-ui/keys.ini","w");assert(f);fputs("0=13\n1=13\n",f);fclose(f);
    key_load();assert(key_binding[KB_INVENTORY]==SDL_SCANCODE_I && key_binding[KB_SORT]==(KEY_MOUSE|SDL_BUTTON_MIDDLE)); /* Reject ambiguous file. */
    f=fopen("modern-ui/keys.ini","w");assert(f);fputs("inventory_middle_sort=0\n",f);fclose(f);
    key_load();assert(key_binding[KB_SORT]==0); /* Migrate an old disabled gesture to no binding. */
    key_save();f=fopen("modern-ui/keys.ini","r");assert(f);char line[128];while(fgets(line,sizeof(line),f))assert(!strstr(line,"inventory_middle_sort"));fclose(f);
    f=fopen("modern-ui/keys.ini","w");assert(f);fprintf(f,"16=%d\ninventory_middle_sort=0\n",KEY_MOUSE|SDL_BUTTON_MIDDLE);fclose(f);
    key_load();assert(key_binding[KB_SORT]==(KEY_MOUSE|SDL_BUTTON_MIDDLE));
    /* Upgrade a complete previous default profile without changing its sort preference. */
    f=fopen("modern-ui/keys.ini","w");assert(f);
    for(int i=0;i<KB_SORT;i++)fprintf(f,"%d=%d\n",i,key_legacy_defaults[i]);
    fprintf(f,"16=%d\n",KEY_MOUSE|SDL_BUTTON_X2);fclose(f);
    key_load();assert(key_binding[KB_COMBAT]==SDL_SCANCODE_R && key_binding[KB_REST]==SDL_SCANCODE_H);
    assert(key_binding[KB_JOURNAL]==SDL_SCANCODE_L && key_binding[KB_LAST]==(SDL_SCANCODE_A|KEY_SHIFT));
    assert(key_binding[KB_SORT]==(KEY_MOUSE|SDL_BUTTON_X2));
    /* A custom sort gesture conflicting with a new default retains the old profile. */
    f=fopen("modern-ui/keys.ini","w");assert(f);
    for(int i=0;i<KB_SORT;i++)fprintf(f,"%d=%d\n",i,key_legacy_defaults[i]);
    fprintf(f,"16=%d\n",SDL_SCANCODE_H|KEY_SHIFT);fclose(f);
    key_load();assert(key_binding[KB_SORT]==(SDL_SCANCODE_H|KEY_SHIFT));
    assert(key_binding[KB_REST]==SDL_SCANCODE_R);
    /* A customized old profile retains every existing assignment, even when it owns Shift+A. */
    f=fopen("modern-ui/keys.ini","w");assert(f);
    for(int i=0;i<=KB_SORT;i++)fprintf(f,"%d=%d\n",i,i==KB_INVENTORY?(SDL_SCANCODE_A|KEY_SHIFT):key_legacy_defaults[i]);
    fclose(f);key_load();assert(key_binding[KB_INVENTORY]==(SDL_SCANCODE_A|KEY_SHIFT));
    assert(key_binding[KB_COMBAT]==(SDL_SCANCODE_SPACE|KEY_SHIFT) && key_binding[KB_LAST]==0);
    /* A player who already uses Space keeps it. The HUD switch stays available. */
    f=fopen("modern-ui/keys.ini","w");assert(f);
    fprintf(f,"version=2\n%d=%d\n",KB_END,SDL_SCANCODE_SPACE);fclose(f);
    key_load();assert(key_binding[KB_END]==SDL_SCANCODE_SPACE && !key_binding[KB_MODE]);
    /* Logical menu letters follow AZERTY; camera directions retain physical WASD. */
    assert(remove("modern-ui/keys.ini")==0);azerty=true;key_load();
    assert(key_binding[KB_LAST]==(SDL_SCANCODE_Q|KEY_SHIFT));
    assert(key_binding[KB_UP]==SDL_SCANCODE_W && key_binding[KB_LEFT]==SDL_SCANCODE_A);
    for(int i=0;i<KB_COUNT;i++)for(int j=0;j<i;j++)assert(!key_binding[i] || key_binding[i]!=key_binding[j]);
    assert(key_binding[KB_SPELLS]==51);
    assert(key_assign(KB_SPELLS,51));key_load();assert(key_binding[KB_SPELLS]==51);
    azerty=false;
    notebook_sync();assert(tracked_quest==-1 && !map_memo_count);
    tracked_quest=1024;journal_marks[journal_mark_count++]=(JournalMark){1,1024};
    map_memos[map_memo_count++]=(MapMemo){.mode=2,.map=504,.townmap=17,.x=120,.y=-53,.text="Entrée derrière l’église"};
    assert(notebook_save());
    tracked_quest=1025;assert(notebook_save());tracked_quest=1024;assert(notebook_save());
    pc=2;notebook_sync();assert(!journal_mark_count && !map_memo_count && tracked_quest==-1);
    map_memos[map_memo_count++]=(MapMemo){.mode=0,.map=0,.x=32,.y=17,.text="Second character"};assert(notebook_save());
    pc=1;notebook_sync();assert(tracked_quest==1024 && journal_mark_index(1,1024)==0);
    assert(map_memo_count==1 && map_memos[0].map==504 && map_memos[0].townmap==17 && map_memos[0].x==120 && map_memos[0].y==-53);
    assert(!strcmp(map_memos[0].text,"Entrée derrière l’église"));
    assert(journal_mark_index(0,1024)==-1); /* IDs are scoped by chapter. */
    puts("PASS: conflicts, reserved keys, rebinding/unbinding round-trip, fallback, controller preferences, companion registry and per-character UTF-8 notes");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-preferences-') as d:
    p=Path(d);(p/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Wno-unused-variable',str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],cwd=p,check=True)
