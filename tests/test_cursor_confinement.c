/* Native mock: actual policy, adapter and UI context. No SDL library or OS effects. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include "modern_cursor_policy.h"
typedef struct {int id;} SDL_Window;
typedef unsigned SDL_WindowID, SDL_WindowFlags;
static SDL_Window game={1},other={2},*window=&game,*keyboard=&game,*mouse=&game;
enum {SDL_WINDOW_INPUT_FOCUS=1,SDL_WINDOW_MINIMIZED=2,SDL_WINDOW_HIDDEN=4,SDL_WINDOW_FULLSCREEN=8,SDL_WINDOW_MOUSE_GRABBED=16};
static SDL_WindowFlags flags=SDL_WINDOW_INPUT_FOCUS;
static int display_mode,w=1280,h=800;static float x=620,y=400;
static SDL_Window* foreign_grab;
static bool grab,requested,pending_request,query_error,flags_error,acquire_fail,acquire_partial,release_fail;
static unsigned acquires,releases,queries,logs,errors;
static char last_error[128];
static SDL_WindowID SDL_GetWindowID(SDL_Window* win){return win?(SDL_WindowID)win->id:0;}
static SDL_WindowFlags SDL_GetWindowFlags(SDL_Window* win){assert(win==window);if(flags_error){strcpy(last_error,"mock flags failed");return 0;}return flags|((requested||pending_request)?SDL_WINDOW_MOUSE_GRABBED:0);}
static void* SDL_GetWindowFullscreenMode(SDL_Window* win){assert(win==window);return display_mode==2?win:NULL;}
static SDL_Window* SDL_GetKeyboardFocus(void){return keyboard;}
static SDL_Window* SDL_GetMouseFocus(void){return mouse;}
static bool SDL_GetWindowSize(SDL_Window* win,int* a,int* b){assert(win==window);*a=w;*b=h;return true;}
static void SDL_GetMouseState(float* a,float* b){*a=x;*b=y;}
static bool SDL_GetWindowMouseGrab(SDL_Window* win){assert(win==window);queries++;if(query_error){strcpy(last_error,"mock query failed");return false;}return grab;}
static SDL_Window* SDL_GetGrabbedWindow(void){return foreign_grab?foreign_grab:grab?window:NULL;}
static bool SDL_SetWindowMouseGrab(SDL_Window* win,bool on){
    assert(win==window);
    if(on){acquires++;if(acquire_fail){requested=grab=acquire_partial;return false;}}
    else{releases++;if(release_fail)return false;}
    /* SDL 3.4.8 hidden setter only changes pending flags, not the current request. */
    if(flags&SDL_WINDOW_HIDDEN){pending_request=on;return true;}
    requested=on;
    grab=on && (flags&SDL_WINDOW_INPUT_FOCUS)!=0;
    return true;
}
static const char* SDL_GetError(void){return last_error;}
static void SDL_ClearError(void){last_error[0]=0;}
static bool SDL_SetError(const char* fmt,...){va_list v;va_start(v,fmt);vsnprintf(last_error,sizeof(last_error),fmt,v);va_end(v);return false;}
static char* SDL_strdup(const char* s){char* q=malloc(strlen(s)+1);if(q)strcpy(q,s);return q;}
static void SDL_free(void* v){free(v);}
static uint64_t mock_time=123;
static unsigned long long SDL_GetTicks(void){return mock_time;}
static void SDL_Log(const char* fmt,...){assert(fmt);errors++;}
static void modern_diagnostic_log_append(const char* path,const char* previous,const char* line){assert(strstr(path,"cursor-confinement.log")&&strstr(previous,"previous.log")&&strstr(line,"ticks_ms=")&&strstr(line," cmd="));logs++;}
static bool cursor_confine,enabled=true,in_game=true,visible_world=true,compact,follow,blocked,view_slide,movie,slide,dialog,menu,native_menu_open,menu_suspended,confirming_menu,journal,panel,save_directory_open,selector,party_menu_obj,pad_owns_pointer,parked,text,searching,tig_modal;
static struct {unsigned deadline;} modern_graphics;
static struct {int pages;} album;
static struct {bool active;} portrait_editor;
/* Use the actual field name (not a surrogate policy input). */
static struct {int item;} item_menu;
static struct {bool active;void* device;int id;} gamepad;
enum {INTGAME_MODE_MAIN,INTGAME_MODE_DIALOG,INTGAME_MODE_OTHER,ROTWIN_TYPE_MSG=0,ROTWIN_TYPE_BROADCAST=1};
static int mode=INTGAME_MODE_MAIN,rotwin=ROTWIN_TYPE_MSG;
static bool visible(void){return visible_world;}
static int intgame_mode_get(void){return mode;}
static int iso_interface_window_get(void){return rotwin;}
static bool intgame_is_compact_interface(void){return compact;}
static bool modern_follow_camera_active(void){return follow;}
static bool modern_combat_input_blocked(void){return blocked;}
static bool modern_view_slide_active(void){return view_slide;}
static bool tig_movie_is_playing(void){return movie;}
static bool slide_ui_is_active(void){return slide;}
static bool dialog_ui_is_local_pc_in_dialog(void){return dialog;}
static bool mainmenu_ui_is_active(void){return menu;}
static bool native_menu(void){return native_menu_open;}
static int native_panel(void){return panel;}
static bool modern_gamepad_pointer_parked(void){return parked;}
static bool SDL_TextInputActive(SDL_Window* win){assert(win==window);return text;}
static bool tig_window_has_modal(void){return tig_modal;}
enum {SDL_EVENT_WINDOW_FOCUS_LOST,SDL_EVENT_WINDOW_FOCUS_GAINED,SDL_EVENT_WINDOW_SHOWN,SDL_EVENT_WINDOW_RESTORED,SDL_EVENT_WINDOW_MOUSE_LEAVE,SDL_EVENT_WINDOW_MINIMIZED,SDL_EVENT_WINDOW_HIDDEN,SDL_EVENT_WINDOW_MOVED,SDL_EVENT_WINDOW_RESIZED,SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED,SDL_EVENT_WINDOW_DISPLAY_CHANGED,SDL_EVENT_WINDOW_ENTER_FULLSCREEN,SDL_EVENT_WINDOW_LEAVE_FULLSCREEN,SDL_EVENT_WINDOW_CLOSE_REQUESTED,SDL_EVENT_KEY_DOWN,SDL_EVENT_GAMEPAD_BUTTON_DOWN,SDL_EVENT_MOUSE_BUTTON_DOWN,SDL_EVENT_MOUSE_MOTION};
enum {SDL_SCANCODE_TAB=1,SDL_KMOD_ALT=2,SDL_KMOD_GUI=4,SDL_TOUCH_MOUSEID=99};
static unsigned mods;
static unsigned SDL_GetModState(void){return mods;}
typedef struct {int type;struct {SDL_WindowID windowID;} window;struct {SDL_WindowID windowID;int scancode;unsigned mod;} key;struct {int which;} gbutton;struct {SDL_WindowID windowID;} button;struct {SDL_WindowID windowID;int which;float xrel,yrel;} motion;} SDL_Event;
#include "modern_cursor_confinement.inc"
static void motion(void){SDL_Event e={.type=SDL_EVENT_MOUSE_MOTION,.motion={1,0,2,1}};cursor_observe_event(&e);modern_cursor_update();}
static void reset(void){cursor_runtime=(CursorRuntime){.policy={.suspended=true}};cursor_confine=false;cursor_fresh_motion=cursor_retry_requested=cursor_wait_focus=false;foreign_grab=NULL;grab=requested=pending_request=query_error=flags_error=acquire_fail=acquire_partial=release_fail=false;acquires=releases=queries=logs=errors=0;keyboard=mouse=window=&game;flags=SDL_WINDOW_INPUT_FOCUS;mode=INTGAME_MODE_MAIN;rotwin=ROTWIN_TYPE_MSG;enabled=in_game=visible_world=true;compact=follow=blocked=view_slide=movie=slide=dialog=menu=native_menu_open=menu_suspended=confirming_menu=journal=panel=save_directory_open=selector=party_menu_obj=pad_owns_pointer=parked=text=searching=tig_modal=false;modern_graphics.deadline=0;album.pages=0;portrait_editor.active=false;item_menu.item=0;gamepad.active=false;gamepad.device=NULL;mods=0;x=620;y=400;last_error[0]=0;mock_time=123;}
static void start(void){cursor_confine=true;cursor_option_changed();modern_cursor_update();assert(!grab&&!acquires);motion();assert(grab&&acquires==1);}
static void event(int type){SDL_Event e={.type=type,.window={1}};cursor_observe_event(&e);}
/* Pinned SDL_video.c 3950–4000, 4069–4072, 4403–4412:
 * focus loss clears active observation before the queued event, but retains
 * request so focus gain can automatically restore it. */
