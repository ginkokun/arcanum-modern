#!/usr/bin/env python3
"""Dialogue answers from the number row and the number pad."""
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
panels = (root / "source/src/ui/modern_panels.inc").read_text(encoding="utf-8")
start = panels.index("static int dialogue_answer_key(int key,int mods)\n{")
answer = panels[start:panels.index("\n}", start) + 2]
handler = re.search(r"^ *if\(p==4 && dialogue_answer_key.*$", panels, re.M).group()

# SDL's own scancode and modifier values.
code = r"""
#include <assert.h>
#include <stdio.h>
enum {SDL_SCANCODE_1=30,SDL_SCANCODE_5=34,SDL_SCANCODE_6=35,SDL_SCANCODE_KP_1=89,SDL_SCANCODE_KP_5=93,
    SDL_SCANCODE_KP_6=94,SDL_SCANCODE_KP_0=98,SDL_SCANCODE_KP_ENTER=88};
enum {SDL_KMOD_LSHIFT=1,SDL_KMOD_NUM=0x1000};
typedef struct {struct {int scancode,mod;} key;} SDL_Event;
""" + answer + r"""
static int press(int p,int scancode,int mod)
{
    int pending_action=-1;
    SDL_Event value={{scancode,mod}},*event=&value;
""" + handler + r"""
    return pending_action;
}
int main(void)
{
    for(int i=0;i<5;i++) {
        assert(press(4,SDL_SCANCODE_1+i,0)==800+i && press(4,SDL_SCANCODE_1+i,SDL_KMOD_NUM)==800+i);
        assert(press(4,SDL_SCANCODE_KP_1+i,SDL_KMOD_NUM)==800+i);
        /* Without Num Lock these are End, arrows and Page Down. */
        assert(press(4,SDL_SCANCODE_KP_1+i,0)==-1 && press(4,SDL_SCANCODE_KP_1+i,SDL_KMOD_LSHIFT)==-1);
        /* Other panels keep their keys. */
        assert(press(2,SDL_SCANCODE_KP_1+i,SDL_KMOD_NUM)==-1);
    }
    const int others[]={SDL_SCANCODE_6,SDL_SCANCODE_KP_6,SDL_SCANCODE_KP_0,SDL_SCANCODE_KP_ENTER};
    for(int i=0;i<4;i++)assert(press(4,others[i],SDL_KMOD_NUM)==-1);
    puts("PASS: dialogue answers from the number row and the number pad");
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-dialogue-keys-") as directory:
    source = Path(directory) / "test.c"
    program = Path(directory) / "test"
    source.write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(program)], check=True)
    subprocess.run([str(program)], check=True)
