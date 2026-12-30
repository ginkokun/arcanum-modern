"""Twenty skill segments show effective levels independently of points spent."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

sheet = (Path(__file__).resolve().parents[1] / "source/src/ui/modern_sheet.inc").read_text()
start = sheet.index("        if(tube) {", sheet.index("static void sheet_skills_panel("))
end = sheet.index("        sheet_adjust_button(", start)
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <math.h>
#define SDL_clamp(n,lo,hi) ((n)<(lo)?(lo):(n)>(hi)?(hi):(n))
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int r,g,b,a;} SDL_Color;
typedef struct {int width,height,texture;} ArtTexture;
typedef struct {int width,height;} TigArtFrameData;
static const SDL_Color MUTED={163,145,111,255};
static int renderer,dividers,major,density;
static float filled;
static SDL_FRect sheet_rect(SDL_FRect board,int x,int y,int w,int h)
{
    float s=board.w/800;
    return (SDL_FRect){x*s,y*s,w*s,h*s};
}
static void SDL_RenderTexture(int r,int texture,SDL_FRect* src,SDL_FRect* dst)
{
    assert(r==renderer && texture==42 && src->w>0 && src->w<=121*density);
    assert(fabsf(dst->w-src->w*1.5f/density)<0.001f);
    filled=src->w/density;
}
static void fill(SDL_FRect r,SDL_Color color)
{
    dividers++;
    assert(fabsf((r.x+1)-1.5f*(562+121*dividers/20.f))<0.001f);
    if(color.r==MUTED.r){assert(dividers%4==0);major++;}
}
static void draw(int effective,bool sheet_texture,ArtTexture* tube)
{
    const TigArtFrameData tube_size={121,22};
    SDL_FRect board={0,0,1200,600};
    int y=126;
''' + sheet[start:end] + r'''
}
int main(void)
{
    for(density=1;density<=2;density++)for(int hd=0;hd<=1;hd++)for(int n=-1;n<=21;n++) {
        ArtTexture tube={121*density,22*density,42};
        dividers=major=0;filled=0;
        draw(n,hd,&tube);
        assert(dividers==19 && major==4);
        assert(fabsf(filled-121*SDL_clamp(n,0,20)/20.f)<0.001f);
    }
    puts("PASS: effective skill levels, group dividers and clamped fill in both sheet layouts and texture sizes");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'bar.c'
    path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Werror",
                    str(path), "-lm", "-o", "bar"], cwd=tmp, check=True)
    subprocess.run(["./bar"], cwd=tmp, check=True)
