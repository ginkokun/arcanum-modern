static void pad_hint(int font,const char* text,SDL_FRect rect,bool center,SDL_Color color);
/* Native controller navigation uses the same action IDs as the visible controls.
 * Inventory coordinates address the engine's inventory adapter, never OS input. */
#include <float.h>
enum {PAD_FOCUS_CAPACITY=512};
typedef struct PadFocus { SDL_FRect rect; int action,x,y; } PadFocus;
static PadFocus pad_focus_nodes[PAD_FOCUS_CAPACITY];
static int pad_focus_count,pad_focus_index=-1,pad_context=-1,pad_draw_context=-1;
static int pad_repeat_direction=-1,pad_radial_slot=-1;
static Uint64 pad_repeat_at,pad_tick_time;
static bool pad_radial,pad_cursor_mode,pad_target_stick_blocked;
static bool pad_owns_pointer; /* No mouse motion has reached the engine since the controller. */
static bool pad_menu_radial;
static int pad_radial_offset;
static const int pad_menu_actions[]={1,0,3,2,5,6,8,9,4};
static const int pad_menu_labels[]={1005,1004,1007,1006,1001,1000,1003,1009,1008};
static int64_t pad_radial_actor,pad_target;
static ObjectID pad_target_id;
static int pad_options_page;
static QuickBinding pad_binding;
static int pad_binding_slot;
static int pad_target_mode;

static bool pad_aiming(void)
{
    int mode=intgame_mode_get();
    return mode==INTGAME_MODE_SPELL || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM;
}

static bool pad_modal(void)
{
    return native_menu() || asking_world || journal || native_panel() || album.pages || portrait_editor.active;
}

/* The engine keeps the controller pointer's last world position, which may be at a
 * screen edge. Ignore it while the pointer is hidden or on another screen, and after
 * the controller is put down until the mouse moves. */
bool modern_gamepad_pointer_parked(void)
{
    if (!enabled) {
        return false;
    }
    if (gamepad.active) {
        return !pad_cursor_mode || pad_radial || pad_modal();
    }
    return pad_owns_pointer;
}

static int pad_screen(void)
{
    int screen=mainmenu_ui_is_active()?100+mainmenu_ui_window_type_get():native_panel();
    if(journal)screen=20;
    if(tutorial_invite && screen==100+MM_WINDOW_MAINMENU)screen=312;
    if(expert_invite)screen=311;
    if(tutorial_choosing)screen=310;
    if(confirming_menu)screen=300;
    if(album.pages)screen=301;
    if(portrait_editor.active)screen=302;
    if(intgame_mode_get()==INTGAME_MODE_QUANTITY)screen=303;
    if(save_directory_open)screen=304+save_directory_phase;
    if(asking_world)screen=313;
    return screen;
}

static void pad_save(void)
{
    FILE* f=fopen("modern-ui/gamepad.ini.tmp","w");if(!f)return;
    fprintf(f,"Enabled=%d\nRumble=%d\nDeadzone=%d\nCursorSpeed=%d\nSwapConfirm=%d\n",
        (int)gamepad.enabled,(int)gamepad.rumble,gamepad.deadzone,gamepad.cursor_speed,
        gamepad.swap_confirm_override?(int)gamepad.swap_confirm:-1);
    if(fclose(f)==0)SDL_RenamePath("modern-ui/gamepad.ini.tmp","modern-ui/gamepad.ini");
}

static void pad_load(void)
{
    gamepad.swap_confirm=false;
    gamepad.swap_confirm_override=false;
    FILE* f=fopen("modern-ui/gamepad.ini","r");
    if(!f){modern_pad_sync_layout(&gamepad);return;}
    char line[128];int value;
    while(fgets(line,sizeof(line),f)) {
        if(sscanf(line,"Enabled=%d",&value)==1 && (value==0 || value==1))gamepad.enabled=value!=0;
        else if(sscanf(line,"Rumble=%d",&value)==1 && (value==0 || value==1))gamepad.rumble=value!=0;
        else if(sscanf(line,"SwapConfirm=%d",&value)==1) {
            if(value==-1)gamepad.swap_confirm_override=false;
            else if(value==0 || value==1){gamepad.swap_confirm_override=true;gamepad.swap_confirm=value!=0;}
        }
        else if(sscanf(line,"Deadzone=%d",&value)==1)gamepad.deadzone=SDL_clamp(value,5,40);
        else if(sscanf(line,"CursorSpeed=%d",&value)==1)gamepad.cursor_speed=SDL_clamp(value,25,200);
    }
    fclose(f);
    modern_pad_sync_layout(&gamepad);
}

static void draw_pad_options(float x,float y,float w,float foot)
{
    const char* connected=gamepad.device?SDL_GetGamepadName(gamepad.device):tr("Aucune manette connectée","No controller connected");
    button_label(0,connected,(SDL_FRect){x,y+42,w,34},false,MUTED);
    if(!pad_options_page) {
        const char* labels[] = { tr("Déplacement / navigation", "Movement / navigation"), tr("Curseur / sélection radiale", "Pointer / radial selection"),
            tr("Valider / interagir", "Confirm / interact"), menu_text(54), key_label(KB_INVENTORY), key_label(KB_COMBAT),
            tr("Raccourcis", "Quick slots"), tr("Roue des menus (maintenir)", "Menu wheel (hold)"), tr("Menu / journal", "Menu / journal"), tr("Dézoomer / zoomer", "Zoom out / in") };
        const char* values[]={"[LS] / [D-pad]","[RS]","[A]","[B]","[X]","[Y]",
            "LB / LB + LT","RB","Start / View","LT / RT"};
        for(int i=0;i<10;i++) {
            float row=y+80+i*MENU_ROW;option_row(x,row,w,labels[i],true);
            pad_hint(0,values[i],(SDL_FRect){x+option_label_width(w),row,w-option_label_width(w),MENU_ROW},false,MENU_IVORY);
        }
    } else {
        option_row(x,y+80,w,tr("Support manette","Gamepad support"),true);
        option_button(option_control(x,y+80,w,MENU_VALUE),463,gamepad.enabled?tr("Activé","Enabled"):tr("Désactivé","Disabled"),false,true);
        option_row(x,y+120,w,tr("Vibrations","Vibration"),true);
        option_button(option_control(x,y+120,w,MENU_VALUE),464,gamepad.rumble?tr("Activées","Enabled"):tr("Désactivées","Disabled"),false,true);
        option_row(x,y+160,w,tr("Valider / Retour","Confirm / Back"),true);
        char value[64];
        const char* confirm_name = pad_button_text(modern_pad_confirm(&gamepad));
        const char* back_name = pad_button_text(modern_pad_back(&gamepad));
        if (!gamepad.swap_confirm_override) {
            snprintf(value, sizeof(value), "Auto (%s / %s)", confirm_name, back_name);
        } else {
            snprintf(value, sizeof(value), "%s / %s", confirm_name, back_name);
        }
        option_button(option_control(x,y+160,w,MENU_VALUE),472,value,false,true);
        snprintf(value,sizeof(value),"%d %%",gamepad.deadzone);
        option_choice(x,y+200,w,tr("Zone morte des sticks","Stick dead zone"),value,465,466,gamepad.deadzone>5,gamepad.deadzone<40,true);
        snprintf(value,sizeof(value),"%d %%",gamepad.cursor_speed);
        option_choice(x,y+240,w,tr("Vitesse du curseur","Pointer speed"),value,467,468,gamepad.cursor_speed>25,gamepad.cursor_speed<200,true);
        char help[1024];
        snprintf(help,sizeof(help),tr("%s : menu d’objet ou raccourci. %s : utiliser ou transférer. L3 : tout prendre, finir le tour ou changer de perso. R3 : cible suivante. Inventaire : LT/RT filtre. Carte : [LS]. %s / %s / Start : passer une vidéo.",
            "%s: item menu or quick slot. %s: use or transfer. L3: take all, end turn or switch member. R3: next target. Inventory: LT/RT filter. Map: [LS]. %s / %s / Start: skip a movie."),
            pad_button_text(SDL_GAMEPAD_BUTTON_WEST),pad_button_text(SDL_GAMEPAD_BUTTON_NORTH),
            pad_button_text(modern_pad_confirm(&gamepad)),pad_button_text(modern_pad_back(&gamepad)));
        char icons[sizeof(help)];
        pad_format_prompt(icons,sizeof(icons),help);
        /* The marks of the buttons do not get smaller with the letters. */
        text_paragraph(0,fmaxf(text_line_height(),28),icons,(SDL_FRect){x,y+294,w,foot-28-MENU_CONTROL-16-y-294},0,MUTED,false);
    }
    menu_pager(canvas_w/2,foot,469,470,pad_options_page,2);
    option_button((SDL_FRect){x+w-240,foot,240,MENU_BUTTON},471,tr("Par défaut","Defaults"),false,true);
}

static bool pad_options_action(int action)
{
    if(action<463 || action>472)return false;
    if(action==463){gamepad.enabled=!gamepad.enabled;modern_pad_barrier(&gamepad);}
    if(action==464)gamepad.rumble=!gamepad.rumble;
    if(action==465 || action==466)gamepad.deadzone=SDL_clamp(gamepad.deadzone+(action==465?-1:1),5,40);
    if(action==467 || action==468)gamepad.cursor_speed=SDL_clamp(gamepad.cursor_speed+(action==467?-25:25),25,200);
    if(action==469 || action==470)pad_options_page=action==469?0:1;
    if (action == 471) {
        gamepad.enabled = gamepad.rumble = true;
        gamepad.deadzone = 18;
        gamepad.cursor_speed = 100;
        gamepad.swap_confirm_override = false;
        modern_pad_sync_layout(&gamepad);
        modern_pad_barrier(&gamepad);
        modern_pad_log("swap-confirm", -1, modern_pad_confirm(&gamepad));
    }
    if (action == 472) {
        bool auto_swap = modern_pad_detect_swap_confirm(&gamepad);
        if (!gamepad.swap_confirm_override) {
            gamepad.swap_confirm_override = true;
            gamepad.swap_confirm = !auto_swap;
        } else if (gamepad.swap_confirm != auto_swap) {
            gamepad.swap_confirm_override = false;
            gamepad.swap_confirm = auto_swap;
        } else {
            gamepad.swap_confirm = !auto_swap;
        }
        modern_pad_barrier(&gamepad);
        modern_pad_log("swap-confirm", gamepad.swap_confirm_override ? (int)gamepad.swap_confirm : -1, modern_pad_confirm(&gamepad));
    }
    if(!gamepad.rumble || !gamepad.enabled)if(gamepad.device)SDL_RumbleGamepad(gamepad.device,0,0,0);
    pad_save();return true;
}

static void pad_focus_add(SDL_FRect rect,int action,int x,int y)
{
    if(pad_focus_count>=PAD_FOCUS_CAPACITY || rect.w<=0 || rect.h<=0)return;
    pad_focus_nodes[pad_focus_count++]=(PadFocus){rect,action,x,y};
}

static bool pad_graphics(void)
{
    return mainmenu_ui_is_active() && mainmenu_ui_window_type_get()==MM_WINDOW_OPTIONS && options_tab<0;
}

static bool pad_options(void)
{
    return !save_directory_open && mainmenu_ui_is_active() && mainmenu_ui_window_type_get()==MM_WINDOW_OPTIONS;
}

static bool pad_sheet(void)
{
    return play_sheet() || (mainmenu_ui_is_active() && mainmenu_ui_window_type_get()==MM_WINDOW_CHAREDIT);
}

