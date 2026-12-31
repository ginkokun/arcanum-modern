#!/usr/bin/env python3
"""Exercise the actual dialogue setting handler, default and persisted config."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = root / 'source/src'
ui = (src / 'ui/modern_ui.c').read_text(encoding='utf-8')
header = (src / 'ui/modern_ui.h').read_text(encoding='utf-8')
gamelib = (src / 'game/gamelib.c').read_text(encoding='utf-8')
key = re.search(r'^#define MODERN_TRANSPARENT_DIALOGUE_KEY .*$', header, re.M).group()
register = re.search(r'^    settings_register\(&settings, MODERN_TRANSPARENT_DIALOGUE_KEY, .*?\);$', gamelib, re.M).group()
assert gamelib.index('settings_load(&settings);') < gamelib.index(register)
reader = re.search(r'^static bool modern_dialogue_transparent\(void\)\n\{.*?^\}', ui, re.M | re.S).group()
action = re.search(r'^    DIALOGUE_BACKGROUND_ACTION = (\d+),$', ui, re.M).group(1)
handler = re.search(r'^    case DIALOGUE_BACKGROUND_ACTION:\n.*?^        break;', ui, re.M | re.S).group()

stub = r'''
#pragma once
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#define MALLOC malloc
#define FREE free
#define STRDUP strdup
#define SDL_strcasecmp strcasecmp
#define SDL_isspace(c) isspace((unsigned char)(c))
#define SDL_itoa(v, s, r) snprintf(s, sizeof(s), "%d", v)
typedef struct {int type;} ObjectID;
typedef int TigFindFileData;
enum {OID_TYPE_NULL=0};
static inline bool tig_find_first_file(const char* path, TigFindFileData* data)
{(void)data;FILE* f=fopen(path,"r");if(!f)return false;fclose(f);return true;}
static inline void tig_find_close(TigFindFileData* data){(void)data;}
static inline void objid_id_to_str(char* str,ObjectID id){(void)id;str[0]=0;}
static inline void objid_id_from_str(ObjectID* id,const char* str){(void)str;id->type=0;}
'''
code = r'''
#include "stub.h"
#include "game/settings.h"
''' + key + f'\nenum {{DIALOGUE_BACKGROUND_ACTION={action},MM_WINDOW_OPTIONS=5}};\n' + r'''
static Settings settings;
static int options_tab=-1;
static struct {unsigned deadline;} modern_graphics;
''' + reader + r'''
static void select_background(int action,int type)
{
    switch(action) {
''' + handler + r'''
    default:assert(false);
    }
}
static void launch(void)
{
    settings=(Settings){0};
    settings_init(&settings,"arcanum.cfg");
    settings_load(&settings);
''' + register + r'''
}
static void close_game(void)
{
    settings_save(&settings);
    settings_exit(&settings);
}
static void existing(const char* value)
{
    FILE* f=fopen("arcanum.cfg","w"); assert(f);
    assert(fputs("difficulty=2\nother option=custom\n",f)>=0);
    if(value)assert(fprintf(f,"%s=%s\n",MODERN_TRANSPARENT_DIALOGUE_KEY,value)>0);
    assert(fclose(f)==0);
}
static void toggle(void){select_background(DIALOGUE_BACKGROUND_ACTION,MM_WINDOW_OPTIONS);}
int main(void)
{
    /* A clean installation starts in Wood. */
    launch();assert(!modern_dialogue_transparent());toggle();assert(modern_dialogue_transparent());
    close_game();launch();assert(modern_dialogue_transparent());toggle();close_game();
    launch();assert(!modern_dialogue_transparent());close_game();

    /* An updated existing configuration keeps its options and starts in Wood.
     * A later update/restart preserves the player's explicit preference. */
    existing(NULL);launch();
    assert(!modern_dialogue_transparent() && settings_get_value(&settings,"difficulty")==2);
    select_background(DIALOGUE_BACKGROUND_ACTION,-1);
    options_tab=0;toggle();options_tab=-1;
    modern_graphics.deadline=1;toggle();modern_graphics.deadline=0;
    assert(!modern_dialogue_transparent());
    toggle();close_game();launch();
    assert(modern_dialogue_transparent());
    assert(settings_get_value(&settings,"difficulty")==2);
    const char* custom=settings_get_str_value(&settings,"other option");
    assert(custom && !strncmp(custom,"custom",6) && (!custom[6] || custom[6]=='\r' || custom[6]=='\n'));
    toggle();close_game();launch();assert(!modern_dialogue_transparent());close_game();

    /* Invalid or obsolete values never unexpectedly remove the wood panels. */
    const char* invalid[]={"2","-1","1junk","junk","","0"};
    for(size_t i=0;i<sizeof(invalid)/sizeof(*invalid);i++) {
        existing(invalid[i]);launch();assert(!modern_dialogue_transparent());close_game();
    }
    puts("PASS: clean/update config, malformed fallback, persisted round trips, option-context guards");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-dialogue-background-') as temp:
    folder = Path(temp)
    (folder / 'game').mkdir()
    for name in ('obj.h','obj_private.h'):
        (folder / 'game' / name).write_text('#include "stub.h"\n')
    (folder / 'stub.h').write_text(stub)
    (folder / 'test.c').write_text(code)
    executable = folder / 'test'
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-std=gnu17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(folder), '-I', str(src), str(folder / 'test.c'),
                    str(src / 'game/settings.c'), '-o', str(executable)], check=True)
    subprocess.run([executable], cwd=folder, check=True)
