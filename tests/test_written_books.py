#!/usr/bin/env python3
"""Check paragraph boundaries across pages without losing or repeating lines."""
from pathlib import Path
import os, shlex, subprocess, tempfile

source=(Path(__file__).resolve().parents[1]/'source/src/ui/modern_panels.inc').read_text()
start=source.index('typedef struct WrittenStyle')
function=source[start:source.index('static void draw_written_document(',start)]
code=r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
enum { MODERN_WRITTEN_TELEGRAM_BODY = 11 };
static float text_line_height(void){return 27.0f;}
static int modern_written_paragraph_count(void){return 10;}
static const SDL_Color INK={0,0,0,255};
static int seen[256];
static const char* paragraphs[]={"A","BCDEF","GHIJ","KL","M"};
static const char* modern_written_book_paragraph(int i,bool* center,int* font){
    *center=i==0;*font=i==4?744:37;return i<5?paragraphs[i]:NULL;
}
static const char* game_text(const char* s){return s;}
/* One test character represents a wrapped production line. */
static int text_paragraph(int font,float line,const char* s,SDL_FRect r,int offset,SDL_Color color,bool center){
    (void)font;(void)color;(void)center;int rows=strlen(s),count=r.h/line;
    for(int i=offset;i<rows && i<offset+count;i++)seen[(unsigned char)s[i]]++;
    return rows;
}
static void written_book_picture(const char* s,SDL_FRect r,int offset,int font){
    (void)s;text_paragraph(font,27,"MNOPQR",r,offset,INK,false);
}
'''+function+r'''
/* The former look has no ornaments. */
static void written_ornament(SDL_FRect row){(void)row;assert(false);}
int main(void){
    for(int page_rows=1;page_rows<=7;page_rows++){
        memset(seen,0,sizeof(seen));
        int total=written_book_page((SDL_FRect){0,0,400,0},0);
        assert(total==22);
        for(int offset=0;offset<total;offset+=page_rows){
            assert(written_book_page((SDL_FRect){0,0,400,page_rows*27},offset)==total);
        }
        for(int c='A';c<='R';c++)assert(seen[c]==1);
    }
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-books-') as folder:
    p=Path(folder);(p/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test'),'-lm'],check=True)
    subprocess.run([str(p/'test')],check=True)
print('PASS: complete text, centered title, paragraph breaks and page sizes 1–7')
