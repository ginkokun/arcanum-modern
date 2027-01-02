/* Party portraits use the native-resolution canvas, never the world raster. */
static int64_t party_members[128],party_pressed_obj,party_action_obj,party_menu_obj;
static int party_count,party_page,party_pressed=-1;
static bool party_capture;
static Uint8 party_pressed_button;
static float party_menu_y;
static bool party_has_points(int64_t obj)
{
    return modern_charedit_manual_follower(obj) && stat_level_get(obj,STAT_UNSPENT_POINTS)>0;
}
static bool party_active(void)
{
    return enabled && hud && visible() && !native_menu() && !native_panel() && !journal;
}
static bool party_visible(void)
{
    return !hud_hidden && party_active();
}
static float party_row_height(void){return 78+2*text_line_height();}
static int party_rows(void){return (int)fmaxf(1,fminf(6,(bottom_bar_rect(0,0,0,0).y-152)/party_row_height()));}
static int party_companion_rows(void){return (int)fmaxf(1,party_rows()-1);}
static SDL_FRect party_rect(int row){return (SDL_FRect){12,88+row*party_row_height(),94,party_row_height()-2};}
static bool party_can_dismiss(int64_t obj)
{
    return !tactical_active() && !combat_turn_based_is_active() && !tig_net_is_active()
        && intgame_mode_get()==INTGAME_MODE_MAIN && !dialog_ui_is_local_pc_in_dialog()
        && critter_can_command_familiar(obj);
}
/* The orders of a companion. On the slip a row reaches from thread to thread, so that no
 * place between two of them is without an answer. */
static const float PARTY_ORDER=33.6f;
static SDL_FRect party_menu_rect(void)
{
    int rows=party_can_dismiss(party_menu_obj)?9:8;
    return (SDL_FRect){114,party_menu_y,265,slip_sheet?26.2f+rows*PARTY_ORDER:14+rows*35};
}
static SDL_FRect party_order_rect(SDL_FRect menu,int row)
{
    if(slip_sheet)return (SDL_FRect){menu.x+6.7f,menu.y+12.9f+row*PARTY_ORDER,menu.w-13.4f,PARTY_ORDER};
    return (SDL_FRect){menu.x+8,menu.y+8+row*35,menu.w-16,31};
}
static SDL_FRect party_player_rect(void)
{
    return party_rect(0);
}
static bool party_region(float x,float y)
{
    if(!party_visible())return false;
    int64_t pc=player_get_local_pc_obj();
    int comp_rows=party_companion_rows();
    int count=party_count>comp_rows?comp_rows:party_count;
    bool has_pager=party_count>comp_rows;
    bool has_hero=pc && obj_handle_is_valid(pc);
    return (has_hero && inside(party_player_rect(),x,y))
        || (count>0 && inside((SDL_FRect){12,88+party_row_height(),94,count*party_row_height()+(has_pager?28:0)},x,y))
        || (party_menu_obj && inside(party_menu_rect(),x,y));
}
static void party_tick(void)
{
    modern_followers_sync(enabled);
    if(!party_active()){party_menu_obj=0;return;}
    if(combat_realtime_active())party_menu_obj=0;
    party_count=modern_followers_get(party_members,128);
    modern_party_follow_tick(party_members,party_count);
    int comp_rows=party_companion_rows();
    int pages=(party_count+comp_rows-1)/comp_rows;
    if(party_page>=pages)party_page=pages>0?pages-1:0;
    if(party_menu_obj){
        bool found=false;for(int i=0;i<party_count;i++)if(party_members[i]==party_menu_obj)found=true;
        if(!found)party_menu_obj=0;
    }
}
/* The small keys on a plate answer in a square of 22 units; the drawn key leaves the
 * frames of the plate and of the portrait their distance. */
static void party_key(int sign,float x,float y,int action,bool available)
{
    world_key(sign,(SDL_FRect){x+1,y+1,20,20},(SDL_FRect){x,y,22,22},action,available);
}
/* One plate: the face, the name, health and fatigue, and the keys to group and to spend
 * points when they have an action. */
