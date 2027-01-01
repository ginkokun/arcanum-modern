/* Hold the middle button and move the mouse to pull the world view. */
static bool handle_binding_event(SDL_Event* event);
static struct {
    bool held;          /* The press was taken, so its release is too. */
    bool pressed;       /* The press can still become a slide or a command. */
    bool edge_hold;     /* Edge scrolling waits for the pointer to leave the edge. */
    Uint32 swallowed;   /* Other buttons pressed during a slide. */
    float start_x,start_y,last_x,last_y; /* Window coordinates. */
    float pan_x,pan_y;  /* World pixels waiting for the next frame. */
} view_slide;

/* With Follow Camera chosen the view belongs to the character, even in turns. */
static bool view_slide_ready(void)
{
    return hud && !follow_camera && world_zoom_allowed() && !native_panel() && !native_menu()
        && !menu_suspended && !asking_world && !slide_ui_is_active() && !modern_combat_input_blocked();
}

static void view_slide_stop(void)
{
    if(view_slide.pressed)SDL_CaptureMouse(false);
    if(view_sliding)view_slide.edge_hold=true;
    view_slide.pressed=view_sliding=false;
}

static void view_slide_cancel(void)
{
    view_slide_stop();
    view_slide.pan_x=view_slide.pan_y=0;
}

static void view_slide_move(float x,float y,int ww,int wh)
{
    if(!view_sliding) {
        float dx=(x-view_slide.start_x)*canvas_w/ww,dy=(y-view_slide.start_y)*canvas_h/wh;
        if(dx*dx+dy*dy<36)return; /* Same threshold as the maps. */
        view_sliding=true;
    }
    float from_x,from_y,to_x,to_y;
    if(SDL_RenderCoordinatesFromWindow(renderer,view_slide.last_x,view_slide.last_y,&from_x,&from_y)
        && SDL_RenderCoordinatesFromWindow(renderer,x,y,&to_x,&to_y)) {
        view_slide.pan_x+=to_x-from_x;view_slide.pan_y+=to_y-from_y;
    }
    view_slide.last_x=x;view_slide.last_y=y;
}

static bool view_slide_event(SDL_Event* event)
{
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST){view_slide_cancel();return false;}
    if(view_slide.pressed && !view_slide_ready())view_slide_cancel();
    if(event->type==SDL_EVENT_MOUSE_MOTION && view_slide.pressed) {
        int ww,wh;SDL_GetWindowSize(window,&ww,&wh);
        if(ww<=0 || wh<=0)return false;
        float x=event->motion.x,y=event->motion.y;
        view_slide_move(x,y,ww,wh);
        /* The engine only follows the pointer inside the window. */
        return x<0 || y<0 || x>=ww || y>=wh;
    }
    if(event->type!=SDL_EVENT_MOUSE_BUTTON_DOWN && event->type!=SDL_EVENT_MOUSE_BUTTON_UP)return false;
    int button=event->button.button;
    Uint32 mask=SDL_BUTTON_MASK(button);
    if(button!=SDL_BUTTON_MIDDLE) {
        bool swallowed=(view_slide.swallowed&mask)!=0;
        view_slide.swallowed&=~mask;
        if(event->type==SDL_EVENT_MOUSE_BUTTON_UP)return swallowed;
        if(view_sliding){view_slide.swallowed|=mask;return true;}
        if(view_slide.pressed)view_slide_cancel();
        return false;
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_UP) {
        bool held=view_slide.held,command=view_slide.pressed && !view_sliding;
        view_slide.held=false;
        view_slide_stop();
        if(command) { /* A click without a slide runs the command assigned to it. */
            SDL_Event key={.key={.type=SDL_EVENT_KEY_DOWN,.mod=SDL_GetModState(),
                .scancode=(SDL_Scancode)(KEY_MOUSE|SDL_BUTTON_MIDDLE)}};
            handle_binding_event(&key);
        }
        return held;
    }
    view_slide_cancel();
    view_slide.held=false;
    int ww,wh;SDL_GetWindowSize(window,&ww,&wh);
    if(ww<=0 || wh<=0 || !view_slide_ready() || (SDL_GetMouseState(NULL,NULL)&~mask))return false;
    float x=event->button.x*canvas_w/ww,y=event->button.y*canvas_h/wh;
    if(hud_region(x,y) || hit(x,y)>=0)return false;
    view_slide.held=view_slide.pressed=true;
    view_slide.start_x=view_slide.last_x=event->button.x;
    view_slide.start_y=view_slide.last_y=event->button.y;
    SDL_CaptureMouse(true); /* Keep receiving the release outside the window. */
    return true;
}

/* Scrolling redraws the view, so all the motion of a frame is applied at once. */
void modern_view_slide_tick(void)
{
    if(!view_slide.pressed && !view_slide.pan_x && !view_slide.pan_y)return;
    if(!view_slide_ready() || (view_slide.pressed && !(SDL_GetMouseState(NULL,NULL)&SDL_BUTTON_MMASK))) {
        view_slide_cancel();return;
    }
    int dx=(int)view_slide.pan_x,dy=(int)view_slide.pan_y;
    if(view_slide.pressed){view_slide.pan_x-=dx;view_slide.pan_y-=dy;}
    else view_slide.pan_x=view_slide.pan_y=0;
    if(dx || dy)scroll_drag(dx,dy);
}

bool modern_view_slide_active(void) {return view_sliding;}

/* A slide often ends at a screen edge, where it must not be undone at once. */
bool modern_view_slide_blocks_edge(bool at_edge)
{
    if(!at_edge)view_slide.edge_hold=false;
    return view_sliding || view_slide.edge_hold;
}
