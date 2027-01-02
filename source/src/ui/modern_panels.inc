/* Native play screens. Included after the shared rendering helpers. */
typedef struct PanelRegion { SDL_FRect rect; int x,y,w,h,kind; } PanelRegion;
static PanelRegion panel_regions[32];
static int panel_region_count, selector, selector_college, panel_previous;
static bool panel_lens_pressed;
static int dialogue_scroll, dialogue_max;
static int written_scroll,written_max,written_step=3;
static SDL_FRect dialogue_view;
static int pad_dialogue_focus(bool new_page);
static struct { int kind,x,y,event; } panel_events[64];
static int panel_event_count;
static SDL_Texture* map_texture;
static SDL_Texture *inventory_actions_texture,*inventory_rack;
static Uint64 map_texture_time;
static int map_texture_mode=-1;
static float map_continent_texture_width,map_continent_texture_height;
static int64_t inventory_hover,inventory_detail_object;
static SDL_FRect inventory_hover_rect; /* the cells of a thing in a field */
static int inventory_detail_kind,inventory_detail_scroll,inventory_detail_max;
static ModernDetails inventory_details;
static SDL_FRect inventory_detail_rect,inventory_rect;
static bool inventory_sort_pressed;
static int64_t inventory_sort_pc,inventory_sort_target;
static int inventory_sort_mode,inventory_sort_button;
static char inventory_query[128];
static int inventory_filter,inventory_compare_scroll,inventory_compare_max;
static bool inventory_searching,inventory_compare=true;
static SDL_FRect inventory_compare_rect;
static bool inventory_quick_release;
static int inventory_quick_x,inventory_quick_y;
static SDL_FRect inventory_quick_region;
static int64_t inventory_quick_item;
static SDL_FRect inventory_face;
static bool inventory_can_switch_member(const ModernInventory* inv);
static bool inventory_switch_member(bool next,bool temporary);
static void inventory_member_tick(int panel);
static void inventory_party_layout(SDL_FRect panel);
static bool inventory_party_visible(void);
static bool inventory_party_event(SDL_Event* event);
static void inventory_party_tick(void);
static void draw_inventory_party(const ModernInventory* inv);
static void draw_inventory_party_hint(const ModernInventory* inv);
static void sheet_switch_member(bool next);
static void sheet_member_tick(int panel);
static void inventory_search_focus(bool on)
{
    inventory_searching=on;if(on)SDL_StartTextInput(window);else SDL_StopTextInput(window);
}
static bool inventory_match(int64_t obj)
{
    if(!obj || !obj_handle_is_valid(obj))return false;
    if(modern_inventory_sale_status(obj)==SALE_REFUSED)return false;
    int type=obj_field_int32_get(obj,OBJ_F_TYPE);
    int category=type==OBJ_TYPE_WEAPON?1:type==OBJ_TYPE_ARMOR?2:
        (type==OBJ_TYPE_FOOD || type==OBJ_TYPE_SCROLL)?3:4;
    if(inventory_filter && inventory_filter!=category)return false;
    if(*inventory_query){
        char raw[2048],name[GAME_TEXT_PRESENTATION_CAPACITY],needle[256];object_examine(obj,player_get_local_pc_obj(),raw);
        fold_search(game_text(raw),name,sizeof(name));fold_search(inventory_query,needle,sizeof(needle));
        if(!strstr(name,needle))return false;
    }
    return true;
}
static void inventory_query_edit(const char* text,bool backspace)
{
    if(backspace){size_t n=strlen(inventory_query);if(n){do{n--;}while(n && ((unsigned char)inventory_query[n]&0xc0)==0x80);inventory_query[n]=0;}}
    else if(strlen(inventory_query)+strlen(text)<sizeof(inventory_query))SDL_strlcat(inventory_query,text,sizeof(inventory_query));
}
static bool map_pressed,map_dragged;
static int map_button;
static PanelRegion map_drag_region;
static float map_start_x,map_start_y,map_last_x,map_last_y,map_pan_x,map_pan_y;
static int map_press_x,map_press_y;
#include "modern_map_camera.inc"
static MapCamera map_camera;
static ModernLocalMap map_local;
static SDL_FRect map_viewport,map_destination;
static bool map_camera_active,map_camera_local,map_camera_travel;
static TigRect map_travel_texture_rect;
static float map_camera_width,map_camera_height;
static int map_camera_id=-1;
#include "modern_map_exit_overlay.inc"

static void map_zoom(float factor,float x,float y)
{
    if(!map_camera_active || map_pressed)return;
    map_camera_zoom(&map_camera,factor,x-map_destination.x,y-map_destination.y,
        map_viewport.w,map_viewport.h,map_camera_width,map_camera_height);
}


static bool play_sheet(void) { return !mainmenu_ui_is_active() && charedit_is_created(); }
static int native_panel(void)
{
    if(!enabled || !in_game || menu_suspended)return 0;
    if(mainmenu_ui_is_active())return mainmenu_ui_window_type_get()==MM_WINDOW_SHOP && inven_ui_is_created()?2:0;
    if(modern_written_text())return 9;
    if(play_sheet())return 1;
    if(inven_ui_is_created())return 2;
    if(wmap_ui_is_created())return 3;
    if(modern_dialog_state())return 4;
    if(modern_sleep_count())return 6;
    ModernSchematic scheme;if(modern_schematic_state(&scheme))return 7;
    if(modern_fate_count())return 8;
    if(selector)return 5;
    return 0;
}
bool modern_ui_open_selector(bool spells)
{
    if(!enabled || !in_game || !fonts[0].texture || mainmenu_ui_is_active())return false;
    int p=native_panel();
    if(!p || p==5)selector=spells?1:2;
    return true;
}
static void panel_region(SDL_FRect rect,int x,int y,int w,int h,int kind)
{
    if(panel_region_count<(int)SDL_arraysize(panel_regions))
        panel_regions[panel_region_count++]=(PanelRegion){rect,x,y,w,h,kind};
}
static void panel_mouse_queue(int kind,int x,int y,int event)
{
    if(panel_event_count>0 && event==TIG_MESSAGE_MOUSE_MOVE
        && panel_events[panel_event_count-1].event==event)panel_event_count--;
    if(panel_event_count<(int)SDL_arraysize(panel_events)) {
        panel_events[panel_event_count].kind=kind;panel_events[panel_event_count].x=x;
        panel_events[panel_event_count].y=y;panel_events[panel_event_count++].event=event;
    }
}
typedef struct QuickBinding { int type,data,slot; int64_t item,actor; } QuickBinding;
static QuickBinding binding_drag,binding_pending;
static bool binding_pressed,binding_moved,binding_cancel;
static int binding_action=-1;
static float binding_x,binding_y;
static SDL_FRect binding_slots[10];
static SDL_FRect binding_dock;
static bool binding_bar_visible;

static QuickBinding binding_hover(void)
{
    QuickBinding result={.actor=combat_input_actor(),.slot=-1};
    int p=native_panel();
    if(p==2 && intgame_mode_get()!=INTGAME_MODE_QUANTITY) {
        for(int i=0;i<panel_region_count;i++) {
            PanelRegion* r=&panel_regions[i];
            if(r->kind!=2 || !inside(r->rect,mouse_x,mouse_y))continue;
            int x=r->x+(mouse_x-r->rect.x)*r->w/r->rect.w;
            int y=r->y+(mouse_y-r->rect.y)*r->h/r->rect.h;
            int64_t item=modern_inventory_at(x,y),owner;
            if(item && (!r->w || inventory_match(item)) && item_parent(item,&owner) && owner==result.actor) {
                int type=obj_field_int32_get(item,OBJ_F_TYPE);
                if(type!=OBJ_TYPE_GOLD && type!=OBJ_TYPE_AMMO) {result.type=HOTKEY_ITEM;result.item=item;}
            }
            return result;
        }
    }
    if(p==5)for(int i=button_count-1;i>=0;i--) {
        if(!inside(buttons[i].rect,mouse_x,mouse_y))continue;
        int action=buttons[i].action;
        if(action>=870 && action<875) {result.type=HOTKEY_SPELL;result.data=selector_college*5+action-870;}
        if(action>=1400 && action<1480) {result.type=HOTKEY_SPELL;result.data=action-1400;}
        if(selector_item_binding(action,&result.item,&result.data))result.type=HOTKEY_ITEM_SPELL;
        if(action>=880 && action<884) {result.type=HOTKEY_SKILL;result.data=action-880;}
        if(result.type==HOTKEY_SPELL && !spell_is_known(result.actor,result.data))result.type=HOTKEY_NONE;
        return result;
    }
    return result;
}
static int binding_slot_at(float x,float y)
{
    if(binding_bar_visible)for(int i=0;i<10;i++)if(inside(binding_slots[i],x,y))return hotbar_offset()+i;
    return -1;
}
static void binding_tick(void)
{
    if(binding_pending.type) {
        QuickBinding request=binding_pending;binding_pending.type=HOTKEY_NONE;
        bool assigned=request.actor==combat_input_actor() && modern_hotkey_assign(request.slot,request.type,request.data,request.item);
        modern_pad_log(assigned?"bind-success":"bind-rejected",request.type,request.slot);
        sub_575770();sub_573730();intgame_refresh_cursor();
    }
    if(binding_cancel){sub_575770();sub_573730();intgame_refresh_cursor();binding_cancel=false;}
}
static void game_slot(SDL_FRect r, bool carrying);
static ArtDrawResult game_item(tig_art_id_t id, SDL_FRect rect, float lift);

/* The inventory and the shortcut bar can track the same mouse drag.
 * Draw one preview above both, including when pickup is still pending. */
static void draw_drag_preview(int64_t held)
{
    bool binding=binding_pressed && binding_moved;
    bool item_binding=binding && binding_drag.type==HOTKEY_ITEM;
    SDL_FRect preview={mouse_x+12,mouse_y+12,48,48};
    if(held || item_binding) {
        int64_t item=held?held:binding_drag.item;
        if(!obj_handle_is_valid(item))return;
        if(held && !(item_binding && binding_slot_at(mouse_x,mouse_y)>=0)) {
            preview.w=72;preview.h=88;
        }
        int art=obj_field_int32_get(item,OBJ_F_ITEM_INV_AID);
        ArtDrawResult result=drawing_game_window?game_item(art,preview,1):draw_art_id(art,preview,true);
        static bool logged_overlap;
        if(!logged_overlap && held && item_binding) {
            logged_overlap=true;
            char line[144];
            snprintf(line,sizeof(line),"ticks_ms=%llu event=inventory_drag_preview same_item=%d submitted=%d",
                (unsigned long long)SDL_GetTicks(),held==binding_drag.item,result==ART_DRAW_SUBMITTED);
            modern_diagnostic_log_append("ArcanumModern/inventory-icons.log",
                "ArcanumModern/inventory-icons.previous.log",line);
        }
    } else if(binding) {
        if(binding_drag.type==HOTKEY_SPELL || binding_drag.type==HOTKEY_ITEM_SPELL)draw_art(spell_icon(binding_drag.data),preview,true);
        else if(binding_drag.type==HOTKEY_SKILL)draw_art(sub_579F50(binding_drag.data),preview,true);
    }
}
static void draw_binding_bar(void)
{
    int p=native_panel();binding_bar_visible=(p==2 || p==5) && binding_dock.w>0 && intgame_mode_get()!=INTGAME_MODE_QUANTITY;
    if(!binding_bar_visible)return;
    {
        float pitch=fminf(60,binding_dock.w/10),x=binding_dock.x+(binding_dock.w-pitch*10)/2,y=binding_dock.y;
        for(int i=0;i<10;i++) {
            SDL_FRect r={x+i*pitch,y,pitch-6,binding_dock.h};binding_slots[i]=r;
            if(drawing_game_window)game_slot(r,binding_pressed);
            else if(hud_atlas)hud_button_surface(r,false,true,binding_pressed && inside(r,mouse_x,mouse_y));
            else {fill(r,(SDL_Color){40,29,18,255});outline(r,MUTED);}
            Hotkey* hk=modern_hotkey_get(hotbar_offset()+i);
            float side=fminf(r.w-10,r.h-8);
            draw_quickslot_item(hk,(SDL_FRect){r.x+(r.w-side)/2,r.y+4,side,side});
            char number[4];snprintf(number,sizeof(number),"%s%d",hotbar_offset()?"+":"",(i+1)%10);
            SDL_FRect key={r.x+4,r.y+r.h-18,hotbar_offset()?21:13,15};
            if(drawing_game_window) { /* clear of the brass, and large enough for enlarged letters */
                SDL_FRect ink=button_text_bounds(0,number);
                key.w=fmaxf(key.w,ceilf(ink.w)+2);key.h=fmaxf(key.h,ceilf(ink.h));
                key.x=r.x+6.2f;key.y=r.y+r.h-(text_scale>100?7.5f:4.8f)-key.h;
            }
            if(!drawing_game_window || (hk && hk->type!=HOTKEY_NONE))fill(key,(SDL_Color){17,12,8,224});
            button_label(0,number,key,true,drawing_game_window?GAME_QUIET:GOLD);
        }
    }
    draw_drag_preview(p==2?inven_ui_drag_item_obj_get():0);
}
static bool binding_event(SDL_Event* event)
{
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST) {
        binding_cancel=binding_pressed;binding_pressed=binding_moved=false;SDL_CaptureMouse(false);return false;
    }
    if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat && intgame_mode_get()!=INTGAME_MODE_QUANTITY) {
        int key=event->key.scancode,slot=-1;
        if(key>=SDL_SCANCODE_1 && key<=SDL_SCANCODE_0)slot=key-SDL_SCANCODE_1;
        if(slot>=0) {
            QuickBinding source=binding_hover();
            if(source.type){source.slot=slot+((event->key.mod&SDL_KMOD_SHIFT)?10:0);binding_pending=source;}
            return true;
        }
        if(event->key.scancode==SDL_SCANCODE_ESCAPE && binding_pressed) {
            binding_cancel=true;binding_pressed=binding_moved=false;pressed_action=-1;click_captured=false;SDL_CaptureMouse(false);return true;
        }
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN && event->button.button==SDL_BUTTON_LEFT) {
        binding_drag=binding_hover();binding_pressed=binding_drag.type!=HOTKEY_NONE;binding_moved=false;
        binding_x=mouse_x;binding_y=mouse_y;
        if(binding_pressed && binding_drag.type!=HOTKEY_ITEM) {
            binding_action=-1;
            for(int i=button_count-1;i>=0;i--)if(buttons[i].enabled && inside(buttons[i].rect,mouse_x,mouse_y)){binding_action=buttons[i].action;break;}
            pressed_action=-1;click_captured=false;SDL_CaptureMouse(true);return true;
        }
    }
    if((event->type==SDL_EVENT_MOUSE_MOTION || event->type==SDL_EVENT_MOUSE_BUTTON_UP) && binding_pressed) {
        float dx=mouse_x-binding_x,dy=mouse_y-binding_y;
        if(dx*dx+dy*dy>=36)binding_moved=true;
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_UP && event->button.button==SDL_BUTTON_LEFT && binding_pressed) {
        bool moved=binding_moved;binding_pressed=binding_moved=false;
        SDL_CaptureMouse(false);
        int slot=binding_slot_at(mouse_x,mouse_y);
        if(moved && slot>=0) {
            binding_drag.slot=slot;binding_pending=binding_drag;
            pressed_action=-1;click_captured=false;return true;
        }
        if(binding_drag.type!=HOTKEY_ITEM) {
            if(!moved)for(int i=button_count-1;i>=0;i--)
                if(buttons[i].action==binding_action && buttons[i].enabled && inside(buttons[i].rect,mouse_x,mouse_y)){pending_action=binding_action;break;}
            pressed_action=-1;click_captured=false;return true;
        }
    }
    if(binding_slot_at(mouse_x,mouse_y)>=0 && (event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP))return true;
    return false;
}

/* A numbered assignment over an item ends text focus before SDL emits text. */
static bool inventory_search_event(SDL_Event* event)
{
    if(inventory_searching && event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat
        && event->key.scancode>=SDL_SCANCODE_1 && event->key.scancode<=SDL_SCANCODE_0
        && binding_hover().type!=HOTKEY_NONE) {
        inventory_search_focus(false);
        return binding_event(event);
    }
    /* Tab leaves the field and still changes character. */
    if(inventory_searching && event->type==SDL_EVENT_KEY_DOWN && event->key.scancode==SDL_SCANCODE_TAB)
        inventory_search_focus(false);
    if(inventory_searching && event->type==SDL_EVENT_MOUSE_BUTTON_DOWN
        && hit(mouse_x,mouse_y)!=2400)inventory_search_focus(false);
    if(inventory_searching){
        if(event->type==SDL_EVENT_TEXT_INPUT){inventory_query_edit(event->text.text,false);return true;}
        if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP){
            if(event->type==SDL_EVENT_KEY_DOWN){
                if(event->key.scancode==SDL_SCANCODE_ESCAPE || event->key.scancode==SDL_SCANCODE_RETURN)inventory_search_focus(false);
                else if(event->key.scancode==SDL_SCANCODE_BACKSPACE)inventory_query_edit("",true);
            }return true;
        }
    }
    return false;
}

static void panel_backdrop(void)
{
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){15,12,10,255});
    material(wood_texture,(SDL_FRect){0,0,canvas_w,canvas_h});
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,115});
}
static const char* actor_name(int64_t obj)
{
    static char text[1024];text[0]=0;
    if(obj)object_examine_display(obj,player_get_local_pc_obj(),text,sizeof(text));
    return game_text(text);
}
#include "modern_item_fit.inc"

static bool item_menu_open(int64_t item);

/* Where everything in the window is. inventory_places has the plain look,
 * game_inventory_places the painted one; every control does the same in both. */
typedef struct InventoryPlaces {
    float left,cw,right,bag,rail,rw,detail,dw; /* the columns */
    bool compact; /* the filters take two rows */
    SDL_FRect identity,player,rack,target_toggle,own_toggle,query,sale,tabs[5],grid;
    SDL_FRect purse,arrange,totals,plate; /* plate is the lowest of three */
    float plate_step;
    SDL_FRect inspector,first,compare,caption,second;
    SDL_FRect feedback,take,give,accept;
} InventoryPlaces;

static void inventory_columns(InventoryPlaces* p,SDL_FRect r,bool single,float before_rail,float after_rail)
{
    float s=(r.w-48)/1502;
    p->left=r.x+24;p->cw=518*s;p->right=p->left+532*s;
    p->compact=s<.9f || button_scale>110;
    p->bag=fminf((single?470:420)*s,p->compact?(single?435:385):470);
    p->rail=p->right+p->bag+before_rail*s;p->rw=110*s;
    p->detail=p->rail+p->rw+after_rail*s;p->dw=r.x+r.w-24-p->detail;
}

/* Someone else's equipment can be shown in place of their bag. */
static bool inventory_target_dressed(const ModernInventory* inv)
{
    return !inv->merchant && inv->target && obj_type_is_critter(obj_field_int32_get(inv->target,OBJ_F_TYPE));
}

static const char* inventory_filter_name(int filter)
{
    const char* names[]={tr("Tous","All"),tr("Armes","Weapons"),tr("Armures","Armor"),tr("Consomm.","Consumables"),tr("Autres","Other")};
    return names[filter];
}

#include "modern_inventory_window.inc"
#include "modern_work_windows.inc"
#include "modern_small_windows.inc"
#include "modern_aptitude_windows.inc"
#include "modern_aptitude_sheet.inc"
#include "modern_sheet_window.inc"

/* The number of a pile lies on the lower edge of its cells, where the line of the
 * controller's focus runs. It is drawn once more over that line. */
