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
enum { TACTICAL_LOG_CAPACITY = 128, TACTICAL_LOG_ROWS = 4 };
static char tactical_lines[TACTICAL_LOG_CAPACITY][4096];
static int tactical_line_count, tactical_line_head, tactical_log_scroll;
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

static void tactical_log_append_line(const char* text)
{
    SDL_strlcpy(tactical_lines[tactical_line_head],text,sizeof(tactical_lines[0]));
    tactical_line_head=(tactical_line_head+1)%TACTICAL_LOG_CAPACITY;
    if(tactical_line_count<TACTICAL_LOG_CAPACITY)tactical_line_count++;
    if(tactical_log_scroll>0 && tactical_log_scroll<tactical_line_count-TACTICAL_LOG_ROWS)tactical_log_scroll++;
}

static void tactical_log_append(const char* text)
{
    while(*text){
        const char* end=text;
        const char* space=NULL;
        for(int count=0;*end && count<120;count++){
            if(*end==' ')space=end;
            end++;
            while((*end & 0xc0)==0x80)end++;
        }
        if(*end && space && space>text)end=space;
        char row[512];size_t length=(size_t)(end-text);
        if(length>=sizeof(row))length=sizeof(row)-1;
        memcpy(row,text,length);row[length]=0;tactical_log_append_line(row);
        text=end;while(*text==' ')text++;
    }
}

void modern_combat_event(int64_t attacker,int64_t target,const char* raw)
{
    if(!enabled || !raw || !*raw)return;
    int64_t viewer=player_get_local_pc_obj();
    if(!viewer || !obj_handle_is_valid(viewer))return;
    char from[1024]="",to[1024]="",name[1024],text[2048],line[8192];
    if(attacker && obj_handle_is_valid(attacker)){
        object_examine_display(attacker,viewer,name,sizeof(name));from_game(name,from,sizeof(from));
    }
    if(target && target!=attacker && obj_handle_is_valid(target)){
        object_examine_display(target,viewer,name,sizeof(name));from_game(name,to,sizeof(to));
    }
    from_game(raw,text,sizeof(text));
    snprintf(line,sizeof(line),"%s%s%s%s%s",from,*to?" -> ":"",to,*from || *to?" : ":"",text);
    tactical_log_append(line);
}

void modern_combat_log(int64_t object,const char* raw)
{
    if(combat_turn_based_is_active())modern_combat_event(object,OBJ_HANDLE_NULL,raw);
}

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
    SDL_strlcpy(message_text,text,sizeof(message_text));message_time=now;
    char name[1024],from[1024],to[1024]="",line[4096];
    object_examine_display(actor,player_get_local_pc_obj(),name,sizeof(name));from_game(name,from,sizeof(from));
    if(target && obj_handle_is_valid(target)){object_examine_display(target,player_get_local_pc_obj(),name,sizeof(name));from_game(name,to,sizeof(to));}
    snprintf(line,sizeof(line),"%s%s%s : %s",from,*to?" -> ":"",to,text);tactical_log_append(line);
}

static SDL_FRect tactical_log_rect(void)
{
    SDL_FRect bar=bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT);
    /* Outside a fight its key lies under it and stays in sight. */
    return (SDL_FRect){bar.x,bar.y-330-(world_sheet && !tactical_active()?32:0),bar.w,318};
}

static bool tactical_log_region(float x,float y)
{
    return (tactical_log_open && inside(tactical_log_rect(),x,y))
        || (!tactical_active() && tactical_line_count && inside((SDL_FRect){(canvas_w-980)/2,bottom_bar_rect(0,0,0,0).y-38,190,30},x,y));
}

static void tactical_log_move(int amount)
{
    int limit=tactical_line_count>TACTICAL_LOG_ROWS?tactical_line_count-TACTICAL_LOG_ROWS:0;
    tactical_log_scroll+=amount;
    if(tactical_log_scroll<0)tactical_log_scroll=0;
    if(tactical_log_scroll>limit)tactical_log_scroll=limit;
}

