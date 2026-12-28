"""Full companion inventory must address all 120 cells through classic barter."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / 'source/src/ui'
source = (ui / 'inven_ui.c').read_text()
start = source.index('static bool modern_companion_pack(')
helpers = source[start:source.index('bool modern_inventory_state(', start)]
start = source.index('int64_t modern_inventory_at(')
dispatch = source[start:source.index('/* The classic right click', start)]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
enum { OBJ_HANDLE_NULL, INVEN_UI_PANEL_PAPERDOLL, SCROLLBAR_CURRENT_VALUE,
       GRAVITY_CENTER_HORIZONTAL, GRAVITY_CENTER_VERTICAL, TIG_MESSAGE_MOUSE_MOVE, TIG_MESSAGE_MOUSE };
static bool dword_6810FC=true,inven_ui_created=true;
static int qword_6813A8=2,qword_682C78=2,dword_681510=5,dword_681508,inven_ui_target_panel;
static int inven_ui_target_inventory_scrollbar,clicked;
typedef struct {int x,y,w,h;} TigRect;
typedef struct {int type;struct {struct {int x,y,event;} mouse;} data;} TigMessage;
static void hrp_apply(TigRect* r,int flags){(void)r;(void)flags;}
static bool modern_stock_slot(int slot){return !dword_6810FC && slot==35;}
static int64_t inven_ui_slot_item(int owner,int slot){assert(owner==2);return slot+1;}
static int64_t sub_575FA0(int x,int y,void* p){(void)x;(void)y;(void)p;return -1;}
static void scrollbar_ui_control_set(int id,int key,int value)
{(void)id;(void)key;assert(value>=0 && value<=5);}
static void inven_ui_message_filter(TigMessage* msg){
    int row=(msg->data.mouse.y-209)/32,col=(msg->data.mouse.x-8)/32;
    assert(row>=0 && row<7 && col>=0 && col<10);
    clicked=10*(dword_681508+row)+col;
}
static void inven_ui_message_filter_handle_mouse_idle(int x,int y){(void)x;(void)y;}
''' + helpers + dispatch + r'''
int main(void){
    for(int i=0;i<120;i++){
        int slot=(i%2)?119-i/2:i/2;
        int x=8+slot%10*32,y=209+slot/10*32;
        assert(modern_inventory_at(x,y)==slot+1 && modern_inventory_at(x+31,y+31)==slot+1);
        modern_inventory_mouse(x,y,TIG_MESSAGE_MOUSE_MOVE);
        assert(clicked==slot);
        modern_inventory_mouse(x+31,y+31,1);
        assert(clicked==slot);
    }
    assert(modern_inventory_at(328,209)==-1 && modern_inventory_at(8,593)==-1);
    inven_ui_target_panel=INVEN_UI_PANEL_PAPERDOLL;
    assert(modern_inventory_at(8,209)==-1);
    inven_ui_target_panel=0;qword_6813A8=3;
    assert(modern_inventory_at(8,209)==-1);
    qword_6813A8=2;dword_6810FC=false;
    assert(modern_inventory_at(8,209)==-1);
    modern_inventory_mouse(35,-1,1);assert(clicked==35);
    puts("PASS: all companion bag cells, equipment and merchant dispatch");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'grid.c'
    path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')), '-std=c17', '-Wall', '-Werror',
                    str(path), '-o', 'grid'], cwd=tmp, check=True)
    subprocess.run(['./grid'], cwd=tmp, check=True)
