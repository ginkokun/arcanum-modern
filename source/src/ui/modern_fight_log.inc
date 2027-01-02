/* The log: what was said and what happened in fights, in order, in a window that
 * stands above its button and can be resized. The same in every mode. */
static bool fight_log_active(void) {return !hud_hidden && !journal && !native_panel();}

/* Fights always have the button; exploration, once there is something to read. */
static bool fight_log_offered(void) {return log_count || tactical_active();}

static SDL_FRect fight_log_button(void)
{
    /* During turns the points of whoever acts begin beside it. */
    return (SDL_FRect){(canvas_w-980)/2,bottom_bar_rect(0,0,0,0).y-38,combat_points_rect().w>0?164:190,30};
}

/* The gaps between the button, the points and the bar belong to the interface:
 * a click that just misses the button must not send anybody there. */
static SDL_FRect fight_log_button_area(void)
{
    SDL_FRect r=fight_log_button(),points=combat_points_rect();
    if(points.w>0)r.w=fmaxf(r.w,points.x-r.x);
    r.h=fmaxf(r.h,bottom_bar_rect(0,0,0,0).y-r.y);
    return r;
}

/* What floats above the bar stays above the button too, while there is one. */
static float fight_log_top(void)
{
    return fight_log_offered()?fight_log_button().y+6:bottom_bar_rect(0,0,0,0).y;
}

static SDL_FRect fight_log_sized(SDL_FRect bar,float bottom);
static SDL_FRect fight_log_rect(void)
{
    SDL_FRect bar=bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT);
    /* The button that closes it stays in sight. */
    return fight_log_sized(bar,fight_log_button().y-8);
}

#include "modern_log_size.inc"

static bool fight_log_region(float x,float y)
{
    return fight_log_active() && ((tactical_log_open && inside(fight_log_rect(),x,y)) || fight_log_border(x,y)
        || (fight_log_offered() && inside(fight_log_button_area(),x,y)));
}

/* Whoever stands behind the open window is not outlined over its text. */
static bool fight_log_covers(SDL_FRect r)
{
    SDL_FRect log=fight_log_rect();
    return fight_log_active() && tactical_log_open && r.x<log.x+log.w && r.x+r.w>log.x && r.y<log.y+log.h && r.y+r.h>log.y;
}

static float fight_log_header(void) {return fmaxf(40,text_line_height()+14);}

static SDL_FRect fight_log_page(void)
{
    SDL_FRect r=fight_log_rect();
    float top=fight_log_header();
    SDL_FRect text={r.x+12,r.y+top,r.w-24,r.h-top-10};
    log_measure(text.w);
    return text;
}
static int fight_log_visible_rows(SDL_FRect text) {return SDL_max(1,(int)((text.h+.5f)/text_line_height()));}

/* Positive amounts go back in time. */
static void fight_log_move(int amount)
{
    SDL_FRect text=fight_log_page();
    int limit=SDL_max(0,log_rows-fight_log_visible_rows(text));
    fight_log_scroll=SDL_clamp(fight_log_scroll+amount,0,limit);
}

static bool fight_log_event(SDL_Event* event)
{
    if(fight_log_drag_event(event))return true;
    if(event->type!=SDL_EVENT_MOUSE_WHEEL || !tactical_log_open || !inside(fight_log_rect(),mouse_x,mouse_y))return false;
    if(event->wheel.y!=0)fight_log_move(event->wheel.y>0?2:-2);
    return true;
}

/* A small key in the head of the window. */
static void fight_log_key(SDL_FRect r,int action,const char* label,int sign,bool available)
{
    if(world_sheet)world_key_sign(sign,20,r,r,action,available);
    else button(r,action,label,-1,false,available);
}

static void draw_fight_log(void)
{
    if(fight_log_offered() && world_sheet) {
        world_rail(fight_log_button());
        world_slat(fight_log_button(),1106,tactical_text(TC_LOG),tactical_log_open,true);
    } else if(fight_log_offered())button(fight_log_button(),1106,tactical_text(TC_LOG),-1,tactical_log_open,true);
    if(!tactical_log_open)return;
    SDL_FRect r=fight_log_rect();
    if(world_sheet)hud_slip(r);else hud_panel(r);
    draw_fight_log_border(r);
    text_draw(0,tactical_text(TC_LOG),r.x+12,r.y+10,GOLD);
    SDL_FRect text=fight_log_page();
    float step=text_line_height();
    int visible_rows=fight_log_visible_rows(text),total=log_rows;
    fight_log_move(0);
    fight_log_key((SDL_FRect){r.x+r.w-120,r.y+5,32,27},1107,"<",PANEL_SIGN_LEFT,fight_log_scroll<total-visible_rows);
    fight_log_key((SDL_FRect){r.x+r.w-80,r.y+5,32,27},1108,">",PANEL_SIGN_RIGHT,fight_log_scroll>0);
    fight_log_key((SDL_FRect){r.x+r.w-40,r.y+5,32,27},1106,"×",PANEL_SIGN_CROSS,true);
    int row=SDL_min(total,visible_rows)+fight_log_scroll;
    for(int i=log_count-1;i>=0 && row>0;i--) {
        const LogEntry* entry=log_entry(i);
        row-=entry->rows;
        if(row>=visible_rows)continue;
        int skip=SDL_max(0,-row),top=SDL_max(0,row),shown=SDL_min(entry->rows-skip,visible_rows-top);
        log_draw_entry(i,(SDL_FRect){text.x,text.y+top*step,text.w,shown*step+.5f},skip,top==0);
    }
}
