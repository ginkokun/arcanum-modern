"""Check the real startup dialog layout and selection without requiring game data.

tests/menu_windows measures the same dialogs with the game's own font and pictures."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / 'source/src/ui'


def function(file, name):
    source = (ui / file).read_text(encoding='utf-8')
    start = source.index('static void ' + name + '(')
    return source[start:source.index('\n}', start) + 2] + '\n'


code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int type; struct {int scancode; bool repeat;} key;} SDL_Event;
enum {SDL_EVENT_KEY_DOWN,SDL_EVENT_KEY_UP,SDL_SCANCODE_ESCAPE,SDL_SCANCODE_LEFT,
      SDL_SCANCODE_RIGHT,SDL_SCANCODE_UP,SDL_SCANCODE_DOWN,SDL_SCANCODE_TAB,
      SDL_SCANCODE_RETURN,SDL_SCANCODE_KP_ENTER};
typedef enum {MENU_IVORY,MUTED,GOLD} SDL_Color;
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_snprintf snprintf
#define SDL_strlcpy(d,s,n) snprintf(d,n,"%s",s)
#define tr(fr,en) (fr)
#define menu_text(n) "Options"
typedef struct {float x,y,w,foot;} MenuWindow;
enum {MENU_BUTTON=44,MENU_CHOICE=400,MENU_CHOICE_STEP=56,MENU_BOARD_LABEL=34};
static struct {float size;} fonts[5]={[4]={20}};
static int text_scale, pending_action=-1, renderer, actions[3], buttons, wide;
static float canvas_w=1200,canvas_h=900,zoom=1,bottom,last,menu_choice_size;
static float text_line_height(void){return 27*text_scale/100.f;}
static void SDL_GetRenderScale(int r,float* x,float* y){*x=*y=zoom;}
static void SDL_SetRenderScale(int r,float x,float y){assert(x==y);zoom=x;}
static SDL_FRect main_menu_bounds(void){float w=1672*canvas_h/941;return (SDL_FRect){(canvas_w-w)/2,0,w,canvas_h};}
static float text_measure(int font,const char* text){return strlen(text)*fonts[font].size*.5f;}
static float menu_label_scale(const char* label,float size,float width){float w=text_measure(4,label);return fminf(size/fonts[4].size,width/w);}
static float menu_board_label_width(void){return 306*canvas_h/941;}
/* The boards of the menu: where a text may begin and where the last button ends. */
static void menu_short_board(const char* title){assert(title);buttons=0;wide=0;last=250;bottom=720;}
static MenuWindow menu_window(bool widest,const char* title){assert(!widest && title);buttons=0;wide=1;last=193;bottom=701;return (MenuWindow){284,193,632,657};}
static SDL_FRect menu_choice(MenuWindow m,int i,int count){return (SDL_FRect){m.x+(m.w-MENU_CHOICE)/2,m.foot+MENU_BUTTON-48-(count-1-i)*MENU_CHOICE_STEP,MENU_CHOICE,48};}
static int text_paragraph(int font,float step,const char* text,SDL_FRect r,int offset,SDL_Color color,bool centered){
    int rows=(int)ceilf(strlen(text)*text_scale*.1f/r.w);
    if(r.h>0){
        assert(centered && r.y*zoom>=last-.01f && r.h>=rows*step);
        last=(r.y+rows*step)*zoom;
    }
    return rows;
}
#include "modern_startup.inc"
static void confirmation_button(SDL_FRect r,int action,const char* label,int key_choice){
    assert(zoom==1 && fabsf(r.x*2+r.w-canvas_w)<.01f && r.h>=48 && r.w>=300);
    assert(wide==(menu_choice_size==0));
    assert(r.y>=last && r.y+r.h<=bottom+.01f && buttons<3);
    last=r.y+r.h;actions[buttons++]=action;
}
''' + function('modern_expert_prompt.inc', 'expert_prompt_draw') + function('modern_tutorial.inc', 'tutorial_draw_invite') + r'''
static void key(int code){
    SDL_Event e={SDL_EVENT_KEY_DOWN,{code,false}};
    assert(startup_key_event(&e,buttons==2));
    int selected=startup_key_choice;
    e.key.repeat=true;
    assert(startup_key_event(&e,buttons==2) && startup_key_choice==selected);
}
int main(void){
    for(text_scale=75;text_scale<=150;text_scale+=25){
        expert_prompt_draw();
        assert(buttons==2 && actions[0]==688 && actions[1]==689 && (wide || text_scale<150)); /* large letters need the wider board */
        tutorial_draw_invite();
        assert(buttons==3 && actions[0]==680 && actions[1]==681 && actions[2]==682);
    }
    expert_prompt_draw();
    key(SDL_SCANCODE_RETURN);assert(pending_action==-1 && startup_key_choice==688);
    key(SDL_SCANCODE_DOWN);key(SDL_SCANCODE_RETURN);assert(pending_action==689);
    key(SDL_SCANCODE_ESCAPE);assert(pending_action==683);
    startup_key_choice=-1;tutorial_draw_invite();
    key(SDL_SCANCODE_UP);key(SDL_SCANCODE_RETURN);assert(pending_action==682);
    key(SDL_SCANCODE_TAB);key(SDL_SCANCODE_RETURN);assert(pending_action==680);
    key(SDL_SCANCODE_ESCAPE);assert(pending_action==681);
    puts("PASS: centered startup panels, text and footer bounds, stacked actions and held keys");
}
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    (path / 'check.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-I', ui,
                    path / 'check.c', '-lm', '-o', path / 'check'], check=True)
    subprocess.run([path / 'check'], check=True)
