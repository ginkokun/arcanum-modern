#!/usr/bin/env python3
"""Check replacement-media preferences, movie fallback and exported labels without game data."""
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "source/src"

SDL_HEADER = r'''
#pragma once
#include <stdbool.h>
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef uint64_t Uint64;
typedef struct { int type; size_t size; } SDL_PathInfo;
enum { SDL_PATHTYPE_FILE=1 };
bool SDL_GetPathInfo(const char*, SDL_PathInfo*);
bool SDL_RenamePath(const char*, const char*);
uint64_t SDL_GetPerformanceCounter(void);
#define SDL_strlen strlen
#define SDL_strchr strchr
#define SDL_strncmp strncmp
#define SDL_tolower tolower
#define SDL_strcasecmp strcasecmp
#define SDL_strncasecmp strncasecmp
#define SDL_snprintf snprintf
'''

MOVIE_HEADER = r'''
#pragma once
#include <SDL3/SDL.h>
typedef unsigned GameMovieFlags;
enum { GAME_MOVIE_FADE_IN=1, GAME_MOVIE_FADE_OUT=2, GAME_MOVIE_IGNORE_KEYBOARD=4, GAME_MOVIE_NO_FINAL_FLIP=8 };
enum { TIG_MOVIE_FADE_IN=16, TIG_MOVIE_FADE_OUT=32, TIG_MOVIE_IGNORE_KEYBOARD=64, TIG_MOVIE_NO_FINAL_FLIP=128 };
enum { TIG_OK=0, TIG_MAX_PATH=260 };
void gmovie_play_path(const char*, GameMovieFlags, int);
bool tig_file_extract(const char*, char*);
int tig_movie_play(const char*, unsigned, int);
'''

PROBE = r'''
#include <assert.h>
#include <sys/stat.h>
#include "game/gmovie.h"
#include "game/mes.h"
#include "ui/modern_media.h"
bool mes_load(const char* name, int* handle){(void)name;(void)handle;return false;}
bool mes_search(int handle, MesFileEntry* entry){(void)handle;(void)entry;return false;}
void mes_unload(int handle){(void)handle;}
static int locks, extracted, originals, replacements;
static bool refuse_rename, refuse_movie;
bool SDL_GetPathInfo(const char* name, SDL_PathInfo* info){
    struct stat s;
    if(stat(name,&s)!=0)return false;
    *info=(SDL_PathInfo){S_ISREG(s.st_mode)?SDL_PATHTYPE_FILE:0,(size_t)s.st_size};
    return true;
}
bool SDL_RenamePath(const char* a,const char* b){return !refuse_rename && rename(a,b)==0;}
uint64_t SDL_GetPerformanceCounter(void){return 1234;}
void gsound_lock(void){assert(locks++==0);}
void gsound_unlock(void){assert(--locks==0);}
bool tig_file_extract(const char* name,char* path){
    assert(strcmp(name,"movies\\test.bik")==0);
    strcpy(path,"original.bik");
    ++extracted;
    return true;
}
int tig_movie_play(const char* path,unsigned flags,int track){
    assert(locks==1 && flags==(TIG_MOVIE_FADE_IN|TIG_MOVIE_NO_FINAL_FLIP) && track==3);
    if(strcmp(path,"modern-ui/hd-movies/test.bik")==0){++replacements;return refuse_movie?-1:TIG_OK;}
    assert(strcmp(path,"original.bik")==0);
    ++originals;
    return TIG_OK;
}
static void play(void){gmovie_play_path("movies\\test.bik",GAME_MOVIE_FADE_IN|GAME_MOVIE_NO_FINAL_FLIP,3);assert(!locks);}
static void expect(int mask)
{
    char path[260];
    assert(modern_media_portraits_enabled() == ((mask & 1) != 0));
    assert(modern_media_enabled() == ((mask & 2) != 0));
    assert(modern_media_movies_enabled() == ((mask & 4) != 0));
    assert(modern_media_path(MODERN_MEDIA_PORTRAIT,"face.bmp",0,path,sizeof(path)) == ((mask & 1) != 0));
    assert(modern_media_path(MODERN_MEDIA_ICON,"item.art",0,path,sizeof(path)) == ((mask & 2) != 0));
    assert(!modern_media_path(MODERN_MEDIA_PORTRAIT,"missing.bmp",0,path,sizeof(path)));
    assert(!modern_media_path(MODERN_MEDIA_ICON,"missing.art",0,path,sizeof(path)));
    play();
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    assert(replacements == ((mask & 4) != 0));
    assert(originals == ((mask & 4) == 0) && extracted == originals);
#else
    assert(!replacements && originals == 1 && extracted == 1);
#endif
}
int main(int argc,char** argv)
{
    assert(argc==3);
    int mask=argv[1][0]-'0';
    assert(mask>=0 && mask<=7);
    expect(mask);
    switch (argv[2][0]) {
    case 'p':
        assert(modern_media_portraits_set((mask & 1) == 0));
        break;
    case 'i':
        assert(modern_media_set((mask & 2) == 0));
        break;
    case 'v':
        assert(modern_media_movies_set((mask & 4) == 0));
        break;
    case '=':
        assert(modern_media_set((mask & 2) != 0));
        break;
    case 'x':
        refuse_rename=true;
        assert(!modern_media_portraits_set((mask & 1) == 0));
        assert(!modern_media_set((mask & 2) == 0));
        assert(!modern_media_movies_set((mask & 4) == 0));
        assert(modern_media_portraits_enabled() == ((mask & 1) != 0));
        assert(modern_media_enabled() == ((mask & 2) != 0));
        assert(modern_media_movies_enabled() == ((mask & 4) != 0));
        break;
    case 'f':
        refuse_movie=true;
        play();
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
        assert(replacements==2 && originals==1 && extracted==1);
#endif
        break;
    default:
        break;
    }
    return 0;
}
'''


