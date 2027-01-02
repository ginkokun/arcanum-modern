/* The log's borders resize it: the bottom stays above its button or the fight's
 * bar, and both sides move together around the middle. */
enum { LOG_BORDER_SIDE = 1, LOG_BORDER_TOP = 2, LOG_WIDTH_MIN = 420, LOG_HEIGHT_MIN = 140, LOG_HEIGHT = 318, LOG_SCREEN_TOP = 84, LOG_PORTRAITS = 120 };
static int fight_log_drag;
static bool fight_log_drag_pad;

static float pad_hints_bottom(void);

/* A smaller screen, or the hints of a controller, limits the window without forgetting the chosen size. */
static SDL_FRect fight_log_sized(SDL_FRect bar,float bottom)
{
    float widest=fmaxf(bar.w,canvas_w-2*LOG_PORTRAITS),tallest=fmaxf(LOG_HEIGHT_MIN,bottom-fmaxf(LOG_SCREEN_TOP,pad_hints_bottom()+8));
    float w=log_width?SDL_clamp((float)log_width,LOG_WIDTH_MIN,widest):bar.w;
    float h=fminf(log_height?fmaxf((float)log_height,LOG_HEIGHT_MIN):LOG_HEIGHT,tallest);
    return (SDL_FRect){bar.x+(bar.w-w)/2,bottom-h,w,h};
}

static int fight_log_border(float x,float y)
{
    const float out=8,in=4;
    SDL_FRect r=fight_log_rect();
    if(!fight_log_active() || !tactical_log_open || !inside((SDL_FRect){r.x-out,r.y-out,r.w+2*out,r.h+out},x,y))return 0;
    int border=x<r.x+in || x>=r.x+r.w-in?LOG_BORDER_SIDE:0;
    if(y<r.y+in)border|=LOG_BORDER_TOP;
    return border;
}

static void fight_log_resize(float x,float y)
{
    SDL_FRect r=fight_log_rect(),bar=bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT);
    float bottom=r.y+r.h;
    if(fight_log_drag&LOG_BORDER_SIDE)log_width=SDL_max(1,(int)(2*fabsf(x-r.x-r.w/2)));
    if(fight_log_drag&LOG_BORDER_TOP)log_height=SDL_max(1,(int)(bottom-y));
    /* Remember what is shown, not how far the pointer went. */
    r=fight_log_sized(bar,bottom);
    if(fight_log_drag&LOG_BORDER_SIDE)log_width=(int)r.w;
    if(fight_log_drag&LOG_BORDER_TOP)log_height=(int)r.h;
}

static void fight_log_drag_end(void)
{
    if(!fight_log_drag)return;
    fight_log_drag=0;fight_log_drag_pad=false;save_settings();
}

/* The window can go while a border is held: the fight ends or the interface is hidden. */
static void fight_log_drag_tick(void)
{
    if(!fight_log_drag || fight_log_active())return;
    if(!fight_log_drag_pad)SDL_CaptureMouse(false);
    fight_log_drag_end();
}

static bool fight_log_drag_event(SDL_Event* event)
{
    bool button=event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP;
    if((!button && event->type!=SDL_EVENT_MOUSE_MOTION) || fight_log_drag_pad)return false;
    int w,h;SDL_GetWindowSize(window,&w,&h);
    if(w<=0 || h<=0)return false;
    float x=(button?event->button.x:event->motion.x)*canvas_w/w,y=(button?event->button.y:event->motion.y)*canvas_h/h;
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        if(event->button.button!=SDL_BUTTON_LEFT || !(fight_log_drag=fight_log_border(x,y)))return false;
        SDL_CaptureMouse(true);
    } else if(!fight_log_drag)return false;
    else if(event->type==SDL_EVENT_MOUSE_MOTION && (event->motion.state&SDL_BUTTON_LMASK))fight_log_resize(x,y);
    else if(!button || event->button.button==SDL_BUTTON_LEFT) {
        /* Also when the release was lost, for example to another screen. */
        SDL_CaptureMouse(false);fight_log_drag_end();
        if(!button)return false;
    }
    mouse_x=x;mouse_y=y;
    return true;
}

/* A held on a border, with the pointer following the stick. True while it lasts. */
static bool fight_log_drag_controller(bool pressed,bool held)
{
    if(pressed && !fight_log_drag && (fight_log_drag=fight_log_border(mouse_x,mouse_y)))fight_log_drag_pad=true;
    if(!fight_log_drag_pad)return false;
    if(held && fight_log_active() && tactical_log_open)fight_log_resize(mouse_x,mouse_y);
    else fight_log_drag_end();
    return true;
}

static void draw_fight_log_border(SDL_FRect r)
{
    int border=fight_log_drag?fight_log_drag:fight_log_border(mouse_x,mouse_y);
    fill((SDL_FRect){r.x+r.w/2-28,r.y+3,56,3},border&LOG_BORDER_TOP?GOLD:MUTED);
    if(border&LOG_BORDER_TOP)fill((SDL_FRect){r.x,r.y-2,r.w,4},GOLD);
    if(border&LOG_BORDER_SIDE) {
        fill((SDL_FRect){r.x-2,r.y,4,r.h},GOLD);
        fill((SDL_FRect){r.x+r.w-2,r.y,4,r.h},GOLD);
    }
}