static void inventory_pile_over(SDL_FRect cells)
{
    int quantity_field;
    if(!inventory_hover || sub_462410(inventory_hover,&quantity_field)==-1)return;
    char quantity[32];snprintf(quantity,sizeof(quantity),"%d",obj_field_int32_get(inventory_hover,quantity_field));
    SDL_FRect ink=button_text_bounds(0,quantity);
    float x=cells.x+6,y=cells.y+cells.h-20,top=y+ink.y-2;
    /* Only as far as the line goes: what lies in the cell below stays in sight. */
    fill((SDL_FRect){x+ink.x-3,top,ink.w+6,fminf(ink.h+4,cells.y+cells.h+2-top)},(SDL_Color){22,15,9,240});
    text_draw(0,quantity,x,y,GOLD);
}

static void inventory_grid(SDL_FRect r,int legacy_x,int legacy_y,int rows,int scroll,int64_t actor)
{
    float cell=r.w/10;r.h=rows*cell;
    inventory_cells(r,rows);
    panel_region(r,legacy_x,legacy_y,320,rows*32,2);
    SDL_Rect clip={(int)r.x,(int)r.y,(int)r.w,(int)r.h};
    int64_t seen[120];SDL_FRect places[120];int seen_count=0;
    const float inset=drawing_game_window?0:3;
    for(int row=0;row<rows;row++)for(int col=0;col<10;col++) {
        int64_t obj=modern_inventory_at(legacy_x+col*32+16,legacy_y+row*32+16);
        if(!obj || obj==inven_ui_drag_item_obj_get() || !inventory_match(obj))continue;
        bool duplicate=false;for(int k=0;k<seen_count;k++)if(seen[k]==obj)duplicate=true;
        if (duplicate) continue;
        int loc=item_inventory_location_get(obj),iw,ih;item_inv_icon_size(obj,&iw,&ih);
        int rr=loc/10-scroll,cc=loc%10;
        SDL_FRect footprint={r.x+cc*cell,r.y+rr*cell,iw*cell,ih*cell};
        seen[seen_count]=obj;
        places[seen_count++]=footprint;
        /* The lights lie under all things, and fall on the frame as well. A thing that is scrolled half out of sight has none there. */
        bool cut=rr<0 || rr+ih>rows;
        if(cut)SDL_SetRenderClipRect(renderer,&clip);
        item_aura(obj,obj_field_int32_get(obj,OBJ_F_ITEM_INV_AID),footprint,(int)inset);
        if(cut)SDL_SetRenderClipRect(renderer,NULL);
    }
    SDL_SetRenderClipRect(renderer,&clip);
    for(int i=0;i<seen_count;i++) {
        const int64_t obj=seen[i];
        const SDL_FRect footprint=places[i];
        SDL_FRect icon={footprint.x+inset,footprint.y+inset,footprint.w-2*inset,footprint.h-2*inset};
        if(inside(r,mouse_x,mouse_y) && inside(footprint,mouse_x,mouse_y)) {
            inventory_hover=obj;inventory_hover_rect=footprint;
            inventory_item_light(footprint);
        }
        tig_art_id_t icon_id = obj_field_int32_get(obj, OBJ_F_ITEM_INV_AID);
        ArtDrawResult art_result = inventory_item(icon_id, icon);
        if (art_result != ART_DRAW_SUBMITTED) {
            /* The item is still present even when its artwork cannot be drawn. */
            fill(icon, (SDL_Color){86, 64, 35, 255});
            outline(icon, GOLD);
            static bool logged_icon_fallback;
            if (!logged_icon_fallback) {
                logged_icon_fallback = true;
                const char* reason = art_result == ART_DRAW_ARTWORK_UNAVAILABLE
                    ? "artwork_unavailable" : "submission_refused";
                char message[160];
                snprintf(message, sizeof(message),
                    "ticks_ms=%llu event=inventory_icon_fallback reason=%s aid=0x%08X fallback=attempted",
                    (unsigned long long)SDL_GetTicks(), reason, (unsigned)icon_id);
                modern_diagnostic_log_append("ArcanumModern/inventory-icons.log",
                    "ArcanumModern/inventory-icons.previous.log", message);
            }
        }
        int quantity_field;
        if(sub_462410(obj,&quantity_field)!=-1) {
            char quantity[32];snprintf(quantity,sizeof(quantity),"%d",obj_field_int32_get(obj,quantity_field));
            text_draw(0,quantity,footprint.x+6,footprint.y+footprint.h-20,GOLD);
        }
        if(modern_inventory_sale_status(obj)==SALE_SHORT_ON_GOLD) {
            /* Keep the native price quote on hover and the stack count visible. */
            SDL_FRect mark={footprint.x+footprint.w-15,footprint.y+1,14,17};
            if(drawing_game_window) {
                float side=item_mark_side(footprint);
                game_piece(PIECE_MARK_GOLD,(SDL_FRect){footprint.x+footprint.w-1-side,footprint.y+1,side,side});
            }
            else {
                fill(mark,(SDL_Color){66,24,12,255});outline(mark,GOLD);
                fill((SDL_FRect){mark.x+6,mark.y+3,2,7},GOLD);
                fill((SDL_FRect){mark.x+6,mark.y+12,2,2},GOLD);
            }
        }
        draw_item_fit(obj,actor,footprint);
    }
    SDL_SetRenderClipRect(renderer,NULL);
}
static void inventory_detail_update(int64_t pc,int64_t object,int kind)
{
    if(object!=inventory_detail_object || kind!=inventory_detail_kind)inventory_detail_scroll=inventory_compare_scroll=0;
    inventory_detail_object=object;inventory_detail_kind=kind;
    modern_inventory_details(pc,object,kind,&inventory_details);
}
enum { INVENTORY_PC_ATTACK=738, INVENTORY_TARGET_ATTACK=2410 };

static void inventory_stat_icon(int number,SDL_FRect rect)
{
    tig_art_id_t aid;
    if(tig_art_interface_id_create(number,0,0,0,&aid)==TIG_OK
        && draw_art_id(aid,rect,true)==ART_DRAW_SUBMITTED)return;
    /* Report each missing native cover or stat icon only once per session. */
    static unsigned reported;
    int bit=number>=241 && number<=249?number-241:number==676?9:10;
    if(reported&(1u<<bit))return;
    reported|=1u<<bit;
    char line[128];
    snprintf(line,sizeof(line),"ticks_ms=%llu event=equipment_art_missing interface=%d",
        (unsigned long long)SDL_GetTicks(),number);
    modern_diagnostic_log_append("ArcanumModern/inventory-icons.log",
        "ArcanumModern/inventory-icons.previous.log",line);
}

/* Each paper doll owns its two totals. The player also has a narrow rail
 * while their bag is open in an exchange. */
static void inventory_totals(SDL_FRect bounds,int64_t actor,bool target,bool on_rack)
{
    if(!actor || !obj_type_is_critter(obj_field_int32_get(actor,OBJ_F_TYPE)))return;
    for(int i=0;i<2;i++) {
        int action=(target?INVENTORY_TARGET_ATTACK:INVENTORY_PC_ATTACK)+i;
        SDL_FRect stat=bounds;
        if(on_rack) {
            stat.x+=bounds.w*(i?.722f:.04f);
            stat.y+=bounds.h*.77f;
            stat.w=bounds.w*.238f;stat.h=bounds.h*.18f;
            if(drawing_game_window) { /* the whole of the painted corner */
                float k=bounds.w/621.6f;
                stat=(SDL_FRect){bounds.x+(i?441:12.5f)*k,bounds.y+455.5f*k,165*k,164*k};
            }
        } else stat.y+=i*(drawing_game_window?bounds.h:37);
        char value[24];snprintf(value,sizeof(value),"%d",i?item_total_defence(actor):item_total_attack(actor));
        if(drawing_game_window)game_total(bounds,stat,on_rack,i,value,action);
        else {
            if(on_rack && inventory_rack){
                if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){stat,action,true};
            }else button(stat,action,"",-1,false,true);
            float size=fminf(stat.h-4,stat.w*(on_rack?.63f:.55f));
            inventory_stat_icon(676+i,(SDL_FRect){stat.x+(i?stat.w-size:0),stat.y+(stat.h-size)/2,size,size});
            button_label(2,value,(SDL_FRect){stat.x+(i?0:size),stat.y,stat.w-size,stat.h},true,
                inside(stat,mouse_x,mouse_y)?SHEET_GOLD:SHEET_IVORY);
        }
        if(inside(stat,mouse_x,mouse_y)) {
            inventory_detail_update(actor,actor,i+1);
            hud_control_hint(game_text(modern_intgame_text(i?63:57)),stat,stat.x+stat.w/2,360);
        }
    }
}

static tig_art_id_t equipment_art(int64_t obj)
{
    int art_field=OBJ_F_ITEM_INV_AID;
    switch(obj_field_int32_get(obj,OBJ_F_TYPE)) {
    case OBJ_TYPE_WEAPON:art_field=OBJ_F_WEAPON_PAPER_DOLL_AID;break;
    case OBJ_TYPE_ARMOR:art_field=OBJ_F_ARMOR_PAPER_DOLL_AID;break;
    }
    return obj_field_int32_get(obj,art_field);
}
static void equipment_slots(SDL_FRect r,int side,int mode,int64_t actor)
{
    // The equipment artwork is square. Keep its hit targets on the same scale.
    float side_length=fminf(r.w,r.h);
    r.x+=(r.w-side_length)/2;r.y+=(r.h-side_length)/2;
    r.w=r.h=side_length;
    /* Map each anatomical slot to the engine’s unscaled hit target. */
    const int coords[9][4]={{151,107,64,64},{247,107,32,32},{279,107,32,32},{247,139,64,32},
        {23,170,96,128},{247,171,96,128},{119,171,128,160},{55,107,64,64},{150,331,64,64}};
    const int target[9][4]={{157,182,42,42},{220,182,21,21},{241,182,21,21},{220,203,42,21},
        {73,223,63,85},{220,224,63,85},{136,224,84,106},{94,182,42,42},{156,330,42,42}};
    const float layout[9][4]={{.36f,.04f,.28f,.22f},{.70f,.04f,.12f,.11f},{.82f,.04f,.12f,.11f},{.70f,.15f,.24f,.11f},
        {.04f,.27f,.26f,.41f},{.70f,.27f,.26f,.41f},{.30f,.26f,.40f,.44f},{.07f,.04f,.24f,.22f},{.36f,.70f,.28f,.26f}};
    if(drawing_game_window)game_doll(r);
    else if(inventory_rack)SDL_RenderTexture(renderer,inventory_rack,NULL,&r);
    else {fill(r,(SDL_Color){3,4,5,255});outline(r,GOLD);}
    int64_t worn[9];
    SDL_FRect places[9];
    for(int i=0;i<9;i++) {
        int xx,yy;
        if(side==1) {xx=target[i][0]+target[i][2]/2;yy=target[i][1]+target[i][3]/2+41;}
        else {xx=coords[i][0]+coords[i][2]/2+(mode==INVEN_UI_MODE_INVENTORY || mode>=INVEN_UI_MODE_NPC_IDENTIFY?0:345);yy=coords[i][1]+coords[i][3]/2+41;}
        SDL_FRect slot={r.x+layout[i][0]*r.w,r.y+layout[i][1]*r.h,layout[i][2]*r.w,layout[i][3]*r.h};
        if(!inventory_rack && !drawing_game_window)outline(slot,MUTED);
        panel_region(slot,xx,yy,0,0,2);
        int64_t obj=modern_inventory_at(xx,yy);
        places[i]=slot;
        worn[i]=obj!=inven_ui_drag_item_obj_get()?obj:0;
        if(worn[i])item_aura(obj,equipment_art(obj),slot,3);
    }
    for(int i=0;i<9;i++) {
        SDL_FRect slot=places[i];
        int64_t obj=worn[i];
        if(obj) {
            if(inside(slot,mouse_x,mouse_y)) {
                inventory_hover = obj;
                inventory_item_light(slot);
            }
            slot.x+=3;slot.y+=3;slot.w-=6;slot.h-=6;
            inventory_item(equipment_art(obj),slot);
            draw_item_fit(obj,actor,slot);
        } else {
            if(drawing_game_window)game_casting(i,r);
            else inventory_stat_icon(modern_inventory_silhouette(i),slot);
            if(inside(slot,mouse_x,mouse_y) || inven_ui_drag_item_obj_get())outline(slot,MUTED);
        }
    }
    inventory_totals(r,actor,side==1,true);
}
static void inventory_plate(SDL_FRect r)
{
    if(sheet_texture)SDL_RenderTexture(renderer,sheet_texture,&(SDL_FRect){240,8,847,215},&r);
    else {fill(r,(SDL_Color){4,6,3,255});outline(r,GOLD);}
}

/* Keep the figures visible even when the translated label needs an ellipsis. */
static void inventory_value(SDL_FRect row,const char* label,const char* value,SDL_Color color)
{
    float width=ceilf(button_text_bounds(0,value).w)+2;
    button_label(0,label,(SDL_FRect){row.x,row.y,row.w-width-(drawing_game_window?6:10),row.h},false,drawing_game_window?GAME_QUIET:MUTED);
    button_label(0,value,(SDL_FRect){row.x+row.w-width,row.y,width,row.h},true,color);
}

static void inventory_load(int64_t actor,float x,float y,float width)
{
    int weight=item_total_weight(actor),capacity=stat_level_get(actor,STAT_CARRY_WEIGHT);
    int level=critter_encumbrance_level_get(actor);
    SDL_Color color=level>=ENCUMBRANCE_LEVEL_SIGNIFICANT?UI_RED:MENU_IVORY;
    char value[80];
    snprintf(value,sizeof(value),"%d / %d",weight,capacity);
    inventory_value((SDL_FRect){x,y,width,30},game_text(modern_inventory_text(9)),value,color);
    float ratio=capacity>0?SDL_clamp((float)weight/capacity,0.0f,1.0f):weight>0?1.0f:0.0f;
    fill((SDL_FRect){x,y+32,width,4},(SDL_Color){72,54,33,255});
    if(ratio>0)fill((SDL_FRect){x,y+32,width*ratio,4},level>=ENCUMBRANCE_LEVEL_SIGNIFICANT?UI_RED:GOLD);
    const char* level_name=game_text(critter_encumbrance_level_name(level));
    char label[256];
    snprintf(label,sizeof(label),"%s : %s",game_text(modern_inventory_text(10)),level_name);
    int speed=stat_level_get(actor,STAT_SPEED);
    snprintf(value,sizeof(value),"%s %d",game_text(stat_name(STAT_SPEED)),speed);
    if(button_text_bounds(0,label).w+button_text_bounds(0,value).w+12>width)
        snprintf(value,sizeof(value),"%s %d",game_text(stat_short_name(STAT_SPEED)),speed);
    const char* status=button_text_bounds(0,label).w+button_text_bounds(0,value).w+12<=width?label:level_name;
    inventory_value((SDL_FRect){x,y+39,width,30},status,value,GOLD);
}

static void inventory_header(const ModernInventory* inv,bool single,SDL_FRect identity,SDL_FRect player)
{
    int64_t actor=single?inv->pc:inv->target;
    if(actor){
        SDL_FRect title=identity;
        title.h=32;
        if(inv->merchant)title.w-=116;
        button_label(2,actor_name(actor),title,false,GOLD);
        /* Load belongs to the trading partner, even with separate stock. */
        if(single || (inv->mode==INVEN_UI_MODE_BARTER && obj_type_is_critter(obj_field_int32_get(actor,OBJ_F_TYPE))))
            inventory_load(actor,identity.x,identity.y+35,identity.w);
    }
    if(!single){
        float name_width=player.w*.43f;
        button_label(2,actor_name(inv->pc),(SDL_FRect){player.x,player.y,name_width,32},true,GOLD);
        inventory_load(inv->pc,player.x+name_width+12,player.y,player.w-name_width-12);
    }
}

static void draw_requirements(const ModernRequirements* requirements,SDL_FRect row)
{
    for(int i=0;i<requirements->count;i++) {
        const ModernExpertise* entry=&requirements->entries[i];
        const char* name=game_text(tech_discipline_name_get(entry->discipline));
        // The current expertise used to be available only on mouse hover.
        // Show it on the row itself, including when using the controller.
        char value[48];
        snprintf(value, sizeof(value), "%d / %d+", entry->current, entry->minimum);
        if (button_text_bounds(0, name).w + button_text_bounds(0, value).w + 12 > row.w)
            snprintf(value, sizeof(value), "%d/%d+", entry->current, entry->minimum);
        inventory_value(row, name, value, entry->current >= entry->minimum ? MENU_IVORY : drawing_game_window ? GAME_BAD : UI_RED);
        if(inside(row,mouse_x,mouse_y))
            snprintf(button_overflow_hint, sizeof(button_overflow_hint), "%s  %d / %d+", name, entry->current, entry->minimum);
        row.y+=row.h;
    }
}

static void inventory_delta(SDL_FRect r,int label,int difference,bool lower_better)
{
    char line[256];
    snprintf(line,sizeof(line),"%s  %+d",game_text(modern_intgame_text(label)),difference);
    SDL_Color color=!difference?SHEET_IVORY:(difference<0)==lower_better
        ?(SDL_Color){139,213,122,255}:(SDL_Color){255,137,109,255};
    button_label(0,line,r,false,color);
}

static int inventory_detail_card(SDL_FRect r,ModernDetails* details,int scroll,int action,
    int64_t pc,int64_t item,int64_t equipped)
{
    if(sheet_panels)texture_frame(sheet_panels,(SDL_FRect){1258,145,522,684},r,12,12,9);
    else {fill(r,(SDL_Color){4,6,3,255});outline(r,GOLD);}
    if(!details->count)return 0;
    SDL_FRect art={r.x+15,r.y+12,77,92};
    if(item && obj_handle_is_valid(item)){
        const tig_art_id_t id=obj_field_int32_get(item,OBJ_F_ITEM_INV_AID);
        fill(art,(SDL_Color){22,15,9,255});outline(art,MUTED);
        item_aura_framed(item,id,(SDL_FRect){art.x+3,art.y+3,art.w-6,art.h-6},1);
        draw_art_id(id,
            (SDL_FRect){art.x+4,art.y+4,art.w-8,art.h-8},true);
        // The examine icon includes the item's affinity and identified curses.
        if(details->icon>=0)draw_art(details->icon,(SDL_FRect){art.x+art.w-34,art.y+art.h-34,34,34},true);
    }else if(details->icon>=0)draw_art(details->icon,art,true);
    SDL_FRect title={r.x+102,r.y+13,r.w-116,40};
    button_label(2,game_text(details->lines[0]),title,false,SHEET_GOLD);
    if(equipped){
        SDL_FRect delta={title.x,r.y+51,title.w,25};
        if(obj_field_int32_get(item,OBJ_F_TYPE)==OBJ_TYPE_WEAPON && obj_field_int32_get(equipped,OBJ_F_TYPE)==OBJ_TYPE_WEAPON){
            inventory_delta(delta,8,item_weapon_magic_speed(item,pc)-item_weapon_magic_speed(equipped,pc),false);
            delta.y+=25;
        }
        inventory_delta(delta,4,item_weight(item,pc)-item_weight(equipped,pc),true);
    }
    rule(r.x+16,r.y+112,r.w-32,MUTED);
    char body[40000]={0};
    int start=button_text_bounds(2,game_text(details->lines[0])).w>title.w?0:1;
    for(int i=start;i<details->count;i++) {
        SDL_strlcat(body,game_text(details->lines[i]),sizeof(body));
        SDL_strlcat(body,"\n",sizeof(body));
    }
    SDL_FRect content={r.x+16,r.y+120,r.w-62,r.h-134};
    ModernRequirements req=modern_written_requirements(pc,item);
    if(req.count) {
        float step=fmaxf(28,text_line_height());
        draw_requirements(&req,(SDL_FRect){content.x,content.y,content.w,step});
        float offset=step*req.count+12;
        content.y+=offset;content.h-=offset;
    }
    int rows=menu_paragraph(body,(SDL_FRect){0,0,content.w,0},0,GOLD);
    int reason=draw_item_reason(item,pc,(SDL_FRect){0,0,content.w,0},INT_MAX);
    int visible=(int)(content.h/text_line_height());
    int maximum=rows+reason-visible;if(maximum<0)maximum=0;
    if(scroll>maximum)scroll=maximum;
    if(reason)draw_item_reason(item,pc,content,scroll);
    int above=reason>scroll?reason-scroll:0;
    if(above<visible)menu_paragraph(body,(SDL_FRect){content.x,content.y+above*text_line_height(),content.w,
        content.h-above*text_line_height()},scroll>reason?scroll-reason:0,SHEET_IVORY);
    if(maximum) {
        menu_button((SDL_FRect){r.x+r.w-42,r.y+119,28,38},action,"^",scroll>0);
        menu_button((SDL_FRect){r.x+r.w-42,r.y+r.h-52,28,38},action+1,"v",scroll<maximum);
    }
    return maximum;
}
/* Layout diagnostics contain dimensions only, never item names or quotes. */
static void inventory_feedback_log(int mode,int source,int rows,SDL_FRect box,float actions_bottom)
{
    static int previous_mode=-1,previous_source=-1,previous_rows=-1;
    static float previous_w,previous_h,previous_line_height;
    float line_height=text_line_height();
    if(mode==previous_mode && source==previous_source && rows==previous_rows
        && canvas_w==previous_w && canvas_h==previous_h && line_height==previous_line_height)return;
    previous_mode=mode;previous_source=source;previous_rows=rows;
    previous_w=canvas_w;previous_h=canvas_h;previous_line_height=line_height;
    static Uint64 window;
    static int count;
    Uint64 now=SDL_GetTicks();
    if(now-window>=1000){window=now;count=0;}
    if(count++>=20)return;
    int saved_errno=errno;
    FILE* log=fopen("ArcanumModern/inventory-layout.log","ab+");
    if(log){
        fseek(log,0,SEEK_END);
        if(ftell(log)>=1024*1024){
            fclose(log);log=NULL;
            if(remove("ArcanumModern/inventory-layout.previous.log")==0 || errno==ENOENT)
                if(rename("ArcanumModern/inventory-layout.log","ArcanumModern/inventory-layout.previous.log")==0)
                    log=fopen("ArcanumModern/inventory-layout.log","ab");
        }
        if(log){
            fprintf(log,"ticks_ms=%llu mode=%d viewport=%.0fx%.0f source=%d rows=%d line_height=%.1f feedback=%.1f,%.1f,%.1f,%.1f actions_bottom=%.1f overlap=%d\n",
                (unsigned long long)now,mode,canvas_w,canvas_h,source,rows,line_height,
                box.x,box.y,box.w,box.h,actions_bottom,source!=0 && box.y<actions_bottom);
            fclose(log);
        }
    }
    errno=saved_errno;
}

