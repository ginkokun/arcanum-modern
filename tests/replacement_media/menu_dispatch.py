"""Extract the production mouse/pad pending-action and menu delivery paths."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2] / "source/src/ui"
ui = (root / "modern_ui.c").read_text()
pad = (root / "modern_gamepad_ui.inc").read_text()


def definition(source, name):
    return re.search(rf"^static [^\n]+ {name}\([^\n]*\)\n\{{.*?^\}}",
                     source, re.M | re.S).group()


i = ui.index("    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {",
             ui.index("static bool handle_ui_event(SDL_Event* event)\n{"))
mouse = ui[i:ui.index("\n    if(menu) {", i)]
i = ui.index("    if (!native_menu() || pending_action < 400 || pending_action > GRAPHICS_HD_MAPS_ACTION) return;")
dispatch = ui[i:ui.index("    if(type==MM_WINDOW_OPTIONS && key_options_action", i)]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int type; struct {float x,y; bool down; int button;} button;
    struct {int scancode,mod;bool repeat;} key;} SDL_Event;
typedef int SDL_Scancode;
enum {SDL_EVENT_KEY_DOWN=10,SDL_EVENT_KEY_UP,SDL_KMOD_CTRL=1,SDL_KMOD_ALT=2,
    SDL_KMOD_GUI=4,SDL_KMOD_SHIFT=8,SDL_SCANCODE_TAB,SDL_SCANCODE_RETURN,SDL_SCANCODE_SPACE};
typedef struct {SDL_FRect rect;int action,x,y;} PadFocus;
enum {SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_MOUSE_BUTTON_UP,SDL_BUTTON_LEFT=1,TIG_BUTTON_STATE_PRESSED=3,TIG_BUTTON_STATE_RELEASED,MM_WINDOW_OPTIONS};
static bool hud,journal,click_captured,pad_cursor_mode;
static int tactical_pressed_actor,pressed_action=-1,pressed_button,pending_action=-1,pad_focus_count=1,pad_focus_index,pad_draw_context;
static int maintained_pressed_id,maintained_page,maintained_count,maintained_ids[20],maintained_pressed_actor,maintained_actor;
static int options_tab=-1, target, cyclic, changes, refresh_art, refresh_portraits, graphics_keyboard_focus;
enum {EDGE_SCROLL_MORE_ACTION=701,GRAPHICS_HD_ALL_ACTION=702,GRAPHICS_HD_MAPS_ACTION=706};
static int hd_actions;
static bool graphics_hd_action(int type,int action){(void)type;if(action<702 || action>706)return false;++hd_actions;return true;}
enum {VISUAL_MASTER_ACTION=644};
static bool improved=true;
static int world_map_clears;
static void world_map_clear(void){++world_map_clears;}
static bool modern_visual_improvements_enabled(void){return improved;}
static bool modern_visual_improvements_set(bool active){improved=active;++changes;return true;}
static struct { int deadline; } modern_graphics;
static float mouse_x,mouse_y,canvas_w=100,canvas_h=100;
static PadFocus pad_focus_nodes[1];
static bool portrait_target_press(int button,int action){(void)action;return button==SDL_BUTTON_LEFT;}
static int hit(float x,float y){return x>=0 && y>=0 ? target : -1;}
static bool inside(SDL_FRect r,float x,float y){(void)r;(void)x;(void)y;return false;}
static int combat_input_actor(void){return 1;}
static bool hud_region(float x,float y){(void)x;(void)y;return false;}
static int hotbar_offset(void){return 0;}
static bool tactical_active(void){return false;}
static void menu_button_sound(int a,int b){(void)a;(void)b;}
static int pad_screen(void){return 0;}
static int native_panel(void){return 0;}
#define SDL_GetWindowSize(window,w,h) (*(w)=100,*(h)=100)
static void panels_event(SDL_Event* event){(void)event;}
static bool pad_sheet(void){return false;}
static bool pad_graphics(void){return options_tab<0;}
static int pad_value_pair(int action){(void)action;return -1;}
static bool pad_action_available(int action){(void)action;return !modern_graphics.deadline;}
static void modern_pad_log(const char* name,int a,int b){(void)name;(void)a;(void)b;}
static int inven_ui_drag_item_obj_get(void){return 0;}
static bool modern_inventory_gamepad_equip(long long item){(void)item;return false;}
static long long modern_inventory_at(int x,int y){(void)x;(void)y;return 0;}
static bool inventory_match(long long item){(void)item;return false;}
static void modern_inventory_gamepad_activate(int x,int y,bool secondary){(void)x;(void)y;(void)secondary;}
static bool native_menu(void){return true;}
/* This fixture exercises media actions, not Graphics pagination. */
static bool graphics_page_action(int action){(void)action;return false;}
static bool tig_net_is_active(void){return false;}
static int settings;
enum {MODERN_ENEMY_AI_KEY,MODERN_ALLY_AI_KEY,MODERN_AI_PROMPT_KEY};
#define settings_set_value(a,b,c) ((void)(a),(void)(b),(void)(c))
#define settings_save(a) ((void)(a))
static bool save_directory_open,confirming_menu;
static int save_directory_phase,button_count,gamepad;
static struct {int action;bool enabled;} buttons[4];
static int mainmenu_ui_window_type_get(void){return MM_WINDOW_OPTIONS;}
#define modern_pad_barrier(gamepad) ((void)(gamepad))
static void modern_options_adjust(int index,int sign){(void)index;(void)sign;++cyclic;}
#define SDL_Log(...) ((void)0)
static void refresh_media_art(void){++refresh_art;}
static void refresh_media_portraits(void){++refresh_portraits;}
''' + definition(ui, "switch_improved_graphics") + "\n" + definition(ui, "menu_media_action") + "\n" + definition(ui, "graphics_keyboard_event") + "\n" + definition(pad, "pad_hd_action") + "\n" + definition(pad, "pad_activate_focus") + '''
static bool mouse(SDL_Event* event)
{
    bool menu=true;
    int ww=100,wh=100;
''' + mouse + '''
    return false;
}
static void dispatch(int type)
{
''' + dispatch + '''
}
int main(void)
{
    button_count=3;
    buttons[0].action=VISUAL_MASTER_ACTION;buttons[0].enabled=true;
    buttons[1].action=GRAPHICS_HD_MAPS_ACTION;buttons[1].enabled=false;
    buttons[2].action=419;buttons[2].enabled=true;
    graphics_keyboard_focus=-1;
    SDL_Event keys={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_TAB,0,false}};
    assert(graphics_keyboard_event(&keys) && graphics_keyboard_focus==VISUAL_MASTER_ACTION);
    assert(graphics_keyboard_event(&keys) && graphics_keyboard_focus==419);
    keys.key.mod=SDL_KMOD_SHIFT;
    assert(graphics_keyboard_event(&keys) && graphics_keyboard_focus==VISUAL_MASTER_ACTION);
    keys.key.scancode=SDL_SCANCODE_RETURN;keys.key.mod=0;
    assert(graphics_keyboard_event(&keys) && pending_action==VISUAL_MASTER_ACTION);
    keys.type=SDL_EVENT_KEY_UP;pending_action=-1;
    assert(graphics_keyboard_event(&keys) && pending_action==-1);
    modern_graphics.deadline=1;
    assert(!graphics_keyboard_event(&keys)); /* Display confirm owns Enter. */
    modern_graphics.deadline=0;
    target=VISUAL_MASTER_ACTION;
    SDL_Event event={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button={10,10,true,SDL_BUTTON_LEFT}};
    assert(mouse(&event) && pending_action==-1);
    event.type=SDL_EVENT_MOUSE_BUTTON_UP;event.button.down=false;
    assert(mouse(&event) && pending_action==target);
    dispatch(MM_WINDOW_OPTIONS);
    assert(!improved && changes==1 && pending_action==-1 && !cyclic);

    /* The same row turns it on again, and every kind of picture is read anew. */
    pad_focus_nodes[0].action=target;
    pad_activate_focus(false);
    assert(pending_action==target);
    dispatch(MM_WINDOW_OPTIONS);
    assert(improved && changes==2 && pending_action==-1 && !cyclic);
    assert(refresh_art==2 && refresh_portraits==2 && world_map_clears==2);

    pad_activate_focus(false);
    modern_graphics.deadline=1;
    dispatch(MM_WINDOW_OPTIONS);
    modern_graphics.deadline=0;
    options_tab=0;
    pad_activate_focus(false);
    dispatch(MM_WINDOW_OPTIONS);
    options_tab=-1;
    assert(changes==2 && !cyclic);
    pending_action=430;options_tab=1;dispatch(MM_WINDOW_OPTIONS);
    assert(cyclic==1);
    pending_action=GRAPHICS_HD_MAPS_ACTION;options_tab=-1;dispatch(MM_WINDOW_OPTIONS);
    assert(hd_actions==1 && pending_action==-1 && changes==2);
    /* The focus may rest on a button that its own download switched off. */
    pad_focus_nodes[0].action=GRAPHICS_HD_ALL_ACTION;
    modern_graphics.deadline=1;pad_activate_focus(false);assert(pending_action==-1);
    modern_graphics.deadline=0;pad_activate_focus(false);assert(pending_action==GRAPHICS_HD_ALL_ACTION);
}
'''
with tempfile.TemporaryDirectory(prefix="arcanum-media-dispatch-") as directory:
    work = Path(directory)
    source = work / "dispatch.c"
    binary = work / "dispatch"
    source.write_text(code)
    subprocess.run(shlex.split(os.environ.get("CC", "cc")) + [
        "-std=c11", "-Wall", "-Wextra", "-Werror", "-DARC_MOVIE_REPLACEMENT_LAYER",
        str(source), "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary)], check=True)
print("PASS: real keyboard focus, mouse release and pad activation use the production menu dispatcher")