static void party_plate(int64_t obj,SDL_FRect r,int action,bool selected,const char* name,int group,int points)
{
    int hp=object_hp_current(obj),max=object_hp_max(obj);
    int ft=critter_fatigue_current(obj),ftmax=critter_fatigue_max(obj);
    float health=fmaxf(0,fminf(1,max>0?(float)hp/max:0)),fatigue=fmaxf(0,fminf(1,ftmax>0?(float)ft/ftmax:0));
    bool poisoned=stat_level_get(obj,STAT_POISON_LEVEL)>=20;
    char values[60];snprintf(values,sizeof(values),"%d / %d",hp,max);
    if(world_sheet) {
        bool hover=inside(r,mouse_x,mouse_y);
        world_piece(selected?PANEL_PLATE_ON:PANEL_PLATE,r);
        if(hover && !selected && !pad_focus_shown())world_part(PANEL_PLATE_ON,r,0,0,1,1,(SDL_Color){255,255,255,105});
        if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,true};
        /* Large letters need two lines for the name and two for the values: the gauges
         * draw together a little, never below their former size. */
        float line=text_line_height(),tight=fmaxf(0,fminf(2.5f,(line-27)*0.2f));
        tactical_portrait(obj,(SDL_FRect){r.x+26,r.y+7.5f,42,42});
        float two_lines=button_text_bounds(0,name).w>r.w-14?3.5f-tight:0;
        button_label(0,name,(SDL_FRect){r.x+7,r.y+54.5f,r.w-14,line+two_lines},true,game_control_color(false,hover,true));
        SDL_FRect groove={r.x+7,r.y+58+line-tight,80,17.5f-tight};
        float k=groove.h/17.5f;
        world_piece(PANEL_GAUGES,groove);
        world_part(poisoned?PANEL_BAR_POISON:PANEL_BAR_HEALTH,(SDL_FRect){groove.x+1,groove.y+1.6f*k,78,5.4f*k},0,0,health,1,WORLD_LIGHT);
        world_part(PANEL_BAR_FATIGUE,(SDL_FRect){groove.x+1,groove.y+10.6f*k,78,4.6f*k},0,0,fatigue,1,WORLD_LIGHT);
        button_label(0,values,(SDL_FRect){r.x+5,r.y+r.h-4-tight*0.4f-line,r.w-10,line},true,GAME_GOLD);
        if(group>=0)party_key(modern_party_detached(obj)?PANEL_SIGN_APART:PANEL_SIGN_TOGETHER,r.x+2.8f,r.y+3,group,intgame_mode_get()==INTGAME_MODE_MAIN);
        if(points>=0)party_key(PANEL_SIGN_PLUS,r.x+69.2f,r.y+28,points,true);
        return;
    }
    button(r,action,"",-1,selected,true);
    if(group>=0)button((SDL_FRect){r.x+4,r.y+4,22,22},group,modern_party_detached(obj)?"/":"=",-1,false,intgame_mode_get()==INTGAME_MODE_MAIN);
    SDL_FRect portrait={r.x+27,r.y+6,40,48};
    fill(portrait,(SDL_Color){12,9,6,255});outline(portrait,selected?GOLD:MUTED);
    tactical_portrait(obj,(SDL_FRect){portrait.x+3,portrait.y+3,portrait.w-6,portrait.h-6});
    if(points>=0) {
        SDL_FRect badge={portrait.x+portrait.w-13,portrait.y+portrait.h-16,19,19};
        button(badge,points,"",-1,false,true);
        fill(badge,(SDL_Color){44,31,12,255});outline(badge,GOLD);
        fill((SDL_FRect){badge.x+8,badge.y+4,3,11},GOLD);
        fill((SDL_FRect){badge.x+4,badge.y+8,11,3},GOLD);
    }
    button_label(0,name,(SDL_FRect){r.x+7,r.y+56,r.w-14,text_line_height()},true,menu_control_color(r,selected,true));
    float bar_y=r.y+58+text_line_height();
    fill((SDL_FRect){r.x+6,bar_y,82,4},(SDL_Color){49,30,25,255});
    fill((SDL_FRect){r.x+6,bar_y,82*health,4},poisoned?(SDL_Color){90,174,75,255}:(SDL_Color){192,54,42,255});
    fill((SDL_FRect){r.x+6,bar_y+6,82,3},(SDL_Color){29,30,49,255});
    fill((SDL_FRect){r.x+6,bar_y+6,82*fatigue,3},(SDL_Color){83,113,213,255});
    button_label(0,values,(SDL_FRect){r.x+4,bar_y+12,r.w-8,text_line_height()},true,GOLD);
}
/* What a plate says under the pointer, in full. It stands beside the plates. */
static void party_tip(const char* detail,float y)
{
    if(tutorial_gamepad && modern_tutorial_active())y=fmaxf(y,canvas_h*0.42f);
    float room=fminf(fminf(canvas_w-162,696),hud_tip_right(y,text_line_height())-114-28.4f);
    SDL_FRect tip=hud_tip_size(detail,fminf(room,text_measure(0,detail)),100,12,8);
    tip.x=114;tip.y=fmaxf(8,fminf(canvas_h-tip.h-8,y));
    tip.y=hud_tip_clear(tip,pad_tips_over);
    hud_tip(detail,tip,12,8);
}
static void party_order(SDL_FRect menu,int row,int action,const char* label,bool available)
{
    SDL_FRect r=party_order_rect(menu,row);
    if(!slip_sheet){tactical_button(r,action,label,false,available);return;}
    bool hover=available && !pad_focus_shown() && inside(r,mouse_x,mouse_y);
    if(row)hud_slip_line(menu.x+20,r.y-0.5f,menu.w-40);
    if(hover)game_row_light((SDL_FRect){r.x,r.y+0.8f,r.w,r.h-1.6f});
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,available};
    button_label(BUTTON_FONT,label,(SDL_FRect){r.x+3.5f,r.y+3,r.w-7,r.h-6},true,game_control_color(false,hover,available));
}
static void draw_party(void)
{
    if(!party_visible())return;
    bool exploration=!tactical_active() && !combat_realtime_active();
    int64_t pc=player_get_local_pc_obj();
    if(pc && obj_handle_is_valid(pc)) {
        SDL_FRect hr=party_player_rect();
        bool hero_selected=tactical_active()?pc==tactical_actor:!modern_party_selected();
        char hname[1024];object_examine_display(pc,pc,hname,sizeof(hname));
        party_plate(pc,hr,2730,hero_selected,game_text(hname),-1,-1);
        int hp=object_hp_current(pc),max=object_hp_max(pc);
        int ft=critter_fatigue_current(pc),ftmax=critter_fatigue_max(pc);
        if(inside(hr,mouse_x,mouse_y) && !party_menu_obj && pc!=tactical_aimed){
            button_overflow_hint[0]=0;
            char detail[1200];
            snprintf(detail,sizeof(detail),"%s  ·  %s : %d / %d  ·  %s : %d / %d  ·  %s",
                game_text(hname),character_text(106),hp,max,character_text(107),ft,ftmax,
                hero_selected?tr("Contrôlé","Controlled"):tr("Cliquer pour contrôler","Click to control"));
            party_tip(detail,hr.y+15);
        }
    }
    int comp_rows=party_companion_rows();
    for(int row=0;row<comp_rows;row++){
        int index=party_page*comp_rows+row;if(index>=party_count)break;
        int64_t obj=party_members[index];if(!obj_handle_is_valid(obj))continue;
        SDL_FRect r=party_rect(1+row);
        bool selected=(tactical_active() && obj==tactical_actor) || obj==modern_party_selected();
        char name[1024];object_examine_display(obj,player_get_local_pc_obj(),name,sizeof(name));
        bool has_points=party_has_points(obj);
        party_plate(obj,r,1800+index,selected,game_text(name),exploration?2600+index:-1,has_points?2800+index:-1);
        int hp=object_hp_current(obj),max=object_hp_max(obj);
        int ft=critter_fatigue_current(obj),ftmax=critter_fatigue_max(obj);
        if(inside(r,mouse_x,mouse_y) && !party_menu_obj && obj!=tactical_aimed){
            /* This complete description also covers truncated names/values. */
            button_overflow_hint[0]=0;
            char detail[1200];snprintf(detail,sizeof(detail),"%s  ·  %s : %d / %d  ·  %s : %d / %d%s%s",game_text(name),character_text(106),hp,max,character_text(107),ft,ftmax,exploration?"  ·  ":"",!exploration?"":modern_party_detached(obj)?tr("Détaché — cliquer / pour regrouper","Ungrouped — click / to group"):tr("Groupé — cliquer = pour détacher","Grouped — click = to ungroup"));
            if(has_points) {
                size_t used=strlen(detail);
                snprintf(detail+used,sizeof(detail)-used,"  ·  %s : %d (+)",character_text(0),stat_level_get(obj,STAT_UNSPENT_POINTS));
            }
            party_tip(detail,r.y+15);
        }
    }
    if(party_count>comp_rows){
        float y=88+(1+comp_rows)*party_row_height();
        SDL_FRect left={12,y,43,27},right={63,y,43,27};
        bool more=(party_page+1)*comp_rows<party_count;
        if(world_sheet) {
            world_key(PANEL_SIGN_LEFT,left,left,1930,party_page>0);
            world_key(PANEL_SIGN_RIGHT,right,right,1931,more);
        } else {
            button(left,1930,"<",-1,false,party_page>0);
            button(right,1931,">",-1,false,more);
        }
    }
    if(party_menu_obj){
        SDL_FRect r=party_menu_rect();hud_slip(r);
        for(int i=0;i<8;i++){
            const char* label=game_text(modern_follower_text(i));
            if(i==FOLLOWER_UI_COMMAND_WAIT && critter_is_bound_familiar(party_menu_obj)
                && (obj_field_int32_get(party_menu_obj,OBJ_F_NPC_FLAGS)&ONF_AI_WAIT_HERE))
                label=tr("Suivre","Follow");
            party_order(r,i,1940+i,label,modern_follower_command_available(party_menu_obj,i));
        }
        if(party_can_dismiss(party_menu_obj))
            party_order(r,8,1948,tr("Renvoyer le familier","Dismiss familiar"),true);
    }
}
static void party_control_portrait(int64_t obj)
{
    int64_t previous=combat_input_actor();
    if(obj==previous)obj=OBJ_HANDLE_NULL;
    bool changed=modern_party_select(obj);
    int64_t actor=combat_input_actor();
    combat_log_control(previous,actor,changed?"portrait":"portrait_rejected");
    if(changed && actor)location_origin_set(obj_field_int64_get(actor,OBJ_F_LOCATION));
}

