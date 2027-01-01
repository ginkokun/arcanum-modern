/* Native character sheet: original grouping, live engine values and controls. */
static int sheet_detail_category=1, sheet_detail_index, sheet_degree=-1;
static int sheet_scheme_page;
static int64_t sheet_scheme_object;

/* The HD sheet includes the resting button faces. The other three panes
 * replace just the skill panel. The engine includes the stock textures. */
static SDL_Texture *sheet_texture,*sheet_panels,*sheet_lens;
static SDL_FRect panel_lens;
/* The pieces of modern_sheet_window.inc. Without them the sheet keeps its former look. */
static SDL_Texture* game_hero_sheet;

static SDL_Texture* panel_texture_load(const char* path,int width,int height,
    const unsigned char* png,size_t size)
{
    SDL_Surface* image=modern_ui_image(path,width,height,png,size);
    if(!image)return NULL;
    SDL_Texture* texture=SDL_CreateTextureFromSurface(renderer,image);
    SDL_DestroySurface(image);
    if(texture)SDL_SetTextureScaleMode(texture,SDL_SCALEMODE_LINEAR);
    return texture;
}

static void sheet_art_release(void)
{
    SDL_DestroyTexture(sheet_texture);sheet_texture=NULL;
    SDL_DestroyTexture(sheet_panels);sheet_panels=NULL;
    SDL_DestroyTexture(sheet_lens);sheet_lens=NULL;
}

static void sheet_art_load(void)
{
    sheet_texture=panel_texture_load("modern-ui/character-sheet.png",1774,887,
        modern_character_sheet_png,modern_character_sheet_png_size);
    sheet_panels=panel_texture_load("modern-ui/character-panels.png",1847,851,
        modern_character_panels_png,modern_character_panels_png_size);
    if(!sheet_texture || !sheet_panels)sheet_art_release();
}

static const char* sheet_race_name(int64_t obj)
{
    /* Dog's campaign internal name, independent of the displayed/custom name.
     * His prototype is shared with another NPC, so it cannot identify him. */
    if(obj_field_int32_get(obj,OBJ_F_TYPE)==OBJ_TYPE_NPC
        && obj_field_int32_get(obj,OBJ_F_NAME)==6636)return tr("Toutou","Good boy");
    return game_text(race_name(stat_level_get(obj,STAT_RACE)));
}

static void sheet_scheme_focus(void)
{
    sheet_scheme_object=modern_charedit_object();sheet_scheme_page=0;
    int current=auto_level_scheme_get(sheet_scheme_object);
    for(int i=0;i<modern_charedit_scheme_count();i++)
        if(modern_charedit_scheme_id(i)==current){sheet_scheme_page=i/8;break;}
}

static SDL_Color sheet_stat_color(int64_t obj,int stat)
{
    /* Match charedit_refresh_stat: innate race/background/class/gender effects
     * do not mark a value as externally modified. Keep the displayed total. */
    int base=stat_base_get(obj,stat);
    int adjusted=effect_adjust_stat_level_no_innate(obj,stat,base);
    if(adjusted>base)return (SDL_Color){124,194,94,255};
    if(adjusted<base)return (SDL_Color){236,128,95,255};
    return drawing_game_window?GAME_GOLD:GOLD;
}

static void sheet_tab(SDL_FRect rect,int action,const char* text,bool active)
{
    button(rect,action,"",-1,active,true);
    button_label(BUTTON_FONT,text,(SDL_FRect){rect.x+8,rect.y+3,rect.w-16,rect.h-6},true,
        menu_control_color(rect,active,true));
}

/* Artwork and hit areas share the original 800 x 400 coordinate system. */
static SDL_FRect sheet_rect(SDL_FRect board,int x,int y,int w,int h)
{
    float s=board.w/800;
    return (SDL_FRect){board.x+x*s,board.y+y*s,w*s,h*s};
}

static SDL_FRect sheet_centered(SDL_FRect board,float cx,float cy,float w,float h)
{
    float s=board.w/800;
    return (SDL_FRect){board.x+(cx-w/2)*s,board.y+(cy-h/2)*s,w*s,h*s};
}

static const SDL_Color SHEET_IVORY={248,243,222,255};
static const SDL_Color SHEET_GOLD={255,220,101,255};

static void sheet_hint(SDL_FRect r,const char* text)
{
    if(inside(r,mouse_x,mouse_y))SDL_strlcpy(button_overflow_hint,text,sizeof(button_overflow_hint));
}

/* The engraved windows cannot grow. Keep numbers intact and expose long
 * localized captions at the user's reading size on hover or controller focus. */
static void sheet_readout(int font,const char* text,SDL_FRect r,bool center,SDL_Color color)
{
    SDL_FRect ink=button_text_bounds(font,text);
    if(ink.w<=0 || ink.h<=0 || r.w<=0 || r.h<=0)return;
    float scale=fminf(1,fminf(r.w/ink.w,r.h/ink.h));
    if(scale<.8f)sheet_hint(r,text);
    if(scale<.72f && !center && ink.h<=r.h) {
        button_label(font,text,r,false,color);
        return;
    }
    text_draw_scaled(font,text,r.x+(center?(r.w-ink.w*scale)/2:0)-ink.x*scale,
        r.y+(r.h-ink.h*scale)/2-ink.y*scale,color,scale);
}

typedef struct SheetDetail {
    int category,index,degree;
} SheetDetail;

// Read-only help uses the original charedit.mes entry as its index.
enum { SHEET_DERIVED_HELP = 5 };

static SheetDetail sheet_preview={-1,0,-1};
static struct {
    int64_t obj;
    int index,points;
    Uint64 started;
    bool displayed;
} sheet_warning;