static void inventory_counter(int64_t pc,int index,SDL_FRect r)
{
    static const int prototypes[]={BP_GOLD,BP_ARROW,BP_BULLET,BP_BATTERY,BP_FUEL};
    int64_t proto=sub_4685A0(prototypes[index]);
    char value[24];
    snprintf(value,sizeof(value),"%d",index?item_ammo_quantity_get(pc,index-1):item_gold_get(pc));
    float size=SDL_clamp(r.w-button_text_bounds(1,value).w-6,0,r.w*.4f);
    if(proto && size>12)draw_art_id(obj_field_int32_get(proto,OBJ_F_ITEM_INV_AID),(SDL_FRect){r.x,r.y,size,r.h},true);
    SDL_FRect box={r.x+size,r.y+4,r.w-size,r.h-8};
    fill(box,(SDL_Color){5,5,4,255});outline(box,MUTED);
    button_label(1,value,box,true,SHEET_IVORY);
}

static SDL_FRect inventory_identity(const ModernInventory* inv,SDL_FRect r,bool single)
{
    if(single){
        float size=fminf(136,r.w*.266f);
        SDL_FRect round={r.x,r.y+(r.h-size)/2,size,size};
        if(sheet_texture)SDL_RenderTexture(renderer,sheet_texture,&(SDL_FRect){2,0,240,240},&round);
        if(mainmenu_ui_is_active() || !sheet_draw_lens(inv->pc,(SDL_FRect){round.x,round.y,round.w/108*800,0})){
            tig_art_id_t art=obj_field_int32_get(inv->pc,OBJ_F_CURRENT_AID);
            if(tig_art_type(art)==TIG_ART_TYPE_CRITTER)
                draw_art_id(tig_art_id_frame_set(tig_art_id_rotation_set(art,4),0),
                    (SDL_FRect){round.x+size*.22f,round.y+size*.13f,size*.56f,size*.74f},true);
        }
        r.x+=size+4;r.w-=size+4;
    }
    inventory_plate(r);
    int64_t obj=single?inv->pc:inv->target;
    if(!obj)return (SDL_FRect){0};
    float pw=fminf(r.h*.7f,r.w*.23f);
    SDL_FRect face={r.x+22,r.y+(r.h-pw)/2,pw,pw};
    /* Match dialogue portraits, including custom HD replacements. Containers
     * and unillustrated NPCs use the engine's examination icon. */
    int number=obj_type_is_critter(obj_field_int32_get(obj,OBJ_F_TYPE))?portrait_get(obj):0;
    if(number<=0 || !draw_portrait(number,face)){
        if(!intgame_examine_portrait(inv->pc,obj,&number))draw_art(number,face,true);
        else if(single)draw_portrait(number,face);
    }
    inventory_face=(SDL_FRect){0};
    if(single && inventory_can_switch_member(inv)) {
        inventory_face=face;
        if(inside(face,mouse_x,mouse_y))outline(face,GOLD);
        if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){face,2420,true};
    }
    /* Leave the brass scrollwork clear of the speed and gold counters. */
    float tx=face.x+pw+9,tw=r.x+r.w-fmaxf(30,r.w*.08f)-tx;
    if(inv->merchant)inventory_counter(obj,0,(SDL_FRect){tx+tw-112,r.y+8,112,37});
    return (SDL_FRect){tx,r.y+(r.h>100?10:31),tw,32};
}

/* Six rows are visible at once, independently of the classic grid's scroll.
 * Rebuild from the engine's occupied slots so multi-cell items appear once. */
enum { STOCK_ROWS=6, STOCK_WINDOW=STOCK_ROWS+2 };
static int stock_first,stock_last;
static int stock_slots[STOCK_WINDOW];

/* Keep the focus on the same visible edge, but address the newly revealed
 * item immediately so a confirm in this input tick uses the right slot. */
static bool inventory_stock_step(int* slot,int dy)
{
    if((dy<0?stock_first==0:stock_first>=stock_last) || inven_ui_drag_item_obj_get())return false;
    int edge=stock_first+(dy<0?0:STOCK_ROWS-1);
    if(*slot!=stock_slots[edge%STOCK_WINDOW])return false;
    stock_first+=dy;
    *slot=stock_slots[(edge+dy)%STOCK_WINDOW];
    modern_pad_log("stock-scroll",stock_first,*slot);
    return true;
}

static void inventory_scroll(int direction)
{
    ModernInventory inv;
    if(modern_inventory_state(&inv) && inv.merchant && !inv.target_paperdoll){
        if(!inven_ui_drag_item_obj_get())stock_first=SDL_clamp(stock_first+direction,0,stock_last);
    }else modern_inventory_scroll(direction);
}

static void inventory_stock(const ModernInventory* inv,SDL_FRect r,float cell)
{
    int count=0;
    int64_t held=inven_ui_drag_item_obj_get();
    for(int i=0;i<10*(inv->scroll_limit+inv->rows);i++){
        int64_t obj=modern_inventory_at(i,-1);
        if(!obj || item_inventory_location_get(obj)!=i || !inventory_match(obj))continue;
        /* Retain the visible page and its neighbours, including when a
         * sale or a filter shortens the list and shifts the page back. */
        if(count<=stock_first+STOCK_ROWS)stock_slots[count%STOCK_WINDOW]=i;
        count++;
    }
    stock_last=count>STOCK_ROWS?count-STOCK_ROWS:0;
    stock_first=SDL_clamp(stock_first,0,stock_last);
    SDL_FRect tray=r;
    r.w-=44;
    if(!drawing_game_window){fill(r,(SDL_Color){4,4,3,255});outline(r,GOLD);}
    float height=r.h/STOCK_ROWS;
    for(int i=0;i<STOCK_ROWS;i++){
        SDL_FRect row={r.x+2,r.y+i*height+2,r.w-4,height-4};
        if(drawing_game_window){
            row=(SDL_FRect){r.x,r.y+i*height,r.w,height};
            if(i)game_seam((SDL_FRect){row.x+15,row.y-1.5f,row.w-36,3});
        }else if(i)rule(r.x+1,row.y-2,r.w-2,MUTED);
        if(stock_first+i>=count){
            if(held)panel_region(row,24,225,0,0,2);
            continue;
        }
        int slot=stock_slots[(stock_first+i)%STOCK_WINDOW];
        int64_t obj=modern_inventory_at(slot,-1);
        panel_region(row,slot,-1,0,0,2);
        if(!obj || obj==held)continue;
        if(inside(row,mouse_x,mouse_y)){
            inventory_hover = obj;
            if(drawing_game_window)game_row_light(row);
            else fill(row, UI_RED_WASH);
        }
        if(!drawing_game_window)draw_art_id(obj_field_int32_get(obj,OBJ_F_ITEM_INV_AID),(SDL_FRect){row.x+6,row.y+3,60,row.h-6},true);
        draw_item_fit(obj,inv->pc,(SDL_FRect){row.x+2,row.y+1,50,row.h-2});
        char name[MAX_STRING],label[GAME_TEXT_PRESENTATION_CAPACITY+32],price[32];int field;
        object_examine_display(obj,inv->pc,name,sizeof(name));
        if(sub_462410(obj,&field)!=-1)snprintf(label,sizeof(label),"%s  ×%d",game_text(name),obj_field_int32_get(obj,field));
        else SDL_strlcpy(label,game_text(name),sizeof(label));
        if(!drawing_game_window)button_label(1,label,(SDL_FRect){row.x+70,row.y,row.w-162,row.h},false,SHEET_IVORY);
        /* NPC-to-player only. Never run the player's scripted sell check here. */
        int cost=inv->target!=modern_party_selected()?item_cost(obj,inv->target,inv->pc,false):0;
        if(drawing_game_window){
            game_stock_row(row,obj,label,cost,cell);
            continue;
        }
        if(cost>0){
            snprintf(price,sizeof(price),"%d",cost);
            button_label(1,price,(SDL_FRect){row.x+row.w-90,row.y,58,row.h},true,SHEET_GOLD);
            int64_t coin=sub_4685A0(BP_GOLD);
            if(coin)draw_art_id(obj_field_int32_get(coin,OBJ_F_ITEM_INV_AID),
                (SDL_FRect){row.x+row.w-32,row.y+row.h/2-13,28,26},true);
        }
    }
    if(drawing_game_window){
        game_scrollbar((SDL_FRect){tray.x+tray.w-43.5f,tray.y+4.5f,39,tray.h-9},735,736,stock_first,stock_last);
        return;
    }
    float sx=r.x+r.w+5;
    menu_button((SDL_FRect){sx,r.y,39,44},735,"^",stock_first>0);
    menu_button((SDL_FRect){sx,r.y+r.h-44,39,44},736,"v",stock_first<stock_last);
    float track=r.h-104;
    fill((SDL_FRect){sx+17,r.y+52,5,track},(SDL_Color){16,9,3,255});
    fill((SDL_FRect){sx+14,r.y+52+(track-36)*stock_first/(stock_last?stock_last:1),11,36},GOLD);
}

static const char* inventory_toggle_label(bool showing_equipment)
{
    return showing_equipment?game_text(modern_intgame_text(1006)):tr("Équipement","Equipment");
}

static InventoryPlaces inventory_places(const ModernInventory* inv,bool single,SDL_FRect r)
{
    InventoryPlaces p={0};
    float x=r.x,y=r.y,w=r.w;
    inventory_columns(&p,r,single,10,12);
    const float left=p.left,cw=p.cw,right=p.right,bag=p.bag,rail=p.rail,rw=p.rw;
    bool barter=inv->mode==INVEN_UI_MODE_BARTER;
    p.identity=(SDL_FRect){left,y+20,cw,single || barter?134:95};
    p.player=(SDL_FRect){right,y+17,rail+rw-right,69};
    float rack_y=y+164+(barter && !inv->merchant?39:0);
    p.rack=(SDL_FRect){left,rack_y,cw,y+686-rack_y};
    p.target_toggle=(SDL_FRect){left,rack_y-45,cw,37};
    p.own_toggle=(SDL_FRect){right,y+52,p.player.w*.43f,35};
    p.query=(SDL_FRect){right,y+(single?32:91),bag,37};
    float query_y=p.query.y;
    if(inv->merchant && !p.compact){
        p.sale=(SDL_FRect){right+bag*.68f,query_y,bag*.32f,p.query.h};
        p.query.w=bag*.68f-4;
    }
    const float widths[]={.15f,.19f,.22f,.25f,.19f};
    float fx=right;
    for(int i=0;i<5;i++){
        bool second=p.compact && i>=3;
        if(second && i==3)fx=right;
        float portion=p.compact?(second && !inv->merchant?.5f:1.0f/3):widths[i];
        float fw=(bag+3)*portion;
        p.tabs[i]=(SDL_FRect){fx,query_y+(second?81:41),fw-3,36};
        fx+=fw;
    }
    if(p.compact && inv->merchant)p.sale=(SDL_FRect){fx,query_y+81,right+bag-fx,36};
    p.grid=(SDL_FRect){right,query_y+(p.compact?126:86),bag,0};
    p.purse=(SDL_FRect){rail,y+(single?68:98),rw,43};
    p.arrange=(SDL_FRect){rail,y+350,rw,46};
    p.totals=(SDL_FRect){rail,y+401,rw,36};
    p.feedback=(SDL_FRect){left,y+698,p.detail-left-15,58};
    float plate=rw*292/488;
    p.plate=(SDL_FRect){rail,p.feedback.y-8-plate,rw,plate};
    p.plate_step=plate+8;
    p.inspector=(SDL_FRect){p.detail,y+20,p.dw,666};
    p.take=(SDL_FRect){left,y+703,cw/2-3,42};
    p.give=(SDL_FRect){left+cw/2+3,y+703,cw/2-3,42};
    p.accept=(SDL_FRect){x+w-275,y+766,240,48};
    return p;
}

/* The two cards of the inspector, or one tall card when there is nothing to compare. */
static void inventory_cards(InventoryPlaces* p,bool two)
{
    SDL_FRect r=p->inspector;
    p->first=(SDL_FRect){p->detail+16,r.y+18,p->dw-32,r.h-90};
    if(two)p->first.h=(r.h-128)/2;
    p->compare=(SDL_FRect){p->first.x,p->first.y+p->first.h+10,p->first.w,42};
    p->caption=(SDL_FRect){p->first.x,p->compare.y+43,p->first.w,38};
    p->second=(SDL_FRect){p->first.x,p->compare.y+82,p->first.w,p->first.h};
}

