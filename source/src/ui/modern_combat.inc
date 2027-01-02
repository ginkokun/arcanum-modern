/* Tactical presentation. Order, PA, rolls and execution belong to the engine. */
static int64_t tactical_actor, tactical_pressed_actor, tactical_vitals;
static int64_t tactical_order[128];
static int tactical_count, tactical_page, tactical_spell_page;
static int tactical_maintained_ids[32],tactical_maintained_spells[32],tactical_maintained_count;
static bool tactical_was_active, tactical_log_open;
static bool tactical_active(void);
static ModernCombatPreview tactical_preview;
static bool tactical_has_preview;
static Uint64 tactical_preview_time;
static struct { int number; SDL_Texture* texture; float width,height; } tactical_portraits[64]; /* small for the party, large for the order of the fight */
static int tactical_portrait_count;

/* Rendering can occur inside engine transitions, before the next UI tick.
 * A turn-order snapshot must never keep a freed object alive implicitly. */
static int64_t tactical_order_actor(int index)
{
    if(index<0 || index>=tactical_count || index>=128)return OBJ_HANDLE_NULL;
    int64_t actor=tactical_order[index];
    return actor && obj_handle_is_valid(actor)?actor:OBJ_HANDLE_NULL;
}

/* Only newly introduced controls need new strings. All game names, statistics,
 * spells, costs and outcomes below come from the installed localization. */
enum {TC_END,TC_AP,TC_ROUND,TC_WAIT,TC_MOVE,TC_ATTACK,TC_BLOCKED,TC_RANGE,TC_FATIGUE,TC_BUSY,TC_LOG,TC_AFTER_MOVE,TC_MAINTAINED};
static const char* tactical_text(int id)
{
    static const char* en[]={"End turn","AP","Round","Enemy turn","Move","Attack","No path / blocked","Out of range","Fatigue","Action in progress","Combat log","After approach","Maintained spells"};
    static const char* fr[]={"Fin du tour","PA","Tour","Tour adverse","Déplacement","Attaque","Chemin bloqué","Hors de portée","Fatigue","Action en cours","Journal de combat","Après approche","Sorts maintenus"};
    return tr(fr[id],en[id]);
}

#include "modern_log.inc"

/* Turns use the panel in the middle of the bar. */
static bool combat_panel_active(void)
{
    return tactical_active();
}
bool modern_combat_panel(void) {return combat_panel_active();}

/* The history belongs to one game session. */
void modern_combat_log_reset(void)
{
    log_clear();
    tactical_log_open=false;
}

static bool combat_logged(void)
{
    return combat_turn_based_is_active() || combat_realtime_active();
}

static void tactical_log_write(int64_t attacker,int64_t target,const char* text)
{
    int64_t viewer=player_get_local_pc_obj();
    if(!viewer || !obj_handle_is_valid(viewer))return;
    char from[1024]="",to[1024]="",name[1024],line[8192];
    if(attacker && obj_handle_is_valid(attacker)){
        object_examine_display(attacker,viewer,name,sizeof(name));from_game(name,from,sizeof(from));
    }
    if(target && target!=attacker && obj_handle_is_valid(target)){
        object_examine_display(target,viewer,name,sizeof(name));from_game(name,to,sizeof(to));
    }
    snprintf(line,sizeof(line),"%s%s%s%s%s",from,*to?" -> ":"",to,*from || *to?" : ":"",text);
    log_append(LOG_ENTRY_COMBAT,"",line);
}

void modern_combat_event(int64_t attacker,int64_t target,const char* raw)
{
    if(!enabled || !combat_logged() || !raw || !*raw)return;
    char text[2048];
    from_game(raw,text,sizeof(text));
    tactical_log_write(attacker,target,text);
}

void modern_combat_log(int64_t object,const char* raw)
{
    modern_combat_event(object,OBJ_HANDLE_NULL,raw);
}

/* "Damage: 15 Health, 7 Fatigue", with the character sheet's own words. */
void modern_combat_damage(int64_t target,int health,int fatigue,int poison)
{
    if(!enabled || !combat_logged())return;
    const struct {int amount,label;} parts[]={{health,106},{fatigue,107},{poison,15}};
    char text[1024];
    int used=snprintf(text,sizeof(text),"%s:",character_text(12));
    bool any=false;
    for(int i=0;i<3 && used>0 && used<(int)sizeof(text);i++) {
        if(parts[i].amount<=0 && (i>0 || fatigue>0 || poison>0))continue;
        used+=snprintf(text+used,sizeof(text)-used,"%s %d %s",any?",":"",parts[i].amount,character_text(parts[i].label));
        any=true;
    }
    tactical_log_write(target,OBJ_HANDLE_NULL,text);
}

/* The last order the engine refused, for the panel, and whose order it was. */
static struct { int64_t actor; char text[1024]; Uint64 time; } combat_refusal;

