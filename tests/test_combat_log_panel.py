#!/usr/bin/env python3
"""Log window: wrapping, input, entries, capacity, speed and session reset."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / 'source/src/ui'
game = root / 'source/src/game'
combat = (ui / 'modern_combat.inc').read_text()
modern = (ui / 'modern_ui.c').read_text()
bar = (ui / 'modern_bottom_bar.inc').read_text()


def cut(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


menu_paragraph = '{return menu_paragraph_aligned(text,rect,offset,color,false);}\n'
paragraph = cut(modern, 'static const char* text_line_end(', 'static int text_paragraph(int font') + 'static int text_paragraph(int font,float line_height,const char* text,SDL_FRect rect,int offset,SDL_Color color,' + cut(modern, 'bool align_center)\n{\n    int row=0', menu_paragraph) + menu_paragraph
lines = '\n'.join(line for line in modern.splitlines() if line.startswith('static float text_line_height('))
storage = 'static bool tactical_log_open;'
entries = (ui / 'modern_log.inc').read_text() + cut(combat, '/* The history belongs to one game session. */', '/* The last order the engine refused')
panel = (ui / 'modern_fight_log.inc').read_text().replace('#include "modern_log_size.inc"', (ui / 'modern_log_size.inc').read_text())
bar_rect = '\n'.join(line for line in bar.splitlines() if line.startswith('#define BOTTOM_BAR_')) + '\n' + cut(
    bar, 'static SDL_FRect bottom_bar_rect(', 'static SDL_FRect bottom_bar_message_rect(')

code = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#define BUTTON_FONT 0
#define SDL_strdup strdup
#define SDL_free free
#define SDL_max(a,b) ((a)>(b)?(a):(b))
#define SDL_min(a,b) ((a)<(b)?(a):(b))
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
#define OBJ_HANDLE_NULL 0
typedef uint64_t Uint64;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {unsigned char r,g,b,a;} SDL_Color;
enum {SDL_EVENT_MOUSE_WHEEL=1,SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_MOUSE_BUTTON_UP,SDL_EVENT_MOUSE_MOTION,TC_LOG};
enum {SDL_BUTTON_LEFT=1,SDL_BUTTON_LMASK=1};
typedef struct {int type;struct {float y;} wheel;struct {float x,y;int button;} button;struct {float x,y;unsigned state;} motion;} SDL_Event;
static int log_width,log_height,saves;static bool captured;
static void* window;
static void save_settings(void){saves++;}
static void SDL_CaptureMouse(bool on){captured=on;}
static const SDL_Color GOLD={1,0,0,0},MUTED={3,0,0,0};
''' + (ui / 'modern_glyphs.h').read_text() + (ui / 'modern_japanese_text.h').read_text() + r'''
static struct {struct {float xadvance;} glyphs[GLYPH_COUNT];float density;} fonts[2];
static int text_scale=100;
static float canvas_w,canvas_h=900,mouse_x,mouse_y;
static void SDL_GetWindowSize(void* w_,int* w,int* h){(void)w_;*w=(int)canvas_w/2;*h=(int)canvas_h/2;} /* Half size. */
static bool enabled=true,turn_based,realtime;
static bool combat_turn_based_is_active(void){return turn_based;}
static bool combat_realtime_active(void){return realtime;}
static const char* tactical_text(int id){assert(id==TC_LOG);return "Combat log";}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h;}
static size_t SDL_utf8strlcpy(char* d,const char* s,size_t n){
    size_t i=strlen(s);if(i>=n){i=n-1;while(i && ((unsigned char)s[i]&0xC0)==0x80)i--;}
    memcpy(d,s,i);d[i]=0;return i;
}
static int64_t player_get_local_pc_obj(void){return 1;}
static bool obj_handle_is_valid(int64_t o){return o>0;}
static void object_examine_display(int64_t o,int64_t v,char* out,size_t n){(void)v;snprintf(out,n,"%s",o==1?"Hero":"Wolf");}
static void from_game(const char* s,char* d,size_t n){snprintf(d,n,"%s",s);}
static const char* character_text(int id){return id==12?"Damage":id==106?"Health":id==107?"Fatigue":id==15?"Poison":"?";}
static struct {SDL_FRect rect;int action;bool enabled;} buttons[16];static int button_count;
static float text_measure(int f,const char* s);
#define button_text_bounds(f,s) ((SDL_FRect){0,0,text_measure(f,s),0})
/* No label of the log may be cut short; single symbols are drawn as icons. The
 * button of the log is checked with the real font in test_tactical_log_label.py. */
static void fits(const char* s,float width){if(strlen(s)>2 && strcmp(s,"Combat log"))assert(text_measure(0,s)<=width+.01f);}
static void button(SDL_FRect r,int action,const char* label,int icon,bool active,bool available)
{(void)icon;(void)active;fits(label,r.w-16);buttons[button_count].rect=r;buttons[button_count].action=action;buttons[button_count++].enabled=available;}
static void* world_sheet; /* the painted look */
static int panels,slips,rails;
static void hud_panel(SDL_FRect r){assert(!world_sheet && r.w>0);panels++;}
static void hud_slip(SDL_FRect r){assert(world_sheet && r.w>0);slips++;}
enum {PANEL_SIGN_LEFT,PANEL_SIGN_RIGHT,PANEL_SIGN_CROSS};
static void world_rail(SDL_FRect r){assert(world_sheet && r.w>0);rails++;}
static void world_slat(SDL_FRect r,int action,const char* label,bool chosen,bool available){assert(world_sheet);button(r,action,label,-1,chosen,available);}
static void world_key_sign(int sign,float size,SDL_FRect rect,SDL_FRect zone,int action,bool available)
{
    assert(world_sheet && size<rect.h && !memcmp(&rect,&zone,sizeof(rect)) && sign==(action==1107?PANEL_SIGN_LEFT:action==1108?PANEL_SIGN_RIGHT:PANEL_SIGN_CROSS));
    button(zone,action,"",-1,false,available);
}
static struct {float x,y,w,h;} marks[256];static int mark_count,rules;static float rule_y;
static void fill(SDL_FRect r,SDL_Color c){(void)c;marks[mark_count].x=r.x;marks[mark_count].y=r.y;marks[mark_count].w=r.w;marks[mark_count++].h=r.h;}
static void rule(float x,float y,float w,SDL_Color c){(void)x;(void)w;(void)c;rules++;rule_y=y;}
static struct {char text[256];float x,y;SDL_Color c;} drawn[256];static int drawn_count;
static float text_measure(int f,const char* s){(void)f;return strlen(s)*10*text_scale/100.f;}
static void text_draw(int f,const char* s,float x,float y,SDL_Color c){
    (void)f;drawn[drawn_count].c=c;snprintf(drawn[drawn_count].text,256,"%s",s);drawn[drawn_count].x=x;drawn[drawn_count++].y=y;
}
static float hints_end;static float pad_hints_bottom(void){return hints_end;}
static bool hud_hidden;
static bool journal;static int elsewhere;static int native_panel(void){return elsewhere;} /* A panel or a conversation is open. */
static bool tactical_active(void){return turn_based;}
''' + lines + '\n' + paragraph + bar_rect + 'static SDL_FRect combat_points_rect(void){return turn_based?(SDL_FRect){(canvas_w-640)/2,bottom_bar_rect(0,0,0,0).y-37,640,38}:(SDL_FRect){0};}\n' + storage + entries + panel + r'''
static void draw(void){button_count=drawn_count=mark_count=rules=0;draw_fight_log();}
static SDL_FRect find(int action){
    for(int i=0;i<button_count;i++)if(buttons[i].action==action)return buttons[i].rect;
    return (SDL_FRect){0};
}
static bool available(int action){
    for(int i=0;i<button_count;i++)if(buttons[i].action==action)return buttons[i].enabled;
    return false;
}
static void scale_text(int scale){
    text_scale=scale;fonts[1].density=1;
    for(int i=0;i<GLYPH_COUNT;i++)fonts[1].glyphs[i].xadvance=10*scale/100.f;
}
static const char* last(void){return log_entry(log_count-1)->text;}
static void fresh(void){
    modern_combat_log_reset();turn_based=realtime=false;log_width=log_height=saves=0;
}

static void contents(void){
    /* Same entries in both modes, none outside combat. */
    for(int mode=0;mode<3;mode++) {
        fresh();turn_based=mode==1;realtime=mode==2;
        modern_combat_log(1,"Dodge!");modern_combat_event(1,2,"You succeed.");modern_combat_damage(2,15,7,0);
        assert(log_count==(mode?3:0));
        if(!mode)continue;
        assert(!strcmp(log_entry(0)->text,"Hero : Dodge!") && !strcmp(log_entry(1)->text,"Hero -> Wolf : You succeed."));
        assert(!strcmp(last(),"Wolf : Damage: 15 Health, 7 Fatigue"));
        modern_combat_damage(2,0,0,0);assert(!strcmp(last(),"Wolf : Damage: 0 Health"));
        modern_combat_damage(2,0,4,0);assert(!strcmp(last(),"Wolf : Damage: 4 Fatigue"));
        modern_combat_damage(2,3,0,9);assert(!strcmp(last(),"Wolf : Damage: 3 Health, 9 Poison"));
        enabled=false;modern_combat_damage(2,3,0,0);assert(log_count==6);enabled=true;
    }
    /* A new game or a loaded save starts empty. */
    modern_combat_log_reset();realtime=false;draw();
    assert(!log_count && !tactical_log_open && !button_count && !drawn_count);
}

static void window_(void){
    /* Nothing between the button, the points and the bar lets a click through. */
    for(int turns=0;turns<2;turns++)for(canvas_w=1280;canvas_w<=1920;canvas_w+=320) {
        turn_based=turns;tactical_log_open=false;
        SDL_FRect b=fight_log_button();float bar=bottom_bar_rect(0,0,0,0).y;
        fresh();turn_based=turns;if(!turns){assert(!fight_log_region(b.x+5,b.y+5) && fight_log_top()==bar);log_append(LOG_ENTRY_NPC,"","x");}
        assert(fight_log_top()<bar && fight_log_top()-26+10<b.y); /* Long descriptions end above the button. */
        for(float y=b.y;y<bar;y+=.5f)for(float x=b.x;x<(turns?combat_points_rect().x:b.x+b.w);x+=.5f)assert(fight_log_region(x,y));
        assert(!fight_log_region(b.x-1,b.y+5) && !fight_log_region(b.x+5,b.y-1) && !fight_log_region(b.x+5,bar+1));
        if(!turns)assert(!fight_log_region(b.x+b.w+1,b.y+5));
    }
    fresh();canvas_w=1600;scale_text(100);
    /* Turns always have the button; otherwise it appears with the first line. */
    draw();assert(!button_count);turn_based=true;draw();assert(button_count==1 && find(1106).x+find(1106).w<(canvas_w-640)/2);modern_combat_log(1,"Dodge!");
    turn_based=false;draw();assert(button_count==1);
    SDL_FRect strip=find(1106);assert(fight_log_region(strip.x+5,strip.y+5) && !fight_log_region(strip.x+5,strip.y-50));
    /* The window keeps its place and size at every text size, and shows as many lines as fit. */
    turn_based=true;for(int i=0;i<40;i++)modern_combat_event(1,2,"You fail. | To Hit: 12% (57 > 12)");
    tactical_log_open=true;
    for(int scale=75;scale<=150;scale+=25) {
        scale_text(scale);draw();SDL_FRect r=fight_log_rect();
        assert(r.h==318 && button_count==4 && available(1107) && !available(1108));
        assert(drawn_count-1==(int)((r.h-fight_log_header()-10+.5f)/text_line_height()) && drawn_count>6);
        assert(find(1107).x>r.x+text_measure(0,"Combat log")+12);
    }
    /* The window never covers the button that closes it, on any screen. */
    turn_based=false;
    for(int width=1200;width<=2000;width+=400) {
        canvas_w=width;draw();SDL_FRect r=fight_log_rect();
        strip=buttons[0].rect;assert(buttons[0].action==1106 && strip.w==190);
        assert(r.y+r.h<strip.y && r.y>0 && r.h==318 && fight_log_region(strip.x+5,strip.y+5));
    }
    canvas_w=1600;
    /* A loaded save closes it with its contents. */
    modern_combat_log_reset();turn_based=false;draw();assert(!button_count);
    scale_text(100);
}

static void input(void){
    fresh();turn_based=true;canvas_w=1600;scale_text(100);tactical_log_open=true;
    char text[600];
    for(int i=0;i<30;i++){snprintf(text,sizeof(text),"entry %d with enough words that it needs to wrap over several rows here, because this window is wide and it takes a long line to fill one",i);modern_combat_log(1,text);}
    draw();SDL_FRect r=fight_log_rect();
    /* Every row lies inside the window, one line apart, below the title. */
    for(int i=1;i<drawn_count;i++) {
        assert(drawn[i].x==r.x+23 && drawn[i].x+text_measure(1,drawn[i].text)<=r.x+r.w-11);
        assert(drawn[i].y>=r.y+fight_log_header() && drawn[i].y+27<=r.y+r.h-9);
        for(int j=1;j<i;j++)assert(fabsf(drawn[i].y-drawn[j].y)>26.9f);
    }
    mouse_x=r.x+20;mouse_y=r.y+100;
    SDL_Event wheel={.type=SDL_EVENT_MOUSE_WHEEL,.wheel={1}},click={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button={mouse_x/2,mouse_y/2,SDL_BUTTON_LEFT}};
    assert(fight_log_region(mouse_x,mouse_y) && fight_log_event(&wheel) && fight_log_scroll==2);
    assert(!fight_log_event(&click));
    /* New entries leave the rows being read where they are. */
    draw();char before[256];strcpy(before,drawn[1].text);float y=drawn[1].y;
    modern_combat_log(1,"a new entry");draw();
    assert(!strcmp(before,drawn[1].text) && drawn[1].y==y && fight_log_scroll==3);
    fight_log_move(100000);draw();
    bool first=false;for(int i=0;i<drawn_count;i++)if(strstr(drawn[i].text,"entry 0 "))first=true;
    assert(first && !available(1107) && available(1108));
    wheel.wheel.y=-1;fight_log_move(-100000);assert(fight_log_event(&wheel) && !fight_log_scroll);
    /* The world keeps its wheel elsewhere and once the window is closed. */
    mouse_x=r.x-15;assert(!fight_log_event(&wheel) && !fight_log_region(mouse_x,mouse_y));
    mouse_x=r.x+20;tactical_log_open=false;assert(!fight_log_event(&wheel) && !fight_log_region(mouse_x,mouse_y));
}

static bool shown(const char* s){for(int i=0;i<drawn_count;i++)if(strstr(drawn[i].text,s))return true;return false;}
static void conversation(void){
    fresh();canvas_w=1600;scale_text(100);
    /* A conversation brings the button and never opens the log. */
    modern_conversation_begin();modern_conversation_line(2,"Halt!",NULL,false);modern_conversation_line(1,"Why?","Pourquoi ?",true);
    draw();assert(log_count==2 && button_count==1 && !drawn_count);
    assert(!strcmp(log_entry(0)->text,"Wolf : Halt!") && !strcmp(last(),"Hero : Pourquoi ?"));
    assert(log_entry(0)->start && !log_entry(1)->start);
    modern_conversation_line(2,"  ",NULL,false);modern_conversation_line(0,"Nobody",NULL,false);assert(log_count==2);
    turn_based=true;modern_combat_event(1,2,"You succeed.");turn_based=false;
    modern_conversation_begin();modern_conversation_line(2,"Again?",NULL,false);
    tactical_log_open=true;draw();
    /* Names in their own colour, a bar beside answers, a mark before fights and a rule between conversations. */
    SDL_FRect r=fight_log_rect();float left[4]={0,16,11,0};
    const char* start[]={"Wolf : Halt!","Hero : Pourquoi ?","Hero -> Wolf","Wolf : Again?"};
    int seen=0;SDL_Color colors[4]={0};
    for(int i=0;i<drawn_count;i++)for(int k=0;k<4;k++)if(!strncmp(drawn[i].text,start[k],strlen(start[k]))) {
        assert(drawn[i].x==r.x+12+left[k]);colors[k]=drawn[i].c;seen++;
        if(k!=2)assert(!strcmp(drawn[i+1].text,k==1?"Hero":"Wolf") && !memcmp(&drawn[i+1].c,&GOLD,sizeof(GOLD)) && drawn[i+1].x==drawn[i].x && drawn[i+1].y==drawn[i].y);
        if(k==3)assert(rules==1 && fabsf(rule_y-drawn[i].y)<2);
    }
    assert(seen==4 && mark_count==3 && marks[1].w==marks[1].h && marks[2].h>2*marks[2].w); /* After the handle on the border. */
    assert(memcmp(&colors[0],&colors[1],sizeof(GOLD)) && memcmp(&colors[0],&colors[2],sizeof(GOLD)) && memcmp(&colors[1],&colors[2],sizeof(GOLD)));
    /* Reading older lines is not disturbed by lines of any kind. */
    for(int i=0;i<40;i++)modern_conversation_line(2,"A longer line that surely wraps over some rows of the log",NULL,false);
    fight_log_move(7);draw();char first[256];strcpy(first,drawn[1].text);float y=drawn[1].y;
    modern_conversation_line(1,"Another long answer that also needs some rows of the log",NULL,true);
    draw();assert(!strcmp(first,drawn[1].text) && y==drawn[1].y);
    fight_log_move(-100000);modern_conversation_line(2,"Newest",NULL,false);draw();assert(shown("Newest"));
    modern_combat_log_reset();draw();assert(!log_count && !log_bytes && !log_rows && !button_count);
}

static bool press(float x,float y,int button){
    SDL_Event e={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button={x/2,y/2,button}};return fight_log_event(&e);
}
static bool move(float x,float y,unsigned state){
    SDL_Event e={.type=SDL_EVENT_MOUSE_MOTION,.motion={x/2,y/2,state}};return fight_log_event(&e);
}
static bool release(float x,float y){
    SDL_Event e={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button={x/2,y/2,SDL_BUTTON_LEFT}};return fight_log_event(&e);
}
static void hints(void){
    fresh();canvas_w=1600;turn_based=true;tactical_log_open=true;log_append(LOG_ENTRY_COMBAT,"","x");
    log_height=2000;float mouse=fight_log_rect().y;
    /* The hints of a controller stay readable above it, and the chosen size comes back. */
    hints_end=230;SDL_FRect pad=fight_log_rect();assert(fabsf(pad.y-238)<=1 && log_height==2000);
    hints_end=0;assert(fight_log_rect().y==mouse);log_height=0;turn_based=false;
}

static void size(void){
    fresh();canvas_w=1600;scale_text(100);
    turn_based=true;for(int i=0;i<60;i++)modern_combat_event(1,2,"You fail. | To Hit: 12% (57 > 12)");
    turn_based=false;
    SDL_FRect r=fight_log_rect();
    assert(!press(r.x+100,r.y,SDL_BUTTON_LEFT) && !fight_log_region(r.x-6,r.y+50)); /* Closed. */
    tactical_log_open=true;draw();int lines=drawn_count;
    /* The inside, other buttons and the bottom do not resize. */
    assert(!press(r.x+100,r.y+100,SDL_BUTTON_LEFT) && !press(r.x+100,r.y,3) && !press(r.x+100,r.y+r.h-1,SDL_BUTTON_LEFT));
    assert(!move(r.x,r.y-50,SDL_BUTTON_LMASK) && !captured && !saves && !log_width && !log_height);
    /* The top border: taller, more lines, same bottom and width. Saved once, on release. */
    assert(fight_log_region(r.x+100,r.y-6) && press(r.x+100,r.y-2,SDL_BUTTON_LEFT) && captured);
    assert(move(r.x+130,r.y-100,SDL_BUTTON_LMASK) && !saves);
    SDL_FRect tall=fight_log_rect();draw();
    assert(fabsf(tall.h-r.h-100)<=1 && tall.y+tall.h==r.y+r.h && tall.w==r.w);
    assert(drawn_count>lines);
    assert(release(r.x+130,r.y-100) && saves==1 && !captured && !move(r.x,r.y,0));
    /* A side: both move, around the middle. Text wraps again inside. */
    assert(press(tall.x+1,tall.y+80,SDL_BUTTON_LEFT) && move(tall.x+150,tall.y+80,SDL_BUTTON_LMASK) && release(tall.x+150,tall.y+80));
    SDL_FRect thin=fight_log_rect();draw();
    assert(fabsf(thin.w-r.w+300)<=1 && fabsf(thin.x+thin.w/2-r.x-r.w/2)<=1 && thin.h==tall.h && saves==2);
    for(int i=1;i<drawn_count;i++)assert(drawn[i].x+text_measure(1,drawn[i].text)<=thin.x+thin.w-11);
    /* A corner, far beyond the limits. The buttons stay inside and apart. */
    assert(press(thin.x,thin.y,SDL_BUTTON_LEFT) && move(-900,-900,SDL_BUTTON_LMASK));
    SDL_FRect big=fight_log_rect();assert(big.x>=LOG_PORTRAITS-1 && fabsf(big.y-LOG_SCREEN_TOP)<=1);
    assert(move(canvas_w/2,canvas_h,SDL_BUTTON_LMASK));SDL_FRect small=fight_log_rect();draw();
    assert(small.w==LOG_WIDTH_MIN && small.h==LOG_HEIGHT_MIN && log_width==LOG_WIDTH_MIN && drawn_count>1);
    assert(find(1107).x>small.x+text_measure(0,"Combat log")+12 && fight_log_visible_rows(fight_log_page())>=3);
    /* A release that never arrived ends the drag with the next motion, which others may use. */
    assert(!move(10,10,0) && saves==3 && !captured && !move(500,10,SDL_BUTTON_LMASK) && fight_log_rect().w==LOG_WIDTH_MIN);
    /* A smaller screen limits the window, and the chosen size comes back. */
    log_width=1300;log_height=500;canvas_w=1200;
    assert(fight_log_rect().w<=980 && log_width==1300);
    canvas_w=1600;assert(fight_log_rect().w==1300 && fight_log_rect().h==500);
    /* Controller: hold on the border, follow the stick, release. */
    fresh();for(int i=0;i<9;i++)log_append(LOG_ENTRY_COMBAT,"","x");
    tactical_log_open=true;mouse_x=800;mouse_y=300;
    assert(!fight_log_drag_controller(true,true) && !fight_log_drag_controller(false,true));
    r=fight_log_rect();mouse_y=r.y;assert(fight_log_drag_controller(true,true));
    mouse_y=r.y-60;assert(fight_log_drag_controller(false,true) && fabsf(fight_log_rect().h-r.h-60)<=1 && !saves);
    assert(fight_log_drag_controller(false,false) && saves==1 && !fight_log_drag_controller(false,true));
    /* While a panel, the journal or a conversation is open there are no borders to press and nothing to save. */
    mouse_y=fight_log_rect().y;elsewhere=true;
    assert(!fight_log_border(mouse_x,mouse_y) && !fight_log_drag_controller(true,true) && !fight_log_region(mouse_x,mouse_y) && saves==1);
    elsewhere=false;assert(fight_log_drag_controller(true,true));elsewhere=true;
    assert(fight_log_drag_controller(false,true) && !fight_log_drag && saves==2 && !fight_log_drag_controller(false,true));elsewhere=false;saves=1;
    /* Hidden with the interface, it neither covers nor takes anything. */
    hud_hidden=true;SDL_FRect gone=fight_log_rect();
    assert(!fight_log_covers(gone) && !fight_log_region(gone.x+9,gone.y+50) && !fight_log_drag_controller(true,true));hud_hidden=false;
    assert(fight_log_covers(gone));
    /* The fight ends while the mouse holds a border: the mouse is free again and the size is kept. */
    assert(press(gone.x+100,gone.y,SDL_BUTTON_LEFT) && captured);fight_log_drag_tick();assert(captured && fight_log_drag);
    elsewhere=true;fight_log_drag_tick();assert(!captured && !fight_log_drag && saves==2);fight_log_drag_tick();assert(saves==2);
    elsewhere=false;saves=1;
    /* Closing the window while it is held ends it too. */
    mouse_y=fight_log_rect().y;assert(fight_log_drag_controller(true,true));tactical_log_open=false;
    assert(fight_log_drag_controller(false,true) && !fight_log_drag && saves==2);
    log_width=log_height=0;
}

static void covered(void){
    fresh();turn_based=true;canvas_w=1600;SDL_FRect r=fight_log_rect(),behind={r.x+50,r.y-10,40,60},beside={r.x-60,r.y,40,60};
    assert(!fight_log_covers(behind));tactical_log_open=true;assert(fight_log_covers(behind) && !fight_log_covers(beside));
    elsewhere=true;assert(!fight_log_covers(behind));
    elsewhere=false;
}

static double seconds(clock_t from){return (double)(clock()-from)/CLOCKS_PER_SEC;}
static void capacity(void){
    fresh();canvas_w=1200;scale_text(100);
    char text[400];
    for(int i=0;i<LOG_CAPACITY+500;i++) {
        snprintf(text,sizeof(text),"%d says something of a usual length, with a second sentence after the first one. And a third.",i);
        modern_conversation_line(1+i%2,text,NULL,i%2);
    }
    assert(log_count==LOG_CAPACITY && !strncmp(log_entry(0)->text,"Hero : 500 ",11) && log_bytes<2*1024*1024);
    tactical_log_open=true;
    clock_t from=clock();draw();double first=seconds(from);
    int total=0;for(int i=0;i<log_count;i++)total+=log_entry(i)->rows;
    assert(total==log_rows && log_rows>LOG_CAPACITY);
    /* Later frames draw what is visible and wrap nothing else, wherever they are scrolled. */
    fight_log_move(1<<30);from=clock();
    for(int i=0;i<200;i++)draw();
    double frame=seconds(from)/200;
    assert(shown("500 says") && frame*20<first+.02);
    printf("Full log: %d entries, %d KB of text; wrapping all %.1f ms, one frame %.3f ms\n",log_count,log_bytes/1024,first*1e3,frame*1e3);
    /* Dropping the oldest keeps the count of rows right. */
    for(int i=0;i<50;i++)modern_conversation_line(2,"Short",NULL,false);
    total=0;for(int i=0;i<log_count;i++)total+=log_entry(i)->rows;
    draw();assert(log_count==LOG_CAPACITY && total==log_rows);
    /* One entry stays whole; only its storage is bounded, at a character. */
    static char accents[2*LOG_ENTRY_LIMIT];for(int i=0;i<LOG_ENTRY_LIMIT-1;i++){accents[2*i]=(char)0xc3;accents[2*i+1]=(char)0xa9;}
    log_append(LOG_ENTRY_COMBAT,"",accents);assert(strlen(last())==LOG_ENTRY_LIMIT-2);
    log_append(LOG_ENTRY_NPC,"x",accents);assert(strlen(last())==LOG_ENTRY_LIMIT-2);
    /* Unusually long texts reach the memory limit first. */
    static char big[LOG_ENTRY_LIMIT];memset(big,'x',sizeof(big)-20);
    for(int i=0;i<1000;i++)modern_conversation_line(2,big,NULL,false);
    assert(log_bytes<=LOG_TEXT_LIMIT && log_count<LOG_CAPACITY && !strncmp(last(),"Wolf : xxx",10));
    modern_combat_log_reset();assert(!log_bytes);
}

/* The painted window has the same keys and lines in the same places. */
static void painted(void){
    for(int turns=0;turns<2;turns++) {
        fresh();turn_based=turns;realtime=!turns;tactical_log_open=true;
        for(int i=0;i<40;i++)modern_combat_log(1,"A line of the log that is long enough for more than one row of a window this narrow.");
        fight_log_move(6);panels=slips=rails=0;draw();
        struct {SDL_FRect rect;int action;bool enabled;} before[16];
        int count=button_count,lines=drawn_count;assert(count==4 && panels==1 && !slips && !rails);
        memcpy(before,buttons,sizeof(before));
        world_sheet=&saves;draw();world_sheet=NULL;
        assert(button_count==count && drawn_count==lines && panels==1 && slips==1 && rails==1);
        for(int i=0;i<count;i++)assert(!memcmp(&before[i].rect,&buttons[i].rect,sizeof(SDL_FRect)) && before[i].action==buttons[i].action && before[i].enabled==buttons[i].enabled);
    }
    fresh();
}

int main(void){
    scale_text(100);canvas_w=1600;painted();
    contents();window_();input();conversation();hints();size();covered();capacity();
    puts("PASS: log window, wrapping, scrolling, input, entries, visible button, resizing, capacity and reset");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-log-') as folder:
    path = Path(folder)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-Wno-format-truncation', str(path / 'test.c'), '-lm', '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)

# One log: the original window and its lines are gone.
assert 'tactical_log_append' not in combat and 'tactical_lines' not in combat and 'draw_tactical_log' not in modern

# Clicks over the log are HUD clicks, and the log sees the wheel before the zoom.
assert 'if(fight_log_region(x,y))return true;' in cut(modern, 'static bool hud_fixed_region(float x,float y)\n{', '\n}')
events = cut(modern, 'static bool handle_ui_event(SDL_Event* event)\n{', '\n}')
assert events.index('fight_log_event(event)') < events.index('world_zoom_event(event)')

# A new game and a loaded save both clear the history.
gamelib = (game / 'gamelib.c').read_text()
for name in ('void gamelib_reset(void)', 'static bool gamelib_load_internal(const char* name, bool* recovered_progression)'):
    assert 'modern_combat_log_reset();' in cut(gamelib, '\n' + name, '\n}\n'), name

# Floaters are logged once: amounts through the damage entry at every floater
# level, other texts through tf_add.
tf = (game / 'tf.c').read_text()
assert 'modern_combat_log(obj, str);' in cut(tf, 'void tf_add(', '\n}\n')
assert 'modern_combat_log' not in cut(tf, 'void tf_add_unlogged(', '\n}\n')
engine = (game / 'combat.c').read_text()
assert engine.count('modern_combat_damage(') == 3
for block in engine.split('if (tf_level_get() == TF_LEVEL_VERBOSE')[1:]:
    assert 'tf_add_unlogged(' in block[:block.index('}')]
print('PASS: input routing, session reset and single logging of verbose floaters')