static void draw_quantity(void)
{
    if(game_fittings_sheet){draw_quantity_window();return;}
    int amount,max;modern_quantity_state(&amount,&max);
    drawing_game_window=false; /* its own look, over the window */
    float qx=canvas_w/2-280,qy=canvas_h/2-110;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,150});frame((SDL_FRect){qx,qy,560,220});
    button_count=0;panel_region_count=0;
    char number[80];snprintf(number,sizeof(number),"%d / %d",amount,max);centered(3,number,canvas_w/2,qy+30,GOLD);
    menu_button((SDL_FRect){qx+25,qy+30,65,48},760,"-",amount>0);
    menu_button((SDL_FRect){qx+470,qy+30,65,48},761,"+",amount<max);
    menu_button((SDL_FRect){qx+190,qy+87,180,40},762,">>",true);
    menu_button((SDL_FRect){qx+25,qy+145,240,50},763,menu_text(260),amount>0);
    menu_button((SDL_FRect){qx+295,qy+145,240,50},764,menu_text(54),true);
}
static void draw_inventory(void)
{
    ModernInventory inv;if(!modern_inventory_state(&inv))return;
    if(game_window_over_world())fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,117});
    else panel_backdrop();
    inventory_hover=0;inventory_hover_rect=(SDL_FRect){0};
    drawing_game_window=game_sheet!=NULL;
    bool single=inv.mode==INVEN_UI_MODE_INVENTORY || inv.mode>=INVEN_UI_MODE_NPC_IDENTIFY;
    float w=fminf(1550,canvas_w-28),x=(canvas_w-w)/2,y=(canvas_h-834)/2+18;
    bool party=inv.mode==INVEN_UI_MODE_INVENTORY && inventory_party_visible();
    if(party){y+=10;inventory_party_layout((SDL_FRect){x,y,w,834});}
    inventory_rect=(SDL_FRect){x,y,w,834};
    InventoryPlaces p=drawing_game_window?game_inventory_places(&inv,single,inventory_rect):inventory_places(&inv,single,inventory_rect);
    if(drawing_game_window)game_case((SDL_FRect){x+1.7f,y,w-3.4f,830});
    else frame(inventory_rect);
    if(party)draw_inventory_party(&inv);
    binding_dock=(SDL_FRect){x+w*.28f,y+766,w*.44f,48};
    SDL_FRect feedback=p.feedback;
    if(inv.transfer_all){feedback.x+=p.cw+12;feedback.w-=p.cw+12;}
    bool refused=item_refusal_visible(inv.pc);
    int feedback_source=inv.feedback && *inv.feedback?1:
        *message_text && message_time!=item_refusal.shown && SDL_GetTicks()-message_time<12000?2:0;
    if(drawing_game_window)game_header(&inv,single,&p);
    else {
        SDL_FRect identity=inventory_identity(&inv,p.identity,single);
        inventory_header(&inv,single,identity,p.player);
    }
    if(single)equipment_slots(p.rack,0,inv.mode,inv.pc);
    else {
        if(inventory_target_dressed(&inv))
            text_in_button(p.target_toggle,734,inventory_toggle_label(inv.target_paperdoll),false,true);
        if(inv.merchant){
            game_tray(p.rack);
            inventory_stock(&inv,p.rack,p.grid.w/10);
        }else if(inv.target_paperdoll)equipment_slots(p.rack,1,inv.mode,inv.target);
        else if(inv.rows==12 && !inv.scroll_limit) {
            float tw=fminf(p.cw,p.rack.h*10/12);
            SDL_FRect grid={p.left+(p.cw-tw)/2,p.rack.y,tw,0};
            game_tray((SDL_FRect){grid.x,grid.y,tw,tw*1.2f});
            inventory_grid(grid,8,209,inv.rows,0,inv.pc);
        } else {
            float tw=fminf(p.cw-50,510);
            SDL_FRect grid={p.left,p.rack.y,tw,0};
            game_tray((SDL_FRect){grid.x,grid.y,tw,tw*inv.rows/10});
            inventory_grid(grid,8,inv.mode==INVEN_UI_MODE_BARTER?209:177,inv.rows,inv.scroll,inv.pc);
            menu_button((SDL_FRect){p.left+tw+6,p.rack.y,42,46},735,"^",inv.scroll>0);
            menu_button((SDL_FRect){p.left+tw+6,p.rack.y+54,42,46},736,"v",inv.scroll<inv.scroll_limit);
        }
        text_in_button(p.own_toggle,733,inventory_toggle_label(inv.paperdoll),false,true);
    }
    const char* search=*inventory_query?inventory_query:tr("Rechercher un objet...","Find an item...");
    if(inv.merchant && !p.compact)button(p.sale,2409,tr("Vendables","Sellable"),-1,inv.sellable,!inven_ui_drag_item_obj_get());
    if(drawing_game_window){
        game_search(p.query,2400,search,!*inventory_query,inventory_searching);
        game_filters(&p,0,p.compact?2:4,2401,inventory_filter);
        if(p.compact)game_filters(&p,3,4,2401,inventory_filter);
    }else {
        button(p.query,2400,"",-1,inventory_searching,true);
        button_label(0,search,(SDL_FRect){p.query.x+10,p.query.y+2,p.query.w-20,p.query.h-4},false,SHEET_IVORY);
        for(int i=0;i<5;i++){
            SDL_FRect tab=p.tabs[i];
            button(tab,2401+i,"",-1,inventory_filter==i,true);
            button_label(BUTTON_FONT,inventory_filter_name(i),(SDL_FRect){tab.x+4,tab.y+2,tab.w-8,tab.h-4},true,
                inventory_filter==i?SHEET_GOLD:menu_control_color(tab,false,true));
        }
    }
    if(inv.merchant && p.compact)button(p.sale,2409,tr("Vendables","Sellable"),-1,inv.sellable,!inven_ui_drag_item_obj_get());
    SDL_FRect field={p.right,p.grid.y,p.bag,p.bag*1.2f};
    if(inv.paperdoll && !single)equipment_slots(field,0,inv.mode,inv.pc);
    else {
        game_tray(field);
        inventory_grid(p.grid,368,49,12,0,inv.pc);
    }
    if(drawing_game_window)game_purse(inv.pc,p.purse);
    else for(int i=0;i<5;i++)inventory_counter(inv.pc,i,(SDL_FRect){p.purse.x,p.purse.y+i*49,p.purse.w,p.purse.h});

    /* Drag targets retain the engine's use/drop/transaction checks. */
    int targets[3][3]={{inv.drop,inv.drop_x,inv.drop_y},{inv.use,inv.use_x,inv.use_y},{inv.gamble,inv.gamble_x,inv.gamble_y}};
    const int icons[3]={224,342,345},plates[3]={PIECE_DROP,PIECE_USE,PIECE_GAMBLE};
    for(int i=0;i<3;i++)if(targets[i][0]) {
        SDL_FRect target=p.plate;
        target.y-=i*p.plate_step;
        if(drawing_game_window)game_cast_plate(plates[i],target,false);
        else if(inventory_actions_texture) {
            /* Sample the brass oval and mounting plate without the atlas presentation frame. */
            float aw,ah;SDL_GetTextureSize(inventory_actions_texture,&aw,&ah);
            const float atlas_x[]={90,782,1474};
            SDL_FRect src={atlas_x[i]*aw/2048,187*ah/683,488*aw/2048,292*ah/683};
            bool hover=inside(target,mouse_x,mouse_y);
            Uint8 shade=hover?255:232;
            SDL_SetTextureColorMod(inventory_actions_texture,shade,hover?100:shade,hover?80:shade);
            SDL_RenderTexture(renderer,inventory_actions_texture,&src,&target);
            SDL_SetTextureColorMod(inventory_actions_texture,255,255,255);
        } else draw_art(icons[i],target,true);
        panel_region(target,targets[i][1],targets[i][2],0,0,2);
    }
    if(drawing_game_window){
        game_cast_plate(PIECE_SORT,p.arrange,pressed_action==731);
        game_control(p.arrange,731,true);
    }else {
        /* Recreate the original scattered-items → grid symbol at native size. */
        SDL_FRect arrange=p.arrange;
        float rail=p.rail,s=(w-48)/1502;
        button(arrange,731,"",-1,false,true);
        SDL_Color arrange_color=menu_control_color(arrange,false,true);
        const int scattered[6][2]={{0,8},{15,0},{25,19},{3,27},{22,33},{33,6}};
        for(int i=0;i<6;i++)fill((SDL_FRect){rail+(7+scattered[i][0])*s,arrange.y+4+scattered[i][1],5,5},MUTED);
        control_symbol((SDL_FRect){rail+44*s,arrange.y+9,27*s,27},">",true,inside(arrange,mouse_x,mouse_y));
        for(int row=0;row<3;row++)for(int col=0;col<3;col++)
            fill((SDL_FRect){rail+(76+col*9)*s,arrange.y+11+row*9,6*s,6},arrange_color);
    }
    if(!single && !inv.paperdoll)
        inventory_totals(p.totals,inv.pc,false,false);
    if(inventory_hover)inventory_detail_update(inv.pc,inventory_hover,0);
    else if(!inventory_details.count || (inventory_detail_kind && inventory_detail_object!=inv.pc
        && (single || inv.merchant || !inv.target_paperdoll || inventory_detail_object!=inv.target)))
        inventory_detail_update(inv.pc,inv.pc,1);
    int64_t equipped=0;
    if(inventory_compare && inventory_detail_kind==0 && inventory_detail_object && obj_handle_is_valid(inventory_detail_object)) {
        int slot=item_location_get(inventory_detail_object);
        if(slot>=FIRST_WEAR_INV_LOC && slot<=LAST_WEAR_INV_LOC)equipped=item_wield_get(inv.pc,slot);
        if(equipped==inventory_detail_object)equipped=0;
    }
    SDL_FRect inspector=p.inspector;
    if(drawing_game_window){
        game_inventory_cards(&p,equipped!=0);
        game_piece(PIECE_STEEL,inspector);
    }else {
        inventory_cards(&p,equipped!=0);
        if(sheet_panels){
            SDL_RenderTexture(renderer,sheet_panels,&(SDL_FRect){0,256,615,595},&inspector);
            for(int i=0;i<4;i++){
                float cx=inspector.x+(i%2?inspector.w-10:10);
                float cy=inspector.y+(i/2?inspector.h-10:10);
                SDL_RenderTexture(renderer,sheet_texture,&(SDL_FRect){1124,150,24,24},&(SDL_FRect){cx-7,cy-7,14,14});
            }
        }else hud_panel(inspector);
    }
    ModernDetails comparison={0};
    if(equipped)modern_inventory_details(inv.pc,equipped,0,&comparison);
    if(drawing_game_window)game_cards_figures(&p,&inventory_details,inventory_detail_kind==0?inventory_detail_object:0,&comparison,equipped,inv.pc);
    button(p.compare,2406,tr("Comparer l'équipement","Compare equipment"),-1,inventory_compare,true);
    inventory_detail_rect=p.first;
    inventory_compare_rect=(SDL_FRect){0};
    inventory_detail_max=inventory_card(p.first,&inventory_details,inventory_detail_scroll,770,
        inv.pc,inventory_detail_kind==0?inventory_detail_object:0,equipped);
    if(inventory_detail_scroll>inventory_detail_max)inventory_detail_scroll=inventory_detail_max;
    if(equipped){
        inventory_compare_rect=p.second;
        button_label(0,tr("Actuellement équipé","Currently equipped"),p.caption,true,drawing_game_window?(SDL_Color){207,198,180,255}:SHEET_IVORY);
        inventory_compare_max=inventory_card(inventory_compare_rect,&comparison,inventory_compare_scroll,776,
            inv.pc,equipped,0);
        if(inventory_compare_scroll>inventory_compare_max)inventory_compare_scroll=inventory_compare_max;
    }
    const char* quote=feedback_source==1?game_text(inv.feedback):feedback_source==2?message_text:NULL;
    if(drawing_game_window) {
        /* Clear of the steel corner, and of Back in a shop of the menu. */
        float beside=mainmenu_ui_is_active()?236:16;
        feedback=game_tips_place(&inv,feedback,(SDL_FRect){p.left+beside,y+756,binding_dock.x-12-p.left-beside,GAME_BESIDE},quote);
        if(intgame_mode_get()!=INTGAME_MODE_QUANTITY)game_tips_draw(&inv);
    }
    if(!feedback_source && (inv.mode==INVEN_UI_MODE_BARTER || inv.mode==INVEN_UI_MODE_LOOT)
        && !(drawing_game_window && gamepad.active && gamepad.enabled && gamepad.device))
        button_label(0,tr("Maj + clic : transférer la pile","Shift + click: transfer stack"),feedback,false,drawing_game_window?GAME_QUIET:MUTED);

    if(inv.transfer_all) {
        bool ready=!inven_ui_drag_item_obj_get() && combat_input_actor()==inv.pc
            && (!combat_turn_based_is_active() || combat_input_ready(inv.pc));
        const char* take=tr("Tout transférer >","Transfer all >");
        char prompt[256];
        if(ready && inv.mode==INVEN_UI_MODE_LOOT && gamepad.active && gamepad.enabled && gamepad.device) {
            snprintf(prompt,sizeof(prompt),"%s %s",pad_mark_text(PAD_L3),take);
            take=prompt;
        }
        menu_button(p.take,2407,take,ready);
        menu_button(p.give,2408,tr("< Tout transférer","< Transfer all"),ready);
    }
    if(mainmenu_ui_is_active())menu_button((SDL_FRect){p.left,y+766,220,48},737,menu_text(7002),true);
    menu_button(p.accept,730,menu_text(260),true);
    if(inventory_face.w>0 && inside(inventory_face,mouse_x,mouse_y))
        hud_control_hint(tr("Personnage suivant (Tab)","Next character (Tab)"),inventory_face,inventory_face.x+inventory_face.w/2,360);
    if(inv.merchant && inside(p.sale,mouse_x,mouse_y))
        hud_control_hint(tr("« ! » signifie que le marchand manque d’or.","“!” means the merchant is short on gold."),p.sale,p.sale.x+p.sale.w/2,510);
    /* NPC service quotes share the engine feedback used by barter. */
    int feedback_rows=quote?menu_paragraph(quote,feedback,0,GOLD):0;
    inventory_feedback_log(inv.mode,feedback_source,feedback_rows,feedback,p.plate.y+p.plate.h);
    if(party)draw_inventory_party_hint(&inv);
    if(refused)draw_item_refusal();
    if(intgame_mode_get()==INTGAME_MODE_QUANTITY)draw_quantity();
}
/* Font 744 is the game's book illustration atlas, not a text alphabet. */
static void written_book_picture(const char* text,SDL_FRect rect,int offset,int font)
{
    tig_art_id_t id;
    if(!*text || tig_art_interface_id_create(font,0,0,0,&id)!=TIG_OK)return;
    ArtTexture* art=art_get(tig_art_id_frame_set(id,(unsigned char)*text-31));
    if(!art || !art->texture)return;
    float scale=fminf(rect.w/art->width,162.0f/art->height);
    SDL_FRect dst={rect.x+(rect.w-art->width*scale)/2,rect.y-offset*text_line_height()+(162-art->height*scale)/2,art->width*scale,art->height*scale};
    float top=fmaxf(dst.y,rect.y),bottom=fminf(dst.y+dst.h,rect.y+rect.h);
    if(bottom<=top)return;
    SDL_FRect src={0,(top-dst.y)/scale,art->width,(bottom-top)/scale};
    dst.y=top;dst.h=bottom-top;
    SDL_SetTextureColorMod(art->texture,INK.r,INK.g,INK.b);
    SDL_RenderTexture(renderer,art->texture,&src,&dst);
    SDL_SetTextureColorMod(art->texture,255,255,255);
}
/* Keep the original note newlines and inline telegram separators. Convert
 * each bounded fragment first, then lay out the entire body without the
 * single-entry conversion cap. At most ten entries and ten separators. */
static char* written_utf8_body(void)
{
    if (!modern_written_has_long_text()) return NULL;

    int count = 0;
    size_t size = 0;
    const char* text;
    while ((text = modern_written_body_fragment(count)) != NULL) {
        size += strlen(game_text(text));
        count++;
    }

    char* body = SDL_malloc(size + 1);
    if (!body) return NULL;
    char* dst = body;
    for (int i = 0; i < count; i++) {
        const char* fragment = game_text(modern_written_body_fragment(i));
        size_t length = strlen(fragment);
        if (length > size) {
            SDL_free(body);
            return NULL;
        }
        memcpy(dst, fragment, length);
        dst += length;
        size -= length;
    }
    *dst = '\0';
    return body;
}

typedef struct WrittenStyle {
    int font;
    float line;
    SDL_Color ink,title;
    bool raised; /* letters of iron, with their shadow */
    bool close; /* a title stands right over its text, in the same column */
    bool ornament; /* or over an ornament in the empty row */
    int page; /* the rows of a page or a column, if none should begin with an empty row */
} WrittenStyle;
static bool written_text_follows(int index)
{
    bool centered_text=false;int font=0;
    return modern_written_book_paragraph(index,&centered_text,&font) && !centered_text && font!=744 && font!=488;
}
static void written_ornament(SDL_FRect row);
static int written_document_page(SDL_FRect rect,int offset,const WrittenStyle* style,const char* telegram_body)
{
    const float line=style->line;
    int row=0,end=0,visible_rows=(int)(rect.h/line);
    for(int i=0;i<modern_written_paragraph_count();i++) {
        bool centered_text=false;int font=0;
        const char* source=modern_written_book_paragraph(i,&centered_text,&font);
        if(!source)continue;
        const char* text=telegram_body && i==MODERN_WRITTEN_TELEGRAM_BODY?telegram_body:game_text(source);
        bool picture=font==744 || font==488;
        int rows=picture?(int)ceilf(162/line):text_paragraph(style->font,line,text,(SDL_FRect){0,0,rect.w,0},0,style->ink,false);
        bool title=(style->close || style->ornament) && centered_text && !picture && rows<=3 && written_text_follows(i+1);
        if(title && style->close && row%style->page+rows>=style->page)row+=style->page-row%style->page;
        int skip=offset>row?offset-row:0,start=row>offset?row-offset:0;
        if(start<visible_rows && skip<rows) {
            SDL_FRect part={rect.x,rect.y+start*line,rect.w,(visible_rows-start)*line};
            if(picture)written_book_picture(source,part,skip,font);
            else {
                part.h+=line/2; /* it is divided by line again */
                if(style->raised)text_paragraph(style->font,line,text,(SDL_FRect){part.x+1.2f,part.y+1.6f,part.w,part.h},skip,(SDL_Color){0,0,0,200},centered_text);
                text_paragraph(style->font,line,text,part,skip,centered_text?style->title:style->ink,centered_text);
            }
        }
        row+=rows;end=row;
        if(title && style->close)continue;
        if(style->page && row%style->page==0)continue;
        if(title && row>=offset && row<offset+visible_rows)written_ornament((SDL_FRect){rect.x,rect.y+(row-offset)*line,rect.w,line});
        row++;
    }
    return end;
}
static int written_book_page(SDL_FRect rect,int offset)
{
    const WrittenStyle style={.font=1,.line=text_line_height(),.ink=INK,.title=INK};
    return written_document_page(rect,offset,&style,NULL);
}
static void draw_written_document(void)
{
    bool news=modern_written_kind()==WRITTEN_TYPE_NEWSPAPER;
    bool plaque=modern_written_kind()==WRITTEN_TYPE_PLAQUE;
    float w=fminf(news?1300:920,canvas_w-80),h=canvas_h-110,x=(canvas_w-w)/2,y=30;
    SDL_Color ink=plaque?(SDL_Color){223,219,203,255}:INK;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){10,8,6,150});
    frame((SDL_FRect){x-12,y-12,w+24,h+74});
    if(plaque){
        fill((SDL_FRect){x,y,w,h},(SDL_Color){36,40,41,255});
        outline((SDL_FRect){x+10,y+10,w-20,h-20},(SDL_Color){127,132,129,255});
        outline((SDL_FRect){x+14,y+14,w-28,h-28},(SDL_Color){61,65,64,255});
    }else material(paper_texture,(SDL_FRect){x,y,w,h});
    float top=35;
    if(news){
        /* Masthead uses installed translations, drawn in ink on paper. */
        centered(2,game_text(modern_written_heading(0)),x+w/2,y+24,INK);
        menu_paragraph_aligned(game_text(modern_written_heading(1)),(SDL_FRect){x+100,y+72,w-200,54},0,INK,true);
        text_draw(0,game_text(modern_written_heading(2)),x+30,y+18,INK);
        const char* exclusive=game_text(modern_written_heading(3));
        text_draw(0,exclusive,x+w-30-text_measure(0,exclusive),y+18,INK);
        rule(x+30,y+130,w-60,INK);top=150;
    }
    int columns=news?3:1;
    float column_width=(w-80-(columns-1)*44)/columns;
    SDL_FRect page={x+40,y+top,column_width,h-top-25};
    int rows=(int)(page.h/text_line_height());if(rows<1)rows=1;
    written_step=rows*columns;
    char* telegram_body=modern_written_kind()==WRITTEN_TYPE_TELEGRAM?written_utf8_body():NULL;
    const WrittenStyle style={.font=1,.line=text_line_height(),.ink=ink,.title=ink};
    int total=written_document_page((SDL_FRect){0,0,column_width,0},0,&style,telegram_body);
    written_max=total>0?((total-1)/written_step)*written_step:0;
    if(written_scroll>written_max)written_scroll=written_max;
    written_scroll=(written_scroll/written_step)*written_step;
    for(int i=0;i<columns;i++){
        written_document_page(page,written_scroll+i*rows,&style,telegram_body);
        if(i+1<columns)fill((SDL_FRect){page.x+page.w+21,page.y,1,page.h},(SDL_Color){108,94,68,180});
        page.x+=column_width+44;
    }
    SDL_free(telegram_body);
    menu_button((SDL_FRect){x+15,y+h+12,80,42},991,"<",written_scroll>0);
    menu_button((SDL_FRect){x+w-95,y+h+12,80,42},992,">",written_scroll<written_max);
    menu_button((SDL_FRect){x+w/2-115,y+h+12,230,42},990,menu_text(4003),true);
}
static void draw_written_book(void)
{
    float w=fminf(1280,canvas_w-80),h=canvas_h-110,x=(canvas_w-w)/2,y=30;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){10,8,6,150});
    frame((SDL_FRect){x-12,y-12,w+24,h+74});
    material(paper_texture,(SDL_FRect){x,y,w/2-5,h});
    material(paper_texture,(SDL_FRect){x+w/2+5,y,w/2-5,h});
    fill((SDL_FRect){x+w/2-5,y,10,h},(SDL_Color){50,32,17,255});
    SDL_FRect page={x+40,y+35,w/2-80,h-85};
    int page_rows=(int)(page.h/text_line_height());
    written_step=page_rows*2;
    int total=written_book_page((SDL_FRect){0,0,page.w,0},0);
    written_max=total>0?((total-1)/written_step)*written_step:0;
    if(written_scroll>written_max)written_scroll=written_max;
    written_scroll=(written_scroll/written_step)*written_step;
    written_book_page(page,written_scroll);
    page.x+=w/2;written_book_page(page,written_scroll+page_rows);
    char number[24];
    for(int side=0;side<2;side++) {
        snprintf(number,sizeof(number),"- %d -",written_scroll/page_rows+side+1);
        centered(1,number,x+w*(side?0.75f:0.25f),y+h-35,INK);
    }
    menu_button((SDL_FRect){x+15,y+h+12,80,42},991,"<",written_scroll>0);
    menu_button((SDL_FRect){x+w-95,y+h+12,80,42},992,">",written_scroll<written_max);
    menu_button((SDL_FRect){x+w/2-115,y+h+12,230,42},990,menu_text(4003),true);
}
#include "modern_written_windows.inc"
#include "modern_book_window.inc"
static void draw_written(void)
{
    if(game_papers_sheet){draw_written_window();return;}
    if(modern_written_is_book()){draw_written_book();return;}
    if(modern_written_kind()!=WRITTEN_TYPE_NOTE){draw_written_document();return;}
    written_step=3;
    char* body=written_utf8_body();
    const char* text=body?body:game_text(modern_written_text());
    float w=fminf(880,canvas_w-80),h=canvas_h-90,x=(canvas_w-w)/2,y=30;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){10,8,6,150});
    frame((SDL_FRect){x-12,y-12,w+24,h+24});
    material(paper_texture,(SDL_FRect){x,y,w,h-66});
    SDL_FRect content={x+55,y+38,w-110,h-145};
    int rows=menu_paragraph(text,(SDL_FRect){0,0,content.w,0},0,INK);
    written_max=rows-(int)(content.h/text_line_height());if(written_max<0)written_max=0;
    if(written_scroll>written_max)written_scroll=written_max;
    menu_paragraph(text,content,written_scroll,INK);
    SDL_free(body);
    if(written_max) {
        menu_button((SDL_FRect){x+w-48,y+20,36,42},991,"^",written_scroll>0);
        menu_button((SDL_FRect){x+w-48,y+h-120,36,42},992,"v",written_scroll<written_max);
    }
    menu_button((SDL_FRect){x+w-250,y+h-55,230,45},990,menu_text(4003),true);
}
static SDL_FRect memo_map_rect;
static ModernMap memo_map_state;
static int memo_hover=-1;
static SDL_FRect memo_hover_rect;
#include "modern_map_window.inc"
static void draw_map_note_hint(const char* label,SDL_FRect anchor)
{
    if(game_papers_sheet){draw_map_slip(label,anchor);return;}
    float width=fminf(fminf(520,canvas_w-16),ceilf(button_text_bounds(0,label).w)+24);
    int rows=menu_paragraph(label,(SDL_FRect){0,0,width-24,0},0,GOLD);
    SDL_FRect ink=button_text_bounds(0,"AgÉjy");
    float height=(rows-1)*text_line_height()+ink.h+20;
    float y=anchor.y>canvas_h/2?anchor.y-height-6:anchor.y+anchor.h+6;
    SDL_FRect tip={fmaxf(8,fminf(canvas_w-width-8,anchor.x)),
        fmaxf(8,fminf(canvas_h-height-8,y)),width,height};
    hud_panel(tip);
    menu_paragraph(label,(SDL_FRect){tip.x+12,tip.y+10-ink.y,width-24,rows*text_line_height()},0,GOLD);
}
static void draw_map_memo_hint(void)
{
    if(memo_hover<0 || memo_hover>=map_memo_count || memo_edit>=0)return;
    draw_map_note_hint(map_memos[memo_hover].text,memo_hover_rect);
}
static void draw_map_memos(ModernMap* map,SDL_FRect dest,float scale)
{
    notebook_sync();memo_map_rect=dest;memo_map_state=*map;
    memo_hover=-1;
    /* The notes belong to the map and keep their look. */
    LookSuit* worn=look_worn;
    look_wear(NULL);
    if(memos_visible)for(int i=0;i<map_memo_count;i++) {
        MapMemo* memo=&map_memos[i];if(!map_memo_matches(memo,map))continue;
        float x=dest.x+(memo->x-map->offset_x)*scale,y=dest.y+(memo->y-map->offset_y)*scale;
        if(x<dest.x+12 || y<dest.y+12 || x>dest.x+dest.w-12 || y>dest.y+dest.h-12)continue;
        SDL_FRect r={x-12,y-12,24,24};button(r,2200+i,"*",-1,false,true);
        if(inside(r,mouse_x,mouse_y)) {
            memo_hover=i;memo_hover_rect=r;
        }
    }
    look_wear(worn);
}
#include "modern_map_memo_coordinates.inc"

