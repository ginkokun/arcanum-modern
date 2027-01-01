"""A newly occupied step cannot spend AP or leave two living actors on a tile."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "source/src/game/anim.c").read_text()
start = source.index("static bool anim_combat_step_occupied(")
guard = source[start:source.index("\n}", start) + 2]
start = source.index("    if (instant) {", source.index("bool instant = sub_4B8040"))
fast = source[start:source.index("\n    }", start) + 6]
start = source.index("            if (new_loc != loc && anim_combat_step_occupied")
animated = source[start:source.index("            run_info->path.flags |= 0x02;", start)]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum { OBJ_HANDLE_NULL, OBJ_TM_CRITTER, OBJ_F_LOCATION, OBJ_F_CURRENT_AID, AGDATA_TARGET_TILE=0 };
typedef struct ObjectNode {int64_t obj; struct ObjectNode* next;} ObjectNode;
typedef struct {ObjectNode* head;} ObjectList;
typedef struct {struct {int64_t loc;} params[1];} Goal;
typedef struct {
    struct {int curr, max, flags; int rotations[3];} path;
    int id;
    Goal goals[1], *cur_stack_data;
} AnimRunInfo;
static bool turn_based = true;
enum { PRIORITY_HIGHEST = 7 };
static int interrupts;
static bool anim_interrupt(int* id,int priority) {
    assert(*id==42 && priority==PRIORITY_HIGHEST);
    interrupts++;
    return true;
}
static int ap, locks, reports, resets, dword_5DE6E4;
static int64_t position, occupied;
static ObjectNode blocker = {2, NULL}, corpse = {3, NULL}, self = {1, &corpse};
static bool combat_turn_based_is_active(void) {return turn_based;}
static void object_list_location(int64_t loc, int mask, ObjectList* list) {
    assert(mask == OBJ_TM_CRITTER && !locks++);
    corpse.next = loc == occupied ? &blocker : NULL;
    list->head = &self;
}
static void object_list_destroy(ObjectList* list) {assert(list->head && --locks == 0);}
static bool critter_is_dead(int64_t obj) {return obj == 3;}
static void combat_log_engagement(int64_t obj, int64_t target, const char* reason) {
    assert(!locks && obj == 1 && target == 2 && !strcmp(reason, "step_occupied"));
    reports++;
}
static int combat_action_points_get(void) {return ap;}
static int obj_field_int64_get(int obj,int field) {assert(obj==1 && field==OBJ_F_LOCATION);return position;}
static int obj_field_int32_get(int obj,int field) {assert(obj==1 && field==OBJ_F_CURRENT_AID);return 1;}
static bool location_in_dir(int loc,int rot,int64_t* next) {*next=loc+rot;return true;}
static bool sub_427110(AnimRunInfo* run,int obj,int loc) {(void)run;(void)obj;(void)loc;return false;}
static bool sub_430FC0(AnimRunInfo* run) {(void)run;ap--;return true;}
static void sub_43E770(int obj,int loc,int x,int y) {assert(obj==1 && !x && !y);position=loc;}
static void sub_430490(int obj,int x,int y) {assert(obj==1 && !x && !y);resets++;}
static int tig_art_id_rotation_set(int aid,int rot) {assert(aid==1 && rot==1);return 1;}
static void object_set_current_aid(int obj,int aid) {assert(obj==1 && aid==1);}
''' + guard + r'''
static bool advance(AnimRunInfo* run_info, bool instant) {
    int obj=1,rot,art_id,offset_x=0,offset_y=0;
    int64_t loc=position,next_loc,new_loc=loc+1;
''' + fast + animated + r'''
    return true;
}
int main(void) {
    AnimRunInfo run={.id=42,.path={.max=3,.rotations={1,1,1}}};
    run.cur_stack_data=run.goals;
    position=10;occupied=11;ap=3;
    assert(!advance(&run,true) && position==10 && ap==3 && !run.path.curr && reports==1);
    assert(interrupts==1);
    occupied=13;
    assert(!advance(&run,true) && position==12 && ap==1 && run.path.curr==2 && reports==2);
    assert(interrupts==1); /* Valid fast prefix has already set the goal to our position. */
    assert(run.goals[0].params[0].loc==12);
    assert(!advance(&run,false) && position==12 && resets==1 && reports==3 && run.path.flags==1);
    assert(interrupts==2 && ap==1);
    occupied=14;
    assert(advance(&run,false) && position==13 && reports==3);
    turn_based=false;
    assert(advance(&run,false) && position==14 && reports==3 && !locks);
    assert(interrupts==2);
    puts("PASS: blocked first and later steps, AP, animated and fast movement, bodies and real time");
}
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    (path / "test.c").write_text(code)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "test.c", "-o", "test"], cwd=path, check=True)
    subprocess.run([path / "test"], check=True)
