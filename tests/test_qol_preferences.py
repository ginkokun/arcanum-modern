#!/usr/bin/env python3
"""Exercise persisted bindings and character-separated notes using production C."""
from pathlib import Path
import os, subprocess, tempfile
root=Path(__file__).resolve().parents[1]/'source/src/ui'
keys=(root/'modern_keys.inc').read_text()
notes=(root/'modern_notebook.inc').read_text()
ui=(root/'modern_ui.c').read_text()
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
#include <limits.h>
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
static bool fail_rename;
static bool SDL_RenamePath(const char* a,const char* b){return !fail_rename && rename(a,b)==0;}
static bool fail_open;
static unsigned exclusive_calls;
static Uint64 SDL_GetPerformanceCounter(void){return 17;}
static FILE* probe_fopen(const char* path,const char* mode){
    if(!strcmp(mode,"wbx")){
        assert(strstr(path,"keys.ini.tmp."));
        ++exclusive_calls;
        if(fail_open){errno=EACCES;return NULL;}
    }
    return fopen(path,mode);
}
static bool dirty;
static int64_t pc=1;
static int64_t player_get_local_pc_obj(void){return pc;}
static bool obj_handle_is_valid(int64_t o){return o>0;}
static int64_t obj_get_id(int64_t o){return o;}
static void objid_id_to_str(char* s,int64_t id){sprintf(s,"PC:%ld",(long)id);}
'''
prelude+='enum {'+','.join('SDL_SCANCODE_'+chr(65+i)+'='+str(i+4) for i in range(26))+',SDL_SCANCODE_SPACE=44,SDL_SCANCODE_F5=62,SDL_SCANCODE_RIGHT=79,SDL_SCANCODE_LEFT=80,SDL_SCANCODE_DOWN=81,SDL_SCANCODE_UP=82};\n'
prelude+=r"""
typedef int SDL_Keycode;
enum {SDL_KMOD_NONE=0,SDL_KMOD_SHIFT=1,SDLK_A=97,SDLK_Z=122};
enum {SDL_KMOD_CTRL=2,SDL_KMOD_ALT=4,SDL_KMOD_GUI=8,SDL_KMOD_MODE=16,SDL_KMOD_LEVEL5=32};
static bool azerty;
static int SDL_GetScancodeFromKey(int key,void* mods){
 (void)mods;
 if(azerty){if(key=='m')return 51;if(key=='a')key='q';else if(key=='q')key='a';else if(key=='z')key='w';else if(key=='w')key='z';}
 return key-'a'+SDL_SCANCODE_A;
}
static SDL_Keycode SDL_GetKeyFromScancode(int key,int mods,bool event){(void)mods;(void)event;return azerty&&key==51?'m':key>=4&&key<=29?key-4+'a':0;}
"""
code=prelude+'\n#define fopen probe_fopen\n'+(root/'modern_ini.inc').read_text()+'\n#undef fopen\n'
code+=keys[keys.index('enum {KB_'):keys.index('static const char* tr(')]
code+='\n'.join(function(keys,n) for n in ['key_chord','key_is','key_default','key_reset_defaults',
    'key_ini_id','key_ini_value','key_ini_known'])
code+='\n'.join(function(keys,n) for n in ['key_save','key_allowed'])
code+='\n#ifdef ARC_HD_SLICE\n'+function(keys,'key_graphics_f5_mods')+'\n#endif\n'
code+='\n'.join(function(keys,n) for n in ['key_allowed_for','key_load','key_assign'])
code+=r'''
enum {SDL_EVENT_KEY_DOWN,SDL_SCANCODE_1=30,SDL_SCANCODE_0=39,INTGAME_MODE_DIALOG=10};
typedef struct {int type; struct {int scancode,mod; bool repeat;} key;} SDL_Event;
static void* window;
static int tactical_pressed_actor,pending_action;
static bool graphics_key;
static unsigned follow_walk_taps;
static bool SDL_TextInputActive(void* w){(void)w;return false;}
static bool native_panel(void){return false;}
static int intgame_mode_get(void){return 0;}
static bool modern_camera_enabled(void){return true;}
static bool modern_follow_camera_active(void){return false;}
static bool modern_graphics_safe(void){return true;}
static bool tactical_active(void){return false;}
static int combat_input_actor(void){return 42;}
'''
code+=function(ui, 'handle_binding_event')
code+='\nstatic int options_tab=3;\nstatic bool pad_options_action(int action){(void)action;return false;}\n'
code+=function(keys, 'key_options_action')

code+=notes[notes.index('typedef struct JournalMark'):notes.index('static void notebook_action')]
code+=r'''
int main(int argc, char** argv){
    if (argc==5 || argc==6){
        int inventory=atoi(argv[2]),mode=atoi(argv[3]),graphics=atoi(argv[4]);
        assert(KB_MODE==18 && KB_LAST==17 && KB_COMBAT==15);
        key_load();
        assert(key_binding[KB_INVENTORY]==inventory && key_mode_binding==mode);
        assert(exclusive_calls==0); /* Loading alone must never open a writer. */
        if (!strcmp(argv[1],"legacy-read")) {
            assert(argc==6);
            assert(key_binding[KB_COMBAT]==atoi(argv[5]));
#ifdef ARC_HD_SLICE
            assert(key_binding[KB_GRAPHICS]==graphics);
#endif
            return 0;
        }
        if (!strcmp(argv[1],"preset-refuse")) {
            int before[KB_COUNT];memcpy(before,key_binding,sizeof(before));
            int presets[]={422,423,424};
            int n=argc==6?atoi(argv[5]):3;
            for(int j=0;j<n;j++){
                assert(key_options_action(presets[j]));
                assert(!memcmp(before,key_binding,sizeof(before)) && key_mode_binding==mode && exclusive_calls==0);
            }
#ifdef ARC_HD_SLICE
            assert(key_binding[KB_GRAPHICS]==graphics);
#endif
            return 0;
        }
        if (!strcmp(argv[1],"preset-apply")) {
            assert(argc==6);
            int sort=key_binding[KB_SORT];
            assert(key_options_action(atoi(argv[5])) && exclusive_calls==1);
            key_load();
            assert(key_binding[KB_INVENTORY]==SDL_SCANCODE_I && key_binding[KB_SORT]==sort);
            assert(key_mode_binding==mode && exclusive_calls==1);
#ifdef ARC_HD_SLICE
            assert(key_binding[KB_GRAPHICS]==graphics);
#endif
            return 0;
        }
#ifdef ARC_HD_SLICE
        assert(key_binding[KB_GRAPHICS]==graphics);
        if (graphics) {
            SDL_Event hd_event={.type=SDL_EVENT_KEY_DOWN,.key={graphics&~KEY_SHIFT,(graphics&KEY_SHIFT)?SDL_KMOD_SHIFT:0,false}};
            pending_action=-1;
            assert(handle_binding_event(&hd_event) && graphics_key && pending_action==-1);
            assert(!key_assign(KB_INVENTORY,graphics));
        }
#else
        assert(graphics==0);
#endif
        // The upstream-only mode reservation must not consume input on this fork.
        if (mode && mode!=inventory) {
            SDL_Event mode_event={.type=SDL_EVENT_KEY_DOWN,.key={mode&~KEY_SHIFT,(mode&KEY_SHIFT)?SDL_KMOD_SHIFT:0,false}};
            pending_action=-1;
            assert(!handle_binding_event(&mode_event) && pending_action==-1);
            assert(!key_assign(KB_INVENTORY,mode));
#ifdef ARC_HD_SLICE
            assert(!key_assign(KB_GRAPHICS,mode));
#endif
        }
        if (!strcmp(argv[1],"rewrite")) {
            fail_rename=argc==6 && !strcmp(argv[5],"fail-rename");
            fail_open=argc==6 && !strcmp(argv[5],"fail-open");
            assert(key_assign(KB_INVENTORY,SDL_SCANCODE_B));
            assert(exclusive_calls==1);
        } else if (!strcmp(argv[1],"save")) {
            key_save();
        }
        return 0;
    }
    assert(mkdir("modern-ui",0700)==0);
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
    /* Logical menu letters follow AZERTY; camera directions retain physical WASD. */
    assert(remove("modern-ui/keys.ini")==0);azerty=true;key_load();
    assert(key_binding[KB_LAST]==(SDL_SCANCODE_Q|KEY_SHIFT));
    assert(key_binding[KB_UP]==SDL_SCANCODE_W && key_binding[KB_LEFT]==SDL_SCANCODE_A);
    for(int i=0;i<KB_COUNT;i++)for(int j=0;j<i;j++)assert(!key_binding[i] || key_binding[i]!=key_binding[j]);
    assert(key_binding[KB_SPELLS]==51);
    assert(key_assign(KB_SPELLS,51));key_load();assert(key_binding[KB_SPELLS]==51);
    azerty=false;
#ifdef ARC_HD_SLICE
    assert(key_default(KB_GRAPHICS)==CLASSIC_HD_DEFAULT);
    assert(!key_assign(KB_INVENTORY,CLASSIC_HD_DEFAULT));
    assert(!key_assign(KB_GRAPHICS,SDL_SCANCODE_F5));
    assert(key_assign(KB_GRAPHICS,SDL_SCANCODE_X));
    key_load();assert(key_binding[KB_GRAPHICS]==SDL_SCANCODE_X);
    assert(key_assign(KB_GRAPHICS,0));
    key_load();assert(key_binding[KB_GRAPHICS]==0);
    assert(key_options_action(423)); /* Layout preset must not reactivate an explicitly disabled shortcut. */
    key_load();assert(key_binding[KB_GRAPHICS]==0);
    assert(key_options_action(424)); /* Deliberate Defaults restores the shipped shortcut. */
    key_load();assert(key_binding[KB_GRAPHICS]==CLASSIC_HD_DEFAULT);
#endif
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
    puts("PASS: conflicts, reserved keys, rebinding/unbinding round-trip, corrupt-file fallback and per-character UTF-8 notes");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-preferences-') as d:
    p=Path(d)
    def compile_probe(name, source, *defines):
        src, exe = p/(name+'.c'), p/name
        src.write_text(source)
        subprocess.run([os.environ.get('CC','cc'),'-std=c17','-Wall','-Wextra','-Wno-unused-variable',
                        '-Wno-unused-function',*defines,str(src),'-o',str(exe)],check=True)
        return exe

    classic = compile_probe('test', code)
    subprocess.run([classic],cwd=p,check=True)
    hd = compile_probe('test-hd', code, '-DARC_HD_SLICE')
    (p/'modern-ui').rename(p/'classic-modern-ui')
    subprocess.run([hd],cwd=p,check=True)
    old_enum = '#ifdef ARC_HD_SLICE\n    KB_GRAPHICS,\n#endif\n    KB_COUNT'
    assert code.count(old_enum) == 1
    shifted_source = code.replace(old_enum, old_enum.replace('KB_GRAPHICS,', 'KB_TEST_INTERNAL_SLOT,KB_GRAPHICS,'))
    shifted = compile_probe('test-shifted', shifted_source, '-DARC_HD_SLICE')
    ini = p/'modern-ui/keys.ini'
    def no_temps():
        return not list(ini.parent.glob('keys.ini.tmp.*'))
    header = b'version=2\n'
    default = (1 << 16) | 62
    named = b'classic_hd=27\r\n'
    foreign_action = b'18=44\r\n'
    note = b'# future comment\r\n'
    prefix = b'NewAction='
    future = (b'200=unfamiliar\r\n9999999999999999999999999999=arbitrary\r\n'
              + prefix + b'z' * (127 - len(prefix) - 4) + b'\x00\xfe\r\nUnknownLast=verbatim')
    original = header + b'0=12\r\n' + note + named + foreign_action + b'19=25\r\n' + future

    def run(executable, command, inventory, mode, graphics=0, *flags):
        subprocess.run([executable, command, str(inventory), str(mode), str(graphics), *flags], cwd=p, check=True)

    for executable in (classic, hd, shifted):
        ini.write_bytes(original)
        graphics = 0 if executable == classic else 27
        run(executable, 'load', 12, 44, graphics)
        assert ini.read_bytes() == original and no_temps()
        run(executable, 'rewrite', 12, 44, graphics)
        saved = ini.read_bytes()
        assert b'0=5\n' in saved and b'18=44\n' in saved and saved.count(b'classic_hd=') == 1, saved
        assert saved.endswith(note + (named if executable == classic else b'') + b'19=25\r\n' + future), saved
        run(executable, 'load', 5, 44, graphics)
        assert ini.read_bytes() == saved

    # Pinned upstream default serialization; an old fork with Graphics on
    # Space is byte-identical and must never manufacture a named binding.
    upstream = header + b''.join(f'{i}={v}\n'.encode() for i, v in enumerate(
        (12, 15, 6, 10, 16, 14, 23, 11, 65547, 19, 8, 26, 4, 22, 7, 21, 131074, 65540, 44)))
    ini.write_bytes(upstream)
    run(classic, 'save', 12, 44)
    assert ini.read_bytes() == upstream
    run(hd, 'load', 12, 44, default)
    assert ini.read_bytes() == upstream
    cases = (
        (b'18=0\r\n', 12, 0, default),                            # Explicit clear of numeric 18.
        (b'18=27\n19=25\n', 12, 27, default),                    # Letter, and 19 never graphics.
        (b'19=25\n', 12, 44, default),                            # Missing, Space free.
        (b'0=44\n', 44, 0, default),                              # Missing, Space owned.
        (b'classic_hd=44\n', 12, 44, 0),                           # Missing, numeric default wins.
        (b'18=0\nclassic_hd=44\n', 12, 0, 44),                   # Explicit clear allows named Space.
        (b'18=27\nclassic_hd=27\n', 12, 27, 0),                   # Explicit numeric wins.
        (b'classic_hd=12\n', 12, 44, 0),                           # Existing numeric wins.
        (b'18=27\n18=25\nclassic_hd=25\nclassic_hd=27\n', 12, 25, 27),
        (b'18=27\nclassic_hd=25\nclassic_hd=stale\n', 12, 27, 25),
        (b'18=27\nclassic_hd=25\nclassic_hd=0\n', 12, 27, 0),
        (b'0=27\n18=27\nclassic_hd=25\n', 12, 44, default),      # Numeric duplicate → prior fallback.
        (b'18=999999999999999999999\nclassic_hd=2147483648\n', 12, 44, default),
        (b'18=27junk\nclassic_hd=25junk\n', 12, 44, default),
        (b'18=27\nclassiC_hd=25\n19=25\n', 12, 27, default),
        (b'Future=' + b'x' * 120 + b'0=20\n18=27\n', 12, 27, default),
        (b'classic_hd=25' + b' ' * 128 + b'\n18=27\n', 12, 27, default),
        (b'classic_hd=0\n', 12, 44, 0),                           # Explicit graphics disable.
        (b'classic_hd=65598\n', 12, 44, default),
    )
    for tail, inventory, mode, graphics in cases:
        ini.write_bytes(header + tail)
        run(hd, 'load', inventory, mode, graphics)
        assert ini.read_bytes() == header + tail and no_temps()
        run(classic, 'load', inventory, mode)
        assert ini.read_bytes() == header + tail and no_temps()

    old_defaults = b''.join(f'{i}={v}\r\n'.encode() for i, v in enumerate(
        (12, 13, 6, 10, 16, 14, 23, 21, 11, 19, 8, 26, 4, 22, 7, 65580, 131074)))
    for version in (b'', b'version=0\r\n', b'version=1\r\n', b'version=2\r\n',
                    b'version=3\r\n', b'version=invalid\r\n',
                    b'version=2\r\nversion=1\r\n', b'version=1\x00future\r\n'):
        original = version + old_defaults + b'# preserved\r\nclassic_hd=0\r\n'
        for executable in (classic, hd):
            ini.write_bytes(original)
            legacy = version in (b'', b'version=0\r\n', b'version=1\r\n')
            run(executable, 'legacy-read', 12, 44, 0, '21' if legacy else '65580')
            assert ini.read_bytes() == original and no_temps()
            if legacy:
                run(executable, 'save', 12, 44)
                actual = ini.read_bytes()
                assert actual.startswith(header) and b'15=21\n' in actual and b'# preserved\r\n' in actual
            assert no_temps()

    reserved_conflict = header + b'0=5\n18=12\nclassic_hd=0\n'
    for executable in (classic, hd):
        ini.write_bytes(reserved_conflict)
        run(executable, 'preset-refuse', 5, 12)
        assert ini.read_bytes() == reserved_conflict and no_temps()
    named_conflict = header + b'0=5\n18=0\nclassic_hd=12\n'
    ini.write_bytes(named_conflict)
    run(hd, 'preset-refuse', 5, 0, 12, '2') # Layout presets retain custom HD; Defaults does not.
    assert ini.read_bytes() == named_conflict and no_temps()

    # A layout preset must not reset Inventory from B back to I while
    # retaining Sort on I: the invalid resulting profile would lose its settings on reload.
    numeric_conflict = header + b'0=5\n16=12\n18=44\nclassic_hd=0\n'
    valid_preset = header + b'0=5\n16=27\n18=44\nclassic_hd=0\n'
    for executable in (classic, hd):
        ini.write_bytes(numeric_conflict)
        run(executable, 'preset-refuse', 5, 44, 0, '2')
        assert ini.read_bytes() == numeric_conflict and no_temps()
        for action in (422, 423):
            ini.write_bytes(valid_preset)
            run(executable, 'preset-apply', 5, 44, 0, str(action))
            final_lines = ini.read_bytes().splitlines()
            assert b'0=12' in final_lines and b'16=27' in final_lines and b'classic_hd=0' in final_lines
            assert no_temps()

    def rewrite_without_loss(tail, refuse, *flags):
        original = header + tail
        ini.write_bytes(original)
        run(hd, 'rewrite', 12, 44, default, *flags)
        if refuse:
            assert ini.read_bytes() == original
        else:
            assert b'0=5\n' in ini.read_bytes() and ini.read_bytes().endswith(tail)
        return original

    rewrite_without_loss(b'# bare record\n' * 64, False)
    rewrite_without_loss(b'# bare record\n' * 65, True)
    rewrite_without_loss(b'#' + b'x' * 126, False)
    rewrite_without_loss(b'#' + b'x' * 127, True)
    rewrite_without_loss(b'# rename denied\r\n', True, 'fail-rename')
    rewrite_without_loss(b'# exclusive open denied\n', True, 'fail-open')
    assert no_temps()
    print('PASS: E6 18 vs named binding matrix, intact vanilla Space, raw records/order and atomic failure')
