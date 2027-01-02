#!/usr/bin/env python3
"""Passive combat inspection must not depend on input readiness."""
from pathlib import Path
import os,re,shlex,subprocess,tempfile
root=Path(__file__).resolve().parents[1]
header=(root/'source/src/ui/modern_ui.h').read_text()
source=(root/'source/src/ui/modern_combat_hover.inc').read_text()
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t Uint64;
#define MAX_STRING 2000
#define OBJ_HANDLE_NULL 0
enum {TIG_OK,OBJ_F_TYPE,INTGAME_MODE_DIALOG=9,TGT_OBJECT=16,TGT_OBJ_NO_T_WALL=32};
typedef struct {int x,y;} TigMouseState;
typedef struct {bool is_loc;int64_t obj;} TargetDescriptor;
''' + re.search(r'typedef struct ModernDetails \{.*?\} ModernDetails;',header,re.S)[0] + r'''
static ModernDetails* modern_details_capture;
static bool modern_details_passthrough;
static ModernDetails modern_hover_snapshot;
static int64_t modern_hover_object,picked=2;
static int mode,formats,lookups,health=90,kind=1;
static bool clearing,world=true,valid=true;
static Uint64 ticks;
static int64_t chosen;
static int64_t modern_portrait_target(void){return chosen;}
static Uint64 SDL_GetTicks(void){return ticks;}
static bool map_is_clearing_objects(void){return clearing;}
static int intgame_mode_get(void){return mode;}
static int tig_mouse_get_state(TigMouseState* m){*m=(TigMouseState){400,300};return TIG_OK;}
static bool sub_5518C0(int x,int y){assert(x==400&&y==300);return world;}
static bool intgame_combat_pick(int x,int y,TargetDescriptor* t,uint64_t flags){
    assert(x==400&&y==300);assert(flags==(TGT_OBJECT|TGT_OBJ_NO_T_WALL));
    *t=(TargetDescriptor){.obj=picked};lookups++;return picked!=0;
}
static bool obj_handle_is_valid(int64_t o){(void)o;return valid;}
static int obj_field_int32_get(int64_t o,int f){(void)o;(void)f;return kind;}
static bool obj_type_is_critter(int type){return type==1;}
static void object_examine(int64_t o,int64_t viewer,char* name){assert(viewer==1);snprintf(name,MAX_STRING,"Character %lld",(long long)o);}
#define object_examine_display(obj,viewer,out,size) object_examine(obj,viewer,out)
static void intgame_examine_critter(int64_t viewer,int64_t o,char* name){
    assert(viewer==1&&o==(chosen?chosen:picked)&&modern_details_capture&&!modern_details_passthrough);formats++;
    ModernDetails* d=modern_details_capture;d->portrait=7;d->count=1;
    snprintf(d->lines[0],2000,"%s health %d",name,health);
}
''' + source + r'''
int main(void){
    /* No idle event, attack target or controllable turn is required. */
    const ModernDetails* d=modern_combat_hover_details(1);
    assert(d && d->portrait==7 && !strcmp(d->title,"Character 2"));
    assert(formats==1 && !modern_details_capture && !modern_details_passthrough);
    for(int i=0;i<100;i++)assert(modern_combat_hover_details(1)==d);
    assert(formats==1); /* No repeated scripts or formatting every frame. */
    health=70;ticks=100;d=modern_combat_hover_details(1);assert(strstr(d->lines[0],"70")&&formats==2);
    picked=3;d=modern_combat_hover_details(1);assert(!strcmp(d->title,"Character 3")&&formats==3);
    picked=1;assert(modern_combat_hover_details(1)); /* Self is inspectable too. */
    /* An opponent pointed at in the initiative bar wins over whoever stands behind it. */
    chosen=5;world=false;d=modern_combat_hover_details(1);assert(d&&!strcmp(d->title,"Character 5"));
    /* It is gone with the pointer: nothing is kept, in the world or beside it. */
    chosen=0;assert(!modern_combat_hover_details(1));
    world=true;d=modern_combat_hover_details(1);assert(d&&!strcmp(d->title,"Character 1"));
    picked=0;assert(!modern_combat_hover_details(1));
    picked=2;assert(modern_combat_hover_details(1));
    valid=false;assert(!modern_combat_hover_details(1));valid=true;
    world=false;assert(!modern_combat_hover_details(1));world=true;
    clearing=true;assert(!modern_combat_hover_details(1));clearing=false;
    mode=INTGAME_MODE_DIALOG;assert(!modern_combat_hover_details(1));mode=0;
    modern_details_capture=&modern_hover_snapshot;assert(!modern_combat_hover_details(1));modern_details_capture=NULL;
    kind=0;assert(!modern_combat_hover_details(1));
    modern_hover_object=picked;modern_hover_snapshot.count=1;
    assert(modern_combat_hover_details(1)==&modern_hover_snapshot);
    picked=4;assert(!modern_combat_hover_details(1));
    puts("PASS: immediate combat inspection, allies/self, live health, no stale targets, no scripts");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-hover-') as directory:
    p=Path(directory);(p/'test.c').write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)


