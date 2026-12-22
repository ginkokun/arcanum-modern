"""Exercise the actual media rows, option boxes and UTF-8 label layout."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2] / "source/src/ui"
ui = (root / "modern_ui.c").read_text()
labels = (root / "modern_button_text.inc").read_text()
glyphs = (root / "modern_glyphs.h").read_text()


def definition(name):
    return re.search(rf"^static [^\n]+ {name}\([^)]*\)\n\{{.*?^\}}",
                     ui, re.M | re.S).group()


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
''' + glyphs + r'''
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define MENU_BUTTON_FONT 0
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int x,y,w,h;} SDL_Rect;
typedef struct {int r;} SDL_Color;
typedef struct {int x0,y0,x1,y1;float xadvance,xoff,xoff2,yoff,yoff2;} stbtt_packedchar;
typedef struct {stbtt_packedchar glyphs[GLYPH_COUNT];float size,density;} NativeFont;
static NativeFont fonts[2];
static const SDL_Color GOLD={1},MUTED={0};
static int renderer;
static float mouse_x,mouse_y;
static SDL_Rect current_clip;
static bool in_clip;
static int draw_count;
static size_t SDL_strlcpy(char* dst,const char* src,size_t size)
{size_t n=strlen(src);if(size){size_t copy=n<size-1?n:size-1;memcpy(dst,src,copy);dst[copy]=0;}return n;}
static size_t SDL_strlcat(char* dst,const char* src,size_t size)
{size_t n=strlen(dst);return n+SDL_strlcpy(dst+n,src,size-n);}
static bool SDL_RenderClipEnabled(int r){(void)r;return in_clip;}
static void SDL_GetRenderClipRect(int r,SDL_Rect* rect){(void)r;*rect=current_clip;}
static void SDL_GetRectIntersection(const SDL_Rect* a,const SDL_Rect* b,SDL_Rect* out)
{(void)a;(void)b;(void)out;assert(false);}
static void SDL_SetRenderClipRect(int r,const SDL_Rect* rect)
{(void)r;in_clip=rect!=NULL;if(rect)current_clip=*rect;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h;}
static SDL_FRect button_text_bounds(int font_id,const char* text);
static void text_draw(int font,const char* text,float x,float y,SDL_Color color)
{
    (void)x;(void)y;(void)color;
    assert(in_clip && button_text_bounds(font,text).w<=current_clip.w);
    ++draw_count;
}
static void button(SDL_FRect r,int action,const char* label,int icon,bool selected,bool available)
{(void)r;(void)action;(void)label;(void)icon;(void)selected;(void)available;}
static SDL_Color menu_control_color(SDL_FRect r,bool selected,bool available)
{(void)r;(void)selected;(void)available;return (SDL_Color){0};}
static bool modern_media_portraits_enabled(void){return true;}
static bool modern_media_enabled(void){return true;}
static bool modern_media_movies_enabled(void){return false;}
static const char* tr(const char* fr,const char* en)
{
    (void)fr;
    if(!strcmp(en,"Character portraits"))return "Портреты спутников, героев и других персонажей мира";
    if(!strcmp(en,"Item icons"))return "Иллюстрации предметов в инвентаре и экипировке";
    if(!strcmp(en,"Videos"))return "Видеоролики в начале игры и в ходе приключения";
    if(!strcmp(en,"On"))return "Включено";
    if(!strcmp(en,"Off"))return "Выключено";
    return "Улучшенные варианты, если они установлены";
}
''' + labels + "\n" + definition("option_button") + "\n" + definition("draw_visual_setting") + "\n" + definition("draw_media_options") + r'''
int main(void)
{
    for (int scale=75;scale<=150;scale+=25) {
        for(int font=0;font<2;font++){
            fonts[font].size=20*scale/100.f;fonts[font].density=1;
            for(int i=0;i<GLYPH_COUNT;i++)
                fonts[font].glyphs[i]=(stbtt_packedchar){0,0,9,13,9*scale/100.f,0,9*scale/100.f,-13*scale/100.f,0};
        }
        // The narrowest and widest permitted panel widths, including 150% accessibility text.
        const float widths[]={800,882};
        for(unsigned j=0;j<sizeof(widths)/sizeof(*widths);j++){
            for(int row=0;row<3;row++){
                mouse_x=widths[j]-80;mouse_y=126+49*row;
                button_overflow_hint[0]=0;draw_count=0;
                draw_media_options(0,100,widths[j],false);
                assert(draw_count>=9 && !in_clip && !button_overflow_hint[0]);
            }
        }
    }

    puts("PASS: localized full row labels fit the actual button wrapping path at 75–150%");
}
'''
with tempfile.TemporaryDirectory(prefix="arcanum-media-labels-") as directory:
    work = Path(directory)
    source = work / "labels.c"
    binary = work / "labels"
    source.write_text(code)
    subprocess.run(shlex.split(os.environ.get("CC", "cc")) + [
        "-std=c11", "-Wall", "-Wextra", "-Werror", "-DARC_MOVIE_REPLACEMENT_LAYER",
        str(source), "-lm", "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary)], check=True)