/* A value has one focus stop even when one of its arrows is disabled. */
static int pad_value_pair(int action)
{
    if(pad_options()) {
        if(pad_graphics()) {
            if(action==410 || action==411)return 410;
            if(action==412 || action==413)return 412;
            if(action==426 || action==427)return 426;
            if(action==474 || action==475)return 474;
            if (action == EDGE_SCROLL_LESS_ACTION || action == EDGE_SCROLL_MORE_ACTION) {
                return EDGE_SCROLL_LESS_ACTION;
            }
        } else if(options_tab==0 && action>=684 && action<=687)return action&~1;
        else if(options_tab==0 && action>=476 && action<=479) {
            return action<=477?476:478;
        } else if(options_tab<3 && action>=430 && action<446)return 430+(action-430)/2*2;
        else if(options_tab==3 && key_gamepad) {
            if(action==465 || action==466)return 465;
            if(action==467 || action==468)return 467;
        }
    }
    if(pad_sheet() && (action==640 || action==641))return 640;
    if(intgame_mode_get()==INTGAME_MODE_QUANTITY && (action==760 || action==761))return 760;
    return -1;
}

static int pad_row_action(int action)
{
    if(pad_sheet()) {
        if(action>=620 && action<640)return 690+(action-620)/2;
        if(sheet_category==1 && action>=600 && action<608)return 660+(action-600)/2;
    }
    int pair=pad_value_pair(action);
    return pair>=0?pair+1:action;
}

static bool pad_action_available(int action)
{
    for(int i=0;i<button_count;i++)if(buttons[i].action==action)return buttons[i].enabled;
    return false;
}

static void pad_collect_focus(void)
{
    PadFocus previous={.action=-3};
    if(pad_focus_index>=0 && pad_focus_index<pad_focus_count)previous=pad_focus_nodes[pad_focus_index];
    pad_focus_count=0;pad_focus_index=-1;
    for(int i=0;i<button_count;i++)if(buttons[i].enabled) {
        int action=buttons[i].action;
        /* HUD controls behind the dialogue are not part of its focus scope. */
        if(native_panel()==4 && (action<800 || action>823))continue;
        SDL_FRect rect=buttons[i].rect;
        int row=pad_row_action(action);
        if(row!=action || pad_value_pair(action)>=0
            || (pad_sheet() && ((action>=690 && action<700) || (sheet_category==1 && action>=660 && action<664)))) {
            bool exists=false;
            for(int j=0;j<pad_focus_count;j++)if(pad_focus_nodes[j].action==row)exists=true;
            if(exists)continue;
            for(int j=0;j<button_count;j++)if(pad_row_action(buttons[j].action)==row) {
                SDL_FRect other=buttons[j].rect;
                float right=fmaxf(rect.x+rect.w,other.x+other.w);
                float bottom=fmaxf(rect.y+rect.h,other.y+other.h);
                rect.x=fminf(rect.x,other.x);rect.w=right-rect.x;
                rect.y=fminf(rect.y,other.y);rect.h=bottom-rect.y;
            }
            action=row;
        }
        pad_focus_add(rect,action,0,0);
    }
    if(native_panel()==2 && intgame_mode_get()!=INTGAME_MODE_QUANTITY)for(int i=0;i<panel_region_count;i++) {
        PanelRegion* r=&panel_regions[i];if(r->kind!=2)continue;
        int cols=r->w?10:1, rows=r->h?r->h/32:1;
        for(int row=0;row<rows;row++)for(int col=0;col<cols;col++) {
            SDL_FRect cell={r->rect.x+col*r->rect.w/cols,r->rect.y+row*r->rect.h/rows,r->rect.w/cols,r->rect.h/rows};
            pad_focus_add(cell,r->w?-2:-1,r->x+(r->w?col*32+16:0),r->y+(r->h?row*32+16:0));
        }
    }
    int screen=pad_screen();
    for(int i=0;i<pad_focus_count;i++) {
        PadFocus* n=&pad_focus_nodes[i];
        if(screen!=pad_draw_context && tutorial_gamepad && tutorial_step==TUTORIAL_SERVICES
            && n->action==429 && pad_graphics()){pad_focus_index=i;break;}
        /* The arrow just used is now disabled: focus the other one. */
        if (options_page_focus_pending && pad_options() && options_paged()
            && n->action == (options_page ? OPTIONS_PREVIOUS_PAGE_ACTION : OPTIONS_NEXT_PAGE_ACTION)) {
            pad_focus_index = i;
            break;
        }
        if(screen==pad_draw_context && n->action==previous.action && n->x==previous.x && n->y==previous.y){pad_focus_index=i;break;}
    }
    if(tutorial_choosing && screen!=pad_draw_context && gamepad.active && pad_focus_count==2)
        pad_focus_index=1;
    options_page_focus_pending = false;
    pad_draw_context=screen;
    if(pad_focus_index<0 && pad_focus_count)pad_focus_index=0;
}

/* Resolve the same node that Confirm will use before painting the answers. */
static int pad_dialogue_focus(bool new_page)
{
    if(pad_screen()!=4)return -1;
    bool opening=pad_draw_context!=4;
    if(new_page)pad_focus_index=-1;
    pad_collect_focus();
    if(!gamepad.active || !gamepad.enabled || !gamepad.device || pad_cursor_mode || pad_focus_index<0)return -1;
    int action=pad_focus_nodes[pad_focus_index].action;
    if(opening || new_page)modern_pad_log("dialogue-focus",pad_focus_count,action);
    return action;
}

static void pad_sheet_adjust(int dx)
{
    if(pad_cursor_mode || pad_draw_context!=pad_screen()
        || pad_focus_index<0 || pad_focus_index>=pad_focus_count)return;
    int action=pad_focus_nodes[pad_focus_index].action;
    int pair;
    if(action>=690 && action<700)pair=620+(action-690)*2;
    else if(sheet_category==1 && action>=660 && action<664)pair=600+(action-660)*2;
    else if(action==641)pair=640;
    else return;
    int adjust=pair+(dx>0);
    if(pad_action_available(adjust)){
        pending_action=adjust;
        modern_pad_log("sheet-adjust",action,adjust);
    }else modern_pad_log("sheet-adjust-disabled",action,adjust);
}

/* On the painted character sheet the pad goes by the places of the former one. */
static SDL_FRect pad_focus_place(PadFocus node)
{
    return pad_sheet() && game_hero_sheet && !portrait_editor.active?sheet_former_place(node.action,node.rect):node.rect;
}

/* What up and down pass by in the log book. They go along the chapters and on to the size of the letters, or
 * along the marks of the entries and on to the filters and the keys for the pages; left and right lead from
 * one to the other. */
static bool pad_journal_past(int action,int candidate)
{
    bool mark=candidate>=2000 && candidate<2128,tab=candidate>=100 && candidate<108;
    bool filter=(candidate>=210 && candidate<=214) || candidate==2300,size=candidate==202 || candidate==203;
    if(action>=100 && action<108)return mark || filter || (candidate==202 && pad_action_available(203));
    if(action==202 || action==203)return mark || filter;
    return (tab || size) && ((action>=2000 && action<2128) || (action>=210 && action<=214) || action==2300);
}

static void pad_move_focus(int dx,int dy)
{
    SDL_FRect rects[PAD_FOCUS_CAPACITY];
    for(int i=0;i<pad_focus_count;i++)rects[i]=pad_focus_place(pad_focus_nodes[i]);
    int action=pad_focus_index>=0?pad_focus_nodes[pad_focus_index].action:-1,desired=-1;
    int before=pad_focus_index;
    int pair=pad_sheet()?-1:pad_value_pair(action);
    bool toggle=pad_options() && ((pad_graphics() && (action==425 || action==429 || action==DIALOGUE_BACKGROUND_ACTION))
        || (options_tab==0 && (action==447 || action==417 || action==419))
        || (options_tab==1 && action==449)
        || (options_tab==3 && key_gamepad && (action==463 || action==464 || action==472)));
    if(dx && (pair>=0 || toggle)) {
        int adjust=pair>=0?pair+(dx>0):action;
        if(pad_action_available(adjust)) {
            pending_action=adjust;modern_pad_log("value-adjust",pad_screen(),adjust);
        }
        return;
    }
    int panel=native_panel();
    /* Nothing lies to the left of the first page of the schematics but the disciplines. */
    if(panel==7 && action==921 && dx<0 && !pad_action_available(920))return;
    bool rows=pad_options() || pad_sheet() || native_menu() || journal
        || (panel>=5 && panel<=9) || intgame_mode_get()==INTGAME_MODE_QUANTITY;
    if(rows && pad_focus_index>=0) {
        if(pad_options() && dx && (action==446 || action==428 || action==471))return;
        if(dy) {
            /* All rows have one vertical stop, independent of column widths.
             * Footer buttons and tabs retain horizontal navigation. */
            float y=rects[pad_focus_index].y+rects[pad_focus_index].h/2,best=FLT_MAX,across=FLT_MAX;
            for(int i=0;i<pad_focus_count;i++) {
                int candidate=pad_focus_nodes[i].action;
                if(journal && journal_painted() && pad_journal_past(action,candidate))continue;
                /* The found schematics lie between two disciplines: the way up is to the inner one. */
                if(panel==7 && action==924 && candidate==937)continue;
                /* Down to the wheels, not to Accept in the same row. */
                if(panel==7 && candidate==929 && pad_action_available(922))continue;
                if(pad_sheet() && action>=600 && action<690) {
                    if((candidate>=690 && candidate<700) || candidate==3000 || candidate==2420)continue;
                    /* Small differences in bezel height do not create new rows. */
                    if(action>=651 && action<=654 && candidate>=651 && candidate<=654)continue;
                    if(action>=684 && action<=687 && candidate>=684 && candidate<=687)continue;
                }
                float step=(rects[i].y+rects[i].h/2-y)*dy;
                float distance=fabsf(rects[i].x+rects[i].w/2-(rects[pad_focus_index].x+rects[pad_focus_index].w/2));
                if(step>8 && (step<best-1 || (fabsf(step-best)<=1 && distance<across))) {
                    best=step;across=distance;desired=pad_focus_nodes[i].action;
                }
            }
        }
    }
    if(pad_sheet() && dy && action>=690 && action<700) {
        /* Traverse both columns before the skill pane; no +/- detour. */
        const int stats[]={692,693,694,695,696,697,698,699,690,691};
        for(int i=0;i<10;i++)if(stats[i]==action) {
            int row=i+dy;
            desired=row<0?(pad_action_available(2420)?2420:3000):row>=10?651:stats[row];break;
        }
    }
    int next=-1;
    if(desired>=0)for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==desired)next=i;
    bool scrolled=panel==2 && !dx && dy && before>=0 && action==-1 && pad_focus_nodes[before].y==-1
        && inventory_stock_step(&pad_focus_nodes[before].x,dy);
    if(!scrolled)pad_focus_index=next>=0?next:modern_pad_focus(rects,pad_focus_count,pad_focus_index,dx,dy);
    pad_cursor_mode=false;
    if(pad_focus_index>=0) {
        PadFocus* n=&pad_focus_nodes[pad_focus_index];
        mouse_x=n->rect.x+n->rect.w/2;mouse_y=n->rect.y+n->rect.h/2;
        if(n->action<0)panel_mouse_queue(2,n->x,n->y,TIG_MESSAGE_MOUSE_MOVE);
        if(scrolled || pad_focus_index!=before) {
            menu_hover_sound(n->action);
            if(!native_menu() || n->action<500 || n->action>=600)modern_pad_menu_pulse(&gamepad);
            if(pad_sheet() && n->action>=690 && n->action<700)sheet_select_detail(0,n->action-690);
            if(pad_sheet() && sheet_category==1 && n->action>=660 && n->action<664) {
                sheet_selected=sheet_page*4+n->action-660;sheet_select_detail(1,sheet_selected);
            }
            modern_pad_log("focus",pad_screen(),n->action);
            if(n->action<0)modern_pad_log("inventory-cell",n->x,n->y);
        }
    }
}

