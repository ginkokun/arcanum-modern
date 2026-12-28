"""Replay uneven running poses and check follow-camera timing without game data."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
code = r'''
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t Uint64;
static unsigned logs;
static void modern_diagnostic_log_append(const char* path,const char* previous,const char* line)
{
    assert(!strcmp(path,"ArcanumModern/follow-camera.log"));
    assert(!strcmp(previous,"ArcanumModern/follow-camera.previous.log"));
    assert(strstr(line,"moving_frames=60 poses=20 held_frames=1 limited=1"));
    assert(strstr(line,"max_frame_ms=16.67 max_step_px=6"));
    logs++;
}
#include "modern_follow_camera.inc"

static void stride(int hz,int period_ms,bool diagonal,bool walking)
{
    /* Ground displacement varies with the foot touching the ground.
     * Sample the animation clock on render frames, including late poses. */
    const int run[]={30,20,12,10,14,28,20,12,12,12};
    const int walk[]={10,10,8,6,6};
    CameraMotion motion={0};
    int raw=0,pose=0,prev=0;
    double x,y,previous=0;
    int peak=0,held=0;
    for (int i=0;i<3*hz;i++) {
        int ms=i*1000/hz;
        if (ms>=200+pose*period_ms) {
            raw+=walking ? walk[pose%5] : run[pose%10];
            pose++;
        }
        follow_camera_target(&motion,1000000000ULL+i*1000000000ULL/hz,
            -raw,diagonal ? raw/2 : 0,&x,&y);
        assert(-x>=previous && -x<=raw && raw+x<=80);
        assert(fabs(y+(diagonal ? x/2 : 0))<0.001);
        int step=(int)llround(-x)-prev;
        if (ms>=650) {
            if (step==0) held++;
            if (step>peak) peak=step;
            if (hz==60 && period_ms==53) assert(step>=4 && step<=7);
        }
        prev=(int)llround(-x);
        previous=-x;
    }
    assert(!held && peak<=ceil((walking?8.0:17.0)*1000/period_ms/hz*1.6));
    for (int i=0;i<12;i++)
        follow_camera_target(&motion,4000000000ULL+i*16000000ULL,-raw,diagonal ? raw/2 : 0,&x,&y);
    assert(x==-raw && y==(diagonal ? raw/2 : 0));
}

int main(void)
{
    stride(60,53,false,false);
    stride(60,53,true,false);
    stride(120,53,true,false);
    stride(60,32,false,false);
    stride(60,80,true,true);
    CameraMotion m={0};
    double x,y;
    follow_camera_target(&m,1000000000,0,0,&x,&y);
    follow_camera_target(&m,1050000000,24,0,&x,&y);
    follow_camera_target(&m,1100000000,0,10,&x,&y);
    assert(x>0 && x<24 && y==0);
    double turn=x;
    follow_camera_target(&m,1120000000,0,10,&x,&y);
    assert(x<turn && x>=0 && y>0 && y<=10);
    follow_camera_target(&m,1130000000,200,40,&x,&y);
    assert(x==200 && y==40);
    follow_camera_target(&m,1150000000,210,40,&x,&y);
    follow_camera_target(&m,1600000000,215,42,&x,&y);
    assert(x==215 && y==42);
    for (Uint64 i=1;i<=120;i++)
        follow_camera_log(1000000000+i*1000000000/60,1000000000+(i-1)*1000000000/60,
            i%3==0,i%60==0 ? 0 : -6,0,8,0,i%60==0);
    assert(logs==2);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "follow-camera"
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra",
                    "-Werror", "-I", str(root / "source/src/ui"), "-x", "c", "-", "-lm",
                    "-o", str(exe)], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print("PASS: follow-camera stride pacing, turns, stops, jumps and bounded diagnostics")
