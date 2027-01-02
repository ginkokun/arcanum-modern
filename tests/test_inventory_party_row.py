#!/usr/bin/env python3
"""Party portraits above the inventory: layout, giving by drag, switching and marks."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
row = (ui / "modern_inventory_party.inc").read_text(encoding="utf-8")
panels = (ui / "modern_panels.inc").read_text(encoding="utf-8")

# Own inventory only, and out of the controller's focus order.
assert "bool party=inv.mode==INVEN_UI_MODE_INVENTORY && inventory_party_visible();" in panels
assert "buttons[button_count" not in row
# The row sees a release before the quick slots do, and acts after the engine's drag.
event = panels[panels.index("static bool panels_event(SDL_Event* event)"):]
assert event.index("inventory_party_event(event)") < event.index("binding_event(event))return true;")
tick = panels[panels.index("static void panels_tick(void)"):]
assert tick.index("panel_event_count=0;\n    inventory_party_tick();") > tick.index("modern_inventory_mouse(")

code = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef unsigned char Uint8;
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {Uint8 r,g,b,a;} SDL_Color;
typedef struct {int type;struct {Uint8 button;} button;} SDL_Event;
enum {SDL_EVENT_MOUSE_BUTTON_DOWN=1,SDL_EVENT_MOUSE_BUTTON_UP,SDL_EVENT_MOUSE_MOTION,SDL_BUTTON_LEFT=1,SDL_BUTTON_RIGHT=3};
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
#define OBJ_HANDLE_NULL 0
static size_t SDL_strlcpy(char* d,const char* s,size_t n){snprintf(d,n,"%s",s);return strlen(s);}
enum {INVEN_UI_MODE_INVENTORY,INVEN_UI_MODE_LOOT,INTGAME_MODE_INVEN=0,INTGAME_MODE_QUANTITY,BUTTON_FONT=5,FIT_UNUSABLE=2,
    STAT_CARRY_WEIGHT=0,ENCUMBRANCE_LEVEL_SIGNIFICANT=4,HOTKEY_NONE=0,HOTKEY_ITEM,HOTKEY_SPELL};
typedef struct {int mode;int64_t pc;} ModernInventory;
static const SDL_Color MUTED={1,0,0,255},MENU_IVORY={2,0,0,255},UI_RED={3,0,0,255},GOLD={4,0,0,255};
static void* hud_atlas;
static SDL_FRect inventory_rect;
static float mouse_x,mouse_y,canvas_w=1600,glyph=10;
static int party_count,inv_mode,ui_mode,panel=2,name_length=8,marks,bars,text_scale=100;
static int64_t shown=1,held,heavy,given_to,switched_to;
static bool main_menu,combat,binding_pressed,binding_moved,captured;
static struct {int type;} binding_drag;
static char hint[256],beside[256];static float hint_center;
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static const char* tr(const char* fr,const char* en){assert(*fr);return en;}
static int64_t player_get_local_pc_obj(void){return 1;}
static bool obj_handle_is_valid(int64_t o){return o>0;}
static bool mainmenu_ui_is_active(void){return main_menu;}
static int native_panel(void){return panel;}
static int intgame_mode_get(void){return ui_mode;}
static int64_t inven_ui_drag_item_obj_get(void){return held;}
static bool modern_inventory_state(ModernInventory* s){*s=(ModernInventory){inv_mode,shown};return true;}
static int modern_followers_get(int64_t* list,int n){assert(n>=party_count);for(int i=0;i<party_count;i++)list[i]=i+2;return party_count;}
static const char* actor_name(int64_t o){static char t[64];snprintf(t,sizeof(t),"%0*d",name_length,(int)o);return t;}
static SDL_FRect button_text_bounds(int f,const char* t){(void)f;return (SDL_FRect){0,0,strlen(t)*glyph,20};}
static void SDL_CaptureMouse(bool on){captured=on;}
static float tips;
static float pad_inventory_tips(float right,float y,bool draw){(void)right;(void)y;assert(!draw);return tips;}
static int releases;static void sub_573730(void){releases++;}
static void modern_inventory_give_held(int64_t to){given_to=to;held=0;}
static void inventory_show_party_member(int64_t to){switched_to=to;}
static bool inventory_can_switch_member(const ModernInventory* inv){return inv->mode==INVEN_UI_MODE_INVENTORY && !held && !combat;}
static bool inventory_member_ready(int64_t m){return m!=5;}
static int modern_inventory_give_reason(int64_t i,int64_t to,int n){assert(i && to && n==1);return combat?-2:to==heavy;}
static void item_reason_text(int64_t i,int64_t c,int r,bool refusal,char* t,size_t n){assert(i && c && r && !refusal);snprintf(t,n,"too heavy");}
static int item_total_weight(int64_t o){return o*100;}
static int stat_level_get(int64_t o,int s){assert(o && s==STAT_CARRY_WEIGHT);return 400;}
static int critter_encumbrance_level_get(int64_t o){return (int)o;}
static void fill(SDL_FRect r,SDL_Color c){if(r.h==4 && c.r!=72){bars++;assert(r.w>0 && r.w<=canvas_w && (c.r==UI_RED.r || c.r==GOLD.r));}}
static void outline(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void hud_button_surface(SDL_FRect r,bool a,bool b,bool c){(void)r;(void)a;(void)b;(void)c;}
static SDL_FRect face;
static void tactical_portrait(int64_t o,SDL_FRect r){face=r;assert(o && r.w>0 && r.h>0);}
static void draw_item_mark(int m,float x,float y,float s){assert(m==FIT_UNUSABLE && x>0 && y>0 && s>0);marks++;}
static float face_mark_side(float face){assert(face>0);return face*.42f;}
static bool button_label(int f,const char* t,SDL_FRect r,bool c,SDL_Color k){assert(f && !c && k.a && r.w>0);snprintf(beside,sizeof(beside),"%s",t);return false;}
static void* slip_sheet;static void hud_slip(SDL_FRect r){assert(r.w>0 && r.h>0);}
static float text_line_height(void){return 27;}
static void hud_control_hint(const char* t,SDL_FRect r,float x,float w){assert(r.w>0 && w>0);snprintf(hint,sizeof(hint),"%s",t);hint_center=x;}
/* The painted window: plates on pins over the case, and its own line for the tips. */
typedef struct {int x,y,w,h;} SDL_Rect;
enum {GAME_WOOD=64,PIECE_PIN=1,PIECE_PLATE,PIECE_PLATE_ON,PIECE_SMALL_FACE};
static const SDL_Color GAME_CHOSEN={5,0,0,255},GAME_TEXT={6,0,0,255};
static bool drawing_game_window,tips_fit;static void *game_sheet,*renderer;
typedef struct {float left;} InventoryPlaces;
static void inventory_columns(InventoryPlaces* p,SDL_FRect r,bool single,float a,float b){assert(single && a>0 && b>0);p->left=r.x+24;}
static float game_wood_width(const InventoryPlaces* p,SDL_FRect r){return r.x+r.w-24-p->left;}
static int pins,plates,chosen;static bool clipped;static SDL_FRect plate;
static bool game_tips_fit(const ModernInventory* inv,float width,float height){assert(inv->mode==INVEN_UI_MODE_INVENTORY && width<inventory_rect.w && height==GAME_WOOD);return tips_fit;}
static void SDL_SetRenderClipRect(void* to,const SDL_Rect* r)
{assert(to==renderer && clipped==!r);clipped=r!=NULL;if(r)assert(r->x<=0 && r->x+r->w>=canvas_w && r->y<=0 && r->y+r->h<=inventory_rect.y);}
static void game_piece(int piece,SDL_FRect r)
{
    assert(r.w>0 && r.h>0 && drawing_game_window);
    if(piece==PIECE_PIN) {
        /* Under its plate and beside the steel corners; the clip ends it at the edge of the case. */
        assert(clipped && r.x>=inventory_rect.x+44 && r.x+r.w<=inventory_rect.x+inventory_rect.w-44 && r.y+r.h>=inventory_rect.y);
        plate=r;pins++;
    } else if(piece==PIECE_PLATE || piece==PIECE_PLATE_ON) {
        assert(!clipped && plate.x>r.x && plate.x+plate.w<r.x+r.w && plate.y<r.y+r.h);
        plates++;chosen+=piece==PIECE_PLATE_ON;
    }
}
static void game_piece_tinted(int piece,SDL_FRect r,SDL_Color c){(void)c;assert(piece==PIECE_PLATE_ON && r.w>0);}
''' + row + r'''
static void layout(int companions,float width,int letters)
{
    party_count=companions;name_length=letters;inventory_rect=(SDL_FRect){14,61,width,834};canvas_w=width+28;
    held=given_to=switched_to=heavy=0;shown=1;binding_pressed=combat=main_menu=false;panel=2;inv_mode=ui_mode=0;
    if(inventory_party_visible())inventory_party_layout(inventory_rect);
}
static void point(int i){SDL_FRect r=inventory_party.tiles[i];mouse_x=r.x+r.w/2;mouse_y=r.y+r.h/2;}
static bool send(int type,int button){SDL_Event e={type,{button}};return inventory_party_event(&e);}
static void draw(void){ModernInventory inv;modern_inventory_state(&inv);marks=bars=0;hint[0]=beside[0]=0;draw_inventory_party(&inv);beside[0]=0;draw_inventory_party_hint(&inv);}

int main(void)
{
    /* Nobody to show: no row, and the panel keeps its place. */
    layout(0,1550,8);assert(!inventory_party.count);main_menu=true;party_count=3;assert(!inventory_party_visible());
    /* Names while they fit, portraits alone after that, never over the panel. */
    for(int companions=1;companions<=128;companions+=companions<10?1:20)for(int letters=2;letters<=30;letters+=7)for(int small=0;small<2;small++) {
        layout(companions,small?1172:1550,letters);
        assert(inventory_party.count>=2 && (inventory_party.count==companions+1 || companions>15));
        for(int i=0;i<inventory_party.count;i++) {
            SDL_FRect r=inventory_party.tiles[i];
            assert(r.y>=0 && r.y+r.h<inventory_rect.y && r.x>=inventory_rect.x && r.x+r.w<=inventory_rect.x+inventory_rect.w);
            if(i)assert(r.x>=inventory_party.tiles[i-1].x+inventory_party.tiles[i-1].w);
        }
    }
    layout(4,1550,12);assert(inventory_party.names);layout(7,1172,18);assert(!inventory_party.names && inventory_party.count==8);
    /* Controller tips take the right end: names go first, and nobody is covered. */
    layout(3,1172,12);assert(inventory_party.names);
    tips=580;layout(3,1172,12);assert(!inventory_party.names && inventory_party.count==4);
    for(int people=1;people<=8;people++)for(int width=1172;width<=1550;width+=378) {
        layout(people,width,12);
        SDL_FRect last=inventory_party.tiles[inventory_party.count-1];
        assert(inventory_party.count==people+1 && last.x+last.w+12<=inventory_party.right-tips);
        assert(inventory_party.right<=inventory_rect.x+inventory_rect.w);
    }
    tips=0;

    /* A click switches; releasing elsewhere, or the right button, does not. */
    layout(4,1550,8);point(2);assert(send(SDL_EVENT_MOUSE_BUTTON_DOWN,1) && send(SDL_EVENT_MOUSE_BUTTON_UP,1));
    inventory_party_tick();assert(switched_to==3 && !given_to);
    layout(4,1550,8);point(2);send(SDL_EVENT_MOUSE_BUTTON_DOWN,1);point(3);assert(send(SDL_EVENT_MOUSE_BUTTON_UP,1));inventory_party_tick();assert(!switched_to);
    point(2);send(SDL_EVENT_MOUSE_BUTTON_DOWN,1);mouse_y=500;assert(send(SDL_EVENT_MOUSE_BUTTON_UP,1));inventory_party_tick();assert(!switched_to);
    assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,1) && !send(SDL_EVENT_MOUSE_BUTTON_UP,1));
    point(2);assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,3) && !send(SDL_EVENT_MOUSE_BUTTON_UP,3));

    /* Dragging gives, also when the engine has not picked the item up yet. */
    layout(4,1550,8);held=9;point(1);assert(send(SDL_EVENT_MOUSE_BUTTON_UP,1));inventory_party_tick();assert(given_to==2 && !switched_to);
    layout(4,1550,8);binding_pressed=captured=true;binding_drag.type=HOTKEY_ITEM;point(3);send(SDL_EVENT_MOUSE_BUTTON_UP,1);
    inventory_party_tick();assert(given_to==4 && !binding_pressed && !captured);
    layout(4,1550,8);binding_pressed=true;binding_drag.type=HOTKEY_SPELL;point(3);send(SDL_EVENT_MOUSE_BUTTON_UP,1);inventory_party_tick();assert(!given_to);
    inventory_party_tick();assert(!given_to && !switched_to);

    /* A press on an empty cell released here still ends in the engine, once. */
    layout(4,1550,8);releases=0;mouse_y=500;assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,1));point(2);assert(send(SDL_EVENT_MOUSE_BUTTON_UP,1));
    inventory_party_tick();inventory_party_tick();assert(releases==1 && !given_to && !switched_to);

    /* Not in shared inventories, nor behind the amount window. */
    layout(4,1550,8);point(1);inv_mode=INVEN_UI_MODE_LOOT;assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,1));
    inv_mode=0;ui_mode=INTGAME_MODE_QUANTITY;assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,1));ui_mode=0;panel=1;assert(!send(SDL_EVENT_MOUSE_BUTTON_DOWN,1));

    /* Marks and words while dragging. */
    layout(4,1550,8);held=9;heavy=3;point(1);draw();assert(marks==1 && bars==5 && !strcmp(hint,"Give to 00000002") && hint_center>mouse_x+84);
    point(2);draw();assert(!strcmp(hint,"too heavy"));point(0);draw();assert(!strcmp(hint,""));
    combat=true;draw();assert(marks==4);
    layout(4,1550,8);point(1);draw();assert(!marks && !*hint);
    /* Alone, the portraits name the person beside the row, or below when it is full. */
    layout(7,1172,18);point(3);draw();assert(!strcmp(beside,"000000000000000004") && !*hint);
    held=9;draw();assert(!strcmp(beside,"Give to 000000000000000004"));
    layout(18,1172,18);point(3);draw();assert(!strcmp(hint,"000000000000000004"));

    /* On the walnut case every plate stands on its pins, whatever the party and the width. */
    game_sheet=&game_sheet;
    for(int width=1172;width<=1550;width+=378)for(int companions=1;companions<=18;companions++)for(int letters=2;letters<=30;letters+=7) {
        layout(companions,width,letters);drawing_game_window=true;pins=plates=chosen=0;
        ModernInventory inv;modern_inventory_state(&inv);draw_inventory_party(&inv);
        assert(plates==inventory_party.count && chosen==1 && pins>=plates && pins<=2*plates && !clipped);
        if(companions==1 && letters==2)assert(face.w==40 && face.h==40);
        drawing_game_window=false;
    }
    /* The tips leave the row when the window has a line for them, and nothing lies on it. */
    tips=580;layout(3,1172,12);assert(!inventory_party.names);
    tips_fit=true;layout(3,1172,12);assert(inventory_party.names);
    game_tips_over=true;layout(3,1172,12);assert(!inventory_party.names);game_tips_over=false;
    game_sheet=NULL;layout(3,1172,12);assert(!inventory_party.names);
    puts("PASS: party row layout, dragging, switching, refusals, names and shared inventories");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-party-row-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
