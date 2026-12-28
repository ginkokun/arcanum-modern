/* Test doubles only for game data, native art, and unrelated panels. The
 * production HUD registration, geometry, hit test and mouse/F9 routes run here. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <SDL3/SDL.h>
#include <tig/video.h>
#ifdef STOCK_ONLY
#undef ARC_HD_SLICE
#endif
static SDL_Renderer *renderer;
static float mouse_x,mouse_y,canvas_w=1120,canvas_h=84;
static int pressed_action=-1, pending_action=-1, button_count;
static int pressed_button;
#define MAX_BUTTONS 256
typedef struct { SDL_FRect rect; int action; bool enabled; } Button;
static Button buttons[MAX_BUTTONS];
static const SDL_Color GOLD={255,192,32,255};
typedef int DateTime;
typedef struct { SDL_Texture *texture; int width,height; } ArtTexture;
#define TIG_OK 0
#define tig_art_interface_id_create(...) 1
#define tig_art_id_frame_inc(id) (id)
#define art_get(id) NULL
#define draw_art_id(...) ((void)0)
#define modern_intgame_icon(slot) (slot)
#define stat_level_get(...) 2
#define button_label(...) ((void)0)
#define datetime_seconds_since_reference_date(dt) 0
#define sub_45A7C0() 0
#define datetime_format_datetime(dt,buf,size) (*(buf)=0)
#define game_text(s) (s)
#define hud_control_hint(...) ((void)0)
#define hud_frame(r,v) fill(r,GOLD)
static void fill(SDL_FRect r,SDL_Color c) {
    SDL_SetRenderDrawColor(renderer,c.r,c.g,c.b,c.a); SDL_RenderFillRect(renderer,&r);
}
static void outline(SDL_FRect r,SDL_Color c) {
    SDL_SetRenderDrawColor(renderer,c.r,c.g,c.b,c.a); SDL_RenderRect(renderer,&r);
}
static bool hud=true,journal,menu,click_captured,in_game=true;
static bool hud_hidden;
/* Selection state from modern_startup.inc and modern_tutorial.inc. */
static int startup_key_choice = -1, tutorial_key_choice;
static bool tutorial_choosing;
static struct { int texture; } fonts[]={{1}};
static int tactical_pressed_actor,maintained_pressed_id,maintained_page,maintained_count;
static int maintained_ids[3],maintained_pressed_actor,maintained_actor;
#define combat_input_actor() 7
#define tactical_active() false
#define hotbar_offset() 0
#define mainmenu_ui_is_active() false
#define menu_button_sound(...) ((void)0)
#define menu_hover_sound(...) ((void)0)
#define SDL_GetWindowSize(w,x,y) (*(x)=1120,*(y)=84)
#define panels_event(e) false
#define party_event(e) false
#define native_panel() false
static int tactical_log_calls;
static bool tactical_log_event(SDL_Event* event)
{
    if (event->type != SDL_EVENT_MOUSE_WHEEL) return false;
    ++tactical_log_calls;
    return true;
}
/* No portrait targets here: only the left button presses an action. */
#define portrait_target_press(button, action) ((button) == SDL_BUTTON_LEFT)
#define world_zoom_event(e) false
#define visible() true
#define hud_region(x,y) inside(top_bar_rect(0,0,1370,92),x,y)
#include "panel_dispatch.inc"

#ifndef STOCK_ONLY
#include "hd_group.h"
static HdPublication publication;
HdPublication __wrap_tig_video_publication(void) { return publication; }
static bool exhaust, reject_draw;
bool __real_SDL_RenderTexture(SDL_Renderer *, SDL_Texture *, const SDL_FRect *, const SDL_FRect *);
bool __wrap_SDL_RenderTexture(SDL_Renderer *r, SDL_Texture *t, const SDL_FRect *src, const SDL_FRect *dst) {
    return !(reject_draw && t!=top_bar_texture) && __real_SDL_RenderTexture(r,t,src,dst);
}
bool __real_hd_decode_rgba(HdImage *,const unsigned char *,size_t,size_t,int);
bool __wrap_hd_decode_rgba(HdImage *im,const unsigned char *p,size_t n,size_t cap,int axis) {
    return __real_hd_decode_rgba(im,p,n,exhaust?1:cap,axis);
}
#endif

static int click(float x,float y) {
    SDL_Event e={0};
    e.type=SDL_EVENT_MOUSE_MOTION;e.motion.x=x;e.motion.y=y;
    dispatch(&e);
    pending_action=-1;
    e.type=SDL_EVENT_MOUSE_BUTTON_DOWN;e.button.x=x;e.button.y=y;
    e.button.down=true;e.button.button=SDL_BUTTON_LEFT;
    bool down=dispatch(&e);
    e.type=SDL_EVENT_MOUSE_BUTTON_UP;e.button.down=false;
    bool up=dispatch(&e);
    printf(" %d:%d:%d",down,up,pending_action);
    return pending_action;
}

