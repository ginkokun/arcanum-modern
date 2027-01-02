/* The native bullseye in the information panel: chance to hit, the symbols of
 * whatever lowers it, their names, and an explanation under the pointer. */

/* The panel follows the pointer, so pointing at a symbol would lose its target.
 * Keep the target briefly, longer while the pointer heads for the panel, and
 * for as long as it rests there. The panel then takes the clicks, except those
 * on a character that was already behind it. */
enum { HOVER_GRACE=600, HOVER_APPROACH=2500, HOVER_APPROACH_PAUSE=150,
    HOVER_SHOWN=1000 }; /* Longer than any slow frame: the panel must not vanish under a click. */
static struct {
    int64_t object;
    ObjectID id;
    SDL_FRect panel;
    Uint64 seen,approached,drawn;
    float distance;
    bool explained; /* Without symbols there is nothing to reach: the ground keeps its clicks. */
    bool fresh,behind; /* The panel opened under the pointer: the world behind it still counts. */
    /* Where the panel was when its character died under a click meant for it. */
    SDL_FRect vacated;
    Uint64 vacated_at;
} hover_hold;
static bool hit_hint_visible;
static SDL_FRect hit_hint_rect,tactical_quote_rect,combat_aim_rect;
static bool tactical_has_preview;
static bool health_actor_visible(int64_t actor,TigRect* rect);
static bool tactical_active(void);
static bool combat_panel_active(void);
static Uint64 tactical_preview_time;

static void hover_hold_set(int64_t object)
{
    if(object==hover_hold.object)return;
    hover_hold.object=object;hover_hold.fresh=true;hover_hold.behind=false;hover_hold.approached=0;
    if(object)hover_hold.id=obj_get_id(object);
}
static SDL_FRect combat_points_rect(void);
static SDL_FRect combat_row_rect(void);

static float hover_panel_distance(void)
{
    SDL_FRect p=hover_hold.panel;
    float dx=fmaxf(0,fmaxf(p.x-mouse_x,mouse_x-p.x-p.w)),dy=fmaxf(0,fmaxf(p.y-mouse_y,mouse_y-p.y-p.h));
    return sqrtf(dx*dx+dy*dy);
}

int64_t modern_hover_hold(int64_t picked)
{
    if(!combat_panel_active()){hover_hold.object=OBJ_HANDLE_NULL;return picked;}
    Uint64 now=SDL_GetTicks();
    TigRect rect;
    /* Leaving a portrait in the initiative bar, or dropping a locked target with the
     * right stick, holds that opponent too, for the way to the panel. */
    int64_t chosen=modern_portrait_target();
    if(!chosen)chosen=pad_locked_portrait();
    if(chosen) {
        hover_hold_set(chosen);hover_hold.seen=now;hover_hold.distance=hover_panel_distance();return chosen;
    }
    int64_t aimed=modern_combat_subject();
    if(aimed) {
        hover_hold.object=OBJ_HANDLE_NULL;return aimed;
    }
    /* Nobody is pointed at through the interface, or by a pointer the controller has put away. */
    if(hud_fixed_region(mouse_x,mouse_y) || modern_gamepad_pointer_parked())picked=OBJ_HANDLE_NULL;
    if(hover_hold.object && (modern_gamepad_pointer_parked() || native_panel() || !obj_handle_is_valid(hover_hold.object)
        || !objid_is_equal(hover_hold.id,obj_get_id(hover_hold.object))
        || (hover_hold.object!=picked && (critter_is_dead(hover_hold.object) || !health_actor_visible(hover_hold.object,&rect))))) {
        if(now-hover_hold.drawn<HOVER_SHOWN && inside(hover_hold.panel,mouse_x,mouse_y)) {
            hover_hold.vacated=hover_hold.panel;hover_hold.vacated_at=now;
        }
        hover_hold.object=OBJ_HANDLE_NULL;
    }
    bool open=hover_hold.object && now-hover_hold.drawn<HOVER_SHOWN;
    float distance=hover_panel_distance();
    if(distance>0)hover_hold.behind=false;
    if(open && distance<hover_hold.distance-.5f)hover_hold.approached=now;
    hover_hold.distance=distance;
    if(open && hover_hold.explained && picked!=hover_hold.object) {
        bool over=inside(hover_hold.panel,mouse_x,mouse_y);
        if(over && (!hover_hold.behind || !picked)) {
            hover_hold.seen=now;return hover_hold.object;
        }
        /* A click in the world is no longer a way to the panel. */
        if(!over && !SDL_GetMouseState(NULL,NULL)) {
            if(now-hover_hold.approached<HOVER_APPROACH_PAUSE && now-hover_hold.seen<HOVER_APPROACH)return hover_hold.object;
            if(!picked && now-hover_hold.seen<HOVER_GRACE)return hover_hold.object;
        }
    }
    hover_hold_set(picked);
    hover_hold.seen=now;
    return picked;
}

