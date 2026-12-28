"""Closing the shop repeatedly must not move its restock deadline."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / 'source/src/game/item.c').read_text()
start = source.index('static void item_restock_log(')
end = source.index('// 0x4641A0', start)
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define OBJ_HANDLE_NULL 0
#define TIMEEVENT_TYPE_NPC_RESPAWN 1
#define OBJ_F_CONTAINER_INVENTORY_NUM 2
#define OBJ_F_TYPE 3
#define OBJ_TYPE_CONTAINER 4
typedef struct { int type; struct {int64_t object_value;} params[1]; } TimeEvent;
typedef int DateTime;
static TimeEvent pending[4];
static int64_t qword_5E8818;
static int draws,scheduled,stock;
static char log_line[256];
static bool sub_464150(TimeEvent*);
static int item_inventory_source(int64_t obj){return (int)obj;}
static int obj_field_int32_get(int64_t obj,int field){
    assert(obj);return field==OBJ_F_TYPE?OBJ_TYPE_CONTAINER:stock;
}
static void sub_463C60(int64_t obj){assert(obj==1);stock=20;}
static int random_between(int min,int max){assert(min==43200000 && max==86400000);draws++;return min;}
static bool tig_net_is_active(void){return false;}
static void sub_45A950(DateTime* dt,int delay){*dt=delay;}
static int SDL_GetTicks(void){return 123;}
static void modern_diagnostic_log_append(const char* file,const char* previous,const char* line){
    assert(strstr(file,"merchant") && strstr(previous,".previous."));
    snprintf(log_line,sizeof(log_line),"%s",line);
}
static bool timeevent_any(int type,bool (*matches)(TimeEvent*)){
    for(int i=0;i<4;i++)if(pending[i].type==type && matches(&pending[i]))return true;
    return false;
}
static bool timeevent_add_delay(TimeEvent* event, DateTime* delay){
    assert(*delay==43200000);
    scheduled++;
    if(event->params[0].object_value==3)return false;
    pending[event->params[0].object_value]=*event;
    return true;
}
''' + source[start:end] + r'''
int main(void){
    sub_4640C0(0);assert(!scheduled && !draws);
    sub_4640C0(1);assert(scheduled==1 && draws==1);
    assert(strstr(log_line,"ticks_ms=123") && strstr(log_line,"source=1") && strstr(log_line,"delay_ms=43200000"));
    sub_4640C0(2);assert(scheduled==2 && draws==2);
    for(int i=0;i<20;i++)sub_4640C0(1);
    assert(scheduled==2 && draws==2 && strstr(log_line,"pending"));
    TimeEvent due=pending[1];pending[1].type=0;
    assert(npc_respawn_timevent_process(&due) && stock==20);
    assert(strstr(log_line,"before=0 after=20"));
    sub_4640C0(1);assert(scheduled==3);
    sub_4640C0(3);assert(strstr(log_line,"failed"));
    puts("PASS: independent restock deadlines, repeat visits, rescheduling and diagnostics");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'restock.c'
    path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Werror',
                    str(path), '-o', 'restock'], cwd=tmp, check=True)
    subprocess.run(['./restock'], cwd=tmp, check=True)
