/* Explicit opt-in; acquire only after a real, fresh mouse motion in safe gameplay. */
static void cursor_record(CursorInput i,CursorCommand command,bool ok,GrabObservation after,bool fault,bool pending_warning)
{
    char line[256];
    snprintf(line,sizeof(line),"ticks_ms=%llu cmd=%d ok=%d observed=%d fault=%d pending_warning=%d foreground=%d mouse=%d stable=%d mode=%d",
        (unsigned long long)SDL_GetTicks(),(int)command,ok,(int)after,fault,pending_warning,i.foreground,i.mouse_focus,i.display_stable,
        window && (SDL_GetWindowFlags(window)&SDL_WINDOW_FULLSCREEN)?(SDL_GetWindowFullscreenMode(window)!=NULL?2:1):0);
    modern_diagnostic_log_append("ArcanumModern/cursor-confinement.log","ArcanumModern/cursor-confinement.previous.log",line);
    if(fault) SDL_Log("Cursor confinement failed; no further acquisition until explicit retry.");
    if(pending_warning) SDL_Log("Cursor release is still unverified; release retries continue without re-acquisition. Switch away or close the game if needed.");
}
#include "modern_cursor_adapter.inc"

static CursorRuntime cursor_runtime={.policy={.suspended=true}};
static bool cursor_fresh_motion,cursor_retry_requested,cursor_wait_focus;

static CursorInput cursor_context(void)
{
    CursorInput i={0};
    i.opted_in=cursor_confine;
    i.window_valid=window && SDL_GetWindowID(window)!=0;
    if(!i.window_valid) return i;
    SDL_WindowFlags flags=SDL_GetWindowFlags(window);
    i.foreground=(flags&SDL_WINDOW_INPUT_FOCUS)!=0 && SDL_GetKeyboardFocus()==window;
    i.mouse_focus=SDL_GetMouseFocus()==window;
    i.minimized=(flags&SDL_WINDOW_MINIMIZED)!=0;
    i.hidden=(flags&SDL_WINDOW_HIDDEN)!=0;
    int w=0,h=0;float x=0,y=0;
    if(i.mouse_focus && SDL_GetWindowSize(window,&w,&h) && w>0 && h>0) {
        SDL_GetMouseState(&x,&y);
        i.mouse_inside=x>=0 && y>=0 && x<w && y<h;
    }
    i.display_stable=modern_graphics.deadline==0;
    if(!enabled || !in_game) return i;
    i.world_main=enabled && in_game && visible() && intgame_mode_get()==INTGAME_MODE_MAIN
        && iso_interface_window_get()==ROTWIN_TYPE_MSG && !intgame_is_compact_interface();
    i.free_camera=!modern_follow_camera_active();
    i.edge_scroll=!modern_combat_input_blocked() && !modern_view_slide_active();
    i.movie=tig_movie_is_playing() || slide_ui_is_active();
    i.dialog=intgame_mode_get()==INTGAME_MODE_DIALOG || dialog_ui_is_local_pc_in_dialog();
    i.menu=mainmenu_ui_is_active() || native_menu() || menu_suspended;
    i.modal=confirming_menu || journal || native_panel() || album.pages || portrait_editor.active
        || save_directory_open || selector || party_menu_obj || item_menu.item || tig_window_has_modal();
    i.gamepad=gamepad.active || pad_owns_pointer || modern_gamepad_pointer_parked();
    i.text_input=SDL_TextInputActive(window) || searching;
    return i;
}

void modern_cursor_suspend(void)
{
    cursor_fresh_motion=false;
    if(!cursor_runtime.policy.possible_ownership && !cursor_confine) return;
    /* Do not inspect gameplay during early startup/teardown or synchronous menu entry. */
    CursorInput i={.opted_in=cursor_confine};
    cursor_runtime_apply(&cursor_runtime,window,i,CURSOR_SUSPEND,false);
}

/* Called even inside synchronous menu, modal and movie TIG pumps. Never
 * acquires. Check the actual focus/visibility as a fallback if a window
 * event was consumed elsewhere, in addition to retrying owned requests. */
static void cursor_release_retry_tick(void)
{
    if(!cursor_runtime.policy.possible_ownership) return;
    if(cursor_release_pending(&cursor_runtime.policy) || !window) {
        modern_cursor_suspend();
        return;
    }
    SDL_WindowFlags flags=SDL_GetWindowFlags(window);
    if(!(flags&SDL_WINDOW_INPUT_FOCUS) || flags&(SDL_WINDOW_MINIMIZED|SDL_WINDOW_HIDDEN)
        || SDL_GetKeyboardFocus()!=window || SDL_GetMouseFocus()!=window)
        modern_cursor_suspend();
}

