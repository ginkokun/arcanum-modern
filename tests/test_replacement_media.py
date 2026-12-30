#!/usr/bin/env python3
"""Check replacement-media preferences, movie fallback and exported labels without game data."""
import itertools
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
#define SDL_NS_PER_SECOND 1000000000ULL
#define SDL_GetTicksNS SDL_GetPerformanceCounter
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
#include "ui/modern_movie.h"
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
void modern_movie_cancel(void){}
bool modern_movie_prepare_at(const char* path,int track,uint64_t deadline){(void)deadline;SDL_PathInfo info;assert(!locks && track==3);return SDL_GetPathInfo(path,&info);}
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
static void expect(bool on)
{
    char path[260];
    assert(modern_visual_improvements_enabled() == on);
    assert(modern_media_path(MODERN_MEDIA_PORTRAIT,"face.bmp",0,path,sizeof(path)) == on);
    assert(modern_media_path(MODERN_MEDIA_ICON,"item.art",0,path,sizeof(path)) == on);
    assert(modern_media_path(MODERN_MEDIA_INTERFACE,"Panel.f2.ART",0,path,sizeof(path)) == on);
    assert(modern_media_path(MODERN_MEDIA_SLIDE,"tale.bmp",0,path,sizeof(path)) == on);
    assert(modern_media_path(MODERN_MEDIA_WORLD_MAP,"land.bmp",0,path,sizeof(path)) == on);
    assert(!modern_media_path(MODERN_MEDIA_PORTRAIT,"missing.bmp",0,path,sizeof(path)));
    assert(!modern_media_path(MODERN_MEDIA_ICON,"missing.art",0,path,sizeof(path)));
    replacements=originals=extracted=0;
    play();
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    assert(replacements == on && originals == !on && extracted == originals);
#else
    assert(!replacements && originals == 1 && extracted == 1);
#endif
}
int main(int argc,char** argv)
{
    assert(argc==3);
    bool on=argv[1][0]=='1';
    expect(on);
    switch (argv[2][0]) {
    case 't':
        assert(modern_visual_improvements_set(!on));
        expect(!on);
        break;
    case 'x':
        refuse_rename=true;
        assert(!modern_visual_improvements_set(!on));
        expect(on);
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
    menu = (SRC / "ui/modern_ui.c").read_text()
    options_actions = re.search(
        r'^enum\s*\{\s*OPTIONS_BACK_WIDTH\b[^{}]*\};', menu, re.M
    ).group()

    functions = '\n'.join(re.search(
        rf'^static [^\n]+ {name}\([^)]*\)\n\{{.*?^\}}',
        source, re.M | re.S,
    ).group() for name in ("pad_graphics", "pad_hd_action", "pad_options", "pad_value_pair", "pad_move_focus"))
    code = r'''
#include <assert.h>
#include <stdbool.h>
#include <float.h>
#include <math.h>
#include <stdio.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {SDL_FRect rect;int action,x,y;} PadFocus;
enum {VISUAL_MASTER_ACTION=644,PAD_FOCUS_CAPACITY=4,MM_WINDOW_OPTIONS=1,INTGAME_MODE_QUANTITY=2,TIG_MESSAGE_MOUSE_MOVE=0};
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
static PadFocus pad_focus_nodes[PAD_FOCUS_CAPACITY]={{{0,0,10,10},VISUAL_MASTER_ACTION,0,0},{{0,20,10,10},449,0,0},{{0,-20,10,10},407,0,0},{{0,40,10,10},429,0,0}};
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
static bool inventory_stock_step(int* slot,int dy){(void)slot;(void)dy;assert(false);return false;}
static bool native_menu(void){return menu_active;}
static int modern_pad_focus(SDL_FRect* r,int count,int index,int x,int y)
{(void)r;(void)count;(void)index;(void)x;(void)y;return 1;}
static void panel_mouse_queue(int a,int x,int y,int event){(void)a;(void)x;(void)y;(void)event;}
static void menu_hover_sound(int a){(void)a;}
static void modern_pad_menu_pulse(int* g){(void)g;}
static void sheet_select_detail(int a,int b){(void)a;(void)b;}
''' + '\n' + options_actions + '\n' + functions + r'''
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
    check(VISUAL_MASTER_ACTION,-1,0,-1,true,true,-1,0);
    check(VISUAL_MASTER_ACTION,1,0,-1,true,true,-1,0);
    check(VISUAL_MASTER_ACTION,1,0,-1,true,false,-1,0);
    check(VISUAL_MASTER_ACTION,0,1,-1,true,true,-1,1);
    check(VISUAL_MASTER_ACTION,0,-1,-1,true,true,-1,2);
    check(VISUAL_MASTER_ACTION,1,0,0,true,true,-1,1);
    check(VISUAL_MASTER_ACTION,1,0,-1,false,true,-1,1);
    check(429,1,0,-1,true,true,429,0);
    check(426,1,0,-1,true,true,427,0);
    check(EDGE_SCROLL_MORE_ACTION,-1,0,-1,true,true,EDGE_SCROLL_LESS_ACTION,0);
    check(EDGE_SCROLL_LESS_ACTION,1,0,-1,true,true,EDGE_SCROLL_MORE_ACTION,0);
    check(EDGE_SCROLL_MORE_ACTION,1,0,-1,true,false,-1,0);
    check(EDGE_SCROLL_MORE_ACTION,1,0,0,true,true,-1,1);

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
    start = source.index("typedef struct GraphicsVisualText")
    functions = source[start:source.index("static bool graphics_page_action", start)]
    paragraph = '\n'.join(re.search(
        rf'^static [^\n]+ {name}\([^)]*\)\n\{{.*?^\}}',
        source, re.M | re.S,
    ).group() for name in ("text_measure", "text_paragraph"))
    paragraph = paragraph.replace("static int text_paragraph(", "static int measured_paragraph(", 1)
    fit = (SRC / "ui/modern_button_text.inc").read_text().split("static bool button_label(", 1)[0]
    assert "fminf(1010, canvas_w - 32)" in source
    assert "h = options ? 830 : 660;" in source
    code = r'''
#include <assert.h>
#include <stdbool.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define MENU_BUTTON_FONT 0
#define SDL_max(a,b) ((a)>(b)?(a):(b))
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int r,g,b,a;} SDL_Color;
#include <stdlib.h>
#include "modern_glyphs.h"
#include "stb_truetype.h"
typedef struct {stbtt_packedchar glyphs[GLYPH_COUNT];float size,density;} NativeFont;
static NativeFont fonts[2];
static size_t test_strlcpy(char* dst,const char* src,size_t cap)
{
    size_t len=strlen(src);
    if(cap) {
        size_t used=len<cap?len:cap-1;
        memcpy(dst,src,used);
        dst[used]=0;
    }
    return len;
}
static size_t test_strlcat(char* dst,const char* src,size_t cap)
{
    size_t len=strlen(dst);
    return len+test_strlcpy(dst+len,src,cap-len);
}
#define SDL_strlcpy test_strlcpy
#define SDL_strlcat test_strlcat
''' + fit.replace("static char button_overflow_hint[1024];", "") + r'''
typedef struct {
    struct {int mode,width,height;} selected;
    char status[160];
    int count;
} ModernGraphics;
enum { OPTIONS_BACK_WIDTH=144, GRAPHICS_PREVIOUS_PAGE_ACTION=419, GRAPHICS_NEXT_PAGE_ACTION=420, VISUAL_MASTER_ACTION=644 };
enum { EDGE_SCROLL_LESS_ACTION=700, EDGE_SCROLL_MORE_ACTION=701, SCROLL_EDGE_SPEED_MIN=50, SCROLL_EDGE_SPEED_MAX=200 };
static int scroll_edge_speed_get(void){return 100;}
static ModernGraphics modern_graphics={.selected={1,1280,800},.count=2};
static int text_scale=150,button_scale=150,graphics_page;
static float text_size(void){return 20*text_scale/100.f;}
static bool follow_camera,improved=true;
static SDL_Color GOLD,MUTED,UI_RED;
static struct { int action; SDL_FRect rect; bool available,selected; const char* label; } buttons[40];
static unsigned count;
static bool french;
static int fitted_help;
static const char* tr(const char* fr,const char* en){return french?fr:en;}
static bool modern_visual_improvements_enabled(void){return improved;}
#ifdef ARC_HD_SLICE
static bool modern_graphics_safe(void){return true;}
#endif
static bool measure_help, saw_camera_help, saw_media_help;
static void check_help_text(const char* text)
{
    if(!strcmp(text,tr("Les touches vous déplacent.","Movement keys move you."))
        || !strcmp(text,tr("Les touches déplacent la vue.","Movement keys pan the view.")))saw_camera_help=true;
    if(!strcmp(text,tr("Désactivé, le jeu retrouve son aspect d’origine.","Off brings back the original look.")))saw_media_help=true;
}
static void option_button(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    assert(count<SDL_arraysize(buttons) && *label);
    buttons[count].action=action;
    buttons[count].rect=r;
    buttons[count].available=available;
    buttons[count].label=label;
    buttons[count++].selected=selected;
}
static void button(SDL_FRect r,int action,const char* label,int unused,bool selected,bool available)
{
    (void)unused;
    option_button(r,action,label,selected,available);
}
static void option_section(float x,float y,float w,const char* label){(void)x;(void)y;(void)w;(void)label;}
static void button_label(int font,const char* text,SDL_FRect rect,bool center,SDL_Color color)
{
    (void)center;(void)color;
    if(measure_help && font==0 && *text) {
        ButtonTextLayout layout=button_text_layout(font,text,rect.w,rect.h);
        if(layout.shortened || layout.height>rect.h+.01f) {
            fprintf(stderr,"does not fit: %s (%g x %g, font %g, density %g)\n",
                text,rect.w,rect.h,fonts[0].size,fonts[0].density);
            abort();
        }
        fitted_help++;
        check_help_text(text);
    }
}
static void text_draw(int font,const char* text,float x,float y,SDL_Color color)
{(void)font;(void)text;(void)x;(void)y;(void)color;}
static void option_choice(float x,float y,float width,const char* label,const char* value,int l,int r,bool left,bool right,bool enabled)
{
    (void)value;
    option_button((SDL_FRect){x+width/2,y,36,38},l,label,false,left&&enabled);
    option_button((SDL_FRect){x+width-36,y,36,38},r,label,false,right&&enabled);
}
static float option_label_width(float w){return fminf(300,w*.45f);}
static void rule(float x,float y,float w,SDL_Color c){(void)x;(void)y;(void)w;(void)c;}
static void option_stepper(float x,float y,float width,const char* value,int l,int r,bool left,bool right,bool enabled)
{
    option_button((SDL_FRect){x+width/2,y,36,38},l,value,false,left&&enabled);
    option_button((SDL_FRect){x+width-36,y,36,38},r,value,false,right&&enabled);
}
''' + paragraph + r'''
static int text_paragraph(int font,float height,const char* text,SDL_FRect rect,int offset,SDL_Color color,bool center)
{
    int lines=measured_paragraph(font,height,text,rect,offset,color,center);
    if(measure_help && rect.h>0) {
        assert(lines*height<=rect.h+.01f);
        fitted_help++;
        check_help_text(text);
    }
    return lines;
}
''' + functions + r'''
/* The rows themselves are drawn from modern_map_startup.inc; hd_files/check.py runs those. */
static int graphics_hd_rows(GraphicsHdRow* rows)
{
    memset(rows,0,sizeof(*rows));
    rows->row=(GraphicsRow){.action=704,.label="HD",.help=tr("Vous pouvez jouer pendant le téléchargement.","You can play during the download."),
        .value=tr("Télécharger","Download"),.available=improved,.size="1440",.size_action=705,.size_available=true};
    return 1;
}
static int find(int action)
{
    for(unsigned i=0;i<count;i++)if(buttons[i].action==action)return (int)i;
    return -1;
}
static void check_button_bounds(float x,float w)
{
    for(unsigned j=0;j<count;j++){
        SDL_FRect a=buttons[j].rect;
        assert(a.x>=x && a.y>=130 && a.x+a.w<=x+w+.01f && a.y+a.h<=830);
        for(unsigned k=0;k<j;k++){
            SDL_FRect b=buttons[k].rect;
            assert(a.x+a.w<=b.x+.01f || b.x+b.w<=a.x+.01f || a.y+a.h<=b.y+.01f || b.y+b.h<=a.y+.01f);
        }
    }
}
static void pack_help_font(unsigned char* bytes,float density,int scale)
{
    const int side=2048;
    unsigned char* pixels=calloc(side*side,1);
    int points[GLYPH_COUNT];
    stbtt_pack_context pack;
    assert(pixels && stbtt_PackBegin(&pack,pixels,side,side,0,1,NULL));
    fonts[0].size=20*scale/100.0f;
    fonts[0].density=density;
    for(int i=0;i<GLYPH_COUNT;i++)
        points[i]=i<LATIN_COUNT?i+GLYPH_FIRST:
            i<LATIN_COUNT+CYRILLIC_COUNT?i-LATIN_COUNT+CYRILLIC_FIRST:0x2116;
    stbtt_pack_range range={0};
    range.font_size=fonts[0].size*density;
    range.array_of_unicode_codepoints=points;
    range.num_chars=GLYPH_COUNT;
    range.chardata_for_range=fonts[0].glyphs;
    assert(stbtt_PackFontRanges(&pack,bytes,0,&range,1));
    stbtt_PackEnd(&pack);
    fonts[1]=fonts[0];
    free(pixels);
}
int main(int argc,char** argv)
{
    assert(argc==2);
    FILE* file=fopen(argv[1],"rb");
    assert(file && fseek(file,0,SEEK_END)==0);
    long size=ftell(file);
    assert(size>0 && fseek(file,0,SEEK_SET)==0);
    unsigned char* bytes=malloc(size);
    assert(bytes && fread(bytes,1,size,file)==(size_t)size);
    fclose(file);
    const int sizes[][2]={{1280,720},{1280,800},{1920,1080},{3440,1440}};
    for (unsigned i=0;i<SDL_arraysize(sizes);++i) {
        float density=fmaxf(sizes[i][1]/900.0f,0.5f);
        float canvas_w=sizes[i][0]/density;
        float panel_w=fminf(1010,canvas_w-32);
        float x=(canvas_w-panel_w)/2+64, w=panel_w-128;
        for(int scale=100;scale<=150;scale+=50) {
            pack_help_font(bytes,density,scale);
            measure_help=true;
            for(int locale=0;locale<2;locale++)
                for(int camera=0;camera<2;camera++) {
                    french=locale!=0;follow_camera=camera!=0;
                    for(int page=0;page<2;page++) {
                        graphics_page=page;count=0;fitted_help=0;saw_camera_help=saw_media_help=false;
                        draw_graphics_options(x,0,w,false);
                        assert(fitted_help>=2);
                        assert(page==0?saw_camera_help:saw_media_help);
                        check_button_bounds(x,w);
                    }
                }
        }
        measure_help=false;
        french=false;follow_camera=false;
        for(int variant=0;variant<3;variant++){
            count=0;improved=variant!=1;
            graphics_page=0;
            draw_graphics_options(x,0,w,variant==2);
            if(variant==2){
                assert(find(414)<0 && find(VISUAL_MASTER_ACTION)<0 && count==4);
                continue;
            }
            assert(find(414)>=0 && buttons[find(414)].rect.y<400);
            assert(buttons[find(429)].available);
            assert(find(VISUAL_MASTER_ACTION)<0 && find(704)<0);
            assert(!buttons[find(419)].available && buttons[find(420)].available);
            check_button_bounds(x,w);
            count=0;graphics_page=1;
            draw_graphics_options(x,0,w,false);
            assert(find(414)<0 && find(429)<0);
            assert(buttons[find(419)].available && !buttons[find(420)].available);
            assert(find(VISUAL_MASTER_ACTION)>=0 && buttons[find(VISUAL_MASTER_ACTION)].available);
            assert(find(425)<0 && find(458)<0 && find(459)<0 && find(646)<0 && find(647)<0 && find(648)<0);
            assert(buttons[find(704)].available==improved && buttons[find(705)].available);
            check_button_bounds(x,w);
        }
    }
    free(bytes);
}
'''
    (tmp / "layout.c").write_text(code)
    (tmp / "layout_stb.c").write_text('#define STB_TRUETYPE_IMPLEMENTATION\n#include "stb_truetype.h"\n')
    compiler = shlex.split(os.environ.get("CC", "cc"))
    include = ["-I" + str(SRC / "ui"), "-I" + str(ROOT / "source/third_party/stb")]
    stb = tmp / "layout_stb.o"
    subprocess.run(compiler + include + ["-w", "-c", str(tmp / "layout_stb.c"), "-o", str(stb)], check=True)
    for flags in ([], ["-DARC_HD_SLICE", "-DARC_MOVIE_REPLACEMENT_LAYER"]):
        binary = tmp / "layout"
        subprocess.run(compiler + flags + include + [
            "-std=c11", "-Wall", "-Wextra", "-Werror", str(tmp / "layout.c"), str(stb), "-lm", "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary), str(ROOT / "game/modern-ui/Book.ttf")], cwd=tmp, check=True)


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
    (tmp / "ui").mkdir()
    (tmp / "ui/modern_subtitles.h").write_text(
        "typedef struct ModernSubtitles ModernSubtitles;\n"
        "static inline void modern_subtitles_prepare_movie(const char* p, int t){(void)p;(void)t;}\n"
        "static inline ModernSubtitles* modern_subtitles_take_movie(void){return 0;}\n"
        "static inline void modern_subtitles_close(ModernSubtitles* s){(void)s;}\n")
    (tmp / "probe.c").write_text(PROBE)
    (tmp / "modern-ui/hd-movies").mkdir(parents=True)
    (tmp / "modern-ui/hd-movies/test.bik").touch()
    binary = tmp / "probe"
    cc = shlex.split(os.environ.get("CC", "cc")) + [
        "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(tmp), "-I", str(SRC),
    ]
    sources = [str(SRC / "ui/modern_media.c"), str(SRC / "game/gmovie.c"), str(tmp / "probe.c")]
    subprocess.run(cc + ["-DARC_MOVIE_REPLACEMENT_LAYER"] + sources + ["-o", str(binary)], check=True)
    without_layer = tmp / "probe-without-layer"
    subprocess.run(cc + sources + ["-o", str(without_layer)], check=True)
    for folder, name in (("hd-portraits", "face.png"), ("hd-icons", "item.png"), ("hd-interface", "panel.f2.png"),
                         ("hd-slides", "tale.png"), ("hd-worldmap", "land.png")):
        (tmp / "modern-ui" / folder).mkdir()
        (tmp / "modern-ui" / folder / name).write_bytes(b"synthetic")
    legacy = tmp / "modern-ui/media.ini"
    current = tmp / "modern-ui/media-v2.ini"
    visual = tmp / "modern-ui/visual.ini"
    stale = tmp / "modern-ui/media.ini.tmp"
    stale.write_bytes(b"ReplacementMedia=off\n")
    visual_temporary = stale.parent / "visual.ini.tmp.1234.0"
    visual_temporary.write_bytes(b"another visual writer")
    on = b"VisualPreferences=1\nImprovedGraphics=on\n"
    off = b"VisualPreferences=1\nImprovedGraphics=off\n"

    def encoded(*kinds):
        names = ("CharacterPortraits", "ItemIcons", "HDVideos")
        return ("ReplacementPreferences=2\n" + "".join(
            f"{name}={kind}\n" for name, kind in zip(names, kinds) if kind)).encode()

    def run(enabled, action="n", executable=binary):
        subprocess.run([str(executable), str(int(enabled)), action], cwd=tmp, check=True)

    # Nothing is written until the player chooses, and a failed write changes nothing.
    run(True, executable=without_layer)
    run(True, "x")
    run(True, "f")
    assert not visual.exists()
    run(True, "t")
    assert visual.read_bytes() == off
    run(False, "x")
    assert visual.read_bytes() == off
    run(False, "t")
    assert visual.read_bytes() == on
    run(True)

    # Without an own choice the switches of earlier versions decide: off only
    # if every replacement was off. One kind alone can no longer be stuck off.
    for own in (None, b"VisualPreferences=1\nDetailedMaps=off\n", off + b"HDVideos=off\n", on + b"bad",
                b"VisualPreferences=1\nImprovedGraphics=off", b"VisualPreferences=2\nImprovedGraphics=off\n"):
        visual.unlink(missing_ok=True)
        if own is not None:
            visual.write_bytes(own)
        for kinds in itertools.product((None, "on", "off"), repeat=3):
            current.write_bytes(encoded(*kinds))
            run(kinds != ("off",) * 3)
        for broken in (encoded("off", "off", "off") + b"bad", encoded("off", "off", "off")[:-1],
                       b"ReplacementPreferences=2\nHDVideos=off\nItemIcons=off\nCharacterPortraits=off\n"):
            current.write_bytes(broken)
            run(True)
        # The newer of the two files counts.
        legacy.write_bytes(b"ReplacementMedia=off\n")
        current.write_bytes(encoded("on", None, None))
        run(True)
        current.unlink()
        for old, enabled in (
            (b"ReplacementMedia=off", False), (b"ReplacementMedia=off\n", False), (b"ReplacementMedia=off\r\n", False),
            (b"ReplacementMedia=off\0garbage\n", True), (b"ReplacementMedia=off\n\r\n", True), (b"ReplacementMedia=on\n", True),
        ):
            legacy.write_bytes(old)
            run(enabled)
        legacy.unlink()

    # The own choice wins over all of them, and they stay untouched for an older version.
    earlier = encoded("off", "off", "off")
    current.write_bytes(earlier)
    legacy.write_bytes(b"ReplacementMedia=off\n")
    visual.unlink()
    run(False, "t")
    run(True)
    assert visual.read_bytes() == on
    for own, enabled in ((on, True), (off, False)):
        for maps in (b"", b"DetailedMaps=on\n", b"DetailedMaps=off\n"):
            for kinds in (("off",) * 3, ("on",) * 3, ("on", "off", "off")):
                current.write_bytes(encoded(*kinds))
                visual.write_bytes(own + maps)
                run(enabled)
    current.write_bytes(earlier)
    run(False, "t")
    assert current.read_bytes() == earlier and legacy.read_bytes() == b"ReplacementMedia=off\n"

    assert stale.read_bytes() == b"ReplacementMedia=off\n"
    assert set(stale.parent.glob("visual.ini.tmp.*")) == {visual_temporary}
    assert visual_temporary.read_bytes() == b"another visual writer"
    pad_test(tmp)
    layout_test(tmp)
    subprocess.run([sys.executable, str(ROOT / "tests/replacement_media/menu_dispatch.py")], check=True)

    catalogue = tmp / "english.tsv"
    subprocess.run(
        [sys.executable, str(ROOT / "tools/language-packs/pack.py"), "--export", str(catalogue)],
        cwd=ROOT, check=True,
    )
    keys = [line.split("\t")[0] for line in catalogue.read_text(encoding="utf-8").splitlines()]
    for key in ("Improved graphics", "Visual enhancements", "Off brings back the original look.",
                "HD textures", "HD artwork", "HD movies", "HD maps", "HD world textures", "Download all", "Edge scroll speed"):
        assert keys.count(key) == 1, key

print("PASS: one graphics switch, choices of earlier versions, atomic failure, gamepad, movie fallback, and translation keys")