static void pad_activate_focus(bool secondary)
{
    if(pad_draw_context!=pad_screen())return;
    /* The carried item wins even when the pointer has left the grid. */
    if(secondary && inven_ui_drag_item_obj_get()){
        modern_inventory_gamepad_equip(inven_ui_drag_item_obj_get());
        return;
    }
    if(pad_cursor_mode) {
        /* Pointing is optional: trackpads/mouse can still reach maps and text. */
        int action=hit(mouse_x,mouse_y);
        if(action>=0){if(!secondary)pending_action=action;return;}
        pad_focus_index=-1;
        for(int i=0;i<pad_focus_count;i++)if(inside(pad_focus_nodes[i].rect,mouse_x,mouse_y)) {pad_focus_index=i;break;}
        if(native_panel()==3) {
            int ww,wh;SDL_GetWindowSize(window,&ww,&wh);
            SDL_Event point={0};point.type=SDL_EVENT_MOUSE_BUTTON_DOWN;point.button.button=SDL_BUTTON_LEFT;point.button.down=true;
            point.button.x=mouse_x*ww/canvas_w;point.button.y=mouse_y*wh/canvas_h;
            panels_event(&point);point.type=SDL_EVENT_MOUSE_BUTTON_UP;point.button.down=false;panels_event(&point);return;
        }
    }
    if(pad_focus_index<0 || pad_focus_index>=pad_focus_count)return;
    PadFocus* n=&pad_focus_nodes[pad_focus_index];
    tactical_pressed_actor=combat_input_actor();
    if(n->action>=0) {
        if(!secondary){
            int action=n->action;
            if(pad_sheet() && action==641)return; /* merged +/- row, adjusted with LT */
            if(pad_value_pair(action)>=0 && !pad_action_available(action))action--;
            menu_button_sound(action,TIG_BUTTON_STATE_RELEASED);pending_action=action;modern_pad_log("activate",pad_screen(),action);
        }
    } else {
        int64_t item=modern_inventory_at(n->x,n->y);
        if(n->action==-2 && !inven_ui_drag_item_obj_get() && item && !inventory_match(item))return;
        if(secondary && modern_inventory_gamepad_equip(item))return;
        modern_inventory_gamepad_activate(n->x,n->y,secondary);
    }
}

static void pad_cancel(void)
{
    if(asking_world){pending_action=451;return;}
    if(save_directory_open){save_directory_cancel();return;}
    modern_pad_log("cancel",pad_screen(),intgame_mode_get());
    if(item_menu_valid()){item_menu_close();return;}
    if(party_menu_obj){party_menu_obj=0;return;}
    if(pad_binding.type){pad_binding.type=HOTKEY_NONE;modern_pad_barrier(&gamepad);return;}
    if(pad_radial){pad_radial=false;pad_radial_slot=-1;modern_pad_barrier(&gamepad);return;}
    if(inven_ui_drag_item_obj_get()){sub_575770();return;}
    if(key_edit>=0){key_edit=-1;return;}
    if(!pad_modal()) {
        if(intgame_mode_get()==INTGAME_MODE_SPELL){spell_ui_cancel();return;}
        if(intgame_mode_get()==INTGAME_MODE_SKILL){skill_ui_cancel();return;}
        if(intgame_mode_get()==INTGAME_MODE_ITEM){item_ui_deactivate();return;}
        pad_target=0;modern_map_route_cancel_tracking();follow_walk_stop();modern_pad_barrier(&gamepad);
        return;
    }
    /* Reuse each screen's existing cancel route, without emitting keyboard events. */
    SDL_Event cancel={0};cancel.type=SDL_EVENT_KEY_DOWN;cancel.key.scancode=SDL_SCANCODE_ESCAPE;
    cancel.key.key=SDLK_ESCAPE;
    handle_ui_event(&cancel);
}

static bool pad_world_ready(void)
{
    return enabled && in_game && !pad_pause_request && !pad_modal() && !menu_suspended && !slide_ui_is_active()
        && !tig_movie_is_playing() && !modern_combat_input_blocked() && !SDL_TextInputActive(window)
        && SDL_GetKeyboardFocus()==window;
}

static bool pad_target_valid(int64_t actor)
{
    TigRect rect;
    return pad_target && obj_handle_is_valid(pad_target) && objid_is_equal(pad_target_id,obj_get_id(pad_target))
        && pad_target!=actor && health_actor_visible(pad_target,&rect) && !critter_is_dead(pad_target);
}

static bool pad_target_locked(void)
{
    return gamepad.active && !pad_cursor_mode && pad_target_valid(combat_input_actor());
}

static int64_t pad_locked_portrait(void)
{
    return pad_target_locked() ? pad_target : OBJ_HANDLE_NULL;
}

/* In a fight the pointer leaves from the target chosen with R3, not from
 * wherever it was before: the way to the panel is then always the same. */
static void pad_pointer_from_target(void)
{
    TigRect rect;
    if(!combat_panel_active() || !pad_target_locked() || !health_actor_visible(pad_target,&rect))return;
    mouse_x=SDL_clamp((rect.x+rect.width/2.0f)*canvas_w/hrp_iso_window_width_get(),0,canvas_w-1);
    mouse_y=SDL_clamp((rect.y+rect.height/2.0f)*canvas_h/hrp_iso_window_height_get(),0,canvas_h-1);
}

static void pad_cycle_target(void)
{
    int64_t actor=combat_input_actor();if(!actor)return;
    ObjectList list;object_list_vicinity(actor,OBJ_TM_CRITTER,&list);
    int64_t candidates[128];int count=0;
    bool turns=combat_turn_based_is_active();
    bool fighting=turns || combat_critter_is_combat_mode_active(actor);
    int early=0,skipped=0;
    for(ObjectNode* n=list.head;n && count<128;n=n->next) {
        int64_t obj=n->obj;TigRect rect;
        if(obj==actor || player_is_local_pc_obj(obj) || critter_pc_leader_get(obj)==player_get_local_pc_obj()
            || critter_is_dead(obj) || !health_actor_visible(obj,&rect))continue;
        /* On the opening turn an enemy can already be attacking the party
         * before its first action sets OCF_COMBAT_MODE_ACTIVE. */
        if(fighting && !combat_critter_is_combat_mode_active(obj)) {
            if(!turns || !combat_attacks_party(obj,actor)){skipped++;continue;}
            early++;
        }
        candidates[count++]=obj;
    }
    object_list_destroy(&list);
    /* Stable order prevents the linked-list order from changing the cycle. */
    for(int i=1;i<count;i++){int64_t value=candidates[i];int j=i;while(j>0 && candidates[j-1]>value){candidates[j]=candidates[j-1];j--;}candidates[j]=value;}
    int next=0;
    for(int i=0;i<count;i++)if(candidates[i]==pad_target)next=(i+1)%count;
    pad_target=count?candidates[next]:0;
    if(pad_target)pad_target_id=obj_get_id(pad_target);
    pad_cursor_mode=false;pad_target_stick_blocked=true;
    if(turns) {
        // Reveal the selected portrait even when the order spans several pages.
        for(int i=0;pad_target && i<tactical_count;i++) {
            if(tactical_order_actor(i)==pad_target){tactical_page=i/10;break;}
        }
        tactical_has_preview=false;
        tactical_preview_time=0;
        modern_pad_log("target-turn-inactive",early,skipped);
    }
    modern_pad_log("target-cycle",count,count?next:-1);
}

static int64_t pad_front_target(int64_t actor);
static bool pad_combat_preview(ModernCombatPreview* preview)
{
    int64_t portrait=modern_portrait_target();
    if(portrait)return modern_combat_preview_at(preview,0,0,portrait);
    int64_t actor=combat_input_actor();
    /* Without a pointer or a chosen target, Confirm acts on what is just ahead. */
    if(!pad_cursor_mode && !pad_target_valid(actor) && intgame_mode_get()==INTGAME_MODE_MAIN) {
        int64_t ahead=pad_front_target(actor);
        return ahead && modern_combat_preview_at(preview,0,0,ahead);
    }
    return modern_combat_preview_at(preview,(int)(mouse_x*hrp_iso_window_width_get()/canvas_w),
        (int)(mouse_y*hrp_iso_window_height_get()/canvas_h),pad_target_valid(combat_input_actor())?pad_target:0);
}

static int64_t pad_front_target(int64_t actor)
{
    if(!actor || !obj_handle_is_valid(actor))return 0;
    int64_t from=obj_field_int64_get(actor,OBJ_F_LOCATION),ahead;
    int rotation=tig_art_id_rotation_get(obj_field_int32_get(actor,OBJ_F_CURRENT_AID));
    if(!location_in_dir(from,rotation,&ahead))return 0;
    float fx=LOCATION_GET_X(ahead)-LOCATION_GET_X(from),fy=LOCATION_GET_Y(ahead)-LOCATION_GET_Y(from);
    float best=1000;int64_t selected=0;
    /* The preview and Confirm only need tiles within three steps. */
    int64_t x=LOCATION_GET_X(from),y=LOCATION_GET_Y(from),limit_x,limit_y;
    location_limits_get(&limit_x,&limit_y);
    LocRect nearby={SDL_max(0,x-3),SDL_max(0,y-3),SDL_min(limit_x-1,x+3),SDL_min(limit_y-1,y+3)};
    ObjectList list;object_list_rect(&nearby,OBJ_TM_CRITTER|OBJ_TM_CONTAINER|OBJ_TM_PORTAL|OBJ_TM_ITEM|OBJ_TM_SCENERY,&list);
    for(ObjectNode* n=list.head;n;n=n->next) {
        int64_t obj=n->obj;
        if(obj_field_int32_get(obj,OBJ_F_TYPE)==OBJ_TYPE_SCENERY) {
            Script use;obj_arrayfield_script_get(obj,OBJ_F_SCRIPTS_IDX,SAP_USE,&use);
            if(!use.num)continue;
        }
        if(obj==actor || (obj_field_int32_get(obj,OBJ_F_FLAGS)&(OF_OFF|OF_DESTROYED|OF_EXTINCT|OF_DONTDRAW|OF_INVISIBLE|OF_CLICK_THROUGH)))continue;
        if(obj_field_int32_get(obj,OBJ_F_SPELL_FLAGS)&OSF_INVISIBLE)continue;
        if(obj_type_is_critter(obj_field_int32_get(obj,OBJ_F_TYPE)) && critter_is_concealed(obj))continue;
        int64_t tile=obj_field_int64_get(obj,OBJ_F_LOCATION);
        float dx=(int64_t)LOCATION_GET_X(tile)-(int64_t)LOCATION_GET_X(from),dy=(int64_t)LOCATION_GET_Y(tile)-(int64_t)LOCATION_GET_Y(from);
        float distance=dx*dx+dy*dy,dot=dx*fx+dy*fy,side=dx*fy-dy*fx;
        if(distance>9 || (distance>0 && (dot<=0 || dot*dot<0.5f*distance*(fx*fx+fy*fy))))continue;
        if(roof_is_covered_loc(tile,true))continue;
        TigRect rect;object_get_rect(obj,0,&rect);
        if(rect.width<=0 || rect.height<=0 || rect.x>=hrp_iso_window_width_get() || rect.y>=hrp_iso_window_height_get()
            || rect.x+rect.width<=0 || rect.y+rect.height<=0)continue;
        float score=distance+side*side;
        if(score>best || (score==best && selected && obj>selected))continue;
        /* Never select a nearby object that requires a detour around a wall. */
        AnimPath path;
        if(location_dist(from,tile)>1 && (!anim_preview_path(actor,tile,true,&path) || path.max>3))continue;
        best=score;selected=obj;
    }
    object_list_destroy(&list);return selected;
}

// Capture the same identity and targeting mode as a mouse press. The
// initiative order is refreshed before the queued action is dispatched.
static bool pad_portrait_action(int action,bool look)
{
    if(action<1200 || action>=1328 || !tactical_active())return false;
    if(!portrait_target_press(look?SDL_BUTTON_RIGHT:SDL_BUTTON_LEFT,action))return false;
    tactical_pressed_actor=combat_input_actor();
    pending_action=action;
    return true;
}

