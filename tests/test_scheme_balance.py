"""Ambient scheme balance reaches TIG as the true centre (MRV-847).

Builds sounds with the real gsound_scheme_parse_entry and fires them with the
real gsound_update and gsound_play_sfx_func. The recording TIG stub checks the
volume and balance handed to the sound layer. Percent 50 (default and /bal:50)
must become GSOUND_BALANCE_CENTER (64); other balances and volumes keep the
linear 127 * percent / 100 conversion.
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/game/gsound.c').read_text()


def extract(name):
    match = re.search(r'^[A-Za-z_][^\n;]*\b' + name + r'\([^;\n]*\)\n\{', source, re.M)
    return source[match.start():source.index('\n}', match.end()) + 2]


def typedef(name):
    match = re.search(r'^typedef struct ' + name + r' \{', source, re.M)
    return source[match.start():source.index('} ' + name + ';', match.end()) + len(name) + 3]


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#define TIG_MAX_PATH 260
#define GSOUND_VOLUME_MAX 127
#define GSOUND_BALANCE_CENTER 64
#define GSOUND_SCHEME_SLOTS 2
#define GSOUND_SCHEME_MAX_SOUNDS 25
#define GSOUND_SCHEME_FADE_MS 25
#define TIG_SOUND_HANDLE_INVALID (-1)
#define TIG_SOUND_TYPE_EFFECT 1
#define TIG_SOUND_TYPE_MUSIC 2
#define STRDUP(s) strdup(s)
#define FREE(p) free(p)
typedef int tig_sound_handle_t;
static void SDL_strlwr(char* s){for(;*s;s++)*s=(char)tolower((unsigned char)*s);}
'''
code += typedef('Sound') + '\n' + typedef('SoundScheme') + '\n'
code += r'''
static SoundScheme gsound_active_schemes[GSOUND_SCHEME_SLOTS];
static bool gsound_initialized = true, gsound_pending_scheme_restore;
static int gsound_lock_cnt, gsound_effects_volume = 100, gsound_music_volume = 100;
static int gsound_post_song_scheme_idxs[GSOUND_SCHEME_SLOTS];
static int fired, fired_volume, fired_balance;
static int datetime_current_hour(void){return 12;}
static int random_between(int lo,int hi){(void)hi;return lo;}
static void gsound_scheme_path(const char* n,char* b,size_t m){snprintf(b,m,"%s",n);}
static void gsound_play_scheme(int a,int b){(void)a;(void)b;}
static void tig_sound_create(tig_sound_handle_t* h,int t){(void)t;*h=1;}
static void tig_sound_set_loops(tig_sound_handle_t h,int l){(void)h;(void)l;}
static void tig_sound_set_volume(tig_sound_handle_t h,int v){(void)h;fired_volume=v;}
static void tig_sound_set_extra_volume(tig_sound_handle_t h,int v){(void)h;fired_balance=v;}
static void tig_sound_play(tig_sound_handle_t h,const char* p,int id){(void)h;(void)p;(void)id;fired++;}
static bool tig_sound_is_active(tig_sound_handle_t h){(void)h;return true;}
static bool tig_sound_is_playing(tig_sound_handle_t h){(void)h;return true;}
static void tig_sound_stop(tig_sound_handle_t h,int f){(void)h;(void)f;}
static void tig_sound_play_streamed_indefinitely(tig_sound_handle_t h,const char* p,int f,int n){(void)h;(void)p;(void)f;(void)n;}
static void gsound_normalize_path(char* str);
static void gsound_scheme_parse_param(const char* str, const char* key, int* value1, int* value2);
static tig_sound_handle_t gsound_play_sfx_func(const char* path, int loops, int volume, int extra_volume, int id);
'''
for name in ('gsound_normalize_path', 'gsound_scheme_parse_param', 'gsound_scheme_parse_entry',
             'gsound_play_sfx_func', 'gsound_update'):
    code += extract(name) + '\n'
code += r'''
static int failures;
static void expect(const char* entry,int left,int right,int vmin,int vmax,int balance,int volume){
    SoundScheme* scheme=&gsound_active_schemes[0];
    memset(gsound_active_schemes,0,sizeof(gsound_active_schemes));
    Sound* s=gsound_scheme_parse_entry(scheme,entry);
    fired=0;fired_balance=-1;fired_volume=-1;
    gsound_update();
    printf("%-28s bal=%d..%d vol=%d..%d -> extravol=%d volume=%d\n",entry,s->balance_left,s->balance_right,
        s->volume_min,s->volume_max,fired_balance,fired_volume);
    if(s->balance_left!=left||s->balance_right!=right||s->volume_min!=vmin||s->volume_max!=vmax
        ||fired!=1||fired_balance!=balance||fired_volume!=volume){
        printf("FAIL: %s expected bal=%d..%d vol=%d..%d extravol=%d volume=%d\n",entry,left,right,vmin,vmax,balance,volume);
        failures++;
    }
}
int main(void){
    /* Neutral: default and explicit 50% are the true centre. */
    expect("amb.wav /freq:5",64,64,127,127,64,127);
    expect("amb.wav /bal:50",64,64,127,127,64,127);
    expect("amb.wav /bal:50 /vol:50",64,64,63,63,64,63);
    expect("amb.wav /scatter:0",64,64,127,127,64,127);
    /* Intentional off-centre and edges keep the linear conversion. */
    expect("amb.wav /bal:0",0,0,127,127,0,127);
    expect("amb.wav /bal:100",127,127,127,127,127,127);
    expect("amb.wav /bal:25",31,31,127,127,31,127);
    expect("amb.wav /bal:75",95,95,127,127,95,127);
    expect("amb.wav /bal:20,80",25,101,127,127,25,127);
    expect("amb.wav /scatter:20",50,76,101,127,50,101);
    expect("amb.wav /bal:49 /vol:10-90",62,62,12,114,62,12);
    gsound_effects_volume=50;
    expect("amb.wav /vol:80",64,64,101,101,64,50);
    return failures?1:0;
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-scheme-balance-') as directory:
    c = Path(directory) / 'test.c'
    exe = Path(directory) / 'test'
    c.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    flags = os.environ.get('BALANCE_TEST_CFLAGS', '').split()
    subprocess.run(cc + ['-std=c11', '-D_POSIX_C_SOURCE=200809L', *flags, str(c), '-o', str(exe)], check=True)
    result = subprocess.run([str(exe)], text=True, capture_output=True)
    print(result.stdout, end='')
    if result.returncode != 0:
        raise SystemExit('FAIL: ambient scheme balance')
print('PASS: default and /bal:50 centred, edges, off-centre, ranges and volumes unchanged')