static bool memo_action(int action)
{
    if(action==2199){memo_menu_open=!memo_menu_open;memo_placing=false;return true;}
    if(action==2190){memo_menu_open=false;memo_placing=!memo_placing;return true;}
    if(action==2191){
        memos_visible=!memos_visible;
        save_settings();
        return true;
    }
    if(action==752){
        map_exits_visible=!map_exits_visible;
        save_settings();
        return true;
    }
    if(action>=2200 && action<2200+map_memo_count){
        if(map_memo_matches(&map_memos[action-2200],&memo_map_state)){
            memo_draft=map_memos[action-2200];memo_focus(action-2200);
        }
        return true;
    }
    if(action==2194){memo_close();return true;}
    if(memo_edit<0)return false;
    if(action==2192 && *memo_draft.text){
        if(memo_coords_changed) {
            int x,y;
            if(!memo_coordinate_position(&x,&y)) {memo_error=1;notebook_notes_log("coordinate_rejected",false);return true;}
            memo_draft.x=x;memo_draft.y=y;memo_draft.precise=true;
            memo_coordinate_value(memo_west,&memo_draft.west);memo_coordinate_value(memo_south,&memo_draft.south);
        }
        int previous_count=map_memo_count;MapMemo previous={0};
        if(memo_edit<map_memo_count){previous=map_memos[memo_edit];map_memos[memo_edit]=memo_draft;}
        else if(map_memo_count<64)map_memos[map_memo_count++]=memo_draft;
        if(!notebook_save()) {
            if(memo_edit<previous_count)map_memos[memo_edit]=previous;
            map_memo_count=previous_count;memo_error=2;return true;
        }
        memo_close();return true;
    }
    if(action==2193 && memo_edit<map_memo_count){map_memos[memo_edit]=map_memos[--map_memo_count];notebook_save();memo_close();return true;}
    return false;
}
static void draw_memo_editor(void)
{
    if(memo_edit<0)return;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,155});
    const char* help=memo_error==2?tr("Enregistrement impossible. Réessayez.","Could not save. Please try again."):
        memo_error?tr("Coordonnées invalides ou hors de la carte affichée.","Invalid coordinates or outside the displayed map."):
        tr("Coordonnées de cette carte. Tab passe au champ suivant.","Coordinates on this map. Tab moves to the next field.");
    if(game_papers_sheet){draw_memo_window(help);return;}
    float w=fminf(820,canvas_w-64),text_h=fmaxf(96,4*text_line_height()+12),h=text_h+310;
    float x=(canvas_w-w)/2,y=(canvas_h-h)/2,coord_y=y+text_h+122;
    frame((SDL_FRect){x,y,w,h});button_count=panel_region_count=0;
    button_overflow_hint[0]=0; /* Discard hover hints from behind the modal. */
    text_draw(2,tr("Note personnelle","Personal note"),x+25,y+18,GOLD);
    draw_memo_field((SDL_FRect){x+25,y+66,w-50,text_h},0,memo_draft.text,tr("Texte de la note...","Note text..."));
    float column=(w-70)/2;
    button_label(0,tr("Ouest (O)","West (W)"),(SDL_FRect){x+25,coord_y-38,column,34},false,MUTED);
    button_label(0,tr("Sud (S)","South (S)"),(SDL_FRect){x+45+column,coord_y-38,column,34},false,MUTED);
    draw_memo_field((SDL_FRect){x+25,coord_y,column,44},1,memo_west,"0");
    draw_memo_field((SDL_FRect){x+45+column,coord_y,column,44},2,memo_south,"0");
    button_label(0,help,(SDL_FRect){x+25,coord_y+54,w-50,60},false,memo_error?UI_RED:GOLD);
    float button_w=(w-70)/3;
    button((SDL_FRect){x+25,y+h-65,button_w,44},2192,menu_text(260),-1,false,*memo_draft.text!=0);
    button((SDL_FRect){x+35+button_w,y+h-65,button_w,44},2193,tr("Supprimer","Delete"),-1,false,memo_edit<map_memo_count);
    button((SDL_FRect){x+45+2*button_w,y+h-65,button_w,44},2194,menu_text(54),-1,false,true);
}
#include "modern_map_bitmap.inc"
/* Travel labels are UI text, not pixels in the zoomed terrain texture. */
static SDL_FRect map_label_rects[200];
static int map_label_count;
static ModernMapMarker map_markers[240];
static SDL_FRect map_marker_rects[240];
static int map_marker_count;
static void draw_travel_markers(const ModernMap* map,SDL_FRect dest,float scale)
{
    ModernMapMarker markers[240];
    int count=modern_map_travel_markers(markers,SDL_arraysize(markers));
    map_marker_count=0;
    for(int i=0;i<count;i++) {
        float x=dest.x+(markers[i].x-map->offset_x)*scale;
        float y=dest.y+(markers[i].y-map->offset_y)*scale;
        if(!inside(dest,x,y))continue;
        SDL_FRect rect={x-8,y-8,16,16};
        map_markers[map_marker_count]=markers[i];
        map_marker_rects[map_marker_count++]=rect;
        /* draw_local_markers shows the marks of a town; labels only avoid them. */
        if(!map_camera_local)draw_art_id(markers[i].art_id,rect,true);
    }
}
/* Town notes and crosses keep their native size at every zoom, like the
 * original 1:1 map, and are drawn for the whole camera view. */
static void draw_local_markers(const ModernMap* map,SDL_FRect dest,float scale)
{
    static ModernMapMarker markers[1024];
    int count=modern_map_local_markers(markers,SDL_arraysize(markers));
    for(int i=0;i<count;i++) {
        float x=dest.x+(markers[i].x-map->offset_x)*scale;
        float y=dest.y+(markers[i].y-map->offset_y)*scale;
        float w=markers[i].width>0?markers[i].width:16,h=markers[i].height>0?markers[i].height:16;
        SDL_FRect rect={x-w/2,y-h/2,w,h};
        if(rect.x+w<dest.x || rect.y+h<dest.y || rect.x>dest.x+dest.w || rect.y>dest.y+dest.h)continue;
        draw_art_id(markers[i].art_id,rect,false);
    }
}
static int map_label_x[200],map_label_y[200];
static bool map_label_shortened[200];
static int map_marker_near(float* reach)
{
    int nearest=-1;float distance=12*12;
    for(int i=0;i<map_marker_count;i++)if(map_markers[i].selectable) {
        SDL_FRect rect=map_marker_rects[i];
        float dx=mouse_x-(rect.x+rect.w/2),dy=mouse_y-(rect.y+rect.h/2);
        float d=dx*dx+dy*dy;
        if(d<=distance){distance=d;nearest=i;}
    }
    *reach=distance;
    return nearest;
}
/* A place's own position under the pointer, to show its full name. */
static bool map_place_hover(int* x,int* y)
{
    float distance;int nearest=map_marker_near(&distance);
    if(nearest>=0){*x=map_markers[nearest].x;*y=map_markers[nearest].y;return true;}
    for(int i=0;i<map_label_count;i++)if(map_label_shortened[i] && inside(map_label_rects[i],mouse_x,mouse_y)) {
        *x=map_label_x[i];*y=map_label_y[i];return true;
    }
    return false;
}
static void map_label_target(int* x,int* y)
{
    if(!map_camera_travel && !map_camera_local)return;
    float distance;int nearest=map_marker_near(&distance);
    /* World waypoints are markers. Local ones are read from the route. */
    if(map_camera_local) {
        int waypoint=-1,point_x,point_y;
        distance=fminf(distance,10*10);
        for(int i=1;modern_map_local_point(i,&point_x,&point_y);i++) {
            float dx=mouse_x-map_destination.x-(point_x-(int)map_camera.x)*map_camera.scale;
            float dy=mouse_y-map_destination.y-(point_y-(int)map_camera.y)*map_camera.scale;
            float d=dx*dx+dy*dy;
            if(d<=distance){distance=d;waypoint=i;}
        }
        if(waypoint>=0){modern_map_local_point(waypoint,x,y);return;}
    }
    if(nearest>=0){*x=map_markers[nearest].x;*y=map_markers[nearest].y;return;}
    for(int i=0;i<map_label_count;i++)if(inside(map_label_rects[i],mouse_x,mouse_y)) {
        *x=map_label_x[i];*y=map_label_y[i];return;
    }
}
/* Original label offsets at or past this place the name left of its marker. */
#define MAP_LABEL_LEFT_OFFSET -20
/* Label placement summary for world-map.log when it changes, at most once
 * per second: no names or positions. */