static void sheet_select_detail(int category,int index)
{
    sheet_warning.obj=0;
    sheet_preview.category=-1;
    sheet_detail_category=category;sheet_detail_index=index;
    sheet_degree=-1;description_scroll=0;
}

/* Keep the description while the pointer travels to the scroll buttons.
 * A preview must never change the discipline or the controller selection. */
static void sheet_hover_detail(SDL_FRect row,int category,int index,int degree)
{
    if(pad_focus_shown() || !inside(row,mouse_x,mouse_y))return;
    if(sheet_preview.category==category && sheet_preview.index==index && sheet_preview.degree==degree)return;
    if(category!=1 || sheet_warning.index!=index)sheet_warning.obj=0;
    sheet_preview=(SheetDetail){category,index,degree};
    description_scroll=0;
}

static SheetDetail sheet_footer_detail(void)
{
    if(sheet_preview.category>=0) {
        if(!pad_focus_shown())return sheet_preview;
        sheet_preview.category=-1;
        description_scroll=0;
    }
    return (SheetDetail){sheet_detail_category,sheet_detail_index,sheet_degree};
}

static void sheet_value(const char* label,int value,SDL_FRect r)
{
    char number[32];snprintf(number,sizeof(number),"%d",value);
    float nw=fminf(r.w*.45f,text_measure(1,number));
    sheet_readout(0,label,(SDL_FRect){r.x,r.y,r.w-nw-12,r.h},false,SHEET_IVORY);
    sheet_readout(1,number,(SDL_FRect){r.x+r.w-nw,r.y,nw,r.h},true,GOLD);
}

static void sheet_region(SDL_FRect r,int action)
{
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,true};
}

static void sheet_surface(SDL_FRect board)
{
    SDL_FRect pane=sheet_rect(board,503,63,235,325);
    if(!sheet_texture) {
        const int panels[]={29,30,31,567};
        draw_art(22,board,false);
        draw_art(panels[sheet_category-1],pane,false);
        return;
    }
    SDL_RenderTexture(renderer,sheet_texture,NULL,&board);
    /* The HD board has three engraved dividers around the attribute columns.
     * Continue the adjacent wood grain under the localized labels. */
    const int dividers[]={254,566,882};
    for(int i=0;i<3;i++) {
        SDL_FRect wood={dividers[i]-11,251,10,328};
        SDL_FRect strip={board.x+board.w*dividers[i]/1774,board.y+board.h*wood.y/887,
            board.w*wood.w/1774,board.h*wood.h/887};
        SDL_RenderTexture(renderer,sheet_texture,&wood,&strip);
    }
    if(sheet_category!=1) {
        const SDL_FRect frames[]={{0,0,615,851},{616,0,615,851},{1232,0,615,851}};
        const SDL_FRect* frame=&frames[sheet_category-2];
        SDL_RenderTexture(renderer,sheet_panels,frame,&pane);
        if(sheet_category==4) {
            /* Pagination replaces the original scrollbar. Extend the black
             * inset and its horizontal trim up to the outer gold frame. */
            /* Keep the same vertical sampling as the surrounding frame. */
            SDL_FRect inset={frame->x+468,frame->y,60,frame->h};
            SDL_FRect track={pane.x+529*pane.w/frame->w,pane.y,inset.w*pane.w/frame->w,pane.h};
            SDL_Rect clip={(int)pane.x,(int)(pane.y+140*pane.h/frame->h),(int)pane.w,(int)(692*pane.h/frame->h)};
            SDL_Rect saved;
            bool clipped=SDL_RenderClipEnabled(renderer);
            SDL_GetRenderClipRect(renderer,&saved);
            if(!clipped || SDL_GetRectIntersection(&saved,&clip,&clip)) {
                SDL_SetRenderClipRect(renderer,&clip);
                SDL_RenderTexture(renderer,sheet_panels,&inset,&track);
                SDL_SetRenderClipRect(renderer,clipped?&saved:NULL);
            }
        }
    }
}

static void sheet_face(SDL_FRect r,int action,bool available,bool selected)
{
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,available};
    bool hover=available && inside(r,mouse_x,mouse_y);
    if(available && !hover && !selected)return;
    bool pressed=hover && pressed_action==action;
    SDL_Color tint=!available?(SDL_Color){0,0,0,145}:pressed?(SDL_Color){0,0,0,85}
        :(SDL_Color){255,215,100,hover?66:34};
    if(action==654 || action==640 || action==641) {
        fill(r,tint);
        return;
    }
    float cx=r.x+r.w/2,cy=r.y+r.h/2,radius=fminf(r.w,r.h)*.49f;
    ellipse(cx,cy,radius,radius,tint);
    if(selected || hover) {
        SDL_FPoint rim[49];
        for(int i=0;i<=48;i++) {
            float angle=i*6.2831853f/48;
            rim[i]=(SDL_FPoint){cx+cosf(angle)*radius,cy+sinf(angle)*radius};
        }
        SDL_SetRenderDrawColor(renderer,255,221,113,255);
        SDL_RenderLines(renderer,rim,49);
    }
}

static void sheet_adjust_button(SDL_FRect r,int action,int art,bool enabled)
{
    tig_art_id_t id;
    bool skill_or_stat=(action>=600 && action<608) || (action>=620 && action<640);
    if(sheet_texture && (!skill_or_stat || tig_art_interface_id_create(art,0,0,0,&id)!=TIG_OK || !art_get(id)))
        sheet_face(r,action,enabled,false);
    else top_bar_native_button(r,action,art,true,enabled);
}