# Compile the production layout blocks as well as passive inspection above.
# The failing case at 1280x800 uses the 1440x900 logical canvas.
bottom_source = (root/'source/src/ui/modern_bottom_bar.inc').read_text()
combat_source = (root/'source/src/ui/modern_combat.inc').read_text()

def layout_function(source, signature):
    start = source.index(signature + '\n{')
    return source[start:source.index('\n}', start)+2] + '\n'

base_geometry = ''.join(layout_function(bottom_source, x) for x in (
    'static SDL_FRect bottom_bar_rect(float x,float y,float w,float h)',
    'static SDL_FRect bottom_bar_message_rect(void)',
))
# The same extracted harness compiles the baseline and the corrected source.
bottom_helpers = ''
if 'static const ModernDetails* bottom_hover_detail(void)' in bottom_source:
    bottom_helpers = ''.join(layout_function(bottom_source,x) for x in (
        'static const ModernDetails* bottom_hover_detail(void)',
        'static SDL_FRect bottom_hover_overflow(SDL_FRect content,const ModernDetails* detail)',
    ))
bottom_start = bottom_source.index('static bool draw_bottom_hover(SDL_FRect content)\n{')
bottom_end = bottom_source.index('    bool picture=',bottom_start)
inspection = bottom_source[bottom_start:bottom_end] + '    (void)bar_height;(void)extra_height; return true;\n}\n'
combat_helpers = ''
if 'static SDL_FRect tactical_inspection_content(SDL_FRect content)' in combat_source:
    enum_start = combat_source.index('enum { TACTICAL_BOTTOM_CONTROL_HEIGHT=')
    combat_helpers = combat_source[enum_start:combat_source.index('\n',enum_start)] + '\n'
    combat_helpers += ''.join(layout_function(combat_source,x) for x in (
        'static SDL_FRect tactical_inspection_content(SDL_FRect content)',
        'static bool tactical_rect_overlap(SDL_FRect a,SDL_FRect b)',
    ))
    if 'static float tactical_overlap_area(SDL_FRect a,SDL_FRect b)' in combat_source:
        combat_helpers += layout_function(combat_source,'static float tactical_overlap_area(SDL_FRect a,SDL_FRect b)')
        combat_helpers += layout_function(combat_source,'static SDL_FRect tactical_quote_position(SDL_FRect quote,SDL_FRect inspection,SDL_FRect target)')
    else:
        combat_helpers += layout_function(combat_source,'static SDL_FRect tactical_quote_position(SDL_FRect quote,SDL_FRect inspection)')
combat_start = combat_source.index('    float step=text_line_height();',combat_source.index('static void draw_tactical_preview(void)'))
combat_end = combat_source.index('    SDL_Color first=',combat_start)
quote = 'static SDL_FRect quote_geometry(const ModernCombatPreview* p){\n char detail[]="chance"; char line[]="AP"; char health[1]="";\n' + combat_source[combat_start:combat_end] + ' return (SDL_FRect){x,y,width,height};\n}\n'

