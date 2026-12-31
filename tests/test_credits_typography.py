#!/usr/bin/env python3
"""Actual native font geometry and source-only synthetic logo mask checks."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=root/"source/src/ui"
stb=root/"source/third_party/stb"
source=(src/"modern_ui.c").read_text(encoding="utf-8")
credits=(src/"modern_credits.inc").read_text(encoding="utf-8")
button=(src/"modern_button_text.inc").read_text(encoding="utf-8")

def function(text, start):
    a=text.index(start)
    return text[a:text.index("\n}",a)+2]+"\n"

a=source.index("static bool credit_spacing_codepoint(")
b=source.index("\nstatic float text_measure(",a)
font=source[a:b]+function(source,"static float text_measure(")+function(button,"static SDL_FRect button_text_bounds(")
face="static float credit_face_density;\nstatic int credit_face_scale;\n"+function(credits,"static void credit_discard_faces(")+function(credits,"static bool credit_prepare_faces(")
pad=(src/"modern_gamepad.h").read_text(encoding="utf-8")
nav=function(pad,"static inline SDL_GamepadButton modern_pad_confirm(")
nav+=function(pad,"static inline SDL_GamepadButton modern_pad_back(")
nav+=credits[credits.index("enum CreditAction {"):credits.index("static SDL_FRect credit_rect(")]
menu=(src/"modern_menu_windows.inc").read_text(encoding="utf-8")
nav+=menu[menu.index("enum {"):menu.index("/* The lines of every window:")]
nav+=menu[menu.index("typedef struct MenuWindow {"):menu.index("static SDL_Texture *menu_board_middle")]
nav+=function(menu,"static float menu_window_field(")+function(menu,"static MenuWindow menu_window_place(")
nav+=credits[credits.index("static SDL_FRect credit_button("):credits.index("static void draw_credits(")]

assert 'credit_original_text(slide,true,panel,&layout)' in credits
assert 'elapsed>=(credit_is_extra()?30000:10000)' in credits
assert 'if(action==CREDIT_LINK && credit_is_team() && album.team_link.w>0) SDL_OpenURL(CREDIT_TEAM_URL);' in credits
assert credits.count('SDL_OpenURL(')==1
assert 'credit_discard_sierra();' in credits
assert 'credit_discard_faces();credit_face_density=0;credit_face_scale=0;' in credits

compiler=shlex.split(os.environ.get("CC","cc"))
with tempfile.TemporaryDirectory(prefix="arcanum-credits-typography-") as name:
    path=Path(name)
    # Match the actual engine translation unit: STB implementation already
    # included through its source-relative path, no artificial STB include dir.
    stb_start=source.index("#define STB_TRUETYPE_IMPLEMENTATION\n")
    stb_end=source.index("\n",source.index('#include ',stb_start))
    native_prelude=source[stb_start:stb_end]+"\n"
    probe='#include "modern_credit_sierra.h"\nint main(void){int w,h;return credit_sierra_pixels(NULL,&w,&h)!=NULL;}\n'
    for prelude in (native_prelude, ""):
        (path/"sierra_include.c").write_text(prelude+probe,encoding="utf-8")
        subprocess.run([*compiler,"-std=c17","-Werror","-c","-I"+str(src),str(path/"sierra_include.c"),"-o",str(path/"sierra_include.o")],check=True)
    print("PASS Sierra helper compiles with production-relative STB path/implementation and standalone, no STB include flag")
    (path/"font_source.inc").write_text(font,encoding="utf-8")
    (path/"face_source.inc").write_text(face,encoding="utf-8")
    (path/"navigation_source.inc").write_text(nav,encoding="utf-8")
    (path/"stb.c").write_text('#define STB_TRUETYPE_IMPLEMENTATION\n#include "stb_truetype.h"\n',encoding="utf-8")
    common=[*compiler,"-std=c17","-I"+str(stb),"-I"+str(src),"-I"+name]
    subprocess.run([*common,"-w","-c",str(path/"stb.c"),"-o",str(path/"stb.o")],check=True)
    subprocess.run([*common,"-Wall","-Wextra","-Werror","-Wno-unused-function",str(root/"tests/credits_typography_probe.c"),
                    str(path/"stb.o"),"-lm","-o",str(path/"test")],check=True)
    subprocess.run([str(path/"test"),str(root/"game/modern-ui/Book.ttf"),str(root/"game/modern-ui/Heading.ttf")],check=True)

    subprocess.run([*common,"-Wall","-Wextra","-Werror",str(root/"tests/credits_navigation_probe.c"),"-lm","-o",str(path/"nav")],check=True)
    subprocess.run([str(path/"nav")],check=True)
