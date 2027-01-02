/* Turn-based combat in one place, as in the original: the points of whoever
 * acts on a bar above the quick slots, and in the panel the character pointed
 * at, or the one acting when nobody is. Nothing else floats over the fight. */
static const SDL_Color POINTS_LEFT={126,196,108,255},POINTS_SPENT={240,160,60,255},POINTS_MISSING={236,70,48,255},
    POINTS_WAITING={112,100,74,255},POINTS_EMPTY={48,41,30,255},PANEL_LIGHT={247,230,194,255};

/* Empty outside turns. The End turn button stands out at the right end. */
static SDL_FRect combat_points_rect(void)
{
    if(!tactical_active() || hud_hidden)return (SDL_FRect){0};
    return (SDL_FRect){(canvas_w-640)/2,bottom_bar_rect(0,0,0,0).y-(world_sheet?39.6f:37),640,38}; /* the painted board stands clear of the panel */
}
static SDL_FRect combat_keys_rect(void);
/* Everything that stands in the row of points, with the keys beside it. */
static SDL_FRect combat_row_rect(void)
{
    return world_sheet?combat_keys_rect():combat_points_rect();
}
static SDL_FRect combat_end_turn_rect(void)
{
    SDL_FRect r=combat_points_rect();
    return (SDL_FRect){r.x+r.w-50,r.y-3,42,42};
}
static bool combat_points_region(float x,float y)
{
    if(world_sheet)return combat_row_rect().w>0 && inside(combat_row_rect(),x,y);
    SDL_FRect end=combat_end_turn_rect();
    return combat_points_rect().w>0 && (inside(combat_points_rect(),x,y)
        || inside((SDL_FRect){end.x-3,end.y-3,end.w+6,end.h+6},x,y));
}

/* Escape gives the panel back to the acting character. */
static bool combat_panel_escape(const SDL_Event* event)
{
    if(event->type!=SDL_EVENT_KEY_DOWN || event->key.scancode!=SDL_SCANCODE_ESCAPE || native_panel() || native_menu()
        || journal || !combat_panel_held())return false;
    hover_hold.object=OBJ_HANDLE_NULL;tactical_has_preview=false;
    return true;
}

static bool combat_quoted(int64_t actor)
{
    return tactical_has_preview && tactical_preview.actor==actor && !native_panel() && !tactical_preview_over_hud();
}
static bool combat_refused(void)
{
    return !tactical_preview.reachable || tactical_preview.skill_blocked || !tactical_preview.resources;
}
/* Without a route the approach has no price. */
static bool combat_cost_known(void)
{
    const ModernCombatPreview* p=&tactical_preview;
    return !p->skill_blocked && (p->reachable || (p->range>1 && p->kind!=0));
}

#define COMBAT_TEXT_LEAST (.62f*100/text_scale)
/* Text that shrinks to its place, down to a size that can still be read. */
static void combat_text(int font,const char* text,SDL_FRect r,int align,SDL_Color color,float most)
{
    SDL_FRect ink=button_text_bounds(font,text),tall=button_text_bounds(font,"0Ag|");
    if(ink.w<1 || r.w<=0)return;
    float k=fminf(most,r.h/fmaxf(1,tall.h)),sx,sy;
    if(ink.w*k>r.w)k=fmaxf(r.w/ink.w,fminf(k,COMBAT_TEXT_LEAST));
    float width=fminf(ink.w*k,r.w),x=r.x+(align==1?(r.w-width)/2:align==2?r.w-width:0),y=r.y+(r.h-tall.h*k)/2;
    SDL_GetRenderScale(renderer,&sx,&sy);SDL_SetRenderScale(renderer,sx*k,sy*k);
    if(ink.w*k<=r.w+.5f)text_draw(font,text,x/k-ink.x,y/k-tall.y,color);
    else text_compact(text,r.x/k,y/k-tall.y,r.w/k,false,color);
    SDL_SetRenderScale(renderer,sx,sy);
}

/* Whether what can be done of an order that is too long costs fatigue as well: the last tile, or getting up.
 * Only what fatigue pays for missing points. That long runs tire is not told, here as in every other order. */
