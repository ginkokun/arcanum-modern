/* Point at an opponent in the initiative bar instead of aiming in a crowd.
 * Everything shown lasts only while the pointer is on the portrait, and one
 * click there is the same order as a click on the character in the world. */
enum { PORTRAIT_NO_BAR=-2, PORTRAIT_SETTLE=600 };

/* Whose portrait the pointer was on. When the bar itself moved, clicks aimed at
 * the previous fighter must not become orders against the next one: they count
 * for nothing until the button has rested for a moment. */
static struct { int slot; int64_t obj; Uint64 settled; bool wide; } portrait_hover={.slot=PORTRAIT_NO_BAR};
static struct { int64_t obj,actor; ObjectID id; int mode; bool look,pad; } portrait_pressed;

static int64_t portrait_target_viewer(void)
{
    int64_t actor=combat_input_actor();
    return actor?actor:player_get_local_pc_obj();
}

/* Bystanders and neutral fighters listed in the bar are never targets. */
static bool portrait_target_hostile(int64_t obj,int64_t actor)
{
    if(!obj || obj==actor || !obj_handle_is_valid(obj) || obj_field_int32_get(obj,OBJ_F_TYPE)!=OBJ_TYPE_NPC
        || critter_is_dead(obj) || player_is_local_pc_obj(critter_pc_leader_get(obj)) || ai_surrendered(obj,NULL))return false;
    return combat_attacks_party(obj,actor) || ai_shitlist_has(obj,player_get_local_pc_obj());
}

/* Column under the pointer, -1 beside the portraits. */
static int portrait_slot(void)
{
    if(!tactical_active() || mainmenu_ui_is_active() || native_panel() || journal || !hud || hud_hidden)
        return PORTRAIT_NO_BAR;
    if(gamepad.active ? modern_gamepad_pointer_parked() : pointer_outside)return -1;
    for(int j=0;j<(tactical_order_wide()?5:10);j++)if(inside(tactical_order_rect(j),mouse_x,mouse_y))return j;
    return -1;
}

/* The ring, the information panel and the preview all follow this answer. An
 * opponent off screen is described too, but not one the party cannot see. */
int64_t modern_portrait_target(void)
{
    int slot=portrait_slot();
    int64_t obj=slot<0?OBJ_HANDLE_NULL:tactical_order_actor(tactical_page*10+slot);
    return obj && portrait_target_hostile(obj,portrait_target_viewer()) && health_actor_revealed(obj)?obj:OBJ_HANDLE_NULL;
}

/* A portrait, or the target locked with the controller. */
int64_t modern_combat_subject(void)
{
    int64_t portrait=modern_portrait_target();
    if(portrait || !combat_panel_active())return portrait;
    int64_t locked=pad_locked_portrait();
    /* A companion whose portrait a spell or an item is aimed at. */
    return locked?locked:tactical_aimed;
}

static bool portrait_settling(void)
{
    return SDL_GetTicks()<portrait_hover.settled;
}

static void portrait_target_reset(void)
{
    portrait_hover.slot=PORTRAIT_NO_BAR;portrait_hover.obj=portrait_pressed.obj=OBJ_HANDLE_NULL;
}

static void portrait_target_tick(void)
{
    int slot=portrait_slot();
    int64_t obj=slot<0?OBJ_HANDLE_NULL:tactical_order_actor(tactical_page*10+slot);
    if(obj!=portrait_hover.obj) {
        /* So it did when its seats changed their width. */
        bool bar_moved=slot==portrait_hover.slot || portrait_hover.slot==PORTRAIT_NO_BAR || portrait_hover.wide!=tactical_order_wide();
        portrait_hover.settled=bar_moved?SDL_GetTicks()+PORTRAIT_SETTLE:0;
        tactical_preview_time=0;tactical_has_preview=false;
    } else if(!gamepad.active && portrait_settling() && SDL_GetMouseState(NULL,NULL))portrait_hover.settled=SDL_GetTicks()+PORTRAIT_SETTLE;
    portrait_hover.slot=slot;portrait_hover.obj=obj;portrait_hover.wide=tactical_order_wide();
}