static bool tactical_log_event(SDL_Event* event)
{
    if(event->type!=SDL_EVENT_MOUSE_WHEEL || !tactical_log_open || !inside(tactical_log_rect(),mouse_x,mouse_y))return false;
    tactical_log_move(event->wheel.y>0?1:-1);
    return true;
}

static void draw_tactical_log(void)
{
    SDL_FRect key={(canvas_w-980)/2,bottom_bar_rect(0,0,0,0).y-38,190,30};
    if(!tactical_active() && tactical_line_count) {
        if(world_sheet) {
            world_rail(key);
            world_slat(key,1106,tactical_text(TC_LOG),tactical_log_open,true);
        } else button(key,1106,tactical_text(TC_LOG),-1,tactical_log_open,true);
    }
    if(!tactical_log_open)return;
    SDL_FRect r=tactical_log_rect();
    bool older=tactical_log_scroll<tactical_line_count-TACTICAL_LOG_ROWS,newer=tactical_log_scroll>0;
    if(world_sheet) {
        world_piece(PANEL_LOG,r);
        /* Larger letters keep clear of the steel corner. */
        float clear=21.7f+fmaxf(0,fminf(8,fonts[2].size-24));
        world_line(2,tactical_text(TC_LOG),r.x+clear,r.y+31.7f,820-clear,1,false,GAME_GOLD);
        const int signs[]={PANEL_SIGN_LEFT,PANEL_SIGN_RIGHT,PANEL_SIGN_CROSS},actions[]={1107,1108,1106};
        for(int i=0;i<3;i++) {
            SDL_FRect face={r.x+846.7f+i*40,r.y+11.7f,33.3f,28.3f};
            world_key_sign(signs[i],20,face,face,actions[i],i==0?older:i==1?newer:true);
        }
    } else {
        hud_panel(r);
        text_draw(0,tactical_text(TC_LOG),r.x+12,r.y+10,GOLD);
        button((SDL_FRect){r.x+r.w-120,r.y+5,32,27},1107,"<",-1,false,older);
        button((SDL_FRect){r.x+r.w-80,r.y+5,32,27},1108,">",-1,false,newer);
        button((SDL_FRect){r.x+r.w-40,r.y+5,32,27},1106,"×",-1,false,true);
    }
    int end=tactical_line_count-tactical_log_scroll;
    int first=end>TACTICAL_LOG_ROWS?end-TACTICAL_LOG_ROWS:0;
    for(int i=first;i<end;i++){
        int index=(tactical_line_head-tactical_line_count+i+TACTICAL_LOG_CAPACITY)%TACTICAL_LOG_CAPACITY;
        if(world_sheet)world_entry(tactical_lines[index],(SDL_FRect){r.x+35,r.y+43.5f+(i-first)*63.96f,910,62},
            i==tactical_line_count-1?GAME_TEXT:(SDL_Color){205,189,155,255});
        else menu_paragraph(tactical_lines[index],(SDL_FRect){r.x+12,r.y+40+(i-first)*68,r.w-24,66},0,MUTED);
    }
}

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

