"""Quest loops must see the same scenery at every camera origin and zoom."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

game = Path(__file__).resolve().parents[1] / "source/src/game"
script = (game / "script.c").read_text()
header = (game / "script.h").read_text()
location = (game / "location.c").read_text()
loc_header = (game / "location.h").read_text()


def function(source, signature):
    start = source.index("\n" + signature) + 1
    return source[start:source.index("\n}", start) + 2] + "\n"


code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define VIEW_TYPE_ISOMETRIC 0
enum { OBJ_F_LOCATION, OBJ_TM_PC=1, OBJ_TM_NPC=2, OBJ_TM_SCENERY=4,
       OBJ_TM_CONTAINER=8, OBJ_TM_PORTAL=16 };
typedef struct { int x,y,width,height; } TigRect;
typedef struct { int64_t x1,y1,x2,y2; } LocRect;
static struct { int type,zoom; } location_view_options;
static int64_t location_origin_x,location_origin_y,location_limit_x=1024,location_limit_y=1024;
static TigRect location_iso_content_rect;
typedef struct Node { int64_t obj; struct Node* next; } ObjectNode;
typedef struct { ObjectNode* head; int num_sectors; } ObjectList;
typedef struct { int64_t triggerer_obj,attachee_obj,extra_obj; } Invocation;
typedef struct { Invocation* invocation; int64_t current_loop_obj,lc_objs[1]; } ScriptState;
static int64_t obj_field_int64_get(int64_t obj,int field){assert(field==OBJ_F_LOCATION);return obj;}
static int64_t player_get_local_pc_obj(void){return 1;}
#define object_list_followers(a,b) abort()
#define object_list_party(a,b) abort()
#define object_list_team(a,b) abort()
#include <stdlib.h>
static unsigned int mask;
static LocRect bounds;
static bool empty;
static int references, destroyed, logged;
static void object_list_destroy(ObjectList* l)
{
    references-=l->num_sectors;
    destroyed++;
}
void gamelib_save_log(const char* event,const char* detail)
{
    assert(!strcmp(event,"script_sector_release") && !strcmp(detail,"empty_vicinity"));
    assert(references==0);
    logged++;
}
static void object_list_rect(LocRect* r,unsigned int flags,ObjectList* l)
{
    static ObjectNode nodes[101];
    mask=flags;
    bounds=*r;
    l->num_sectors=(flags & (OBJ_TM_SCENERY|OBJ_TM_PORTAL)) ? 2 : 0;
    references+=l->num_sectors;
    if(empty){l->head=NULL;return;}
    /* 100 distant props precede the clue in map order on a large viewport. */
    nodes[100]=(ObjectNode){1622,NULL};
    for(int i=0;i<100;i++)nodes[i]=(ObjectNode){i+1,&nodes[i+1]};
    l->head=r->x1<=480 ? nodes : &nodes[100];
}
""" + header[header.index('typedef enum ScriptFocusObject'):header.index('typedef enum ScriptValueType')]
code += loc_header[loc_header.index("#define LOCATION_GET_X"):loc_header.index("static inline int64_t location_get_x")]
code += function(location, "void location_xy(")
code += function(location, "void convert_screen_to_world_coords(")
code += function(location, "bool location_screen_rect_to_loc_rect(")
code += function(script, "static void script_list_vicinity(")
code += function(script, "int script_resolve_focus_obj(")
code += function(script, "void sub_44B8F0(")
code += r"""
int main(void)
{
    Invocation inv={.attachee_obj=LOCATION_MAKE(500, (int64_t)500)};
    ScriptState state={.invocation=&inv};
    ObjectList list={0};
    int64_t objs[100];
    int sizes[][2]={{800,600},{2027,1268},{3340,2089}};
    unsigned int flags[]={3,4,8,16,0x7FE0};
    ScriptFocusObject types[]={SFO_EVERYONE_IN_VICINITY,SFO_EVERY_SCENERY_IN_VICINITY,
        SFO_EVERY_CONTAINER_IN_VICINITY,SFO_EVERY_PORTAL_IN_VICINITY,SFO_EVERY_ITEM_IN_VICINITY};
    for(int i=0;i<3;i++){
        location_iso_content_rect=(TigRect){0,0,sizes[i][0],sizes[i][1]};
        location_origin_x=sizes[i][0]/2+17*i;
        location_origin_y=sizes[i][1]/2-20000-51*i;
        for(int j=0;j<5;j++)for(int any=0;any<2;any++){
            assert(script_resolve_focus_obj(types[j]+any,0,&state,objs,&list)==1);
            assert(mask==flags[j] && objs[0]==1622);
            sub_44B8F0(types[j]+any,&list);
            assert(references==0);
            assert(bounds.x1==487 && bounds.y1==487 && bounds.x2==512 && bounds.y2==512);
        }
    }
    inv.attachee_obj=LOCATION_MAKE(1,(int64_t)1);
    assert(script_resolve_focus_obj(types[1],0,&state,objs,&list)==100);
    assert(!bounds.x1 && !bounds.y1 && bounds.x2==13 && bounds.y2==13);
    sub_44B8F0(types[1],&list);
    assert(references==0 && !logged);
    destroyed=0;
    /* An empty scenery or portal query still owns all scanned sectors. */
    empty=true;
    ScriptFocusObject queries[]={SFO_EVERY_SCENERY_IN_VICINITY, SFO_ANY_SCENERY_IN_VICINITY,
        SFO_EVERY_PORTAL_IN_VICINITY, SFO_ANY_PORTAL_IN_VICINITY};
    for(int i=0;i<100;i++){
        ScriptFocusObject type=queries[i%4];
        assert(!script_resolve_focus_obj(type,0,&state,objs,&list));
        assert(!list.head && references==2);
        sub_44B8F0(type,&list);
        assert(references==0);
    }
    assert(destroyed==100 && logged==1);
    inv.attachee_obj=0;
    assert(!script_resolve_focus_obj(types[1],0,&state,objs,&list) && !list.head);
    sub_44B8F0(types[1],&list);
    assert(destroyed==100 && references==0);
    puts("PASS: script vicinity bounds, loop cap and sector release for empty queries");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "vicinity.c"
    path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Werror",
                    str(path), "-o", "vicinity"], cwd=tmp, check=True)
    subprocess.run(["./vicinity"], cwd=tmp, check=True)
