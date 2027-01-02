#!/usr/bin/env python3
"""Long labels must fit their fixed spaces, with glyphs the interface can draw."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / "source/src/ui"
labels = (ui / "modern_button_text.inc").read_text(encoding="utf-8")
main = (ui / "modern_ui.c").read_text(encoding="utf-8")


def function(source, signature):
    start = source.index(signature + "\n{")
    return source[start:source.index("\n}", start) + 2] + "\n"


# Every string literal of the interface, given to the real decoder.
literals = set()
for path in sorted(ui.glob("modern*")):
    text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
    for literal in re.findall(r'"((?:[^"\\\n]|\\.)*)"', text):
        literals.update(c for c in literal if ord(c) > 126)
drawn = "".join(sorted(literals))
assert "é" in drawn and "·" in drawn

bottom = (ui / "modern_bottom_bar.inc").read_text(encoding="utf-8")
combat = (ui / "modern_combat.inc").read_text(encoding="utf-8")
number = function(bottom, "static void hud_number(const char* label,SDL_FRect r,SDL_Color color)")
name = function(combat, "static void draw_tactical_order_name(const char* name,float x,float y,float width,SDL_Color color)")
turn_bar = function(combat, "static void draw_tactical_hud(void)")
names = re.search(r"        \w+\(game_text\(name\),x\+38,[^;]*;", turn_bar)[0]
code = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define STB_TRUETYPE_IMPLEMENTATION
#define STBTT_STATIC
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#include "stb_truetype.h"
#pragma GCC diagnostic pop
""" + (ui / "modern_glyphs.h").read_text(encoding="utf-8") + r"""
#define BUTTON_FONT 5
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int x,y,w,h;} SDL_Rect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
typedef struct {stbtt_packedchar glyphs[GLYPH_COUNT];float density,size;} NativeFont;
static NativeFont fonts[6];
static SDL_Color GOLD;
static float canvas_w=1200,mouse_x=-1,mouse_y=-1,smallest,lowest,highest,widest;
static int rows;static char output[4096];static void* renderer;
static size_t SDL_strlcpy(char* d,const char* s,size_t n){return (size_t)snprintf(d,n,"%s",s);}
static size_t SDL_strlcat(char* d,const char* s,size_t n){size_t u=strlen(d);return u+(size_t)snprintf(d+u,n-u,"%s",s);}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static bool SDL_RenderClipEnabled(void* r){(void)r;return false;}
static void SDL_GetRenderClipRect(void* r,SDL_Rect* c){(void)r;*c=(SDL_Rect){0,0,0,0};}
static void SDL_SetRenderClipRect(void* r,const SDL_Rect* c){(void)r;(void)c;}
static bool SDL_GetRectIntersection(const SDL_Rect* a,const SDL_Rect* b,SDL_Rect* c){(void)b;*c=*a;return true;}
static SDL_FRect button_text_bounds(int font_id,const char* text);
static float scale=1;
static void SDL_GetRenderScale(void* r,float* x,float* y){(void)r;*x=*y=scale;}
static void SDL_SetRenderScale(void* r,float x,float y){(void)r;assert(x==y);scale=x;}
/* None of these places is a window of the menu or of the game, where labels have their own rule. */
static const bool drawing_menu_window=false,drawing_game_window=false;static const int button_scale=100;static int text_scale;
static void text_draw(int f,const char* s,float x,float y,SDL_Color c)
{
    x*=scale;y*=scale;
    (void)c;SDL_FRect ink=button_text_bounds(f,s);
    if(!rows)highest=y+ink.y*scale;
    lowest=y+(ink.y+ink.h)*scale;widest=fmaxf(widest,x+(ink.x+ink.w)*scale);
    smallest=scale;rows++;strcat(output,s);strcat(output,"|");
}
static void text_draw_scaled(int f,const char* s,float x,float y,SDL_Color c,float scale){assert(scale==1);text_draw(f,s,x,y,c);}
""" + labels + r"""
static int text_scale=100;
""" + function(main, "static float text_measure(int font_id, const char* text)") + function(main, "static void text_compact(const char* text,float x,float y,float width,bool center,SDL_Color color)") + number + name + r"""
static void load(const char* path,int scale)
{
    text_scale=scale;
    static unsigned char* data;
    if(!data) {
        FILE* f=fopen(path,"rb");assert(f);fseek(f,0,SEEK_END);long n=ftell(f);rewind(f);
        data=malloc((size_t)n);assert(fread(data,1,(size_t)n,f)==(size_t)n);fclose(f);
    }
    stbtt_fontinfo info;assert(stbtt_InitFont(&info,data,0));
    for(int f=0;f<6;f++) {
        fonts[f].density=1;fonts[f].size=20*scale/100.f;
        float s=stbtt_ScaleForPixelHeight(&info,fonts[f].size);
        for(int c=GLYPH_FIRST;c<0x2117;c++) {
            int i=glyph_index(c),advance,bearing,x0,y0,x1,y1;if(i<0)continue;
            stbtt_GetCodepointHMetrics(&info,c,&advance,&bearing);
            stbtt_GetCodepointBitmapBox(&info,c,s,s,&x0,&y0,&x1,&y1);
            fonts[f].glyphs[i]=(stbtt_packedchar){0,0,(unsigned short)(x1-x0),(unsigned short)(y1-y0),(float)x0,(float)y0,advance*s,(float)x1,(float)y1};
        }
    }
}
static void clear(void){output[0]=0;rows=0;widest=lowest=highest=0;smallest=1;}
#undef tactical_text
#define game_text(s) (s)
#define menu_control_color(r,s,a) GOLD
static const char* fighter(const char* name)
{
    clear();float x=100;(void)x;
""" + names + r"""
    assert(widest<=x+38+33 && lowest<=49);
    return output;
}
static void whole(const char* text,const char* expected)
{
    if(strcmp(text,expected)){fprintf(stderr,"%s, not %s\n",text,expected);assert(0);}
}
int main(int argc,char** argv)
{
    assert(argc==2);load(argv[1],100);
    /* Glyphs: the minus sign is a hyphen, nothing we write becomes "?". */
    const char* minus="\xe2\x88\x92";assert(codepoint(&minus)=='-' && !*minus);
    for(const char* p=""" + '"' + drawn + '"' + r""";*p;)assert(codepoint(&p)!='?');

    /* Other buttons keep the requested size. */
    clear();button_label(BUTTON_FONT,"Charakterhintergrund",(SDL_FRect){0,0,127,38},true,GOLD);assert(strstr(output,"...") && smallest==1);

    /* The fixed turn bar shows as much with large reading text as with normal text. */
    const char* fighters[]={"Wolf","Virgil","Magnus","Bandido"};
    for(int i=0;i<4;i++) {
        char normal[64];load(argv[1],100);snprintf(normal,sizeof(normal),"%s",fighter(fighters[i]));assert(strlen(normal)>4);
        for(int size=125;size<=150;size+=25){load(argv[1],size);whole(fighter(fighters[i]),normal);}
    }
    puts("PASS: drawable glyphs, slight shrinking, whole labels elsewhere");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-label-fit-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=gnu17", "-Wall", "-Wextra", "-Werror",
        "-Wno-format-truncation", "-Wno-unused-function", "-Wno-unused-variable", "-I", str(root / "source/third_party/stb"),
        str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test"), str(root / "game/modern-ui/Book.ttf")], check=True)