static void hover_panel_drawn(SDL_FRect rect,bool explained)
{
    hover_hold.explained=explained;
    if(hover_hold.fresh)hover_hold.behind=inside(rect,mouse_x,mouse_y);
    hover_hold.fresh=false;hover_hold.panel=rect;hover_hold.drawn=SDL_GetTicks();
}

/* Whether the panel, not the world, owns this point. Asked again for each
 * click: the pointer can have moved since the last frame. */
static bool hover_panel_covers(float x,float y)
{
    if(modern_gamepad_pointer_parked() || intgame_mode_get()==INTGAME_MODE_DIALOG)return false;
    if(SDL_GetTicks()-hover_hold.vacated_at<HOVER_SHOWN && inside(hover_hold.vacated,x,y))return true;
    if(!hover_hold.object || SDL_GetTicks()-hover_hold.drawn>=HOVER_SHOWN || !inside(hover_hold.panel,x,y))return false;
    /* The aiming buttons win over the character they stand on, unless the panel just opened there. */
    if(!hover_hold.behind && inside(combat_aim_rect,x,y))return true;
    int64_t character=modern_click_character((int)(x*hrp_iso_window_width_get()/canvas_w),(int)(y*hrp_iso_window_height_get()/canvas_h));
    if(!character)return true;
    return character!=hover_hold.object && !hover_hold.behind;
}

/* The pointer went from the character to the panel: the order being prepared
 * is still the one on that character. */
static int64_t combat_panel_held(void)
{
    return tactical_active() && hover_panel_covers(mouse_x,mouse_y)?hover_hold.object:OBJ_HANDLE_NULL;
}

/* Empty once the panel is no longer on screen. */
static SDL_FRect hover_panel_rect(void)
{
    return SDL_GetTicks()-hover_hold.drawn<100?hover_hold.panel:(SDL_FRect){0};
}

/* Lift a notice above whatever it would cover: the panel, the points, the explanation of a
 * symbol, which stands on the panel, or the quote of an action. */
static float hover_panel_clear(SDL_FRect notice)
{
    const SDL_FRect shown[]={hover_panel_rect(),combat_row_rect(),hit_hint_visible?hit_hint_rect:(SDL_FRect){0},
        tactical_has_preview?tactical_quote_rect:(SDL_FRect){0}};
    for(int i=0;i<4;i++)if(shown[i].h>0 && notice.x<shown[i].x+shown[i].w && notice.x+notice.w>shown[i].x
        && notice.y<shown[i].y+shown[i].h && notice.y+notice.h>shown[i].y)notice.y=fmaxf(8,shown[i].y-notice.h-6);
    return notice.y;
}

static const char* hit_penalty_name(int kind)
{
    switch(kind) {
    case MODERN_HIT_STRENGTH:return tr("Force insuffisante","Low strength");
    case MODERN_HIT_RANGE:return tr("Hors de portée","Out of range");
    case MODERN_HIT_DISTANCE:return tr("Distance","Distance");
    case MODERN_HIT_COVER:return tr("Couvert","Cover");
    case MODERN_HIT_LIGHT:return tr("Lumière","Light");
    case MODERN_HIT_INJURY:return tr("Blessure","Injury");
    case MODERN_HIT_BLOCKED:return tr("Tir bloqué","Blocked shot");
    default:return tr("Magie et technologie","Magick and technology");
    }
}

