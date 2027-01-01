#!/usr/bin/env python3
"""The starting-kit item search ignores case and accents, as the inventory search does."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
from ui_utf8_fixture import SDL_UTF8_STUBS, append_utf8_source

root = Path(__file__).resolve().parents[1] / 'source/src'
ui = root / 'ui'
loadout = (ui / 'modern_background_loadout.inc').read_text(encoding='utf-8')
modern = (ui / 'modern_ui.c').read_text(encoding='utf-8')
capacity = next(line for line in (root / 'game/text_encoding_selection.h').read_text(encoding='utf-8').splitlines()
                if line.startswith('#define GAME_TEXT_PRESENTATION_CAPACITY ')) + '\n'


def fn(text, name):
    start = text.rfind('\n', 0, text.index(name + '(')) + 1
    return text[start:text.index('\n}', start) + 2] + '\n'


source = r'''
#define _CRT_SECURE_NO_WARNINGS
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
enum {OBJ_F_LOCATION=1,OBJ_F_ITEM_FLAGS,OBJ_F_DESCRIPTION,OIF_IDENTIFIED=8};
enum {MENU_ROW=40,MENU_BUTTON=44,FIRST=6029,NAMES=7};
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
static const SDL_Color MUTED={1,1,1,1},GOLD={2,2,2,2},MENU_ROW_LINE={3,3,3,3};
/* French and German item names, including a decomposed circumflex. */
static const char* names[NAMES]={"Bâton","Épée","BÂTON FERRÉ","Baton de dynamite","Dague","Ba\xCC\x82ton de mage","Großes Rohr"};
static char shown[7][64];
static int labels,pager_page,pager_pages,background_text_field;
static void SDL_strlcpy(char* a,const char* b,size_t n){assert(strlen(b)<n);memcpy(a,b,strlen(b)+1);}
static int64_t sub_4685A0(int id){return id>=FIRST && id<FIRST+NAMES?id+100000:0;}
static bool item_is_item(int64_t p){return p!=0;}
static int sub_462410(int64_t p,int* q){(void)p;*q=0;return -1;}
static int64_t obj_field_handle_get(int64_t o,int f){(void)o;(void)f;return 0;}
static int obj_field_int32_get(int64_t o,int f){return f==OBJ_F_DESCRIPTION?(int)(o-100000):0;}
static int64_t obj_field_int64_get(int64_t o,int f){(void)o;(void)f;return 0;}
static void obj_field_int32_set(int64_t o,int f,int v){(void)o;(void)f;(void)v;}
static bool object_create(int64_t p,int64_t loc,int64_t* o){(void)p;(void)loc;*o=0;return false;}
static bool item_transfer(int64_t o,int64_t pc){(void)o;(void)pc;return false;}
static void object_destroy(int64_t o){(void)o;}
static int item_gold_get(int64_t o){(void)o;return 0;}
static bool item_gold_transfer(int64_t from,int64_t to,int n,int64_t obj){(void)from;(void)to;(void)n;(void)obj;return false;}
static const char* description_get(int num){assert(num>=FIRST && num<FIRST+NAMES);return names[num-FIRST];}
static const char* game_text(const char* s){return s;}
static const char* tr(const char* fr,const char* en){(void)en;return fr;}
static bool button_label(int font,const char* text,SDL_FRect rect,bool center,SDL_Color color)
{
    (void)rect;(void)center;(void)color;
    if(font==1){assert(labels<7 && strlen(text)<sizeof(shown[0]));strcpy(shown[labels++],text);}
    return true;
}
static void menu_field(SDL_FRect rect,int action,const char* text,bool focused,bool available){(void)rect;(void)action;(void)text;(void)focused;(void)available;}
static void menu_stepper(float right,float y,const char* value,int less,int more,bool can_less,bool can_more){(void)right;(void)y;(void)value;(void)less;(void)more;(void)can_less;(void)can_more;}
static void rule(float x,float y,float w,SDL_Color c){(void)x;(void)y;(void)w;(void)c;}
static void menu_pager(float center,float y,int less,int more,int page,int pages){(void)center;(void)y;(void)less;(void)more;pager_page=page;pager_pages=pages;}
CAPACITY
UTF8
FOLD
LOADOUT
/* Draws the list for what is typed; true when it shows exactly these items, in this order. */
static bool lists(const char* typed,const char* wanted)
{
    char found[8]="";
    SDL_strlcpy(background_item_search,typed,sizeof(background_item_search));
    labels=0;draw_background_equipment(0,0,800);
    for(int row=0;row<7;row++)if(background_item_rows[row]) {
        found[row]=(char)('0'+background_item_rows[row]-FIRST);
        assert(!strcmp(shown[row],names[background_item_rows[row]-FIRST])); /* Drawn as written. */
    }
    if(strcmp(found,wanted))printf("\"%s\" lists %s, not %s\n",typed,found,wanted);
    return !strcmp(found,wanted) && labels==(int)strlen(wanted) && pager_pages==(labels+6)/7;
}
int main(void)
{
    background_loadout_open(1);background_loadout_commit();
    assert(lists("","0123456"));
    /* Typed without its accent, with it, in either case, or with the accent as a separate mark. */
    assert(lists("baton","0235"));assert(lists("Baton","0235"));
    assert(lists("bâton","0235"));assert(lists("BÂTON","0235"));
    assert(lists("ba\xCC\x82ton","0235"));
    assert(lists("epee","1"));assert(lists("ÉPÉE","1"));assert(lists("ferre","2"));
    assert(lists("baton de","35"));assert(lists("dynamité","3"));
    assert(lists("gross","6"));assert(lists("GROẞ","6"));assert(lists("groy",""));
    /* No match: no row, and the page shown is the first one again. */
    background_item_page=5;assert(lists("batton",""));assert(background_item_page==0 && pager_page==0);
    background_item_page=5;assert(lists("dague","4"));assert(background_item_page==0);
    assert(!background_equipment && !background_text_field && !background_money[0]);
    puts("PASS: starting-kit search by name without accents, with them, in either case and decomposed");
}
'''.replace('CAPACITY', capacity).replace('UTF8', SDL_UTF8_STUBS + append_utf8_source(ui)) \
    .replace('FOLD', fn(modern, 'fold_search')).replace('LOADOUT', loadout)
with tempfile.TemporaryDirectory(prefix='renaissance-item-search-') as tmp:
    code = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    code.write_text(source, encoding='utf-8')
    subprocess.run(shlex.split(os.environ.get('CC', 'cc')) + ['-std=c17', '-Wall', '-Wextra', '-Werror', str(code), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