int main(int argc,char **argv) {
    if (argc!=2) return 2;
    SDL_Surface *frame=SDL_CreateSurface(1120,84,SDL_PIXELFORMAT_RGBA32);
    renderer=SDL_CreateSoftwareRenderer(frame);
    if (!renderer) return 2;
    SDL_Surface *stock=SDL_LoadPNG("stock.png");
    if (stock) top_bar_texture=SDL_CreateTextureFromSurface(renderer,stock);
    if (stock && (!top_bar_texture || !SDL_SetTextureScaleMode(top_bar_texture,SDL_SCALEMODE_LINEAR))) return 2;
    const char *reason=stock?"stock":"generated";
#ifndef STOCK_ONLY
    exhaust=!strcmp(argv[1],"budget");
    reject_draw=!strcmp(argv[1],"failed-draw");
    if (stock) reason=panel_prepare(renderer,stock);
    if (!strcmp(argv[1],"rollback")) {
        panel_release();
        SDL_SetEnvironmentVariable(SDL_GetEnvironment(),"ARC_PANEL_THEME","stock",true);
        if (strcmp(panel_prepare(renderer,stock),"stock")) return 1;
    }
    if (!strcmp(argv[1],"failed-flip")) publication.reason=HD_HELD;
    if (!strcmp(argv[1],"reset")) publication.reason=HD_RESET;
#endif
    fprintf(stderr,"reason:%s\n",reason);
    SDL_DestroySurface(stock);
    /* The extracted dispatcher must not route input to a hidden tactical log. */
    SDL_Event wheel = { .type = SDL_EVENT_MOUSE_WHEEL };
    if (!dispatch(&wheel) || tactical_log_calls != 1) return 1;
    hud_hidden = true;
    if (dispatch(&wheel) || tactical_log_calls != 1) return 1;
    hud_hidden = false;
    if (!dispatch(&wheel) || tactical_log_calls != 2) return 1;
    SDL_Event motion = { 0 };
    motion.type = SDL_EVENT_MOUSE_MOTION;
    startup_key_choice = 688;
    tutorial_key_choice = 450;
    if (dispatch(&motion) || startup_key_choice != 688 || tutorial_key_choice != 450) return 1;
    menu = true;
    if (!dispatch(&motion) || startup_key_choice != -1 || tutorial_key_choice != 450) return 1;
    tutorial_choosing = true;
    startup_key_choice = 688;
    tutorial_key_choice = 451;
    if (!dispatch(&motion) || startup_key_choice != -1 || tutorial_key_choice != -1) return 1;
    /* Mouse takeover must clear keyboard focus without changing a selection. */
    SDL_Event button = { 0 };
    button.button.button = SDL_BUTTON_LEFT;
    pending_action = -1;
    button.type = SDL_EVENT_MOUSE_BUTTON_DOWN;
    button.button.down = true;
    graphics_keyboard_focus = 425;
    if (!dispatch(&button) || graphics_keyboard_focus != -1 || pending_action != -1)
        return 1;
    button.type = SDL_EVENT_MOUSE_BUTTON_UP;
    button.button.down = false;
    graphics_keyboard_focus = 425;
    if (!dispatch(&button) || graphics_keyboard_focus != -1 || pending_action != -1)
        return 1;
    menu = false;
    tutorial_choosing = false;
    for (int enabled=1; enabled>=0; --enabled) {
        SDL_SetRenderDrawColor(renderer,33,45,57,255);
        SDL_RenderClear(renderer);
        button_count=0;mouse_x=mouse_y=-1;
        draw_top_bar(enabled);
        for (int i=0;i<3;i++) top_bar_control(top_bar_spell_rect(i),2500+i,enabled && i==0);
        if (!SDL_RenderPresent(renderer) || button_count!=10) return 1;
        if (!enabled) break;
        FILE *out=fopen("frame.rgba","wb");
        if (!out || frame->pitch!=4480 || fwrite(frame->pixels,4480,84,out)!=84 || fclose(out)) return 2;
        for (int i=0;i<button_count;i++) {
            Button b=buttons[i];
            SDL_FRect r=b.rect;
            if (i==0 && !strcmp(argv[1],"perturb-hit")) r.x=buttons[i].rect.x+=1;
            printf("\n%d:%d:%a,%a,%a,%a",b.action,b.enabled,r.x,r.y,r.w,r.h);
            click(r.x,r.y);click(r.x+r.w,r.y+r.h/2);
            if (click(r.x+r.w/2,r.y+r.h/2)!=(b.enabled?b.action:-1)) return 1;
        }
        SDL_FRect r=buttons[0].rect;
        buttons[button_count++]=(Button){r,44,true};
        if (click(r.x+1,r.y+1)!=44) return 1;
        hud=false;
        if (click(r.x+1,r.y+1)!=-1) return 1;
        hud=true;
        for (int repeat=0; repeat<=1; ++repeat) {
            SDL_Event e={0};e.type=SDL_EVENT_KEY_DOWN;e.key.scancode=SDL_SCANCODE_F9;e.key.repeat=repeat;
            pending_action=-1;
            if (!dispatch(&e) || pending_action!=(repeat?-1:999)) return 1;
            printf(" F9:%d",pending_action);
        }
    }
    if (click(buttons[0].rect.x+1,buttons[0].rect.y+1)!=-1) return 1;
    if (!strcmp(argv[1],"perturb-action")) pending_action=999;
    printf(" disabled:%d",pending_action);
#ifndef STOCK_ONLY
    panel_release();
#endif
    SDL_DestroyTexture(top_bar_texture);
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(frame);
    return 0;
}