static void pad_world_activate(void)
{
    int64_t actor=combat_input_actor();
    if(!actor || !critter_is_active(actor))return;
    if(pad_cursor_mode && hud_region(mouse_x,mouse_y)) {
        int action=hit(mouse_x,mouse_y);
        if(pad_portrait_action(action,false))return;
        if(party_region(mouse_x,mouse_y)){
            party_action_obj=party_button_object(action);
            party_menu_obj=0;
        }
        if(action>=0){tactical_pressed_actor=actor;pending_action=action;}
        return;
    }
    if(!pad_cursor_mode && !pad_target_valid(actor) && intgame_mode_get()==INTGAME_MODE_MAIN) {
        int64_t object=pad_front_target(actor);
        if(!object || (tactical_active() && !combat_input_ready(actor))){modern_pad_log("interact-miss",intgame_mode_get(),0);return;}
        follow_walk_stop();modern_map_route_cancel_tracking();modern_pad_barrier(&gamepad);
        TargetDescriptor target={.obj=object,.is_loc=false};sub_54EA80(&target);
        modern_pad_log("interact-ahead",intgame_mode_get(),obj_field_int32_get(object,OBJ_F_TYPE));
        return;
    }
    if(tactical_active() && !combat_input_ready(actor))return;
    follow_walk_stop();modern_map_route_cancel_tracking();modern_pad_barrier(&gamepad);
    if(pad_target_valid(actor)) {
        TargetDescriptor target={.obj=pad_target,.is_loc=false};sub_54EA80(&target);
    } else modern_intgame_gamepad_point((int)(mouse_x*hrp_iso_window_width_get()/canvas_w),
        (int)(mouse_y*hrp_iso_window_height_get()/canvas_h));
}

/* Dispatch the visible tab's own action and keep focus on it after redraw. */
static void pad_select_tab(int action)
{
    for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==action) {
        pad_focus_index=i;
        pad_cursor_mode=false;
        SDL_FRect r=pad_focus_nodes[i].rect;
        mouse_x=r.x+r.w/2;mouse_y=r.y+r.h/2;
        pad_activate_focus(false);
        return;
    }
}

static bool pad_cycle_menu(int step)
{
    if(pad_draw_context!=pad_screen() || confirming_menu || tutorial_choosing || expert_invite
        || portrait_editor.active || album.pages || save_directory_open)return true;
    if(journal) {
        pad_select_tab(100+(chapter+step+8)%8);
        return true;
    }
    if(native_panel()==7) {
        ModernSchematic scheme;
        if(modern_schematic_state(&scheme))pad_select_tab(930+(scheme.tech+step+8)%8);
        return true;
    }
    if(native_panel()==5 && selector==1) {
        int page=step>0?1111:1110;
        if(pad_action_available(page))pending_action=page;
        return true;
    }
    if(!native_menu())return false;
    int type=mainmenu_ui_window_type_get();
    if(type==MM_WINDOW_OPTIONS) {
        if(modern_graphics.deadline || key_edit>=0)return true;
        /* Visit the other page of the tab before leaving it. */
        if (options_paged() && (pad_focus_index < 0 || pad_focus_nodes[pad_focus_index].action != options_actions[options_tab + 1])) {
            int page = step > 0 ? OPTIONS_NEXT_PAGE_ACTION : OPTIONS_PREVIOUS_PAGE_ACTION;
            if (pad_action_available(page)) {
                pending_action = page;
                return true;
            }
        }
        if(options_tab==3 && (pad_focus_index<0 || pad_focus_nodes[pad_focus_index].action!=418)) {
            int page=key_gamepad?(step>0?470:469):(step>0?420:419);
            if(pad_action_available(page)) {
                key_options_action(page);
                return true;
            }
        }
        pad_select_tab(options_actions[(options_tab+1+step+5)%5]);
        return true;
    }
    if(type==MM_WINDOW_NEW_CHAR || type==MM_WINDOW_PREGEN_CHAR) {
        if(background_editor) {
            const int actions[]={593,618,619,594};
            int tab=background_equipment?3:SDL_min(2,background_rules_mode);
            pad_select_tab(actions[(tab+step+4)%4]);
        } else pad_select_tab(530+(description_tab+step+3)%3);
        return true;
    }
    if(type==MM_WINDOW_MAINMENU || type==MM_WINDOW_SINGLE_PLAYER || type==MM_WINDOW_PICK_NEW_OR_PREGEN
        || type==MM_WINDOW_MAINMENU_IN_PLAY || type==MM_WINDOW_MAINMENU_IN_PLAY_LOCKED) {
        /* These menus have a vertical list. Never execute a choice on a shoulder press. */
        if(pad_focus_count>1) {
            pad_focus_index=(pad_focus_index+step+pad_focus_count)%pad_focus_count;
            pad_cursor_mode=false;
            PadFocus* node=&pad_focus_nodes[pad_focus_index];
            mouse_x=node->rect.x+node->rect.w/2;mouse_y=node->rect.y+node->rect.h/2;
            menu_hover_sound(node->action);
        }
        return true;
    }
    return false;
}

static bool pad_inventory_switch_member(bool next)
{
    if (!inventory_switch_member(next, false)) return false;
    pad_focus_index = -1;
    modern_pad_menu_pulse(&gamepad);
    return true;
}

/* Attributes, points to spend, then skills. */
static void pad_sheet_section(bool next)
{
    int action=pad_focus_index>=0?pad_focus_nodes[pad_focus_index].action:-1;
    int section=action>=690 && action<696?0:action>=696 && action<700?1:2;
    const int starts[]={692,696,651};int desired=starts[(section+(next?1:2))%3];
    for(int i=0;i<pad_focus_count;i++)if(pad_focus_nodes[i].action==desired) {
        pad_focus_index=i;pad_cursor_mode=false;modern_pad_menu_pulse(&gamepad);
        modern_pad_log("sheet-section",section,desired);break;
    }
}

/* The item under the pointer in a character's own bag or equipment. */
static int64_t pad_inventory_item(void)
{
    for(int i=0;native_panel()==2 && i<panel_region_count;i++) {
        PanelRegion* r=&panel_regions[i];
        if(r->kind!=2 || !inside(r->rect,mouse_x,mouse_y))continue;
        int64_t item=modern_inventory_at(r->x+(mouse_x-r->rect.x)*r->w/r->rect.w,r->y+(mouse_y-r->rect.y)*r->h/r->rect.h);
        return item && (!r->w || inventory_match(item))?item:0;
    }
    return 0;
}

/* Up and down move, A chooses, X closes. Y and the pointer wait until it is closed. */
static void pad_item_menu_tick(Uint32 pressed,Uint64 now)
{
    Uint32 directions=gamepad.held|pressed;
    int dy=directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP)?-1:directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN)?1:0;
    if(!dy && gamepad.left.length>0.45f && fabsf(gamepad.left.y)>=fabsf(gamepad.left.x))dy=gamepad.left.y<0?-1:1;
    int direction=dy?(dy+1)*3+1:-1;
    if(dy && (direction!=pad_repeat_direction || now>=pad_repeat_at)) {
        item_menu_step(dy);pad_repeat_at=now+(direction!=pad_repeat_direction?350:110);
    }
    pad_repeat_direction=direction;
    if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER))item_menu_turn(-1);
    if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER))item_menu_turn(1);
    if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_WEST)){item_menu_close();return;}
    if(!(pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))) || !item_menu_confirm())return;
    modern_pad_log("item-menu",pad_screen(),item_menu.choice);
    if(item_menu.choice==ITEM_MENU_ASSIGN) {
        pad_binding=(QuickBinding){.type=HOTKEY_ITEM,.item=item_menu.item,.actor=item_menu.actor,.slot=-1};
        pad_binding_slot=0;item_menu_close();
    }
    /* item_menu_tick runs the other options. */
    modern_pad_barrier(&gamepad);
}