static bool tactical_region(float x,float y)
{
    if(hud_hidden)return false;
    return maintained_region(x,y) || party_region(x,y) || inside((SDL_FRect){(canvas_w-930)/2,10,930,66},x,y)
        || inside(bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT),x,y)
        || tactical_log_region(x,y);
}
static bool tactical_preview_over_hud(void)
{
    /* A stick click locks the target independently of the last cursor position. */
    return tactical_region(mouse_x,mouse_y) && !pad_target_locked() && !modern_portrait_target();
}
static void tactical_tick(void)
{
    bool active=tactical_active();
    if(!active){
        tactical_camera.moving=false;tactical_camera.unlock=0;
        if(tactical_was_active){tactical_portraits_clear();tactical_actor=0;tactical_has_preview=false;}
        tactical_count=0;tactical_pressed_actor=0;tactical_vitals=0;
        memset(tactical_order,0,sizeof(tactical_order));
        portrait_target_reset();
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
    if(SDL_GetTicks()-tactical_preview_time>=80){
        tactical_preview_time=SDL_GetTicks();
        tactical_has_preview=!modern_combat_input_blocked() && !native_panel() && !native_menu() && !tactical_preview_over_hud()
            && (gamepad.active?pad_combat_preview(&tactical_preview):portrait_target_preview(&tactical_preview));
    }
}
static SDL_FPoint tactical_point(int64_t loc)
{
    int64_t x,y;location_xy(loc,&x,&y);
    return (SDL_FPoint){(x+40)*canvas_w/hrp_iso_window_width_get(),(y+20)*canvas_h/hrp_iso_window_height_get()};
}
enum { TACTICAL_BOTTOM_CONTROL_HEIGHT=30, TACTICAL_BOTTOM_CONTROL_GAP=6 };

static SDL_FRect tactical_inspection_content(SDL_FRect content)
{
    content.h-=TACTICAL_BOTTOM_CONTROL_HEIGHT+TACTICAL_BOTTOM_CONTROL_GAP;
    return content;
}

static bool tactical_rect_overlap(SDL_FRect a,SDL_FRect b)
{
    return a.w>0 && a.h>0 && b.w>0 && b.h>0
        && a.x<b.x+b.w && a.x+a.w>b.x && a.y<b.y+b.h && a.y+a.h>b.y;
}

static float tactical_overlap_area(SDL_FRect a,SDL_FRect b)
{
    if(!tactical_rect_overlap(a,b))return 0;
    return (fminf(a.x+a.w,b.x+b.w)-fmaxf(a.x,b.x))
        *(fminf(a.y+a.h,b.y+b.h)-fmaxf(a.y,b.y));
}

/* The inspection frame is painted later than the quote. Both it and the
 * locked/initiative target are simultaneous constraints, not successive
 * adjustments. Search the preferred position and the rectangle boundaries:
 * for two axis-aligned obstacles, a feasible placement has a representative
 * at one of these coordinates. Include flush edges if an 8px gap cannot fit. */
static SDL_FRect tactical_quote_position(SDL_FRect quote,SDL_FRect inspection,SDL_FRect target)
{
    float right=fmaxf(12,canvas_w-quote.w-12);
    float bottom=fmaxf(8,bottom_bar_rect(0,0,0,0).y-12-quote.h);
    quote.x=fmaxf(12,fminf(right,quote.x));
    quote.y=fmaxf(8,fminf(bottom,quote.y));
    if(!tactical_rect_overlap(quote,inspection) && !tactical_rect_overlap(quote,target))return quote;
    float xs[11]={quote.x,12,right},ys[11]={quote.y,8,bottom};
    int nx=3,ny=3;
    SDL_FRect obstacles[]={inspection,target};
    for(int i=0;i<2;i++){
        SDL_FRect r=obstacles[i];if(r.w<=0 || r.h<=0)continue;
        xs[nx++]=r.x-quote.w-8;xs[nx++]=r.x+r.w+8;
        xs[nx++]=r.x-quote.w;xs[nx++]=r.x+r.w;
        ys[ny++]=r.y-quote.h-8;ys[ny++]=r.y+r.h+8;
        ys[ny++]=r.y-quote.h;ys[ny++]=r.y+r.h;
    }
    SDL_FRect best=quote;
    float best_card=tactical_overlap_area(quote,inspection),best_target=tactical_overlap_area(quote,target);
    float best_gap=-1,best_distance=0;
    for(int i=0;i<nx;i++)for(int j=0;j<ny;j++){
        SDL_FRect r={fmaxf(12,fminf(right,xs[i])),fmaxf(8,fminf(bottom,ys[j])),quote.w,quote.h};
        float card=tactical_overlap_area(r,inspection),subject=tactical_overlap_area(r,target);
        float gap=0;
        for(int k=0;k<2;k++){
            SDL_FRect o=obstacles[k];if(o.w<=0 || o.h<=0)continue;
            gap+=tactical_overlap_area(r,(SDL_FRect){o.x-8,o.y-8,o.w+16,o.h+16});
        }
        float dx=r.x-quote.x,dy=r.y-quote.y,distance=dx*dx+dy*dy;
        /* In very small viewports zero overlap may be impossible. Keep
         * the quote readable against the later-painted inspection first,
         * then minimise covering the target. Never alter either control. */
        if(best_gap<0 || card<best_card || (card==best_card && (subject<best_target
            || (subject==best_target && (gap<best_gap || (gap==best_gap && distance<best_distance)))))){
            best=r;best_card=card;best_target=subject;best_gap=gap;best_distance=distance;
        }
    }
    return best;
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

static void draw_tactical_preview(void)
{
    draw_portrait_target();
    if(!tactical_has_preview || native_panel() || tactical_preview_over_hud())return;
    ModernCombatPreview* p=&tactical_preview;
    if(!p->actor || !obj_handle_is_valid(p->actor) || p->actor!=combat_input_actor())return;
    SDL_Color green={129,212,153,220},red={236,128,95,220};
    for(int i=1;i<p->count;i++){
        SDL_FPoint a=tactical_point(p->path[i-1]),b=tactical_point(p->path[i]);
        SDL_Color c=i*p->step_cost<=combat_action_points_get()?green:red;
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
    char line[512];
    const char* action=p->kind==0?tactical_text(TC_MOVE):p->kind==1?tactical_text(TC_ATTACK):game_text(spell_name(modern_spell_selected()));
    /* Movement is a quote: the original animation stack can charge a partial
     * first/last tile differently from the geometric path. */
    snprintf(line,sizeof(line),"%s  ·  %s %s%d %s",action,game_text(modern_intgame_text(15)),p->count>1?"~ ":"",p->cost,tactical_text(TC_AP));
    int remaining=combat_action_points_get()-p->cost;
    char budget[120];snprintf(budget,sizeof(budget),"  ·  %s %s%d %s",tr("Restants","Remaining"),p->count>1?"~":"",remaining>0?remaining:0,tactical_text(TC_AP));
    SDL_strlcat(line,budget,sizeof(line));
    /* Without a route there is no cost to quote: show the reason alone. */
    if(!p->reachable)SDL_strlcpy(line,action,sizeof(line));
    char detail[512]="";
    if(p->skill_blocked) {
        char raw[256];
        if(intgame_firearms_requirement(p->actor,item_wield_get(p->actor,ITEM_INV_LOC_WEAPON),raw,sizeof(raw)))
            from_game(raw,detail,sizeof(detail));
    } else if(!p->in_range)SDL_strlcat(detail,tactical_text(TC_RANGE),sizeof(detail));
    else if(!p->reachable)SDL_strlcat(detail,tactical_text(TC_BLOCKED),sizeof(detail));
    if(p->blocked)SDL_strlcat(detail,tr("  ·  Ligne de vue bloquée","  ·  Line of sight blocked"),sizeof(detail));
    if(!p->resources)SDL_strlcat(detail,tr("  ·  Fatigue insuffisante","  ·  Insufficient fatigue"),sizeof(detail));
    else if(p->reachable && !p->affordable)SDL_strlcat(detail,tr("  ·  PA insuffisants","  ·  Insufficient AP"),sizeof(detail));
    if(p->range>0){snprintf(budget,sizeof(budget),"  ·  %s %d",tr("Portée","Range"),p->range);SDL_strlcat(detail,budget,sizeof(detail));}
    if(p->chance>=0){snprintf(budget,sizeof(budget),"  ·  %s %d%%",game_text(modern_intgame_text(20)),p->chance);SDL_strlcat(detail,budget,sizeof(detail));}
    if(p->kind==1 && p->count>1)SDL_strlcat(detail,"  ·  ",sizeof(detail)),SDL_strlcat(detail,tactical_text(TC_AFTER_MOVE),sizeof(detail));
    if(p->fatigue)SDL_strlcat(detail,"  ·  ",sizeof(detail)),SDL_strlcat(detail,tactical_text(TC_FATIGUE),sizeof(detail));
    /* The reason starts its own line: no separator in front of it. */
    static const char separator[] = "  ·  ";
    if (!strncmp(detail, separator, sizeof(separator) - 1))
        memmove(detail, detail + sizeof(separator) - 1, strlen(detail) - sizeof(separator) + 2);
    char health[1200]="";
    /* Exact party health is useful while aiming, including a one-point deficit.
     * Read the current engine values; do not predict healing or reveal enemies. */
    if(p->kind==2 && p->target && obj_handle_is_valid(p->target)
        && obj_type_is_critter(obj_field_int32_get(p->target,OBJ_F_TYPE))
        && (player_is_local_pc_obj(p->target) || player_is_local_pc_obj(critter_pc_leader_get(p->target)))) {
        char name[1024];object_examine_display(p->target,player_get_local_pc_obj(),name,sizeof(name));
        int current=object_hp_current(p->target),maximum=object_hp_max(p->target);
        snprintf(health,sizeof(health),"%s  ·  %s : %d / %d",game_text(name),character_text(106),current,maximum);
        if(current<maximum){char deficit[40];snprintf(deficit,sizeof(deficit),"  (−%d)",maximum-current);SDL_strlcat(health,deficit,sizeof(health));}
    }
    float step=text_line_height();
    bool slip=world_sheet && slip_sheet; /* without one of the two pictures the quote is the former one */
    float height=step*(1+(int)(*health!=0)+(int)(*detail!=0))+(slip?6.3f:12);
    float width=fmaxf(text_measure(0,detail),fmaxf(text_measure(0,line),text_measure(0,health)));
    width=fminf(canvas_w-24,slip?fminf(910,width+30.01f):fminf(900,width+42));
    float x=fminf(canvas_w-width-12,fmaxf(12,mouse_x-width/2)),y=fminf(bottom_bar_rect(0,0,0,0).y-12-height,mouse_y+36);
    SDL_FRect target_rect={0};
    if(p->target && obj_handle_is_valid(p->target) && pad_target_locked()) {
        x=(canvas_w-width)/2;
        y=bottom_bar_rect(0,0,0,0).y-12-height;
        TigRect target;object_get_rect(p->target,0,&target);
        float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
        target_rect=(SDL_FRect){target.x*sx,target.y*sy,target.width*sx,target.height*sy};
        if(target.x*sx<x+width && (target.x+target.width)*sx>x && (target.y+target.height)*sy>y)
            y=fmaxf(8,target.y*sy-height-8);
    } else if(p->target && p->target==modern_portrait_target()) {
        /* Beside the initiative bar, clear of the information panel and the target. */
        x=(canvas_w-width)/2;y=gamepad.active?238:154;
        /* The name of a fighter may hang below the maintained spells: the quote keeps clear of
         * it all the time, so that it stays where it is while the pointer goes along the bar. */
        if(!gamepad.active && world_sheet && maintained_rect.w>0)y=fmaxf(y,maintained_rect.y+maintained_rect.h+step+16.7f);
        TigRect target;object_get_rect(p->target,0,&target);
        float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
        target_rect=(SDL_FRect){target.x*sx,target.y*sy,target.width*sx,target.height*sy};
        if(target.x*sx<x+width && (target.x+target.width)*sx>x && (target.y+target.height)*sy>y && target.y*sy<y+height)
            y=(target.y+target.height)*sy+8;
    }
    /* The tactical HUD paints its overflow inspection card after the quote;
     * world_hover_rect covers only the separate HUD-less inspection path. */
    SDL_FRect inspection=world_hover_rect;
    if(!hud_hidden && tactical_actor && obj_handle_is_valid(tactical_actor)) {
        SDL_FRect overflow=bottom_hover_overflow(
            tactical_inspection_content(bottom_bar_message_rect()),bottom_hover_detail());
        if(overflow.h>0)inspection=overflow;
    }
    SDL_FRect quote=tactical_quote_position((SDL_FRect){x,y,width,height},inspection,target_rect);
    x=quote.x;y=quote.y;
    SDL_Color first=p->affordable?GOLD:red,second=p->affordable?MUTED:red,third=GOLD;
    float side=10,above=6;
    if(slip) {
        side=15;above=1.8f;
        first=p->affordable?GAME_GOLD:GAME_BAD;second=p->affordable?GAME_QUIET:GAME_BAD;third=GAME_GOLD;
        hud_slip(quote);
        world_thread(quote,p->affordable?green:red);
    } else {
        fill(quote,(SDL_Color){16,12,9,225});
        outline(quote,p->affordable?green:red);
    }
    text_compact(line,x+side,y+above,width-2*side,false,first);
    if(*detail)text_compact(detail,x+side,y+above+step,width-2*side,false,second);
    if(*health)text_compact(health,x+side,y+above+step*(1+(int)(*detail!=0)),width-2*side,false,third);
}
static void tactical_button(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    button(r,action,"",-1,selected,available);
    if(!control_symbol(r,label,available,selected || (available && inside(r,mouse_x,mouse_y))))
        button_label(BUTTON_FONT, label, (SDL_FRect) { r.x + 3.5f, r.y + 3, r.w - 7, r.h - 6 },
            true, menu_control_color(r, selected, available));
}

/* A key of the fight on the bottom panel. */
static void combat_key(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    if(world_sheet)world_slat(r,action,label,selected,available);
    else tactical_button(r,action,label,selected,available);
}

static const char* tactical_log_button_text(void)
{
    const char* label=game_text(modern_intgame_text(1004));
    const char* locale=SDL_getenv("ARCANUM_UI_LANGUAGE");
    /* A language pack can name the button itself: its journal caption may be long. */
    const char* name = tr("Journal", "Log");
    if (locale && strcmp(locale, "off") && strcmp(locale, "en") && strcmp(name, "Log")) return name;
    /* Only abbreviate the stock English caption in this compact control.
     * "off" means use the installed edition, not necessarily English. */
    if((!locale || !strcmp(locale,"off") || !strcmp(locale,"en"))
        && !strcmp(modern_intgame_text(0),"Level") && !strcmp(label,"Log Book"))
        return "Log";
    return label;
}

typedef struct CombatRow {
    SDL_FRect allies, log, mode, end;
    bool end_key; /* the End turn button has room for its key */
} CombatRow;

static const char* combat_allies_text(bool automatic)
{
    return automatic ? tr("Alliés : IA", "Allies: AI") : tr("Alliés : vous", "Allies: you");
}

/* The four buttons share the row by the width of their words, which differ a
 * lot between languages. Both states of a button count, so that a click does
 * not move the row, and Turn-Based stays where Real Time was. */
static CombatRow combat_row(SDL_FRect content)
{
    const float gap = 3, inset = 7, height = TACTICAL_BOTTOM_CONTROL_HEIGHT;
    float text[4], total = 0, room = content.w - 3 * gap - 4 * inset - 0.5f;
    char end[160];
    text[0] = fmaxf(button_text_bounds(BUTTON_FONT, combat_allies_text(true)).w, button_text_bounds(BUTTON_FONT, combat_allies_text(false)).w);
    text[1] = button_text_bounds(BUTTON_FONT, tactical_log_button_text()).w;
    text[2] = button_text_bounds(BUTTON_FONT, combat_mode_text(0)).w;
    text[2] = fmaxf(text[2], button_text_bounds(BUTTON_FONT, combat_mode_text(1)).w);
    snprintf(end, sizeof(end), "%s [%s]", tactical_text(TC_END), key_name(KB_END));
    text[3] = button_text_bounds(BUTTON_FONT, end).w;
    for (int i = 0; i < 4; i++)
        total += text[i];
    CombatRow row = { .end_key = total <= room };
    if (!row.end_key) {
        total -= text[3];
        text[3] = button_text_bounds(BUTTON_FONT, tactical_text(TC_END)).w;
        total += text[3];
    }
    if (total > room) {
        /* Shorten the longest words only; the short ones stay whole. */
        float limit = room / 4;
        for (int pass = 0; pass < 4; pass++) {
            float left = room;
            int wide = 0;
            for (int i = 0; i < 4; i++) {
                if (text[i] > limit)
                    wide++;
                else
                    left -= text[i];
            }
            if (wide) limit = left / wide;
        }
        for (int i = 0; i < 4; i++)
            text[i] = fminf(text[i], limit);
        total = room;
    }
    float x = content.x, spare = (room + 0.5f - total) / 4; /* never lose a letter to rounding */
    if (world_sheet) content.h -= 2; /* the rail lies within the dark screen */
    SDL_FRect* slots[] = { &row.allies, &row.log, &row.mode, &row.end };
    for (int i = 0; i < 4; i++) {
        float width = text[i] + inset + spare;
        *slots[i] = (SDL_FRect) { x, content.y + content.h - height, width, height };
        x += width + gap;
    }
    return row;
}

/* The pending mark must not cost the word that names who plays; the hover hint explains it too. */
static void combat_allies_label(SDL_FRect slot, bool automatic, bool pending, char* label, size_t size)
{
    snprintf(label, size, "%s *", combat_allies_text(automatic));
    if (!pending || button_text_bounds(BUTTON_FONT, label).w > slot.w - 7)
        snprintf(label, size, "%s", combat_allies_text(automatic));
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

static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)
{
    /* Inspection occupies only the upper part: turn controls never disappear. */
    float step=text_line_height();
    SDL_FRect info=tactical_inspection_content(content);
    step=fminf(step,(info.h-12)/2);
    if(!draw_bottom_hover(info)) {
        float x=info.x+52,width=info.w-52;
        char name[1024];object_examine_display(actor,player_get_local_pc_obj(),name,sizeof(name));
        int pa=combat_action_points_get(),maximum=SDL_max(5,stat_level_get(actor,STAT_SPEED));
        char points[96];snprintf(points,sizeof(points),"%s  %d / %d",tactical_text(TC_AP),pa,maximum);
        bool preview=tactical_has_preview && tactical_preview.actor==actor && !native_panel() && !tactical_preview_over_hud();
        int after=preview?pa-tactical_preview.cost:pa;
        char status[128]="";
        if(!ready)SDL_strlcpy(status,!combat_player_controls(actor) && player_is_local_pc_obj(critter_pc_leader_get(actor))
            ?tr("Tour du compagnon","Companion turn"):tactical_text(combat_player_controls(actor)?TC_BUSY:TC_WAIT),sizeof(status));
        else if(preview)snprintf(status,sizeof(status),"%s %s%d %s",tr("Après :","After:"),tactical_preview.count>1?"~":"",SDL_max(0,after),tactical_text(TC_AP));
        int cells=SDL_min(maximum,30);
        if(world_sheet) {
            world_piece(PANEL_EYE,(SDL_FRect){info.x+.1f,info.y+2.2f,45,54.4f});
            tactical_portrait_framed(actor,(SDL_FRect){info.x+2.3f,info.y+4.4f,40.6f,50});
            /* Larger letters move the two lines apart and the glass down. */
            float grown=fmaxf(0,fminf(1,(text_line_height()-27)/7)),second=info.y+37+6.3f*grown;
            x=info.x+54.2f;width=381.6f;
            world_line(0,game_text(name),x,info.y+16.7f,width,1.03f,false,GAME_CHOSEN);
            float used=world_line(1,points,x,second,width*.46f,1.1f,false,GAME_GOLD)+8;
            world_line(0,status,x+used,second,width-used,1.03f,true,!preview?GAME_QUIET
                :tactical_preview.affordable?(SDL_Color){226,171,88,255}:GAME_BAD);
            int left=0,stay=0;
            while(left<cells && left*maximum<pa*cells)left++;
            while(stay<left && (!preview || stay*maximum<after*cells))stay++;
            world_points(info.x+51.8f,info.y+42.55f+8*grown,cells,stay,left);
        } else {
            tactical_portrait(actor,(SDL_FRect){info.x,info.y+2,42,55});
            button_label(0,game_text(name),(SDL_FRect){x,info.y,width,step},false,GOLD);
            button_label(1,points,(SDL_FRect){x,info.y+step,width*.46f,step},false,GOLD);
            button_label(0,status,(SDL_FRect){x+width*.47f,info.y+step,width*.53f,step},true,
                preview && !tactical_preview.affordable?(SDL_Color){236,128,95,255}:MUTED);
            for(int i=0;i<cells;i++)fill((SDL_FRect){x+i*width/cells,info.y+info.h-10,width/cells-3,8},
                i*maximum<pa*cells?(preview && i*maximum>=after*cells?(SDL_Color){215,157,70,255}:(SDL_Color){126,173,108,255}):(SDL_Color){57,49,35,255});
        }
    }
    CombatRow row = combat_row(content);
    SDL_FRect ai = row.allies, end = row.end;
    if(world_sheet) {
        world_rail((SDL_FRect){ai.x,ai.y,end.x+end.w-ai.x,ai.h});
        world_post(row.log.x-3,row.log);
        world_post(row.mode.x-3,row.mode);
        world_post(end.x-3,end);
    }
    draw_combat_mode_button(content,true);
    bool automatic=combat_companion_ai_get();char label[128];
    combat_allies_label(ai, automatic, combat_companion_ai_pending(), label, sizeof(label));
    combat_key(ai,1109,label,automatic,!tig_net_is_active());
    combat_key(row.log, 1106, tactical_log_button_text(), tactical_log_open, true);
    if (row.end_key)
        snprintf(label, sizeof(label), "%s [%s]", tactical_text(TC_END), key_name(KB_END));
    else
        SDL_strlcpy(label, tactical_text(TC_END), sizeof(label));
    combat_key(end,1100,label,false,ready);
    if(ready && !world_sheet)outline((SDL_FRect){end.x+2,end.y+2,end.w-4,end.h-4},GOLD);
    if(inside(ai,mouse_x,mouse_y)) {
        /* The explanatory hint already covers the shortened button label. */
        button_overflow_hint[0]=0;
        const char* hint=combat_companion_ai_pending()
            ?tr("Compagnons : changement après l’action en cours","Companions: change after the current action")
            :automatic?tr("Reprendre le contrôle manuel des compagnons","Take manual control of companions")
            :tr("Confier les compagnons à leur IA de combat","Let the combat AI control companions");
        hud_control_hint(hint,bottom_bar_rect(0,0,0,0),ai.x+ai.w/2,700);
    }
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
    float tx=(canvas_w-930)/2;if(!world_sheet)hud_frame((SDL_FRect){tx,10,930,66},false);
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
            if(!modern_gamepad_pointer_parked() && inside(rect,mouse_x,mouse_y)) {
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
        text_compact(game_text(name),x+38,20,32,false,menu_control_color(rect,selected,true));
        float fraction=hp>0?(float)object_hp_current(obj)/hp:0;
        fill((SDL_FRect){x+38,49,30*fmaxf(0,fminf(1,fraction)),4},(player_is_local_pc_obj(obj) || player_is_local_pc_obj(critter_pc_leader_get(obj)))?(SDL_Color){107,176,116,255}:(SDL_Color){190,74,57,255});
        if(!modern_gamepad_pointer_parked() && inside(rect,mouse_x,mouse_y)){
            hud_control_hint(game_text(name),rect,rect.x+rect.w/2,540);
        }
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
    if(action==1107){tactical_log_move(TACTICAL_LOG_ROWS);return true;}
    if(action==1108){tactical_log_move(-TACTICAL_LOG_ROWS);return true;}
    if(!tactical_active())return false;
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