layout_code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>
typedef struct {float x,y,w,h;} SDL_FRect;
typedef struct {int x,y,width,height;} TigRect;
typedef struct {int bar_count,extra_count;} ModernDetails;
typedef struct {int64_t target;} ModernCombatPreview;
#define BOTTOM_BAR_WIDTH 980.0f
#define BOTTOM_BAR_SOURCE_WIDTH 2080.0f
#define BOTTOM_BAR_SOURCE_HEIGHT 436.0f
static float canvas_w=1440,canvas_h=900,mouse_x,mouse_y,reading_scale=100,quote_text_width=378,world_factor=1;
static bool journal,hud_hidden,panel,over_hud,has_detail=true,locked;
static int64_t portrait,tactical_actor=1;
static struct {bool active;} gamepad;
static ModernDetails detail;
static SDL_FRect world_hover_rect,painted;
static TigRect target_rect;
/* The painted look, and where it shows the maintained spells. */
static void *slip_sheet,*world_sheet;
static SDL_FRect maintained_rect;
static int native_panel(void){return panel;}
static bool hud_region(float x,float y){(void)x;(void)y; return over_hud;}
static int64_t modern_portrait_target(void){return portrait;}
static const ModernDetails* modern_hover_details(void){return has_detail?&detail:NULL;}
static float text_line_height(void){return 27*reading_scale/100;}
static float text_measure(int font,const char* text){(void)font;return *text?quote_text_width:0;}
static bool obj_handle_is_valid(int64_t obj){return obj!=0;}
static bool pad_target_locked(void){return locked;}
static void object_get_rect(int64_t target,int flags,TigRect* rect){(void)target;(void)flags;*rect=target_rect;}
static int hrp_iso_window_width_get(void){return (int)(canvas_w*world_factor);}
static int hrp_iso_window_height_get(void){return (int)(canvas_h*world_factor);}
static void hud_slip(SDL_FRect r){painted=r;}
''' + base_geometry + 'static float fight_log_top(void){return bottom_bar_rect(0,0,0,0).y;} /* The log is closed or empty. */\n' + bottom_helpers + inspection + combat_helpers + quote + r'''
static bool overlap(SDL_FRect a,SDL_FRect b){
    return a.w>0 && a.h>0 && b.w>0 && b.h>0
        && a.x<b.x+b.w && a.x+a.w>b.x && a.y<b.y+b.h && a.y+a.h>b.y;
}
/* Independent feasibility oracle: for each obstacle pick one of the
 * four separating half-planes and intersect their allowed anchor ranges. */
static bool placement_exists(SDL_FRect quote,SDL_FRect a,SDL_FRect b){
    SDL_FRect obstacles[]={a,b};
    for(int sa=0;sa<4;sa++)for(int sb=0;sb<4;sb++){
        float x0=12,x1=canvas_w-quote.w-12,y0=8,y1=bottom_bar_rect(0,0,0,0).y-12-quote.h;
        int side[]={sa,sb};
        for(int i=0;i<2;i++){
            SDL_FRect r=obstacles[i];if(r.w<=0 || r.h<=0)continue;
            switch(side[i]){
            case 0:x1=fminf(x1,r.x-quote.w);break;
            case 1:x0=fmaxf(x0,r.x+r.w);break;
            case 2:y1=fminf(y1,r.y-quote.h);break;
            case 3:y0=fmaxf(y0,r.y+r.h);break;
            }
        }
        if(x0<=x1 && y0<=y1)return true;
    }
    return false;
}
static SDL_FRect last_target;
static bool last_feasible;
static SDL_FRect run_case(void){
    ModernCombatPreview preview={.target=2};
    painted=(SDL_FRect){0};
    SDL_FRect q=quote_geometry(&preview);
    SDL_FRect content=bottom_bar_message_rect();content.h-=36;
    if(!hud_hidden)draw_bottom_hover(content);
    float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
    last_target=(locked || portrait==preview.target)?
        (SDL_FRect){target_rect.x*sx,target_rect.y*sy,target_rect.width*sx,target_rect.height*sy}:(SDL_FRect){0};
    last_feasible=placement_exists(q,painted,last_target);
    if((overlap(q,painted)||overlap(q,last_target)) && last_feasible){
        fprintf(stderr,"feasible quote overlap: quote %.2f %.2f %.2f %.2f panel %.2f %.2f %.2f %.2f target %.2f %.2f %.2f %.2f\n",
            q.x,q.y,q.w,q.h,painted.x,painted.y,painted.w,painted.h,last_target.x,last_target.y,last_target.w,last_target.h);
        assert(!overlap(q,painted)&&!overlap(q,last_target));
    }
    /* If both cannot fit, still protect the later-painted inspection
     * whenever it is possible to keep that alone clear of the quote. */
    if(placement_exists(q,painted,(SDL_FRect){0}))assert(!overlap(q,painted));
    assert(q.x>=8 && q.x+q.w<=canvas_w-8);
    assert(q.y>=0 && q.y+q.h<=bottom_bar_rect(0,0,0,0).y-8.0f);
    return q;
}