/* Figures come from the calculation in skill.c and names from the game files. */
static void hit_penalty_help(const struct ModernHit* hit,int kind,char* text,size_t capacity)
{
    text[0]=0;
    switch(kind) {
    case MODERN_HIT_STRENGTH:
        snprintf(text,capacity,tr("%s : %d. L’arme en demande %d. Chaque point manquant retire 5 à la chance de toucher. Les dégâts et la vitesse ne changent pas.",
            "%s: %d. The weapon needs %d. Each missing point takes 5 off the chance to hit. Damage and speed do not change."),
            game_text(stat_name(STAT_STRENGTH)),hit->strength,hit->minimum_strength);
        break;
    case MODERN_HIT_RANGE:
        snprintf(text,capacity,tr("La cible est à %d cases et l’arme porte à %d. Impossible de la toucher d’ici.",
            "The target is %d tiles away and the weapon reaches %d. It cannot be hit from here."),hit->distance,hit->range);
        break;
    case MODERN_HIT_DISTANCE:
        snprintf(text,capacity,tr("La cible est à %d cases. Au-delà de %d (la moitié de : %s), chaque case retire 5 à la chance de toucher. Un maître de cette arme n’est pas gêné.",
            "The target is %d tiles away. Beyond %d (half of: %s), each tile takes 5 off the chance to hit. A master of the weapon skill is not affected."),
            hit->distance,hit->clear_distance,game_text(stat_name(STAT_PERCEPTION)));
        break;
    case MODERN_HIT_COVER:
        SDL_strlcpy(text,tr("Des personnages ou des objets sur la ligne de tir protègent la cible. Une ligne dégagée supprime ce malus.",
            "Characters or objects in the line of fire shield the target. A clear line removes this penalty."),capacity);
        break;
    case MODERN_HIT_LIGHT:
        SDL_strlcpy(text,hit->dark_sight
            ?tr("L’attaquant voit dans le noir : plus la cible est éclairée, plus le malus augmente, jusqu’à 30.",
                "The attacker sees in the dark: the brighter the light on the target, the larger the penalty, up to 30.")
            :tr("La cible est mal éclairée. Plus il fait sombre, plus le malus augmente, jusqu’à 30. Une lumière près de la cible le réduit.",
                "The target is poorly lit. The darker it is, the larger the penalty, up to 30. A light near the target reduces it."),capacity);
        break;
    case MODERN_HIT_INJURY: {
        static char names[2][256]; /* Blinded, Crippled arm */
        mes_file_handle_t file;
        if(!*names[0] && mes_load("mes\\combat.mes",&file)) {
            for(int i=0;i<2;i++){MesFileEntry entry={.num=4+i};mes_get_msg(file,&entry);from_game(entry.str,names[i],sizeof(names[i]));}
            mes_unload(file);
        }
        bool blind=hit->injuries & OCF_BLINDED,both=hit->injuries & OCF_CRIPPLED_ARMS_BOTH;
        size_t used=0;
        if(blind)used=(size_t)snprintf(text,capacity,"%s -30. ",names[0]);
        if(both || hit->injuries & OCF_CRIPPLED_ARMS_ONE)
            used+=(size_t)snprintf(text+used,capacity-used,"%s%s -%d. ",names[1],both?" (×2)":"",both?50:20);
        SDL_strlcat(text,tr("Les blessures de l’attaquant gênent son attaque.","The attacker’s injuries hinder the attack."),capacity);
        break;
    }
    case MODERN_HIT_BLOCKED:
        SDL_strlcpy(text,tr("Un obstacle coupe la ligne de tir : le coup l’atteindrait à la place de la cible.",
            "An obstacle blocks the line of fire: the shot would strike it instead of the target."),capacity);
        break;
    default:
        snprintf(text,capacity,hit->magic_weapon
            ?tr("Arme magique contre une cible portée sur la technologie : %d %% de risque que l’arme échoue, déjà déduits de la chance de toucher.",
                "Magickal weapon against a target attuned to technology: %d%% risk that the weapon fails, already taken off the chance to hit.")
            :tr("Arme technologique contre une cible portée sur la magie : %d %% de risque que l’arme échoue, déjà déduits de la chance de toucher.",
                "Technological weapon against a target attuned to magick: %d%% risk that the weapon fails, already taken off the chance to hit."),hit->interference);
    }
}

