/* Marks items that do not suit a character and explains why. Included by
 * modern_panels.inc. Nothing here changes an object or an equipment rule. */
typedef enum { FIT_GOOD, FIT_PENALTY, FIT_UNUSABLE } ItemFitMark;
typedef struct ItemFit {
    ItemFitMark mark;
    int64_t critter;
    int reason; /* ITEM_CANNOT_*, or 0 */
    int firearms,strength; /* requirements that are not met, or 0 */
    bool other; /* worn by someone else than the character shown */
} ItemFit;

/* An item worn by someone or carried by a companion concerns them, any other
 * the character being shown. */
static ItemFit item_fit(int64_t item,int64_t viewer)
{
    ItemFit fit={.critter=viewer};
    int64_t owner;
    if(!item || !viewer || !obj_handle_is_valid(item) || !obj_handle_is_valid(viewer))return fit;
    bool held=item_parent(item,&owner) && owner,worn=held && IS_WEAR_INV_LOC(item_inventory_location_get(item));
    if(worn || (held && obj_type_is_critter(obj_field_int32_get(owner,OBJ_F_TYPE))
        && player_is_local_pc_obj(critter_pc_leader_get(owner))))fit.critter=owner;
    fit.other=fit.critter!=viewer;
    if(!obj_type_is_critter(obj_field_int32_get(fit.critter,OBJ_F_TYPE)))return fit;
    fit.reason=item_unsuited(item,fit.critter);
    /* Unique characters wear their own armor without being able to change it. */
    if(worn && fit.reason!=ITEM_CANNOT_BROKEN)fit.reason=ITEM_CANNOT_OK;
    if(obj_field_int32_get(item,OBJ_F_TYPE)==OBJ_TYPE_WEAPON && !fit.reason) {
        if(!modern_weapon_usable(fit.critter,item))fit.firearms=modern_firearms_minimum(item);
        int minimum=item_weapon_known_min_strength(item,fit.critter);
        if(stat_level_get(fit.critter,STAT_STRENGTH)<minimum)fit.strength=minimum;
    }
    fit.mark=fit.reason || fit.firearms?FIT_UNUSABLE:fit.strength?FIT_PENALTY:FIT_GOOD;
    return fit;
}

/* Some checks look for animation files. Keep the marks for a quarter second. */
static ItemFitMark item_fit_mark(int64_t item,int64_t viewer)
{
    static struct { int64_t item,viewer; Uint64 time; ItemFitMark mark; } cache[256];
    Uint64 now=SDL_GetTicks();
    unsigned slot=(unsigned)(((uint64_t)item*UINT64_C(0x9E3779B97F4A7C15))>>56);
    if(cache[slot].item!=item || cache[slot].viewer!=viewer || now-cache[slot].time>=250) {
        cache[slot].item=item;cache[slot].viewer=viewer;cache[slot].time=now;
        cache[slot].mark=item_fit(item,viewer).mark;
    }
    return cache[slot].mark;
}

static const char* item_size_name(unsigned int size)
{
    return size==OARF_SIZE_SMALL?tr("petite","small"):size==OARF_SIZE_MEDIUM?tr("moyenne","medium"):tr("grande","large");
}

static void item_requirement_text(const char* name,const char* minimum,int64_t critter,const char* current,char* text,size_t capacity)
{
    snprintf(text,capacity,tr("Requiert : %s %s (%s : %s).","Requires %s %s (%s has %s)."),name,minimum,actor_name(critter),current);
}

/* The game's own sentence, completed or replaced when it leaves out what
 * matters. A refusal keeps it; the description has little room. */
static void item_reason_text(int64_t item,int64_t critter,int reason,bool refusal,char* text,size_t capacity)
{
    if(reason<0) {
        if(reason==ITEM_GIVE_COMBAT)SDL_strlcpy(text,tr("Impossible en combat.","Not during combat."),capacity);
        else snprintf(text,capacity,tr("%s ne peut pas prendre cet objet.","%s cannot take this item."),actor_name(critter));
        return;
    }
    const char* sentence=item_error_str(reason);
    text[0]=0;
    if(sentence)SDL_strlcpy(text,game_text(sentence),capacity);
    if(!item || !critter || !obj_handle_is_valid(item) || !obj_handle_is_valid(critter)
        || !obj_type_is_critter(obj_field_int32_get(critter,OBJ_F_TYPE)))return;
    if(reason==ITEM_CANNOT_WRONG_WEARABLE_SIZE) {
        static const unsigned int sizes[]={OARF_SIZE_SMALL,OARF_SIZE_MEDIUM,OARF_SIZE_LARGE};
        unsigned int flags=obj_field_int32_get(item,OBJ_F_ARMOR_FLAGS);
        char size[256]="";
        for(int i=0;i<3;i++)if(flags & sizes[i]) {
            if(*size)SDL_strlcat(size,", ",sizeof(size));
            SDL_strlcat(size,item_size_name(sizes[i]),sizeof(size));
        }
        if(!*size)return;
        if(refusal && *text)SDL_strlcat(text," ",capacity);else text[0]=0;
        size_t used=strlen(text);
        snprintf(text+used,capacity-used,tr("Taille : %s. Taille portée par %s : %s.","Size: %s. Size worn by %s: %s."),
            size,actor_name(critter),item_size_name(item_armor_size(stat_level_get(critter,STAT_RACE))));
    } else if(reason==ITEM_CANNOT_DUMB && item_is_identified(item)) {
        char minimum[16],current[16];
        snprintf(minimum,sizeof(minimum),"%d",spell_min_intelligence(obj_field_int32_get(item,OBJ_F_ITEM_SPELL_1)));
        snprintf(current,sizeof(current),"%d",stat_level_get(critter,STAT_INTELLIGENCE));
        item_requirement_text(game_text(stat_name(STAT_INTELLIGENCE)),minimum,critter,current,text,capacity);
    } else if(reason==ITEM_CANNOT_NOT_WIELDABLE && item_unsuited(item,critter)==reason)
        snprintf(text,capacity,tr("%s ne peut pas utiliser cet objet.","%s cannot use this item."),actor_name(critter));
}

