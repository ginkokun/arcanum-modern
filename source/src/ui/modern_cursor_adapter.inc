/* One owner for this optional mouse grab. Never touches other input modes. */
#define CURSOR_RELEASE_FIRST_MS 100U
#define CURSOR_RELEASE_MAX_MS 2000U
#define CURSOR_RELEASE_LOG_ATTEMPTS 3U
typedef struct {
    CursorPolicy policy;
    unsigned release_tries;
    unsigned release_backoff_ms;
    uint64_t release_retry_at;
    bool release_wait_visible;
} CursorRuntime;

static void cursor_release_reset(CursorRuntime* r)
{
    r->release_tries=0;r->release_backoff_ms=0;r->release_retry_at=0;r->release_wait_visible=false;
}

static GrabObservation cursor_observe(SDL_Window* win)
{
    if(!win || !SDL_GetWindowID(win)) return GRAB_UNKNOWN;
    const char* prior=SDL_GetError();
    char* saved=*prior?SDL_strdup(prior):NULL;
    if(*prior && !saved) return GRAB_UNKNOWN;
    SDL_ClearError();
    bool grabbed=SDL_GetWindowMouseGrab(win);
    bool failed=*SDL_GetError()!=0;
    SDL_ClearError();
    /* SDL 3.4.8 loses the active backend grab on focus loss but keeps the
     * request bit; focus gain can restore it automatically. Window flags
     * include pending requests for hidden windows. Both must be absent
     * before we relinquish our ownership record. */
    SDL_WindowFlags flags=SDL_GetWindowFlags(win);
    failed=failed || *SDL_GetError()!=0;
    if(saved) {SDL_SetError("%s",saved);SDL_free(saved);} else SDL_ClearError();
    if(failed) return GRAB_UNKNOWN;
    if(grabbed) return GRAB_YES;
    return (flags&SDL_WINDOW_MOUSE_GRABBED)?GRAB_REQUESTED:GRAB_NO;
}

/* cursor_record is supplied by the UI. No cursor position or sensitive text. */
static void cursor_runtime_apply(CursorRuntime* r,SDL_Window* win,CursorInput input,CursorEvent event,bool teardown)
{
    if(!input.opted_in && !r->policy.possible_ownership) return;
    /* Avoid querying the OS every frame while suspended or faulted and unowned. */
    if(!r->policy.possible_ownership && (!cursor_eligible(input)
        || (r->policy.suspended && event==CURSOR_SAMPLE)
        || (r->policy.faulted && event!=CURSOR_EXPLICIT_RETRY))) {
        input.observed=GRAB_UNKNOWN;
        cursor_step(&r->policy,input,event);
        return;
    }
    input.observed=cursor_observe(win);
    if(input.observed==GRAB_UNKNOWN && !r->policy.possible_ownership && cursor_eligible(input)
        && event!=CURSOR_SUSPEND && !r->policy.faulted) {
        r->policy.faulted=true;
        cursor_record(input,CURSOR_NONE,false,GRAB_UNKNOWN,true,false);
        return;
    }
    if(!r->policy.possible_ownership && (input.observed==GRAB_YES || input.observed==GRAB_REQUESTED)) {
        /* An existing active or pending grab of this same window is not ours either. */
        r->policy.suspended=true;
        return;
    }
    bool was_release_pending=cursor_release_pending(&r->policy);
    CursorCommand command=cursor_step(&r->policy,input,event);
    if(was_release_pending && !r->policy.possible_ownership)
        cursor_record(input,CURSOR_NONE,true,GRAB_NO,r->policy.faulted,false);
    /* SDL keeps one grabbed window. Do not displace any pre-existing input grab. */
    if(command==CURSOR_ACQUIRE && SDL_GetGrabbedWindow()!=NULL) {
        r->policy.suspended=true;
        command=CURSOR_NONE;
    }
    if(!r->policy.possible_ownership && command!=CURSOR_ACQUIRE) {
        cursor_release_reset(r);
    }
    if(command==CURSOR_ACQUIRE) {
        cursor_release_reset(r);
        bool ok=win && SDL_SetWindowMouseGrab(win,true);
        GrabObservation after=cursor_observe(win);
        command=cursor_result(&r->policy,CURSOR_ACQUIRE,ok,after);
        cursor_record(input,CURSOR_ACQUIRE,ok,after,r->policy.faulted,false);
    }
    if(command==CURSOR_RELEASE) {
        /* Retry release only, with bounded exponential backoff. Never abandon a
         * possibly owned grab merely because a previous attempt failed. */
        uint64_t now=SDL_GetTicks();
        /* While hidden SDL clears pending flags only. Retry once immediately
         * when visible again, instead of allowing a restored request to
         * remain active for the remainder of an invisible-window backoff. */
        bool hidden=win && (SDL_GetWindowFlags(win)&SDL_WINDOW_HIDDEN);
        if(hidden) r->release_wait_visible=true;
        else if(r->release_wait_visible) {
            r->release_wait_visible=false;
            r->release_retry_at=0;
        }
        if(!teardown && now<r->release_retry_at) return;
        bool ok=win && SDL_GetWindowID(win) && SDL_SetWindowMouseGrab(win,false);
        GrabObservation after=cursor_observe(win);
        cursor_result(&r->policy,CURSOR_RELEASE,ok,after);
        if(!r->policy.possible_ownership) {
            cursor_record(input,CURSOR_RELEASE,ok,after,r->policy.faulted,false);
            cursor_release_reset(r);
            return;
        }
        /* Saturate counters and log only the first three failed attempts,
         * any eventual observed recovery, and a final teardown attempt. */
        if(r->release_tries<CURSOR_RELEASE_LOG_ATTEMPTS) {
            r->release_tries++;
            cursor_record(input,CURSOR_RELEASE,ok,after,true,r->release_tries==CURSOR_RELEASE_LOG_ATTEMPTS);
        } else if(teardown) cursor_record(input,CURSOR_RELEASE,ok,after,true,true);
        unsigned delay=r->release_backoff_ms?r->release_backoff_ms*2:CURSOR_RELEASE_FIRST_MS;
        r->release_backoff_ms=delay>CURSOR_RELEASE_MAX_MS?CURSOR_RELEASE_MAX_MS:delay;
        r->release_retry_at=now+r->release_backoff_ms;
    }
}