static void hit_target_help(const struct ModernHit* hit,char* text,size_t capacity)
{
    char name[MAX_STRING]="",part[128];
    if(obj_handle_is_valid(hit->actor))object_examine_display(hit->actor,player_get_local_pc_obj(),name,sizeof(name));
    snprintf(text,capacity,"%s  ·  %s %d%%",game_text(name),game_text(modern_intgame_text(20)),hit->chance);
    if(hit->aim>0){snprintf(part,sizeof(part),"  ·  %s -%d",tr("Coup visé","Called shot"),hit->aim);SDL_strlcat(text,part,capacity);}
    if(hit->armor>0){snprintf(part,sizeof(part),"  ·  %s -%d",game_text(modern_intgame_text(50)),hit->armor);SDL_strlcat(text,part,capacity);}
}

/* Above the panel, so that it never covers the symbols being read. */
static void draw_hit_hint(const struct ModernHit* hit,int hovered,SDL_FRect panel)
{
    char text[2048];
    if(hovered<0)hit_target_help(hit,text,sizeof(text));
    else hit_penalty_help(hit,hit->penalties[hovered].kind,text,sizeof(text));
    float width=fminf(panel.w,ceilf(button_text_bounds(0,text).w)+32);
    int rows=text_paragraph(0,text_line_height(),text,(SDL_FRect){0,0,width-28,0},0,GOLD,false);
    float height=rows*text_line_height()+20;
    SDL_FRect box={fmaxf(panel.x,fminf(panel.x+panel.w-width,mouse_x-width/2)),fmaxf(8,panel.y-height-4),width,height};
    hud_panel(box);
    text_paragraph(0,text_line_height(),text,(SDL_FRect){box.x+14,box.y+10,width-28,height-20},0,GOLD,false);
    hit_hint_visible=true;hit_hint_rect=box;
}

enum { COMBAT_AIM_ACTION=1120 }; /* Four buttons. */

/* A part of the body chosen in the panel. It aims every attack on that target
 * until another choice or the end of the turn. A held key still comes first. */
static struct { int64_t target,actor; ObjectID id; int round,location; } combat_aim;

/* 0 body, 1 head, 2 arm, 3 leg: the order of the engine's hit locations. */
int modern_aim_choice(int64_t target)
{
    if(!enabled || !target || target!=combat_aim.target || !tactical_active()
        || combat_aim.actor!=combat_input_actor() || combat_aim.round!=combat_turn_based_turn_get()
        || !obj_handle_is_valid(target) || !objid_is_equal(combat_aim.id,obj_get_id(target)))return HIT_LOC_TORSO;
    return combat_aim.location;
}

/* For the cursor: the character described in the panel. */
int64_t modern_hover_target(void)
{
    int64_t subject=modern_combat_subject();
    return subject?subject:hover_hold.object;
}

static void combat_aim_set(int64_t target,int location)
{
    if(!target || !obj_handle_is_valid(target) || !combat_input_actor())return;
    combat_aim.target=target;combat_aim.id=obj_get_id(target);combat_aim.location=location;
    combat_aim.actor=combat_input_actor();combat_aim.round=combat_turn_based_turn_get();
    tactical_preview_time=0;
}

static void combat_aim_clear(void) { combat_aim.target=OBJ_HANDLE_NULL; }