void modern_combat_rejected(int64_t actor,int64_t target,int reason,int required)
{
    if(!enabled || !actor || !obj_handle_is_valid(actor)
        || (!combat_player_controls(actor) && actor!=modern_party_selected()))return;
    char text[1024];
    if(reason==0)snprintf(text,sizeof(text),"%s %d %s > %d %s",game_text(modern_intgame_text(15)),required,tactical_text(TC_AP),combat_action_points_get(),tactical_text(TC_AP));
    else if(reason==1)SDL_strlcpy(text,tactical_text(TC_RANGE),sizeof(text));
    else if(reason==2)SDL_strlcpy(text,tactical_text(TC_BLOCKED),sizeof(text));
    else {
        mes_file_handle_t file;
        if(!mes_load("mes\\skill_ui.mes",&file))return;
        MesFileEntry entry={.num=501};mes_get_msg(file,&entry);from_game(entry.str,text,sizeof(text));mes_unload(file);
    }
    static int64_t last_actor;
    static char last_text[1024];
    static Uint64 last_time;
    Uint64 now=SDL_GetTicks();
    if(last_actor==actor && !strcmp(last_text,text) && now-last_time<750)return;
    last_actor=actor;last_time=now;SDL_strlcpy(last_text,text,sizeof(last_text));
    if(combat_panel_active()){SDL_strlcpy(combat_refusal.text,text,sizeof(combat_refusal.text));combat_refusal.actor=actor;combat_refusal.time=now;}
    else {SDL_strlcpy(message_text,text,sizeof(message_text));message_time=now;}
    char name[1024],from[1024],to[1024]="",line[4096];
    object_examine_display(actor,player_get_local_pc_obj(),name,sizeof(name));from_game(name,from,sizeof(from));
    if(target && obj_handle_is_valid(target)){object_examine_display(target,player_get_local_pc_obj(),name,sizeof(name));from_game(name,to,sizeof(to));}
    snprintf(line,sizeof(line),"%s%s%s : %s",from,*to?" -> ":"",to,text);
    if(combat_logged())log_append(LOG_ENTRY_COMBAT,"",line);
}

#include "modern_fight_log.inc"

static void tactical_portraits_clear(void)
{
    for(int i=0;i<tactical_portrait_count;i++)SDL_DestroyTexture(tactical_portraits[i].texture);
    tactical_portrait_count=0;
}
/* A picture that fills its frame: what is too much of it stays outside. The sign of a creature
 * has to be told by its outline, so it loses no more than an eighth of its width or height and
 * may leave a dark stripe above and below. */
static void covered_texture(SDL_Texture* texture,float width,float height,SDL_FRect rect,bool sign)
{
    if(!texture || width<=0 || height<=0)return;
    float across=rect.w/width,down=rect.h/height,scale=fmaxf(across,down);
    if(sign)scale=fminf(scale,fminf(across,down)*8/7);
    SDL_FRect src={0,0,fminf(width,rect.w/scale),fminf(height,rect.h/scale)};
    src.x=(width-src.w)/2;src.y=(height-src.h)/2;
    SDL_FRect dst={rect.x+(rect.w-src.w*scale)/2,rect.y+(rect.h-src.h*scale)/2,src.w*scale,src.h*scale};
    SDL_RenderTexture(renderer,texture,&src,&dst);
}
static bool tactical_portrait_fills;
static void tactical_portrait(int64_t actor,SDL_FRect rect)
{
    int64_t viewer=player_get_local_pc_obj();
    if(!actor || !obj_handle_is_valid(actor) || !viewer || !obj_handle_is_valid(viewer))return;
    int number=-1;bool portrait=intgame_examine_portrait(viewer,actor,&number);
    if(!portrait){
        tig_art_id_t id;ArtTexture* art;
        if(tactical_portrait_fills && tig_art_interface_id_create(number,0,0,0,&id)==TIG_OK && (art=art_get(id)))
            covered_texture(art->texture,art->width,art->height,rect,true);
        else draw_art(number,rect,true);
        return;
    }
    /* Faces are square, 64 or 128 pixels wide. A frame that is filled shows a part of the large one. */
    int key=number*2+tactical_portrait_fills;
    int i=0;while(i<tactical_portrait_count && tactical_portraits[i].number!=key)i++;
    if(i==tactical_portrait_count && i<(int)SDL_arraysize(tactical_portraits)){
        tactical_portrait_count++;tactical_portraits[i].number=key;tactical_portraits[i].texture=NULL;
        char path[260];portrait_path(number,path,sizeof(path),tactical_portrait_fills?128:64);TigVideoBuffer* buffer=NULL;
        bool loaded=*path && tig_video_buffer_load_from_bmp(path,&buffer,1)==TIG_OK;
        if(!loaded && tactical_portrait_fills){
            portrait_path(number,path,sizeof(path),64);
            loaded=*path && tig_video_buffer_load_from_bmp(path,&buffer,1)==TIG_OK;
        }
        if(loaded){
            tactical_portraits[i].texture=texture_from_buffer(buffer,&tactical_portraits[i].width,&tactical_portraits[i].height);
            tig_video_buffer_destroy(buffer);
        }
    }
    if(i>=(int)SDL_arraysize(tactical_portraits))return;
    if(tactical_portrait_fills)covered_texture(tactical_portraits[i].texture,tactical_portraits[i].width,tactical_portraits[i].height,rect,false);
    else fitted_texture(tactical_portraits[i].texture,tactical_portraits[i].width,tactical_portraits[i].height,rect);
}
/* The face in a frame that is higher than wide. */
static void tactical_portrait_framed(int64_t actor,SDL_FRect rect)
{
    tactical_portrait_fills=true;
    tactical_portrait(actor,rect);
    tactical_portrait_fills=false;
}

static bool tactical_active(void) {return combat_tactical_enabled() && combat_turn_based_is_active();}
static struct {
    bool moving;
    int64_t target, x, y, dx, dy;
    Uint64 started, unlock;
    Uint32 buttons;
    bool keys[SDL_SCANCODE_COUNT];
} tactical_camera;

bool modern_combat_input_blocked(void)
{
    if(!enabled || !tactical_active() || mainmenu_ui_is_active())return false;
    int64_t actor=combat_turn_based_whos_turn_get();
    return (actor!=tactical_actor && combat_player_controls(actor))
        || tactical_camera.moving || SDL_GetTicks()<tactical_camera.unlock;
}