static bool combat_tires(const ModernCombatPreview* p)
{
    CombatSpending spending=combat_spending(p,false);
    bool rising=false;
    if(spending.none)return false;
    if(p->rise)combat_plan_affordable(p->actor,0,0,p->rise,&rising);
    return rising || spending.steps*p->step_cost>SDL_max(0,combat_action_points_get()-p->rise);
}

/* What stops the order or adds to its price, each reason once. */
static const char* combat_reason(void)
{
    static char line[512];
    const ModernCombatPreview* p=&tactical_preview;
    line[0]=0;
    if(p->skill_blocked) {
        char raw[256];
        if(intgame_firearms_requirement(p->actor,item_wield_get(p->actor,ITEM_INV_LOC_WEAPON),raw,sizeof(raw)))
            from_game(raw,line,sizeof(line));
        return *line?line:NULL;
    }
    if(!p->in_range)snprintf(line,sizeof(line),"%s (%d)",tactical_text(TC_RANGE),p->range);
    if(p->blocked)snprintf(line+strlen(line),sizeof(line)-strlen(line),"%s%s",*line?"  ·  ":"",tr("Ligne de vue bloquée","Line of sight blocked"));
    if(p->in_range && !p->blocked && !p->reachable)SDL_strlcpy(line,tr("Pas de chemin","No path"),sizeof(line));
    if(!p->resources)snprintf(line+strlen(line),sizeof(line)-strlen(line),"%s%s",*line?"  ·  ":"",tr("Fatigue insuffisante","Insufficient fatigue"));
    if(*line)return line;
    int missing=p->cost-combat_action_points_get();
    if(missing<=0)return NULL;
    snprintf(line,sizeof(line),p->affordable?tr("Il manque %d PA, payés en fatigue","%d AP short, paid with Fatigue")
        :combat_tires(p)?tr("Il manque %d PA, avec de la fatigue","%d AP short, still costs Fatigue"):tr("Il manque %d PA","%d AP short"),missing);
    return line;
}

/* Green stays after the action, orange is what it takes, red is missing. The cost
 * of a refused action is only outlined: nothing will be spent. */
static void draw_combat_cells(SDL_FRect r,int points,int maximum,int cost,int left,bool refused,bool mine)
{
    int missing=refused?0:SDL_max(0,cost-points),total=SDL_max(maximum,points+missing);
    int cells=SDL_clamp(total,1,40);
    float w=r.w/cells,gap=cells>24?2:3;
    for(int i=0;i<cells;i++) {
        float point=(i+.5f)*total/cells;
        SDL_Color color=point<left?POINTS_LEFT:point<points?POINTS_SPENT:point<points+missing?POINTS_MISSING:POINTS_EMPTY;
        if(!mine && point<points)color=POINTS_WAITING;
        SDL_FRect cell={r.x+i*w,r.y,w-gap,r.h};
        fill(cell,(SDL_Color){8,7,5,255});
        fill((SDL_FRect){cell.x+1,cell.y+1,cell.w-2,cell.h-2},color);
        if(point<points+missing)fill((SDL_FRect){cell.x+2,cell.y+2,cell.w-4,3},(SDL_Color){255,255,255,60});
        if(refused && point<points && point>=points-cost)
            outline((SDL_FRect){cell.x-1,cell.y-2,cell.w+2,cell.h+4},POINTS_SPENT);
    }
}