/* A portrait stands for its figure: same choice, same refusals. */
static void party_target_portrait(int64_t obj)
{
    if(tactical_active() && !combat_input_ready(combat_input_actor()))return;
    TargetDescriptor td;target_descriptor_set_obj(&td,obj);sub_54EA80(&td);
}
static bool party_targeting(void)
{
    int mode=intgame_mode_get();
    return mode==INTGAME_MODE_SPELL || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM;
}

/* Keyboard selection: the next controllable party member in portrait order, wrapping
 * through the hero (slot 0). Exploration only. */
static void party_cycle(int direction)
{
    if(party_count<=0 || combat_turn_based_is_active() || combat_realtime_active()
        || intgame_mode_get()!=INTGAME_MODE_MAIN)return;
    int64_t current=modern_party_selected();
    int slot=0,total=party_count+1;
    for(int i=0;current && i<party_count;i++)if(party_members[i]==current){slot=i+1;break;}
    for(int step=1;step<total;step++) {
        int target=(slot+(direction<0?total-step:step))%total;
        if(target && !modern_party_can_control(party_members[target-1]))continue;
        follow_walk_stop();
        party_control_portrait(target?party_members[target-1]:0);
        if(target)party_page=(target-1)/party_companion_rows();
        return;
    }
}

static bool party_action(int action)
{
    if(action==1113 || action==1114){
        /* A panel or conversation may open between the key press and this dispatch. */
        if(party_active())party_cycle(action==1113?-1:1);
        return true;
    }
    if(action>=2800 && action<2928) {
        if(party_has_points(party_action_obj))modern_follower_command(party_action_obj,7);
        return true;
    }
    if(action==2730){
        int64_t pc=player_get_local_pc_obj();
        if(tactical_active() && intgame_mode_get()==INTGAME_MODE_MAIN && pc){
            if(!combat_shared_turn_select(pc))tactical_camera_focus(pc,false);
        } else if(pc && obj_handle_is_valid(pc) && party_targeting()){
            party_target_portrait(pc);
        } else {
            party_control_portrait(0);
        }
        return true;
    }
    if(action>=2600 && action<2728){
        modern_party_set_grouped(party_action_obj,modern_party_detached(party_action_obj));return true;
    }
    if(action==1930 || action==1931){party_page+=action==1930?-1:1;if(party_page<0)party_page=0;return true;}
    if(action==1948){
        int64_t obj=party_action_obj;
        if(!party_can_dismiss(obj))return true;
        if(world_question(tr("Renvoyer le familier","Dismiss familiar"),
            tr("Ce familier disparaîtra définitivement. Le renvoyer ?","This familiar will disappear permanently. Dismiss it?"),
            tr("Garder","Keep"),tr("Renvoyer","Dismiss")) && party_can_dismiss(obj)){
            modern_party_set_grouped(obj,true);
            critter_dismiss_familiar(obj);
        }
        return true;
    }
    if(action>=1940 && action<1948){modern_follower_command(party_action_obj,action-1940);return true;}
    if(action<1800 || action>=1928)return false;
    int64_t obj=party_action_obj;
    if(!obj || !obj_handle_is_valid(obj) || !player_is_local_pc_obj(critter_pc_leader_get(obj)))return true;
    if(intgame_mode_get()==INTGAME_MODE_DIALOG)return true;
    if(tactical_active() && intgame_mode_get()==INTGAME_MODE_MAIN){
        if(!combat_shared_turn_select(obj))tactical_camera_focus(obj,false);return true;
    }
    if(!tactical_active() && intgame_mode_get()==INTGAME_MODE_MAIN){
        party_control_portrait(obj);
        return true;
    }
    party_target_portrait(obj);
    return true;
}
static int64_t party_button_object(int action)
{
    if(action>=1800 && action<1800+party_count)return party_members[action-1800];
    if(action>=2600 && action<2600+party_count)return party_members[action-2600];
    if(action>=2800 && action<2800+party_count)return party_members[action-2800];
    return party_menu_obj;
}