static void sheet_icon(SDL_FRect r,int action,int number,const char* label,bool selected)
{
    // Use native button frames for the header tabs and skill groups.
    // Keep the painted face if the corresponding interface art is missing.
    bool native_button=(action>=651 && action<=654) || (action>=684 && action<=687);
    tig_art_id_t id;
    bool native=(!sheet_texture || native_button) && number>=0
        && tig_art_interface_id_create(number,0,0,0,&id)==TIG_OK && art_get(id);
    if(sheet_texture && !native) {
        // Use the original discipline and college glyphs inside the HD bezels.
        if(action>=660 && action<676 && number>=0)draw_art(number,r,true);
        sheet_face(r,action,true,selected);
        sheet_hint(r,label);
        return;
    }
    if(!native) {
        sheet_tab(r,action,label,selected);
        return;
    }
    if(selected && !inside(r,mouse_x,mouse_y)) {
        tig_art_id_t highlight=tig_art_id_frame_inc(tig_art_id_frame_inc(id));
        if(draw_art_id(highlight,r,true)!=ART_DRAW_SUBMITTED)draw_art_id(id,r,true);
        sheet_region(r,action);
    } else top_bar_native_button(r,action,number,true,true);
    sheet_hint(r,label);
}

/* Only the glass inside the brass rim looks onto the world. Sample the
 * inspected character's surroundings before the HUD is composited. */
static bool sheet_draw_glass(int64_t obj,SDL_FRect glass)
{
    enum { diameter=178 };
    TigRect actor;
    object_get_rect(obj,0,&actor);
    TigVideoBuffer* world=intgame_pc_lens_source();
    if(!world || actor.width<=0 || actor.height<=0)return false;
    if(!sheet_lens) {
        sheet_lens=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_STREAMING,diameter,diameter);
        if(!sheet_lens)return false;
        SDL_SetTextureBlendMode(sheet_lens,SDL_BLENDMODE_BLEND);
        SDL_SetTextureScaleMode(sheet_lens,SDL_SCALEMODE_LINEAR);
    }
    if(tig_video_buffer_lock(world)!=TIG_OK)return false;
    TigVideoBufferData data;
    void* pixels;
    int pitch;
    bool ready=tig_video_buffer_data(world,&data)==TIG_OK && data.pixels && data.bpp==32
        && data.width>=diameter && data.height>=diameter
        && SDL_LockTexture(sheet_lens,NULL,&pixels,&pitch);
    if(ready) {
        int left=SDL_clamp(actor.x+(actor.width-diameter)/2,0,data.width-diameter);
        int top=SDL_clamp(actor.y+(actor.height-diameter)/2,0,data.height-diameter);
        for(int y=0;y<diameter;y++) {
            const Uint32* src=(const Uint32*)((const Uint8*)data.pixels+(top+y)*data.pitch)+left;
            Uint32* dst=(Uint32*)((Uint8*)pixels+y*pitch);
            int dy=2*y+1-diameter;
            for(int x=0;x<diameter;x++) {
                int dx=2*x+1-diameter;
                int coverage=diameter*diameter-dx*dx-dy*dy;
                Uint32 alpha=SDL_clamp(coverage*255/(4*diameter),0,255);
                dst[x]=(src[x]&0xFFFFFF)|(alpha<<24);
            }
        }
        SDL_UnlockTexture(sheet_lens);
    }
    tig_video_buffer_unlock(world);
    return ready && SDL_RenderTexture(renderer,sheet_lens,NULL,&glass);
}

static bool sheet_draw_lens(int64_t obj,SDL_FRect board)
{
    /* Both in-game panels use this lens. Include the brass rim even when
     * the live view is unavailable and the actor sprite is drawn instead. */
    panel_lens=sheet_centered(board,56,53,96,96);
    return sheet_draw_glass(obj,sheet_centered(board,56,53,88,88));
}

static bool sheet_face_switches(void);
/* A click on the face shows the next member of the party, or changes the face. */
static void sheet_portrait_controls(int64_t obj,SDL_FRect portrait,bool playing)
{
    bool switches=playing && sheet_face_switches();
    if(switches) {
        sheet_region(portrait,2420);
        sheet_hint(portrait,tr("Personnage suivant (Tab)","Next character (Tab)"));
        if(inside(portrait,mouse_x,mouse_y))outline(portrait,SHEET_GOLD);
    }
    if(playing && obj==player_get_local_pc_obj() && !tig_net_is_active()) {
        SDL_FRect change=portrait;
        if(switches) {
            change=(SDL_FRect){portrait.x+portrait.w-24,portrait.y+portrait.h-24,24,24};
            button(change,3000,"",-1,false,true);
            for(int i=0;i<3;i++)fill((SDL_FRect){change.x+6+i*5,change.y+13,3,3},GOLD);
        } else sheet_region(change,3000);
        sheet_hint(change,tr("Changer de portrait","Change portrait"));
    }
}

/* Level, points to spend, experience; race, gender, age. */
static void sheet_identity_line(int64_t obj,int i,char* line,size_t size)
{
    const int fields[]={1,0,2,4,5,6};
    char number[32];
    const char* value=number;
    switch(fields[i]) {
    case 0:snprintf(number,sizeof(number),"%d",stat_level_get(obj,STAT_UNSPENT_POINTS));break;
    case 1:snprintf(number,sizeof(number),"%d",stat_level_get(obj,STAT_LEVEL));break;
    case 2:snprintf(number,sizeof(number),"%d",level_experience_points_to_next_level(obj));break;
    case 4:value=sheet_race_name(obj);break;
    case 5:value=game_text(gender_name(stat_level_get(obj,STAT_GENDER)));break;
    case 6:snprintf(number,sizeof(number),"%d",stat_level_get(obj,STAT_AGE));break;
    }
    snprintf(line,size,"%s : %s",character_text(fields[i]),value);
}