def pad_test(tmp):
    source = (SRC / "ui/modern_gamepad_ui.inc").read_text()
    functions = '\n'.join(re.search(
        rf'^static [^\n]+ {name}\([^\n]*\)\n\{{.*?^\}}',
        source, re.M | re.S,
    ).group() for name in ("pad_graphics", "pad_options", "pad_value_pair", "pad_move_focus"))
    code = r'''
#include <assert.h>
#include <stdbool.h>
#include <float.h>
#include <math.h>
#include <stdio.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {SDL_FRect rect;int action,x,y;} PadFocus;
enum {PAD_FOCUS_CAPACITY=4,MM_WINDOW_OPTIONS=1,INTGAME_MODE_QUANTITY=2,TIG_MESSAGE_MOUSE_MOVE=0};
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define ARC_MOVIE_REPLACEMENT_LAYER
static PadFocus pad_focus_nodes[PAD_FOCUS_CAPACITY]={{{0,0,10,10},425,0,0},{{0,20,10,10},459,0,0},{{0,-20,10,10},458,0,0},{{0,40,10,10},429,0,0}};
static int pad_focus_count=4,pad_focus_index,options_tab=-1,pending_action=-1;
static int sheet_category,sheet_selected,sheet_page,gamepad;
static bool save_directory_open,key_gamepad,journal,pad_cursor_mode;
static bool menu_active=true,option_available=true;
static float mouse_x,mouse_y;
static bool mainmenu_ui_is_active(void){return menu_active;}
static int mainmenu_ui_window_type_get(void){return MM_WINDOW_OPTIONS;}
static bool pad_sheet(void){return false;}
static int intgame_mode_get(void){return 0;}
static bool pad_action_available(int action){(void)action;return option_available;}
static int pad_screen(void){return 0;}
static void modern_pad_log(const char* action,int a,int b){(void)action;(void)a;(void)b;}
static int native_panel(void){return 0;}
static bool native_menu(void){return menu_active;}
static int modern_pad_focus(SDL_FRect* r,int count,int index,int x,int y)
{(void)r;(void)count;(void)index;(void)x;(void)y;return 1;}
static void panel_mouse_queue(int a,int x,int y,int event){(void)a;(void)x;(void)y;(void)event;}
static void menu_hover_sound(int a){(void)a;}
static void modern_pad_menu_pulse(int* g){(void)g;}
static void sheet_select_detail(int a,int b){(void)a;(void)b;}
''' + functions + r'''
static void check(int action,int dx,int dy,int tab,bool active,bool available,int requested,int focus)
{
    pad_focus_nodes[0].action=action;
    options_tab=tab;menu_active=active;option_available=available;
    pending_action=-1;pad_focus_index=0;
    pad_move_focus(dx,dy);
    assert(pending_action==requested && pad_focus_index==focus);
}
int main(void)
{
    check(425,-1,0,-1,true,true,-1,0);
    check(425,1,0,-1,true,true,-1,0);
    check(425,1,0,-1,true,false,-1,0);
    check(425,0,1,-1,true,true,-1,1);
    check(425,0,-1,-1,true,true,-1,2);
    check(425,1,0,0,true,true,-1,1);
    check(425,1,0,-1,false,true,-1,1);
    check(429,1,0,-1,true,true,429,0);
    check(426,1,0,-1,true,true,427,0);
    check(424,1,0,-1,true,true,-1,1);
}
'''
    (tmp / "pad_probe.c").write_text(code)
    binary = tmp / "pad_probe"
    subprocess.run(shlex.split(os.environ.get("CC", "cc")) + [
        "-std=c11", "-Wall", "-Wextra", "-Werror", str(tmp / "pad_probe.c"), "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary)], cwd=tmp, check=True)



def layout_test(tmp):
    source = (SRC / "ui/modern_ui.c").read_text()
    draw = re.search(
        r"^static int draw_media_options\([^\n]*\)\n\{.*?^\}", source, re.M | re.S,
    ).group()
    # These are the surrounding production panel dimensions and placement.
    assert "fminf(1010, canvas_w - 32)" in source
    assert "options_tab < 0 ? 900 : 830" in source
    assert "int media_height = draw_media_options(ox, y + 357, ow, pending);\n        y += media_height;" in source
    code = r'''
#include <assert.h>
#include <stdbool.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
typedef struct {float x,y,w,h;} SDL_FRect;
static const char* tr(const char* fr,const char* en){(void)fr;return en;}
static bool modern_media_portraits_enabled(void){return true;}
static bool modern_media_enabled(void){return false;}
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
static bool modern_media_movies_enabled(void){return true;}
#endif
static SDL_FRect hit[3];
static int button_count;
static bool clickable[3];
static void option_button(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    (void)selected;
    static const int actions[]={458,425,459};
    static const char* labels[]={"Character portraits: Use replacements when available","Item icons: Originals only","Videos: Use replacements when available"};
    assert(button_count<3 && action==actions[button_count]);
    assert(!strcmp(label,labels[button_count]));
    clickable[button_count]=available;
    hit[button_count++]=r;
}
''' + draw + r'''
int main(void)
{
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    const int count=3;
#else
    const int count=2;
#endif
    const int sizes[][2]={{1280,720},{1280,800},{1920,1080},{3440,1440}};
    for (unsigned i=0;i<SDL_arraysize(sizes);++i) {
        float density=fmaxf(sizes[i][1]/900.0f,0.5f);
        float canvas_w=sizes[i][0]/density, canvas_h=sizes[i][1]/density;
        float panel_w=fminf(1010,canvas_w-32);
        float x=(canvas_w-panel_w)/2+64, w=panel_w-128;
        float top=(canvas_h-900)/2, footer=top+900-116;
        for (int hd=0;hd<=1;++hd) {
            float y=top+357+(hd?43:0);
            for (int pending=0;pending<=1;++pending) {
                button_count=0;
                int height=draw_media_options(x,y,w,pending);
                assert(height==55*count);
                assert(button_count==count);
                for (int j=0;j<count;++j) {
                    assert(clickable[j]==!pending);
                    assert(hit[j].x>=x && hit[j].x+hit[j].w<=x+w+0.01f);
                    assert(hit[j].x==x && hit[j].w==w);
                    assert(hit[j].y+hit[j].h<=y+height);
                    if (j) assert(hit[j-1].y+hit[j-1].h<hit[j].y);
                }
                /* Production Readability preview and display footer do not overlap. */
                assert(top+(hd?43:0)+height+504+42<=footer);
            }
        }
    }
}
'''
    (tmp / "layout.c").write_text(code)
    for flags in ([], ["-DARC_MOVIE_REPLACEMENT_LAYER"]):
        binary = tmp / "layout"
        subprocess.run(shlex.split(os.environ.get("CC", "cc")) + flags + [
            "-std=c11", "-Wall", "-Wextra", "-Werror", str(tmp / "layout.c"), "-lm", "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], cwd=tmp, check=True)


with tempfile.TemporaryDirectory(prefix="arcanum-media-") as directory:
    tmp = Path(directory)
    (tmp / "SDL3").mkdir()
    (tmp / "game").mkdir()
    (tmp / "SDL3/SDL.h").write_text(SDL_HEADER)
    (tmp / "game/gmovie.h").write_text(MOVIE_HEADER)
    (tmp / "game/mes.h").write_text(
        "typedef int mes_file_handle_t;\n#define MES_FILE_HANDLE_INVALID (-1)\n"
        "typedef struct {int num; const char* str;} MesFileEntry;\n"
        "bool mes_load(const char*, int*);\nbool mes_search(int, MesFileEntry*);\nvoid mes_unload(int);\n"
    )
    (tmp / "game/gsound.h").write_text("void gsound_lock(void);\nvoid gsound_unlock(void);\n")
    (tmp / "probe.c").write_text(PROBE)
    (tmp / "modern-ui/hd-movies").mkdir(parents=True)
    (tmp / "modern-ui/hd-movies/test.bik").touch()
    binary = tmp / "probe"
    cc = shlex.split(os.environ.get("CC", "cc")) + [
        "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(tmp), "-I", str(SRC),
    ]
    sources = [str(SRC / "ui/modern_media.c"), str(SRC / "game/gmovie.c"), str(tmp / "probe.c")]
    subprocess.run(cc + ["-DARC_MOVIE_REPLACEMENT_LAYER"] + sources + ["-o", str(binary)], check=True)
    flipped_defaults = tmp / "probe-flipped-defaults"
    subprocess.run(cc + ["-DARC_MOVIE_REPLACEMENT_LAYER", "-DARC_MEDIA_RELEASE_DEFAULTS=0"]
                   + sources + ["-o", str(flipped_defaults)], check=True)
    without_layer = tmp / "probe-without-layer"
    subprocess.run(cc + sources + ["-o", str(without_layer)], check=True)
    for folder, name in (("hd-portraits", "face.png"), ("hd-icons", "item.png")):
        (tmp / "modern-ui" / folder).mkdir()
        (tmp / "modern-ui" / folder / name).write_bytes(b"synthetic")
    legacy = tmp / "modern-ui/media.ini"
    current = tmp / "modern-ui/media-v2.ini"
    stale = tmp / "modern-ui/media.ini.tmp"
    stale.write_bytes(b"ReplacementMedia=off\n")
    v2_temporary = stale.parent / "media-v2.ini.tmp.1234.0"
    v2_temporary.write_bytes(b"another writer")

    def encoded(mask, specified=7):
        keys = ("CharacterPortraits", "ItemIcons", "HDVideos")
        return ("ReplacementPreferences=2\n" + "".join(
            f"{key}={'on' if mask & (1 << bit) else 'off'}\n"
            for bit, key in enumerate(keys) if specified & (1 << bit)
        )).encode()

    def run(mask, action="n", executable=binary):
        subprocess.run([str(executable), str(mask), action], cwd=tmp, check=True)

    run(7, executable=without_layer)
    for old, explicit in (
        (None, None), (b"ReplacementMedia=off", 0), (b"ReplacementMedia=off\n", 0),
        (b"ReplacementMedia=off\r\n", 0), (b"ReplacementMedia=off\0garbage\n", None),
        (b"ReplacementMedia=off\n\r\n", None), (b"ReplacementMedia=on\n", 7),
    ):
        if old is None:
            legacy.unlink(missing_ok=True)
        else:
            legacy.write_bytes(old)
        seed = 7 if explicit is None else explicit
        for action, bit in (("p", 1), ("i", 2), ("v", 4)):
            current.unlink(missing_ok=True)
            run(seed, "x")
            assert not current.exists()
            run(0 if explicit is None else explicit, executable=flipped_defaults)
            assert not current.exists()
            run(seed, action)
            specified = bit if explicit is None else 7
            assert current.read_bytes() == encoded(seed ^ bit, specified)
            run(seed ^ bit)
            run((seed ^ bit) & specified, executable=flipped_defaults)
            assert legacy.read_bytes() == old if old is not None else not legacy.exists()

    legacy.unlink()
    current.unlink()
    run(7, "=")
    assert current.read_bytes() == encoded(2, 2)
    run(2, executable=flipped_defaults)

    # Every explicit-on, explicit-off and absent combination across releases.
    for specified in range(8):
        for enabled in range(8):
            if enabled & ~specified:
                continue
            current.write_bytes(encoded(enabled, specified))
            run(enabled | (7 & ~specified))
            run(enabled, executable=flipped_defaults)
            assert current.read_bytes() == encoded(enabled, specified)

    # A valid independent file supersedes the shared setting, even with an absent row.
    legacy.write_bytes(b"ReplacementMedia=off\n")
    current.write_bytes(encoded(1, 3))
    run(5)
    run(1, executable=flipped_defaults)
    run(5, "v")
    assert current.read_bytes() == encoded(1)
    assert legacy.read_bytes() == b"ReplacementMedia=off\n"
    legacy.unlink()

    for mask in range(8):
        current.write_bytes(encoded(mask))
        run(mask, "x")
        assert current.read_bytes() == encoded(mask)
        for action, bit in (("p", 1), ("i", 2), ("v", 4)):
            run(mask, action)
            run(mask ^ bit)
            assert current.read_bytes() == encoded(mask ^ bit)
            current.write_bytes(encoded(mask))
    current.write_bytes(encoded(7))
    run(7, "f")
    for broken in (
        encoded(0) + b"bad",
        encoded(0) + b"HDVideos=on\n",
        encoded(0, 4) + b"ItemIcons=off\n",
        b"ReplacementPreferences=2\nCharacterPortraits=on\0\n",
        b"ReplacementPreferences=2\nCharacterPortraits=off",
        b"ReplacementPreferences=3\nCharacterPortraits=on\n",
    ):
        current.write_bytes(broken)
        run(7)
        run(0, executable=flipped_defaults)
        assert current.read_bytes() == broken
    assert stale.read_bytes() == b"ReplacementMedia=off\n"
    assert set(stale.parent.glob("media-v2.ini.tmp.*")) == {v2_temporary}
    assert v2_temporary.read_bytes() == b"another writer"
    pad_test(tmp)
    layout_test(tmp)
    subprocess.run([sys.executable, str(ROOT / "tests/replacement_media/menu_dispatch.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "tests/replacement_media/menu_labels.py")], check=True)

    catalogue = tmp / "english.tsv"
    subprocess.run(
        [sys.executable, str(ROOT / "tools/language-packs/pack.py"), "--export", str(catalogue)],
        cwd=ROOT, check=True,
    )
    keys = [line.split("\t")[0] for line in catalogue.read_text(encoding="utf-8").splitlines()]
    for key in ("Character portraits", "Item icons", "Videos", "Use replacements when available", "Originals only"):
        assert keys.count(key) == 1, key

print("PASS: per-release sparse defaults, legacy migration, restart, stale-file recovery, atomic failure, gamepad, movie fallback, and translation keys")
