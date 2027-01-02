#!/usr/bin/env python3
"""Check tactical log and round labels with the real interface font."""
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
log = (ui / 'modern_fight_log.inc').read_text()
assert 'if(fight_log_offered())button(fight_log_button(),1106,tactical_text(TC_LOG),-1,tactical_log_open,true);' in log
assert 'if(action==1106){tactical_log_open=!tactical_log_open;return true;}' in combat
assert 'game_text(modern_intgame_text(1004))' in modern  # full Modern journal caption
assert 'dword_64C674 = 1004;' in (ui / 'intgame.c').read_text()  # Classic still uses MES
assert 'fonts[BUTTON_FONT].size!=20*button_scale/100.0f' in modern
log_name = combat.split('static const char* en[]={', 1)[1].split('}', 1)[0].split(',')[10].strip()
assert 'TC_BUSY,TC_LOG,' in combat and log_name == '"Combat log"'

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
static SDL_Texture atlas;
static SDL_Texture* rgba_texture(int w,int h,Uint32* pixels)
{assert(w>0 && h>0 && pixels);return &atlas;}
static void SDL_DestroyTexture(SDL_Texture* texture) {(void)texture;}
static size_t SDL_strlcpy(char* dst,const char* src,size_t size)
{size_t n=strlen(src);if(size){size_t copy=n<size-1?n:size-1;memcpy(dst,src,copy);dst[copy]=0;}return n;}
static size_t SDL_strlcat(char* dst,const char* src,size_t size)
{size_t n=strlen(dst);return n+SDL_strlcpy(dst+n,src,size-n);}
''' + '\n'.join(line for line in bar.splitlines() if line.startswith('#define BOTTOM_BAR_')) + '\n' + '\n'.join((
    function(modern, 'static bool credit_spacing_codepoint('),
    function(modern, 'static void native_font_credit_coverage('),
    function(modern, 'static bool make_font('),
    function(bar, 'static SDL_FRect bottom_bar_rect('),
    text[text.index('typedef struct ButtonTextLayout'):text.index('static float button_label_scale(')],
    'static SDL_FRect combat_points_rect(void){return (SDL_FRect){0,0,640,38};}',
    function(log, 'static SDL_FRect fight_log_button('),
    function(combat, 'static void draw_tactical_round('),
)) + '\nstatic const char* log_name=' + log_name + r''';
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
int main(int argc,char** argv)
{
    assert(argc==2);
    FILE* file=fopen(argv[1],"rb");assert(file);
    assert(!fseek(file,0,SEEK_END));long bytes=ftell(file);assert(bytes>0);rewind(file);
    unsigned char* font=malloc((size_t)bytes);assert(font);
    book_font_data=font;
    assert(fread(font,1,(size_t)bytes,file)==(size_t)bytes);fclose(file);
    const int screens[][2]={{1280,800},{960,720},{3440,1440}};
    for(size_t i=0;i<sizeof(screens)/sizeof(screens[0]);i++) {
        density=(float)screens[i][1]/900;canvas_w=screens[i][0]/density;canvas_h=screens[i][1]/density;
        for(int scale=75;scale<=150;scale+=25) {
            assert(make_font(&fonts[0],font,20*scale/100.0f));
            const char* rounds[]={"Tour 1","Tour 12","Round 123","Раунд 42","Turno 100"};
            for(size_t n=0;n<sizeof(rounds)/sizeof(rounds[0]);n++){
                expected_round=rounds[n];
                draw_tactical_round((SDL_FRect){(canvas_w-930)/2+29,18,77,22},expected_round);
                assert(!expected_round);
            }
            /* Whole beside the action points, which begin 170 from its left. */
            SDL_FRect log=fight_log_button();assert(log.w<=166);
            ButtonTextLayout label=button_text_layout(0,log_name,log.w-16,log.h-6);
            assert(label.count==1 && !label.shortened && label.ink[0].w<=log.w-16 && label.height<=log.h-6);
        }
    }
    free(font);
    puts("PASS: real Book.ttf round centred and the log button fits beside the action points at 75–150%");
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-tactical-log-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(root / 'source/third_party/stb'), '-I', str(ui),
                    str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test'), str(root / 'game/modern-ui/Book.ttf')], check=True)