static void tactical_camera_focus(int64_t actor,bool notify)
{
    if(!actor || !obj_handle_is_valid(actor))return;
    tactical_camera.target=actor;
    location_origin_get(&tactical_camera.x,&tactical_camera.y);
    location_calc_dist_from_screen_center(obj_field_int64_get(actor,OBJ_F_LOCATION),&tactical_camera.dx,&tactical_camera.dy);
    tactical_camera.started=SDL_GetTicks();
    tactical_camera.moving=true;
    tactical_camera.unlock=0;
    tactical_camera.buttons|=SDL_GetMouseState(NULL,NULL);
    const bool* keys=SDL_GetKeyboardState(NULL);
    for(int key=1;key<SDL_SCANCODE_COUNT;key++)
        if(key!=SDL_SCANCODE_ESCAPE && keys[key])tactical_camera.keys[key]=true;
    scroll_stop();
    for(int button=TIG_MOUSE_BUTTON_LEFT;button<=TIG_MOUSE_BUTTON_MIDDLE;button++)tig_mouse_cancel_button(button);
    pending_action=pressed_action=-1;click_captured=false;tactical_has_preview=false;
    if(notify){
        tig_sound_handle_t sound=gsound_play_sfx(SND_INTERFACE_BUTTON_LOW_RELEASE,1);
        if(sound!=TIG_SOUND_HANDLE_INVALID)tig_sound_set_volume(sound,tig_sound_get_volume(sound)/3);
    }
}

static void tactical_camera_tick(void)
{
    if(!tactical_camera.moving || mainmenu_ui_is_active())return;
    if(!obj_handle_is_valid(tactical_camera.target)){
        tactical_camera.moving=false;tactical_camera.unlock=0;return;
    }
    Uint64 elapsed=SDL_GetTicks()-tactical_camera.started;
    double t=elapsed>=250?1.0:elapsed/250.0;
    double eased=t*t*(3.0-2.0*t);
    int64_t x,y;location_origin_get(&x,&y);
    location_origin_scroll(tactical_camera.x+(int64_t)llround(tactical_camera.dx*eased)-x,
        tactical_camera.y+(int64_t)llround(tactical_camera.dy*eased)-y);
    iso_invalidate_rect(NULL);
    if(elapsed>=250){
        location_origin_set(obj_field_int64_get(tactical_camera.target,OBJ_F_LOCATION));
        tactical_camera.moving=false;
        tactical_camera.unlock=SDL_GetTicks()+500;
    }
}

static bool tactical_camera_event(SDL_Event* event)
{
    if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP){
        int key=event->key.scancode;
        if(key>SDL_SCANCODE_UNKNOWN && key<SDL_SCANCODE_COUNT && tactical_camera.keys[key]){
            if(event->type==SDL_EVENT_KEY_UP)tactical_camera.keys[key]=false;
            return true;
        }
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_UP && (tactical_camera.buttons&SDL_BUTTON_MASK(event->button.button))){
        tactical_camera.buttons&=~SDL_BUTTON_MASK(event->button.button);
        return true;
    }
    if(asking_world || !modern_combat_input_blocked())return false;
    if((event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP)
        && (key_is(KB_MODE,event->key.scancode,event->key.mod)
            || key_is(KB_HUD,event->key.scancode,event->key.mod)))return false;
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP){
        int w,h;SDL_GetWindowSize(window,&w,&h);
        if(w>0 && h>0 && hit(event->button.x*canvas_w/w,event->button.y*canvas_h/h)==1112)return false;
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN){
        tactical_camera.buttons|=SDL_BUTTON_MASK(event->button.button);
        return true;
    }
    if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP){
        int key=event->key.scancode;
        if(key==SDL_SCANCODE_ESCAPE)return false;
        if(event->type==SDL_EVENT_KEY_DOWN && key>SDL_SCANCODE_UNKNOWN && key<SDL_SCANCODE_COUNT)tactical_camera.keys[key]=true;
        return true;
    }
    return event->type==SDL_EVENT_MOUSE_BUTTON_UP || event->type==SDL_EVENT_MOUSE_WHEEL;
}

/* As long as its fighters, and as wide on the last page as on the others. The painted board
 * has one length. */
static SDL_FRect tactical_order_frame(void)
{
    return (SDL_FRect){(canvas_w-930)/2,10,world_sheet?930:150+SDL_clamp(tactical_count,1,10)*78,66};
}
static bool combat_points_region(float x,float y);
static bool tactical_region(float x,float y)
{
    if(hud_hidden)return false;
    return maintained_region(x,y) || party_region(x,y) || inside(tactical_order_frame(),x,y) || combat_points_region(x,y)
        || inside(bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT),x,y)
        || fight_log_region(x,y);
}
/* The buttons are listed again while a frame is drawn: whose portrait is aimed
 * at is settled before that. */