static void sdl_focus_lost(void){flags&=~SDL_WINDOW_INPUT_FOCUS;keyboard=&other;mouse=&other;grab=false;}
static void sdl_focus_gained(void){flags|=SDL_WINDOW_INPUT_FOCUS;keyboard=mouse=&game;grab=requested;}
static void focus_loss_regression(void){
 reset();start();assert(requested);
 sdl_focus_lost();assert(!grab&&requested);
 event(SDL_EVENT_WINDOW_FOCUS_LOST);
 assert(releases==1&&!requested&&!grab&&!cursor_runtime.policy.possible_ownership);
 sdl_focus_gained();event(SDL_EVENT_WINDOW_FOCUS_GAINED);modern_cursor_update();
 assert(!grab&&!requested&&acquires==1);
 motion();assert(grab&&requested&&acquires==2);
}
int main(void){
 focus_loss_regression();
 /* The actual TIG idle pump must release on observed focus loss even if no
  * SDL window event is delivered (same SDL request-vs-active behavior). */
 reset();start();sdl_focus_lost();cursor_release_retry_tick();
 assert(releases==1&&!requested&&!grab&&!cursor_runtime.policy.possible_ownership);
 sdl_focus_gained();modern_cursor_update();assert(!grab&&acquires==1);
 motion();assert(grab&&acquires==2);
 /* Minimize while SDL's active observation already cleared, followed by
  * restoration without motion: no retained request or implicit reacquire. */
 reset();start();sdl_focus_lost();flags|=SDL_WINDOW_MINIMIZED;
 event(SDL_EVENT_WINDOW_MINIMIZED);assert(releases==1&&!requested&&!grab);
 flags&=~SDL_WINDOW_MINIMIZED;sdl_focus_gained();event(SDL_EVENT_WINDOW_FOCUS_GAINED);
 modern_cursor_update();assert(!grab&&acquires==1);
 /* Hidden setter only clears pending. If active request remains, retain
  * ownership/fault, retry at bounded cadence when visible, never reacquire. */
 reset();start();sdl_focus_lost();flags|=SDL_WINDOW_HIDDEN;pending_request=requested;
 event(SDL_EVENT_WINDOW_HIDDEN);assert(releases==1&&!grab&&requested&&!pending_request);
 assert(cursor_option_release_pending()&&cursor_option_faulted());
 flags&=~SDL_WINDOW_HIDDEN;sdl_focus_gained();assert(grab); /* SDL restored current request. */
 event(SDL_EVENT_WINDOW_SHOWN); /* immediately retry on visibility transition, without waiting 100 ms */
 assert(releases==2&&!grab&&!requested&&!cursor_option_release_pending()&&cursor_option_faulted());
 event(SDL_EVENT_WINDOW_RESTORED);event(SDL_EVENT_WINDOW_FOCUS_GAINED);assert(releases==2);
 motion();assert(!grab&&acquires==1);
 reset();start();sdl_focus_lost();flags|=SDL_WINDOW_HIDDEN;pending_request=requested;
 event(SDL_EVENT_WINDOW_HIDDEN);assert(releases==1&&cursor_option_release_pending());
 flags&=~SDL_WINDOW_HIDDEN;sdl_focus_gained();release_fail=true;event(SDL_EVENT_WINDOW_SHOWN);
 assert(grab&&releases==2&&cursor_option_release_pending());
 for(int j=0;j<20;j++){event(SDL_EVENT_WINDOW_SHOWN);event(SDL_EVENT_WINDOW_RESTORED);event(SDL_EVENT_WINDOW_FOCUS_GAINED);cursor_release_retry_tick();}
 assert(releases==2&&acquires==1&&grab);
 release_fail=false;mock_time+=200;cursor_release_retry_tick();
 assert(releases==3&&!grab&&!requested&&cursor_option_faulted());
 /* A hide can occur during the cooldown from a failed visible release.
  * Remember it even if no release attempt runs while hidden. A restored
  * request receives one immediate retry, not one retry per duplicate event. */
 for(int visible_retry_fails=0;visible_retry_fails<2;visible_retry_fails++){
   reset();start();release_fail=true;event(SDL_EVENT_WINDOW_FOCUS_LOST);
   const unsigned delays[]={100,200,400,800,1600};
   for(size_t j=0;j<sizeof(delays)/sizeof(*delays);j++){mock_time+=delays[j];cursor_release_retry_tick();}
   assert(releases==6&&cursor_runtime.release_backoff_ms==2000&&cursor_option_release_pending());
   unsigned before=releases;unsigned long long deadline=cursor_runtime.release_retry_at;
   sdl_focus_lost();flags|=SDL_WINDOW_HIDDEN;pending_request=requested;mock_time+=50;
   event(SDL_EVENT_WINDOW_HIDDEN);
   assert(releases==before&&mock_time<deadline&&requested&&!grab);
   flags&=~SDL_WINDOW_HIDDEN;requested|=pending_request;pending_request=false; /* SDL_OnWindowShown applies and clears pending flags. */
   sdl_focus_gained();assert(grab&&requested);
   release_fail=visible_retry_fails;mock_time+=50;event(SDL_EVENT_WINDOW_SHOWN);
   assert(releases==before+1&&mock_time<deadline);
   for(int j=0;j<20;j++){event(SDL_EVENT_WINDOW_SHOWN);event(SDL_EVENT_WINDOW_RESTORED);event(SDL_EVENT_WINDOW_FOCUS_GAINED);cursor_release_retry_tick();}
   assert(releases==before+1&&acquires==1);
   if(visible_retry_fails){
     assert(grab&&requested&&cursor_option_release_pending());
     release_fail=false;mock_time+=1999;cursor_release_retry_tick();assert(releases==before+1);
     mock_time++;cursor_release_retry_tick();assert(releases==before+2);
   }
   assert(!grab&&!requested&&!cursor_option_release_pending()&&cursor_option_faulted());motion();assert(acquires==1);
 }
 /* A foreign pending request of the same window is not ours to clear or
  * adopt, even while the getter reports inactive. */
 reset();cursor_confine=true;cursor_option_changed();requested=true;motion();
 assert(!acquires&&!releases&&requested&&!grab);
 cursor_shutdown();assert(requested&&!releases);
 /* An active grab returning inactive+requested while still eligible is
  * unexpected: explicitly release and latch fault instead of accepting it. */
 reset();start();grab=false;modern_cursor_update();
 assert(releases==1&&!requested&&!grab&&cursor_option_faulted());motion();assert(acquires==1);
 /* Window flags query errors must not be interpreted as a known release. */
 reset();start();flags_error=true;event(SDL_EVENT_WINDOW_FOCUS_LOST);
 assert(releases==1&&cursor_option_release_pending());flags_error=false;
 cursor_release_retry_tick();assert(!cursor_option_release_pending()&&cursor_option_faulted());

 reset();motion();assert(!queries&&!acquires&&!releases&&!logs);
 for(display_mode=0;display_mode<3;display_mode++){reset();if(display_mode)flags|=SDL_WINDOW_FULLSCREEN;start();event(SDL_EVENT_WINDOW_FOCUS_LOST);assert(!grab&&releases==1);motion();assert(!grab);event(SDL_EVENT_WINDOW_FOCUS_GAINED);motion();assert(grab&&acquires==2);cursor_shutdown();assert(!grab&&releases==2);}
 reset();cursor_confine=true;cursor_option_changed();x=-1;motion();assert(!grab);x=620;mouse=&other;motion();assert(!grab);mouse=&game;keyboard=&other;motion();assert(!grab);keyboard=&game;motion();assert(grab);
 SDL_Event alt={.type=SDL_EVENT_KEY_DOWN,.key={1,SDL_SCANCODE_TAB,SDL_KMOD_ALT}};cursor_observe_event(&alt);assert(!grab);motion();assert(!grab);event(SDL_EVENT_WINDOW_FOCUS_GAINED);motion();assert(grab);
 event(SDL_EVENT_WINDOW_DISPLAY_CHANGED);assert(!grab);modern_graphics.deadline=1;motion();assert(!grab);modern_graphics.deadline=0;modern_cursor_update();assert(!grab);motion();assert(grab);
 for(int k=0;k<15;k++){reset();start();switch(k){case 0:sdl_focus_lost();flags|=SDL_WINDOW_HIDDEN;pending_request=requested;break;case 1:flags|=SDL_WINDOW_MINIMIZED;break;case 2:menu=true;break;case 3:mode=INTGAME_MODE_DIALOG;break;case 4:movie=true;break;case 5:slide=true;break;case 6:rotwin=ROTWIN_TYPE_BROADCAST;break;case 7:tig_modal=true;break;case 8:gamepad.active=true;break;case 9:pad_owns_pointer=true;break;case 10:text=true;break;case 11:blocked=true;break;case 12:follow=true;break;case 13:journal=true;break;case 14:selector=true;break;}modern_cursor_update();assert(!grab&&releases==1);if(k==0)assert(requested&&!pending_request&&cursor_option_release_pending());else assert(!requested&&!cursor_runtime.policy.possible_ownership);}
 reset();start();cursor_observe_event(NULL);assert(!grab);cursor_confine=false;cursor_option_changed();motion();assert(!grab);
 reset();cursor_confine=true;cursor_option_changed();SDL_Event touch={.type=SDL_EVENT_MOUSE_MOTION,.motion={1,SDL_TOUCH_MOUSEID,2,1}};cursor_observe_event(&touch);modern_cursor_update();assert(!grab);touch.motion.which=0;touch.motion.windowID=2;cursor_observe_event(&touch);modern_cursor_update();assert(!grab);motion();assert(grab);SDL_Event wrong={.type=SDL_EVENT_WINDOW_FOCUS_LOST,.window={2}};cursor_observe_event(&wrong);assert(grab);gamepad.device=&game;gamepad.id=42;SDL_Event pad={.type=SDL_EVENT_GAMEPAD_BUTTON_DOWN,.gbutton={42}};cursor_observe_event(&pad);assert(!grab);gamepad.active=true;motion();assert(!grab);gamepad.active=false;motion();assert(grab);
 reset();cursor_confine=true;cursor_option_changed();grab=true;motion();assert(!acquires);cursor_confine=false;cursor_option_changed();assert(grab&&!releases); /* foreign ownership untouched */
 reset();cursor_confine=true;cursor_option_changed();grab=true;motion();assert(!acquires);grab=requested=false;modern_cursor_update();assert(!grab);motion();assert(grab&&acquires==1);
 reset();cursor_confine=true;cursor_option_changed();foreign_grab=&other;motion();assert(!grab&&!acquires&&!releases);foreign_grab=NULL;modern_cursor_update();assert(!grab);motion();assert(grab);
 reset();cursor_confine=true;cursor_option_changed();query_error=true;motion();assert(!grab&&!acquires&&cursor_option_faulted());query_error=false;motion();assert(!acquires);cursor_confine=false;cursor_option_changed();cursor_confine=true;cursor_option_changed();motion();assert(grab);
 reset();cursor_confine=true;cursor_option_changed();acquire_fail=true;acquire_partial=true;motion();assert(acquires==1&&releases==1&&!grab&&cursor_option_faulted());motion();assert(acquires==1);
 /* Failure persists across menu pumps and repeated inactive events, with bounded rate/logs. */
 reset();start();release_fail=true;event(SDL_EVENT_WINDOW_FOCUS_LOST);menu=true;
 assert(releases==1&&grab&&cursor_option_faulted()&&cursor_option_release_pending());
 for(int j=0;j<100;j++){cursor_release_retry_tick();modern_cursor_suspend();}assert(releases==1);
 mock_time+=99;cursor_release_retry_tick();assert(releases==1);
 mock_time+=1;cursor_release_retry_tick();assert(releases==2);
 mock_time+=200;cursor_release_retry_tick();assert(releases==3&&logs==4);
 const unsigned delays[]={400,800,1600,2000,2000,2000,2000,2000,2000,2000};
 for(size_t j=0;j<sizeof(delays)/sizeof(*delays);j++){
   unsigned before=releases;mock_time+=delays[j]-1;cursor_release_retry_tick();modern_cursor_suspend();assert(releases==before);
   mock_time++;cursor_release_retry_tick();assert(releases==before+1&&logs==4&&acquires==1&&grab);
 }
 /* Opt-in retry while release remains unverified may not queue future acquisition. */
 cursor_confine=false;cursor_option_changed();cursor_confine=true;cursor_option_changed();assert(!cursor_retry_requested);
 unsigned before=releases;release_fail=false;mock_time+=1999;cursor_release_retry_tick();assert(releases==before&&grab);
 mock_time++;cursor_release_retry_tick();assert(releases==before+1&&!grab&&logs==5&&!cursor_option_release_pending()&&cursor_option_faulted());
 menu=false;event(SDL_EVENT_WINDOW_FOCUS_GAINED);motion();assert(acquires==1&&!grab);
 cursor_confine=false;cursor_option_changed();cursor_confine=true;cursor_option_changed();motion();assert(acquires==2&&grab);
 /* OS independently releases while faulted; observe it instead of issuing a redundant release. */
 reset();start();release_fail=true;event(SDL_EVENT_WINDOW_FOCUS_LOST);grab=requested=false;cursor_release_retry_tick();assert(releases==1&&!cursor_option_release_pending()&&cursor_option_faulted()&&logs==3);event(SDL_EVENT_WINDOW_FOCUS_GAINED);motion();assert(acquires==1);
 /* Teardown tries immediately even if the bounded backoff deadline has not elapsed. */
 reset();start();release_fail=true;event(SDL_EVENT_WINDOW_FOCUS_LOST);release_fail=false;cursor_shutdown();assert(releases==2&&!grab);
 /* F9's synchronous suspension before disabling Modern: Classic never reacquires. */
 reset();start();modern_cursor_suspend();enabled=false;assert(!grab&&releases==1);motion();assert(acquires==1&&!grab);enabled=true;modern_cursor_update();assert(!grab);motion();assert(grab&&acquires==2);
 reset();start();strcpy(last_error,"existing diagnostic");modern_cursor_update();assert(!strcmp(last_error,"existing diagnostic"));grab=requested=false;modern_cursor_update();assert(cursor_option_faulted());motion();assert(acquires==1);
 puts("PASS actual adapter+context mocked: SDL active/request separation; queued and missing focus loss; minimize/hidden restore; foreign pending request; flags error; three display modes; fresh motion; foreground/inside; Alt-Tab/focus/display transitions; 15 blocked contexts; real modal hook; opt-out; foreign grab; query/acquire/release errors; 100–2000ms release backoff; bounded logs; prolonged failure and recovery in modal pumps; teardown; F9 Classic no reacquire; no repeat acquire; SDL error preserved");
 return 0;
}