static void sheet_identity(int64_t obj,SDL_FRect board,bool playing)
{
    tig_art_id_t actor=obj_field_int32_get(obj,OBJ_F_CURRENT_AID);
    if((!playing || !sheet_draw_lens(obj,board)) && tig_art_type(actor)==TIG_ART_TYPE_CRITTER) {
        actor=tig_art_id_frame_set(tig_art_id_rotation_set(actor,4),0);
        draw_art_id(actor,sheet_rect(board,26,12,61,78),true);
    }
    SDL_FRect portrait=sheet_rect(board,140,17,68,68);
    draw_portrait(portrait_get(obj),portrait);
    sheet_portrait_controls(obj,portrait,playing);
    char name[MAX_STRING];sub_57CD60(player_get_local_pc_obj(),obj,name);
    sheet_readout(3,game_text(name),sheet_rect(board,214,13,239,20),false,SHEET_GOLD);
    for(int i=0;i<6;i++) {
        char line[512];
        sheet_identity_line(obj,i,line,sizeof(line));
        sheet_readout(2,line,sheet_rect(board,i<3?214:340,35+18*(i%3),i<3?122:116,17),false,
            i==1 && stat_level_get(obj,STAT_UNSPENT_POINTS)>0?SHEET_GOLD:SHEET_IVORY);
    }
}

static void sheet_gauges(int64_t obj,SDL_FRect board)
{
    int alignment=stat_level_get(obj,STAT_ALIGNMENT)/10;
    tig_art_id_t id;
    TigArtFrameData fd;
    if(tig_art_interface_id_create(254,SDL_clamp(alignment/10+10,0,20),0,0,&id)==TIG_OK
        && tig_art_frame_data(id,&fd)==TIG_OK)
        draw_art_id(id,sheet_rect(board,56-fd.hot_x,181-fd.hot_y,fd.width,fd.height),false);
    char number[32];snprintf(number,sizeof(number),"%d",alignment);
    sheet_readout(1,number,sheet_rect(board,43,201,28,13),true,SHEET_IVORY);
    sheet_hint(sheet_rect(board,7,132,98,98),game_text(stat_name(STAT_ALIGNMENT)));
    int value=stat_level_get(obj,STAT_MAGICK_TECH_APTITUDE);
    if(sheet_texture) {
        /* Align the scale with the marker, using blank parchment from the plate. */
        const SDL_FRect paper={1690,304,38,25};
        for(int tick=-3;tick<=3;tick++) {
            SDL_FRect band=sheet_rect(board,759,217+tick*32,19,15);
            SDL_RenderTexture(renderer,sheet_texture,&paper,&band);
            snprintf(number,sizeof(number),"%d",abs(tick)*25);
            sheet_readout(0,number,sheet_rect(board,761,219+tick*32,13,10),true,INK);
        }
    }
    draw_art(255,sheet_rect(board,775,221-SDL_clamp(value,-100,100)*128/100,14,6),false);
    for(int i=0;i<2;i++) {
        snprintf(number,sizeof(number),"%d",SDL_max(0,i?-value:value));
        SDL_FRect window_rect=sheet_rect(board,756,i?368:69,28,13);
        if(sheet_texture)fill(window_rect,(SDL_Color){6,5,4,220});
        sheet_readout(1,number,window_rect,true,SHEET_IVORY);
        sheet_hint(sheet_rect(board,750,65+i*160,40,160),character_text(i?133:134));
    }
}

/* The two symbols in the HD texture sit to the right of their dials.
 * Sample only the black dial face so the brass and the buttons stay put. */
static SDL_FRect sheet_vital_face(SDL_FRect board,int index)
{
    const float cx=446.75f,cy=index?223.75f:153.5f,radius=17.5f;
    enum { segments=32 };
    SDL_Vertex face[segments+2];
    int indices[segments*3];
    for(int i=0;i<=segments+1;i++) {
        float angle=i*6.2831853f/segments;
        float dx=i?radius*cosf(angle):0,dy=i?radius*sinf(angle):0;
        face[i]=(SDL_Vertex){
            {board.x+(cx+dx)*board.w/800,board.y+(cy+dy)*board.h/400},
            {1,1,1,1},{(448.5f+dx)/800,(cy+dy)/400}
        };
        if(i<segments){indices[3*i]=0;indices[3*i+1]=i+1;indices[3*i+2]=i+2;}
    }
    SDL_RenderGeometry(renderer,sheet_texture,face,segments+2,indices,segments*3);
    return sheet_centered(board,cx,cy,36,21);
}

static void sheet_stat_label(SDL_FRect board,int x,int y,int stat,const char* name)
{
    // Cover the lettering baked into the board without touching the minus control.
    SDL_FRect plate=sheet_rect(board,x-50,y-7,47,33);
    fill(plate,(SDL_Color){17,11,7,255});
    outline(plate,MUTED);
    const char* label=stat_short_name(stat);
    sheet_readout(3,label && *label?game_text(label):name,
        sheet_rect(board,x-47,y-4,41,27),true,SHEET_IVORY);
}