static void draw_combat_row(int64_t actor,bool ready);
static void draw_combat_points(int64_t actor,bool ready)
{
    SDL_FRect r=combat_points_rect();
    if(r.w<=0)return;
    bool quoted=combat_quoted(actor) && combat_cost_known(),refused=quoted && combat_refused(),mine=combat_player_controls(actor);
    int points=combat_action_points_get(),cost=quoted?tactical_preview.cost:0;
    CombatSpending spending={points,0,0,0,true};
    if(quoted)spending=combat_spending(&tactical_preview,refused);
    char text[64];
    hud_frame(r,false);
    fill((SDL_FRect){r.x+16,r.y+5,r.w-32,r.h-10},(SDL_Color){10,8,6,255});
    tactical_portrait(actor,(SDL_FRect){r.x+20,r.y+5,23,28});
    combat_text(0,tactical_text(TC_AP),(SDL_FRect){r.x+46,r.y+7,28,24},2,MUTED,1);
    snprintf(text,sizeof(text),"%d",points);
    combat_text(2,text,(SDL_FRect){r.x+78,r.y+6,42,26},0,mine?PANEL_LIGHT:MUTED,1.1f);
    draw_combat_cells((SDL_FRect){r.x+126,r.y+11,r.w-306,16},points,SDL_max(5,stat_level_get(actor,STAT_SPEED)),cost,spending.left,refused,mine);
    SDL_FRect right={r.x+r.w-174,r.y+6,116,26};
    if(refused) {
        snprintf(text,sizeof(text),"(%d)",cost);
        combat_text(2,text,right,1,MUTED,1);
    } else if(quoted && cost>0) {
        bool over=cost>points;
        snprintf(text,sizeof(text),"−%d",cost);
        combat_text(2,text,(SDL_FRect){right.x,right.y,46,right.h},2,over?POINTS_MISSING:POINTS_SPENT,1);
        /* Nothing is left to tell when nothing will be spent. */
        snprintf(text,sizeof(text),tr("reste %d","%d left"),spending.left);
        if(!spending.none)combat_text(0,text,(SDL_FRect){right.x+54,right.y,62,right.h},0,over?POINTS_MISSING:POINTS_LEFT,1);
    }
    draw_end_turn_button(combat_end_turn_rect(),ready);
}

/* The cost at the pointer. Refusals and everything else are in the panel, or
 * here while the interface is hidden. */
static void draw_combat_cost(const ModernCombatPreview* p)
{
    const char* reason=hud_hidden?combat_reason():NULL;
    bool refused=combat_refused();
    if((refused && !reason) || (!refused && p->cost<=0 && p->kind!=1) || (hud_region(mouse_x,mouse_y) && !pad_target_locked()))return;
    char text[800]="";
    if(!refused)snprintf(text,sizeof(text),"%s%d %s",p->count>1?"~":"",p->cost,tactical_text(TC_AP));
    if(hud_hidden && !refused && p->chance>=0)
        snprintf(text+strlen(text),sizeof(text)-strlen(text),"  ·  %s %d%%",game_text(modern_intgame_text(20)),p->chance);
    if(reason)snprintf(text+strlen(text),sizeof(text)-strlen(text),"%s%s",*text?"  ·  ":"",reason);
    SDL_FRect ink=button_text_bounds(0,text),log=fight_log_rect();
    bool slip=world_sheet && slip_sheet;
    float side=slip?15:8,w=fminf(canvas_w-16,ceilf(ink.w)+2*side),h=ceilf(ink.h)+12,x=mouse_x+24,y=mouse_y+22;
    if(pad_target_locked()) {
        SDL_FPoint point=tactical_point(p->location);x=point.x+24;y=point.y+22;
    }
    x=fmaxf(8,fminf(canvas_w-w-8,x));y=fminf((hud_hidden?canvas_h:combat_points_rect().y)-h-6,y);
    if(!hud_hidden && tactical_log_open && x+w>log.x && x<log.x+log.w && y+h>log.y)y=fmaxf(8,log.y-h-8);
    bool over=refused || p->cost>combat_action_points_get();
    tactical_quote_rect=(SDL_FRect){x,y,w,h};
    if(slip){hud_slip(tactical_quote_rect);world_thread(tactical_quote_rect,over?POINTS_MISSING:POINTS_SPENT);}
    else {fill(tactical_quote_rect,(SDL_Color){16,12,9,225});outline(tactical_quote_rect,over?POINTS_MISSING:POINTS_SPENT);}
    combat_text(0,text,(SDL_FRect){x+side,y+4,w-2*side,h-8},1,over?POINTS_MISSING:PANEL_LIGHT,1);
}

/* Everything about the hovered object but its name and gauges. */
static void hover_description(const ModernDetails* detail,const char* separator,char* description,size_t capacity)
{
    size_t used=0;
    description[0]=0;
    for(int i=0;i<detail->count;i++) {
        if(!strcmp(detail->lines[i],detail->title))continue;
        bool gauge=false;
        for(int j=0;j<detail->bar_count;j++)if(detail->bar_lines[j]==i)gauge=true;
        if(gauge)continue;
        int written=snprintf(description+used,capacity-used,"%s%s",used?separator:"",detail->lines[i]);
        if(written<0 || (size_t)written>=capacity-used)break;
        used+=(size_t)written;
    }
}