static void travel_labels_log(float scale,int visible,int moved,int flipped,int hidden)
{
    static int last[5]={-1,-1,-1,-1,-1};static Uint64 last_ms;
    int now[5]={(int)lroundf(scale*1000),visible,moved,flipped,hidden};
    if(!memcmp(now,last,sizeof(now)))return;
    Uint64 ms=SDL_GetTicks();
    if(last[0]>=0 && ms-last_ms<1000)return;
    memcpy(last,now,sizeof(now));last_ms=ms;
    char line[128];
    snprintf(line,sizeof(line),"event=labels scale_milli=%d visible=%d placed=%d moved=%d other_side=%d hidden=%d",
        now[0],visible,visible-hidden,moved,flipped,hidden);
    modern_world_map_log(line);
}
static void draw_travel_labels(const ModernMap* map,SDL_FRect dest,float scale)
{
    ModernMapLabel labels[200];
    int count=modern_map_travel_labels(labels,SDL_arraysize(labels));
    map_label_count=0;
    int visible=0,moved=0,flipped=0,hidden=0;
    float height=fonts[0].size+6;
    for(int i=0;i<count;i++) {
        ModernMapLabel* label=&labels[i];
        float px=dest.x+(label->x-map->offset_x)*scale;
        float py=dest.y+(label->y-map->offset_y)*scale;
        if(!inside(dest,px,py))continue;
        visible++;
        char readable[3*250];
        const char* name=game_text(label->typed
            ?modern_ui_player_text(label->text,PLAYER_NOTE_LIMIT,readable,sizeof(readable)):label->text);
        /* Town names stay beside their icon. The rest appear closer in, or under the pointer. */
        float full=text_measure(0,name)+10;
        float width=fminf(full,map_camera_local?440:dest.w-8);
        /* gamearea.mes offsets are label pixels at the original 1:1 map, not
         * map distance: scaling them with the map zoom tore labels away from
         * their markers. A clearly negative x offset means "left of the
         * marker", sized for the English name; right-align there instead. */
        float x=label->offset_x<=MAP_LABEL_LEFT_OFFSET?px-width-14:px+14;
        float y=py-height/2+label->offset_y;
        if(x+width>dest.x+dest.w-4)x=px-width-14;
        x=fmaxf(dest.x+4,fminf(x,dest.x+dest.w-width-4));
        /* Try the marker's other side at each height before moving a row
         * further away: zoomed out, crowded names otherwise drifted many rows
         * up or down on one side, far from their markers. */
        float other_x=x<px?px+14:px-width-14;
        other_x=fmaxf(dest.x+4,fminf(other_x,dest.x+dest.w-width-4));
        SDL_FRect rect={x,y,width,height};bool placed=false;
        for(int attempt=0;attempt<(map_camera_local?6:62) && !placed;attempt++) {
            int slot=attempt/2;
            int step=(slot+1)/2*(slot%2?1:-1);
            rect.x=attempt%2?other_x:x;
            if(map_camera_local) {
                rect.x=attempt%2?px-width-14:px+14;
                if(rect.x<dest.x+4 || rect.x+width>dest.x+dest.w-4)continue;
            }
            rect.y=fmaxf(dest.y+2,fminf(y+step*(height+2),dest.y+dest.h-height-2));
            placed=true;
            /* Keep names clear of fixed-size markers and their click targets. */
            for(int j=0;j<map_marker_count;j++) {
                SDL_FRect marker=map_marker_rects[j];
                float cx=marker.x+marker.w/2,cy=marker.y+marker.h/2;
                if(rect.x<cx+13 && rect.x+rect.w>cx-13
                    && rect.y<cy+13 && rect.y+rect.h>cy-13){placed=false;break;}
            }
            for(int j=0;j<map_label_count;j++) {
                SDL_FRect other=map_label_rects[j];
                if(rect.x<other.x+other.w+3 && rect.x+rect.w+3>other.x
                    && rect.y<other.y+other.h+2 && rect.y+rect.h+2>other.y){placed=false;break;}
            }
        }
        if(!placed){hidden++;continue;}
        if(fabsf(rect.y-y)>2)moved++;
        if(rect.x!=x)flipped++;
        map_label_shortened[map_label_count]=full>width;
        map_label_x[map_label_count]=label->x;map_label_y[map_label_count]=label->y;
        map_label_rects[map_label_count++]=rect;
        if(fabsf(rect.y-y)>2) {
            /* Dark on the pale world map, light on a town's streets and roofs. */
            if(map_camera_local) {
                SDL_SetRenderDrawColor(renderer,235,193,100,255);
                px+=rect.x>px?8:-8; /* from the icon's edge */
            } else SDL_SetRenderDrawColor(renderer,47,34,20,210);
            SDL_RenderLine(renderer,px,py,fmaxf(rect.x,fminf(px,rect.x+rect.w)),rect.y+height/2);
        }
        SDL_Color shadow={20,14,8,255},ink={255,244,214,255};
        for(int dy=-1;dy<=1;dy++)for(int dx=-1;dx<=1;dx++)
            if(dx||dy)text_compact(name,rect.x+dx,rect.y+dy,width,false,shadow);
        text_compact(name,rect.x,rect.y,width,false,ink);
    }
    if(!map_camera_local)travel_labels_log(scale,visible,moved,flipped,hidden);
}
static void draw_map(void)
{
    ModernMap map;if(!modern_map_state(&map))return;
    bool local=modern_map_local_state(&map_local);
    ModernTravelMap travel_state;
    bool travel=modern_map_travel_state(&travel_state);
    bool hd=map_cache_prepare(&map);
    modern_map_hd_enable(local);
    float w=fminf(1440,canvas_w-40),x=(canvas_w-w)/2,y=(canvas_h-820)/2;
    map_exits_prepare(&map,local);
    const bool painted=game_papers_sheet!=NULL;
    const MapPlaces places=map_places(map_exits!=NULL,local);
    SDL_FRect note_button=places.note;
    if(painted)draw_map_header(&places,&map,map_exits!=NULL);
    else {
        panel_backdrop();
        frame((SDL_FRect){x,y,w,820});
        centered(3,game_text(modern_map_text(map.mode==1?502:501)),canvas_w/2,y+22,GOLD);
        float control_w=(w-206-(map_exits?58:0))/4;
        menu_button((SDL_FRect){x+30,y+78,control_w,48},741,game_text(modern_map_text(501)),true);
        menu_button((SDL_FRect){x+40+control_w,y+78,control_w,48},742,game_text(modern_map_text(502)),true);
        note_button=(SDL_FRect){x+50+2*control_w,y+78,control_w,48};
        button(note_button,2199,tr("Note","Note"),-1,memo_menu_open || memo_placing,map_memo_count<64 && !map.moving);
        float arrow_x=note_button.x+note_button.w-19,arrow_y=note_button.y+22;
        for(int row=0;row<5;row++)fill((SDL_FRect){arrow_x+row,arrow_y+row,9-row*2,1},GOLD);
        button((SDL_FRect){x+60+3*control_w,y+78,control_w,48},2191,tr("Notes visibles","Show notes"),-1,memos_visible,true);
        if(map_exits) {
            SDL_FRect compass={x+w-194,y+78,48,48};
            button(compass,752,NULL,-1,map_exits_visible,true);
            map_compass(compass.x+24,compass.y+24,14,map_exits_visible);
        }
    }
    if(!travel && (SDL_GetTicks()-map_texture_time>50 || map_texture_mode!=map.mode || map_texture_hd!=local || !map_texture)) {
        float ww,hh;SDL_DestroyTexture(map_texture);
        if(map.mode==1) {
            int width,height;TigVideoBuffer* buffer=modern_map_continent_buffer(&width,&height);
            map_texture=buffer?texture_from_buffer(buffer,&map_continent_texture_width,&map_continent_texture_height):NULL;
            if(!map_texture) {
                map_texture=texture_from_buffer(map.buffer,&ww,&hh);
                map_continent_texture_width=map_continent_texture_height=0;
            }
        } else map_texture=local?map_overlay_texture(map.buffer):texture_from_buffer(map.buffer,&ww,&hh);
        map_texture_time=SDL_GetTicks();map_texture_mode=map.mode;
        map_texture_hd=local;
    }
    SDL_FRect available=painted?places.field:(SDL_FRect){x+30,y+150,w-60,520};
    float scale=fminf(available.w/map.width,available.h/map.height);
    ModernMap native=map;
    bool continent=map.mode==1;
    map_camera_active=local || continent || travel;
    map_camera_travel=travel;
    map_camera_local=local;
    map_viewport=available;
    if(map_camera_active) {
        int camera_id=local?map.townmap:travel?-3:-2;
        map_camera_width=local?map_local.width:travel?travel_state.width:map.width;
        map_camera_height=local?map_local.height:travel?travel_state.height:map.height;
        if(map_camera_id!=camera_id) {
            map_camera=(MapCamera){
                .x=continent?0:map.offset_x-map.origin_x+(map.width-fminf(map_camera_width,available.w/scale))/2,
                .y=continent?0:map.offset_y-map.origin_y+(map.height-fminf(map_camera_height,available.h/scale))/2,.scale=scale};
            map_camera_id=camera_id;
        }
        map_camera.min_scale=fminf(available.w/map_camera_width,available.h/map_camera_height);
        if(travel)map_camera.min_scale=fmaxf(map_camera.min_scale,fmaxf(
            map_camera_width>4096?available.w/4096:0,map_camera_height>4096?available.h/4096:0));
        map_camera.max_scale=continent?map_camera.min_scale*4:fmaxf(scale,hd && map_cache_info.scale>0?1/map_cache_info.scale:4);
        map_camera_zoom(&map_camera,1,0,0,available.w,available.h,map_camera_width,map_camera_height);
        if(travel && map.moving && !map_pressed) {
            map_camera.x=travel_state.x-map_camera.width/2;
            map_camera.y=travel_state.y-map_camera.height/2;
            map_camera_clamp(&map_camera,map_camera_width,map_camera_height);
        }
        scale=map_camera.scale;
        map.width=(int)ceilf(map_camera.width);map.height=(int)ceilf(map_camera.height);
        map.offset_x=(int)map_camera.x;map.offset_y=(int)map_camera.y;
        map.origin_x=map.origin_y=0;
    } else map_camera_id=-1;
    SDL_FRect dest={available.x+(available.w-map.width*scale)/2,available.y+(available.h-map.height*scale)/2,map.width*scale,map.height*scale};
    map_destination=dest;
    SDL_FRect src={native.x,native.y-41,native.width,native.height};
    if(continent) {
        if(map_continent_texture_width>0 && map_continent_texture_height>0) {
            float sx=map_continent_texture_width/native.width,sy=map_continent_texture_height/native.height;
            src=(SDL_FRect){map_camera.x*sx,map_camera.y*sy,map_camera.width*sx,map_camera.height*sy};
        } else src=(SDL_FRect){native.x+map_camera.x,native.y-41+map_camera.y,map_camera.width,map_camera.height};
    }
    if(travel) {
        TigRect view={map.offset_x,map.offset_y,map.width,map.height};
        if(SDL_GetTicks()-map_texture_time>50 || map_texture_mode!=map.mode || !map_texture
            || memcmp(&view,&map_travel_texture_rect,sizeof(view))) {
            TigVideoBuffer* buffer=modern_map_travel_buffer(view.x,view.y,view.width,view.height);
            float tw,th;SDL_Texture* texture=buffer?texture_from_buffer(buffer,&tw,&th):NULL;
            SDL_DestroyTexture(map_texture);map_texture=texture;
            map_texture_time=SDL_GetTicks();map_texture_mode=map.mode;map_texture_hd=false;
            map_travel_texture_rect=view;
        }
        src=(SDL_FRect){0,0,map.width,map.height};
    }
    /* Beside a small map lies the cloth of its tray. A large one is a little wider than its
     * frame, and the dark under it stays off the brass. */
    SDL_FRect under=available;
    if(painted) {
        under.w=fminf(dest.w-1,available.w);under.h=fminf(dest.h-1,available.h);
        under.x+=(available.w-under.w)/2;under.y+=(available.h-under.h)/2;
    }
    fill(under,(SDL_Color){12,10,8,255});
    SDL_Rect saved_clip;bool clipped=SDL_RenderClipEnabled(renderer);
    SDL_GetRenderClipRect(renderer,&saved_clip);
    SDL_Rect clip={(int)dest.x,(int)dest.y,(int)dest.w,(int)dest.h};
    if(painted) {
        /* Nor does the map itself reach onto the brass. */
        bool wide=dest.w>=available.w,high=dest.h>=available.h;
        clip.x=wide?(int)ceilf(available.x):(int)dest.x;clip.y=high?(int)ceilf(available.y):(int)dest.y;
        clip.w=(wide?(int)(available.x+available.w):(int)ceilf(dest.x+dest.w))-clip.x;
        clip.h=(high?(int)(available.y+available.h):(int)ceilf(dest.y+dest.h))-clip.y;
        SDL_SetRenderClipRect(renderer,&clip);
    }
    if(local && (!hd || !map_cache_draw(&map,dest,scale)))map_bitmap_draw(&map,dest,scale);
    SDL_SetRenderClipRect(renderer,&clip);
    if(map_exits && map_exits_visible) {
        if(!map_exit_layer)map_exit_layer=map_exit_texture(map_local.width,map_local.height);
        if(map_exit_layer) {
            SDL_FRect layer={dest.x-map.offset_x*scale,dest.y-map.offset_y*scale,
                map_local.width*scale,map_local.height*scale};
            SDL_RenderTexture(renderer,map_exit_layer,NULL,&layer);
            map_exit_borders(&map,dest,scale);
        }
    }
    SDL_FRect overlay=dest;
    if(local)overlay=(SDL_FRect){
        dest.x+(native.offset_x-native.origin_x-map.offset_x)*scale,
        dest.y+(native.offset_y-native.origin_y-map.offset_y)*scale,
        native.width*scale,native.height*scale};
    /* Places go under the native overlay, which keeps the party's crosses. */
    if(local)draw_travel_markers(&map,dest,scale);
    if(map_texture)SDL_RenderTexture(renderer,map_texture,&src,&overlay);
    if(local) {
        float origin_x=map_camera_active?0:map.origin_x,origin_y=map_camera_active?0:map.origin_y;
        float previous_x=0,previous_y=0;
        for(int i=0;i<=map_local.count;i++) {
            int point_x,point_y;
            if(!modern_map_local_point(i,&point_x,&point_y))break;
            float xx=dest.x+(point_x+origin_x-map.offset_x)*scale;
            float yy=dest.y+(point_y+origin_y-map.offset_y)*scale;
            if(i) {
                SDL_SetRenderDrawColor(renderer,235,193,100,255);
                SDL_RenderLine(renderer,previous_x,previous_y,xx,yy);
                SDL_RenderLine(renderer,previous_x,previous_y+1,xx,yy+1);
            }
            previous_x=xx;previous_y=yy;
            float radius=i==map_local.count && i?7:4;
            bool exit_point=i && i==map_local.count && modern_map_route_exits(map_exits);
            SDL_Color marker=exit_point?map_exit_blue:GOLD;
            fill((SDL_FRect){xx-radius,yy-radius,radius*2,radius*2},i?marker:(SDL_Color){240,240,230,255});
            outline((SDL_FRect){xx-radius-2,yy-radius-2,radius*2+4,radius*2+4},marker);
        }
    }
    if(local)draw_local_markers(&map,dest,scale);
    if(travel)draw_travel_markers(&map,dest,scale);
    if(travel || local)draw_travel_labels(&map,dest,scale);
    draw_map_memos(&map,dest,scale);
    SDL_SetRenderClipRect(renderer,clipped?&saved_clip:NULL);
    if(!painted || dest.w<available.w-1 || dest.h<available.h-1)outline(dest,GOLD);
    panel_region(dest,(local || travel)?map.offset_x:map.x+(continent?(int)map_camera.x:0),
        (local || travel)?map.offset_y:map.y+(continent?(int)map_camera.y:0),map.width,map.height,3);
    char position[128],hover[128];int west,south;
    if(modern_map_position_coords(&west,&south))snprintf(position,sizeof(position),tr("Position : %d O, %d S","Position: %d W, %d S"),west,south);
    else snprintf(position,sizeof(position),"%s",tr("Position : —","Position: —"));
    snprintf(hover,sizeof(hover),"%s",tr("Survol : —","Cursor: —"));
    if(memo_edit<0 && inside(dest,mouse_x,mouse_y)
        && modern_map_point_coords((int)floorf(map.offset_x+(mouse_x-dest.x)/scale),
            (int)floorf(map.offset_y+(mouse_y-dest.y)/scale),&west,&south))
        snprintf(hover,sizeof(hover),tr("Survol : %d O, %d S","Cursor: %d W, %d S"),west,south);
    const bool over_exit=map_exits && map_exits_visible && memo_edit<0 && !memo_menu_open && inside(dest,mouse_x,mouse_y)
        && modern_map_zone(map_exits,map.offset_x+(int)((mouse_x-dest.x)/scale),
            map.offset_y+(int)((mouse_y-dest.y)/scale))==MAP_EXIT;
    SDL_FRect navigation=places.follow;
    if(painted) {
        draw_map_footer(&places,&map,local,hd,position,hover,over_exit);
        /* The explanation of the route takes this place: meanwhile the signs hang over the window. */
        work_tips_place(memo_edit<0 && inside(navigation,mouse_x,mouse_y)?(SDL_FRect){0}:places.tips,false,places.box);
    }
    else {
        if(map_camera_active) {
            button((SDL_FRect){x+w-136,y+78,48,48},749,"-",-1,false,map_camera_active && map_camera.scale>map_camera.min_scale+0.001f);
            button((SDL_FRect){x+w-78,y+78,48,48},750,"+",-1,false,map_camera_active && map_camera.scale<map_camera.max_scale-0.001f);
        }
        float footer_scale=local?fminf(1,(w-105)/(230+280+220+320)):1;
        navigation=(SDL_FRect){x+w-30-320*footer_scale,y+741,320*footer_scale,50};
        menu_button((SDL_FRect){x+30,y+741,230*footer_scale,50},740,menu_text(4003),true);
        if(local) {
            if(map.townmap>0)menu_button((SDL_FRect){x+45+230*footer_scale,y+741,280*footer_scale,50},751,
                hd?tr("Carte HD prête","HD map ready"):tr("Convertir en HD","Convert to HD"),!hd && !map.moving);
            menu_button((SDL_FRect){navigation.x-15-220*footer_scale,y+741,220*footer_scale,50},748,menu_text(54),map_local.count>0);
        }
        text_in_button(navigation,743,tr(game_text(modern_map_text(512)),"Follow the plotted route"),false,map.mode!=1);
        if(memo_placing)button_label(0,tr("Cliquez sur la carte pour placer la note.","Click the map to place your note."),(SDL_FRect){x+35,y+673,w-70,30},false,GOLD);
        else if(*message_text && SDL_GetTicks()-message_time<12000)button_label(0,message_text,(SDL_FRect){x+35,y+673,w-70,30},false,GOLD);
        rule(x+30,y+704,w-60,(SDL_Color){121,86,44,180});
        button_label(0,position,(SDL_FRect){x+35,y+706,(w-80)/2,30},false,GOLD);
        button_label(0,hover,(SDL_FRect){x+45+(w-80)/2,y+706,(w-80)/2,30},false,GOLD);
        if(over_exit)map_compass(x+w/2-14,y+721,10,true);
    }
    if(memo_edit<0 && inside(navigation,mouse_x,mouse_y)) {
        char help[1024];
        if(map.mode==1)snprintf(help,sizeof(help),tr(
            "Passez en « %s » pour choisir votre destination et lancer le déplacement automatique.",
            "Switch to “%s” to choose your destination and start automatic travel."),game_text(modern_map_text(501)));
        else SDL_strlcpy(help,map.moving
            ?tr("Cliquez ici pour arrêter le déplacement automatique.","Click here to stop automatic travel.")
            :tr("Cliquez sur la carte pour choisir une destination. Vous pouvez ajouter plusieurs points au trajet. Cliquez ensuite ici pour démarrer le déplacement automatique.",
                "Click the map to choose a destination. You can add several waypoints to the route. Then click here to start automatic travel."),sizeof(help));
        const float above=painted?6:8; /* a thin slip, as all explanations */
        float width=fminf(560,w-60);
        SDL_FRect content={fmaxf(x+30,navigation.x+navigation.w-width)+14,0,width-28,0};
        int rows=menu_paragraph(help,content,0,GOLD);
        SDL_FRect tip={content.x-14,navigation.y-rows*text_line_height()-(painted?18:28),width,rows*text_line_height()+(painted?12:20)};
        if(painted)hud_slip(tip);else hud_panel(tip);
        content.y=tip.y+above;content.h=rows*text_line_height();
        menu_paragraph(help,content,0,painted?GAME_TEXT:GOLD);
    }
    /* Draw after restoring the map clip, so edge notes keep their full tooltip. */
    int place_x=-1,place_y=-1;
    if(local && memo_hover<0 && memo_edit<0 && !memo_menu_open && !memo_placing && !map_pressed && inside(dest,mouse_x,mouse_y))
        map_place_hover(&place_x,&place_y);
    const char* native_note=modern_map_local_note(place_x,place_y);
    if(native_note)draw_map_note_hint(game_text(native_note),(SDL_FRect){mouse_x,mouse_y,16,16});
    if(!memo_menu_open)draw_map_memo_hint();
    draw_memo_menu(note_button);
    draw_memo_editor();
}

static SDL_FRect dialogue_reply_view;
static int dialogue_reply_scroll,dialogue_reply_max;
static void dialogue_paragraph(const char* text,SDL_FRect rect,int offset,SDL_Color color)
{
    /* The shadow keeps glyph edges legible over the wood grain. */
    SDL_FRect shadow=rect;shadow.x+=1.3f;shadow.y+=1.3f;
    menu_paragraph(text,shadow,offset,(SDL_Color){0,0,0,240});
    menu_paragraph(text,rect,offset,color);
}
/* Free text needs more contrast on a moving, arbitrarily coloured world than
 * the ordinary wood-grain shadow. Keep line wrapping, offsets and hit boxes
 * identical in both modes; only draw a small black halo beneath the glyphs. */
static const SDL_FPoint dialogue_halo_offsets[] = {
    {-1.5f, 0}, {1.5f, 0}, {0, -1.5f}, {0, 1.5f},
};

static void dialogue_text(const char* text,SDL_FRect rect,int offset,SDL_Color color,bool transparent)
{
    if(!transparent) {
        dialogue_paragraph(text,rect,offset,color);
        return;
    }
    for(size_t i=0;i<SDL_arraysize(dialogue_halo_offsets);i++) {
        SDL_FRect halo=rect;
        halo.x+=dialogue_halo_offsets[i].x;halo.y+=dialogue_halo_offsets[i].y;
        menu_paragraph(text,halo,offset,(SDL_Color){0,0,0,255});
    }
    menu_paragraph(text,rect,offset,color);
}

static void dialogue_speaker(const char* text,SDL_FRect rect,bool transparent)
{
    if(transparent) {
        for(size_t i=0;i<SDL_arraysize(dialogue_halo_offsets);i++) {
            SDL_FRect halo=rect;
            halo.x+=dialogue_halo_offsets[i].x;halo.y+=dialogue_halo_offsets[i].y;
            button_label(0,text,halo,false,(SDL_Color){0,0,0,255});
        }
    }
    /* The head of the board has larger letters; a long name keeps those of the text. */
    bool large=talk_look() && text_measure(2,text)<=rect.w;
    button_label(large?2:0,text,rect,false,talk_look()?GAME_NAME:GOLD);
}

static void dialogue_scroll_button(SDL_FRect rect,int action,const char* label,bool active)
{
    if(talk_look()) {
        bool room=action<822?dialogue_view.h>=110:dialogue_reply_max>0;
        if(active || room)talk_arrow(rect,action,active);
        return;
    }
    if(!active)return;
    button(rect,action,label,-1,false,true);
}
static SDL_FRect world_hover_rect;
static void draw_world_hover(void)
{
    world_hover_rect=(SDL_FRect){0};
    if(journal || native_panel() || !visible())return;
    const ModernDetails* detail=modern_hover_details();if(!detail)return;
    float width=fminf(700,canvas_w-80),text_width=width-96;
    /* Pack the original fields into one wrapping row, preserving every value. */
    char description[40100]="";size_t used=0;
    for(int i=0;i<detail->count;i++) {
        if(!strcmp(detail->lines[i],detail->title))continue;
        bool gauge=false;
        for(int j=0;j<detail->bar_count;j++)if(detail->bar_lines[j]==i)gauge=true;
        if(gauge)continue;
        const char* separator=used?(detail->bar_count?"   |   ":"\n"):"";
        used+=(size_t)snprintf(description+used,sizeof(description)-used,"%s%s",separator,detail->lines[i]);
    }
    int title_rows=menu_paragraph(game_text(detail->title),(SDL_FRect){0,0,text_width,0},0,GOLD);
    int rows=*description?menu_paragraph(game_text(description),(SDL_FRect){0,0,text_width,0},0,GOLD):0;
    float height=20+(title_rows+rows)*text_line_height()+(detail->bar_count?26:0)+(detail->extra_count?28:0);
    if(height<86)height=86;
    float x=(canvas_w-width)/2,y=canvas_h-136-height;
    world_hover_rect=(SDL_FRect){x,y,width,height};
    hud_slip(world_hover_rect);
    if(detail->portrait>=0)draw_portrait(detail->portrait,(SDL_FRect){x+10,y+10,56,65});
    else if(detail->icon>=0)draw_art(detail->icon,(SDL_FRect){x+10,y+10,56,56},true);
    float tx=x+78,ty=y+10;
    menu_paragraph(game_text(detail->title),(SDL_FRect){tx,ty,text_width,title_rows*text_line_height()},0,GOLD);ty+=title_rows*text_line_height();
    if(rows) {
        draw_hover_text(detail,1,text_line_height(),game_text(description),(SDL_FRect){tx,ty,text_width,rows*text_line_height()},0,false);ty+=rows*text_line_height();
    }
    float column_width=(text_width-20*(detail->bar_count-1))/fmaxf(1,detail->bar_count);
    for(int j=0;j<detail->bar_count;j++) {
        int i=detail->bar_lines[j];if(i<0 || i>=detail->count)continue;
        int kind=detail->bar_kinds[j];SDL_Color c=kind==1?(SDL_Color){105,136,244,255}:kind==2?(SDL_Color){124,194,94,255}:(SDL_Color){216,65,53,255};
        const char* value=game_text(detail->lines[i]);float value_width=text_measure(1,value);
        float gx=tx+j*(column_width+20);
        SDL_FRect gauge={gx,ty+7,column_width-value_width-10,10};
        float fraction=fmaxf(0,fminf(1,detail->bar_values[j]/100.0f));
        fill(gauge,(SDL_Color){35,30,25,255});outline(gauge,MUTED);
        fill((SDL_FRect){gauge.x+2,gauge.y+2,(gauge.w-4)*fraction,gauge.h-4},c);
        text_draw(1,value,gx+column_width-value_width,ty,c);
    }
    if(detail->bar_count)ty+=26;
    for(int i=0;i<detail->extra_count;i++)draw_art(detail->extra_icons[i],(SDL_FRect){tx+i*28,ty,24,24},true);
}
static void draw_speech(const ModernBubble* bubbles,int count,const SDL_Color* colors);
static void draw_world_bubbles(void)
{
    if(journal || !visible())return;
    int panel=native_panel();if(panel && panel!=4 && panel!=8)return;
    ModernBubble bubbles[8];int count=modern_bubbles(bubbles,8);
    const SDL_Color colors[]={{235,229,207,255},{255,115,100,255},{136,229,138,255},{142,174,255,255}};
    if(world_sheet){draw_speech(bubbles,count,colors);return;}
    float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
    for(int i=0;i<count;i++) {
        ModernBubble* b=&bubbles[i];const char* text=game_text(b->text);
        float width=fminf(420,fmaxf(180,text_measure(1,text)+8));
        int rows=menu_paragraph(text,(SDL_FRect){0,0,width,0},0,GOLD);
        float height=rows*text_line_height();
        /* Let unusually long script lines use more width instead of clipping. */
        while(height>canvas_h-250 && width<canvas_w-80) {
            width=fminf(canvas_w-80,width+120);
            rows=menu_paragraph(text,(SDL_FRect){0,0,width,0},0,GOLD);height=rows*text_line_height();
        }
        float x=(b->x+b->width/2.0f)*sx-width/2,y=(b->y+b->height)*sy-height;
        x=fmaxf(20,fminf(canvas_w-width-20,x));
        y=fmaxf(90,fminf(canvas_h-150-height,y));
        SDL_FRect rect={x,y,width,height};
        fill((SDL_FRect){x-10,y-7,width+20,height+14},(SDL_Color){12,10,8,160});
        dialogue_paragraph(text,rect,0,colors[b->type>=0 && b->type<4?b->type:0]);
    }
}
/* A page is what the player sees: speaker, reply and options. A new page opens
 * at the top even when the reply repeats; redraws and returning from barter to
 * the same page keep the scroll. */
