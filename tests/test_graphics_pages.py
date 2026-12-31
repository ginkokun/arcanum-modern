#!/usr/bin/env python3
"""Exercise the actual ordinary Graphics page layout and page event functions.

Synthetic glyph metrics and authored display/settings values; no SDL/game, real
font, media service, graphics state changes or actual setting actions.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'source/src/ui/modern_ui.c').read_text()
pad=(root/'source/src/ui/modern_gamepad_ui.inc').read_text()
text=(root/'source/src/ui/modern_button_text.inc').read_text()
pad_core=(root/'source/src/ui/modern_gamepad.c').read_text()

def section(s,a,b):
    start=s.index(a)
    return s[start:s.index(b,start)]

controls=section(src,'static void option_button(', '#ifdef ARC_HD_SLICE')
pages=section(src,'enum { OPTIONS_BACK_WIDTH', 'static void draw_menu(')
keyboard=section(src,'static bool graphics_keyboard_event(', '// clang-format off')
pad_branch=section(pad,'        /* Visit the remaining Graphics or binding page', '        pad_select_tab(options_actions')
pad_collect=section(pad,'static void pad_focus_add(', '/* Resolve the same node that Confirm')
pad_move=section(pad,'static void pad_move_focus(', 'static void pad_activate_focus(')
pad_nearest=section(pad_core,'int modern_pad_focus(', 'bool modern_pad_detect_swap_confirm(')
text_layout=section(text,'typedef struct ButtonTextLayout', 'static bool button_label')
# Assert the product path calls the actual functions extracted below; no detached mock layout.
assert 'h = options ? 830 : 660;' in src and 'float frame_h = h;' in src
assert 'draw_graphics_options(ox, y, ow, pending);' in src
assert 'if (type == MM_WINDOW_OPTIONS && graphics_page_action(action)) return;' in src
assert 'draw_autopick_help(help, ox, row, ow, y + frame_h);' in src
assert 'graphics_page = 0;\n            graphics_keyboard_focus = -1;' in src
assert 'n->action == (graphics_page ? GRAPHICS_PREVIOUS_PAGE_ACTION : GRAPHICS_NEXT_PAGE_ACTION)' in pad

code=r'''
#include <assert.h>
#include <float.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define MENU_BUTTON_FONT 5
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int r,g,b,a;} SDL_Color;
static SDL_Color GOLD={1,1,1,1}, MUTED={0,0,0,1}, UI_RED={2,0,0,1};
typedef struct {float xadvance,xoff,xoff2,yoff,yoff2;int x0,x1,y0,y1;} stbtt_packedchar;
typedef struct {float size,density;stbtt_packedchar glyphs[2];} NativeFont;
static NativeFont fonts[6];
static int glyph_index(int c) { return c==' '?0:1; }
static int codepoint(const char** p) {
    unsigned char c=(unsigned char)*(*p)++;
    if(c>=128) {while(((unsigned char)**p&0xc0)==0x80)++*p;}
    return c;
}
static size_t SDL_strlcpy(char* dst,const char* src,size_t cap) {
    size_t n=strlen(src); if(cap){size_t copy=n<cap-1?n:cap-1;memcpy(dst,src,copy);dst[copy]=0;}return n;
}
static size_t SDL_strlcat(char* dst,const char* src,size_t cap) {
    size_t n=strlen(dst);return n+SDL_strlcpy(dst+n,src,cap-n);
}
static int options_tab=-1, graphics_page,graphics_keyboard_focus=-1,text_scale=125,button_scale=125;
static bool key_gamepad,follow_camera,click_captured,graphics_page_focus_pending;
static int pressed_action=-1,pending_action=-1;
static bool language_fr, long_locale, improved=true;
static float text_size(void) {return 20*text_scale/100.f;}
typedef struct {int mode,width,height;} Display;
typedef struct {Display selected;int count; unsigned deadline;char status[128];} ModernGraphics;
static ModernGraphics modern_graphics={.selected={0,3440,1440},.count=2};
enum {VISUAL_MASTER_ACTION=644};
static bool modern_visual_improvements_enabled(void){return improved;}
#ifdef ARC_HD_SLICE
static bool modern_graphics_safe(void){return true;}
#endif
enum {SCROLL_EDGE_SPEED_MIN=50,SCROLL_EDGE_SPEED_MAX=200};
static int scroll_edge_speed_get(void){return 100;}
static const char* tr(const char* fr,const char* en){
    if(long_locale) {
        if(strcmp(en,"Off brings back the original look.")==0)return "Si está desactivado, el juego recupera por completo su aspecto original.";
        if(strcmp(en,"The original look. HD textures are kept.")==0)return "Aspecto original. Las texturas HD descargadas se conservan en el disco.";
    }
    return language_fr?fr:en;
}
typedef struct {SDL_FRect rect;int action;bool enabled;} Button;
static Button buttons[64];static int button_count;
typedef struct {SDL_FRect r;char txt[1024];} Label;
static Label labels[128];static int label_count;
static float outer_x,outer_y,outer_w;
static bool shortened,compare_game_spacing;
static int shortened_count;
static void check_rect(SDL_FRect r){
    assert(r.w>0 && r.h>0 && r.x>=outer_x-.01f && r.y>=outer_y-.01f);
    assert(r.x+r.w<=outer_x+outer_w+.01f && r.y+r.h<=outer_y+830+.01f);
}
static bool intersects(SDL_FRect a,SDL_FRect b){
    return a.x<b.x+b.w-.01f && b.x<a.x+a.w-.01f && a.y<b.y+b.h-.01f && b.y<a.y+a.h-.01f;
}
static void button(SDL_FRect r,int action,const char* label,int icon,bool selected,bool available){
    (void)label;(void)icon;(void)selected;check_rect(r);assert(button_count<64);
    for(int i=0;i<button_count;i++)assert(!intersects(r,buttons[i].rect));
    buttons[button_count++]=(Button){r,action,available};
}
static SDL_Color menu_control_color(SDL_FRect r,bool selected,bool available){(void)r;(void)selected;return available?GOLD:MUTED;}
static float ruled=-1;static int rules,brightened,fill_count;static SDL_FRect fills[4];
static void rule(float x,float y,float w,SDL_Color c){(void)x;(void)w;(void)c;ruled=y;rules++;}
static void fill(SDL_FRect r,SDL_Color c){(void)c;assert(fill_count<4);fills[fill_count++]=r;}
typedef enum {BRASS_MENU=1} Brass;
static void* main_menu_texture=&brightened;
static const SDL_Color TAB_GOLD={255,214,120,255};
static void brighten_plaque(SDL_FRect r,Brass b){check_rect(r);assert(b==BRASS_MENU);brightened++;}
typedef struct {const char *label,*text;int value,maximum;bool enabled,numeric;} ModernOption;
'''+text_layout+r'''
static bool button_label(int font,const char* str,SDL_FRect r,bool center,SDL_Color color){
    (void)center;(void)color;if(!*str)return false;check_rect(r);
    ButtonTextLayout l=button_text_layout(font,str,r.w,r.h);
    if(l.shortened || l.height>r.h+.01f) {if(!compare_game_spacing)fprintf(stderr,"text fit: %s (%f x %f, height %f)\n",str,r.w,r.h,l.height);shortened=true;shortened_count++;}
    assert(label_count<128);labels[label_count].r=r;SDL_strlcpy(labels[label_count++].txt,str,1024);
    return l.shortened;
}
static int text_paragraph(int font,float line_height,const char* str,SDL_FRect r,int offset,SDL_Color color,bool center){
    (void)offset;(void)color;(void)center;if(r.h>0)check_rect(r);
    float used=0;int lines=1;const char* q=str;
    while(*q) {int c=codepoint(&q);float advance=fonts[font].glyphs[glyph_index(c)].xadvance;
        if(used+advance>r.w){lines++;used=0;}used+=advance;}
    if(r.h<=0)return lines;
    assert(lines*line_height<=r.h+.01f);
    labels[label_count].r=r;SDL_strlcpy(labels[label_count++].txt,str,1024);
    return lines;
}
'''+controls+pages+r'''
enum {MM_WINDOW_OPTIONS=1,SDL_EVENT_KEY_DOWN=1,SDL_EVENT_KEY_UP=2,SDL_KMOD_CTRL=1,SDL_KMOD_ALT=2,SDL_KMOD_GUI=4,SDL_KMOD_SHIFT=8,SDL_SCANCODE_TAB=1,SDL_SCANCODE_RETURN=2,SDL_SCANCODE_SPACE=3};
typedef int SDL_Scancode;
typedef struct {int type;struct{int mod,scancode;bool repeat;}key;}SDL_Event;
static bool native_menu(void){return true;}
static int mainmenu_ui_window_type_get(void){return MM_WINDOW_OPTIONS;}
static bool save_directory_open,confirming_menu;
'''+keyboard+r'''
enum {ROWS_USUAL,ROWS_LONG,ROWS_DONE,ROWS_NOTHING};
static int rows_state;
/* The texts of modern_map_startup.inc for the states that take the most room. */
static int graphics_hd_rows(GraphicsHdRow* rows)
{
    static const char* const en[][5][2]={
        {{"6.2 GB to download  ·  Free 102.4 GB","Download all"},{"Installed",""},{"Portraits, story slides  ·  412 MB","Download"},{"Suits this screen  ·  5.8 GB","Download"},{"Created on this computer, 5 to 10 min  ·  8.0 GB","Create"}},
        {{"6.2 GB to download. 10.3 GB more space is needed.","Download all"},{"Using original textures: this scene does not support HD.",""},{"Portraits, story slides  ·  Downloading in the background","Cancel 100%"},{"Press again to delete 10.3 GB.","Delete?"},{"Generation stopped; you can resume here.","Create"}},
        {{"Everything is installed  ·  Free 102.4 GB","Download all"},{"Installed",""},{"Portraits, story slides  ·  Installed, 412 MB","Delete"},{"Suits this screen  ·  Installed, 5.8 GB","Delete"},{"Ready, 7.9 GB",""}},
        {{"Nothing is available for download yet.","Download all"},{"Installed",""},{"Portraits, story slides  ·  Not available yet","Download"},{"Suits this screen  ·  Not available yet","Download"},{"Created on this computer, 5 to 10 min  ·  8.0 GB","Create"}}};
    static const char* const fr[][5][2]={
        {{"6,2 Go à télécharger  ·  Libre : 102,4 Go","Tout télécharger"},{"Installé",""},{"Portraits, illustrations de l’histoire  ·  412 Mo","Télécharger"},{"Convient à cet écran  ·  5,8 Go","Télécharger"},{"Créées sur cet ordinateur, 5 à 10 min  ·  8,0 Go","Créer"}},
        {{"6,2 Go à télécharger. Il manque 10,3 Go d’espace.","Tout télécharger"},{"Cet affichage ne prend pas en charge le monde HD.",""},{"Portraits, illustrations de l’histoire  ·  Téléchargement en arrière-plan","Annuler : 100 %"},{"Appuyez encore pour supprimer 10,3 Go.","Supprimer ?"},{"Génération interrompue ; reprise possible ici.","Créer"}},
        {{"Tout est installé  ·  Libre : 102,4 Go","Tout télécharger"},{"Installé",""},{"Portraits, illustrations de l’histoire  ·  Installé : 412 Mo","Supprimer"},{"Convient à cet écran  ·  Installé : 5,8 Go","Supprimer"},{"Prêtes : 7,9 Go",""}},
        {{"Rien n’est encore proposé au téléchargement.","Tout télécharger"},{"Installé",""},{"Portraits, illustrations de l’histoire  ·  Pas encore proposé","Télécharger"},{"Convient à cet écran  ·  Pas encore proposé","Télécharger"},{"Créées sur cet ordinateur, 5 à 10 min  ·  8,0 Go","Créer"}}};
    static const char* const names[2][5]={{"HD textures","HD world","HD artwork","HD movies","HD maps"},{"Textures HD","Monde HD","Illustrations HD","Vidéos HD","Cartes HD"}};
    int count=0;
    for(int i=0;i<5;i++){
#ifndef ARC_HD_SLICE
        if(i==1)continue;
#endif
        const char* const* text=(language_fr?fr:en)[rows_state][i];
        GraphicsHdRow* out=&rows[count++];memset(out,0,sizeof(*out));
        const int actions[]={702,707,703,704,706};
        SDL_strlcpy(out->help,text[0],sizeof(out->help));SDL_strlcpy(out->value,text[1],sizeof(out->value));
        out->row.action=actions[i];out->row.label=names[language_fr][i];out->row.help=out->help;out->row.value=out->value;
        out->row.available=i==0?rows_state==ROWS_USUAL:rows_state!=ROWS_NOTHING||i==4;
        out->row.warning=rows_state==ROWS_LONG && i==3;
        if(i==3){out->row.size="1080";out->row.size_action=705;out->row.size_available=rows_state!=ROWS_NOTHING;}
    }
    return count;
}
enum {PAD_FOCUS_CAPACITY=512,MM_WINDOW_CHAREDIT=2,INTGAME_MODE_QUANTITY=3,TUTORIAL_SERVICES=4,TIG_MESSAGE_MOUSE_MOVE=5};
typedef struct PadFocus {SDL_FRect rect;int action,x,y;} PadFocus;
static PadFocus pad_focus_nodes[PAD_FOCUS_CAPACITY];
static int pad_focus_count,pad_focus_index=-1,pad_draw_context=-1,key_edit=-1;
static int sheet_category,sheet_page,sheet_selected,tutorial_step,panel_region_count;
static bool tutorial_gamepad,tutorial_choosing,journal,pad_cursor_mode;
static float mouse_x,mouse_y;
static struct {bool active;} gamepad={true};
typedef struct {int kind,w,h,x,y;SDL_FRect rect;} PanelRegion;
static PanelRegion panel_regions[1];
static bool mainmenu_ui_is_active(void){return true;}
static bool play_sheet(void){return false;}
static int native_panel(void){return 0;}
static int intgame_mode_get(void){return 0;}
static int pad_screen(void){return MM_WINDOW_OPTIONS;}
static void modern_pad_log(const char* msg,int a,int b){(void)msg;(void)a;(void)b;}
static void menu_hover_sound(int action){(void)action;}
static void modern_pad_menu_pulse(void* g){(void)g;}
static void sheet_select_detail(int a,int b){(void)a;(void)b;assert(false);}
static bool inventory_stock_step(int* x,int dy){(void)x;(void)dy;assert(false);return false;}
static void panel_mouse_queue(int a,int x,int y,int event){(void)a;(void)x;(void)y;(void)event;assert(false);}
''' + pad_nearest + pad_collect + pad_move + r'''
static int options_actions[]={407,406,408,409,418};
static bool key_options_action(int action){(void)action;assert(false);return false;}
static void pad_select_tab(int action){(void)action;assert(false);}
static bool shoulder(int step){
    if(modern_graphics.deadline || key_edit>=0)return true;
'''+pad_branch+r'''
    pad_select_tab(options_actions[(options_tab+1+step+5)%5]);return true;
}
static Button* find(int action){for(int i=0;i<button_count;i++)if(buttons[i].action==action)return &buttons[i];return NULL;}
static int locate(float x,float y){for(int i=0;i<button_count;i++){Button b=buttons[i];if(b.enabled&&x>=b.rect.x&&x<b.rect.x+b.rect.w&&y>=b.rect.y&&y<b.rect.y+b.rect.h)return b.action;}return -1;}
static void click(int action){Button* b=find(action);assert(b&&b->enabled);assert(locate(b->rect.x+b->rect.w/2,b->rect.y+b->rect.h/2)==action);assert(graphics_page_action(action));}
static void simulate_draw(void){
    button_count=label_count=0;shortened=false;
    float x=outer_x+64,w=outer_w-128,y=outer_y;
    draw_graphics_options(x,y,w,modern_graphics.deadline!=0);
    if(!modern_graphics.deadline)option_button((SDL_FRect){x,y+758,144,44},405,"Done",false,true);
    assert(!shortened);
    for(int i=0;i<label_count;i++){
        SDL_FRect a=labels[i].r;
        if(a.y<outer_y+758)assert(a.y+a.h<=outer_y+758+.01f);
        for(int j=0;j<i;j++)assert(!intersects(a,labels[j].r));
        for(int j=0;j<button_count;j++){
            SDL_FRect b=buttons[j].rect;
            if(intersects(a,b))assert(a.x>=b.x-.01f && a.y>=b.y-.01f && a.x+a.w<=b.x+b.w+.01f && a.y+a.h<=b.y+b.h+.01f);
        }
    }
}
static void check_pad_reachable(void){
    pad_collect_focus();
    assert(pad_focus_count>0&&pad_focus_index>=0&&pad_focus_index<pad_focus_count);
    bool visited[PAD_FOCUS_CAPACITY]={0};int queue[PAD_FOCUS_CAPACITY],first=0,last=0;
    visited[pad_focus_index]=true;queue[last++]=pad_focus_index;
    const int dirs[4][2]={{0,-1},{0,1},{-1,0},{1,0}};
    while(first<last){
        int node=queue[first++];
        for(unsigned d=0;d<SDL_arraysize(dirs);d++){
            pad_focus_index=node;pending_action=-1;
            pad_move_focus(dirs[d][0],dirs[d][1]);
            assert(pad_focus_index>=0&&pad_focus_index<pad_focus_count);
            if(!visited[pad_focus_index]){visited[pad_focus_index]=true;queue[last++]=pad_focus_index;}
        }
    }
    for(int i=0;i<pad_focus_count;i++){if(!visited[i])fprintf(stderr,"unreachable pad action %d page %d\n",pad_focus_nodes[i].action,graphics_page);assert(visited[i]);}
    pending_action=-1;
    /* Restore focus to the actual enabled page arrow, not an arbitrary hidden node. */
    for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==(graphics_page?419:420))pad_focus_index=i;
}

static void scenario(int dw,int dh,int ts,int bs,bool fr,bool long_strings){
    float density=dh/900.f, cw=dw/density;
    outer_w=fminf(1010,cw-32);outer_x=(cw-outer_w)/2;outer_y=(900-830)/2.f;
    text_scale=ts;button_scale=bs; language_fr=fr;long_locale=long_strings;graphics_page=0;graphics_keyboard_focus=-1;
    for(int i=0;i<6;i++) {
        float size=(i==2?24.f:20.f)*(i==MENU_BUTTON_FONT?bs:ts)/100.f;
        fonts[i]=(NativeFont){.size=size,.density=1,
            .glyphs={{size*.27f,0,0,0,0,0,0,0,0},{size*.56f,0,size*.56f,-size*.84f,0,0,1,0,1}}};
    }
    rows_state=ROWS_USUAL;improved=true;modern_graphics.deadline=0;
    simulate_draw();
    assert(find(410)&&find(412)&&find(414)&&find(426)&&find(474)&&find(EDGE_SCROLL_LESS_ACTION)&&find(EDGE_SCROLL_MORE_ACTION)&&find(429)&&find(428)&&find(405));
    assert(!find(644)&&!find(702)&&!find(704));
    assert(find(410)->rect.y<find(412)->rect.y && find(412)->rect.y<find(414)->rect.y && find(414)->rect.y<find(426)->rect.y);
    assert(find(426)->rect.y<find(474)->rect.y && find(474)->rect.y<find(EDGE_SCROLL_LESS_ACTION)->rect.y && find(EDGE_SCROLL_LESS_ACTION)->rect.y<find(429)->rect.y);
    /* Page one: one control column and one row step, as in the other tabs. */
    const float column=outer_x+64+option_label_width(outer_w-128);
    const int choices[]={410,412,426,474,EDGE_SCROLL_LESS_ACTION,429};
    for(unsigned i=0;i<SDL_arraysize(choices);i++)assert(fabsf(find(choices[i])->rect.x-column)<.01f);
    const float step=find(412)->rect.y-find(410)->rect.y;
    assert(fabsf(find(474)->rect.y-find(426)->rect.y-step)<.01f);
    if(!fr)assert(fabsf(find(EDGE_SCROLL_LESS_ACTION)->rect.y-find(474)->rect.y-2*step)<.01f);
    assert(!find(419)->enabled&&find(420)->enabled);
    check_pad_reachable();
    click(420);assert(graphics_page==1);
    simulate_draw();assert(find(405)&&find(644));
    /* One switch: no kind of replacement has its own. */
    assert(!find(425)&&!find(458)&&!find(459)&&!find(646)&&!find(647)&&!find(648));
    assert(!find(446)&&!find(449)&&!find(645)); /* nor a window behind a button */
    assert(!find(410)&&!find(426)&&!find(EDGE_SCROLL_LESS_ACTION)&&!find(429)&&!find(428));
    const int rows[]={644,702,703,704,706};
    for(rows_state=ROWS_USUAL;rows_state<=ROWS_NOTHING;rows_state++){
        simulate_draw();
        float last=-1;
        for(unsigned i=0;i<SDL_arraysize(rows);i++){
            Button* b=find(rows[i]);
            if(rows[i]==706 && rows_state==ROWS_DONE){assert(!b);continue;} /* finished maps have no button */
            assert(b && b->rect.y>last);last=b->rect.y;
            assert(b->rect.y+b->rect.h<=outer_y+758);
            /* Ordinary text: every control starts in the shared column. */
            if(!fr && !long_strings && ts<=100 && bs<=100)assert(fabsf(b->rect.x-column)<.01f);
        }
        assert(find(705)->rect.y==find(704)->rect.y && find(705)->rect.x>find(704)->rect.x);
        pad_focus_index=-1;pad_collect_focus();check_pad_reachable();
        /* Sideways a row stays the same row. */
        for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==703){pad_focus_index=i;pad_move_focus(1,0);assert(pad_focus_index==i);}
    }
    /* A job that ends takes its button away; the focus stays beside it. */
    rows_state=ROWS_USUAL;simulate_draw();pad_collect_focus();
    for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==706)pad_focus_index=i;
    rows_state=ROWS_DONE;simulate_draw();pad_collect_focus();
    assert(pad_focus_nodes[pad_focus_index].action==704 || pad_focus_nodes[pad_focus_index].action==705);
    /* "Download all" switches its own button off; the focus must not reach the switch above. */
    rows_state=ROWS_USUAL;simulate_draw();pad_collect_focus();
    for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==702)pad_focus_index=i;
    rows_state=ROWS_DONE;simulate_draw();assert(!find(702)->enabled);
    for(int i=0;i<3;i++){pad_collect_focus();assert(pad_focus_nodes[pad_focus_index].action==702);}
    pad_move_focus(0,1);pad_collect_focus();assert(pad_focus_nodes[pad_focus_index].action==703);
    for(int i=0;i<pad_focus_count;i++)assert(pad_focus_nodes[i].action!=702);
    rows_state=ROWS_USUAL;simulate_draw();pad_focus_index=-1;graphics_page_focus_pending=true;
    assert(find(405)->rect.y==outer_y+758);
    assert(find(419)->enabled&&!find(420)->enabled);
    pad_collect_focus();assert(pad_focus_nodes[pad_focus_index].action==419);
    check_pad_reachable();
    /* Turning the page without the keyboard must not light the other arrow. */
    assert(graphics_keyboard_focus==-1);
    SDL_Event e={.type=SDL_EVENT_KEY_DOWN,.key={.scancode=SDL_SCANCODE_TAB}};
    for(int i=0;i<button_count&&graphics_keyboard_focus!=419;i++)assert(graphics_keyboard_event(&e));
    e.key.scancode=SDL_SCANCODE_RETURN;
    assert(graphics_keyboard_focus==419&&graphics_keyboard_event(&e)&&pending_action==419);
    assert(graphics_page_action(pending_action));pending_action=-1;assert(graphics_page==0);
    /* The keyboard's focus moves to the arrow that still works. */
    assert(graphics_keyboard_focus==420);
    simulate_draw();pad_collect_focus();assert(pad_focus_nodes[pad_focus_index].action==420);
    assert(shoulder(1)&&pending_action==420&&graphics_page_action(pending_action));pending_action=-1;
    simulate_draw();pad_collect_focus();assert(pad_focus_nodes[pad_focus_index].action==419);
    assert(shoulder(-1)&&pending_action==419&&graphics_page_action(pending_action));pending_action=-1;
    simulate_draw();
    /* Tab through actual registered actions, then activate next page. */
    graphics_keyboard_focus=-1;e.key.scancode=SDL_SCANCODE_TAB;
    for(int i=0;i<button_count&&graphics_keyboard_focus!=420;i++)assert(graphics_keyboard_event(&e));
    assert(graphics_keyboard_focus==420);e.key.scancode=SDL_SCANCODE_RETURN;
    assert(graphics_keyboard_event(&e)&&pending_action==420&&graphics_page_action(pending_action));pending_action=-1;
    simulate_draw();
    /* The switch itself stays usable when it is off. */
    improved=false;simulate_draw();assert(find(644)->enabled);
    improved=true;graphics_page=0;modern_graphics.deadline=1;simulate_draw();
    assert(find(410)&&!find(410)->enabled&&!find(414)&&!find(420)&&!find(429));
    assert(graphics_page_action(420)&&graphics_page==0);modern_graphics.deadline=0;
    options_tab=0;assert(!graphics_page_action(419));options_tab=-1;
    /* Companions' explanation begins at its own row beside the control.
     * Dense Game rows still have their full original 32-unit label and
     * 30-unit control bounds, with the heading below the tab bar. */
    const float game_row=outer_y+OPTIONS_GAME_FIRST_ROW+(8+4+2+1)*OPTIONS_GAME_ROW_STEP+OPTIONS_COMPANIONS_GAP;
    assert(OPTIONS_GAME_HEADING-4>=83+44);
    assert(OPTIONS_GAME_FIRST_ROW>=OPTIONS_GAME_HEADING+31);
    assert(OPTIONS_GAME_ROW_STEP>=32 && OPTIONS_COMPANIONS_GAP>=36);
    int original_shortened=0,original_buttons=0,original_labels=0;
    SDL_FRect original_button_rects[64],original_label_rects[128];
    compare_game_spacing=true;
    for(int variant=0;variant<2;variant++){
        button_count=label_count=0;shortened=false;shortened_count=0;options_tab=0;
        float gx=outer_x+64,gw=outer_w-128;
        float gy=outer_y+(variant?OPTIONS_GAME_FIRST_ROW:175);
        const float spacing=variant?OPTIONS_GAME_ROW_STEP:33;
        for(int row=0;row<12;row++){
            option_choice(gx,gy,gw,"Game option","On",430+2*row,431+2*row,true,true,true);
            gy+=spacing;
        }
        for(int row=0;row<2;row++){
            option_row(gx,gy,gw,"Save option",true);
            option_button((SDL_FRect){gx+option_label_width(gw),gy+1,155,30},447+row,"On",false,true);
            gy+=spacing;
        }
        gy+=variant?OPTIONS_COMPANIONS_GAP:40;
        option_row(gx,gy,gw,"Companions",true);
        option_button((SDL_FRect){gx+option_label_width(gw),gy+1,120,30},417,"On",false,true);
        gy+=spacing;
        if(variant)assert(gy==game_row);
        option_button((SDL_FRect){gx+option_label_width(gw),gy+1,120,30},419,"On",false,true);
        option_button((SDL_FRect){gx,outer_y+758,OPTIONS_BACK_WIDTH,44},405,"Done",false,true);
        for(int i=0;i<label_count;i++)for(int j=0;j<i;j++)assert(!intersects(labels[i].r,labels[j].r));
        if(!variant){
            original_shortened=shortened_count;original_labels=label_count;original_buttons=button_count;
            for(int i=0;i<button_count;i++)original_button_rects[i]=buttons[i].rect;
            for(int i=0;i<label_count;i++)original_label_rects[i]=labels[i].r;
        }else{
            assert(shortened_count==original_shortened && label_count==original_labels && button_count==original_buttons);
            for(int i=0;i<button_count;i++)assert(buttons[i].rect.w==original_button_rects[i].w && buttons[i].rect.h==original_button_rects[i].h);
            for(int i=0;i<label_count;i++)assert(labels[i].r.w==original_label_rects[i].w && labels[i].r.h==original_label_rects[i].h);
        }
    }
    compare_game_spacing=false;
    /* A numeric value and its bar stay between the arrows, clear of the row's line. */
    button_count=label_count=fill_count=0;options_tab=1;
    option_level(outer_x+64,outer_y+193,outer_w-128,"Text Duration","6 / 10",
        &(ModernOption){.value=6,.maximum=10,.enabled=true,.numeric=true},432,433);
    SDL_FRect arrow=buttons[0].rect,amount=labels[label_count-1].r;
    assert(button_count==2 && fill_count==2 && buttons[0].enabled && buttons[1].enabled);
    assert(fabsf(fills[1].w-fills[0].w*.6f)<.01f && amount.y+amount.h<=fills[0].y+.01f);
    assert(fills[0].y+fills[0].h<=arrow.y+arrow.h && ruled-fills[0].y-fills[0].h>=8);
    /* The open tab is brighter, without a line under it. */
    button_count=label_count=rules=brightened=0;
    option_tab((SDL_FRect){outer_x+64,outer_y+83,150,44},406,"Game",true,true);
    option_tab((SDL_FRect){outer_x+220,outer_y+83,150,44},407,"Video",false,true);
    assert(button_count==2 && label_count==2 && brightened==1 && !rules);
    button_count=label_count=0;options_tab=-1;
    draw_autopick_help("Companions collect items from the ground. Yes is the original game's default.",
        outer_x+64,game_row,outer_w-128,outer_y+830);
    assert(label_count==1&&labels[0].r.y==game_row);
    assert(labels[0].r.x>outer_x+64+option_label_width(outer_w-128)+120);
    /* A narrower resized window, with a long explanation that must widen
     * only after its first line, never overlap the Back button or its row. */
    label_count=0;
    const char* help="Companions collect items from the ground. Yes is the original game's default.";
    draw_autopick_help(help,outer_x+64,game_row,722,outer_y+830);
    assert(label_count>=1 && label_count<=2);
    assert(labels[0].r.x>outer_x+64+option_label_width(722)+120);
    if(label_count==2){
        assert(labels[1].r.x>outer_x+64+OPTIONS_BACK_WIDTH);
        assert(labels[1].r.y>=game_row+32);
        char joined[1024];SDL_strlcpy(joined,labels[0].txt,sizeof(joined));
        SDL_strlcat(joined,labels[1].txt,sizeof(joined));
        assert(!strcmp(joined,help));
    } else assert(!strcmp(labels[0].txt,help));
    printf("PASS authored %dx%d text %d%% button %d%% fr=%d extended=%d\n",dw,dh,ts,bs,fr,long_strings);
}
int main(void){
    const int scales[]={75,100,125,150};
    for(unsigned t=0;t<SDL_arraysize(scales);t++)for(unsigned b=0;b<SDL_arraysize(scales);b++)
        for(int fr=0;fr<2;fr++)for(int extended=0;extended<2;extended++){
            scenario(1280,800,scales[t],scales[b],fr,extended);
            scenario(3440,1440,scales[t],scales[b],fr,extended);
        }
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='graphics-pages-') as d:
    p=Path(d)/'pages.c'; exe=Path(d)/'pages'; p.write_text(code)
    for defs in ([],['-DARC_MOVIE_REPLACEMENT_LAYER'],['-DARC_HD_SLICE'],['-DARC_HD_SLICE','-DARC_MOVIE_REPLACEMENT_LAYER']):
        subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c11','-Wall','-Wextra','-Werror',*defs,str(p),'-o',str(exe),'-lm'],check=True)
        subprocess.run([str(exe)],check=True)