static bool portrait_target_preview(ModernCombatPreview* preview)
{
    int64_t obj=modern_portrait_target();
    return obj?modern_combat_preview_at(preview,0,0,obj):modern_combat_preview(preview);
}

/* Whether a click would be an order right now. Otherwise it moves the camera. */
static bool portrait_target_ready(int64_t obj)
{
    TigRect rect;
    int64_t actor=combat_input_actor();
    int mode=intgame_mode_get();
    return portrait_slot()!=PORTRAIT_NO_BAR && actor && actor==tactical_actor && combat_input_ready(actor)
        && portrait_target_hostile(obj,actor) && health_actor_visible(obj,&rect)
        && !portrait_settling()
        && (mode==INTGAME_MODE_MAIN || mode==INTGAME_MODE_SPELL || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM);
}

/* Remembers who was pressed. Returns whether this button does anything there:
 * the right one only looks at an opponent. */
static bool portrait_target_press(int button,int action)
{
    portrait_pressed.obj=OBJ_HANDLE_NULL;
    int64_t obj=action>=1200 && action<1328?tactical_order_actor(action-1200):OBJ_HANDLE_NULL;
    bool look=button==SDL_BUTTON_RIGHT && portrait_slot()>=0 && portrait_target_hostile(obj,portrait_target_viewer());
    if(look || (button==SDL_BUTTON_LEFT && obj && portrait_target_ready(obj))) {
        portrait_pressed.obj=obj;portrait_pressed.id=obj_get_id(obj);portrait_pressed.look=look;
        portrait_pressed.pad=gamepad.active;
        portrait_pressed.actor=combat_input_actor();portrait_pressed.mode=intgame_mode_get();
    }
    return button==SDL_BUTTON_LEFT || look;
}

/* Returns true when the click needs nothing more. */
static bool portrait_target_click(int64_t obj)
{
    int64_t actor=combat_input_actor(),pressed=portrait_pressed.obj;
    bool same=pressed==obj && objid_is_equal(portrait_pressed.id,obj_get_id(obj));
    portrait_pressed.obj=OBJ_HANDLE_NULL;
    if(pressed && portrait_pressed.pad!=gamepad.active)return true;
    if(pressed && portrait_pressed.look) {
        if(same)tactical_camera_focus(obj,false);
        return true;
    }
    if(gamepad.active && pressed && (!same || modern_portrait_target()!=obj))return true;
    if(same && portrait_pressed.actor==actor && portrait_pressed.mode==intgame_mode_get() && portrait_target_ready(obj)) {
        /* Same route as a click on the character in the world. */
        TargetDescriptor target={.obj=obj,.is_loc=false};
        combat_log_engagement(actor,obj,"portrait_order");
        tactical_has_preview=false;tactical_preview_time=0;
        sub_54EA80(&target);
        return true;
    }
    if(!portrait_target_hostile(obj,portrait_target_viewer()))return false;
    combat_log_engagement(portrait_target_viewer(),obj,portrait_settling()?"portrait_ignored":"portrait_view");
    return portrait_settling();
}

static void draw_portrait_target(void)
{
    TigRect rect;
    int64_t obj=modern_portrait_target();
    if(!obj || !health_actor_visible(obj,&rect))return;
    const SDL_Color red={228,32,24,255};
    float sx=canvas_w/hrp_iso_window_width_get(),sy=canvas_h/hrp_iso_window_height_get();
    SDL_FPoint center=tactical_point(obj_field_int64_get(obj,OBJ_F_LOCATION));
    center.x+=obj_field_int32_get(obj,OBJ_F_OFFSET_X)*sx;
    center.y+=obj_field_int32_get(obj,OBJ_F_OFFSET_Y)*sy;
    SDL_SetRenderDrawColor(renderer,red.r,red.g,red.b,red.a);
    for(int thickness=0;thickness<3;thickness++) {
        SDL_FPoint ring[49];
        for(int i=0;i<49;i++) {
            float angle=i*6.2831853f/48;
            ring[i]=(SDL_FPoint){center.x+cosf(angle)*(38*sx+thickness),center.y+sinf(angle)*(19*sy+thickness)};
        }
        SDL_RenderLines(renderer,ring,49);
    }
    pad_draw_silhouette(obj,rect,sx,sy,red);
}