static void sheet_stat_control(int64_t obj,int index,SDL_FRect board)
{
    int value;const char *name,*description;
    sheet_item(obj,0,index,&name,&description,&value);
    bool vital=index<2;
    int x=vital?409:index<6?170:sheet_texture?312:313;
    int y=vital?144+70*index:117+40*((index-2)%4);
    int gap=vital?(sheet_texture?57:56):(sheet_texture?55:54);
    SDL_FRect row=sheet_rect(board,vital?x:x-51,y-8,vital?gap+19:124,35);
    if(!vital) {
        sheet_stat_label(board,x,y,sheet_stats[index],name);
        sheet_region(sheet_rect(board,x-51,y-8,51,35),690+index);
    }
    sheet_region(sheet_rect(board,x+19,y-8,gap-19,35),690+index);
    sheet_hover_detail(row,0,index,-1);
    char number[32];snprintf(number,sizeof(number),"%d",value);
    SDL_Color color=vital?SHEET_IVORY:sheet_stat_color(obj,sheet_stats[index]);
    SDL_FRect readout=vital && sheet_texture?sheet_vital_face(board,index)
        :sheet_rect(board,x+19,y-1,gap-19,21);
    sheet_readout(2,number,readout,true,color);
    bool editable=modern_charedit_editable();
    sheet_adjust_button(sheet_rect(board,x,y,19,19),620+index*2,23,editable);
    sheet_adjust_button(sheet_rect(board,x+gap,y,19,19),621+index*2,24,
        editable && stat_level_get(obj,STAT_UNSPENT_POINTS)>0);
}

static void sheet_derived(int64_t obj,SDL_FRect board)
{
    const int stats[]={STAT_CARRY_WEIGHT,STAT_DAMAGE_BONUS,STAT_AC_ADJUSTMENT,STAT_SPEED,
        STAT_HEAL_RATE,STAT_POISON_RECOVERY,STAT_REACTION_MODIFIER,STAT_MAX_FOLLOWERS};
    const int resist[]={RESISTANCE_TYPE_NORMAL,RESISTANCE_TYPE_MAGIC,RESISTANCE_TYPE_FIRE,
        RESISTANCE_TYPE_POISON,RESISTANCE_TYPE_ELECTRICAL};
    SDL_FRect derived=sheet_rect(board,42,283,259,18);
    SDL_FRect resistance=sheet_rect(board,317,283,136,18);
    sheet_readout(2,character_text(7),derived,true,SHEET_IVORY);
    sheet_readout(2,character_text(8),resistance,true,SHEET_IVORY);
    sheet_hover_detail(derived,SHEET_DERIVED_HELP,117,-1);
    sheet_hover_detail(resistance,SHEET_DERIVED_HELP,126,-1);
    for(int i=0;i<8;i++) {
        SDL_FRect row=sheet_rect(board,i<4?42:168,306+(i%4)*19,i<4?115:135,17);
        sheet_value(game_text(stat_name(stats[i])),stat_level_get(obj,stats[i]),row);
        sheet_hover_detail(row,SHEET_DERIVED_HELP,118+i,-1);
    }
    for(int i=0;i<5;i++) {
        SDL_FRect row=sheet_rect(board,320,302+i*16,131,15);
        sheet_value(character_text(12+i),object_get_resistance(obj,resist[i],true),row);
        sheet_hover_detail(row,SHEET_DERIVED_HELP,127+i,-1);
    }
}

static void sheet_schemes(int64_t obj,SDL_FRect board)
{
    if(sheet_scheme_object!=obj)sheet_scheme_focus();
    sheet_hover_detail(sheet_rect(board,510,70,220,310),4,0,-1);
    int count=modern_charedit_scheme_count(),pages=SDL_max(1,(count+7)/8);
    if(sheet_scheme_page>=pages)sheet_scheme_page=pages-1;
    int current=auto_level_scheme_get(obj);
    const char* name=auto_level_scheme_name(current);
    sheet_readout(1,name?game_text(name):"",sheet_rect(board,531,81,178,22),true,SHEET_GOLD);
    /* The list frame is slightly to the right of the title plate. Use its
     * inset for both the selectable rows and the pagination controls. */
    const int list_x=518,list_width=209;
    bool editable=modern_charedit_scheme_editable();
    for(int row=0;row<8 && sheet_scheme_page*8+row<count;row++) {
        int id=modern_charedit_scheme_id(sheet_scheme_page*8+row);
        SDL_FRect r=sheet_rect(board,list_x,123+row*27,list_width,27);
        if(editable)sheet_region(r,660+row);
        if(id==current || (editable && inside(r,mouse_x,mouse_y)))fill(r,(SDL_Color){95,65,21,140});
        button_label(BUTTON_FONT,game_text(auto_level_scheme_name(id)),
            (SDL_FRect){r.x+6,r.y+1,r.w-12,r.h-2},true,id==current?SHEET_GOLD:SHEET_IVORY);
    }
    SDL_FRect footer=sheet_rect(board,list_x,344,list_width,29);
    SDL_FRect prev=sheet_rect(board,list_x+1,344,37,29),next=prev;
    next.x=footer.x+footer.w-(prev.x-footer.x)-prev.w;
    menu_button(prev,655,"<",sheet_scheme_page>0);
    menu_button(next,656,">",sheet_scheme_page+1<pages);
    char page[32];snprintf(page,sizeof(page),"%d / %d",sheet_scheme_page+1,pages);
    sheet_readout(1,page,footer,true,SHEET_IVORY);
}

static SkillProgress sheet_progress(int64_t obj,int index)
{
    int skill=sheet_skills[index];
    if(index>=BASIC_SKILL_COUNT)skill+=BASIC_SKILL_COUNT;
    return skill_progress(obj,skill);
}

static bool sheet_needs_warning(int64_t obj,SkillProgress p)
{
    return p.required && !p.gain && stat_level_get(obj,p.stat)>=p.required
        && stat_level_get(obj,STAT_UNSPENT_POINTS)>0;
}

