/* Pure cursor confinement policy: never calls SDL or the operating system. */
#ifndef MRV999_CURSOR_POLICY_H
#define MRV999_CURSOR_POLICY_H
#include <stdbool.h>
/* GRAB_REQUESTED includes inactive or pending SDL requests that may re-grab on focus. */
typedef enum { GRAB_UNKNOWN, GRAB_NO, GRAB_YES, GRAB_REQUESTED } GrabObservation;
typedef enum { CURSOR_NONE, CURSOR_ACQUIRE, CURSOR_RELEASE } CursorCommand;
typedef enum { CURSOR_SAMPLE, CURSOR_SUSPEND, CURSOR_RESUME, CURSOR_EXPLICIT_RETRY } CursorEvent;
typedef struct {
    bool opted_in, window_valid, foreground, mouse_focus, mouse_inside;
    bool minimized, hidden, display_stable, world_main, free_camera, edge_scroll;
    bool movie, dialog, menu, modal, gamepad, text_input;
    GrabObservation observed;
} CursorInput;
typedef struct {
    /* possible_ownership includes error/unknown after our own acquire. */
    bool possible_ownership, suspended, faulted;
} CursorPolicy;
static bool cursor_eligible(CursorInput i) {
    return i.opted_in && i.window_valid && i.foreground && i.mouse_focus && i.mouse_inside
        && !i.minimized && !i.hidden && i.display_stable && i.world_main && i.free_camera
        && i.edge_scroll && !i.movie && !i.dialog && !i.menu && !i.modal && !i.gamepad && !i.text_input;
}
static CursorCommand cursor_step(CursorPolicy* s, CursorInput i, CursorEvent event) {
    bool eligible=cursor_eligible(i);
    /* Event loss/transition is authoritative even if flags lag this frame. */
    if(event==CURSOR_SUSPEND || !eligible) s->suspended=true;
    else if(event==CURSOR_RESUME || event==CURSOR_EXPLICIT_RETRY) s->suspended=false;
    /* Explicit retry requires deliberate user action and observed ungrabbed state. */
    if(event==CURSOR_EXPLICIT_RETRY && eligible && i.observed==GRAB_NO && !s->possible_ownership)
        s->faulted=false;
    bool wanted=eligible && !s->suspended && !s->faulted;
    if(s->possible_ownership && i.observed==GRAB_NO) {
        s->possible_ownership=false;
        if(wanted) {s->faulted=true;wanted=false;} /* Unexpected OS release: never loop re-acquire. */
    }
    if(s->possible_ownership) {
        if(i.observed==GRAB_UNKNOWN || (i.observed==GRAB_REQUESTED && wanted)) {s->faulted=true;wanted=false;}
        return wanted?CURSOR_NONE:CURSOR_RELEASE;
    }
    /* Do not acquire or release a grab belonging to another subsystem. */
    return wanted && i.observed==GRAB_NO ? CURSOR_ACQUIRE : CURSOR_NONE;
}
static CursorCommand cursor_result(CursorPolicy* s,CursorCommand command,bool success,GrabObservation after) {
    if(command==CURSOR_ACQUIRE) {
        s->possible_ownership=after!=GRAB_NO;
        if(success && after==GRAB_YES) return CURSOR_NONE;
        s->faulted=true;
        /* Caller must immediately attempt only the release if ambiguous/partial. */
        return s->possible_ownership?CURSOR_RELEASE:CURSOR_NONE;
    }
    if(command==CURSOR_RELEASE) {
        s->possible_ownership=after!=GRAB_NO;
        if(!success || after!=GRAB_NO) s->faulted=true;
        /* Never spin here. A later safe sample/focus-loss/teardown retries if still owned. */
    }
    return CURSOR_NONE;
}
static bool cursor_release_pending(const CursorPolicy* s){return s->faulted&&s->possible_ownership;}
#endif