/* The name stays while a longer description cycles below it: a value such as
 * "89/100" says nothing alone. Short lines share a row before cycling. */
static void draw_panel_text(const ModernDetails* detail,SDL_FRect text,float line_height)
{
    char description[40100];
    int visible=SDL_max(1,(int)(text.h/line_height+0.01f));
    SDL_FRect measure={0,0,text.w,0};
    const char* title=game_text(detail->title);
    int title_rows=text_paragraph(0,line_height,title,measure,0,GOLD,false);
    hover_description(detail,detail->bar_count?"   |   ":"\n",description,sizeof(description));
    int rows=text_paragraph(0,line_height,game_text(description),measure,0,GOLD,false);
    if(title_rows+rows>visible && !detail->bar_count) {
        hover_description(detail,"   |   ",description,sizeof(description));
        rows=text_paragraph(0,line_height,game_text(description),measure,0,GOLD,false);
    }
    if(rows)title_rows=SDL_min(title_rows,SDL_max(1,visible-1));
    if(title_rows)text_paragraph(0,line_height,title,(SDL_FRect){text.x,text.y,text.w,(title_rows+0.01f)*line_height},0,GOLD,false);
    int body=visible-title_rows;
    if(!rows || body<=0)return;
    /* Reset the cycle when a different object is inspected. */
    static char previous[45000];static Uint64 since;
    char inspected[45000];snprintf(inspected,sizeof(inspected),"%s\n%s",detail->title,description);
    if(strcmp(previous,inspected)){SDL_strlcpy(previous,inspected,sizeof(previous));since=SDL_GetTicks();}
    int offset=rows>body?((SDL_GetTicks()-since)/3500)%((rows+body-1)/body)*body:0;
    draw_hover_text(detail,0,line_height,game_text(description),(SDL_FRect){text.x,text.y+title_rows*line_height,text.w,
        (body+0.01f)*line_height},offset,false);
}

static const ModernDetails* combat_panel_details(void)
{
    if(journal || native_panel())return NULL;
    const ModernDetails* details=modern_hover_details();
    if(!details || (hud_region(mouse_x,mouse_y) && !modern_combat_subject() && !hover_hold.object))return NULL;
    return details;
}

/* The native target with its symbols inside. Returns the one under the
 * pointer, -1 for the target itself and -2 for none. */
static int draw_combat_bullseye(const struct ModernHit* hit,SDL_FRect r)
{
    const float places[8][2]={{.20f,.60f},{.80f,.60f},{.32f,.85f},{.68f,.85f},{.20f,.14f},{.80f,.14f},{.50f,.72f},{.50f,.06f}};
    /* A pointer hidden by the controller explains nothing. */
    bool pointing=!modern_gamepad_pointer_parked();
    int hovered=pointing && inside(r,mouse_x,mouse_y)?-1:-2;
    char text[16];snprintf(text,sizeof(text),"%d%%",hit->chance);
    draw_art(582,r,true);
    SDL_FRect figure={r.x+6,r.y+r.h*(hit->count?.14f:.30f),r.w-12,r.h*.40f};
    ellipse(figure.x+figure.w/2,figure.y+figure.h/2,figure.w*.38f,figure.h*.5f,(SDL_Color){0,0,0,190});
    combat_text(2,text,figure,1,(SDL_Color){255,255,255,255},1.1f);
    for(int i=0;i<hit->count && i<8;i++) {
        SDL_FRect cell={r.x+r.w*places[i][0]-16,r.y+r.h*places[i][1]-10,32,20};
        draw_art(hit->penalties[i].icon,cell,true);
        if(pointing && inside(cell,mouse_x,mouse_y))hovered=i;
    }
    return hovered;
}

