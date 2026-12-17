#!/usr/bin/env python3
"""Check English/French UI selection and translated format arguments."""
from pathlib import Path
import json, os, re, subprocess, sys, tempfile

root=Path(__file__).resolve().parents[1]
ui=root/'source/src/ui'
source=(ui/'modern_ui.c').read_text()
warning_en="Save loaded. Level cap reset to uncapped and XP gain to 100%. Change them in Options > Game."
warning_fr="Sauvegarde chargée. Niveau sans limite, gains d'XP à 100 %. Réglages : Options > Jeu."
# Run the same command translators use, rather than copying its regex.
with tempfile.TemporaryDirectory(prefix='arcanum-ui-export-') as directory:
    export=Path(directory)/'english.tsv'
    subprocess.run([sys.executable,str(root/'tools/language-packs/pack.py'),
                    '--export',str(export)],check=True)
    keys=[row.partition('\t')[0] for row in export.read_text(encoding='utf-8').splitlines()]
    assert keys.count(warning_en)==1, 'progression recovery warning not exported exactly once'
# Stop at the translator's closing brace, independent of the encoding implementation.
start=source.index('typedef struct UiTranslation')
translate=source.index('const char* modern_ui_translate(',start)
catalogue=source[start:source.index('\n}',translate)+2]
warning=source.index('const char* modern_ui_progression_recovery_warning(void)')
warning_helper=source[warning:source.index('\n}',warning)+2]
gamelib=(root/'source/src/game/gamelib.c').read_text()
load_start=gamelib.index('bool gamelib_load(const char* name)\n')
load_wrapper=gamelib[load_start:gamelib.index('\n}',load_start)+2]
literal=r'"(?:[^"\\]|\\.)*"'
pair=re.compile(r'\b(?:tr|modern_ui_translate)\(\s*('+literal+r')\s*,\s*('+literal+r')\s*\)',re.S)
formats=re.compile(r'%(?:[-+ #0]*\d*(?:\.\d+)?(?:hh|ll|[hljztL])?[diuoxXfFeEgGaAcsp]|%)')
pairs=[]
for path in sorted(ui.glob('modern*')):
    if path.suffix not in ('.c','.inc'):continue
    for match in pair.finditer(path.read_text()):
        fr,en=map(json.loads,match.groups())
        assert en.strip(),(path,fr)
        assert formats.findall(fr)==formats.findall(en),(path,fr,en)
        pairs.append(match.groups())
assert pairs
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_snprintf snprintf
#define SDL_strlen strlen
#define SDL_strcmp strcmp
#define SDL_strncmp strncmp
#define SDL_strchr strchr
#define SDL_free free
#define SDL_qsort qsort
#define SDL_bsearch bsearch
#define tig_debug_printf(...) ((void)0)
enum { SDL_PATHTYPE_FILE = 1 };
typedef struct {int type; size_t size;} SDL_PathInfo;
static const char* level;
static const char* locale;
static const char* fixture;
static bool file_read_fails;
static const char* modern_intgame_text(int id){(void)id;return level;}
static const char* SDL_getenv(const char* name)
{
    assert(!strcmp(name,"ARCANUM_UI_LANGUAGE"));
    return locale;
}
static bool SDL_GetPathInfo(const char* path, SDL_PathInfo* info)
{
    assert(!strcmp(path,"modern-ui/language-packs/ru/interface.tsv"));
    if (!fixture) return false;
    *info=(SDL_PathInfo){SDL_PATHTYPE_FILE,strlen(fixture)};
    return true;
}
static void* SDL_LoadFile(const char* path, size_t* size)
{
    assert(!strcmp(path,"modern-ui/language-packs/ru/interface.tsv"));
    if (file_read_fails) return NULL;
    *size=strlen(fixture);
    char* copy=malloc(*size+1);
    assert(copy);
    memcpy(copy,fixture,*size+1);
    return copy;
}
'''+catalogue+'\n'+warning_helper+r'''
static void reset_catalogue(void)
{
    SDL_free(ui_translation_data);
    ui_translation_data=NULL;
    ui_translation_count=0;
    ui_translation_loaded=false;
}