static void pad_ui_tick(void)
{
    Uint64 now=SDL_GetTicks();
    float seconds=pad_tick_time?fminf((now-pad_tick_time)/1000.0f,0.05f):0;
    pad_tick_time=now;
    modern_pad_sample(&gamepad,SDL_GetKeyboardFocus()==window);
    int screen=pad_screen();
    if(screen!=pad_context || !enabled || (menu_suspended && !confirming_menu) || tig_movie_is_playing() || slide_ui_is_active()) {
        pad_context=screen;pad_radial=false;pad_radial_slot=-1;pad_repeat_direction=-1;pad_target=0;pad_cursor_mode=false;
        pad_target_stick_blocked=false;pad_binding.type=HOTKEY_NONE;modern_pad_barrier(&gamepad);return;
    }
    if(!gamepad.enabled || !gamepad.focused || !gamepad.device) {
        pad_radial=false;pad_target=0;pad_target_stick_blocked=false;pad_binding.type=HOTKEY_NONE;return;
    }
    Uint32 pressed=gamepad.pressed,released=gamepad.released;
    modern_pad_clear_edges(&gamepad);
    if(!gamepad.active){pad_radial=false;return;}
    pad_owns_pointer = true;
    if(pressed&PAD_BUTTON(modern_pad_back(&gamepad))){pad_cancel();return;}
    if(tutorial_pad_visible && tutorial_next_rect.w>0 && !native_menu() && !pad_radial && !pad_binding.type
        && ((pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_BACK)) ||
            ((pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))) && pad_cursor_mode && inside(tutorial_next_rect,mouse_x,mouse_y)))){
        tutorial_skip=true;
        modern_pad_barrier(&gamepad);
        return;
    }
    if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_START)) {
        if(pad_modal())pad_cancel();
        else if(in_game) {
            pad_radial=false;pad_pause_request=true;pending_action=-1;
            follow_walk_stop();modern_pad_barrier(&gamepad);
            modern_pad_log("pause-request",pad_screen(),intgame_mode_get());
        }
        return;
    }
    bool modal=pad_modal();
    static int navigation=-1;
    int navigation_now=(native_panel()==3 && gamepad.left.length>0.05f?1:0)
        |(gamepad.left_trigger?2:0)|(gamepad.right_trigger?4:0);
    if(navigation_now!=navigation){modern_pad_log("navigation",screen,navigation_now);navigation=navigation_now;}
    int mode=intgame_mode_get();
    if(!asking_world && mode!=pad_target_mode) {
        pad_target_mode=mode;
        if(pad_aiming()) {
            pad_cursor_mode=true;pad_target=0;mouse_x=canvas_w/2;mouse_y=canvas_h/2;
            modern_pad_log("aim",screen,mode);
        }
    }
    /* Leaving combat is not an actor action: native threat checks still apply. */
    if(!modal && in_game && !menu_suspended && !slide_ui_is_active()
        && (pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_NORTH))) {
        if(pad_cursor_mode && !pad_radial && tactical_active() && hud_region(mouse_x,mouse_y)
            && pad_portrait_action(hit(mouse_x,mouse_y),true))return;
        if(pad_cursor_mode && !combat_realtime_active() && party_region(mouse_x,mouse_y)){
            int action=hit(mouse_x,mouse_y);
            if(action>=1800 && action<1800+party_count){
                party_open_commands(party_button_object(action),mouse_y);
                return;
            }
        }
        modern_intgame_gamepad_combat();modern_pad_log("combat-toggle",screen,combat_turn_based_is_active());return;
    }
    if(item_menu_valid()){pad_item_menu_tick(pressed,now);return;}
    if(pad_binding.type) {
        int sector=modern_pad_sector(gamepad.right.length>0.35f?gamepad.right:gamepad.left,10);
        if(sector>=0)pad_binding_slot=sector;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT))pad_binding_slot=(pad_binding_slot+1)%10;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT))pad_binding_slot=(pad_binding_slot+9)%10;
        if(pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))) {
            pad_binding.slot=pad_binding_slot+(gamepad.left_trigger?10:0);binding_pending=pad_binding;
            modern_pad_log("bind",pad_binding.type,pad_binding.slot);
            pad_binding.type=HOTKEY_NONE;modern_pad_barrier(&gamepad);
        }
        return;
    }
    if(modal && native_panel()==2 && (pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_STICK))
        && pad_draw_context==screen && intgame_mode_get()!=INTGAME_MODE_QUANTITY && pad_action_available(2407)) {
        ModernInventory inv;
        if(modern_inventory_state(&inv) && inv.mode==INVEN_UI_MODE_LOOT && inv.transfer_all) {
            pending_action=2407;
            modern_pad_log("loot-all",screen,pending_action);
            return;
        }
    }
    if(modal && (native_panel()==2 || native_panel()==5) && (pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_WEST))) {
        if(!pad_cursor_mode && pad_focus_index>=0) {
            SDL_FRect r=pad_focus_nodes[pad_focus_index].rect;mouse_x=r.x+r.w/2;mouse_y=r.y+r.h/2;
        }
        pad_binding=binding_hover();pad_binding_slot=0;
        /* In one's own inventory the quick slot is one of the item's options. */
        if(item_menu_open_pad(pad_inventory_item(),pad_binding.type==HOTKEY_ITEM)) {
            pad_binding.type=HOTKEY_NONE;modern_pad_log("item-menu-open",screen,item_menu.focus);
            modern_pad_barrier(&gamepad);return;
        }
        int64_t carried=inven_ui_drag_item_obj_get(),owner;
        if(carried && item_parent(carried,&owner) && owner==combat_input_actor())
            pad_binding=(QuickBinding){.type=HOTKEY_ITEM,.item=carried,.actor=owner};
        if(pad_binding.type){modern_pad_log("bind-open",screen,pad_binding.type);modern_pad_barrier(&gamepad);return;}
    }
    if(!modal && pad_world_ready()) {
        bool resizing=fight_log_drag_controller(pad_cursor_mode && (pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))),
            (gamepad.held&PAD_BUTTON(modern_pad_confirm(&gamepad)))!=0);
        if(!pad_radial && (pressed&(PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER)|PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER)))) {
            pad_menu_radial=(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER))!=0;
            pad_radial=true;pad_radial_slot=-1;pad_radial_actor=combat_input_actor();pad_radial_offset=0;
            follow_walk_stop();
        }
        if(pad_radial) {
            pad_radial_offset=!pad_menu_radial && gamepad.left_trigger?10:0;
            int slot=modern_pad_sector(gamepad.right.length>0.35f?gamepad.right:gamepad.left,pad_menu_radial?9:10);
            if(slot>=0)pad_radial_slot=slot;
            if(released&PAD_BUTTON(pad_menu_radial?SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER:SDL_GAMEPAD_BUTTON_LEFT_SHOULDER)) {
                pad_radial=false;
                if(pad_radial_slot>=0 && pad_radial_actor==combat_input_actor()) {
                    tactical_pressed_actor=pad_radial_actor;
                    pending_action=pad_menu_radial?pad_menu_actions[pad_radial_slot]:300+pad_radial_offset+pad_radial_slot;
                    if(tactical_active() && pending_action==1)pending_action=1105;
                    if(tactical_active() && pending_action==2)pending_action=1104;
                    modern_pad_log("wheel-action",pad_menu_radial,pending_action);
                }
                modern_pad_barrier(&gamepad);
            }
            return;
        }
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_STICK))pad_cycle_target();
        if(!tactical_active() && !pad_aiming() && gamepad.left.length>0.1f) {
            pad_cursor_mode=false;
            if(!combat_critter_is_combat_mode_active(combat_input_actor()))pad_target=0;
        }
        if(!resizing && (pressed&PAD_BUTTON(modern_pad_confirm(&gamepad))))pad_world_activate();
        tactical_pressed_actor=combat_input_actor();
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_WEST))pending_action=tactical_active()?1104:2;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_BACK))pending_action=0;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_STICK)) {
            if(tactical_active())pending_action=1100;
            else if(party_count>0 && !combat_realtime_active() && intgame_mode_get()==INTGAME_MODE_MAIN) {
                int64_t current=modern_party_selected();
                int slot=0;
                if(current) {
                    for(int i=0;i<party_count;i++)if(party_members[i]==current){slot=i+1;break;}
                }
                int total=party_count+1;
                int target_slot=slot;
                for(int step=1;step<=total;step++) {
                    int candidate=(slot+step)%total;
                    if(candidate==0 || critter_is_active(party_members[candidate-1])) {
                        target_slot=candidate;
                        break;
                    }
                }
                if(target_slot!=slot) {
                    follow_walk_stop();
                    if(target_slot==0)party_control_portrait(0);
                    else {
                        party_control_portrait(party_members[target_slot-1]);
                        int comp_rows=party_companion_rows();
                        if(comp_rows>0)party_page=(target_slot-1)/comp_rows;
                    }
                    modern_pad_menu_pulse(&gamepad);
                    modern_pad_log("party-cycle",target_slot,party_count);
                }
            }
        }
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP))pending_action=0;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT))pending_action=tactical_active()?1105:1;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT))pending_action=3;
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN))pending_action=tactical_active()?1104:2;
    }
    if(modal) {
        int dx=0,dy=0;
        Uint32 directions=gamepad.held|pressed;
        if(directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT))dx=-1;
        if(directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT))dx=1;
        if(directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_UP))dy=-1;
        if(directions&PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_DOWN))dy=1;
        if(native_panel()==3 && memo_edit<0 && gamepad.left.length>0.05f) {
            map_pan_x+=gamepad.left.x*seconds*700;map_pan_y+=gamepad.left.y*seconds*700;
        }
        if(!dx && !dy && native_panel()!=3 && gamepad.left.length>0.45f) {
            if(fabsf(gamepad.left.x)>fabsf(gamepad.left.y))dx=gamepad.left.x<0?-1:1;
            else dy=gamepad.left.y<0?-1:1;
        }
        int direction=dx || dy?(dy+1)*3+dx+1:-1;
        /* Spend at most one point per stroke. Squeezing LT during navigation
         * or releasing it before the direction must not trigger another action. */
        const int sheet_stroke=9; /* above the eight encoded directions */
        if(direction>=0 && pad_sheet() && (gamepad.left_trigger || pad_repeat_direction==sheet_stroke)){
            if(pad_repeat_direction<0 && dx && !dy)pad_sheet_adjust(dx);
            direction=sheet_stroke;
        }else if(direction>=0 && (direction!=pad_repeat_direction || now>=pad_repeat_at)) {
            pad_move_focus(dx,dy);pad_repeat_at=now+(direction!=pad_repeat_direction?350:110);
        }
        pad_repeat_direction=direction;
        if(pressed&PAD_BUTTON(modern_pad_confirm(&gamepad)))pad_activate_focus(false);
        if(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_NORTH) && native_panel()==2)pad_activate_focus(true);
        if(pressed&(PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER)|PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER))) {
            bool next=(pressed&PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER))!=0;
            SDL_Event page={0};page.type=SDL_EVENT_KEY_DOWN;page.key.scancode=next?SDL_SCANCODE_PAGEDOWN:SDL_SCANCODE_PAGEUP;
            if(pad_cycle_menu(next?1:-1))return;
            if(native_panel()==1 && pad_draw_context==screen && pad_action_available(2420)) {
                pending_action=next?2420:2421;pad_focus_index=-1;modern_pad_menu_pulse(&gamepad);
                return;
            }
            if(pad_sheet()) {
                pad_sheet_section(next);
            } else if(native_panel()==2) {
                if(!pad_inventory_switch_member(next))inventory_scroll(next?1:-1);
            }
            else handle_ui_event(&page);
        }
    }
    /* Clicking the stick often deflects it. Require release and neutral before
     * pointer motion may replace a deliberately selected actor. */
    if(pad_target_stick_blocked && gamepad.right.length<=0.05f
        && !(gamepad.held&PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_STICK)))pad_target_stick_blocked=false;
    /* A question has one ring for its answers and no second choice beside it. */
    if(!pad_target_stick_blocked && !asking_world && gamepad.right.length>0.05f) {
        pad_pointer_from_target();
        pad_cursor_mode=true;pad_target=0;
        mouse_x=SDL_clamp(mouse_x+gamepad.right.x*seconds*800*gamepad.cursor_speed/100,0,canvas_w-1);
        mouse_y=SDL_clamp(mouse_y+gamepad.right.y*seconds*800*gamepad.cursor_speed/100,0,canvas_h-1);
    }
    static bool pad_prev_lt, pad_prev_rt;
    bool lt_edge = gamepad.left_trigger && !pad_prev_lt;
    bool rt_edge = gamepad.right_trigger && !pad_prev_rt;
    pad_prev_lt = gamepad.left_trigger;
    pad_prev_rt = gamepad.right_trigger;
    if(!pad_radial && native_panel()==2 && intgame_mode_get()!=INTGAME_MODE_QUANTITY && (lt_edge || rt_edge)) {
        bool next = rt_edge && !lt_edge;
        inventory_search_focus(false);
        inventory_filter = (inventory_filter + (next ? 1 : 4)) % 5;
        modern_pad_menu_pulse(&gamepad);
        modern_pad_log("inv-filter", inventory_filter, next);
    } else if(!pad_radial && native_panel()==1 && rt_edge && pad_action_available(2420)) {
        /* The shoulder buttons change member here. */
        pad_sheet_section(true);
    } else if(!pad_radial && (gamepad.left_trigger || gamepad.right_trigger)) {
        float amount=(gamepad.right_trigger?1.0f:0)-(gamepad.left_trigger?1.0f:0);
        if(native_panel()==3)map_zoom(powf(2,amount*seconds),map_destination.x+map_destination.w/2,map_destination.y+map_destination.h/2);
        else if(!modal && world_zoom_allowed()) {
            float minimum=fmaxf(.5f,fmaxf(zoom_base_width/4096.0f,zoom_base_height/4096.0f));
            float maximum=fminf(zoom_base_width/800.0f,zoom_base_height/600.0f);
            world_zoom=SDL_clamp(world_zoom*powf(2,amount*seconds),minimum,maximum);
            zoom_anchor_x=zoom_anchor_y=.5f;zoom_pending=true;
        }
    }
    if(!modal && pad_cursor_mode && !hud_region(mouse_x,mouse_y))
        modern_intgame_gamepad_hover((int)(mouse_x*hrp_iso_window_width_get()/canvas_w),(int)(mouse_y*hrp_iso_window_height_get()/canvas_h));
}

static void pad_glyph(SDL_FRect r,SDL_GamepadButton button)
{
    float size=fminf(r.w,r.h);
    pad_mark_draw(pad_button_mark(button),(SDL_FRect){r.x+(r.w-size)/2,r.y+(r.h-size)/2,size,size},GOLD);
}

static void pad_hint(int font,const char* text,SDL_FRect rect,bool center,SDL_Color color)
{
    char line[1024];
    pad_format_prompt(line,sizeof(line),text);
    button_label(font,line,rect,center,color);
}

#include "modern_gamepad_wheel.inc"

static SDL_Texture* pad_silhouette_tex;
static tig_art_id_t pad_silhouette_art_id = TIG_ART_ID_INVALID;
static unsigned int pad_silhouette_flip;
static int pad_silhouette_w;
static int pad_silhouette_h;
static Uint32 pad_silhouette_tint;

static void pad_silhouette_reset(void)
{
    if(pad_silhouette_tex) {
        SDL_DestroyTexture(pad_silhouette_tex);
        pad_silhouette_tex = NULL;
    }
    pad_silhouette_art_id = TIG_ART_ID_INVALID;
    pad_silhouette_flip = 0;
    pad_silhouette_w = 0;
    pad_silhouette_h = 0;
    pad_silhouette_tint = 0;
}