/* One paragraph per reason. Empty when the item suits the character. */
static void item_fit_text(int64_t item,const ItemFit* fit,char* text,size_t capacity)
{
    text[0]=0;
    if(fit->reason) {
        item_reason_text(item,fit->critter,fit->reason,false,text,capacity);
        return;
    }
    if(fit->firearms) {
        /* Ranks are kept in quarters, as in the item's own description. */
        static const char* fractions[]={"",".25",".5",".75"};
        int level=tech_skill_level_for_weapon(fit->critter,TECH_SKILL_FIREARMS,item);
        char minimum[16],current[24];
        snprintf(minimum,sizeof(minimum),"%d/5",fit->firearms/4);
        snprintf(current,sizeof(current),"%d%s/5",level/4,fractions[level&3]);
        item_requirement_text(game_text(tech_skill_name(TECH_SKILL_FIREARMS)),minimum,fit->critter,current,text,capacity);
        if(fit->strength)SDL_strlcat(text,"\n",capacity);
    }
    if(fit->strength) {
        /* Same words as the explanation of the chance to hit. */
        int strength=stat_level_get(fit->critter,STAT_STRENGTH);
        size_t used=strlen(text);
        snprintf(text+used,capacity-used,"%s%s%s -%d\n",
            fit->other?actor_name(fit->critter):"",fit->other?" · ":"",tr("Force insuffisante","Low strength"),5*(fit->strength-strength));
        used=strlen(text);
        snprintf(text+used,capacity-used,tr("%s : %d. L’arme en demande %d. Chaque point manquant retire 5 à la chance de toucher. Les dégâts et la vitesse ne changent pas.",
            "%s: %d. The weapon needs %d. Each missing point takes 5 off the chance to hit. Damage and speed do not change."),
            game_text(stat_name(STAT_STRENGTH)),strength,fit->strength);
    }
}

/* A triangle warns of a penalty, a barred disc means unusable: the shapes
 * differ, not only the colors. In a painted window they are cast in brass. */
static void draw_item_mark(ItemFitMark mark,float x,float y,float size)
{
    float cx=x+size/2,cy=y+size/2,r=size/2;
    if(drawing_game_window) {
        if(mark)game_piece(mark==FIT_PENALTY?PIECE_MARK_LOW:PIECE_MARK_NO,(SDL_FRect){x,y,size,size});
    } else if(mark==FIT_PENALTY) {
        const SDL_Color dark={24,14,6,255},amber={240,172,44,255};
        for(int layer=0;layer<2;layer++) {
            float inset=layer?size*.12f:0;
            SDL_Color color=layer?amber:dark;
            SDL_FColor c={color.r/255.f,color.g/255.f,color.b/255.f,1};
            SDL_Vertex v[3]={{{cx,y+inset*1.9f},c,{0,0}},{{x+inset*1.6f,y+size-inset},c,{0,0}},{{x+size-inset*1.6f,y+size-inset},c,{0,0}}};
            SDL_RenderGeometry(renderer,NULL,v,3,NULL,0);
        }
        float bar=fmaxf(2,size*.12f);
        fill((SDL_FRect){cx-bar/2,y+size*.42f,bar,size*.25f},dark);
        fill((SDL_FRect){cx-bar/2,y+size*.74f,bar,bar},dark);
    } else if(mark==FIT_UNUSABLE) {
        ellipse(cx,cy,r,r,(SDL_Color){24,8,6,255});
        ellipse(cx,cy,r*.86f,r*.86f,(SDL_Color){214,48,34,255});
        ellipse(cx,cy,r*.56f,r*.56f,(SDL_Color){34,12,9,255});
        /* The bar runs from upper left to lower right. */
        float a=r*.62f*.7071f,b=r*.14f;
        SDL_FColor c={214/255.f,48/255.f,34/255.f,1};
        SDL_Vertex v[4]={{{cx-a+b,cy-a-b},c,{0,0}},{{cx+a+b,cy+a-b},c,{0,0}},{{cx+a-b,cy+a+b},c,{0,0}},{{cx-a-b,cy-a+b},c,{0,0}}};
        const int indices[6]={0,1,2,0,2,3};
        SDL_RenderGeometry(renderer,NULL,v,4,indices,6);
    }
}