static bool sheet_warning_active(int64_t obj,int index,SkillProgress p)
{
    return sheet_warning.obj==obj && sheet_warning.index==index && sheet_warning.points==p.points
        && SDL_GetTicks()-sheet_warning.started<8000 && sheet_needs_warning(obj,p);
}

static void sheet_adjust_selected(int category,int index,int direction)
{
    message_text[0]=0;
    if(category==1 && direction>0 && modern_charedit_editable()) {
        int64_t obj=modern_charedit_object();
        SkillProgress p=sheet_progress(obj,index);
        bool confirm=sheet_warning.displayed && sheet_warning_active(obj,index,p);
        sheet_select_detail(category,index);
        if(!confirm && sheet_needs_warning(obj,p)) {
            sheet_warning.obj=obj;
            sheet_warning.index=index;
            sheet_warning.points=p.points;
            sheet_warning.started=SDL_GetTicks();
            sheet_warning.displayed=false;
            return;
        }
    } else sheet_select_detail(category,index);
    modern_charedit_adjust(category,index,direction);
}

static void sheet_skill_detail(int64_t obj,int index,const char* label,const char* description,char* detail,size_t size)
{
    SkillProgress p=sheet_progress(obj,index);
    char summary[512],next[512]="";
    snprintf(summary,sizeof(summary),tr("Points investis %d/5 · Rang %d/20 · Modificateur %+d",
        "Points spent %d/5 · Rank %d/20 · Modifier %+d"),p.points,p.rank,p.modifier);
    if(p.required) {
        snprintf(next,sizeof(next),tr("Point suivant · %s %d minimum · Gain %+d",
            "Next point · Requires %s %d · Gain %+d"),game_text(stat_name(p.stat)),p.required,p.gain);
    }
    const char* warning="";
    if(sheet_warning_active(obj,index,p)) {
        warning=tr("Aucun gain immédiat. Répétez l’action pour dépenser le point.",
            "No immediate gain. Repeat the action to spend the point.");
        sheet_warning.displayed=true;
    } else sheet_warning.obj=0;
    snprintf(detail,size,"%s%s%s\n%s\n%s%s%s",warning,*warning?"\n":"",label,summary,next,*next?"\n":"",description);
}

/* What a skill, a degree or a spell asks of the hero: red while it is not there. */
static SDL_Color sheet_requirement_text(int64_t obj,int stat,int minimum,char* text,size_t size)
{
    const char* name=stat_short_name(stat);
    snprintf(text,size,"%s %d",game_text(name && *name?name:stat_name(stat)),minimum);
    return stat_level_get(obj,stat)<minimum?(SDL_Color){255,137,108,255}:SHEET_GOLD;
}

static void sheet_requirement(int64_t obj,int stat,int minimum,SDL_FRect rect)
{
    char text[128];
    SDL_Color color=sheet_requirement_text(obj,stat,minimum,text,sizeof(text));
    sheet_readout(0,text,rect,true,color);
}

static void sheet_skills_panel(int64_t obj,SDL_FRect board)
{
    const int group_x[]={524,578,632,687};
    const float group_center[]={540,594.5f,648.5f,702};
    const int group_width[]={32,33,34,32};
    for(int i=0;i<4;i++) {
        SDL_FRect icon=sheet_texture?sheet_centered(board,group_center[i],95.5f,group_width[i],32)
            :sheet_rect(board,group_x[i],80,32,32);
        sheet_icon(icon,684+i,302+i,character_text(135+i),sheet_page==i);
    }

    tig_art_id_t id;
    ArtTexture* tube=tig_art_interface_id_create(623,0,0,0,&id)==TIG_OK?art_get(id):NULL;
    bool editable=modern_charedit_editable();
    for(int row=0;row<4;row++) {
        int index=sheet_page*4+row,value;const char *label,*description;
        sheet_item(obj,1,index,&label,&description,&value);
        int skill=sheet_skills[index];
        int training=index<12?basic_skill_training_get(obj,skill):tech_skill_training_get(obj,skill);
        SkillProgress progress=sheet_progress(obj,index);
        int effective=progress.rank;
        int y=126+66*row;
        SDL_FRect r=sheet_rect(board,515,y,213,56);
        sheet_region(r,660+row);
        if(sheet_texture)fill(sheet_rect(board,516,y+1,211,19),(SDL_Color){5,4,2,158});
        sheet_hover_detail(r,1,index,-1);
        bool active=gamepad.active && sheet_detail_category==1 && sheet_detail_index==index;
        if (active || inside(r, mouse_x, mouse_y)) fill(r, (SDL_Color) { 255, 190, 90, active ? 52 : 30 });
        char caption[512];snprintf(caption,sizeof(caption),"%s%s%s",label,training?" · ":"",training?game_text(training_name(training)):"");
        sheet_readout(2,caption,sheet_rect(board,520,y+2,progress.required?119:166,18),false,active?SHEET_GOLD:SHEET_IVORY);
        if(progress.required)sheet_requirement(obj,progress.stat,progress.required,sheet_rect(board,641,y+2,45,18));
        snprintf(caption,sizeof(caption),"%d / 5",value);
        sheet_readout(0,caption,sheet_rect(board,688,y+2,36,18),true,SHEET_IVORY);
        if(tube) {
            SDL_FRect bar=sheet_rect(board,562,y+(sheet_texture?26:24),tube->width,sheet_texture?21:tube->height);
            int level=SDL_clamp(effective,0,20);
            if(level) {
                SDL_FRect src={0,0,tube->width*level/20.f,(float)tube->height};
                SDL_FRect dst=bar;
                dst.w=bar.w*level/20;
                SDL_RenderTexture(renderer,tube->texture,&src,&dst);
            }
            // Each purchased point normally spans four effective skill levels.
            for(int tick=1;tick<20;tick++) {
                float x=bar.x+bar.w*tick/20;
                fill((SDL_FRect){x-1,bar.y,2,bar.h},tick%4?(SDL_Color){9,6,3,200}:MUTED);
            }
        }
        sheet_adjust_button(sheet_rect(board,521,y+21,29,30),600+row*2,625,editable);
        sheet_adjust_button(sheet_rect(board,695,y+21,29,30),601+row*2,624,
            editable && progress.required && stat_level_get(obj,STAT_UNSPENT_POINTS)>0);
    }
}

