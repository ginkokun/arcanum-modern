/* Source-only event-route fixture. No window, network, game installation, audio
 * or actual GitHub action: the real handler writes only its pending action. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#include <stdio.h>
typedef uint64_t Uint64;
typedef struct { float x,y,w,h; } SDL_FRect;
typedef struct CreditPage { int unused; } CreditPage;
typedef struct { int type; struct { bool repeat; int scancode; } key;
    struct { bool down; int button; float x,y; } button; } SDL_Event;
enum { SDL_EVENT_KEY_DOWN=1,SDL_EVENT_KEY_UP,SDL_EVENT_WINDOW_FOCUS_LOST,
    SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_MOUSE_BUTTON_UP,SDL_EVENT_MOUSE_MOTION,SDL_EVENT_MOUSE_WHEEL };
enum { SDL_SCANCODE_KP_4=1,SDL_SCANCODE_LEFT,SDL_SCANCODE_KP_6,SDL_SCANCODE_RIGHT,SDL_SCANCODE_SPACE,SDL_SCANCODE_ESCAPE,SDL_SCANCODE_RETURN };
typedef uint32_t Uint32;
typedef struct { Uint32 pressed; bool swap_confirm; } ModernPadState;
enum { SDL_GAMEPAD_BUTTON_DPAD_LEFT, SDL_GAMEPAD_BUTTON_DPAD_RIGHT,
    SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,
    SDL_GAMEPAD_BUTTON_NORTH, SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST };
#define PAD_BUTTON(button) (1u << (button))
typedef int SDL_GamepadButton;
#define SDL_BUTTON_LEFT 1
static float canvas_w=1440,canvas_h=900;
static void* window;
static void SDL_GetWindowSize(void* w,int* x,int* y){(void)w;*x=1280;*y=800;}
static bool inside(SDL_FRect r,float x,float y){return x>=r.x&&y>=r.y&&x<r.x+r.w&&y<r.y+r.h;}
#include "navigation_source.inc"
static void click(SDL_FRect r){SDL_Event event={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button={true,SDL_BUTTON_LEFT,(r.x+r.w/2)*1280/canvas_w,(r.y+r.h/2)*800/canvas_h}}; assert(credit_event(&event));event.type=SDL_EVENT_MOUSE_BUTTON_UP;event.button.down=false;assert(credit_event(&event));}
static void key(int code,bool repeat){SDL_Event event={.type=SDL_EVENT_KEY_DOWN,.key={repeat,code}};assert(credit_event(&event));}
int main(void){
    for(int ratio=0;ratio<4;ratio++){
        canvas_w=(float[]){1125,1200,1440,2100}[ratio];
        MenuWindow m=menu_window_place(true);
        SDL_FRect previous=credit_button(CREDIT_PREVIOUS), pause=credit_button(CREDIT_PAUSE);
        SDL_FRect next=credit_button(CREDIT_NEXT), back=credit_button(CREDIT_RETURN);
        assert(previous.x>=m.x && previous.y==m.foot && back.x+back.w<=m.x+m.w);
        assert(previous.x+previous.w<pause.x && pause.x+pause.w<canvas_w/2-48);
        assert(next.x>canvas_w/2+48 && next.x+next.w<back.x);
    }
    canvas_w=1440;
    album.original_count=album.count=11;album.index=0;
    assert(!credit_is_team()&&!credit_available(CREDIT_PREVIOUS)&&credit_available(CREDIT_NEXT));
    click(credit_button(CREDIT_PREVIOUS));assert(album.action==CREDIT_NONE);
    click(credit_button(CREDIT_NEXT));assert(album.action==CREDIT_NEXT);
    album.action=CREDIT_NONE;album.index=10;
    assert(!credit_is_team()&&!credit_available(CREDIT_NEXT)&&credit_available(CREDIT_PREVIOUS));
    click(credit_button(CREDIT_NEXT));assert(album.action==CREDIT_NONE);
    album.count=13;assert(!credit_is_team()&&credit_available(CREDIT_NEXT));
    click(credit_button(CREDIT_NEXT));assert(album.action==CREDIT_NEXT);
    album.index=11;album.action=CREDIT_NONE;album.team_link=(SDL_FRect){600,740,240,20};
    assert(credit_is_team()&&credit_is_extra()&&credit_available(CREDIT_NEXT)&&credit_available(CREDIT_PREVIOUS));
    ModernPadState pad={0};
    assert(credit_pad_action(&pad)==CREDIT_NONE);
    pad.pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT);assert(credit_pad_action(&pad)==CREDIT_PREVIOUS);
    pad.pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER);assert(credit_pad_action(&pad)==CREDIT_PREVIOUS);
    pad.pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT);assert(credit_pad_action(&pad)==CREDIT_NEXT);
    pad.pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER);assert(credit_pad_action(&pad)==CREDIT_NEXT);
    for(int i=0;i<2;i++){
        pad.swap_confirm=i!=0;
        pad.pressed=PAD_BUTTON(modern_pad_confirm(&pad));assert(credit_pad_action(&pad)==CREDIT_PAUSE);
        pad.pressed=PAD_BUTTON(modern_pad_back(&pad));assert(credit_pad_action(&pad)==CREDIT_RETURN);
    }
    pad.pressed=PAD_BUTTON(SDL_GAMEPAD_BUTTON_NORTH);assert(credit_pad_action(&pad)==CREDIT_LINK);
    key(SDL_SCANCODE_RETURN,false);assert(album.action==CREDIT_LINK);album.action=CREDIT_NONE;
    click(album.team_link);assert(album.action==CREDIT_LINK);
    album.action=CREDIT_NONE;key(SDL_SCANCODE_LEFT,false);assert(album.action==CREDIT_PREVIOUS);
    album.action=CREDIT_NONE;key(SDL_SCANCODE_LEFT,true);assert(album.action==CREDIT_NONE);
    key(SDL_SCANCODE_SPACE,false);assert(album.action==CREDIT_PAUSE);
    album.action=CREDIT_NONE;key(SDL_SCANCODE_ESCAPE,false);assert(album.action==CREDIT_RETURN);
    album.action=CREDIT_NONE;album.index=10;click(album.team_link);assert(album.action==CREDIT_NONE);
    album.index=11;album.team_link=(SDL_FRect){0};click((SDL_FRect){600,740,240,20});assert(album.action==CREDIT_NONE);
    album.index=12;assert(!credit_is_team()&&credit_is_extra()&&!credit_available(CREDIT_NEXT));
    album.team_link=(SDL_FRect){600,740,240,20};album.action=CREDIT_NONE;
    click(album.team_link);assert(album.action==CREDIT_NONE);
    click(credit_button(CREDIT_PREVIOUS));assert(album.action==CREDIT_PREVIOUS);
    album.action=CREDIT_NONE;key(SDL_SCANCODE_SPACE,false);assert(album.action==CREDIT_PAUSE);
    SDL_Event release={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button={false,SDL_BUTTON_LEFT,1,1}};
    assert(credit_event(&release));assert(album.action==CREDIT_PAUSE);
    album.action=CREDIT_NONE;key(SDL_SCANCODE_SPACE,false);assert(album.action==CREDIT_PAUSE);
    assert(credit_event(&release));assert(album.action==CREDIT_PAUSE);
    album.action=CREDIT_NONE;
    SDL_Event event={.type=SDL_EVENT_WINDOW_FOCUS_LOST};album.pressed=CREDIT_LINK;credit_event(&event);assert(album.pressed==CREDIT_NONE);
    assert(credit_pad_action(&pad)==CREDIT_NONE);
    key(SDL_SCANCODE_RETURN,false);assert(album.action==CREDIT_NONE);
    puts("PASS credits navigation, swapped gamepad buttons and page-specific link");
}