/* The marks of one thing are alike in size. In a painted window two of them stand side by
 * side even in one cell. */
static float item_mark_side(SDL_FRect area)
{
    float least=fminf(area.w,area.h),side=SDL_clamp(least*.42f,14.f,22.f);
    return drawing_game_window?fmaxf(side,fminf(18,area.w/2-1)):side;
}

/* On the picture of a person. */
static float face_mark_side(float face)
{
    return drawing_game_window?fmaxf(18,face*.42f):face*.42f;
}

/* Upper left: the count is below and the merchant's mark on the right. */
static void draw_item_fit(int64_t item,int64_t viewer,SDL_FRect area)
{
    ItemFitMark mark=item_fit_mark(item,viewer);
    if(mark)draw_item_mark(mark,area.x+1,area.y+1,item_mark_side(area));
}

/* The reason opens the description and scrolls with it. Returns its rows. */
static int draw_item_reason(int64_t item,int64_t viewer,SDL_FRect rect,int scroll)
{
    ItemFit fit=item_fit(item,viewer);
    if(!fit.mark)return 0;
    char text[4096];item_fit_text(item,&fit,text,sizeof(text));
    float line=text_line_height(),side=fminf(26,line);
    SDL_FRect body={rect.x+side+8,rect.y,rect.w-side-8,rect.h};
    int rows=menu_paragraph(text,(SDL_FRect){0,0,body.w,0},0,GOLD);
    if(scroll<rows) {
        if(!scroll)draw_item_mark(fit.mark,rect.x,rect.y+(line-side)/2,side);
        menu_paragraph(text,body,scroll,fit.mark==FIT_PENALTY?(SDL_Color){246,190,82,255}:(SDL_Color){255,137,109,255});
    }
    return rows+1;
}

/* A refused drop answers where the item was dropped. */
static struct {
    char text[2048];
    float x,y;
    Uint64 time,shown,drawn;
    int64_t held,viewer;
} item_refusal;

void modern_ui_item_refused(int64_t item,int64_t critter,int reason)
{
    if(!enabled || reason==ITEM_CANNOT_OK)return;
    item_reason_text(item,critter,reason,true,item_refusal.text,sizeof(item_refusal.text));
    if(!*item_refusal.text)return;
    item_refusal.x=mouse_x;item_refusal.y=mouse_y;item_refusal.time=SDL_GetTicks();
    item_refusal.drawn=item_refusal.viewer=0;
    item_refusal.held=inven_ui_drag_item_obj_get();
    /* Also what the message area shows once the inventory is closed. */
    SDL_strlcpy(message_text,item_refusal.text,sizeof(message_text));message_time=item_refusal.shown=item_refusal.time;
}

/* A successful move answers the refusal before it, in both places. */
void modern_ui_item_moved(void)
{
    if(item_refusal.shown && message_time==item_refusal.shown)message_text[0]=0;
    item_refusal.time=0;
}

/* Until another item is moved or picked up, the inventory closes or shows someone else,
 * and long enough to read a translation. */
static bool item_refusal_visible(int64_t viewer)
{
    int64_t held=inven_ui_drag_item_obj_get();
    if(!item_refusal.time)return false;
    if(!held)item_refusal.held=0;
    Uint64 now=SDL_GetTicks();
    if(!item_refusal.viewer)item_refusal.viewer=viewer;
    if(now-item_refusal.time>=9000 || (held && held!=item_refusal.held) || viewer!=item_refusal.viewer
        || (item_refusal.drawn && now-item_refusal.drawn>=500))item_refusal.time=0;
    item_refusal.drawn=now;
    return item_refusal.time!=0;
}

static void draw_item_refusal(void)
{
    float line=text_line_height(),side=fminf(26,line),width=fminf(520,canvas_w-32);
    float text_width=width-side-40;
    int rows=menu_paragraph(item_refusal.text,(SDL_FRect){0,0,text_width,0},0,GOLD);
    float height=rows*line+24;
    float y=item_refusal.y>canvas_h/2?item_refusal.y-height-24:item_refusal.y+34;
    SDL_FRect box={SDL_clamp(item_refusal.x-width/2,16.f,canvas_w-width-16),
        SDL_clamp(y,8.f,fmaxf(8,canvas_h-height-8)),width,height};
    hud_slip(box);
    draw_item_mark(FIT_UNUSABLE,box.x+14,box.y+12+(line-side)/2,side);
    menu_paragraph(item_refusal.text,(SDL_FRect){box.x+side+24,box.y+12,text_width,height-24},0,slip_sheet?GAME_TEXT:GOLD);
}