/* Centers relative to the HD pane. Its staggered rows have uneven spacing. */
static const float tech_center[]={22.75f,49,76.5f,103.5f,131.25f,157.5f,186.25f,213};
static const float college_center[]={24.5f,49.5f,74.5f,99.5f,124.5f,149.25f,173.75f,198.5f,
    36,61.25f,86.25f,111.25f,135.5f,160.75f,186,210.75f};

static void sheet_degrees(int64_t obj,SDL_FRect board)
{
    bool tech=sheet_category==2;
    const int tech_x[]={8,34,61,88,116,142,171,198};
    const int college_x[]={13,38,63,88,113,138,162,187,25,50,75,100,124,149,174,199};
    for(int i=0;i<(tech?8:16);i++) {
        SDL_FRect icon;
        if(sheet_texture) {
            float cx=tech?tech_center[i]:college_center[i];
            float cy=tech?(i%2?43.75f:21.5f):(i<8?25.75f:51.25f);
            float side=tech?30.f:23.f;
            icon=sheet_centered(board,503+cx,63+cy,side,side);
        } else {
            int side=tech?32:24;
            icon=sheet_rect(board,503+(tech?tech_x[i]:college_x[i]),63+(tech?(i%2?29:7):(i<8?15:40)),side,side);
        }
        sheet_hover_detail(icon,sheet_category,i,-1);
        sheet_icon(icon,660+i,tech?306+i:spell_college_small_icon(i),
            game_text(tech?tech_discipline_name_get(i):spell_college_name(i)),sheet_selected==i);
    }
    int rows=tech?7:5,value;
    const char *label,*description;
    sheet_item(obj,sheet_category,sheet_selected,&label,&description,&value);
    char caption[512];snprintf(caption,sizeof(caption),"%s   %d / %d",label,value,rows);
    if(!tech && !sheet_texture)fill(sheet_rect(board,510,130,220,27),(SDL_Color){9,8,7,210});
    sheet_hover_detail(sheet_rect(board,517,130,209,27),sheet_category,sheet_selected,-1);
    sheet_readout(2,caption,sheet_rect(board,541,130,157,27),true,SHEET_GOLD);
    bool editable=modern_charedit_editable();
    sheet_adjust_button(sheet_rect(board,517,130,24,24),640,648,editable && value>0);
    sheet_adjust_button(sheet_rect(board,702,130,24,24),641,647,
        editable && stat_level_get(obj,STAT_UNSPENT_POINTS)>0 && value<rows);
    for(int i=0;i<rows;i++) {
        int y=159+i*(tech?33:45),height=tech?31:43;
        SDL_FRect r=sheet_rect(board,510,y,220,height);
        sheet_hover_detail(r,sheet_category,sheet_selected,i);
        bool selected=gamepad.active && sheet_detail_category==sheet_category && sheet_degree==i;
        sheet_region(r,676+i);
        bool hover = inside(r, mouse_x, mouse_y);
        fill(r, selected ? (SDL_Color) { 92, 58, 20, 225 } : hover ? (SDL_Color) { 52, 35, 16, 200 }
                                                                   : (SDL_Color) { 8, 8, 7, 160 });
        const char* title=game_text(tech?schematic_ui_learned_schematic_product_name(sheet_selected,i+1):spell_name(sheet_selected*5+i));
        SDL_Color color=i<value?SHEET_GOLD:SHEET_IVORY;
        if(tech) {
            char rank[12];snprintf(rank,sizeof(rank),"%d",i+1);
            sheet_readout(2,rank,sheet_rect(board,511,y,28,height),true,color);
        } else draw_art(spell_icon(sheet_selected*5+i),sheet_rect(board,512,y+6,30,30),true);
        bool components=tech && r.h>=2*text_size()+6;
        SDL_FRect title_rect=sheet_rect(board,546,y+1,180,height-2);
        if(components) {
            char item1[2048]={0},item2[2048]={0},items[8192];
            schematic_ui_learned_schematic_component_names(sheet_selected,i+1,item1,item2);
            snprintf(items,sizeof(items),"%s + %s",game_text(item1),game_text(item2));
            title_rect.h/=2;
            button_label(0,items,(SDL_FRect){title_rect.x,title_rect.y+title_rect.h,title_rect.w,title_rect.h},false,MENU_IVORY);
        }
        if(tech) {
            title_rect.w-=46*board.w/800;
            sheet_requirement(obj,STAT_INTELLIGENCE,tech_degree_min_intelligence_get(i+1),
                sheet_rect(board,681,y+1,45,components?14:height-2));
        } else {
            int spell=sheet_selected*5+i;
            int stats[]={STAT_WILLPOWER,STAT_INTELLIGENCE,STAT_LEVEL};
            int minimum[]={spell_min_willpower(spell),spell_min_intelligence(spell),spell_min_level(spell)};
            int x=546;
            title_rect.h/=2;
            for(int j=0;j<3;j++)if(minimum[j]>0) {
                sheet_requirement(obj,stats[j],minimum[j],sheet_rect(board,x,y+22,58,18));
                x+=60;
            }
        }
        sheet_readout(0,title,title_rect,false,color);
    }
}