static int64_t tactical_aimed;
static void combat_aim_clear(void);
static int64_t combat_panel_held(void);
static bool tactical_preview_over_hud(void)
{
    if(gamepad.active && modern_gamepad_pointer_parked())return false; /* Nothing is pointed at. */
    /* A stick click locks the target independently of the last cursor position. */
    return hud_region(mouse_x,mouse_y) && !pad_target_locked() && !modern_combat_subject() && !combat_panel_held() && !tactical_aimed;
}
static void tactical_tick(void)
{
    bool active=tactical_active();
    fight_log_drag_tick();
    if(!active){
        tactical_camera.moving=false;tactical_camera.unlock=0;
        if(tactical_was_active){tactical_portraits_clear();tactical_actor=0;tactical_has_preview=false;}
        tactical_count=0;tactical_pressed_actor=0;tactical_vitals=0;
        memset(tactical_order,0,sizeof(tactical_order));
        portrait_target_reset();combat_aim_clear();combat_refusal.text[0]=0;
        tactical_aimed=OBJ_HANDLE_NULL;hit_hint_visible=false;combat_aim_rect=(SDL_FRect){0};
        tactical_was_active=false;return;
    }
    enabled=true;
    combat_companion_ai_sync();
    modern_combat_sync();
    int64_t actor=combat_turn_based_whos_turn_get();
    tactical_vitals=modern_party_vitals_actor(tactical_vitals,actor);
    if(!tactical_was_active){tactical_page=0;}
    tactical_count=combat_turn_order(tactical_order,128);
    if(actor!=tactical_actor){
        tactical_camera.moving=false;tactical_camera.unlock=0;
        tactical_actor=actor;tactical_preview_time=0;tactical_has_preview=false;
        if(combat_refusal.actor!=actor)combat_refusal.text[0]=0; /* It is over with the turn. */
        selector=0;tactical_spell_page=0;
        if(!mainmenu_ui_is_active() && inven_ui_is_created())inven_ui_destroy();
        pending_action=-1;pressed_action=-1;button_count=0;
        if(!mainmenu_ui_is_active() && (intgame_mode_get()==INTGAME_MODE_SPELL || intgame_mode_get()==INTGAME_MODE_SKILL || intgame_mode_get()==INTGAME_MODE_ITEM))intgame_mode_set(INTGAME_MODE_MAIN);
        for(int i=0;i<tactical_count;i++)if(tactical_order[i]==actor)tactical_page=i/10;
        if(actor && combat_player_controls(actor) && !mainmenu_ui_is_active())tactical_camera_focus(actor,true);
    }
    tactical_was_active=true;
    tactical_camera_tick();
    portrait_target_tick();
    tactical_aimed=party_aimed();
    if(SDL_GetTicks()-tactical_preview_time>=80){
        tactical_preview_time=SDL_GetTicks();
        tactical_has_preview=!modern_combat_input_blocked() && !native_panel() && !native_menu() && !tactical_preview_over_hud()
            && (tactical_aimed?modern_combat_preview_at(&tactical_preview,0,0,tactical_aimed)
                :combat_panel_held()?modern_combat_preview_at(&tactical_preview,0,0,combat_panel_held())
                :gamepad.active?pad_combat_preview(&tactical_preview):portrait_target_preview(&tactical_preview));
    }
}
static SDL_FPoint tactical_point(int64_t loc)
{
    int64_t x,y;location_xy(loc,&x,&y);
    return (SDL_FPoint){(x+40)*canvas_w/hrp_iso_window_width_get(),(y+20)*canvas_h/hrp_iso_window_height_get()};
}
/* The name of the fighter whose seat is under the pointer. It goes below the board of the
 * maintained spells when that lies under the seat. With a controller the hints of its
 * buttons begin there, so the name goes beside the board: between the party and the board,
 * or between the board and the edge of the screen, in two lines if need be. It never lies
 * over the party. */
static char tactical_named[1024];
static SDL_FRect tactical_named_seat;
static SDL_FRect maintained_rect;
static SDL_FRect party_player_rect(void);

static float tactical_name_half(void)
{
    return fminf(270,text_measure(0,tactical_named)/2+14.2f);
}

static float tactical_name_center(void)
{
    SDL_FRect party=party_player_rect();
    float center=tactical_named_seat.x+tactical_named_seat.w/2,half=tactical_name_half();
    return fmaxf(fminf(center,canvas_w-11-half),party.x+party.w+11+half);
}

static bool tactical_name_meets_spells(void)
{
    float center=tactical_name_center(),half=tactical_name_half();
    return *tactical_named && maintained_rect.w>0 && center+half>maintained_rect.x-4
        && center-half<maintained_rect.x+maintained_rect.w+4;
}

static void draw_tactical_name(void)
{
    if(!*tactical_named)return;
    SDL_FRect anchor=tactical_named_seat;
    float center=tactical_name_center(),most=540;
    if(tactical_name_meets_spells()) {
        if(!gamepad.active)anchor=maintained_rect;
        else {
            SDL_FRect party=party_player_rect();
            bool left=center<canvas_w/2;
            float from=left?party.x+party.w+8:maintained_rect.x+maintained_rect.w+8;
            float to=left?maintained_rect.x-8:hud_tip_right(anchor.y+anchor.h+6,2*text_line_height()+5);
            ButtonTextLayout name=button_text_layout(0,tactical_named,fmaxf(80,fminf(most,to-from)-28.4f),2*text_line_height());
            float wide=ceilf(fmaxf(name.ink[0].w,name.ink[1].w));
            most=wide+24;
            center=left?to-wide/2-14.2f:from+wide/2+14.2f;
        }
    }
    hud_control_hint(tactical_named,anchor,center,most);
}

static void draw_combat_cost(const ModernCombatPreview* p);
static bool combat_refused(void);
/* What an order really costs, for the cells, the text and the route alike. */
typedef struct CombatSpending {
    int left, taken, missing;
    int steps; /* tiles of the route that will be walked */
    bool none; /* nothing will be spent */
} CombatSpending;

/* An attack or a spell that cannot be paid is refused as a whole. A walk, and the way to a thing, is
 * paid tile by tile, and who cannot pay for the next tile stops and keeps the rest. Who has reached
 * the thing and cannot pay for it loses what was left. Whether fatigue pays for one tile more is
 * asked of the engine: it does so for the player's own character only, and only for the last point.
 * Getting up is paid before all this. The engine asks for the price of an attack or a spell without
 * it, so that one may get up and find that the rest does not suffice.
 * Not foretold: running until one is exhausted. */
static CombatSpending combat_spending(const ModernCombatPreview* p,bool refused)
{
    int points=combat_action_points_get(),route=SDL_max(0,p->count-1),standing=SDL_max(0,points-p->rise);
    CombatSpending result={points,0,0,0,true};
    if(refused || p->cost<=0)return result;
    result.missing=SDL_max(0,p->cost-points);
    if(p->cost<=points || p->affordable) {
        result.steps=route;
        result.left=SDL_max(0,points-p->cost);
    } else if(p->kind==0 || p->kind==3) {
        int steps=p->step_cost>0?SDL_min(route,standing/p->step_cost):0;
        result.left=standing-steps*p->step_cost;
        if(steps<route && result.left>0 && combat_plan_affordable(p->actor,steps+1,p->step_cost,p->rise,NULL)){steps++;result.left=0;}
        if(p->kind==3 && steps==route)result.left=0;
        result.steps=steps;
    } else if(p->rise && combat_plan_affordable(p->actor,route,p->step_cost,p->cost-p->rise-route*p->step_cost,NULL)) {
        result.left=p->kind==1?standing:0; /* a spell is not asked for again */
    } else return result;
    result.none=false;
    result.taken=points-result.left;
    return result;
}