static const char* dialogue_visible_text(const DialogState* state, int field)
{
    const char* full = dialog_ui_full_text(state, field);
    if (full != NULL) return full;
    return game_text(field == 0 ? state->reply : state->options[field - 1]);
}

static bool dialogue_page_changed(const DialogState* state)
{
    static struct { int64_t npc; int count; char reply[DIALOG_MODERN_TEXT_CAPACITY]; char options[5][DIALOG_MODERN_TEXT_CAPACITY]; } page;
    int count=state->num_options<0?0:state->num_options>5?5:state->num_options;
    bool same=page.npc==state->npc_obj && page.count==count && !strcmp(page.reply,dialogue_visible_text(state,0));
    for(int i=0;same && i<count;i++)same=!strcmp(page.options[i],dialogue_visible_text(state,i+1));
    if(same)return false;
    page.npc=state->npc_obj;page.count=count;
    SDL_strlcpy(page.reply,dialogue_visible_text(state,0),sizeof(page.reply));
    for(int i=0;i<count;i++)SDL_strlcpy(page.options[i],dialogue_visible_text(state,i+1),sizeof(page.options[i]));
    return true;
}
static void draw_dialogue(void)
{
    const DialogState* state=modern_dialog_state();if(!state)return;
    bool transparent=modern_dialogue_transparent(),boards=talk_look();
    SDL_Color plain=boards?GAME_TEXT:(SDL_Color){245,237,216,255};
    bool new_page=dialogue_page_changed(state);
    if(new_page)dialogue_scroll=dialogue_reply_scroll=0;
    float width=fminf(1000,canvas_w-140),x=(canvas_w-width)/2;
    SDL_FRect choices[5];
    int count=state->num_options<5?state->num_options:5;
    float choices_height=0;
    for(int i=0;i<count;i++) {
        int lines=menu_paragraph(dialogue_visible_text(state,i+1),(SDL_FRect){0,0,width-48,0},0,GOLD);
        choices[i]=(SDL_FRect){x,choices_height,width,lines*text_line_height()+12};
        choices_height+=choices[i].h;
    }
    float view_height=fminf(195,choices_height);
    float footer_top=bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT).y;
    dialogue_view=(SDL_FRect){x,footer_top-view_height-32,width,view_height};
    dialogue_max=(int)(choices_height-view_height);
    if(dialogue_scroll>dialogue_max)dialogue_scroll=dialogue_max;
    /* Register visible answers before the scroll arrows so the first answer
     * receives focus even when the speaker's reply can scroll. */
    for(int i=0;i<count;i++) {
        choices[i].y+=dialogue_view.y-dialogue_scroll;
        SDL_FRect r=choices[i];
        float top=fmaxf(r.y,dialogue_view.y),bottom=fminf(r.y+r.h,dialogue_view.y+dialogue_view.h);
        if(bottom>top && button_count<MAX_BUTTONS)buttons[button_count++]=(Button){{r.x,top,r.w,bottom-top},800+i,true};
    }
    if(!transparent && choices_height>0) {
        SDL_FRect board={x-18,dialogue_view.y-16,width+76,dialogue_view.h+32};
        if(boards)talk_answers(board,dialogue_view);else hud_panel(board);
    }
    int ax=0,ay=0;modern_dialog_anchor(&ax,&ay);
    float rx=ax*canvas_w/hrp_iso_window_width_get()-190;
    float ry=ay*canvas_h/hrp_iso_window_height_get();
    const char* reply=dialogue_visible_text(state,0);
    int rows=menu_paragraph(reply,(SDL_FRect){0,0,380,0},0,GOLD);
    float reply_height=fminf(243,rows*text_line_height());
    rx=fmaxf(26,fminf(canvas_w-444,rx));ry=fmaxf(160,fminf(dialogue_view.y-reply_height-48,ry));
    dialogue_reply_view=(SDL_FRect){rx,ry,380,reply_height};
    dialogue_reply_max=rows-(int)(reply_height/text_line_height());if(dialogue_reply_max<0)dialogue_reply_max=0;
    if(dialogue_reply_scroll>dialogue_reply_max)dialogue_reply_scroll=dialogue_reply_max;
    SDL_FRect words={rx-16,ry-74,444,reply_height+94};
    if(boards)talk_words(words,dialogue_reply_view,portrait_get(state->npc_obj),dialogue_reply_max>0);
    else if(!transparent) {
        hud_panel(words);
        SDL_FRect portrait={rx,ry-60,40,48};
        fill(portrait,(SDL_Color){12,9,6,255});outline(portrait,MUTED);
        draw_portrait(portrait_get(state->npc_obj),(SDL_FRect){portrait.x+3,portrait.y+3,34,42});
    }
    char speaker[1024];object_examine(state->npc_obj,state->pc_obj,speaker);
    dialogue_speaker(game_text(speaker),transparent?(SDL_FRect){rx,ry-60,400,36}:(SDL_FRect){rx+54,ry-60,346,36},transparent);
    if(!transparent && !boards)rule(rx+54,ry-20,346,MUTED);
    SDL_FRect lines=dialogue_reply_view;if(boards)lines.x+=dialogue_reply_max?1:6; /* as wide as ever, 6 units or more from each edge of the glass */
    dialogue_text(reply,lines,dialogue_reply_scroll,plain,transparent);
    dialogue_scroll_button((SDL_FRect){rx+389,ry,30,30},822,"^",dialogue_reply_scroll>0);
    dialogue_scroll_button((SDL_FRect){rx+389,ry+reply_height-30,30,30},823,"v",dialogue_reply_scroll<dialogue_reply_max);
    dialogue_scroll_button((SDL_FRect){x+width+16,dialogue_view.y,32,32},820,"^",dialogue_scroll>0);
    dialogue_scroll_button((SDL_FRect){x+width+16,dialogue_view.y+dialogue_view.h-32,32,32},821,"v",dialogue_scroll<dialogue_max);
    int focus=pad_dialogue_focus(new_page);
    SDL_Rect clip={(int)dialogue_view.x,(int)dialogue_view.y,(int)dialogue_view.w,(int)dialogue_view.h};SDL_SetRenderClipRect(renderer,&clip);
    for(int i=0;i<count;i++) {
        const char* option=dialogue_visible_text(state,i+1);
        SDL_FRect r=choices[i];
        bool selected=focus>=0?focus==800+i:inside(r,mouse_x,mouse_y) && inside(dialogue_view,mouse_x,mouse_y);
        SDL_Color color=!selected?plain:boards?GAME_CHOSEN:UI_RED,figure=boards && !selected?GAME_GOLD:color;
        float inset=boards?2:0; /* the light reaches the edge of the glass, the letters stay clear of it */
        if (selected && boards) game_row_light(r);
        else if (selected && !transparent) fill(r, UI_RED_WASH);
        char number[8];snprintf(number,sizeof(number),"%d",i+1);
        dialogue_text(number,(SDL_FRect){x+5*inset,r.y+4,28-4*inset,text_line_height()},0,figure,transparent);
        dialogue_text(option,(SDL_FRect){x+40+inset,r.y+4,width-48,r.h-8},0,color,transparent);
    }
    SDL_SetRenderClipRect(renderer,NULL);
}

static void draw_selector(void)
{
    if(selector==1){draw_tactical_spells();return;}
    if(game_fittings_sheet){draw_skill_window();return;}
    float w=fminf(1080,canvas_w-60),x=(canvas_w-w)/2,y=(canvas_h-700)/2;
    frame((SDL_FRect){x,y,w,700});
    binding_dock=(SDL_FRect){x+30,y+625,w-330,48};
    centered(3,character_text(selector==1?134:132),canvas_w/2,y+25,GOLD);
    int64_t pc=combat_input_actor();
    if(selector==1) {
        for(int i=0;i<16;i++)text_in_button((SDL_FRect){x+25+(i%4)*(w-50)/4,y+85+(i/4)*50,(w-50)/4-6,44},850+i,game_text(spell_college_name(i)),selector_college==i,true);
        for(int i=0;i<5;i++) {
            int id=selector_college*5+i;float yy=y+303+i*59;
            button((SDL_FRect){x+25,yy,w-50,53},870+i,"",spell_icon(id),false,spell_is_known(pc,id));
            text_draw(1,game_text(spell_name(id)),x+87,yy+13,
                menu_control_color((SDL_FRect){x+25,yy,w-50,53},false,spell_is_known(pc,id)));
        }
    } else {
        for(int i=0;i<4;i++) {
            SDL_FRect r={x+30,y+95+i*110,w-60,90};
            button(r,880+i,"",sub_579F50(i),false,sub_579F50(i)!=-1);
            text_draw(2,game_text(sub_57A700(i)),r.x+95,r.y+28,menu_control_color(r,false,sub_579F50(i)!=-1));
        }
    }
    menu_button((SDL_FRect){x+w-260,y+625,230,50},840,menu_text(54),true);
}

static void draw_sleep(void)
{
    if(game_fittings_sheet){draw_sleep_window();return;}
    float x=canvas_w/2-380,y=(canvas_h-700)/2;
    frame((SDL_FRect){x,y,760,700});
    for(int i=0;i<modern_sleep_count();i++)
        text_in_button((SDL_FRect){x+30,y+30+i*66,700,58},900+i,game_text(modern_sleep_text(i)),false,true);
    menu_button((SDL_FRect){x+480,y+625,250,48},908,menu_text(54),true);
}
static void draw_schematic(void)
{
    ModernSchematic scheme;if(!modern_schematic_state(&scheme))return;
    if(game_fittings_sheet){draw_schematic_window(&scheme);return;}
    panel_backdrop();float w=fminf(1360,canvas_w-40),x=(canvas_w-w)/2,y=(canvas_h-800)/2;
    frame((SDL_FRect){x,y,w,800});
    centered(3,character_text(133),canvas_w/2,y+24,GOLD);
    for(int i=0;i<8;i++)text_in_button((SDL_FRect){x+25+(i%4)*(w-50)/4,y+82+i/4*56,(w-50)/4-7,48},930+i,game_text(tech_discipline_name_get(i)),scheme.tech==i,true);
    for(int i=0;i<2;i++) {
        SDL_FRect r={x+25+i*(w-50)/2,y+198,(w-70)/2,132};
        button(r,923+i,"",-1,scheme.view==i,true);
        const char* help=game_text(modern_schematic_text(4+i));
        SDL_FRect body={r.x+16,r.y+6,r.w-32,r.h-12};
        float step=fminf(text_line_height(),body.h/4);
        int lines=text_paragraph(1,step,help,body,0,menu_control_color(r,scheme.view==i,true),false);
        if(lines>(int)(body.h/step) && inside(r,mouse_x,mouse_y))
            SDL_strlcpy(button_overflow_hint,help,sizeof(button_overflow_hint));
    }
    char page[32];snprintf(page,sizeof(page),"%d / %d",scheme.count?scheme.page+1:0,scheme.count);
    centered(0,page,x+105,y+695,MUTED);
    if(scheme.id>=0) {
        button_label(2,game_text(scheme.name),(SDL_FRect){x+35,y+332,w-70,51},false,GOLD);
        draw_art(scheme.art,(SDL_FRect){x+35,y+389,340,200},true);
        char description[8192];
        if (*scheme.firearms) {
            from_game(scheme.firearms,description,sizeof(description));
            SDL_strlcat(description,"\n",sizeof(description));
            SDL_strlcat(description,game_text(scheme.description),sizeof(description));
        }
        description_panel(*scheme.firearms?description:game_text(scheme.description),(SDL_FRect){x+405,y+389,w-440,200});
        draw_requirements(&scheme.requirements,(SDL_FRect){x+35,y+601,340,36});
        int64_t components[]={scheme.component1,scheme.component2};
        for(int i=0;i<2;i++)if(components[i]) {
            draw_art_id(obj_field_int32_get(components[i],OBJ_F_ITEM_INV_AID),(SDL_FRect){x+405+i*340,y+605,64,64},true);
            button_label(0,actor_name(components[i]),(SDL_FRect){x+480+i*340,y+601,250,72},false,GOLD);
        }
    }
    menu_button((SDL_FRect){x+25,y+727,70,48},920,"<",scheme.page>0);
    menu_button((SDL_FRect){x+110,y+727,70,48},921,">",scheme.page+1<scheme.count);
    SDL_FRect combine={x+210,y+717,75,65};
    button(combine,922,"",357,false,scheme.id>=0);
    if(scheme.id>=0 && scheme.readiness>=0 && scheme.readiness<3)draw_art(360-scheme.readiness,(SDL_FRect){combine.x+12,combine.y+8,51,49},true);
    if(inside(combine,mouse_x,mouse_y))menu_paragraph(game_text(modern_schematic_text(3)),(SDL_FRect){x+305,y+708,w-600,81},0,GOLD);
    menu_button((SDL_FRect){x+w-250,y+727,225,48},929,menu_text(260),true);
    if(*message_text)menu_paragraph(message_text,(SDL_FRect){x+35,y+680,w-70,40},0,GOLD);
}
static void draw_fate(void)
{
    if(game_fittings_sheet){draw_fate_window();return;}
    int count=modern_fate_count();float w=fminf(810,canvas_w-60),x=(canvas_w-w)/2,y=88;
    frame((SDL_FRect){x,y,w,646});
    char title[256];snprintf(title,sizeof(title),"%s : %d",game_text(stat_name(STAT_FATE_POINTS)),stat_level_get(player_get_local_pc_obj(),STAT_FATE_POINTS));
    centered(2,title,canvas_w/2,y+20,GOLD);
    for(int i=0;i<count;i++) {
        SDL_FRect r={x+24,y+68+i*40,w-48,36};
        button(r,970+i,"",-1,modern_fate_active(i),true);
        text_draw(1,game_text(modern_fate_text(i)),r.x+18,r.y+5,menu_control_color(r,modern_fate_active(i),true));
        if(modern_fate_active(i) && !control_symbol((SDL_FRect){r.x+r.w-30,r.y+4,24,24},"+",true,true))
            text_draw(1,"+",r.x+r.w-25,r.y+5,UI_RED);
    }
    menu_button((SDL_FRect){x+w-250,y+578,225,46},969,menu_text(260),true);
}
static void draw_play_panels(void)
{
    panel_lens=(SDL_FRect){0};
    panel_region_count=0;binding_dock=(SDL_FRect){0};
    int panel=native_panel();
    if(panel || !journal)drawing_game_window=false;
    switch(panel) {
    case 1:if(!game_hero_sheet || portrait_editor.active)panel_backdrop();draw_character_sheet();break;
    case 2:draw_inventory();break;
    case 9:draw_written();break;
    case 3:draw_map();break;
    case 4:draw_dialogue();break;
    case 5:draw_selector();break;
    case 6:draw_sleep();break;
    case 7:draw_schematic();break;
    case 8:draw_fate();break;
    }
}
static bool panels_action(int action)
{
    int p=native_panel();
    if(portrait_editor.active || action==3000)return portrait_editor_action(action);
    if(p==9 && action>=990 && action<=992) {
        if(action==990)written_ui_close();
        else {written_scroll+=action==991?-written_step:written_step;if(written_scroll<0)written_scroll=0;if(written_scroll>written_max)written_scroll=written_max;}
        return true;
    }
    if(action==950 || action==951) {
        if(!p && (intgame_mode_get()==INTGAME_MODE_MAIN || intgame_mode_get()==INTGAME_MODE_SKILL)) {
            if(action==950 && intgame_mode_get()==INTGAME_MODE_SKILL && sub_579F90()==1)skill_ui_cancel();
            else sub_579FA0(combat_input_actor(),action==950?1:0);
        }
        return true;
    }
    if(p==8 && action>=969 && action<982){modern_fate_choose(action-970);return true;}
    if(p==3 && (memo_coordinate_action(action) || memo_action(action)))return true;
    if(p==2 && (action==2407 || action==2408)) {
        inventory_search_focus(false);
        modern_inventory_action(action==2407?7:8);
        inventory_detail_object=0;memset(&inventory_details,0,sizeof(inventory_details));
        return true;
    }
    if(p==2 && (action==2420 || action==2421)){
        inventory_switch_member(action==2420,true);
        return true;
    }
    if(p==1 && (action==2420 || action==2421)){
        sheet_switch_member(action==2420);
        return true;
    }
    if(p==2 && action==2409){
        inventory_search_focus(false);
        modern_inventory_toggle_sales();
        inventory_detail_object=0;inventory_detail_scroll=0;inventory_compare_scroll=0;
        memset(&inventory_details,0,sizeof(inventory_details));
        return true;
    }
    if(p==2 && action>=2400 && action<=2406){
        if(action!=2406)stock_first=0;
        if(action==2400)inventory_search_focus(!inventory_searching);
        else if(action==2406){
            inventory_compare=!inventory_compare;
            inventory_compare_scroll=0;
            save_settings();
        }
        else inventory_filter=action-2401;
        return true;
    }
    if(p==2 && (action==776 || action==777)){
        inventory_compare_scroll+=action==776?-3:3;
        if(inventory_compare_scroll<0)inventory_compare_scroll=0;
        if(inventory_compare_scroll>inventory_compare_max)inventory_compare_scroll=inventory_compare_max;
        return true;
    }
    if(p==2 && (action==INVENTORY_PC_ATTACK || action==INVENTORY_PC_ATTACK+1
        || action==INVENTORY_TARGET_ATTACK || action==INVENTORY_TARGET_ATTACK+1)) {
        ModernInventory inv;
        if(modern_inventory_state(&inv)) {
            bool target=action>=INVENTORY_TARGET_ATTACK;
            int64_t actor=target?inv.target:inv.pc;
            int kind=1+action-(target?INVENTORY_TARGET_ATTACK:INVENTORY_PC_ATTACK);
            if(actor && (!target || (!inv.merchant && inv.target_paperdoll))
                && obj_type_is_critter(obj_field_int32_get(actor,OBJ_F_TYPE)))
                inventory_detail_update(actor,actor,kind);
        }
        return true;
    }
    if(p==2 && (action==770 || action==771)) {
        inventory_detail_scroll+=action==770?-3:3;
        if(inventory_detail_scroll<0)inventory_detail_scroll=0;
        if(inventory_detail_scroll>inventory_detail_max)inventory_detail_scroll=inventory_detail_max;return true;
    }
    if(action>=900 && action<=908 && p==6){modern_sleep_choose(action==908?-1:action-900);return true;}
    if(action>=920 && action<=937 && p==7){modern_schematic_action(action==929?-1:action-920);description_scroll=0;return true;}
    if(action==5 || action==6) {
        if(modern_ui_open_selector(action==6))return true;
    }
    if(p==1 && ((action>=600 && action<700) || action==540 || action==541))return creation_menu_action(action);
    if(action==720 && p==1){charedit_close();return true;}
    if(action==737 && p==2 && mainmenu_ui_is_active()){modern_mainmenu_activate(1);return true;}
    if(action==730 && p==2 && mainmenu_ui_is_active()){modern_mainmenu_activate(0);return true;}
    if(action>=730 && action<=736 && p==2) {
        if(action>=735)inventory_scroll(action==735?-1:1);
        else modern_inventory_action(action-730);
        return true;
    }
    if(p==3 && action==751) {
        ModernMap map;
        if(memo_edit<0 && modern_map_state(&map) && map.townmap>0 && !map.moving
            && modern_map_local_state(&map_local) && !map_cache_prepare(&map))prepare_maps_manual(&map);
        return true;
    }
    if(p==3 && action==748){modern_map_route_clear();map_texture_time=0;return true;}
    if(p==3 && (action==749 || action==750)){map_zoom(action==749?0.8f:1.25f,map_destination.x+map_destination.w/2,map_destination.y+map_destination.h/2);return true;}
    if(action>=740 && action<=747 && p==3){
        if(action==743 && tutorial_available && tutorial_step==TUTORIAL_ROUTE && map_camera_local && map_local.count>0)tutorial_route_started=true;
        modern_map_action(action-740);return true;
    }
    if(action>=760 && action<=764 && p==2) {
        int amount,max;modern_quantity_state(&amount,&max);
        modern_quantity_action(action==764?-1:action==762?max:amount+(action==760?-1:action==761?1:0),action==763);return true;
    }
    if(action>=800 && action<805 && p==4){modern_dialog_choose(action-800);return true;}
    if(action==820 || action==821){dialogue_scroll+=action==820?-81:81;if(dialogue_scroll<0)dialogue_scroll=0;if(dialogue_scroll>dialogue_max)dialogue_scroll=dialogue_max;return true;}
    if(action==822 || action==823){dialogue_reply_scroll+=action==822?-3:3;if(dialogue_reply_scroll<0)dialogue_reply_scroll=0;if(dialogue_reply_scroll>dialogue_reply_max)dialogue_reply_scroll=dialogue_reply_max;return true;}
    if(action==840){selector=0;return true;}
    if(action>=850 && action<866){selector_college=action-850;return true;}
    if(action>=870 && action<875 && p==5) {
        int spl=selector_college*5+action-870;
        if(spell_is_known(combat_input_actor(),spl)){selector=0;spell_ui_activate(combat_input_actor(),spl);}return true;
    }
    if(action>=880 && action<884 && p==5){selector=0;sub_579FA0(combat_input_actor(),action-880);return true;}
    return false;
}
static void panels_tick(void)
{
    int p=native_panel();
    inventory_member_tick(p);
    sheet_member_tick(p);
    if(portrait_editor.active && portrait_editor.in_game && !portrait_editor_target_valid())portrait_editor_close();
    if(p!=panel_previous) {
        panel_lens=(SDL_FRect){0};panel_lens_pressed=false;
        button_count=0;panel_region_count=0;pressed_action=-1;click_captured=false;
        if(memo_edit>=0)memo_close();memo_placing=false;memo_menu_open=false;
        if(inventory_searching)inventory_search_focus(false);
        inventory_quick_release=false;inventory_sort_pressed=false;
        if(p==9)written_scroll=0;
        if(p==1){sheet_category=1;sheet_page=sheet_selected=0;sheet_select_detail(1,0);}
        if(p!=5)selector=0;
        binding_cancel=binding_pressed;binding_pressed=binding_moved=false;binding_bar_visible=false;
        map_pressed=map_dragged=false;map_pan_x=map_pan_y=0;map_camera_id=-1;map_camera_active=map_camera_local=map_camera_travel=false;map_bitmap_clear();map_exits_clear();SDL_CaptureMouse(false);
        if(p==2){stock_first=0;inventory_query[0]=0;inventory_filter=0;inventory_compare_scroll=0;memset(&inventory_details,0,sizeof(inventory_details));inventory_detail_object=0;inventory_detail_scroll=0;}
        panel_previous=p;
    }
    if(p==3 && ((int)map_pan_x || (int)map_pan_y)) {
        int dx=(int)map_pan_x,dy=(int)map_pan_y;
        if(map_camera_active){map_camera.x+=dx;map_camera.y+=dy;map_camera_clamp(&map_camera,map_camera_width,map_camera_height);}
        else modern_map_pan(dx,dy);
        map_pan_x-=dx;map_pan_y-=dy;map_texture_time=0;
    }
    for(int i=0;i<panel_event_count;i++) {
        if(p==2 && panel_events[i].kind==4){
            modern_inventory_mouse(panel_events[i].x,panel_events[i].y,TIG_MESSAGE_MOUSE_RIGHT_BUTTON_UP);
            if(intgame_mode_get()==INTGAME_MODE_QUANTITY){int value,maximum;modern_quantity_state(&value,&maximum);modern_quantity_action(maximum,true);}
        }
        if(panel_events[i].kind==p) {
            if(p==2)modern_inventory_mouse(panel_events[i].x,panel_events[i].y,panel_events[i].event);
            if(p==3){
                if(map_camera_local)modern_map_local_mouse(panel_events[i].x,panel_events[i].y,panel_events[i].event,(int)ceilf(10/map_camera.scale));
                else if(map_camera_travel)modern_map_travel_mouse(panel_events[i].x,panel_events[i].y,panel_events[i].event);
                else modern_map_mouse(panel_events[i].x,panel_events[i].y,panel_events[i].event);
            }
        }
    }
    panel_event_count=0;
    inventory_party_tick();
    binding_tick();
}
/* The answer chosen by a number key, or -1. The number pad counts while Num Lock
 * is on; otherwise its keys are arrows and page keys. */