/* What the lower field says of the chosen attribute, skill, discipline or college. */
static void sheet_detail_text(int64_t obj,SheetDetail shown,char* detail,size_t size)
{
    const char *label,*description;int value;
    sheet_item(obj,shown.category,shown.index,&label,&description,&value);
    if(shown.degree>=0 && shown.category==2) {
        label=game_text(schematic_ui_learned_schematic_product_name(shown.index,shown.degree+1));
        description=game_text(tech_degree_description_get(shown.degree+1,shown.index));
    } else if(shown.degree>=0 && shown.category==3) {
        label=game_text(spell_name(shown.index*5+shown.degree));
        description=game_text(spell_description(shown.index*5+shown.degree));
    }
    if(shown.category==0)SDL_strlcpy(detail,description,size);
    else if(shown.category==1)sheet_skill_detail(obj,shown.index,label,description,detail,size);
    else if(shown.category==2 && shown.degree>=0) {
        char item1[2048]={0},item2[2048]={0};
        schematic_ui_learned_schematic_component_names(shown.index,shown.degree+1,item1,item2);
        snprintf(detail,size,"%s\n%s + %s\n%s",label,game_text(item1),game_text(item2),description);
    } else snprintf(detail,size,"%s\n%s",label,description);
}

static void draw_sheet_window(int64_t obj,bool playing);
static SDL_FRect sheet_hint_anchor(void);
static void draw_sheet_board(int64_t obj,bool playing);
static void draw_character_sheet(void)
{
    bool playing=play_sheet();
    int64_t obj=playing?modern_charedit_object():player_get_local_pc_obj();
    if(!obj)return;
    portrait_editor_poll();
    if(portrait_editor.active){
        if(portrait_editor_target_valid()){draw_portrait_editor();return;}
        portrait_editor_close();
    }
    if(sheet_category<1 || sheet_category>4)sheet_category=1;
    if(game_hero_sheet)draw_sheet_window(obj,playing);
    else draw_sheet_board(obj,playing);
    if(*button_overflow_hint && text_measure(0,button_overflow_hint)<500) {
        SDL_FRect anchor=game_hero_sheet?sheet_hint_anchor():(SDL_FRect){mouse_x,mouse_y-20,1,44};
        hud_control_hint(button_overflow_hint,anchor,anchor.x,540);
        button_overflow_hint[0]=0;
    }
}

static void draw_sheet_board(int64_t obj,bool playing)
{
    /* Leave room for messages without moving the controls while spending points. */
    float scale=fminf((canvas_w-44)/800,(canvas_h-240)/400);
    scale=fminf(scale,gamepad.active?1.5f:1.5f+.003f*SDL_max(0,text_scale-100));
    const bool feedback=*message_text && SDL_GetTicks()-message_time<12000;
    float width=800*scale,height=400*scale;
    SDL_FRect board={(canvas_w-width)/2,(canvas_h-height-166)/2,width,height};
    if(board.y<55)board.y=55;
    SDL_FRect frame_rect={board.x-10,board.y-10,width+20,height+186};
    hud_panel(frame_rect);
    sheet_surface(board);
    sheet_identity(obj,board,playing);
    sheet_gauges(obj,board);
    for(int i=0;i<10;i++)sheet_stat_control(obj,i,board);
    sheet_derived(obj,board);
    const SDL_FPoint centers[]={{547.25f,30.5f},{615.25f,30.5f},{684,31.25f}};
    for(int i=0;i<3;i++) {
        SDL_FRect icon=sheet_texture?sheet_centered(board,centers[i].x,centers[i].y,39,39)
            :sheet_rect(board,527+i*68,11,39,39);
        sheet_icon(icon,651+i,34+i,character_text(132+i),sheet_category==i+1);
    }
    sheet_icon(sheet_rect(board,754,21,32,32),654,568,character_text(140),sheet_category==4);
    if(sheet_category==1)sheet_skills_panel(obj,board);
    else if(sheet_category==4)sheet_schemes(obj,board);
    else sheet_degrees(obj,board);

    float fy=board.y+height+10;
    SDL_FRect footer={board.x,fy,width-214,152};
    SheetDetail shown=sheet_footer_detail();
    if(shown.category==SHEET_DERIVED_HELP) {
        description_panel(game_text(modern_charedit_text(shown.index)),footer);
    } else if(sheet_category==4 && shown.category!=0) {
        description_scroll=description_max=0;
        const char* scheme=auto_level_scheme_name(auto_level_scheme_get(obj));
        button_label(2,character_text(140),(SDL_FRect){footer.x+20,fy+17,footer.w-40,40},false,SHEET_GOLD);
        button_label(1,scheme?game_text(scheme):"",(SDL_FRect){footer.x+20,fy+60,footer.w-40,52},false,SHEET_IVORY);
    } else {
        char detail[8192];
        sheet_detail_text(obj,shown,detail,sizeof(detail));
        description_panel(detail,footer);
    }
    if(feedback) {
        SDL_FRect notice={board.x,gamepad.active?frame_rect.y+frame_rect.h+4:board.y-54,width,44};
        hud_panel(notice);
        button_label(1,message_text,(SDL_FRect){notice.x+16,notice.y+4,width-32,36},true,SHEET_GOLD);
    }
    float bx=board.x+width-201;
    if(!playing)menu_button((SDL_FRect){bx,fy+18,198,54},501,menu_text(7002),true);
    menu_button((SDL_FRect){bx,fy+(playing?49:80),198,54},playing?720:500,menu_text(playing?260:7003),true);
}