static void draw_tactical_preview(void)
{
    draw_portrait_target();
    tactical_quote_rect=(SDL_FRect){0};
    if(!tactical_has_preview || native_panel() || tactical_preview_over_hud())return;
    ModernCombatPreview* p=&tactical_preview;
    if(!p->actor || !obj_handle_is_valid(p->actor) || p->actor!=combat_input_actor())return;
    SDL_Color green={129,212,153,220},red={236,128,95,220};
    int steps=combat_spending(p,combat_refused()).steps;
    for(int i=1;i<p->count;i++){
        SDL_FPoint a=tactical_point(p->path[i-1]),b=tactical_point(p->path[i]);
        SDL_Color c=i<=steps?green:red;
        SDL_SetRenderDrawColor(renderer,c.r,c.g,c.b,c.a);
        SDL_RenderLine(renderer,a.x,a.y,b.x,b.y);ellipse(b.x,b.y,3,2,c);
    }
    if(p->radius>0 && p->radius<100){
        SDL_FPoint last={0};
        /* Arcanum's range metric is tile distance, not a D&D circle. */
        int64_t cx=location_get_x(p->location),cy=location_get_y(p->location);
        int radius=p->radius;
        for(int i=0;i<=4;i++){
            int dx[]={-1,1,1,-1,-1},dy[]={-1,-1,1,1,-1};
            SDL_FPoint pt=tactical_point(location_make(cx+dx[i]*radius,cy+dy[i]*radius));
            SDL_SetRenderDrawColor(renderer,210,178,105,190);
            if(i)SDL_RenderLine(renderer,last.x,last.y,pt.x,pt.y);last=pt;
        }
    }
    draw_combat_cost(p);
}
static void tactical_button(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    button(r,action,"",-1,selected,available);
    if(!control_symbol(r,label,available,selected || (available && inside(r,mouse_x,mouse_y))))
        button_label(BUTTON_FONT,label,(SDL_FRect){r.x+3.5f,r.y+3,r.w-7,r.h-6},
            true,menu_control_color(r,selected,available));
}

/* A key of the fight on the bottom panel. */
static void combat_key(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    if(world_sheet)world_slat(r,action,label,selected,available);
    else tactical_button(r,action,label,selected,available);
}

#include "modern_combat_controls.inc"

typedef struct CombatRow {
    SDL_FRect allies, mode, end;
    bool end_key; /* the End turn button has room for its key */
} CombatRow;

static const char* combat_allies_text(bool automatic)
{
    return automatic ? tr("Alliés : IA", "Allies: AI") : tr("Alliés : vous", "Allies: you");
}

enum { TACTICAL_BOTTOM_CONTROL_HEIGHT=30 };

/* The three buttons share the row by the width of their words, which differ a
 * lot between languages. Both states of a button count, so that a click does
 * not move the row, and Turn-Based stays where Real Time was. */
static CombatRow combat_row(SDL_FRect content)
{
    const float gap = 3, inset = 7, height = TACTICAL_BOTTOM_CONTROL_HEIGHT;
    float text[3], total = 0, room = content.w - 2 * gap - 3 * inset - 0.5f;
    char end[160];
    text[0] = fmaxf(button_text_bounds(BUTTON_FONT, combat_allies_text(true)).w, button_text_bounds(BUTTON_FONT, combat_allies_text(false)).w);
    text[1] = button_text_bounds(BUTTON_FONT, combat_mode_text(0)).w;
    text[1] = fmaxf(text[1], button_text_bounds(BUTTON_FONT, combat_mode_text(1)).w);
    snprintf(end, sizeof(end), "%s [%s]", tactical_text(TC_END), key_name(KB_END));
    text[2] = button_text_bounds(BUTTON_FONT, end).w;
    for (int i = 0; i < 3; i++)
        total += text[i];
    CombatRow row = { .end_key = total <= room };
    if (!row.end_key) {
        total -= text[2];
        text[2] = button_text_bounds(BUTTON_FONT, tactical_text(TC_END)).w;
        total += text[2];
    }
    if (total > room) {
        /* Shorten the longest words only; the short ones stay whole. */
        float limit = room / 3;
        for (int pass = 0; pass < 3; pass++) {
            float left = room;
            int wide = 0;
            for (int i = 0; i < 3; i++) {
                if (text[i] > limit)
                    wide++;
                else
                    left -= text[i];
            }
            if (wide) limit = left / wide;
        }
        for (int i = 0; i < 3; i++)
            text[i] = fminf(text[i], limit);
        total = room;
    }
    float x = content.x, spare = (room + 0.5f - total) / 3; /* never lose a letter to rounding */
    if (world_sheet) content.h -= 2; /* the rail lies within the dark screen */
    SDL_FRect* slots[] = { &row.allies, &row.mode, &row.end };
    for (int i = 0; i < 3; i++) {
        float width = text[i] + inset + spare;
        *slots[i] = (SDL_FRect) { x, content.y + content.h - height, width, height };
        x += width + gap;
    }
    return row;
}

static void draw_combat_mode_button(SDL_FRect content, bool turn_based)
{
    SDL_FRect slot = combat_row(content).mode;
    if (world_sheet && !turn_based) world_rail(slot);
    combat_key(slot, 1112, combat_mode_text(turn_based ? 0 : 1), false,
        !tig_net_is_active() && intgame_mode_get() != INTGAME_MODE_DIALOG);
}