static void pad_draw_silhouette(int64_t obj, TigRect rect, float sx, float sy, SDL_Color tint)
{
    const int pad = 2;
    SDL_FRect fallback = {rect.x * sx - 3, rect.y * sy - 3, rect.width * sx + 6, rect.height * sy + 6};
    if(fight_log_covers(fallback))return;
    if(rect.width <= 0 || rect.height <= 0 || rect.width > 512 || rect.height > 512) {
        outline(fallback, tint);
        return;
    }
    TigArtBlitInfo bi = {0};
    object_setup_blit(obj, &bi);
    unsigned int flip = bi.flags & (TIG_ART_BLT_FLIP_X | TIG_ART_BLT_FLIP_Y);
    Uint32 tint_key = ((Uint32)tint.r << 24) | ((Uint32)tint.g << 16) | ((Uint32)tint.b << 8) | tint.a;
    if(!(pad_silhouette_tex && pad_silhouette_art_id == bi.art_id && pad_silhouette_flip == flip
        && pad_silhouette_w == rect.width && pad_silhouette_h == rect.height && pad_silhouette_tint == tint_key)) {
        TigArtFrameData frame_data;
        if(tig_art_frame_data(bi.art_id, &frame_data) != TIG_OK || frame_data.width <= 0 || frame_data.height <= 0) {
            outline(fallback, tint);
            return;
        }
        TigVideoBufferCreateInfo ci = {0};
        ci.width = rect.width;
        ci.height = rect.height;
        ci.background_color = 0x00FF00FFu;
        TigVideoBuffer* vb = NULL;
        if(tig_video_buffer_create(&ci, &vb) != TIG_OK || !vb) {
            outline(fallback, tint);
            return;
        }
        TigRect src_r = {0, 0, frame_data.width, frame_data.height};
        TigRect dst_r = {0, 0, rect.width, rect.height};
        TigArtBlitInfo mask_bi = {0};
        mask_bi.art_id = bi.art_id;
        mask_bi.flags = flip | TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL;
        mask_bi.color = tig_color_make(0, 0, 0);
        mask_bi.src_rect = &src_r;
        mask_bi.dst_rect = &dst_r;
        mask_bi.dst_video_buffer = vb;
        if(tig_art_blit(&mask_bi) != TIG_OK || tig_video_buffer_lock(vb) != TIG_OK) {
            tig_video_buffer_destroy(vb);
            outline(fallback, tint);
            return;
        }
        TigVideoBufferData vbd = {0};
        if(tig_video_buffer_data(vb, &vbd) != TIG_OK || !vbd.pixels || vbd.pitch <= 0) {
            tig_video_buffer_unlock(vb);
            tig_video_buffer_destroy(vb);
            outline(fallback, tint);
            return;
        }
        int w = rect.width, h = rect.height;
        uint8_t* mask = (uint8_t*)calloc((size_t)w * (size_t)h, 1);
        if(!mask) {
            tig_video_buffer_unlock(vb);
            tig_video_buffer_destroy(vb);
            outline(fallback, tint);
            return;
        }
        int opaque_count = 0;
        for(int y = 0; y < h; y++) {
            const uint32_t* row = (const uint32_t*)((const uint8_t*)vbd.pixels + (size_t)y * (size_t)vbd.pitch);
            for(int x = 0; x < w; x++) {
                if((row[x] & 0x00FFFFFFu) != 0x00FF00FFu) {
                    mask[y * w + x] = 1;
                    opaque_count++;
                }
            }
        }
        tig_video_buffer_unlock(vb);
        tig_video_buffer_destroy(vb);
        if(opaque_count == 0) {
            free(mask);
            outline(fallback, tint);
            return;
        }
        int ow = w + pad * 2, oh = h + pad * 2;
        uint8_t* rgba = (uint8_t*)calloc((size_t)ow * (size_t)oh, 4);
        if(!rgba) {
            free(mask);
            outline(fallback, tint);
            return;
        }
        for(int oy = 0; oy < oh; oy++) {
            int iy = oy - pad;
            for(int ox = 0; ox < ow; ox++) {
                int ix = ox - pad;
                uint8_t* out = rgba + ((size_t)oy * (size_t)ow + (size_t)ox) * 4;
                if(ix >= 0 && ix < w && iy >= 0 && iy < h && mask[iy * w + ix]) {
                    out[0] = tint.r;
                    out[1] = tint.g;
                    out[2] = tint.b;
                    out[3] = 38;
                    continue;
                }
                int best = 99;
                for(int dy = -pad; dy <= pad; dy++) {
                    int ny = iy + dy;
                    if(ny < 0 || ny >= h) continue;
                    for(int dx = -pad; dx <= pad; dx++) {
                        int nx = ix + dx;
                        if(nx < 0 || nx >= w) continue;
                        if(mask[ny * w + nx]) {
                            int d2 = dx * dx + dy * dy;
                            if(d2 < best) best = d2;
                        }
                    }
                }
                if(best == 1) {
                    out[0] = (uint8_t)SDL_min(255, (int)tint.r + 36);
                    out[1] = (uint8_t)SDL_min(255, (int)tint.g + 34);
                    out[2] = (uint8_t)SDL_min(255, (int)tint.b + 42);
                    out[3] = 245;
                } else if(best == 2) {
                    out[0] = (uint8_t)SDL_min(255, (int)tint.r + 22);
                    out[1] = (uint8_t)SDL_min(255, (int)tint.g + 12);
                    out[2] = (uint8_t)SDL_min(255, (int)tint.b + 12);
                    out[3] = 215;
                } else if(best <= 4) {
                    out[0] = tint.r;
                    out[1] = tint.g;
                    out[2] = tint.b;
                    out[3] = 115;
                }
            }
        }
        free(mask);
        SDL_Texture* tex = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, ow, oh);
        if(!tex) {
            free(rgba);
            outline(fallback, tint);
            return;
        }
        SDL_UpdateTexture(tex, NULL, rgba, ow * 4);
        SDL_SetTextureBlendMode(tex, SDL_BLENDMODE_BLEND);
        SDL_SetTextureScaleMode(tex, SDL_SCALEMODE_LINEAR);
        free(rgba);
        pad_silhouette_reset();
        pad_silhouette_tex = tex;
        pad_silhouette_art_id = bi.art_id;
        pad_silhouette_flip = flip;
        pad_silhouette_w = w;
        pad_silhouette_h = h;
        pad_silhouette_tint = tint_key;
    }
    SDL_FRect dst = {(rect.x - pad) * sx, (rect.y - pad) * sy, (rect.width + pad * 2) * sx, (rect.height + pad * 2) * sy};
    SDL_RenderTexture(renderer, pad_silhouette_tex, NULL, &dst);
}

/* tips is the row below the top panel, which the plate keeps clear of. */
static void pad_draw_interaction(SDL_FRect tips)
{
    if(pad_cursor_mode || party_menu_obj || !pad_world_ready() || intgame_mode_get()!=INTGAME_MODE_MAIN || tactical_active())return;
    int64_t actor=combat_input_actor();
    if(!actor || !critter_is_active(actor) || combat_critter_is_combat_mode_active(actor))return;
    int64_t obj=pad_front_target(actor);
    if(!obj)return;
    TigRect rect;object_get_rect(obj,0,&rect);
    float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
    SDL_FRect bounds={rect.x*sx-3,rect.y*sy-3,rect.width*sx+6,rect.height*sy+6};
    pad_draw_silhouette(obj,rect,sx,sy,GOLD);
    char raw[MAX_STRING]="";
    object_examine_display(obj,player_get_local_pc_obj(),raw,sizeof(raw));
    const char* name=game_text(raw);
    float sign=slip_sheet?pad_tip_sign(1):28;
    float width=*name?fminf(392+sign,text_measure(0,name)+26+sign):sign+10;
    float height=fmaxf(38,text_line_height()+6);
    float left=SDL_clamp(bounds.x+(bounds.w-width)/2,4,canvas_w-width-4);
    float top=bounds.y;
    /* A small item can be hidden behind the actor's sprite. */
    TigRect player;object_get_rect(actor,0,&player);
    if(left<(player.x+player.width)*sx && left+width>player.x*sx && top-height<(player.y+player.height)*sy)
        top=fminf(top,player.y*sy);
    SDL_FRect prompt={left,SDL_clamp(top-height-5,4,canvas_h-height-4),width,height};
    prompt.y=hud_tip_clear(prompt,tips);
    pad_prompt_over=prompt;
    if(slip_sheet)hud_slip(prompt);
    else fill(prompt,(SDL_Color){12,9,7,225});
    pad_glyph((SDL_FRect){left+(slip_sheet && *name?7.5f:5),prompt.y+(height-sign)/2,sign,sign},modern_pad_confirm(&gamepad));
    if(*name && slip_sheet)button_label(0,name,(SDL_FRect){left+13.7f+sign,prompt.y,width-sign-19,height},false,GAME_TEXT);
    else if(*name)text_compact(name,left+42,prompt.y+(height-text_line_height())/2,width-50,false,MENU_IVORY);
}

/* The controller moves a focus between controls, as opposed to a free pointer. */
static bool pad_focus_shown(void)
{
    return gamepad.active && gamepad.enabled && gamepad.device && !pad_cursor_mode;
}

static bool pad_focus_on(int action)
{
    return pad_focus_shown() && pad_focus_index >= 0 && pad_focus_index < pad_focus_count && pad_focus_nodes[pad_focus_index].action == action;
}

static void pad_draw_focus(SDL_FRect rect)
{
    Brass brass = BRASS_NONE;
    for (int i = 0; i < button_count; i++) {
        if (SDL_RectsEqualFloat(&buttons[i].rect, &rect)) brass = buttons[i].brass;
    }
    focus_glow(rect, brass);
}

static const char* pad_binding_hint(void)
{
    ModernInventory inv={0};
    if(native_panel()!=2)return tr("Affecter un raccourci","Assign quick slot");
    if(!modern_inventory_state(&inv) || inv.mode!=INVEN_UI_MODE_INVENTORY)
        return tr("Raccourci · LB/RB : défiler · LT/RT : filtre","Assign quick slot · LB/RB: scroll · LT/RT: filter");
    if(party_count>0 && !combat_turn_based_is_active() && !combat_realtime_active())
        return tr("Actions · LB/RB : perso · LT/RT : filtre","Item menu · LB/RB: member · LT/RT: filter");
    return tr("Actions · LT/RT : filtre","Item menu · LT/RT: filter");
}

/* The inventory's tips side by side, ending at the given place. Returns their
 * width, or 0 while no controller is in use. */
static float pad_inventory_tips(float right,float y,bool draw)
{
    if(!gamepad.active || !gamepad.enabled || !gamepad.device)return 0;
    const SDL_GamepadButton glyphs[]={modern_pad_confirm(&gamepad),modern_pad_back(&gamepad),SDL_GAMEPAD_BUTTON_WEST};
    char binding[256];
    pad_format_prompt(binding,sizeof(binding),pad_binding_hint());
    const char* labels[]={tr("Valider","Confirm"),tr("Retour","Back"),binding};
    float widths[3],total=16+2*14;
    for(int i=0;i<3;i++) {
        widths[i]=ceilf(button_text_bounds(0,labels[i]).w)+8;
        total+=28+6+widths[i];
    }
    if(!draw)return total;
    /* While the item menu is open, X waits. The room stays reserved for the portraits. */
    int shown=item_menu_valid()?2:3;
    float width=shown<3?total-34-widths[2]-14:total,x=right-width;
    fill((SDL_FRect){x,y,width,40},(SDL_Color){12,9,7,220});
    x+=8;
    for(int i=0;i<shown;i++) {
        pad_glyph((SDL_FRect){x,y+6,28,28},glyphs[i]);
        button_label(0,labels[i],(SDL_FRect){x+34,y+2,widths[i],36},true,GOLD);
        x+=34+widths[i]+14;
    }
    return total;
}

/* Controller tips on the wood under the window's fields. Y is named for what it does
 * to the thing in focus. The other names are those of the former strip. */