static void look(void){
    canvas_w=1440;canvas_h=900;reading_scale=100;quote_text_width=378;world_factor=1;
    hud_hidden=over_hud=locked=gamepad.active=false;has_detail=true;portrait=0;
    /* Even with turn controls the gauges must not create a floating card. */
    mouse_x=720;mouse_y=630;detail=(ModernDetails){.bar_count=1};
    target_rect=(TigRect){700,600,40,50};
    run_case();assert(painted.h==0);
    (void)tactical_actor;
    /* Independent review red: moving the quote above the inspection
     * must not undo the locked target protection. */
    locked=true;gamepad.active=true;target_rect=(TigRect){700,500,40,50};
    SDL_FRect corrected=run_case();assert(last_feasible);
    printf("review case quote %.2f %.2f %.2f %.2f\n",corrected.x,corrected.y,corrected.w,corrected.h);
    locked=false;gamepad.active=false;portrait=2;target_rect=(TigRect){700,150,40,50};
    run_case();assert(last_feasible);
    portrait=0;
    int cases=3;
    const float widths[]={900,1440,1600,2160};
    const float scales[]={75,100,125,150};
    for(size_t w=0;w<sizeof(widths)/sizeof(*widths);w++){
        canvas_w=widths[w];
        for(size_t s=0;s<sizeof(scales)/sizeof(*scales);s++){
            reading_scale=scales[s];
            for(int layout=0;layout<3;layout++){
                locked=layout==1;portrait=layout==2?2:0;gamepad.active=locked;
                for(int gauge=0;gauge<2;gauge++)for(int extra=0;extra<2;extra++){
                    detail=(ModernDetails){.bar_count=gauge,.extra_count=extra};
                    for(int horizontal=0;horizontal<3;horizontal++){
                        mouse_x=horizontal==0?16:horizontal==1?canvas_w/2:canvas_w-16;
                        for(int vertical=0;vertical<3;vertical++){
                            mouse_y=vertical==0?20:vertical==1?350:bottom_bar_rect(0,0,0,0).y-4;
                            target_rect=(TigRect){(int)mouse_x-20,(int)mouse_y-30,40,50};
                            quote_text_width=vertical==0?378:vertical==1?600:950;
                            run_case();assert(last_feasible);if(gauge)assert(painted.h==0);cases++;
                        }
                    }
                }
            }
        }
    }
    /* No hovered object or hidden HUD must not reserve a phantom panel. */
    canvas_w=1440;reading_scale=100;locked=false;portrait=0;gamepad.active=false;mouse_x=720;mouse_y=630;quote_text_width=378;
    has_detail=false;SDL_FRect no_detail=run_case();assert(painted.h==0);
    has_detail=true;over_hud=true;SDL_FRect skipped=run_case();assert(painted.h==0&&skipped.y==no_detail.y&&skipped.x==no_detail.x);
    portrait=2;run_case();assert(painted.h==0);
    detail=(ModernDetails){.extra_count=1};run_case();assert(painted.h>0);
    portrait=0;over_hud=false;
    has_detail=true;hud_hidden=true;SDL_FRect hidden=run_case();assert(painted.h==0&&hidden.y==no_detail.y&&hidden.x==no_detail.x);
    /* Target rectangles use world coordinates: non-unity viewport vectors
     * must be mapped into logical canvas space before avoidance. */
    hud_hidden=false;locked=true;gamepad.active=true;world_factor=2;target_rect=(TigRect){1400,1000,80,100};
    run_case();assert(last_feasible);
    world_factor=.5f;locked=false;gamepad.active=false;portrait=2;target_rect=(TigRect){350,75,20,25};
    run_case();assert(last_feasible);world_factor=1;portrait=0;
    /* Impossible constraints: a target covers the full screen. Keeping
     * both clear is impossible, but the inspection can still stay readable. */
    hud_hidden=false;locked=true;gamepad.active=true;target_rect=(TigRect){0,0,1440,900};
    SDL_FRect fallback=run_case();assert(!last_feasible&&overlap(fallback,last_target)&&!overlap(fallback,painted));
    /* Tight viewport + portrait target: when a side placement exists,
     * the quote must stay inside the viewport and clear both rectangles. */
    canvas_w=2160;canvas_h=400;mouse_x=1080;mouse_y=130;locked=false;gamepad.active=false;portrait=2;
    target_rect=(TigRect){1060,120,40,80};
    run_case();assert(last_feasible);
    printf("PASS: %d tactical quote/inspection/target layout cases, including explicit impossible fallback\n",cases+8);
}
int main(void){
    look();
    slip_sheet=world_sheet=&detail;maintained_rect=(SDL_FRect){580,82,280,64};look();
    /* The name of the fighter has its place between the spells and the quote. */
    canvas_w=1440;canvas_h=900;world_factor=1;portrait=2;target_rect=(TigRect){100,500,40,50};
    SDL_FRect q=run_case();assert(q.y>=maintained_rect.y+maintained_rect.h+text_line_height()+16);
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-combat-overlay-') as directory:
    p=Path(directory);(p/'layout.c').write_text(layout_code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(p/'layout.c'),'-lm','-o',str(p/'layout')],check=True)
    subprocess.run([str(p/'layout')],check=True)