/* Up to five fighters have room for their whole names. */
static bool tactical_order_wide(void)
{
    return world_sheet && tactical_count<=5;
}

static SDL_FRect tactical_order_rect(int column)
{
    if(tactical_order_wide())return (SDL_FRect){(canvas_w-930)/2+118+column*154.2f,16,150,53};
    return (SDL_FRect){(canvas_w-930)/2+118+column*78,16,74,53};
}

#include "modern_combat_panel.inc"
#include "modern_combat_scale.inc"
#include "modern_combat_target.inc"

/* Drawn after the maintained spells, which start just below this bar. */
static void draw_tactical_order_hint(void)
{
    if(world_sheet){draw_tactical_name();return;}
    if(modern_gamepad_pointer_parked())return;
    for(int j=0;j<10;j++){
        SDL_FRect rect=tactical_order_rect(j);
        int64_t obj=tactical_order_actor(tactical_page*10+j);
        if(!obj || !inside(rect,mouse_x,mouse_y) || obj==modern_portrait_target())continue; /* The panel describes targets. */
        char name[1024];object_examine_display(obj,player_get_local_pc_obj(),name,sizeof(name));
        hud_control_hint(game_text(name),rect,rect.x+rect.w/2,540);
    }
}

/* The turn bar has a fixed size: larger reading text keeps the normal size here. */
static void draw_tactical_order_name(const char* name,float x,float y,float width,SDL_Color color)
{
    float scale=fminf(1,100.0f/text_scale),sx,sy;SDL_GetRenderScale(renderer,&sx,&sy);
    SDL_SetRenderScale(renderer,sx*scale,sy*scale);
    text_compact(name,x/scale,y/scale,width/scale,false,color);
    SDL_SetRenderScale(renderer,sx,sy);
}

/* Centre the visible glyphs and keep the round number on the same line. */
static void draw_tactical_round(SDL_FRect frame,const char* label)
{
    fill(frame,(SDL_Color){18,12,8,255});
    outline(frame,MUTED);
    SDL_FRect ink=button_text_bounds(0,label);
    if(ink.w<=0 || ink.h<=0)return;
    float scale=fminf(1,fminf((frame.w-6)/ink.w,(frame.h-6)/ink.h));
    text_draw_scaled(0,label,frame.x+(frame.w-ink.w*scale)/2-ink.x*scale,
        frame.y+(frame.h-ink.h*scale)/2-ink.y*scale,(SDL_Color){247,230,194,255},scale);
}

static void draw_tactical_hud(void)
{
    float tx=tactical_order_frame().x;if(!world_sheet)hud_frame(tactical_order_frame(),false);
    char round[40];snprintf(round,sizeof(round),"%s %d",tactical_text(TC_ROUND),combat_turn_based_turn_get());
    bool before=tactical_page>0,more=(tactical_page+1)*10<tactical_count;
    tactical_named[0]=0;
    if(world_sheet) {
        world_order(tx,round);
        world_key_sign(PANEL_SIGN_LEFT,18.5f,(SDL_FRect){tx+30.5f,43,33.2f,27.3f},(SDL_FRect){tx+30.5f,43,33.2f,27.3f},1101,before);
        world_key_sign(PANEL_SIGN_RIGHT,18.5f,(SDL_FRect){tx+70.5f,43,33.2f,27.3f},(SDL_FRect){tx+70.5f,43,33.2f,27.3f},1102,more);
    } else {
        draw_tactical_round((SDL_FRect){tx+29,18,77,22},round);
        button((SDL_FRect){tx+31,43,31,25},1101,"<",-1,false,before);
        button((SDL_FRect){tx+71,43,31,25},1102,">",-1,false,more);
    }
    int64_t target=modern_portrait_target();
    if(!target)target=pad_locked_portrait();
    for(int j=0;j<10;j++){
        int i=tactical_page*10+j;if(i>=tactical_count)break;
        int64_t obj=tactical_order_actor(i);if(!obj)continue;
        SDL_FRect rect=tactical_order_rect(j);float x=rect.x;bool selected=obj==tactical_actor;
        char name[1024];object_examine_display(obj,player_get_local_pc_obj(),name,sizeof(name));
        int hp=object_hp_max(obj);
        if(world_sheet) {
            world_seat(rect,1200+i,selected);
            tactical_portrait_framed(obj,world_seat_eye(rect));
            world_seat_name(rect,game_text(name),selected);
            world_seat_health(rect,hp>0?(float)object_hp_current(obj)/hp:0,
                player_is_local_pc_obj(obj) || player_is_local_pc_obj(critter_pc_leader_get(obj)));
            world_seat_light(rect,combat_shared_turn_available(obj),obj==target);
            /* The panel describes targets. */
            if(!modern_gamepad_pointer_parked() && obj!=modern_portrait_target() && inside(rect,mouse_x,mouse_y)) {
                SDL_strlcpy(tactical_named,game_text(name),sizeof(tactical_named));
                tactical_named_seat=rect;
            }
            continue;
        }
        button(rect,1200+i,"",-1,selected,true);
        if(obj==target){
            outline(rect,(SDL_Color){228,32,24,255});
            outline((SDL_FRect){rect.x+1,rect.y+1,rect.w-2,rect.h-2},(SDL_Color){228,32,24,255});
        }
        if(combat_shared_turn_available(obj))fill((SDL_FRect){x+2,70,70,3},GOLD);
        tactical_portrait(obj,(SDL_FRect){x+4,19,31,40});
        draw_tactical_order_name(game_text(name),x+38,20,32,menu_control_color(rect,selected,true));
        float fraction=hp>0?(float)object_hp_current(obj)/hp:0;
        fill((SDL_FRect){x+38,49,30*fmaxf(0,fminf(1,fraction)),4},(player_is_local_pc_obj(obj) || player_is_local_pc_obj(critter_pc_leader_get(obj)))?(SDL_Color){107,176,116,255}:(SDL_Color){190,74,57,255});
    }
    int64_t actor=tactical_actor;if(!actor || !obj_handle_is_valid(actor))return;
    draw_bottom_bar(actor,combat_input_ready(actor),true,tactical_vitals);
    if(*message_text && SDL_GetTicks()-message_time<8000){
        hud_control_hint(message_text,bottom_bar_rect(0,0,0,0),canvas_w/2,940);
    }
}