static SDL_FRect game_tips;
static bool game_tips_over; /* something lies on that wood, so they stand over the window */
static float game_tips_letters[2] = { 1, 1 }; /* the share of their size that enlarged letters keep: names, hints */

/* The height of a sign. It grows with the letters beside it, as in any other text. When those give
 * way, only the sign before a tip does too, down to the size it had in the former strip. */
static float pad_tip_sign(float letters)
{
    return fmaxf(28, fonts[0].size * 1.12f * letters);
}

/* Cuts "Assign quick slot · LB/RB: scroll" at its dots. */
static int pad_tip_parts(char* text, const char** parts, int room)
{
    int count = 0;
    while (text && count < room) {
        parts[count++] = text;
        text = strstr(text, " · ");
        if (text) {
            *text = 0;
            text += strlen(" · ");
        }
    }
    return count;
}

/* One tip. The signs of buttons in it are as tall as the one before it, and on the same line. */
static float pad_tip(const char* text, SDL_FRect r, float letters, bool draw)
{
    float x = r.x, height = pad_tip_sign(1);
    while (*text) {
        const char* sign = strstr(text, "\xee\x80"); /* pad_mark_text() */
        float width;
        if (sign == text) {
            int mark = (Uint8)text[2] - 0x80;
            width = height * pad_mark_aspect(mark);
            if (draw) pad_mark_draw(mark, (SDL_FRect) { x, r.y + (r.h - height) / 2, width, height }, GOLD);
            text += 3;
        } else {
            char part[512];
            size_t length = sign ? (size_t)(sign - text) : strlen(text);
            SDL_strlcpy(part, text, SDL_min(length + 1, sizeof(part)));
            width = ceilf(button_text_bounds(0, part).w * letters) + 2;
            if (draw) button_label(0, part, (SDL_FRect) { x, r.y, width, r.h }, false, GAME_TEXT);
            text += length;
        }
        x += width + (*text ? 2 : 0);
    }
    return x - r.x;
}

/* Signs of buttons with their words, side by side. hints tells which words give way first
 * and may be missing. Returns the width of the line. */
static float pad_tips_line(const SDL_GamepadButton* glyphs, const char* const* labels, const bool* hints, int count, SDL_FRect r, bool draw)
{
    float give = game_tips_letters[1], x = r.x, gap = 24 * give * give, sign = pad_tip_sign(give); /* the gaps give way with the hints */
    for (int i = 0; i < count; i++) {
        if (glyphs[i] != SDL_GAMEPAD_BUTTON_INVALID) {
            if (draw) pad_glyph((SDL_FRect) { x, r.y + (r.h - sign) / 2, sign, sign }, glyphs[i]);
            x += sign + 6;
        }
        x += pad_tip(labels[i], (SDL_FRect) { x, r.y, 0, r.h }, game_tips_letters[hints && hints[i] ? 1 : 0], draw) + gap;
    }
    return x - gap - r.x;
}

static float pad_game_tips(const ModernInventory* inv, SDL_FRect r, bool draw)
{
    SDL_GamepadButton glyphs[8];
    const char *labels[8], *parts[4];
    bool hints[8] = { false };
    char former[1024];
    int count = 0;
    bool plain = item_menu_valid() || intgame_mode_get() == INTGAME_MODE_QUANTITY;
    int64_t item = plain || inven_ui_drag_item_obj_get() ? 0 : pad_inventory_item(), owner = 0;
    if (item && !item_parent(item, &owner)) owner = 0;
    bool theirs = item && owner != inv->pc;
    pad_format_prompt(former, sizeof(former), pad_binding_hint());
    int part_count = plain ? 0 : pad_tip_parts(former, parts, SDL_arraysize(parts));
    if (item && inv->mode == INVEN_UI_MODE_BARTER && inv->target && !critter_pc_leader_get(inv->target)) {
        glyphs[count] = SDL_GAMEPAD_BUTTON_NORTH;
        labels[count++] = theirs ? tr("Acheter", "Buy") : tr("Vendre", "Sell");
    }
    glyphs[count] = modern_pad_confirm(&gamepad);
    labels[count++] = item && inv->mode < INVEN_UI_MODE_NPC_IDENTIFY ? tr("Prendre", "Pick up") : tr("Valider", "Confirm");
    for (int i = theirs ? 1 : 0; i < part_count; i++) {
        glyphs[count] = i ? SDL_GAMEPAD_BUTTON_INVALID : SDL_GAMEPAD_BUTTON_WEST;
        hints[count] = true;
        labels[count++] = parts[i];
    }
    glyphs[count] = modern_pad_back(&gamepad);
    labels[count++] = tr("Retour", "Back");
    return pad_tips_line(glyphs, labels, hints, count, r, draw);
}

/* A window that has just opened has its focus before the pointer is there. */
static bool pad_work_focus(int action)
{
    return pad_draw_context == pad_screen() && pad_focus_index >= 0 && pad_focus_index < pad_focus_count && pad_focus_nodes[pad_focus_index].action == action;
}

static float pad_work_tip(bool back, SDL_FRect r, bool draw)
{
    const SDL_GamepadButton glyph[] = { back ? modern_pad_back(&gamepad) : modern_pad_confirm(&gamepad) };
    const char* label[] = { back ? tr("Retour", "Back") : tr("Valider", "Confirm") };
    game_tips_letters[0] = game_tips_letters[1] = 1; /* the inventory may have left smaller ones */
    return pad_tips_line(glyph, label, NULL, 1, r, draw);
}

/* The tips of the windows of modern_work_windows.inc: the same as those of the former strip.
 * On two lines if r has room for them. */
static float pad_work_tips(SDL_FRect r, bool draw)
{
    const bool map = native_panel() == 3;
    const SDL_GamepadButton none = SDL_GAMEPAD_BUTTON_INVALID;
    const SDL_GamepadButton glyphs[] = { modern_pad_confirm(&gamepad), modern_pad_back(&gamepad), map ? none : SDL_GAMEPAD_BUTTON_WEST, none };
    const char *labels[] = { tr("Valider", "Confirm"), tr("Retour", "Back"), pad_binding_hint(), NULL }, *parts[2];
    char former[256];
    int count = native_panel() == 5 ? 3 : 2;
    if (map) {
        pad_format_prompt(former, sizeof(former), tr("[LS] : déplacer · LT / RT : zoom", "[LS]: pan · LT / RT: zoom"));
        /* While a note is written the left stick does not move the map. */
        for (int i = memo_edit >= 0, found = pad_tip_parts(former, parts, 2); i < found; i++) labels[count++] = parts[i];
    }
    const float line = game_tips_height();
    game_tips_letters[0] = game_tips_letters[1] = 1;
    if (r.h < 2 * line) return pad_tips_line(glyphs, labels, NULL, count, r, draw);
    float width = pad_work_tip(false, (SDL_FRect) { r.x, r.y, r.w, line }, draw);
    return fmaxf(width, pad_work_tip(true, (SDL_FRect) { r.x, r.y + r.h - line, r.w, line }, draw));
}

static const char* pad_sheet_hint(void)
{
    return pad_action_available(2420)
        ? tr("LT + gauche (-) / droite (+) · LB/RB (perso) · RT (zone)", "LT + left (-) / right (+) · LB/RB (member) · RT (section)")
        : tr("LT + gauche (-) / droite (+) · LB/RB (zone)", "LT + left (-) / right (+) · LB/RB (section)");
}

/* The tips of the character sheet. If they are longer than the screen, they are told as over the
 * world, which is shorter: the letters keep their size. */
static bool sheet_tips_short;

static float pad_sheet_tips(SDL_FRect r, bool draw)
{
    if (sheet_tips_short) {
        pad_tip_count = 0;
        pad_tip_add(pad_button_mark(modern_pad_confirm(&gamepad)), tr("Valider", "Confirm"));
        pad_tip_add(pad_button_mark(modern_pad_back(&gamepad)), tr("Retour", "Back"));
        pad_tips_read(pad_sheet_hint(), -1);
        return pad_tips_lay((PadTipsPlace) { r.y, 12, canvas_w - 12, r.h }, draw).w;
    }
    const SDL_GamepadButton none = SDL_GAMEPAD_BUTTON_INVALID, glyphs[] = { modern_pad_confirm(&gamepad), modern_pad_back(&gamepad), none, none, none };
    const char *labels[] = { tr("Valider", "Confirm"), tr("Retour", "Back"), NULL, NULL, NULL }, *parts[3];
    const bool hints[] = { false, false, true, true, true };
    char former[512];
    pad_format_prompt(former, sizeof(former), pad_sheet_hint());
    const int count = pad_tip_parts(former, parts, 3);
    for (int i = 0; i < count; i++) labels[2 + i] = parts[i];
    return pad_tips_line(glyphs, labels, hints, 2 + count, r, draw);
}

/* Over the window, or under it. */
static void sheet_tips_place(SDL_FRect box, bool above)
{
    work_tips = work_tips_back = (SDL_FRect) { 0 };
    if (!gamepad.active || !gamepad.enabled || !gamepad.device) return;
    const float height = game_tips_height(), low = box.y + box.h;
    game_tips_letters[0] = game_tips_letters[1] = 1;
    sheet_tips_short = false;
    work_tips.h = height;
    float width = pad_sheet_tips(work_tips, false);
    sheet_tips_short = width > canvas_w - 24;
    if (sheet_tips_short) width = fminf(canvas_w - 24, pad_sheet_tips(work_tips, false));
    work_tips = (SDL_FRect) { floorf(fmaxf(12, (canvas_w - width) / 2)), floorf(above ? (box.y - height) / 2 : low + (canvas_h - low - height) / 2), width, height };
}

static float game_tips_height(void)
{
    return fmaxf(28, ceilf(fonts[0].size * 1.35f));
}

/* Whether the tips fit on this wood, clear of what is over and under it, and two lines
 * of a message beside the quick slots. */
static bool game_tips_fit(const ModernInventory* inv, float width, float height)
{
    return game_tips_height() + 16 <= height && 2 * text_line_height() <= GAME_BESIDE && pad_game_tips(inv, (SDL_FRect) { 0 }, false) <= width;
}

/* Tips stand in the middle of the free wood, half way from the fields to the quick slots.
 * They do not move for a message: it goes beside the quick slots. If it is too long for
 * that place or the letters are too large, it keeps the free wood, and the tips take the
 * place over the window, where they were. So they do for a lesson, whose box lies on that
 * wood. Returns the place of the message. */
static SDL_FRect game_tips_place(const ModernInventory* inv, SDL_FRect wood, SDL_FRect beside, const char* message)
{
    game_tips = (SDL_FRect) { 0 };
    game_tips_letters[0] = game_tips_letters[1] = 1;
    game_tips_over = false;
    if (!gamepad.active || !gamepad.enabled || !gamepad.device) return wood;
    float height = game_tips_height(), width = pad_game_tips(inv, game_tips, false);
    float lines = message ? menu_paragraph(message, (SDL_FRect) { 0, 0, beside.w, 0 }, 0, GOLD) * text_line_height() : 0;
    bool fits = game_tips_fit(inv, wood.w, wood.h) && lines <= beside.h;
    beside.y += (beside.h - lines) / 2;
    if (fits && tutorial_note.h <= 0) {
        game_tips = (SDL_FRect) { wood.x, wood.y + (wood.h - height) / 2, wood.w, height };
        return beside;
    }
    game_tips_over = true;
    /* The party's portraits leave room for the former tips there. */
    if (inv->mode == INVEN_UI_MODE_INVENTORY && inventory_party.count) return fits ? beside : wood;
    /* Wider than the screen: enlarged letters give way, but not below 100 %, and the hints first. */
    for (int i = 1; i >= 0 && width > canvas_w - 24 && text_scale > 100; i--) {
        game_tips_letters[i] = 0;
        float others = pad_game_tips(inv, game_tips, false);
        game_tips_letters[i] = width > others ? SDL_clamp((canvas_w - 24 - others) / (width - others), 100.f / text_scale, 1) : 1;
        width = pad_game_tips(inv, game_tips, false);
    }
    game_tips = (SDL_FRect) { fmaxf(12, (canvas_w - width) / 2), fmaxf(4, (inventory_rect.y - height) / 2), width, height };
    return fits ? beside : wood;
}

