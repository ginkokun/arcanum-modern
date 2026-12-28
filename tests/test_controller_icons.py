#!/usr/bin/env python3
"""Exercise controller prompt parsing, button layout and artwork without a GPU."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
source = (ui / "modern_pad_icons.inc").read_text(encoding="utf-8")
tutorial = (ui / "modern_tutorial_gamepad.inc").read_text(encoding="utf-8")
prompts = re.findall(r'"([^"\n]*\[[^\n"]+)"', tutorial)
assert len(prompts) >= 60
code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "modern_glyphs.h"
typedef uint32_t Uint32;
typedef uint8_t Uint8;
typedef int SDL_Texture, SDL_GamepadButton, SDL_GamepadType;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {Uint8 r,g,b,a;} SDL_Color;
enum {SDL_GAMEPAD_TYPE_UNKNOWN,SDL_GAMEPAD_TYPE_XBOXONE,SDL_GAMEPAD_TYPE_PS3,
      SDL_GAMEPAD_TYPE_PS4,SDL_GAMEPAD_TYPE_PS5,SDL_GAMEPAD_BUTTON_LABEL_CROSS};
enum {SDL_GAMEPAD_BUTTON_SOUTH,SDL_GAMEPAD_BUTTON_EAST,SDL_GAMEPAD_BUTTON_WEST,
      SDL_GAMEPAD_BUTTON_NORTH,SDL_GAMEPAD_BUTTON_LEFT_STICK,SDL_GAMEPAD_BUTTON_RIGHT_STICK,
      SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,
      SDL_GAMEPAD_BUTTON_START,SDL_GAMEPAD_BUTTON_BACK};
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
static struct { int device, type, nintendo, swap; } gamepad;
#define SDL_GetRealGamepadType(g) gamepad.type
#define SDL_GetGamepadType(g) SDL_GAMEPAD_TYPE_XBOXONE
#define SDL_GetGamepadButtonLabel(g,b) 0
#define modern_pad_detect_swap_confirm(g) gamepad.nintendo
#define modern_pad_confirm(g) (gamepad.swap?SDL_GAMEPAD_BUTTON_EAST:SDL_GAMEPAD_BUTTON_SOUTH)
#define modern_pad_back(g) (gamepad.swap?SDL_GAMEPAD_BUTTON_SOUTH:SDL_GAMEPAD_BUTTON_EAST)
static int draws;
static float density=1;
static SDL_FRect sample;
#define SDL_SetTextureColorMod(t,r,g,b) ((void)(r))
#define SDL_SetTextureAlphaMod(t,a) ((void)(a))
#define SDL_RenderTexture(r,t,src,dst) do { sample=*(src);draws++; } while(0)
''' + source + r'''
static const char* prompts[]={
''' + ",\n".join(json.dumps(s, ensure_ascii=False) for s in prompts) + r'''
};
int main(void){
    char text[1024];
    assert(pad_family()==PAD_XBOX);
    SDL_Texture texture=0;
    pad_marks=&texture;
    gamepad.device=1;
    for(int family=0;family<PAD_FAMILIES;family++){
        gamepad.type=family==PAD_PS?SDL_GAMEPAD_TYPE_PS5:SDL_GAMEPAD_TYPE_XBOXONE;
        gamepad.nintendo=family==PAD_NINTENDO;
        assert((int)pad_family()==family);
        for(int swap=0;swap<=1;swap++){
            gamepad.swap=swap;
            pad_format_prompt(text,sizeof(text),"[A][B][X][Y]");
            const char* p=text;
            assert(codepoint(&p)==PAD_MARK_FIRST+(swap?PAD_EAST:PAD_SOUTH));
            assert(codepoint(&p)==PAD_MARK_FIRST+(swap?PAD_SOUTH:PAD_EAST));
            assert(codepoint(&p)==PAD_MARK_FIRST+PAD_WEST);
            assert(codepoint(&p)==PAD_MARK_FIRST+PAD_NORTH && !*p);
            assert(!strcmp(text+9,pad_button_text(SDL_GAMEPAD_BUTTON_NORTH)));
        }
        for(int i=0;i<PAD_MARK_COUNT;i++){
            const char* p=pad_mark_text(i);
            assert(glyph_index(codepoint(&p))==TEXT_GLYPHS+i && !*p);
            const int sizes[]={64,40,24}, tops[]={0,192,312};
            for(int j=0;j<3;j++){
                int side=sizes[j];
                pad_mark_draw(i,(SDL_FRect){0,0,side*pad_mark_aspect(i),side},(SDL_Color){255,255,255,255});
                assert(sample.h==side && sample.y==tops[j]+family*side);
                assert(sample.x+sample.w/2==(i+.5f)*side*1.5f);
                assert(sample.x>=0 && sample.x+sample.w<=2016 && sample.y+sample.h<=384);
            }
        }
    }
    assert(draws==PAD_FAMILIES*PAD_MARK_COUNT*3);
    for(size_t i=0;i<SDL_arraysize(prompts);i++){
        pad_format_prompt(text,sizeof(text),prompts[i]);
        assert(!strchr(text,'[') && !strchr(text,']'));
    }
    pad_format_prompt(text,sizeof(text),"LT/RT LB / L1 RB / R1 Start [View] L3 R3");
    assert(strlen(text)==8*3+7);
    pad_format_prompt(text,sizeof(text),"CTRL STARTER ABXY [Esc] [Tab]");
    assert(!strcmp(text,"CTRL STARTER ABXY [Esc] [Tab]"));
    pad_format_prompt(text,3,"[B]");assert(!*text);
    pad_format_prompt(text,4,"[B]B");assert(strlen(text)==3);
    pad_format_prompt(text,2,"é");assert(!*text);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'pad-icons'
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall',
                    '-Wextra', '-Werror', '-I', str(ui), '-x', 'c', '-', '-lm', '-o', str(exe)],
                   input=code, encoding='utf-8', check=True)
    subprocess.run([str(exe)], check=True)