static void draw_combat_bar(const ModernDetails* details,int index,SDL_FRect r)
{
    int kind=details->bar_kinds[index],line=details->bar_lines[index];
    if(line<0 || line>=details->count)return;
    SDL_Color color=kind==1?(SDL_Color){105,136,244,255}:kind==2?(SDL_Color){124,194,94,255}:(SDL_Color){216,65,53,255};
    const char* value=game_text(details->lines[line]);
    float width=fmaxf(48,fminf(r.w*.45f,ceilf(button_text_bounds(0,value).w)+4));
    SDL_FRect bar={r.x,r.y+(r.h-9)/2,r.w-width-6,9};
    fill(bar,(SDL_Color){35,30,25,255});outline(bar,MUTED);
    fill((SDL_FRect){bar.x+1,bar.y+1,(bar.w-2)*fmaxf(0,fminf(1,details->bar_values[index]/100.f)),7},color);
    combat_text(0,value,(SDL_FRect){r.x+r.w-width,r.y,width,r.h},2,color,1);
}

/* The fixed keys, as the keyboard layout names them. Each is written on its
 * button: holding it lights the button. */
static const char* key_aim_name(int location)
{
    const SDL_Scancode keys[]={SDL_SCANCODE_COMMA,SDL_SCANCODE_PERIOD,SDL_SCANCODE_SLASH};
    return SDL_GetKeyName(SDL_GetKeyFromScancode(keys[location],SDL_KMOD_NONE,false));
}
static void combat_aim_label(int location,char* text,size_t capacity)
{
    const char* names[]={tr("Corps","Body"),tr("Tête","Head"),tr("Bras","Arm"),tr("Jambe","Leg")};
    const char* key=location && !gamepad.active?key_aim_name(location-1):"";
    /* ", (comma)" is explained in the key list; the key is enough here. */
    const char* explained=strstr(key," (");
    int length=explained && explained>key?(int)(explained-key):(int)strlen(key);
    snprintf(text,capacity,"%s%s%.*s%s",names[location],length?" [":"",length,key,length?"]":"");
}
static void draw_combat_aim(const struct ModernHit* hit,SDL_FRect r)
{
    bool ready=combat_input_ready(combat_input_actor());
    float gap=4,room=r.w-3*gap-4*8,ink[4],all=0,x=r.x;
    char text[4][128];
    float size=1;
    combat_aim_rect=r;
    for(int i=0;i<4;i++) {
        combat_aim_label(i,text[i],sizeof(text[i]));
        ink[i]=fmaxf(1,button_text_bounds(0,text[i]).w);all+=ink[i];
    }
    /* As wide as its text, so that all four share the largest size. */
    size=fmaxf(COMBAT_TEXT_LEAST,fminf(size,room/all));
    for(int i=0;i<4;i++) {
        SDL_FRect b={x,r.y+1,8+room*ink[i]/all,r.h-2};x+=b.w+gap;
        bool on=hit->location==i,over=ready && !modern_gamepad_pointer_parked() && inside(b,mouse_x,mouse_y);
        if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){b,COMBAT_AIM_ACTION+i,ready};
        fill(b,on?(SDL_Color){96,38,20,255}:over?(SDL_Color){62,46,28,255}:(SDL_Color){38,29,19,255});
        outline(b,on || over?GOLD:(SDL_Color){110,86,50,255});
        combat_text(0,text[i],(SDL_FRect){b.x+4,b.y+1,b.w-8,b.h-2},1,on?PANEL_LIGHT:over?GOLD:MUTED,size);
    }
}

