#!/usr/bin/env python3
"""Right-click item menu: contents, place on screen, clicks, closing and routing."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
menu = (ui / "modern_item_menu.inc").read_text(encoding="utf-8")
panels = (ui / "modern_panels.inc").read_text(encoding="utf-8")
modern = (ui / "modern_ui.c").read_text(encoding="utf-8")
pad = (ui / "modern_gamepad_ui.inc").read_text(encoding="utf-8")
inven = (ui / "inven_ui.c").read_text(encoding="utf-8")
header = (ui / "modern_ui.h").read_text(encoding="utf-8")
actions = header[header.index("typedef enum ModernItemAction {"):header.index("ModernItemAction modern_inventory_item_action(")]

# Only a mouse release over an item opens the menu. Otherwise the click goes on as before.
assert re.search(r"if\(p==2 && e==TIG_MESSAGE_MOUSE_RIGHT_BUTTON_UP && item_menu_open\(modern_inventory_at\(xx,yy\)\)\)return true;\n"
                 r"\s*if\(motion .*panel_mouse_queue\(r->kind,xx,yy,e\);", panels)
assert (panels + modern + pad).count("item_menu_open(") == 2
# The controller still sends its right click straight to the engine and never sees the rows.
activate = inven[inven.index("void modern_inventory_gamepad_activate("):]
assert "modern_inventory_mouse(" in activate[:activate.index("\n}")]
assert "buttons[button_count" not in menu and "button(" not in re.sub(r"\w+_button\(", "", menu)
# The menu sees events first and acts between frames.
assert modern.index("if(item_menu_event(event))return true;") < modern.index("if(inventory_sort_event(event))return true;")
assert "item_menu_tick();\n    panels_tick();" in modern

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
enum {SDL_EVENT_WINDOW_FOCUS_LOST=1,SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_MOUSE_BUTTON_UP,SDL_EVENT_KEY_DOWN,SDL_EVENT_KEY_UP,
    SDL_EVENT_MOUSE_MOTION,SDL_EVENT_MOUSE_WHEEL};
enum {SDL_BUTTON_LEFT=1,SDL_BUTTON_MIDDLE,SDL_BUTTON_RIGHT,SDL_SCANCODE_ESCAPE=41,SDL_SCANCODE_I=12,SDL_MOUSEWHEEL_FLIPPED=1};
typedef struct {int type;struct {float x,y;Uint8 button;} button;struct {float x,y;} motion;
    struct {float y;int direction;} wheel;struct {int scancode;} key;} SDL_Event;
#define SDL_clamp(v,a,b) ((v)<(a)?(a):(v)>(b)?(b):(v))
#define SDL_min(a,b) ((a)<(b)?(a):(b))
static size_t SDL_strlcpy(char* d,const char* s,size_t n){snprintf(d,n,"%s",s);return strlen(s);}
''' + actions + r'''
enum {ITEM_CANNOT_OK,ITEM_CANNOT_TOO_HEAVY,ITEM_CANNOT_NOT_DROPPABLE=11};
enum {INVEN_UI_MODE_INVENTORY,INVEN_UI_MODE_BARTER,INVEN_UI_MODE_LOOT,INVEN_UI_MODE_STEAL};
enum {INTGAME_MODE_MAIN,INTGAME_MODE_INVEN,INTGAME_MODE_QUANTITY,INTGAME_MODE_SPELL};
enum {BUTTON_FONT=5,FIT_UNUSABLE=2};
typedef struct {int mode;int64_t pc;} ModernInventory;
static const SDL_Color MUTED={1,1,1,255},MENU_IVORY={2,2,2,255},UI_RED={3,3,3,255};
static struct {float size;} fonts[8];
static struct {bool active;} gamepad;
static float mouse_x,mouse_y,canvas_w=1600,canvas_h=900,line=27;
static bool enabled=true,binding_pressed,main_menu,net,turns,realtime,opened=true;
static int panel=2,inv_mode,ui_mode=INTGAME_MODE_INVEN,companions;
static int64_t held,actor=1,owner=1;
static ModernItemAction first;
static int heavy,drop_reason,blocked;
static int64_t acted,given,given_to,dropped,window_;
static int64_t* window=&window_;
static char drawn[8192];
enum {SWORD=50,OTHER=51};
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static float text_line_height(void){return line;}
static SDL_FRect button_text_bounds(int font,const char* text){return (SDL_FRect){0,0,strlen(text)*(font==BUTTON_FONT?fonts[font].size*.5f:line*.4f),line};}
static const char* tr(const char* fr,const char* en){assert(*fr);return en;}
static bool combat_turn_based_is_active(void){return turns;}
static bool combat_realtime_active(void){return realtime;}
static bool tig_net_is_active(void){return net;}
static bool mainmenu_ui_is_active(void){return main_menu;}
static int native_panel(void){return panel;}
static int intgame_mode_get(void){return ui_mode;}
static int64_t inven_ui_drag_item_obj_get(void){return held;}
static bool obj_handle_is_valid(int64_t o){return o>0;}
static bool item_parent(int64_t i,int64_t* o){assert(i);*o=owner;return owner!=0;}
static bool modern_inventory_state(ModernInventory* s){*s=(ModernInventory){inv_mode,actor};return opened;}
static int64_t player_get_local_pc_obj(void){return 1;}
static int modern_followers_get(int64_t* list,int n){assert(n>=companions);for(int i=0;i<companions;i++)list[i]=i+2;return companions;}
static const char* actor_name(int64_t o){static char t[32];snprintf(t,sizeof(t),"Person %d",(int)o);return t;}
static void item_reason_text(int64_t i,int64_t c,int r,bool refusal,char* t,size_t n)
{assert(i && c && r && !refusal);snprintf(t,n,"%s",r==ITEM_GIVE_COMBAT?"Not during combat.":r==ITEM_CANNOT_TOO_HEAVY?"Too heavy.":"Cannot be dropped.");}
static ModernItemAction modern_inventory_item_action(int64_t i){assert(i);return first;}
static int modern_inventory_give_blocked(int64_t i){assert(i);return turns||realtime?ITEM_GIVE_COMBAT:blocked;}
static int modern_inventory_give_reason(int64_t i,int64_t to,int n){assert(i && n==1);return to==heavy?ITEM_CANNOT_TOO_HEAVY:0;}
static int modern_inventory_drop_reason(int64_t i){assert(i);return drop_reason;}
static void modern_inventory_item_act(int64_t i){acted=i;}
static void modern_inventory_give(int64_t i,int64_t to){given=i;given_to=to;}
static void modern_inventory_drop(int64_t i){dropped=i;}
static void SDL_GetWindowSize(int64_t* w,int* x,int* y){assert(w);*x=canvas_w/2;*y=canvas_h/2;}
static void fill(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void outline(SDL_FRect r,SDL_Color c){(void)r;(void)c;}
static void* slip_sheet;
static void hud_slip(SDL_FRect r){assert(r.x>=0 && r.y>=0 && r.x+r.w<=canvas_w && r.y+r.h<=canvas_h);}
static SDL_FRect face;
static void tactical_portrait(int64_t o,SDL_FRect r){face=r;assert(o && r.w>0);}
static void draw_item_mark(int m,float x,float y,float s){assert(m==FIT_UNUSABLE && x && y && s);strcat(drawn,"!");}
static bool control_symbol(SDL_FRect r,const char* s,bool a,bool h){(void)r;(void)a;(void)h;strcat(drawn,s);return true;}
static bool button_label(int font,const char* t,SDL_FRect r,bool c,SDL_Color k){(void)font;(void)c;(void)k;assert(r.w>0);strcat(drawn,t);strcat(drawn,"|");return false;}
/* The look of the painted inventory: the same rows, on a slip of wood. */
enum {PIECE_SMALL_FACE=1};
static const SDL_Color GAME_CHOSEN={4,4,4,255};
static bool drawing_game_window;
static float face_mark_side(float face){assert(face>0);return face*.42f;}
static int lit;
static void hud_slip_line(float x,float y,float w){assert(slip_sheet && x>0 && y>0 && w>0);}
static void game_row_light(SDL_FRect r){assert(slip_sheet && r.w>0 && r.h>0);lit++;}
static void game_piece(int piece,SDL_FRect r){assert(piece==PIECE_SMALL_FACE && r.w>0 && r.h>0);}
''' + menu + r'''
static void clear(void)
{
    item_menu_close();item_menu_swallow=0;acted=given=given_to=dropped=held=0;turns=realtime=net=main_menu=binding_pressed=false;gamepad.active=false;
    panel=2;inv_mode=0;ui_mode=INTGAME_MODE_INVEN;actor=owner=1;companions=3;first=ITEM_ACTION_EQUIP;heavy=drop_reason=blocked=0;
    canvas_w=1600;canvas_h=900;line=27;fonts[BUTTON_FONT].size=20;opened=enabled=true;
}
static bool open_at(float x,float y){mouse_x=x;mouse_y=y;return item_menu_open(SWORD);}
static bool press(int type,float x,float y,int button){SDL_Event e={.type=type,.button={x/2,y/2,button}};return item_menu_event(&e);}
static void click(float x,float y,int button){press(SDL_EVENT_MOUSE_BUTTON_DOWN,x,y,button);press(SDL_EVENT_MOUSE_BUTTON_UP,x,y,button);item_menu_tick();}
static bool key(int type,int code){SDL_Event e={.type=type,.key={code}};return item_menu_event(&e);}
static SDL_FRect row(int choice)
{
    ItemMenuLayout m=item_menu_layout();
    for(int i=0;i<m.row_count;i++)if(m.rows[i].choice==choice)return m.rows[i].rect;
    return (SDL_FRect){0};
}
static void click_row(int choice,int button){SDL_FRect r=row(choice);assert(r.w>0);click(r.x+r.w/2,r.y+r.h/2,button);}
static const char* draw(void){drawn[0]=0;draw_item_menu();return drawn;}

int main(void)
{
    /* The second click, of either button, runs the first option. */
    for(int button=SDL_BUTTON_LEFT;button<=SDL_BUTTON_RIGHT;button+=2) {
        clear();assert(open_at(700,300));click(700,300,button);assert(acted==SWORD && !given && !dropped && !item_menu.item);
    }
    clear();open_at(700,300);assert(!strcmp(draw(),"Send to|Person 2|Person 3|Person 4|Equip|Drop|"));
    first=ITEM_ACTION_TAKE_OFF;assert(strstr(draw(),"Take off|"));first=ITEM_ACTION_READ;assert(strstr(draw(),"Read|"));
    first=ITEM_ACTION_USE;assert(strstr(draw(),"Use|"));

    /* Without a first option a second click does nothing, wherever the menu opens. */
    for(int party=0;party<=12;party+=4)for(float y=20;y<900;y+=40) {
        clear();first=ITEM_ACTION_NONE;companions=party;open_at(600,y);assert(!row(ITEM_MENU_USE).w);
        click(600,y,SDL_BUTTON_RIGHT);assert(!acted && !given && !dropped && item_menu.item);
    }

    /* Sending and dropping. The person is remembered even if the list changes. */
    clear();open_at(700,300);click_row(1,SDL_BUTTON_LEFT);assert(given==SWORD && given_to==3);
    clear();open_at(700,300);click_row(ITEM_MENU_DROP,SDL_BUTTON_LEFT);assert(dropped==SWORD);
    clear();actor=owner=3;open_at(700,300);assert(!strcmp(draw(),"Send to|Person 1|Person 2|Person 4|Equip|Drop|"));
    click_row(0,SDL_BUTTON_RIGHT);assert(given_to==1);

    /* Greyed names, with the reason beside them, cannot be chosen. */
    clear();heavy=3;drop_reason=ITEM_CANNOT_NOT_DROPPABLE;open_at(700,300);
    assert(!strcmp(draw(),"Send to|Person 2|!Too heavy.|Person 3|Person 4|Equip|Cannot be dropped.|Drop|"));
    click_row(1,SDL_BUTTON_LEFT);click_row(ITEM_MENU_DROP,SDL_BUTTON_LEFT);assert(!given && !dropped && item_menu.item);
    clear();turns=true;open_at(700,300);assert(!strcmp(draw(),"Send to|Not during combat.|!Person 2|!Person 3|!Person 4|Equip|Drop|"));
    click_row(0,SDL_BUTTON_LEFT);assert(!given);

    /* It stays on screen with the first option under the pointer, whatever the size and party. */
    for(int size=0;size<3;size++)for(int party=0;party<=40;party+=5)for(float x=5;x<1200;x+=85)for(float y=5;y<900;y+=35) {
        clear();canvas_w=size?1200:1600;if(size==2){line=40.5f;fonts[BUTTON_FONT].size=30;}
        companions=party;open_at(x,y);
        ItemMenuLayout m=item_menu_layout();
        assert(m.box.x>=8 && m.box.y>=8 && m.box.x+m.box.w<=canvas_w-8 && m.box.y+m.box.h<=canvas_h-8);
        for(int i=0;i<m.row_count;i++) {
            SDL_FRect r=m.rows[i].rect;
            assert(r.x>=m.box.x && r.y>=m.box.y && r.x+r.w<=m.box.x+m.box.w && r.y+r.h<=m.box.y+m.box.h);
        }
        if(x>30 && x<1160 && y>35 && y<865)assert(inside(row(ITEM_MENU_USE),x,y));
        /* Every companion can be reached. */
        int seen=0;
        for(item_menu.page=0;item_menu.page<m.pages;item_menu.page++)for(int i=0;i<party;i++)if(row(i).w)seen++;
        assert(seen==party);
    }
    clear();companions=12;open_at(700,100);assert(row(0).w && !row(11).w);
    click_row(ITEM_MENU_NEXT,SDL_BUTTON_LEFT);assert(!row(0).w && row(11).w && item_menu.item);
    click_row(ITEM_MENU_NEXT,SDL_BUTTON_LEFT);assert(item_menu.page==1);
    SDL_Event wheel={.type=SDL_EVENT_MOUSE_WHEEL,.wheel={1,0}};assert(item_menu_event(&wheel) && item_menu.page==0);
    click_row(ITEM_MENU_NEXT,SDL_BUTTON_LEFT);click_row(11,SDL_BUTTON_LEFT);assert(given_to==13);

    /* Escape is used up, other keys keep their meaning. */
    clear();open_at(700,300);assert(key(SDL_EVENT_KEY_DOWN,SDL_SCANCODE_ESCAPE) && !item_menu.item);
    clear();open_at(700,300);assert(!key(SDL_EVENT_KEY_DOWN,SDL_SCANCODE_I) && !item_menu.item);
    /* A click outside closes it and does not reach what lies below, release included. */
    for(int button=SDL_BUTTON_LEFT;button<=SDL_BUTTON_RIGHT;button++) {
        clear();open_at(700,300);assert(press(SDL_EVENT_MOUSE_BUTTON_DOWN,100,800,button) && !item_menu.item);
        assert(press(SDL_EVENT_MOUSE_BUTTON_UP,100,800,button) && !press(SDL_EVENT_MOUSE_BUTTON_UP,100,800,button));
        assert(!acted && !given && !dropped);
    }
    /* Pressing one option and releasing over another does nothing. */
    clear();open_at(700,300);press(SDL_EVENT_MOUSE_BUTTON_DOWN,700,300,1);SDL_FRect r=row(ITEM_MENU_DROP);
    press(SDL_EVENT_MOUSE_BUTTON_UP,r.x+9,r.y+9,1);item_menu_tick();assert(!acted && !dropped && item_menu.item);

    /* Anything it depends on closes it, even with a choice waiting. */
#define CLOSES(change) do{clear();open_at(700,300);assert(item_menu_valid());item_menu.choice=ITEM_MENU_DROP;change;\
    item_menu_tick();assert(!item_menu.item && !dropped);}while(0)
    CLOSES(panel=0);CLOSES(opened=false);CLOSES(turns=true);CLOSES(realtime=true);CLOSES(owner=4);CLOSES(owner=0);
    CLOSES(actor=2);CLOSES(inv_mode=INVEN_UI_MODE_LOOT);CLOSES(held=OTHER);CLOSES(gamepad.active=true);
    CLOSES(ui_mode=INTGAME_MODE_QUANTITY);CLOSES(canvas_w=1200);CLOSES(main_menu=true);CLOSES(enabled=false);
    clear();open_at(700,300);SDL_Event lost={.type=SDL_EVENT_WINDOW_FOCUS_LOST};assert(!item_menu_event(&lost) && !item_menu.item);

    /* These keep the click they always had. */
    clear();assert(!item_menu_open(0));
    for(int mode=INVEN_UI_MODE_BARTER;mode<=INVEN_UI_MODE_STEAL;mode++){clear();inv_mode=mode;assert(!open_at(700,300));}
    clear();gamepad.active=true;assert(!open_at(700,300));
    clear();ui_mode=INTGAME_MODE_SPELL;assert(!open_at(700,300));
    clear();held=OTHER;assert(!open_at(700,300));
    clear();net=true;assert(!open_at(700,300));
    /* The panel below keeps the item lit, not what is under the moving pointer. */
    clear();mouse_x=5;item_menu_hold_pointer();assert(mouse_x==5);
    open_at(700,300);mouse_x=5;item_menu_hold_pointer();assert(mouse_x==700 && mouse_y==300);
    /* The controller: its own highlight, one fixed order, and quick slots. */
    clear();gamepad.active=true;mouse_x=700;mouse_y=300;
    assert(!item_menu_open(SWORD) && item_menu_open_pad(SWORD,true) && item_menu_valid());
    assert(!strcmp(draw(),"Send to|Assign quick slot|Person 2|Person 3|Person 4|Equip|Drop|") || strstr(draw(),"Assign quick slot|"));
    assert(item_menu.focus==ITEM_MENU_USE);
    assert(row(ITEM_MENU_USE).y<row(ITEM_MENU_ASSIGN).y && row(ITEM_MENU_ASSIGN).y<row(0).y && row(2).y<row(ITEM_MENU_DROP).y);
    item_menu_step(-1);assert(item_menu.focus==ITEM_MENU_USE);
    const int order[]={ITEM_MENU_ASSIGN,0,1,2,ITEM_MENU_DROP,ITEM_MENU_DROP};
    for(int i=0;i<6;i++){item_menu_step(1);assert(item_menu.focus==order[i]);}
    item_menu_step(-1);assert(item_menu.focus==2 && item_menu_confirm());item_menu_tick();assert(given==SWORD && given_to==4 && !acted && !dropped);
    clear();gamepad.active=true;item_menu_open_pad(SWORD,false);assert(!row(ITEM_MENU_ASSIGN).w);item_menu_confirm();item_menu_tick();assert(acted==SWORD);
    clear();gamepad.active=true;item_menu_open_pad(SWORD,true);item_menu_step(1);assert(item_menu_confirm() && item_menu.choice==ITEM_MENU_ASSIGN);
    /* Greyed options can be read, not chosen. */
    clear();gamepad.active=true;heavy=2;item_menu_open_pad(SWORD,true);item_menu_step(1);item_menu_step(1);
    assert(item_menu.focus==0 && strstr(draw(),"Too heavy.") && !item_menu_confirm());item_menu_tick();assert(!given && item_menu.item);
    clear();gamepad.active=true;turns=true;item_menu_open_pad(SWORD,true);item_menu_step(1);item_menu_step(1);assert(item_menu.focus==0 && !item_menu_confirm());
    clear();gamepad.active=true;first=ITEM_ACTION_NONE;item_menu_open_pad(SWORD,true);assert(item_menu.focus==ITEM_MENU_ASSIGN);
    item_menu_open_pad(SWORD,false);assert(item_menu.focus==0);companions=0;item_menu_open_pad(SWORD,false);assert(item_menu.focus==ITEM_MENU_DROP);
    /* Everyone in a big party can be reached, anywhere on small screens. */
    for(int people=1;people<=128;people=people*3+1)for(int small=0;small<2;small++)for(int place=0;place<3;place++) {
        clear();gamepad.active=true;companions=people;if(small){canvas_w=1200;canvas_h=720;}
        mouse_x=place*canvas_w/2;mouse_y=place*canvas_h/2;assert(item_menu_open_pad(SWORD,true));
        int seen=0;
        for(int i=0;i<people+2;i++) {
            SDL_FRect at=row(item_menu.focus);assert(at.w>0 && at.y>=0 && at.y+at.h<=canvas_h);draw();
            if(item_menu.focus>=0)seen++;
            item_menu_step(1);
        }
        assert(seen==people && item_menu.focus==ITEM_MENU_DROP);
        ItemMenuLayout m=item_menu_layout();item_menu_turn(-99);assert(item_menu.focus==(m.pages>1?0:ITEM_MENU_DROP));
        for(int i=1;i<m.pages;i++){item_menu_turn(1);assert(item_menu.focus==i*m.per_page && row(item_menu.focus).w>0);}
    }
    /* Changing to the mouse closes it; neither input opens the other's menu. */
    clear();gamepad.active=true;item_menu_open_pad(SWORD,true);SDL_Event moved={.type=SDL_EVENT_MOUSE_MOTION};assert(!item_menu_event(&moved));
    gamepad.active=false;assert(!item_menu_valid());item_menu_tick();assert(!item_menu.item && !item_menu_open_pad(SWORD,true));
    clear();gamepad.active=true;inv_mode=INVEN_UI_MODE_LOOT;assert(!item_menu_open_pad(SWORD,true));clear();gamepad.active=true;held=1;assert(!item_menu_open_pad(SWORD,true));
    clear();gamepad.active=true;assert(!item_menu_open_pad(0,true));owner=9;assert(!item_menu_open_pad(SWORD,true));
    /* On the slip it has the same words and rows, and one lit row. */
    clear();heavy=3;open_at(700,300);char plain[sizeof(drawn)];snprintf(plain,sizeof(plain),"%s",draw());
    ItemMenuLayout before=item_menu_layout();
    face=(SDL_FRect){0};drawing_game_window=true;slip_sheet=&slip_sheet;lit=0;assert(!strcmp(draw(),plain) && lit==1);
    assert(face.w==29 && face.h==29);
    ItemMenuLayout after=item_menu_layout();assert(!memcmp(&before.box,&after.box,sizeof(before.box)) && before.row_count==after.row_count);
    drawing_game_window=false;slip_sheet=NULL;
    puts("PASS: item menu contents, first option, place on screen, pages, clicks, closing, controller and unchanged right clicks");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-item-menu-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    str(path / "test.c"), "-o", str(path / "test"), "-lm"], check=True)
    subprocess.run([str(path / "test")], check=True)