static void cursor_shutdown(void)
{
    CursorInput i={0};
    cursor_fresh_motion=cursor_retry_requested=cursor_wait_focus=false;
    cursor_runtime_apply(&cursor_runtime,window,i,CURSOR_SUSPEND,true);
}

static void cursor_option_changed(void)
{
    modern_cursor_suspend();
    cursor_retry_requested=cursor_confine && !cursor_release_pending(&cursor_runtime.policy);
}

static bool cursor_option_faulted(void)
{
    return cursor_runtime.policy.faulted;
}
static bool cursor_option_release_pending(void)
{
    return cursor_release_pending(&cursor_runtime.policy);
}

static void cursor_observe_event(const SDL_Event* event)
{
    if(!cursor_confine && !cursor_runtime.policy.possible_ownership) return;
    if(!event) {modern_cursor_suspend();return;}
    if(!window) return;
    SDL_WindowID id=SDL_GetWindowID(window);
    switch(event->type) {
    case SDL_EVENT_WINDOW_FOCUS_LOST:
        if(event->window.windowID==id) {cursor_wait_focus=true;modern_cursor_suspend();}
        break;
    case SDL_EVENT_WINDOW_FOCUS_GAINED:
        if(event->window.windowID==id) {
            cursor_wait_focus=false;cursor_fresh_motion=false;
            if(cursor_release_pending(&cursor_runtime.policy)) modern_cursor_suspend();
        }
        break;
    case SDL_EVENT_WINDOW_SHOWN:
    case SDL_EVENT_WINDOW_RESTORED:
        if(event->window.windowID==id && cursor_release_pending(&cursor_runtime.policy))
            modern_cursor_suspend();
        break;
    case SDL_EVENT_WINDOW_MOUSE_LEAVE:
    case SDL_EVENT_WINDOW_MINIMIZED:
    case SDL_EVENT_WINDOW_HIDDEN:
    case SDL_EVENT_WINDOW_MOVED:
    case SDL_EVENT_WINDOW_RESIZED:
    case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
    case SDL_EVENT_WINDOW_DISPLAY_CHANGED:
    case SDL_EVENT_WINDOW_ENTER_FULLSCREEN:
    case SDL_EVENT_WINDOW_LEAVE_FULLSCREEN:
    case SDL_EVENT_WINDOW_CLOSE_REQUESTED:
        if(event->window.windowID==id) modern_cursor_suspend();
        break;
    case SDL_EVENT_KEY_DOWN:
        if(event->key.windowID==id && event->key.scancode==SDL_SCANCODE_TAB
            && (event->key.mod&(SDL_KMOD_ALT|SDL_KMOD_GUI))) {cursor_wait_focus=true;modern_cursor_suspend();}
        break;
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
        if(gamepad.device && event->gbutton.which==gamepad.id) modern_cursor_suspend();
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
        /* If Alt-Tab was canceled by the OS, deliberate focus in our window is a safe reset. */
        if(cursor_wait_focus && event->button.windowID==id && SDL_GetKeyboardFocus()==window
            && SDL_GetMouseFocus()==window && !(SDL_GetModState()&(SDL_KMOD_ALT|SDL_KMOD_GUI)))
            cursor_wait_focus=false;
        break;
    case SDL_EVENT_MOUSE_MOTION:
        if(!cursor_wait_focus && event->motion.windowID==id && event->motion.which!=SDL_TOUCH_MOUSEID
            && (event->motion.xrel!=0 || event->motion.yrel!=0)) {
            CursorInput i=cursor_context();
            if(cursor_eligible(i)) cursor_fresh_motion=true;
        }
        break;
    default:break;
    }
}

void modern_cursor_update(void)
{
    if(!cursor_confine && !cursor_runtime.policy.possible_ownership) return;
    CursorInput i=cursor_context();
    CursorEvent event=CURSOR_SAMPLE;
    if(!cursor_wait_focus && cursor_fresh_motion && cursor_eligible(i)) {
        event=cursor_retry_requested?CURSOR_EXPLICIT_RETRY:CURSOR_RESUME;
        cursor_retry_requested=false;
    }
    cursor_fresh_motion=false;
    cursor_runtime_apply(&cursor_runtime,window,i,event,false);
}