/* A part of the window: hints, a menu, a lesson and the thing in hand come over the tips. */
static void game_tips_draw(const ModernInventory* inv)
{
    if (game_tips.w <= 0 || pad_radial || pad_binding.type) return;
    if (game_tips_over) fill((SDL_FRect) { game_tips.x - 8, game_tips.y - 2, game_tips.w + 16, game_tips.h + 4 }, (SDL_Color) { 12, 9, 7, 220 });
    pad_game_tips(inv, game_tips, true);
}

/* One pixel wide, step pixels inside r; cut pixels are missing at each corner. */
static void game_ring(SDL_FRect r, int step, int cut, SDL_Color color)
{
    float px = 1 / density, off = step * px, c = cut * px;
    r = (SDL_FRect) { r.x + off, r.y + off, r.w - 2 * off, r.h - 2 * off };
    fill((SDL_FRect) { r.x + c, r.y, r.w - 2 * c, px }, color);
    fill((SDL_FRect) { r.x + c, r.y + r.h - px, r.w - 2 * c, px }, color);
    c = fmaxf(c, px);
    fill((SDL_FRect) { r.x, r.y + c, px, r.h - 2 * c }, color);
    fill((SDL_FRect) { r.x + r.w - px, r.y + c, px, r.h - 2 * c }, color);
}

/* The focus in a painted window: a bright line around the thing, and its light. */
static void game_focus(SDL_FRect r, SDL_FRect cell)
{
    bool control = false; /* whose own brass shines */
    for (int i = 0; i < button_count; i++) {
        if (!SDL_RectsEqualFloat(&buttons[i].rect, &r)) continue;
        int total = buttons[i].action == INVENTORY_PC_ATTACK || buttons[i].action == INVENTORY_TARGET_ATTACK ? 0
            : buttons[i].action == INVENTORY_PC_ATTACK + 1 || buttons[i].action == INVENTORY_TARGET_ATTACK + 1 ? 1 : -1;
        /* In the narrow rail of an exchange the totals are two rows. */
        if (total >= 0 && r.w < r.h * 1.2f) {
            game_corner_light(r, total);
            return;
        }
        control = true;
    }
    if (!control) SDL_SetTextureAlphaMod(glow_texture, 150);
    pad_draw_focus(r);
    SDL_SetTextureAlphaMod(glow_texture, 255);
    if (control) return;
    /* A large thing takes several steps to cross: the cell in focus is lighter. */
    if (cell.w < r.w - 2 || cell.h < r.h - 2) fill(cell, (SDL_Color) { 255, 214, 140, 52 });
    /* The line has round corners and throws some light inwards too. */
    SDL_FRect line = menu_pixels(r.x - 1, r.y - 1, r.x + r.w + 1, r.y + r.h + 1);
    int thick = SDL_max(2, (int)roundf(1.7f * density)), glow = (int)fminf(9 * density, fminf(line.w, line.h) * density * .2f);
    for (int i = 0; i < thick + glow; i++) {
        float fade = 1 - (float)(i - thick + 1) / (glow + 1), radius = thick + 1, up = fmaxf(0, radius - i - .5f);
        game_ring(line, i, SDL_max(0, (int)roundf(radius - sqrtf(radius * radius - up * up)) - i), (SDL_Color) { 255, 212, 128, (Uint8)(i < thick ? 255 : 92 * fade * fade) });
    }
    for (int i = 0; i < 4; i++) { /* the inner corners */
        float step = thick / density, px = 1 / density;
        fill((SDL_FRect) { i & 1 ? line.x + line.w - step - px : line.x + step, i & 2 ? line.y + line.h - step - px : line.y + step, px, px }, (SDL_Color) { 255, 212, 128, 255 });
    }
}

/* The tactical maintained-spells panel occupies y=82..146. */
static float pad_hints_top(void)
{
    return tactical_active()?154:top_bar_rect(0,0,0,TOP_BAR_SOURCE_HEIGHT).h+8;
}

/* Where the two rows of hints over the world end, or 0 without a controller. */
static float pad_hints_bottom(void)
{
    return gamepad.active && gamepad.enabled && gamepad.device?pad_hints_top()+76:0;
}

static void pad_draw(void)
{
    SDL_FRect tips=pad_tips_over;
    pad_tips_over=pad_prompt_over=(SDL_FRect){0};
    if(pad_screen()!=4)pad_collect_focus(); /* Dialogues collect before drawing the answers. */
    if(!gamepad.active || !gamepad.enabled || !gamepad.device)return;
    if(pad_radial || pad_binding.type){pad_draw_wheel();return;}
    bool modal=pad_modal();
    /* The answers of a question light up by themselves. */
    bool plaque_focus=confirming_menu || tutorial_choosing || expert_invite || (tutorial_invite && pad_draw_context==312);
    /* The item menu highlights its own row, not the item behind it. */
    if(modal && !plaque_focus && !pad_cursor_mode && pad_focus_index>=0 && !item_menu_valid()) {
        SDL_FRect focus=pad_focus_nodes[pad_focus_index].rect,thing=inventory_hover_rect;
        if(drawing_game_window) {
            /* The frame goes round the whole thing, not round one of its cells. */
            bool whole=!inven_ui_drag_item_obj_get() && inside(thing,focus.x+focus.w/2,focus.y+focus.h/2);
            game_focus(whole?thing:focus,focus);
            if(whole)inventory_pile_over(thing);
        } else if(pad_draw_context!=4)pad_draw_focus(focus);
        else if(pad_focus_nodes[pad_focus_index].action>=820)
            pad_draw_focus(talk_look()?talk_plate(focus,pad_focus_nodes[pad_focus_index].action):focus);
    }
    if(asking_world)return; /* its buttons are explained on its own wood */
    int64_t actor=modal?0:combat_input_actor();
    bool combat=!modal && (combat_turn_based_is_active() || combat_critter_is_combat_mode_active(player_get_local_pc_obj()));
    SDL_FRect selection={0};
    if(actor && pad_target_valid(actor)) {
        TigRect target;object_get_rect(pad_target,0,&target);
        float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
        selection=(SDL_FRect){target.x*sx,target.y*sy,target.width*sx,target.height*sy};
        pad_draw_silhouette(pad_target,target,sx,sy,combat?(SDL_Color){228,32,24,255}:GOLD);
    } else if(!modal)pad_draw_interaction(tips);
    if(hud_hidden && !modal)return;
    if (pad_sheet() && game_hero_sheet && drawing_game_window) {
        if (!sheet_tips_short) fill((SDL_FRect) { work_tips.x - 8, work_tips.y - 2, work_tips.w + 16, work_tips.h + 4 }, (SDL_Color) { 12, 9, 7, 220 });
        pad_sheet_tips(work_tips, true);
        return;
    }
    if (work_window_shown() || work_quantity_shown() || (journal && journal_painted())) {
        if (drawing_game_window && work_tips.w > 0) {
            if (work_tips_above) fill((SDL_FRect) { work_tips.x - 8, work_tips.y - 2, work_tips.w + 16, work_tips.h + 4 }, (SDL_Color) { 12, 9, 7, 220 });
            if (work_tips_back.w > 0) {
                pad_work_tip(false, work_tips, true);
                pad_work_tip(true, work_tips_back, true);
            } else pad_work_tips(work_tips, true);
        }
        return;
    }
    bool inv_panel=native_panel()==2;
    ModernInventory inv_state={0};
    bool inv_single=inv_panel && modern_inventory_state(&inv_state) && inv_state.mode==INVEN_UI_MODE_INVENTORY;
    if (inv_panel && game_sheet && !(inv_single && inventory_party.count && game_tips.w <= 0)) {
        /* Over the veil of the question how many, which answers to the same buttons. */
        if (intgame_mode_get() == INTGAME_MODE_QUANTITY && (inv_state.pc || modern_inventory_state(&inv_state))) game_tips_draw(&inv_state);
        return;
    }
    bool binding=(inv_panel || native_panel()==5) && !item_menu_valid();
    if(inv_single && inventory_party.count) {
        /* The party's portraits share this row. */
        SDL_FRect last=inventory_party.tiles[inventory_party.count-1];
        float right=inventory_party.right,room=right-last.x-last.w-12;
        if(pad_inventory_tips(right,last.y+(last.h-40)/2,false)<=room)pad_inventory_tips(right,last.y+(last.h-40)/2,true);
        return;
    }
    pad_tip_count=0;
    pad_tip_add(pad_button_mark(modern_pad_confirm(&gamepad)),
        modal?tr("Valider","Confirm"):pad_aiming()?tr("Viser","Target"):combat?tr("Attaquer","Attack"):tr("Interagir","Interact"));
    pad_tip_add(pad_button_mark(modern_pad_back(&gamepad)),tr("Retour","Back"));
    if(combat) {
        int64_t portrait=modern_portrait_target();
        if(portrait) {
            char name[MAX_STRING]="",line[1024];
            object_examine_display(portrait,player_get_local_pc_obj(),name,sizeof(name));
            SDL_strlcpy(line,game_text(name),sizeof(line));
            button_text_fit(0,line,180*fmaxf(1,text_scale/100.0f));
            pad_tip_add(PAD_NORTH,line);
            pad_tips[pad_tip_count-1].frame=true;
        } else pad_tip_add(PAD_NORTH,tr("Quitter le combat","Leave combat"));
        pad_tip_add(PAD_R3,tr("Cible suivante","Next target"));
    }
    if(pad_sheet())pad_tips_read(pad_sheet_hint(),-1);
    else if(pad_options())pad_tips_read(tr("Haut/bas : ligne · Gauche/droite : régler · LB/RB : onglets","Up/down: row · Left/right: adjust · LB/RB: tabs"),-1);
    else if(binding)pad_tips_read(pad_binding_hint(),PAD_WEST);
    else if(native_panel()==3)pad_tips_read(tr("[LS] : déplacer · LT / RT : zoom","[LS]: pan · LT / RT: zoom"),-1);
    if(!modal)pad_tips_read((!combat && !tactical_active() && party_count>0)
        ? tr("LB : raccourcis · RB : menus · LT / RT : zoom · L3 : perso · Start : pause","LB: quick slots · RB: menus · LT / RT: zoom · L3: switch member · Start: pause")
        : tr("LB : raccourcis · RB : menus · LT / RT : zoom · Start : pause","LB: quick slots · RB: menus · LT / RT: zoom · Start: pause"),-1);
    if(modal) {
        /* On the lower wood of a menu's board, below its brass; over a window, 4 units clear of
         * its frame. */
        PadTipsPlace row={4,12,canvas_w-12,36.67f};
        if(native_menu())row=(PadTipsPlace){canvas_h-32.5f,12,canvas_w-12,32};
        if(native_panel()==4) {
            /* On the top panel, whose empty recesses should not show between the letters. */
            row=(PadTipsPlace){9.3f,12,canvas_w-12,42.5f};
            pad_tips_shade(pad_tips_lay(row,false));
        }
        pad_tips_lay(row,true);
        return;
    }
    PadTipsPlace place={pad_hints_top()+(tactical_active()?.2f:1.2f),12,canvas_w-11.7f,0};
    if(party_visible())place.left=party_player_rect().x+party_player_rect().w+6.5f;
    if(quest_tracker_shown())place.right=quest_tracker_rect().x-6.7f;
    tips=pad_tips_lay(place,false);
    if(combat && SDL_HasRectIntersectionFloat(&selection,&tips)
        && !fight_log_covers((SDL_FRect){tips.x,selection.y+selection.h+6,tips.w,tips.h}))place.top=selection.y+selection.h+6;
    pad_tips_over=pad_tips_lay(place,true);
}
