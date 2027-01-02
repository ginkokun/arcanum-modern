#!/usr/bin/env python3
"""Check both equipment racks against the original slot art and actor totals."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ui = Path(__file__).resolve().parents[1] / "source/src/ui"
inventory = (ui / "inven_ui.c").read_text(encoding="utf-8")
panels = (ui / "modern_panels.inc").read_text(encoding="utf-8")
table = inventory.index("static int item_ui_item_silhouette_nums[]")
lookup = inventory.index("int modern_inventory_silhouette(int slot)\n{")
rack = panels.index("enum { INVENTORY_PC_ATTACK")

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x,y,w,h; } SDL_FRect;
typedef struct { SDL_FRect rect; int action; bool enabled; } Button;
typedef int tig_art_id_t;
enum { TIG_OK, ART_DRAW_SUBMITTED, MAX_BUTTONS=10, OBJ_F_TYPE, OBJ_TYPE_WEAPON,
       OBJ_TYPE_ARMOR, OBJ_F_ITEM_INV_AID, OBJ_F_WEAPON_PAPER_DOLL_AID,
       OBJ_F_ARMOR_PAPER_DOLL_AID, INVEN_UI_MODE_INVENTORY, INVEN_UI_MODE_NPC_IDENTIFY };
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_GetTicks() 1
#define SDL_RenderTexture(...) ((void)0)
#define fill(...) ((void)0)
#define outline(...) ((void)0)
#define draw_item_fit(...) ((void)0)
#define hud_control_hint(...) ((void)0)
#define obj_type_is_critter(o) ((o)==1 || (o)==2)
#define obj_field_int32_get(o,f) ((f)==OBJ_F_TYPE?(o):800)
#define item_total_attack(o) (10*(int)(o)+1)
#define item_total_defence(o) (10*(int)(o)+2)
#define inven_ui_drag_item_obj_get() dragged
#define inside(rect,...) ((rect).x==hover_x)
#define panel_region(rect,x,y,...) assert((x)>0 && (y)>0)
#define modern_inventory_at(x,y) (slots[next++])
#define button(rect,id,...) (buttons[button_count++]=(Button){rect,id,true})
#define button_label(font,value,...) (values[labels++]=atoi(value))
#define inventory_item(art,rect) draw_art_id(art,rect,true)
#define inventory_item_light(...) ((void)0)
#define item_aura(...) (assert(!draws),lights++)
#define game_doll(...) (dolls++)
#define game_casting(slot,...) (castings|=1<<(slot))
#define game_total(bounds,stat,on_rack,row,value,action) do { game_rects[row]=(stat); game_values[row]=atoi(value); \
    assert((action)==(actor_seen==2?2410:738)+(row)); } while(0)
#define inventory_detail_update(pc,obj,k) do { assert((pc)==(obj)); actor_seen=(obj); kind=(k); } while(0)

static Button buttons[MAX_BUTTONS];
static int slots[9], next, dragged, inventory_hover, button_count, values[2], labels;
static int inventory_rack=1, ids[11], draws, failed, logs, actor_seen, kind;
static float hover_x=-1,stat_size;
static bool drawing_game_window;
static int dolls, castings, lights, game_values[2];
static SDL_FRect game_rects[2];

static int tig_art_interface_id_create(int n,int a,int b,int c,int *id){
    assert(!a && !b && !c); *id=n; return TIG_OK;
}
static int draw_art_id(int id,SDL_FRect r,bool fit){
    assert(fit && r.w>0 && r.h>0 && draws<11);
    if(id==676 || id==677)stat_size=r.w;
    ids[draws++]=id; return failed?0:ART_DRAW_SUBMITTED;
}
static void modern_diagnostic_log_append(const char *file,const char *backup,const char *line){
    assert(strstr(file,"inventory-icons.log") && strstr(backup,"previous.log"));
    assert(strstr(line,"event=equipment_art_missing interface=")); logs++;
}
""" + inventory[table:inventory.index("\n};", table)+3] + "\n" + inventory[
    lookup:inventory.index("\n}", lookup)+2
] + "\n" + panels[rack:panels.index("static void inventory_plate(",rack)] + r"""
int main(void){
    const int native[]={241,246,247,245,249,248,244,243,242,676,677};
    assert(modern_inventory_silhouette(-1)==-1 && modern_inventory_silhouette(9)==-1);
    SDL_FRect r={10,20,400,480};
    equipment_slots(r,0,INVEN_UI_MODE_INVENTORY,1);
    assert(draws==11 && !memcmp(ids,native,sizeof(native)));
    assert(button_count==2 && buttons[0].action==738 && buttons[1].action==739);
    assert(values[0]==11 && values[1]==12 && !logs);
    assert(buttons[0].rect.y>360 && buttons[0].rect.y+buttons[0].rect.h<r.y+r.h);

    assert(stat_size>=r.w*.14f);
    hover_x=buttons[1].rect.x;
    next=draws=button_count=labels=0;
    slots[4]=OBJ_TYPE_WEAPON;
    slots[6]=dragged=OBJ_TYPE_ARMOR;
    equipment_slots(r,1,1,2);
    assert(draws==11 && ids[4]==800 && ids[6]==244);
    assert(lights==1); /* before all pictures, and none for what is being dragged */
    assert(button_count==2 && buttons[0].action==2410 && buttons[1].action==2411);
    assert(values[0]==21 && values[1]==22 && actor_seen==2 && kind==2);

    draws=button_count=labels=0;
    inventory_totals(r,3,true,true);
    assert(!draws && !button_count);
    inventory_totals((SDL_FRect){0,0,98,36},1,false,false);
    assert(button_count==2 && buttons[1].rect.y==37 && values[0]==11 && values[1]==12);

    /* On the walnut case an empty place shows its casting, and the totals keep their figures. */
    drawing_game_window=true;hover_x=-1;actor_seen=0;
    next=draws=button_count=labels=0;
    equipment_slots(r,0,INVEN_UI_MODE_INVENTORY,1);
    assert(dolls==1 && castings==(0x1ff&~(1<<4)) && draws==1 && ids[0]==800);
    assert(game_values[0]==11 && game_values[1]==12 && !button_count);
    assert(game_rects[0].x>=r.x && game_rects[0].x+game_rects[0].w<game_rects[1].x && game_rects[1].x+game_rects[1].w<=r.x+r.w);
    inventory_totals((SDL_FRect){0,0,98,46},1,false,false);
    assert(!game_rects[0].y && game_rects[1].y==46);
    drawing_game_window=false;

    failed=1;
    for(int i=0;i<3;i++){inventory_stat_icon(241,r);inventory_stat_icon(676,r);}
    assert(logs==2);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "equipment"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall",
                    "-Wextra", "-Werror", "-x", "c", "-", "-lm", "-o", str(exe)],
                   input=code, text=True, check=True)
    subprocess.run([str(exe)], check=True)