/* Whoever a click on the portrait under the pointer would target. */
static int64_t party_aimed(void)
{
    if(modern_gamepad_pointer_parked() || !party_targeting() || party_menu_obj || !party_region(mouse_x,mouse_y))return OBJ_HANDLE_NULL;
    int action=hit(mouse_x,mouse_y);
    return action==2730?player_get_local_pc_obj():action>=1800 && action<1928?party_button_object(action):OBJ_HANDLE_NULL;
}

static void party_open_commands(int64_t obj,float y)
{
    modern_follower_log_menu(obj);
    party_menu_obj=obj;
    party_menu_y=fminf(canvas_h-130-party_menu_rect().h,fmaxf(88,y));
}

static bool party_event(SDL_Event* event)
{
    if(!party_visible()){party_menu_obj=0;party_capture=false;return false;}
    int ww,wh;SDL_GetWindowSize(window,&ww,&wh);if(ww<=0 || wh<=0)return false;
    if(party_menu_obj && (event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) && event->key.scancode==SDL_SCANCODE_ESCAPE){
        if(event->type==SDL_EVENT_KEY_DOWN)party_menu_obj=0;return true;
    }
    if(event->type==SDL_EVENT_MOUSE_MOTION)return party_region(event->motion.x*canvas_w/ww,event->motion.y*canvas_h/wh);
    if(event->type==SDL_EVENT_MOUSE_WHEEL){
        if(!party_region(event->wheel.mouse_x*canvas_w/ww,event->wheel.mouse_y*canvas_h/wh))return false;
        if(!party_menu_obj){float delta=event->wheel.direction==SDL_MOUSEWHEEL_FLIPPED?-event->wheel.y:event->wheel.y;
            if(delta>0 && party_page>0)party_page--;else if(delta<0 && (party_page+1)*party_companion_rows()<party_count)party_page++;}
        return true;
    }
    if(event->type!=SDL_EVENT_MOUSE_BUTTON_DOWN && event->type!=SDL_EVENT_MOUSE_BUTTON_UP)return false;
    float x=event->button.x*canvas_w/ww,y=event->button.y*canvas_h/wh;
    if(event->button.down){
        if(!party_menu_obj && !party_region(x,y))return false;
        party_capture=true;party_pressed=hit(x,y);party_pressed_button=event->button.button;
        party_pressed_obj=party_button_object(party_pressed);
        if(party_menu_obj && !inside(party_menu_rect(),x,y)){party_menu_obj=0;party_pressed=-1;}
        return true;
    }
    if(!party_capture)return false;
    party_capture=false;
    if(event->button.button!=party_pressed_button || party_pressed!=hit(x,y))return true;
    if(!combat_realtime_active() && party_pressed_button==SDL_BUTTON_RIGHT && party_pressed>=1800 && party_pressed<1928){
        party_open_commands(party_pressed_obj,y);
    } else if(party_pressed_button==SDL_BUTTON_LEFT && party_pressed>=1800){
        party_action_obj=party_pressed_obj;pending_action=party_pressed;party_menu_obj=0;
    }
    return true;
}
