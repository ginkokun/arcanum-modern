"""Positional SFX pan reaches SDL_mixer through the MSS adapter (MRV-847).

Compiles the real source/first_party/mss_compat/src/mss_compat.c against a
recording SDL3/SDL3_mixer stub and the real gsound_calc_positional_params.
The stub follows SDL_mixer release-3.2.2 MIX_SetTrackStereo semantics: non-NULL
gains force stereo and scale left/right; NULL returns the track to unspatialized
output. A synthetic mono buffer is "mixed" in memory; nothing is played.
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
gsound = (root / 'source/src/game/gsound.c').read_text()
adapter = root / 'source/first_party/mss_compat'


def extract(name):
    match = re.search(r'^void ' + name + r'\([^;\n]*\)\n\{', gsound, re.M)
    return gsound[match.start():gsound.index('\n}', match.end()) + 2]


sdl_h = r'''
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef uint32_t SDL_PropertiesID;
typedef struct SDL_IOStream SDL_IOStream;
typedef struct SDL_AudioSpec { int format, channels, freq; } SDL_AudioSpec;
#define SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK 0u
SDL_PropertiesID SDL_CreateProperties(void);
bool SDL_SetNumberProperty(SDL_PropertiesID props, const char* name, int64_t value);
void SDL_DestroyProperties(SDL_PropertiesID props);
SDL_IOStream* SDL_IOFromConstMem(const void* mem, size_t size);
'''

mixer_h = r'''
#pragma once
#include <SDL3/SDL.h>
typedef struct MIX_Mixer MIX_Mixer;
typedef struct MIX_Audio MIX_Audio;
typedef struct MIX_Track MIX_Track;
typedef struct MIX_StereoGains { float left; float right; } MIX_StereoGains;
#define MIX_PROP_PLAY_LOOPS_NUMBER "loops"
bool MIX_Init(void);
void MIX_Quit(void);
MIX_Mixer* MIX_CreateMixerDevice(uint32_t devid, const SDL_AudioSpec* spec);
bool MIX_GetMixerFormat(MIX_Mixer* mixer, SDL_AudioSpec* spec);
void MIX_DestroyMixer(MIX_Mixer* mixer);
MIX_Track* MIX_CreateTrack(MIX_Mixer* mixer);
void MIX_DestroyTrack(MIX_Track* track);
MIX_Audio* MIX_LoadAudio(MIX_Mixer* mixer, const char* path, bool predecode);
MIX_Audio* MIX_LoadAudio_IO(MIX_Mixer* mixer, SDL_IOStream* io, bool predecode, bool closeio);
void MIX_DestroyAudio(MIX_Audio* audio);
bool MIX_SetTrackAudio(MIX_Track* track, MIX_Audio* audio);
bool MIX_PlayTrack(MIX_Track* track, SDL_PropertiesID options);
bool MIX_TrackPlaying(MIX_Track* track);
int64_t MIX_GetTrackRemaining(MIX_Track* track);
bool MIX_SetTrackGain(MIX_Track* track, float gain);
bool MIX_SetTrackStereo(MIX_Track* track, const MIX_StereoGains* gains);
'''

stub_c = r'''
#include <stdlib.h>
#include <SDL3_mixer/SDL_mixer.h>
struct MIX_Mixer { int unused; };
struct MIX_Audio { int unused; };
struct MIX_Track { float gain; bool stereo; float left, right; };
static struct MIX_Mixer the_mixer;
static struct MIX_Audio the_audio;
SDL_PropertiesID SDL_CreateProperties(void){return 1;}
bool SDL_SetNumberProperty(SDL_PropertiesID p,const char* n,int64_t v){(void)p;(void)n;(void)v;return true;}
void SDL_DestroyProperties(SDL_PropertiesID p){(void)p;}
SDL_IOStream* SDL_IOFromConstMem(const void* m,size_t s){(void)m;(void)s;return NULL;}
bool MIX_Init(void){return true;}
void MIX_Quit(void){}
MIX_Mixer* MIX_CreateMixerDevice(uint32_t d,const SDL_AudioSpec* s){(void)d;(void)s;return &the_mixer;}
static int stub_output_channels=2;
static bool stub_output_known=true;
int stub_unsupported_stereo_calls;
void stub_set_output(bool known,int channels){stub_output_known=known;stub_output_channels=channels;}
bool MIX_GetMixerFormat(MIX_Mixer* m,SDL_AudioSpec* s){
    (void)m;
    if(!stub_output_known)return false;
    s->channels=stub_output_channels;
    return true;
}
void MIX_DestroyMixer(MIX_Mixer* m){(void)m;}
MIX_Track* MIX_CreateTrack(MIX_Mixer* m){(void)m;MIX_Track* t=calloc(1,sizeof(*t));t->gain=1.0f;return t;}
void MIX_DestroyTrack(MIX_Track* t){free(t);}
MIX_Audio* MIX_LoadAudio(MIX_Mixer* m,const char* p,bool d){(void)m;(void)p;(void)d;return &the_audio;}
MIX_Audio* MIX_LoadAudio_IO(MIX_Mixer* m,SDL_IOStream* io,bool d,bool c){(void)m;(void)io;(void)d;(void)c;return &the_audio;}
void MIX_DestroyAudio(MIX_Audio* a){(void)a;}
bool MIX_SetTrackAudio(MIX_Track* t,MIX_Audio* a){(void)t;(void)a;return true;}
bool MIX_PlayTrack(MIX_Track* t,SDL_PropertiesID o){(void)t;(void)o;return true;}
bool MIX_TrackPlaying(MIX_Track* t){(void)t;return false;}
int64_t MIX_GetTrackRemaining(MIX_Track* t){(void)t;return 0;}
MIX_Track* stub_last;
int stub_stereo_calls;
bool MIX_SetTrackGain(MIX_Track* t,float g){stub_last=t;t->gain=g<0?0:g;return true;}
/* release-3.2.2: NULL disables spatialization; negative gains clamp to 0. */
bool MIX_SetTrackStereo(MIX_Track* t,const MIX_StereoGains* g){
    stub_last=t;stub_stereo_calls++;
    if(g&&(!stub_output_known||stub_output_channels<2))stub_unsupported_stereo_calls++;
    t->stereo=g!=NULL;
    if(g){t->left=g->left<0?0:g->left;t->right=g->right<0?0:g->right;}
    return true;
}
/* Mix one synthetic mono sample of the last adjusted track to a stereo device
 * the way SDL_mixer does. */
void stub_render(float sample,float* gain,bool* stereo,float* l,float* r){
    MIX_Track* t=stub_last;
    float s=sample*t->gain;
    *gain=t->gain;*stereo=t->stereo;
    *l=t->stereo?s*t->left:s;
    *r=t->stereo?s*t->right:s;
}
'''

test_c = r'''
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <mss_compat.h>
#define GSOUND_VOLUME_MAX 127
#define GSOUND_BALANCE_CENTER 64
#define GSOUND_ISOMETRIC_Y_SCALE 2
#define OBJ_HANDLE_NULL 0
typedef int TigSoundPositionalSize;
extern int stub_stereo_calls,stub_unsupported_stereo_calls;
void stub_set_output(bool known,int channels);
void stub_render(float sample,float* gain,bool* stereo,float* l,float* r);
static int64_t gsound_listener_x=1000,gsound_listener_y=500;
static int sound_minimum_radius[4]={0,0,0,0};
static int sound_maximum_radius[4]={10000,10000,10000,10000};
static int64_t sound_minimum_pan_distance=150,sound_maximum_pan_distance=400;
static int64_t player_get_local_pc_obj(void){return OBJ_HANDLE_NULL;}
'''
test_c += extract('gsound_calc_positional_params')
test_c += r'''
#define EQ(a,b) (fabsf((a)-(b))<1e-6f)
static HAUDIO h;
static float L,R,G;
static bool ST;
#define RENDER() stub_render(0.5f,&G,&ST,&L,&R)
static void play_at(int64_t x,int volume,int* pan){
    int v;
    gsound_calc_positional_params(x,gsound_listener_y,&v,pan,0);
    AIL_quick_set_volume(h,volume,*pan);
    RENDER();
    printf("dx=%lld extravol=%d gain=%.4f L=%.4f R=%.4f\n",(long long)(x-gsound_listener_x),*pan,G,L,R);
}
int main(void){
    static const unsigned char wav[4]={0};
    int pan,failures=0;
    assert(mss_compat_init()&&AIL_quick_startup(1,0,22050,16,2));
    h=AIL_quick_load_mem(wav,sizeof(wav));
    float g=100/128.0f;
#define CHECK(c,msg) do{if(!(c)){printf("FAIL: %s\n",msg);failures++;}}while(0)
    play_at(gsound_listener_x,100,&pan);
    CHECK(pan==64,"centred source computes extravol 64");
    CHECK(EQ(G,g)&&!ST&&EQ(L,0.5f*g)&&EQ(R,0.5f*g),"centre is neutral and unchanged");
    play_at(gsound_listener_x-1000,100,&pan);
    CHECK(pan==0,"left source computes extravol 0");
    CHECK(EQ(G,g),"left keeps numeric volume");
    CHECK(L>0&&EQ(R,0.0f),"left source is heard only on the left");
    play_at(gsound_listener_x,100,&pan);
    CHECK(!ST&&EQ(L,R)&&EQ(L,0.5f*g),"reused track returns to centre after left pan");
    play_at(gsound_listener_x+1000,100,&pan);
    CHECK(pan==127,"right source computes extravol 127");
    CHECK(EQ(G,g),"right keeps numeric volume");
    CHECK(EQ(L,0.0f)&&R>0,"right source is heard only on the right");
    play_at(gsound_listener_x,100,&pan);
    CHECK(!ST&&EQ(L,R)&&EQ(L,0.5f*g),"reused track returns to centre after right pan");
    play_at(gsound_listener_x-275,100,&pan);
    CHECK(pan>0&&pan<64&&L>R&&R>0&&EQ(L,0.5f*g),"partial left keeps near side and attenuates far side");
    play_at(gsound_listener_x+275,100,&pan);
    CHECK(pan>64&&pan<127&&R>L&&L>0&&EQ(R,0.5f*g),"partial right keeps near side and attenuates far side");
    AIL_quick_set_volume(h,100,63);RENDER();
    CHECK(ST&&EQ(L,0.5f*g)&&R<L&&R>0.98f*L,"extravol 63 is a real, slight left pan (not centre)");
    AIL_quick_set_volume(h,0,0);RENDER();
    CHECK(EQ(L,0.0f)&&EQ(R,0.0f),"zero volume stays silent");
    AIL_quick_set_volume(h,100,-5);RENDER();
    CHECK(EQ(L,0.5f*g)&&EQ(R,0.0f),"below-range extravol clamps to hard left");
    AIL_quick_set_volume(h,100,500);RENDER();
    CHECK(EQ(L,0.0f)&&EQ(R,0.5f*g),"above-range extravol clamps to hard right");
    stub_set_output(true,1);
    AIL_quick_set_volume(h,80,127);RENDER();
    CHECK(!ST&&EQ(G,80/128.0f)&&EQ(L,R),"mono clears a reused track and keeps volume");
    AIL_quick_set_volume(h,60,0);RENDER();
    CHECK(!ST&&EQ(G,60/128.0f)&&EQ(L,R),"mono remains ordinary gain for a new pan");
    stub_set_output(true,2);
    AIL_quick_set_volume(h,100,0);RENDER();
    CHECK(ST&&EQ(L,0.5f*g)&&EQ(R,0.0f),"stereo panning resumes when stereo returns");
    stub_set_output(false,2);
    AIL_quick_set_volume(h,90,127);RENDER();
    CHECK(!ST&&EQ(G,90/128.0f)&&EQ(L,R),"unknown output clears a reused track and keeps volume");
    stub_set_output(true,0);
    AIL_quick_set_volume(h,70,0);RENDER();
    CHECK(!ST&&EQ(G,70/128.0f)&&EQ(L,R),"an output without known channels keeps ordinary gain");
    stub_set_output(true,6);
    AIL_quick_set_volume(h,100,127);RENDER();
    CHECK(ST&&EQ(L,0.0f)&&EQ(R,0.5f*g),"surround output supports front-left/right pan");
    AIL_quick_set_volume(h,100,64);RENDER();
    CHECK(!ST&&EQ(L,R),"centre clears the front-left/right override");
    CHECK(stub_unsupported_stereo_calls==0,"never request forced stereo on mono or unknown output");
    stub_set_output(true,2);
    int before=stub_stereo_calls;
    HSTREAM s=AIL_open_stream(NULL,"music.mp3",0);
    AIL_set_stream_volume(s,90);RENDER();
    CHECK(stub_stereo_calls==before&&!ST&&EQ(G,90/128.0f),"streams (music) keep gain and receive no pan");
    AIL_close_stream(s);
    AIL_quick_unload(h);AIL_quick_shutdown();mss_compat_exit();
    return failures?1:0;
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-sound-pan-') as directory:
    d = Path(directory)
    (d / 'SDL3').mkdir()
    (d / 'SDL3_mixer').mkdir()
    (d / 'SDL3/SDL.h').write_text(sdl_h)
    (d / 'SDL3_mixer/SDL_mixer.h').write_text(mixer_h)
    (d / 'stub.c').write_text(stub_c)
    (d / 'test.c').write_text(test_c)
    exe = d / 'test'
    cc = os.environ.get('CC', 'cc').split()
    flags = os.environ.get('PAN_TEST_CFLAGS', '').split()
    subprocess.run(cc + ['-std=c11', '-Wall', *flags, '-I', str(d), '-I', str(adapter / 'include'),
                         str(adapter / 'src/mss_compat.c'), str(d / 'stub.c'), str(d / 'test.c'),
                         '-lm', '-o', str(exe)], check=True)
    result = subprocess.run([str(exe)], text=True, capture_output=True)
    print(result.stdout, end='')
    if result.returncode != 0:
        raise SystemExit('FAIL: positional pan does not reach SDL_mixer')
print('PASS: hard left/right, partial pan, neutral centre, centre after pan, clamping, mono/unknown and device-format changes, music untouched')