typedef struct SelectorSpell { int spell; int64_t item,actor; } SelectorSpell;
static SelectorSpell selector_spells[10];
static int selector_spell_count,selector_spell_pages=1;

static bool selector_item_spell_valid(int64_t actor,int64_t item,int spell)
{
    int64_t owner;
    if(!item || !obj_handle_is_valid(item) || !item_parent(item,&owner) || owner!=actor
        || obj_field_int32_get(item,OBJ_F_ITEM_SPELL_MANA_STORE)==0
        || !item_is_identified(item) || item_magic_tech_complexity(item)<=0
        || spell<0 || spell==10000 || magictech_is_tech(spell) || sub_45A030(spell))return false;
    for(int slot=0;slot<5;slot++)if(mt_item_spell(item,slot)==spell)return true;
    return false;
}
static bool selector_item_binding(int action,int64_t* item,int* spell)
{
    if(selector!=1 || action<1540 || action>=1540+selector_spell_count)return false;
    SelectorSpell entry=selector_spells[action-1540];
    if(entry.actor!=combat_input_actor() || !selector_item_spell_valid(entry.actor,entry.item,entry.spell))return false;
    *item=entry.item;*spell=entry.spell;return true;
}
static void selector_spell_append(int64_t actor,int spell,int64_t item,int* count)
{
    int index=(*count)++-tactical_spell_page*10;
    if(index>=0 && index<10)selector_spells[index]=(SelectorSpell){spell,item,actor};
}
static void selector_spells_collect(int64_t actor)
{
    int count=0;
    memset(selector_spells,0,sizeof(selector_spells));
    for(int spell=0;spell<SPELL_COUNT;spell++)if(spell_is_known(actor,spell))
        selector_spell_append(actor,spell,0,&count);
    int64_t* items=NULL;int total=item_list_get(actor,&items);
    for(int i=0;i<total;i++)for(int slot=0;slot<5;slot++) {
        int spell=mt_item_spell(items[i],slot);
        if(selector_item_spell_valid(actor,items[i],spell))
            selector_spell_append(actor,spell,items[i],&count);
    }
    item_list_free(items);
    selector_spell_pages=(count+9)/10;if(selector_spell_pages<1)selector_spell_pages=1;
    if(tactical_spell_page>=selector_spell_pages) {
        tactical_spell_page=selector_spell_pages-1;selector_spells_collect(actor);return;
    }
    selector_spell_count=count-tactical_spell_page*10;
    if(selector_spell_count>10)selector_spell_count=10;
}
static bool selector_spell_ap(int64_t actor)
{
    return !combat_turn_based_is_active() || combat_action_points_get()>=4
        || (combat_action_points_get()>0 && player_is_local_pc_obj(actor) && critter_fatigue_current(actor)>1);
}
static bool selector_spell_action(int action)
{
    if(selector!=1)return false;
    if(action==1110){if(tactical_spell_page>0)tactical_spell_page--;return true;}
    if(action==1111){if(tactical_spell_page+1<selector_spell_pages)tactical_spell_page++;return true;}
    bool learned=action>=1400 && action<1400+SPELL_COUNT;
    bool item=action>=1540 && action<1550;
    bool maintained=action>=1500 && action<1532;
    if(!learned && !item && !maintained)return false;
    int64_t actor=combat_input_actor();
    if(combat_turn_based_is_active() && !combat_input_ready(actor))return true;
    if(maintained){int i=action-1500;if(i<tactical_maintained_count)modern_spell_stop(actor,tactical_maintained_ids[i]);return true;}
    if(!selector_spell_ap(actor))return true;
    if(item) {
        SelectorSpell entry=selector_spells[action-1540];
        if(entry.actor==actor && selector_item_spell_valid(actor,entry.item,entry.spell)) {
            selector=0;modern_item_spell_activate(actor,entry.item,entry.spell);
        }
    } else {
        int spell=action-1400,cost;
        if(modern_spell_resources(actor,spell,&cost)){selector=0;spell_ui_activate(actor,spell);}
    }
    return true;
}

