#!/usr/bin/env python3
"""The combat button row fits the real font in every language; the round label, journal and action stay intact."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / 'source/src/ui'


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


combat = (ui / 'modern_combat.inc').read_text()
modern = (ui / 'modern_ui.c').read_text()
bar = (ui / 'modern_bottom_bar.inc').read_text()
text = (ui / 'modern_button_text.inc').read_text()
assert "draw_tactical_round((SDL_FRect){tx+29,18,77,22},round);" in combat
assert 'combat_key(row.log, 1106, tactical_log_button_text(), tactical_log_open, true);' in combat
assert 'if(action==1106){tactical_log_open=!tactical_log_open;return true;}' in combat
assert 'game_text(modern_intgame_text(1004))' in modern  # full Modern journal caption
assert 'dword_64C674 = 1004;' in (ui / 'intgame.c').read_text()  # Classic still uses MES
assert 'fonts[BUTTON_FONT].size!=20*button_scale/100.0f' in modern
box_inset = next(line.split('r.w - ')[1].split(',')[0] for line in combat.splitlines() if 'button_label(BUTTON_FONT, label' in line)
box_vert = next(line.split('r.h - ')[1].split('}')[0] for line in combat.splitlines() if 'button_label(BUTTON_FONT, label' in line)
height = next(line.split('height = ')[1].split(';')[0] for line in combat.splitlines() if 'const float gap = 3, inset = 7, height = ' in line)
control_enum = next(line for line in combat.splitlines() if line.startswith('enum { TACTICAL_BOTTOM_CONTROL_HEIGHT='))

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define STB_TRUETYPE_IMPLEMENTATION
#include "stb_truetype.h"
#include "modern_glyphs.h"
typedef uint32_t Uint32;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int unused;} SDL_Texture;
''' + modern[modern.index('typedef struct NativeFont'):modern.index('typedef struct ArtTexture')] + r'''
static NativeFont fonts[1];
static unsigned char* book_font_data;
typedef struct {int r,g,b,a;} SDL_Color;
#define MUTED ((SDL_Color){0})
static SDL_FRect frame;
static const char* expected_round;
static void fill(SDL_FRect r,SDL_Color c) {frame=r;(void)c;}
static void outline(SDL_FRect r,SDL_Color c) {assert(r.y==frame.y);(void)c;}
static void text_draw_scaled(int,const char*,float,float,SDL_Color,float);
static float canvas_w,canvas_h,density;
static void* world_sheet; /* the painted panels */
static SDL_Texture atlas;
static SDL_Texture* rgba_texture(int w,int h,Uint32* pixels)
{assert(w>0 && h>0 && pixels);return &atlas;}
static void SDL_DestroyTexture(SDL_Texture* texture) {(void)texture;}
static size_t SDL_strlcpy(char* dst,const char* src,size_t size)
{size_t n=strlen(src);if(size){size_t copy=n<size-1?n:size-1;memcpy(dst,src,copy);dst[copy]=0;}return n;}
static size_t SDL_strlcat(char* dst,const char* src,size_t size)
{size_t n=strlen(dst);return n+SDL_strlcpy(dst+n,src,size-n);}
static const char *language,*level,*caption;
static const char* SDL_getenv(const char* key)
{assert(!strcmp(key,"ARCANUM_UI_LANGUAGE"));return language;}
static const char* modern_intgame_text(int number)
{if(number==0)return level;assert(number==1004);return caption;}
static const char* game_text(const char* value) {return value;}
/* What a player sees in each language: the packs' rows and game messages. */
typedef struct {const char *code,*ai,*you,*log,*real,*turns,*end;} Language;
static const Language languages[]={
    {"en","Allies: AI","Allies: you","Log","Real Time","Turn-Based","End turn"},
    {"fr","Alliés : IA","Alliés : vous","Journal","Temps réel","Tour par tour","Fin du tour"},
    {"es","Aliados: IA","Aliados: tú","Diario","Tiempo Real","Por Turnos","Fin del turno"},
    {"it","Alleati: IA","Alleati: tu","Diario","Tempo reale","A turni","Termina turno"},
    {"de","Team: KI","Team: du","Logbuch","Echtzeit","Rundenbasiert","Zug beenden"},
    {"pl","Grupa: SI","Grupa: ty","Dziennik","Czas realny","Turowa","Zakończ turę"},
    {"ru","Отряд: ИИ","Отряд: вы","Журнал","Реал-тайм","Пошаговый","Конец хода"},
    {"uk","Загін: ШІ","Загін: ви","Журнал","Реал-тайм","Покроковий","Кінець ходу"},
};
static const Language* speech;
static const char* tr(const char* fr,const char* en)
{
    assert(fr && en);
    if(!speech)return en;
    return !strcmp(en,"Allies: AI")?speech->ai:!strcmp(en,"Allies: you")?speech->you:!strcmp(en,"Log")?speech->log:en;
}
enum {TC_END,KB_END};
#define BUTTON_FONT 0
static const char* tactical_text(int id) {assert(id==TC_END);return speech->end;}
static const char* key_name(int id) {assert(id==KB_END);return "E";}
static const char* combat_mode_text(int mode) {return mode?speech->turns:speech->real;}
''' + control_enum + '\n' + '\n'.join(line for line in bar.splitlines() if line.startswith('#define BOTTOM_BAR_')) + '\n' + '\n'.join((
    function(modern, 'static bool credit_spacing_codepoint('),
    function(modern, 'static void native_font_credit_coverage('),
    function(modern, 'static bool make_font('),
    function(bar, 'static SDL_FRect bottom_bar_rect('),
    function(bar, 'static SDL_FRect bottom_bar_message_rect('),
    text[text.index('typedef struct ButtonTextLayout'):text.index('static float button_label_scale(')],
    function(combat, 'static const char* tactical_log_button_text('),
    function(combat, 'static void draw_tactical_round('),
    combat[combat.index('typedef struct CombatRow'):combat.index('static const char* combat_allies_text(')],
    function(combat, 'static const char* combat_allies_text('),
    function(combat, 'static CombatRow combat_row('),
    function(combat, 'static void combat_allies_label('),
)) + f'''
#define INSET {box_inset}
#define INK_HEIGHT ({height}-{box_vert})
''' + r'''
static void text_draw_scaled(int font,const char* label,float x,float y,SDL_Color color,float scale)
{
    assert(expected_round && !strcmp(label,expected_round));
    SDL_FRect ink=button_text_bounds(font,label);
    float left=x+scale*ink.x-frame.x, top=y+scale*ink.y-frame.y;
    assert(left>=2.99f && top>=2.99f && scale>0 && scale<=1);
    assert(fabsf(2*left+scale*ink.w-frame.w)<.001f);
    assert(fabsf(2*top+scale*ink.h-frame.h)<.001f);
    if(ink.w<=frame.w-6 && ink.h<=frame.h-6)assert(scale==1);
    expected_round=NULL;
    (void)color;
}
static void expect(const char* locale,const char* level_text,const char* full,const char* wanted)
{
    language=locale;level=level_text;caption=full;
    assert(!strcmp(tactical_log_button_text(),wanted));
    assert(modern_intgame_text(1004)==full);
}
int main(int argc,char** argv)
{
    assert(argc==2);
    FILE* file=fopen(argv[1],"rb");assert(file);
    assert(!fseek(file,0,SEEK_END));long bytes=ftell(file);assert(bytes>0);rewind(file);
    unsigned char* font=malloc((size_t)bytes);assert(font);
    book_font_data=font;
    assert(fread(font,1,(size_t)bytes,file)==(size_t)bytes);fclose(file);
    expect(NULL,"Level","Log Book","Log");
    expect("off","Level","Log Book","Log");
    expect("en","Level","Log Book","Log");
    expect("off","Niveau","Journal","Journal");
    expect("off","Niveau","Log Book","Log Book");
    expect(NULL,"Nivel","Log Book","Log Book");
    expect("es","Nivel","Diario","Diario");
    expect("ru","Level","Log Book","Log Book");
    expect("uk","Level","Log Book","Log Book");
    expect("ru","Уровень","Журнал","Журнал");
    expect("uk","Рівень","Щоденник","Щоденник");
    expect("zz","Level","My notes","My notes");
    expect(NULL,"Level","Log Book","Log");
    const int screens[][2]={{1280,800},{960,720},{3440,1440}};
    for(size_t i=0;i<sizeof(screens)/sizeof(screens[0]);i++) {
        density=(float)screens[i][1]/900;canvas_w=screens[i][0]/density;canvas_h=screens[i][1]/density;
        for(int scale=75;scale<=150;scale+=25) {
            assert(make_font(&fonts[0],font,20*scale/100.0f));
            const char* rounds[]={"Tour 1","Tour 12","Round 123","Раунд 42","Turno 100","Runde 100","Runda 100"};
            for(size_t n=0;n<sizeof(rounds)/sizeof(rounds[0]);n++){
                expected_round=rounds[n];
                draw_tactical_round((SDL_FRect){(canvas_w-930)/2+29,18,77,22},expected_round);
                assert(!expected_round);
            }
            for(size_t l=0;l<sizeof(languages)/sizeof(languages[0]);l++) {
                speech=&languages[l];language=speech->code;level="Level";caption=l?"A long journal caption":"Log Book";
                SDL_FRect content=bottom_bar_message_rect();
                CombatRow row=combat_row(content);
                /* The painted rail lies two units higher, in a fight by turns as in real time. */
                world_sheet=&row;CombatRow rail=combat_row(content);world_sheet=NULL;
                assert(fabsf(row.mode.y-rail.mode.y-2)<.01f && rail.mode.x==row.mode.x && rail.mode.w==row.mode.w);
                SDL_FRect slot[]={row.allies,row.log,row.mode,row.end};
                assert(fabsf(slot[0].x-content.x)<.01f && fabsf(slot[3].x+slot[3].w-content.x-content.w)<.01f);
                for(int j=0;j<3;j++)assert(slot[j].w>INSET && slot[j+1].x>=slot[j].x+slot[j].w+2.9f);
                char end[64];snprintf(end,sizeof(end),row.end_key?"%s [E]":"%s",speech->end);
                const char* words[]={speech->ai,speech->you,speech->log,speech->real,speech->turns,end};
                const int place[]={0,0,1,2,2,3};
                bool whole=true;
                for(int j=0;j<6;j++)whole&=!button_text_layout(0,words[j],slot[place[j]].w-INSET,INK_HEIGHT).shortened;
                /* Whole up to 125% everywhere; the key stays at 100%. English fits at 150% too. */
                if(scale<=125 || !l)assert(whole);
                if(scale<=100)assert(row.end_key);
                /* The pending mark never shortens the name of who plays. */
                for(int pending=0;pending<2;pending++)for(int ai=0;ai<2;ai++) {
                    char mark[128];combat_allies_label(row.allies,ai,pending,mark,sizeof(mark));
                    const char* word=ai?speech->ai:speech->you;
                    assert(!strncmp(mark,word,strlen(word)));
                    assert(pending || !strcmp(mark,word));
                    if(scale<=125)assert(!button_text_layout(0,mark,row.allies.w-INSET,INK_HEIGHT).shortened);
                    if(scale<=100 && pending)assert(strstr(mark," *"));
                }
                assert(!strcmp(tactical_log_button_text(),speech->log));
            }
            speech=NULL;
            ButtonTextLayout mark=button_text_layout(0,"*",500,INK_HEIGHT);
            assert(fabsf(mark.top-(INK_HEIGHT-mark.height)/2)<.01f);
            /* One row of buttons shares a baseline, with or without tails. */
            const char* row[]={"Log","Allies: you","Real Time","Turn-Based"};
            float baseline=0;
            for(int j=0;j<4;j++) {
                ButtonTextLayout text=button_text_layout(0,row[j],500,INK_HEIGHT);
                float line=text.top-text.ink[0].y;
                assert(text.top>=0 && text.top+text.height<=INK_HEIGHT+.01f);
                if(j)assert(fabsf(line-baseline)<.01f);
                baseline=line;
            }
        }
    }
    free(font);
    puts("PASS: the round label is centred and the combat row fits Book.ttf in eight languages up to 125%; other locales and full caption preserved");
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-tactical-log-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(root / 'source/third_party/stb'), '-I', str(ui),
                    str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test'), str(root / 'game/modern-ui/Book.ttf')], check=True)