static int dialogue_answer_key(int key,int mods)
{
    if(key>=SDL_SCANCODE_1 && key<=SDL_SCANCODE_5)return key-SDL_SCANCODE_1;
    if((mods&SDL_KMOD_NUM) && key>=SDL_SCANCODE_KP_1 && key<=SDL_SCANCODE_KP_5)return key-SDL_SCANCODE_KP_1;
    return -1;
}

/* Delay route placement until release; crossing six logical pixels starts a pan.
 * The middle button pans without ever placing a route point. */
static bool map_drag_event(int type,int button,PanelRegion* region)
{
    bool motion=type==SDL_EVENT_MOUSE_MOTION;
    if(map_pressed) {
        if(motion) {
            float dx=mouse_x-map_start_x,dy=mouse_y-map_start_y;
            if(!map_dragged && dx*dx+dy*dy>=36)map_dragged=true;
            if(map_dragged) {
                map_pan_x+=(map_last_x-mouse_x)*map_drag_region.w/map_drag_region.rect.w;
                map_pan_y+=(map_last_y-mouse_y)*map_drag_region.h/map_drag_region.rect.h;
                map_last_x=mouse_x;map_last_y=mouse_y;
            }
        } else if(type==SDL_EVENT_MOUSE_BUTTON_UP && button==map_button) {
            if(button==SDL_BUTTON_LEFT && !map_dragged && inside(map_drag_region.rect,mouse_x,mouse_y)) {
                panel_mouse_queue(3,map_press_x,map_press_y,TIG_MESSAGE_MOUSE_MOVE);
                panel_mouse_queue(3,map_press_x,map_press_y,TIG_MESSAGE_MOUSE_LEFT_BUTTON_DOWN);
                panel_mouse_queue(3,map_press_x,map_press_y,TIG_MESSAGE_MOUSE_LEFT_BUTTON_UP);
            }
            map_pressed=false;SDL_CaptureMouse(false);
        }
        return true;
    }
    if(region && type==SDL_EVENT_MOUSE_BUTTON_DOWN && (button==SDL_BUTTON_LEFT || button==SDL_BUTTON_MIDDLE)) {
        map_button=button;map_pressed=true;map_dragged=false;map_drag_region=*region;
        map_start_x=map_last_x=mouse_x;map_start_y=map_last_y=mouse_y;
        map_press_x=region->x+(mouse_x-region->rect.x)*region->w/region->rect.w;
        map_press_y=region->y+(mouse_y-region->rect.y)*region->h/region->rect.h;
        map_label_target(&map_press_x,&map_press_y);
        SDL_CaptureMouse(true);return true;
    }
    return false;
}
/* Mouse bindings retain their release; keyboard bindings fire once on press. */
static bool inventory_sort_event(SDL_Event* event)
{
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST)inventory_sort_pressed=false;
    if((event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP)
        && native_panel()==2 && !native_menu() && !slide_ui_is_active()
        && !SDL_TextInputActive(window) && !(event->key.mod&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI))
        && key_is(KB_SORT,event->key.scancode,event->key.mod)) {
        ModernInventory inv;
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat
            && intgame_mode_get()!=INTGAME_MODE_QUANTITY && !inven_ui_drag_item_obj_get()
            && !binding_pressed && !inventory_quick_release && modern_inventory_state(&inv))pending_action=731;
        return true;
    }
    if((event->type!=SDL_EVENT_MOUSE_BUTTON_DOWN && event->type!=SDL_EVENT_MOUSE_BUTTON_UP)
        || (event->button.button!=SDL_BUTTON_MIDDLE && event->button.button!=SDL_BUTTON_X1 && event->button.button!=SDL_BUTTON_X2))return false;
    bool pressed=inventory_sort_pressed && inventory_sort_button==event->button.button;
    inventory_sort_pressed=false;
    if(native_panel()!=2 || native_menu() || slide_ui_is_active())return pressed;
    ModernInventory inv;
    int ww,wh;SDL_GetWindowSize(window,&ww,&wh);
    bool ready=key_is(KB_SORT,KEY_MOUSE|event->button.button,SDL_GetModState())
        && !(SDL_GetModState()&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)) && ww>0 && wh>0
        && inside(inventory_rect,event->button.x*canvas_w/ww,event->button.y*canvas_h/wh)
        && intgame_mode_get()!=INTGAME_MODE_QUANTITY && !inven_ui_drag_item_obj_get()
        && !binding_pressed && !inventory_quick_release && modern_inventory_state(&inv);
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        if(ready) {
            inventory_sort_pressed=true;inventory_sort_button=event->button.button;inventory_sort_pc=inv.pc;
            inventory_sort_target=inv.target;inventory_sort_mode=inv.mode;
        }
    } else if(pressed && ready && inv.pc==inventory_sort_pc
        && inv.target==inventory_sort_target && inv.mode==inventory_sort_mode) {
        pending_action=731; /* Same dispatch as the visible arrange button. */
    }
    return true;
}

static bool panels_event(SDL_Event* event)
{
    int p=native_panel();if(!p)return false;
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST) {
        panel_lens_pressed=false;
        binding_event(event);inventory_quick_release=false;memo_menu_open=false;
        map_pressed=map_dragged=false;map_pan_x=map_pan_y=0;SDL_CaptureMouse(false);return false;
    }
    int ww,wh;SDL_GetWindowSize(window,&ww,&wh);if(ww<=0 || wh<=0)return false;
    if(event->type==SDL_EVENT_MOUSE_MOTION){mouse_x=event->motion.x*canvas_w/ww;mouse_y=event->motion.y*canvas_h/wh;}
    if(event->type==SDL_EVENT_MOUSE_WHEEL){mouse_x=event->wheel.mouse_x*canvas_w/ww;mouse_y=event->wheel.mouse_y*canvas_h/wh;}
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP){mouse_x=event->button.x*canvas_w/ww;mouse_y=event->button.y*canvas_h/wh;}
    if(p==3 && memo_menu_event(event))return true;
    if(p==3 && memo_event(event))return true;
    if(p==3 && memo_edit<0 && (event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP)) {
        int action=hit(mouse_x,mouse_y);
        if(action>=2200 && action<2264 && event->button.button==SDL_BUTTON_LEFT){
            if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN)pressed_action=action;
            else if(pressed_action==action){pending_action=action;pressed_action=-1;}
            return true;
        }
        if(memo_placing && inside(memo_map_rect,mouse_x,mouse_y)){
            if(event->type==SDL_EVENT_MOUSE_BUTTON_UP && event->button.button==SDL_BUTTON_LEFT){
                memo_draft=(MapMemo){.mode=memo_map_state.mode,.map=memo_map_state.map,.townmap=memo_map_state.townmap,
                    .x=memo_map_state.offset_x+(mouse_x-memo_map_rect.x)*memo_map_state.width/memo_map_rect.w,
                    .y=memo_map_state.offset_y+(mouse_y-memo_map_rect.y)*memo_map_state.height/memo_map_rect.h};
                memo_placing=false;memo_focus(64);
            }return true;
        }
    }
    if(p==2 && inventory_search_event(event))return true;
    if(p==2 && inventory_party_event(event))return true;
    /* Keep this mouse shortcut out of the controller's focus order. Capture
     * the release even if the pointer has moved onto an inventory item. */
    if((p==1 || p==2) && (event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP)
        && event->button.button==SDL_BUTTON_LEFT){
        float radius=panel_lens.w/2;
        float dx=mouse_x-panel_lens.x-radius,dy=mouse_y-panel_lens.y-radius;
        bool over=dx*dx+dy*dy<radius*radius && !portrait_editor.active
            && intgame_mode_get()!=INTGAME_MODE_QUANTITY;
        if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN){
            panel_lens_pressed=over;
            if(over)return true;
        }else if(panel_lens_pressed){
            panel_lens_pressed=false;
            if(over)pending_action=p==1?720:730;
            return true;
        }
    }
    if(p==2 && inventory_quick_release && event->type==SDL_EVENT_MOUSE_BUTTON_UP && event->button.button==SDL_BUTTON_LEFT){
        inventory_quick_release=false;
        if(inside(inventory_quick_region,mouse_x,mouse_y) && modern_inventory_at(inventory_quick_x,inventory_quick_y)==inventory_quick_item)
            panel_mouse_queue(4,inventory_quick_x,inventory_quick_y,0);
        return true;
    }
    if(p==2 && event->type==SDL_EVENT_MOUSE_BUTTON_DOWN && event->button.button==SDL_BUTTON_LEFT && (SDL_GetModState()&SDL_KMOD_SHIFT)){
        ModernInventory inv;
        if(modern_inventory_state(&inv) && (inv.mode==INVEN_UI_MODE_BARTER || inv.mode==INVEN_UI_MODE_LOOT))
        for(int i=0;i<panel_region_count;i++){
            PanelRegion* r=&panel_regions[i];if(r->kind!=2 || !inside(r->rect,mouse_x,mouse_y))continue;
            int xx=r->x+(mouse_x-r->rect.x)*r->w/r->rect.w,yy=r->y+(mouse_y-r->rect.y)*r->h/r->rect.h;
            if(inventory_match(modern_inventory_at(xx,yy))){
                inventory_quick_release=true;inventory_quick_x=xx;inventory_quick_y=yy;
                inventory_quick_item=modern_inventory_at(xx,yy);
                inventory_quick_region=(SDL_FRect){mouse_x-5,mouse_y-5,10,10};return true;
            }
        }
    }
    if((p==2 || p==5) && binding_event(event))return true;
    if(event->type==SDL_EVENT_MOUSE_WHEEL) {
        if(p==3 && inside(map_destination,mouse_x,mouse_y)){
            float amount=event->wheel.direction==SDL_MOUSEWHEEL_FLIPPED?-event->wheel.y:event->wheel.y;
            if(amount)map_zoom(powf(1.25f,amount),mouse_x,mouse_y);
        }
        else if(p==9)pending_action=event->wheel.y>0?991:992;
        else if(p==4)pending_action=inside(dialogue_reply_view,mouse_x,mouse_y)?(event->wheel.y>0?822:823):(event->wheel.y>0?820:821);
        else if(p==2)pending_action=inside(inventory_compare_rect,mouse_x,mouse_y)?(event->wheel.y>0?776:777):inside(inventory_detail_rect,mouse_x,mouse_y)?(event->wheel.y>0?770:771):(event->wheel.y>0?735:736);
        else if(p==1 || p==7){description_scroll+=event->wheel.y>0?-description_step():description_step();if(description_scroll<0)description_scroll=0;if(description_scroll>description_max)description_scroll=description_max;}
        return true;
    }
    if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) {
        if(p==4 && event->key.scancode==SDL_SCANCODE_ESCAPE)return false;
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
            if(p==9 && (event->key.scancode==SDL_SCANCODE_PAGEUP || event->key.scancode==SDL_SCANCODE_PAGEDOWN))pending_action=event->key.scancode==SDL_SCANCODE_PAGEUP?991:992;
            if(p==9 && modern_written_is_book() && (event->key.scancode==SDL_SCANCODE_LEFT || event->key.scancode==SDL_SCANCODE_RIGHT))pending_action=event->key.scancode==SDL_SCANCODE_LEFT?991:992;
            if(p==2 && key_is(KB_INVENTORY,event->key.scancode,event->key.mod) && !mainmenu_ui_is_active()
                && intgame_mode_get()!=INTGAME_MODE_QUANTITY)pending_action=730;
            else if((p==1 || p==2) && event->key.scancode==SDL_SCANCODE_TAB && !(event->key.mod&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)))
                pending_action=event->key.mod&SDL_KMOD_SHIFT?2421:2420;
            if(p==5 && (key_is(KB_SPELLS,event->key.scancode,event->key.mod) || key_is(KB_SKILLS,event->key.scancode,event->key.mod))) {
                int next=key_is(KB_SPELLS,event->key.scancode,event->key.mod)?1:2;
                selector=selector==next?0:next;
            }
            if((p==1 && key_is(KB_CHARACTER,event->key.scancode,event->key.mod)) || (p==3 && key_is(KB_MAP,event->key.scancode,event->key.mod)))pending_action=p==1?720:740;
            if(event->key.scancode==SDL_SCANCODE_ESCAPE || (event->key.scancode==SDL_SCANCODE_SPACE && p!=4))pending_action=p==9?990:p==1?720:p==2?(intgame_mode_get()==INTGAME_MODE_QUANTITY?764:mainmenu_ui_is_active()?737:730):p==3?740:p==6?908:p==7?929:p==8?969:840;
            if(p==4 && dialogue_answer_key(event->key.scancode,event->key.mod)>=0)pending_action=800+dialogue_answer_key(event->key.scancode,event->key.mod);
            if(p==4 && event->key.scancode==SDL_SCANCODE_PAGEDOWN)pending_action=821;
            if(p==4 && event->key.scancode==SDL_SCANCODE_PAGEUP)pending_action=820;
        }
        return true;
    }
    if(event->type==SDL_EVENT_MOUSE_MOTION || event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {
        bool motion=event->type==SDL_EVENT_MOUSE_MOTION;
        if(p==3 && map_pressed && map_drag_event(event->type,motion?0:event->button.button,NULL))return true;
        for(int i=0;i<panel_region_count;i++)if(inside(panel_regions[i].rect,mouse_x,mouse_y)) {
            PanelRegion* r=&panel_regions[i];int xx=r->x+(mouse_x-r->rect.x)*r->w/r->rect.w,yy=r->y+(mouse_y-r->rect.y)*r->h/r->rect.h;
            if(p==3)map_label_target(&xx,&yy);
            if(p==2 && r->w && !inven_ui_drag_item_obj_get()){
                int64_t obj=modern_inventory_at(xx,yy);
                if(obj && !inventory_match(obj))return true;
            }
            if(p==3 && map_drag_event(event->type,motion?0:event->button.button,r))return true;
            if(p==3 && !motion && event->button.button==SDL_BUTTON_MIDDLE)return true;
            int e=motion?TIG_MESSAGE_MOUSE_MOVE:event->type==SDL_EVENT_MOUSE_BUTTON_DOWN?TIG_MESSAGE_MOUSE_LEFT_BUTTON_DOWN:
                event->button.button==SDL_BUTTON_RIGHT?TIG_MESSAGE_MOUSE_RIGHT_BUTTON_UP:TIG_MESSAGE_MOUSE_LEFT_BUTTON_UP;
            if(p==2 && e==TIG_MESSAGE_MOUSE_RIGHT_BUTTON_UP && item_menu_open(modern_inventory_at(xx,yy)))return true;
            if(motion || event->button.button==SDL_BUTTON_LEFT || event->type==SDL_EVENT_MOUSE_BUTTON_UP)panel_mouse_queue(r->kind,xx,yy,e);
            return true;
        }
        if(!motion) {
            int action=-1;for(int i=button_count-1;i>=0;i--)if(buttons[i].enabled && inside(buttons[i].rect,mouse_x,mouse_y)){action=buttons[i].action;break;}
            if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN){pressed_action=action;click_captured=true;}
            else {if(click_captured && action==pressed_action && event->button.button==SDL_BUTTON_LEFT)pending_action=action;click_captured=false;pressed_action=-1;}
        }
        return true;
    }
    return event->type==SDL_EVENT_TEXT_INPUT;
}
