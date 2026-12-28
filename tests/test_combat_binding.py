#!/usr/bin/env python3
"""Check combat chords, end-turn separation and physical key ownership."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = (root / 'source/src/ui/modern_ui.c').read_text()
keys = (root / 'source/src/ui/modern_keys.inc').read_text()
intgame = (root / 'source/src/ui/intgame.c').read_text()
panels = (root / 'source/src/ui/modern_panels.inc').read_text()

def function(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}', start) + 2]

code = r'''
#include <assert.h>
#include <stdbool.h>
#include <string.h>
typedef int SDL_Scancode;
enum {SDL_BUTTON_MIDDLE=2};
enum {SDL_SCANCODE_UNKNOWN, SDL_SCANCODE_SPACE=44, SDL_SCANCODE_LEFTBRACKET=47, SDL_SCANCODE_RIGHTBRACKET=48, SDL_SCANCODE_COMMA=54, SDL_SCANCODE_PERIOD=55, SDL_SCANCODE_SLASH=56, SDL_SCANCODE_F5=62, SDL_SCANCODE_COUNT=512};
enum {SDL_KMOD_SHIFT=3, SDL_KMOD_CTRL=192, SDL_KMOD_ALT=768, SDL_KMOD_GUI=3072};
enum {SDL_EVENT_KEY_DOWN, SDL_EVENT_KEY_UP, SDL_EVENT_WINDOW_FOCUS_LOST, INTGAME_MODE_MAIN=0, INTGAME_MODE_SPELL, INTGAME_MODE_SKILL,
    INTGAME_MODE_ITEM, INTGAME_MODE_DIALOG=10, INTGAME_MODE_LOGBOOK};
typedef struct {int type; struct {int scancode,mod; bool repeat;} key;} SDL_Event;
// SDL controller behavior is covered by check-gamepad; model event ownership here.
static int gamepad;
static bool gamepad_consumed;
static bool modern_pad_event(int* pad,SDL_Event* event){(void)pad;(void)event;return gamepad_consumed;}
enum {SDL_EVENT_MOUSE_MOTION=100};
static bool pad_owns_pointer;
static bool active,panel,typing;
static bool hud_hidden,click_captured,party_capture;
static int button_count,pressed_action,party_menu_obj,maintained_pressed_id,redraws;
static void tig_window_invalidate_rect(void* rect){assert(!rect);redraws++;}
static int mode,pending_action=-1,tactical_pressed_actor;
static void* window;
static bool SDL_TextInputActive(void* w){(void)w;return typing;}
static bool modern_camera_enabled(void){return !panel;}
static bool follow_camera;
static unsigned follow_walk_taps;
static bool modern_follow_camera_active(void){return follow_camera && !active && !panel;}
static int native_panel(void);
static int intgame_mode_get(void){return mode;}
static bool tactical_active(void){return active;}
#ifdef ARC_HD_SLICE
static bool graphics_key, in_game=true, enabled=true, menu, journal, save_directory_open;
static bool focused=true, movie, slide, intgame_big_window_locked, menu_suspended, improved=true;
static bool modern_visual_improvements_enabled(void){return improved;}
static int selector;
enum { MM_WINDOW_SHOP = 42 };
typedef struct { int unused; } ModernSchematic;
static int mainmenu_ui_window_type_get(void){return 0;}
static bool inven_ui_is_created(void){return false;}
static const char* modern_written_text(void){return NULL;}
static bool play_sheet(void){return panel;}
static bool wmap_ui_is_created(void){return false;}
static bool modern_dialog_state(void){return false;}
static int modern_sleep_count(void){return 0;}
static bool modern_schematic_state(ModernSchematic* scheme){(void)scheme;return false;}
static int modern_fate_count(void){return 0;}
static struct { bool active; } portrait_editor;
static struct { bool pages; } album;
static bool mainmenu_ui_is_active(void){return menu;}
static bool slide_ui_is_active(void){return slide;}
static void* SDL_GetKeyboardFocus(void){return focused ? window : (void*)1;}
#endif
static bool modern_graphics_safe(void){return !active && !typing;}
static int combat_input_actor(void){return 42;}
static bool tig_movie_is_playing(void){
#ifdef ARC_HD_SLICE
    return movie;
#else
    return false;
#endif
}
static bool tactical_camera_event(SDL_Event* e){(void)e;return false;}
static bool view_slide_event(SDL_Event* e){(void)e;return false;}
static void hotbar_event(SDL_Event* e){(void)e;}
'''
code += 'enum {' + ','.join(f'SDL_SCANCODE_{chr(65+i)}={i+4}' for i in range(26)) + '};\n'
code += 'enum {' + ','.join(f'SDL_SCANCODE_{(i+1)%10}={i+30}' for i in range(10)) + '};\n'
code += "static int SDL_GetScancodeFromKey(int key,void* mods){(void)mods;return key-'a'+SDL_SCANCODE_A;}\n"
code += keys[keys.index('enum {KB_'):keys.index('static const char* tr(')]
code += keys[keys.index('static int key_chord'):keys.index('static const char* key_name')]
code += function(keys, 'static int key_default(int i)')
code += '\n#ifdef ARC_HD_SLICE\n' + function(panels, 'static int native_panel(void)') + '\n'
code += '#else\nstatic int native_panel(void){return panel;}\n#endif\n'
code += function(ui, 'static void toggle_hud(void)')
code += function(ui, 'static bool handle_binding_event(SDL_Event* event)')
code += '\nstatic bool modern_hud = true;\nstatic bool handle_ui_event(SDL_Event* e){return modern_hud && handle_binding_event(e);}\n'
code += '\n#ifdef ARC_HD_SLICE\n' + function(intgame, 'bool intgame_big_window_is_locked(void)') + '\n'
code += function(ui, 'static bool graphics_key_context(void)') + '\n'
code += function(ui, 'static bool handle_graphics_key_event(const SDL_Event* event)') + '\n#endif\n'
code += function(ui, 'static bool handle_event(SDL_Event* event)')
code += r'''
static bool press(int key,int mods){
    SDL_Event e={.type=SDL_EVENT_KEY_DOWN,.key={key,mods,false}};
    pending_action=-1;
    bool consumed=handle_event(&e);
    e.type=SDL_EVENT_KEY_UP;handle_event(&e);
    return consumed;
}
int main(void){
    memcpy(key_binding,key_defaults,sizeof(key_binding));
#ifdef ARC_HD_SLICE
    key_binding[KB_GRAPHICS]=key_default(KB_GRAPHICS);
    SDL_Event f5={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_F5,0,false}};
    assert(!handle_event(&f5) && !graphics_key); /* Plain F5 down reaches stock. */
    f5.key.repeat=true;f5.key.mod=SDL_KMOD_SHIFT;
    assert(!handle_event(&f5) && !graphics_key); /* Adding Shift mid-hold cannot steal UP. */
    f5.type=SDL_EVENT_KEY_UP;
    assert(!handle_event(&f5) && !graphics_key);
    f5.type=SDL_EVENT_KEY_DOWN;f5.key.repeat=false;
    assert(handle_event(&f5) && graphics_key);
    f5.key.repeat=true;
    assert(handle_event(&f5) && graphics_key);
    f5.type=SDL_EVENT_KEY_UP;f5.key.mod=0;
    movie=true;
    assert(handle_event(&f5) && graphics_key); /* F5 UP is held even after Shift goes up. */
    movie=false;graphics_key=false;
    f5.type=SDL_EVENT_KEY_DOWN;f5.key.repeat=false;f5.key.mod=SDL_KMOD_SHIFT;
    assert(handle_event(&f5) && graphics_key);
    SDL_Event lose_focus={.type=SDL_EVENT_WINDOW_FOCUS_LOST};
    assert(!handle_event(&lose_focus) && !graphics_key);
    f5.key.mod=0;
    assert(!handle_event(&f5) && !graphics_key); /* A fresh press after a lost release. */
    f5.type=SDL_EVENT_KEY_UP;
    assert(!handle_event(&f5) && !graphics_key);
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_CTRL|SDL_KMOD_SHIFT));
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_ALT|SDL_KMOD_SHIFT));
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_GUI|SDL_KMOD_SHIFT));
    enabled=false;modern_hud=false; /* F9 Classic, native input hook still running. */
    intgame_big_window_locked=true;panel=true; /* An open stock panel takes the lock. */
    assert(native_panel()==0 && !journal && mode==INTGAME_MODE_MAIN);
    f5.type=SDL_EVENT_KEY_DOWN;f5.key.mod=SDL_KMOD_SHIFT;
    assert(!handle_event(&f5) && !graphics_key);
    f5.type=SDL_EVENT_KEY_UP;f5.key.mod=0;
    assert(!handle_event(&f5) && !graphics_key);
    intgame_big_window_locked=false;panel=false;
    mode=INTGAME_MODE_LOGBOOK;
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_SHIFT) && !graphics_key);
    mode=INTGAME_MODE_MAIN;
    f5.type=SDL_EVENT_KEY_DOWN;f5.key.mod=0;
    assert(!handle_event(&f5));
    f5.type=SDL_EVENT_KEY_UP;
    assert(!handle_event(&f5) && !graphics_key);
    assert(press(SDL_SCANCODE_F5,SDL_KMOD_SHIFT) && graphics_key);
    enabled=true;modern_hud=true;graphics_key=false;
    key_binding[KB_GRAPHICS]=0;
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_SHIFT) && !graphics_key);
    key_binding[KB_GRAPHICS]=SDL_SCANCODE_B;
    assert(!press(SDL_SCANCODE_F5,SDL_KMOD_SHIFT) && !graphics_key);
    active=true;assert(press(SDL_SCANCODE_B,0) && !graphics_key);
    improved=false;assert(press(SDL_SCANCODE_B,0) && graphics_key); /* Notice can queue safely. */
    improved=true;graphics_key=false;active=false;
    typing=true;assert(!press(SDL_SCANCODE_B,0) && !graphics_key);typing=false;
    assert(press(SDL_SCANCODE_B,0) && graphics_key && pending_action==-1);
    assert(press(SDL_SCANCODE_B,0) && !graphics_key && pending_action==-1);
#else
    assert(!press(SDL_SCANCODE_F5,0));
    SDL_Event f5={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_F5,SDL_KMOD_SHIFT,false}};
    assert(!handle_event(&f5));
    f5.type=SDL_EVENT_KEY_UP;f5.key.mod=0;
    assert(!handle_event(&f5));
#endif
    gamepad_consumed=true;
    assert(press(SDL_SCANCODE_R,0) && pending_action==-1);
    gamepad_consumed=false;
    assert(press(SDL_SCANCODE_W,0) && follow_walk_taps==0);
    follow_camera=true;
    SDL_Event toggle={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_U,0,false}};
    button_count=4;pressed_action=300;party_menu_obj=42;party_capture=true;
    assert(handle_event(&toggle) && hud_hidden && redraws==1 && follow_camera);
    assert(!button_count && pressed_action==-1 && !party_menu_obj && !party_capture && click_captured);
    toggle.key.repeat=true;
    assert(handle_event(&toggle) && hud_hidden && redraws==1);
    toggle.type=SDL_EVENT_KEY_UP;
    assert(handle_event(&toggle) && hud_hidden);
    assert(press(SDL_SCANCODE_1,0) && pending_action==300 && hud_hidden);
    panel=true;assert(press(SDL_SCANCODE_U,0) && hud_hidden);panel=false;
    mode=INTGAME_MODE_DIALOG;assert(press(SDL_SCANCODE_U,0) && hud_hidden);mode=0;
    typing=true;assert(!press(SDL_SCANCODE_U,0) && hud_hidden);typing=false;
    assert(!press(SDL_SCANCODE_U,SDL_KMOD_CTRL) && hud_hidden);
    key_binding[KB_HUD]=SDL_SCANCODE_B|KEY_SHIFT;
    assert(!press(SDL_SCANCODE_U,0) && hud_hidden);
    assert(press(SDL_SCANCODE_B,SDL_KMOD_SHIFT) && !hud_hidden && redraws==2 && follow_camera);
    key_binding[KB_HUD]=SDL_SCANCODE_U;
    assert(press(SDL_SCANCODE_W,0) && follow_walk_taps==1);
    follow_walk_taps=0;
    assert(press(SDL_SCANCODE_R,0) && pending_action==7);
    assert(press(SDL_SCANCODE_L,0) && pending_action==0);
    assert(press(SDL_SCANCODE_G,0) && pending_action==3);
    assert(press(SDL_SCANCODE_M,0) && pending_action==6);
    assert(press(SDL_SCANCODE_H,0) && pending_action==9);
    assert(press(SDL_SCANCODE_H,1) && pending_action==951);
    assert(press(SDL_SCANCODE_A,1) && pending_action==952);
    assert(press(SDL_SCANCODE_1,0) && pending_action==300);
    assert(press(SDL_SCANCODE_1,SDL_KMOD_SHIFT) && pending_action==310);
    assert(press(SDL_SCANCODE_0,SDL_KMOD_SHIFT) && pending_action==319);
    assert(!press(SDL_SCANCODE_COMMA,0));
    assert(!press(SDL_SCANCODE_PERIOD,0));
    assert(!press(SDL_SCANCODE_SLASH,0));
    /* Party selection: physical keys, one action per press, never from a panel or text field. */
    assert(press(SDL_SCANCODE_LEFTBRACKET,0) && pending_action==1113);
    assert(press(SDL_SCANCODE_RIGHTBRACKET,0) && pending_action==1114);
    SDL_Event hold={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_RIGHTBRACKET,0,false}};
    assert(handle_event(&hold));pending_action=-1;hold.key.repeat=true;
    assert(handle_event(&hold) && pending_action==-1);
    hold.type=SDL_EVENT_KEY_UP;assert(handle_event(&hold) && pending_action==-1);
    for(int id=KB_PARTY_PREVIOUS;id<=KB_PARTY_NEXT;id++){
        int key=key_binding[id];
        panel=true;assert(press(key,0) && pending_action==-1);panel=false;
        mode=INTGAME_MODE_DIALOG;assert(press(key,0) && pending_action==-1);mode=0;
        typing=true;assert(!press(key,0) && pending_action==-1);typing=false;
        /* With a modifier, the engine's developer shortcuts on the bracket keys still get the event. */
        assert(!press(key,SDL_KMOD_CTRL) && !press(key,SDL_KMOD_ALT) && !press(key,SDL_KMOD_SHIFT));
        /* Those shortcuts act on release. */
        SDL_Event release={.type=SDL_EVENT_KEY_UP,.key={key,SDL_KMOD_CTRL,false}};
        assert(!handle_event(&release) && pending_action==-1);
    }
    key_binding[KB_PARTY_NEXT]=SDL_SCANCODE_N;key_binding[KB_PARTY_PREVIOUS]=SDL_SCANCODE_N|KEY_SHIFT;
    assert(press(SDL_SCANCODE_N,0) && pending_action==1114);
    assert(press(SDL_SCANCODE_N,SDL_KMOD_SHIFT) && pending_action==1113);
    assert(!press(SDL_SCANCODE_RIGHTBRACKET,0) && pending_action==-1);
    memcpy(key_binding,key_defaults,sizeof(key_binding));
    active=true;
    assert(press(SDL_SCANCODE_U,0) && hud_hidden && pending_action==-1);
    assert(press(SDL_SCANCODE_U,0) && !hud_hidden && pending_action==-1);
    assert(press(SDL_SCANCODE_W,0) && follow_walk_taps==0);
    assert(press(SDL_SCANCODE_R,0) && pending_action==7);
    assert(press(SDL_SCANCODE_SPACE,0) && pending_action==1112);
    assert(press(SDL_SCANCODE_E,0) && pending_action==1100);
    assert(tactical_pressed_actor==42);
    panel=true;assert(press(SDL_SCANCODE_R,0) && pending_action==-1);panel=false;
    mode=INTGAME_MODE_DIALOG;assert(press(SDL_SCANCODE_R,0) && pending_action==-1);mode=0;
    typing=true;assert(!press(SDL_SCANCODE_R,0) && pending_action==-1);typing=false;
    assert(!press(SDL_SCANCODE_R,SDL_KMOD_CTRL) && pending_action==-1);
    key_binding[KB_COMBAT]=SDL_SCANCODE_E|KEY_SHIFT;
    assert(press(SDL_SCANCODE_E,1) && pending_action==7);
    assert(press(SDL_SCANCODE_E,0) && pending_action==1100);
    assert(press(SDL_SCANCODE_R,0) && pending_action==-1);
    key_binding[KB_COMBAT]=0;
    assert(press(SDL_SCANCODE_R,0) && pending_action==-1);
    memcpy(key_binding,key_defaults,sizeof(key_binding));
    SDL_Event e={.type=SDL_EVENT_KEY_DOWN,.key={SDL_SCANCODE_R,0,false}};
    assert(handle_event(&e) && pending_action==7);pending_action=-1;
    e.key.repeat=true;e.key.mod=SDL_KMOD_SHIFT;
    assert(handle_event(&e) && pending_action==-1);
    e.type=SDL_EVENT_KEY_UP;assert(handle_event(&e) && pending_action==-1);
    key_binding[KB_MODE]=SDL_SCANCODE_R|KEY_SHIFT;
    assert(press(SDL_SCANCODE_SPACE,0) && pending_action==-1);
    assert(press(SDL_SCANCODE_R,SDL_KMOD_SHIFT) && pending_action==1112);
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-binding-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra',
                    '-Wno-unused-variable', str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-DARC_HD_SLICE', str(path/'test.c'), '-o', str(path/'hd')], check=True)
    subprocess.run([str(path/'hd')], check=True)
print('PASS: original actions, movement exceptions, rebinding, native Space, modifiers, panels and held-key release')