typedef struct {int type; char* str;} UiMessage;
enum { UI_MSG_TYPE_EXCLAMATION = 1 };
static const char* expected_warning;
static const char* save_diagnostic_phase;
static bool last_load_recovered_progression, progression_recovery_pending;
static unsigned displayed;
static void ui_display_msg(UiMessage* warning)
{
    assert(warning->type == UI_MSG_TYPE_EXCLAMATION);
    assert(!strcmp(warning->str,expected_warning));
    assert(strchr(warning->str,'%'));
    displayed++;
}
static bool gamelib_load_internal(const char* name,bool* recovered)
{
    assert(!strcmp(name,"synthetic"));
    *recovered=true;
    return true;
}
static void gamelib_save_log(const char* event,const char* detail)
{
    (void)event;
    (void)detail;
}
'''+load_wrapper+r'''
static void check_recovery_warning(const char* language,const char* tsv,const char* expected)
{
    level=language;
    fixture=tsv;
    expected_warning=expected;
    reset_catalogue();
    unsigned previous=displayed;
    assert(gamelib_load("synthetic"));
    assert(last_load_recovered_progression && progression_recovery_pending);
    assert(displayed==previous+1);
}
int main(void){
'''
for fr,en in pairs:
    code+=f'level="Level";assert(!strcmp(modern_ui_translate({fr},{en}),{en}));\n'
    code+=f'level="Niveau";assert(!strcmp(modern_ui_translate({fr},{en}),{fr}));\n'
code+='level="Stufe";assert(!strcmp(modern_ui_translate("fr","en"),"en"));\n'
code+=r'''
locale="ru";
fixture="# Comment\r\nLoad game\tЗагрузить игру\r\n"
        "Value: %d\tЗначение: %d\nCount: %d\tКоличество: %s\n"
        "Invalid\tbroken\trow\n";
reset_catalogue();
level="Niveau";
assert(!strcmp(modern_ui_translate("Charger","Load game"),"Загрузить игру"));
assert(!strcmp(modern_ui_translate("Valeur : %d","Value: %d"),"Значение: %d"));
assert(!strcmp(modern_ui_translate("Nombre : %d","Count: %d"),"Nombre : %d"));
assert(!strcmp(modern_ui_translate("Invalide","Invalid"),"Invalide"));
assert(ui_translation_count==2);
level="Nivel";
assert(!strcmp(modern_ui_translate("Charger","Load game"),"Загрузить игру"));
reset_catalogue();
file_read_fails=true;
level="Level";
assert(!strcmp(modern_ui_translate("Charger","Load game"),"Load game"));
assert(ui_translation_count==0);
reset_catalogue();
'''
warning_tsv='Synthetic recovery warning: literally 100%.'
tsv=json.dumps(f'{warning_en}\t{warning_tsv}\n')
missing=json.dumps('Load game\tSynthetic load\n')
code+=f'file_read_fails=false;\n'
code+=f'check_recovery_warning("Level", {missing}, {json.dumps(warning_en)});\n'
code+=f'check_recovery_warning("Niveau", {missing}, {json.dumps(warning_fr, ensure_ascii=False)});\n'
code+=f'check_recovery_warning("Niveau", {tsv}, {json.dumps(warning_tsv)});\n'
wrong_format=json.dumps(f'{warning_en}\tSynthetic wrong value: %d\n')
code+=f'check_recovery_warning("Niveau", {wrong_format}, {json.dumps(warning_fr, ensure_ascii=False)});\n'
code+='reset_catalogue();\n'
code+=f'puts("PASS: {len(pairs)} built-in UI strings, external catalogue, format validation and fallback; XPR1 warning export and display");\n}}\n'
with tempfile.TemporaryDirectory(prefix='arcanum-localization-') as directory:
    p=Path(directory);(p/'test.c').write_text(code)
    subprocess.run([os.environ.get('CC','cc'),'-std=c17','-Wall','-Wextra','-Werror','-I'+str(ui),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