static void draw_combat_subject(const ModernDetails* details,const char* reason,SDL_FRect r)
{
    const struct ModernHit* hit=&details->hit;
    SDL_FRect frame=combat_points_rect(); /* Explanations stand on it. */
    int hovered=-2;
    if(hit->shown) {
        float side=fminf(r.h,92);
        hovered=draw_combat_bullseye(hit,(SDL_FRect){r.x,r.y+(r.h-side)/2,side,side});
        r.x+=side+10;r.w-=side+10;
    } else if(details->portrait>=0 || details->icon>=0) {
        float h=fminf(r.h,64);SDL_FRect picture={r.x,r.y+(r.h-h)/2,h*.82f,h};
        if(details->portrait>=0)draw_portrait(details->portrait,picture);else draw_art(details->icon,picture,true);
        r.x+=picture.w+10;r.w-=picture.w+10;
    }
    float row=r.h/4,sx,sy;
    char description[sizeof(details->lines)+128]="";
    if(!reason)hover_description(details,"   |   ",description,sizeof(description));
    const char* facts=game_text(description);
    if(reason || (details->bar_count && !strchr(facts,'\n') && button_text_bounds(0,facts).w*COMBAT_TEXT_LEAST<=r.w)) {
        combat_text(0,game_text(details->title),(SDL_FRect){r.x,r.y,r.w,row},0,GOLD,1);
        combat_text(0,reason?reason:facts,(SDL_FRect){r.x,r.y+row,r.w,row},0,reason?POINTS_MISSING:MUTED,1);
    } else {
        /* Items and long descriptions fill their rows and cycle, like everywhere else. */
        float k=fminf(1,row/text_line_height()),rows=details->bar_count?2:4;
        SDL_GetRenderScale(renderer,&sx,&sy);SDL_SetRenderScale(renderer,sx*k,sy*k);
        draw_panel_text(details,(SDL_FRect){r.x/k,r.y/k,r.w/k,rows*row/k},row/k);
        SDL_SetRenderScale(renderer,sx,sy);
    }
    for(int i=0;i<details->bar_count;i++)
        draw_combat_bar(details,i,hit->shown?(SDL_FRect){r.x+i*(r.w/2+4),r.y+2*row,r.w/2-4,row}:(SDL_FRect){r.x,r.y+(2+i)*row,r.w,row});
    if(!hit->shown)return;
    if(hit->aims)draw_combat_aim(hit,(SDL_FRect){r.x,r.y+3*row,r.w,row});
    if(hovered>-2)draw_hit_hint(hit,hovered,frame);
}

/* Whoever the panel returns to when nobody is pointed at. */
static void draw_combat_actor(int64_t actor,const char* status,bool refused,SDL_FRect r)
{
    float h=fminf(r.h,60),x=r.x+h*.76f+12,w=r.w-h*.76f-12;
    char name[1024];object_examine_display(actor,player_get_local_pc_obj(),name,sizeof(name));
    tactical_portrait(actor,(SDL_FRect){r.x,r.y+(r.h-h)/2,h*.76f,h});
    combat_text(0,game_text(name),(SDL_FRect){x,r.y+r.h/2-26,w,25},0,GOLD,1.1f);
    combat_text(0,status,(SDL_FRect){x,r.y+r.h/2+2,w,24},0,refused?POINTS_MISSING:MUTED,1);
}

/* The engine can refuse an order that looked possible: say it here too, but
 * only to the character it was given to. */
static const char* combat_refusal_shown(int64_t actor)
{
    return combat_refusal.actor==actor && *combat_refusal.text && SDL_GetTicks()-combat_refusal.time<4000?combat_refusal.text:NULL;
}

static void draw_combat_painted(const ModernDetails* details,const char* reason,SDL_FRect r);
static void draw_combat_painted_actor(int64_t actor,const char* status,bool refused,SDL_FRect r);
static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content)
{
    SDL_FRect info={content.x,content.y+2,content.w-(world_sheet?0:50),content.h-4}; /* the painted keys lie above the panel */
    const ModernDetails* details=combat_panel_details();
    int64_t subject=modern_combat_subject();if(!subject)subject=hover_hold.object;
    const char* reason=combat_quoted(actor) && (!details || !subject || tactical_preview.target==subject)?combat_reason():NULL;
    if(!reason)reason=combat_refusal_shown(actor);
    hit_hint_visible=false;
    if(world_sheet)draw_combat_row(actor,ready);
    else {
        draw_combat_points(actor,ready);
        draw_combat_toggles(content);
    }
    if(details) {
        if(world_sheet)draw_combat_painted(details,reason,info);
        else draw_combat_subject(details,reason,info);
        /* The signs on the rim of the painted target reach beyond the text. */
        hover_panel_drawn(world_sheet?(SDL_FRect){info.x-11,info.y-4,info.w+11,info.h+9}:info,details->hit.shown);
    } else {
        const char* status=ready?tr("À vous de jouer","Your turn")
            :!combat_player_controls(actor) && player_is_local_pc_obj(critter_pc_leader_get(actor))?tr("Tour du compagnon","Companion turn")
            :tactical_text(combat_player_controls(actor)?TC_BUSY:TC_WAIT);
        if(world_sheet)draw_combat_painted_actor(actor,reason?reason:status,reason!=NULL,info);
        else draw_combat_actor(actor,reason?reason:status,reason!=NULL,info);
    }
}