static bool tactical_action(int action)
{
    if(selector_spell_action(action))return true;
    if(action==1106){tactical_log_open=!tactical_log_open;return true;}
    if(action==1107){fight_log_move(4);return true;}
    if(action==1108){fight_log_move(-4);return true;}
    if(!tactical_active())return false;
    if(action>=COMBAT_AIM_ACTION && action<COMBAT_AIM_ACTION+4){combat_aim_set(combat_panel_held(),action-COMBAT_AIM_ACTION);return true;}
    if(action==1109){
        selector=0;tactical_has_preview=false;
        if(intgame_mode_get()==INTGAME_MODE_SPELL)spell_ui_cancel();
        else if(intgame_mode_get()==INTGAME_MODE_SKILL || intgame_mode_get()==INTGAME_MODE_ITEM)intgame_mode_set(INTGAME_MODE_MAIN);
        combat_companion_ai_set(!combat_companion_ai_get());return true;
    }
    if(action==1101){if(tactical_page>0)tactical_page--;return true;}
    if(action==1102){if((tactical_page+1)*10<tactical_count)tactical_page++;return true;}
    if(action>=1200 && action<1328){
        int64_t obj=tactical_order_actor(action-1200);
        if(obj && !portrait_target_click(obj) && !combat_shared_turn_select(obj))tactical_camera_focus(obj,false);
        return true;
    }
    bool command=action==5 || action==6 || action==950 || action==951 || action==952
        || (action>=300 && action<310) || (action>=870 && action<884)
        || (action>=1100 && action<=1105) || (action>=1400 && action<1480) || (action>=1500 && action<1532);
    if(!command)return false;
    int64_t actor=combat_input_actor();
    if(!combat_input_ready(actor) || actor!=tactical_actor)return true;
    if(action>=1400 && action<1480){
        int spell=action-1400,cost;
        bool ap=combat_action_points_get()>=4 || (combat_action_points_get()>0 && player_is_local_pc_obj(actor) && critter_fatigue_current(actor)>1);
        if(ap && modern_spell_resources(actor,spell,&cost)) {selector=0;spell_ui_activate(actor,spell);}return true;
    }
    if(action>=1500 && action<1532){int i=action-1500;if(i<tactical_maintained_count)modern_spell_stop(actor,tactical_maintained_ids[i]);return true;}
    if(action==1100){if(actor==tactical_pressed_actor)combat_input_end_turn(actor);return true;}
    if(action==1103){
        if(actor!=tactical_pressed_actor || intgame_mode_get()==INTGAME_MODE_DIALOG)return true;
        /* Use the combat shortcut's party-wide threat checks. It already logs companion exits. */
        modern_intgame_action(7);
        if(player_is_local_pc_obj(actor))combat_log_control(actor,combat_input_actor(),
            combat_turn_based_is_active()?"icon_exit_rejected":"icon_exit");
        return true;
    }
    if(action==1104){inven_ui_open(actor,OBJ_HANDLE_NULL,INVEN_UI_MODE_INVENTORY);return true;}
    if(action==1105){charedit_open(actor,CHAREDIT_MODE_PASSIVE);return true;}
    return false;
}

/* What a spell costs, the thing it comes from, or why it cannot be cast now. */
static bool selector_spell_price(int64_t actor,SelectorSpell entry,bool ready,bool ap,char* price,size_t size)
{
    int cost=0;
    bool resources=entry.item || modern_spell_resources(actor,entry.spell,&cost);
    if(!ready || !ap || !resources) {
        SDL_strlcpy(price,!ready?tactical_text(TC_BUSY):!ap?tr("PA insuffisants","Insufficient AP"):tr("Fatigue insuffisante","Insufficient fatigue"),size);
        return false;
    }
    if(entry.item){char name[1024];object_examine(entry.item,actor,name);SDL_strlcpy(price,game_text(name),size);}
    else if(combat_turn_based_is_active())snprintf(price,size,"4 %s  ·  %s %d",tactical_text(TC_AP),game_text(modern_intgame_text(44)),cost);
    else snprintf(price,size,"%s %d",game_text(modern_intgame_text(44)),cost);
    return true;
}

#include "modern_spell_window.inc"

static void draw_tactical_spells(void)
{
    int64_t actor=combat_input_actor();selector_spells_collect(actor);
    int pages=selector_spell_pages,visible=selector_spell_count;
    int rows=(visible+1)/2;
    tactical_maintained_count=modern_maintained_spells(actor,tactical_maintained_ids,tactical_maintained_spells,32);
    bool ready=!combat_turn_based_is_active() || combat_input_ready(actor);
    bool ap=selector_spell_ap(actor);
    if(game_fittings_sheet){draw_spell_window(actor,ready,ap);return;}
    float width=850,height=257+fmaxf(1,rows)*78+(tactical_maintained_count?85:0);
    float x=(canvas_w-width)/2,y=(canvas_h-height)/2;
    frame((SDL_FRect){x,y,width,height});
    binding_dock=(SDL_FRect){x+115,y+height-125,620,48};
    centered(2,game_text(modern_intgame_text(1000)),canvas_w/2,y+20,GOLD);
    text_compact(actor_name(actor),x+25,y+55,width-50,true,MUTED);
    for(int i=0;i<visible;i++){
        SelectorSpell entry=selector_spells[i];int spell=entry.spell;
        char price[1024];
        bool available=selector_spell_price(actor,entry,ready,ap,price,sizeof(price));
        SDL_FRect r={x+25+(i%2)*400,y+91+(i/2)*78,390,69};
        button(r,entry.item?1540+i:1400+spell,"",-1,false,available);
        draw_art(spell_icon(spell),(SDL_FRect){r.x+8,r.y+10,44,44},true);
        text_compact(game_text(spell_name(spell)),r.x+62,r.y+10,r.w-72,false,menu_control_color(r,false,available));
        text_compact(price,r.x+62,r.y+39,r.w-72,false,available?GOLD:(SDL_Color){210,134,103,255});
    }
    if(!visible)centered(1,"—",canvas_w/2,y+111,MUTED);
    if(tactical_maintained_count){
        float yy=y+94+fmaxf(1,rows)*78;
        text_draw(0,tactical_text(TC_MAINTAINED),x+25,yy,MUTED);
        for(int i=0;i<tactical_maintained_count && i<10;i++){
            int spell=tactical_maintained_spells[i];SDL_FRect r={x+25+i*78,yy+25,71,45};
            button(r,1500+i,"×",spell_icon(spell),false,ready);
            if(inside(r,mouse_x,mouse_y)){
                hud_control_hint(game_text(spell_name(spell)),r,r.x+r.w/2,540);
            }
        }
    }
    tactical_button((SDL_FRect){x+25,y+height-57,45,34},1110,"<",false,tactical_spell_page>0);
    tactical_button((SDL_FRect){x+140,y+height-57,45,34},1111,">",false,tactical_spell_page+1<pages);
    char page[32];snprintf(page,sizeof(page),"%d / %d",tactical_spell_page+1,pages);centered(0,page,x+105,y+height-49,MUTED);
    tactical_button((SDL_FRect){x+width-230,y+height-57,205,34},840,menu_text(54),false,true);
}
