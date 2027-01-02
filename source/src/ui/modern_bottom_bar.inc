/* ImageGen material only: all icons, counters, liquid and actions are live.
 * The source contains eleven recesses. Omit one central 91 px strip when
 * loading to retain exactly ten slots without stretching the brasswork. */
static SDL_Texture* bottom_bar_texture;
static SDL_Texture* bottom_bar_liquid[2];
#define BOTTOM_BAR_WIDTH 980.0f
#define BOTTOM_BAR_SOURCE_WIDTH 2080.0f
#define BOTTOM_BAR_SOURCE_HEIGHT 436.0f

static void bottom_bar_load(void)
{
    SDL_Surface* source=SDL_LoadPNG("modern-ui/bottom-bar.png");
    if(source) {
        /* Join at source resolution: separate scaled draws can leave a seam
         * when their destination edges fall between physical pixels. */
        SDL_Surface* joined=SDL_CreateSurface(2080,436,SDL_PIXELFORMAT_RGBA32);
        if(joined) {
            SDL_Rect left={0,0,1045,436},right={1136,0,1035,436},destination={1045,0,1035,436};
            SDL_SetSurfaceBlendMode(source,SDL_BLENDMODE_NONE);
            if(SDL_BlitSurface(source,&left,joined,&left) && SDL_BlitSurface(source,&right,joined,&destination))
                bottom_bar_texture=SDL_CreateTextureFromSurface(renderer,joined);
            SDL_DestroySurface(joined);
        }
        SDL_DestroySurface(source);
        if(bottom_bar_texture)SDL_SetTextureScaleMode(bottom_bar_texture,SDL_SCALEMODE_LINEAR);
    }
    /* A continuous texture avoids gaps between independently rounded strips. */
    for(int fatigue=0;fatigue<2;fatigue++) {
        SDL_Surface* gradient=SDL_CreateSurface(128,1,SDL_PIXELFORMAT_RGBA32);
        if(!gradient)continue;
        for(int i=0;i<128;i++) {
            float sheen=powf(sinf(i/127.f*3.14159f),.65f);
            SDL_Color color=fatigue?(SDL_Color){(Uint8)(13+18*sheen),(Uint8)(38+60*sheen),(Uint8)(90+110*sheen),255}:
                (SDL_Color){(Uint8)(65+125*sheen),(Uint8)(10+26*sheen),(Uint8)(17+25*sheen),255};
            SDL_WriteSurfacePixel(gradient,i,0,color.r,color.g,color.b,color.a);
        }
        bottom_bar_liquid[fatigue]=SDL_CreateTextureFromSurface(renderer,gradient);
        SDL_DestroySurface(gradient);
        if(bottom_bar_liquid[fatigue])SDL_SetTextureScaleMode(bottom_bar_liquid[fatigue],SDL_SCALEMODE_LINEAR);
    }
}

static SDL_FRect bottom_bar_rect(float x,float y,float w,float h)
{
    /* Reading preferences must not move the hotbar or its hit targets. */
    float width=fminf(BOTTOM_BAR_WIDTH,canvas_w-16);
    float scale=width/BOTTOM_BAR_SOURCE_WIDTH;
    return (SDL_FRect){(canvas_w-width)/2+x*scale,
        canvas_h-10-BOTTOM_BAR_SOURCE_HEIGHT*scale+y*scale,w*scale,h*scale};
}

static SDL_FRect bottom_bar_message_rect(void)
{
    SDL_FRect r=bottom_bar_rect(558,174,963,229);
    r.x+=8;r.y+=4;r.w-=16;r.h-=8;
    return r;
}

/* Counters must never truncate, including negative HP and large amounts. */
static void hud_number(const char* label,SDL_FRect r,SDL_Color color)
{
    SDL_FRect ink=button_text_bounds(0,label);
    float scale=fminf(1,fminf(r.w/fmaxf(1,ink.w),r.h/fmaxf(1,ink.h)));
    float sx,sy;SDL_GetRenderScale(renderer,&sx,&sy);
    SDL_SetRenderScale(renderer,sx*scale,sy*scale);
    text_draw(0,label,(r.x+(r.w-ink.w*scale)/2)/scale-ink.x,
        (r.y+(r.h-ink.h*scale)/2)/scale-ink.y,color);
    SDL_SetRenderScale(renderer,sx,sy);
}
static void bottom_bar_number(const char* label,SDL_FRect r) {hud_number(label,r,GOLD);}

/* The liquid is a picture of a full flask, of which the lower part is shown; over it lie
 * its surface and the glass with the lamp in it. */
static void bottom_bar_flask(float amount,bool fatigue)
{
    SDL_FRect r=bottom_bar_rect(fatigue?1963:41,82,72.2f,246.2f);
    if(amount>0) {
        float level=r.y+r.h*(1-amount);
        world_part(fatigue?PANEL_LIQUID_FATIGUE:PANEL_LIQUID_HEALTH,r,0,1-amount,1,1,WORLD_LIGHT);
        /* Five small bubbles rise through it in about half a minute. */
        for(int i=0;i<5;i++) {
            const float across[]={.30f,.64f,.42f,.72f,.52f},size[]={2,3,2.5f,1.8f,2.8f},speed[]={.034f,.052f,.041f,.029f,.047f};
            float high=fmodf(world_seconds()*speed[i]+i*.23f+(fatigue?.11f:0),1);
            if(high<amount-.03f)world_bubble(r.x+r.w*across[i]+sinf(high*22+i)*.7f,r.y+r.h*(1-high),size[i]);
        }
        /* Nearly full or nearly empty the surface still stays within the glass. */
        if(amount<1)world_piece(fatigue?PANEL_SURFACE_FATIGUE:PANEL_SURFACE_HEALTH,
            (SDL_FRect){r.x,fmaxf(r.y,fminf(r.y+r.h-5,level-2.5f)),r.w,5});
    }
    world_piece(PANEL_GLASS,r);
}

static void bottom_bar_resource(int value,int maximum,bool fatigue)
{
    SDL_FRect glass=bottom_bar_rect(fatigue?1957:47,90,72,238);
    float amount=fmaxf(0,fminf(1,maximum>0?(float)value/maximum:0));
    char number[64];snprintf(number,sizeof(number),"%d / %d",value,maximum);
    if(world_sheet) {
        bottom_bar_flask(amount,fatigue);
        world_number(0,number,bottom_bar_rect(fatigue?1943:21,366,112,43),GAME_GOLD);
    } else {
        float liquid=glass.y+glass.h*(1-amount);
        /* Keep the generated dark glass visible above the liquid. */
        if(amount>0) {
            SDL_FRect filled={glass.x,liquid,glass.w,glass.h*amount};
            if(bottom_bar_liquid[fatigue])SDL_RenderTexture(renderer,bottom_bar_liquid[fatigue],NULL,&filled);
            else fill(filled,fatigue?(SDL_Color){31,98,200,255}:(SDL_Color){190,36,42,255});
        }
        if(amount>0)ellipse(glass.x+glass.w/2,liquid,glass.w/2,1,
            fatigue?(SDL_Color){96,164,226,255}:(SDL_Color){227,100,97,255});
        fill((SDL_FRect){glass.x+4,glass.y+2,1.5f,glass.h-4},(SDL_Color){237,241,230,80});
        SDL_FRect plaque=bottom_bar_rect(fatigue?1951:37,371,92,43);
        bottom_bar_number(number,plaque);
    }
    SDL_FRect hover=bottom_bar_rect(fatigue?1928:14,12,142,412);
    if(inside(hover,mouse_x,mouse_y)) {
        char hint[256];snprintf(hint,sizeof(hint),"%s : %d / %d",character_text(fatigue?107:106),value,maximum);
        hud_control_hint(hint,bottom_bar_rect(0,0,0,0),hover.x+hover.w/2,540);
    }
}

/* Highlight the suffix only on the lock line. Keep the normal wrapping and
 * pagination whenever a translated field needs more than one line. */
static void draw_hover_text(const ModernDetails* detail, int font, float step,
    const char* text, SDL_FRect rect, int offset, bool has_title)
{
    if (detail->empty_container) {
        const char* status = has_title ? strchr(text, '\n') : text;
        if (has_title && status) status++;
        const char* end = status ? strchr(status, '\n') : NULL;
        if (!end) end = text + strlen(text);
        const char* suffix = status ? strstr(status, " (") : NULL;
        if (suffix && suffix < end && end - status < 1000) {
            char line[1000];
            memcpy(line, status, end - status);
            line[end - status] = 0;
            if (text_measure(font, line) <= rect.w) {
                int row = 0;
                if (has_title) {
                    char title[GAME_TEXT_PRESENTATION_CAPACITY];
                    snprintf(title, sizeof(title), "%.*s", (int)(status - text - 1), text);
                    row = text_paragraph(font, step, title, rect, offset, GOLD, false);
                }
                int visible = (int)(rect.h / step);
                if (row >= offset && row < offset + visible) {
                    line[suffix - status + 1] = 0;
                    float y = rect.y + (row - offset) * step;
                    text_draw(font, line, rect.x, y, GOLD);
                    float x = rect.x + text_measure(font, line);
                    line[suffix - status + 1] = '(';
                    text_draw(font, line + (suffix - status) + 1, x, y, (SDL_Color){60, 235, 206, 255});
                }
                int skip = SDL_max(0, row + 1 - offset);
                rect.y += skip * step;
                rect.h -= skip * step;
                if (*end && skip < visible)
                    text_paragraph(font, step, end + 1, rect, SDL_max(0, offset - row - 1), GOLD, false);
                return;
            }
        }
    }
    text_paragraph(font, step, text, rect, offset, GOLD, false);
}

static void bottom_bar_vitals(int64_t vitals)
{
    if(!vitals || !obj_handle_is_valid(vitals))return;
    bottom_bar_resource(object_hp_current(vitals),object_hp_max(vitals),false);
    bottom_bar_resource(critter_fatigue_current(vitals),critter_fatigue_max(vitals),true);
}

static float fight_log_top(void);
static const ModernDetails* bottom_hover_detail(void)
{
    if(journal || native_panel() || (hud_region(mouse_x,mouse_y) && !modern_portrait_target()))return NULL;
    return modern_hover_details();
}

/* The attack quote is painted before the HUD. Use the same overflow frame
 * for its placement and for the inspection card that is painted afterwards. */
static SDL_FRect bottom_hover_overflow(SDL_FRect content,const ModernDetails* detail)
{
    /* Character gauges always stay in the black panel. In combat we
     * share one line between the name and description above the gauges. */
    if(!detail || detail->bar_count)return (SDL_FRect){0};
    float line_height=fminf(text_line_height(),floorf(bottom_bar_message_rect().h/3));
    float needed=2*line_height+(detail->extra_count?24:0);
    if(needed<=content.h)return (SDL_FRect){0};
    content.w=fminf(canvas_w-80,720);
    content.x=(canvas_w-content.w)/2;
    content.h=fmaxf(60,needed);
    content.y=fight_log_top()-content.h-26;
    return (SDL_FRect){content.x-12,content.y-10,content.w+24,content.h+20};
}

/* Whoever is looked at has the frame and the gauges of the fighter whose turn it is, who
 * stands at the same place of the same window. */
static void bottom_hover_portrait(int number,SDL_FRect content)
{
    if(!world_sheet){draw_portrait(number,(SDL_FRect){content.x,content.y+2,48,fminf(57,content.h-2)});return;}
    aptitude_frame((SDL_FRect){content.x+.1f,content.y+2.2f,45,54.4f});
    portrait_laid(number,(SDL_FRect){content.x+2.3f,content.y+4.4f,40.6f,50},true);
}

/* The liquid is as long as in the former bar and a little higher. Between
 * large letters a bar may have no room for two ends of brass. */
static void bottom_hover_gauge(SDL_FRect bar,int kind,float fraction,SDL_Color color)
{
    if(!world_sheet || bar.w<13){
        fill(bar, (SDL_Color) { 35, 30, 25, 255 });
        fill((SDL_FRect){bar.x+1,bar.y+1,(bar.w-2)*fraction,bar.h-2},color);
        outline(bar, MUTED);
        return;
    }
    world_length(PANEL_TROUGH,(SDL_FRect){bar.x-1.2f,bar.y+bar.h/2-6.3f,bar.w+2.4f,12.6f},WORLD_LIGHT);
    if(fraction>0)world_piece(kind==1?PANEL_TUBE_FATIGUE:kind==2?PANEL_TUBE_POISON:PANEL_TUBE_HEALTH,
        (SDL_FRect){bar.x+1,bar.y+bar.h/2-4,fmaxf(2,(bar.w-2)*fraction),8});
}

static bool draw_bottom_hover(SDL_FRect content)
{
    const ModernDetails* detail=bottom_hover_detail();if(!detail)return false;
    /* In combat the turn controls occupy the lower part of the panel. */
    float line_height=fminf(text_line_height(),floorf(bottom_bar_message_rect().h/3));
    bool compact=detail->bar_count && 3*line_height+(detail->extra_count?24:0)>content.h;
    if(compact)line_height=fminf(line_height,floorf(content.h/2));
    float bar_height=detail->bar_count?line_height:0,extra_height=detail->extra_count && !compact?24:0;
    SDL_FRect overflow=bottom_hover_overflow(content,detail);
    if(overflow.h>0) {
        hud_slip(overflow);
        content=(SDL_FRect){overflow.x+12,overflow.y+10,overflow.w-24,overflow.h-20};
    }
    bool picture=detail->portrait>=0 || detail->icon>=0;
    aptitude_hint=overflow.h>0;
    if(detail->portrait>=0)bottom_hover_portrait(detail->portrait,content);
    else if(detail->icon>=0)draw_art(detail->icon,(SDL_FRect){content.x,content.y+2,48,48},true);
    if(picture){content.x+=58;content.w-=58;}
    char description[40100]="";size_t used=0;
    for(int i=0;i<detail->count;i++) {
        if(!strcmp(detail->lines[i],detail->title))continue;
        bool gauge=false;
        for(int j=0;j<detail->bar_count;j++)if(detail->bar_lines[j]==i)gauge=true;
        if(gauge)continue;
        int written=snprintf(description+used,sizeof(description)-used,"%s%s",
            used?(detail->bar_count?"   |   ":"\n"):"",detail->lines[i]);
        if(written<0 || (size_t)written>=sizeof(description)-used)break;
        used+=(size_t)written;
    }
    /* Use the common reading size. Reserve scaled rows for numeric gauges;
     * long translated descriptions paginate inside the black panel. */
    SDL_FRect text={content.x,content.y,content.w,content.h-bar_height-extra_height};
    if(compact)text.w-=detail->extra_count*24;
    const char* separator=compact?"   |   ":"\n";
    char body[45000];snprintf(body,sizeof(body),"%s%s%s",detail->title,*description?separator:"",description);
    const char* translated=game_text(body);
    int rows=text_paragraph(0,line_height,translated,(SDL_FRect){0,0,text.w,0},0,GOLD,false);
    int visible_rows=(int)(text.h/line_height);
    /* Long descriptions cycle inside the panel instead of spilling over its
     * frame. Reset the cycle when a different object is inspected. */
    static char previous[45000];static Uint64 since;
    if(strcmp(previous,body)){SDL_strlcpy(previous,body,sizeof(previous));since=SDL_GetTicks();}
    int offset=0;
    if(rows>visible_rows && visible_rows>0)
        offset=((SDL_GetTicks()-since)/3500)%((rows+visible_rows-1)/visible_rows)*visible_rows;
    draw_hover_text(detail,0,line_height,translated,text,offset,true);
    float y=content.y+content.h-bar_height-extra_height;
    float gap=12,column=(content.w-gap*(detail->bar_count-1))/fmaxf(1,detail->bar_count);
    for(int j=0;j<detail->bar_count;j++) {
        int i=detail->bar_lines[j];if(i<0 || i>=detail->count)continue;
        int kind=detail->bar_kinds[j];
        SDL_Color color=kind==1?(SDL_Color){105,136,244,255}:kind==2?(SDL_Color){124,194,94,255}:(SDL_Color){216,65,53,255};
        const char* value=game_text(detail->lines[i]);float value_width=ceilf(button_text_bounds(0,value).w)+4;
        float x=content.x+j*(column+gap);
        SDL_FRect bar={x,y+(bar_height-9)/2,fmaxf(4,column-value_width-6),9};
        bottom_hover_gauge(bar,kind,fmaxf(0,fminf(1,detail->bar_values[j]/100.f)),color);
        button_label(0,value,(SDL_FRect){x+bar.w+6,y,column-bar.w-6,bar_height},true,color);
    }
    float icons_x=compact?text.x+text.w:content.x;
    float icons_y=compact?text.y:y+bar_height;
    for(int i=0;i<detail->extra_count;i++)
        draw_art(detail->extra_icons[i],(SDL_FRect){icons_x+i*24,icons_y,22,22},true);
    return true;
}

/* An opponent's turn must not reveal what it carries. */
static int64_t bottom_bar_ammo_owner(int64_t actor)
{
    int64_t hero=player_get_local_pc_obj();
    return actor && player_is_local_pc_obj(critter_pc_leader_get(actor))?actor:hero;
}

static void bottom_bar_ammo(int64_t owner,bool combat)
{
    int64_t weapon=item_wield_get(owner,ITEM_INV_LOC_WEAPON);
    if(weapon==OBJ_HANDLE_NULL)return;
    int type=item_weapon_ammo_type(weapon);
    if(type==10000)return;
    /* In combat the character buttons take the row below the purse, and the
     * round recess on the right is free: icon above, count below. */
    if(type>=0 && type<TIG_ART_AMMO_TYPE_COUNT)
        draw_art(250+type,combat?bottom_bar_rect(1808,283,66,42):bottom_bar_rect(170,285,56,40),true);
    char ammo[32];snprintf(ammo,sizeof(ammo),"%d",item_ammo_quantity_get(owner,type));
    bottom_bar_number(ammo,combat?bottom_bar_rect(1798,328,86,32):bottom_bar_rect(230,280,185,51));
}

static void draw_tactical_bottom_content(int64_t actor,bool ready,SDL_FRect content);
static void draw_combat_mode_button(SDL_FRect content,bool turn_based);

/* A round button. x and y are the middle of its rim. */
static void bottom_bar_round(int piece,float x,float y,SDL_FRect zone,int action,bool available)
{
    world_button(piece,bottom_bar_rect(x-55.75f,y-55.75f,111.5f,111.5f),zone,action,available,255);
}

/* A sign of the game beside a figure. It brings a black field of its own, which would
 * show as a patch in the window, so only its light is added to what lies there. */
static void world_icon(int number, SDL_FRect r)
{
    tig_art_id_t id;
    if (tig_art_interface_id_create(number, 0, 0, 0, &id) != TIG_OK) return;
    ArtTexture* art = art_get(id);
    if (!art || !art->texture) return;
    SDL_BlendMode blend;
    SDL_GetTextureBlendMode(art->texture, &blend);
    SDL_SetTextureBlendMode(art->texture, SDL_BLENDMODE_ADD);
    draw_art_id(id, r, true);
    SDL_SetTextureBlendMode(art->texture, blend);
}

/* The buttons of the bottom panel, the money and the ammunition. A fight closes the last
 * round button with a cover and has two keys at the left. */
static void draw_bottom_bar_pieces(int64_t purse,int64_t owner,bool available,bool combat,int ammo_type)
{
    bottom_bar_round(PANEL_FACE_FIGHT,293,107,bottom_bar_rect(226,36,134,136),combat?1103:7,available);
    bottom_bar_round(PANEL_FACE_SKILLS,1847,107,bottom_bar_rect(1774,36,134,136),5,available);
    bottom_bar_round(PANEL_FACE_SPELLS,1729.6f,200.6f,bottom_bar_rect(1657,138,134,136),6,available);
    if(combat) {
        world_piece(PANEL_FACE_COVER,bottom_bar_rect(1790.65f,266.65f,111.5f,111.5f));
        world_piece(PANEL_FRAME_KEYS,bottom_bar_rect(189,287,206.9f,111.4f));
        top_bar_key(0,bottom_bar_rect(200,298,90.2f,90.2f),bottom_bar_rect(174,287,118.5f,111),1105,available);
        top_bar_key(1,bottom_bar_rect(294.8f,298,90.2f,90.2f),bottom_bar_rect(292.5f,287,103,111),1104,available);
    } else bottom_bar_round(PANEL_FACE_SCHEMATICS,1846.4f,322.4f,bottom_bar_rect(1774,258,134,136),8,available);

    /* With a weapon that needs ammunition: a second window in peace, one for both in a fight. */
    bool ammo=ammo_type>=0;
    if(ammo)world_piece(combat?PANEL_PURSE_TALL:PANEL_PURSE,combat?bottom_bar_rect(153,176,279,102):bottom_bar_rect(153,271,279,77));
    char value[32];snprintf(value,sizeof(value),"%d",item_gold_get(purse));
    world_piece(PANEL_COINS,bottom_bar_rect(165,combat && ammo?184:195,76.4f,44.6f));
    world_number(0,value,combat && ammo?bottom_bar_rect(245,187,175,49):bottom_bar_rect(245,195,175,51),GAME_GOLD);
    if(!ammo)return;
    snprintf(value,sizeof(value),"%d",item_ammo_quantity_get(owner,ammo_type));
    world_icon(250+ammo_type,combat?bottom_bar_rect(179,237,42,30):bottom_bar_rect(172,290,56,40));
    world_number(0,value,combat?bottom_bar_rect(245,232.5f,175,33):bottom_bar_rect(245,284,175,51),GAME_GOLD);
}

static void draw_bottom_bar(int64_t pc,bool available,bool combat,int64_t vitals)
{
    /* During turns the purse is the hero's, whoever is acting. */
    int64_t purse=combat?player_get_local_pc_obj():pc,owner=combat?bottom_bar_ammo_owner(pc):pc;
    int64_t weapon=item_wield_get(owner,ITEM_INV_LOC_WEAPON);
    int ammo_type=weapon!=OBJ_HANDLE_NULL?item_weapon_ammo_type(weapon):-1;
    if(ammo_type>=TIG_ART_AMMO_TYPE_COUNT)ammo_type=-1;
    if(world_sheet)world_piece(PANEL_BOTTOM,bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT));
    else if(bottom_bar_texture) {
        SDL_FRect dst=bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT);
        SDL_RenderTexture(renderer,bottom_bar_texture,NULL,&dst);
    } else hud_frame(bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT),true);
    draw_aptitude_bar(bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT),vitals);

    const float slots[]={536,641,746,850,951,1048,1146,1248,1354,1458};
    const float widths[]={94,94,94,93,91,91,91,94,94,93};
    SDL_FRect number_ink=button_text_bounds(BUTTON_FONT,"0123456789+");
    for(int i=0;i<10;i++) {
        /* Brass rims span rows 12..104 in the source. Align both edges of
           the inset independently so rounding cannot shift the gold frame. */
        SDL_FRect r=bottom_bar_rect(slots[i],11,widths[i],94);
        SDL_FRect face=bottom_bar_rect(slots[i]+8,19,widths[i]-16,78);
        face.w=floorf(face.x+face.w)-floorf(face.x);
        face.h=floorf(face.y+face.h)-floorf(face.y);
        face.x=floorf(face.x);
        face.y=floorf(face.y);
        Hotkey* hk=!combat || combat_player_controls(pc)?modern_hotkey_get(hotbar_offset()+i):NULL;
        draw_quickslot_item(hk,face);
        top_bar_control(r,300+hotbar_offset()+i,available,world_sheet?face:r);
        char key[8];snprintf(key,sizeof(key),"%s%d",hotbar_offset()?"+":"",(i+1)%10);
        float yy=face.y+face.h-2-number_ink.y-number_ink.h;
        /* A dark outline keeps the key readable over bright item/spell art. */
        text_draw(BUTTON_FONT,key,face.x+4,yy+1,(SDL_Color){0,0,0,255});
        text_draw(BUTTON_FONT,key,face.x+3,yy,GOLD);
    }
    if(world_sheet)draw_bottom_bar_pieces(purse,owner,available,combat,ammo_type);
    else {
        top_bar_native_button(bottom_bar_rect(226,36,134,136),combat?1103:7,470,true,available);
        top_bar_native_button(bottom_bar_rect(1774,36,134,136),5,472,true,available);
        top_bar_native_button(bottom_bar_rect(1657,138,134,136),6,473,true,available);
        if(combat) {
            /* This recess holds the ammunition; keep both character panels together. */
            SDL_FRect circle=bottom_bar_rect(1791,275,100,102);
            ellipse(circle.x+circle.w/2,circle.y+circle.h/2,circle.w/2,circle.h/2,(SDL_Color){10,9,7,255});
            top_bar_native_button(bottom_bar_rect(174,294,90,96),1105,modern_intgame_icon(0),false,available);
            top_bar_native_button(bottom_bar_rect(280,294,90,96),1104,modern_intgame_icon(1),false,available);
        } else top_bar_native_button(bottom_bar_rect(1774,258,134,136),8,471,true,available);

        draw_art(474,bottom_bar_rect(163,193,82,62),true);
        char gold[32];snprintf(gold,sizeof(gold),"%d",item_gold_get(purse));
        bottom_bar_number(gold,bottom_bar_rect(245,198,175,51));
    }
    draw_aptitude_faces(vitals,combat);

    SDL_FRect content=bottom_bar_message_rect();
    if(!combat && combat_realtime_active()){
        draw_combat_mode_button(content,false);
        content.h-=36;
    }
    if(combat)draw_tactical_bottom_content(pc,available,content);
    else if(draw_bottom_hover(content)) {
        /* Hover inspection has priority over transient messages. */
    } else if(hud_message_visible()) {
        int rows=menu_paragraph(message_text,(SDL_FRect){0,0,content.w,0},0,GOLD);
        if(rows*text_line_height()<=content.h) {
            content.y+=(content.h-rows*text_line_height())/2;content.h=rows*text_line_height();
            menu_paragraph_aligned(message_text,content,0,GOLD,true);
        } else if(!journal && !native_panel())draw_hud_message();
    } else {
        char status[256];snprintf(status,sizeof(status),"%s %d   ·   %02d:%02d",
            game_text(modern_intgame_text(0)),stat_level_get(pc,STAT_LEVEL),datetime_current_hour(),datetime_current_minute());
        button_label(0,status,content,true,MUTED);
    }
    /* Ammunition stays visible even while a game message occupies the panel. */
    if(!world_sheet)bottom_bar_ammo(owner,combat);
    draw_experience_gauge(pc,bottom_bar_rect(547,116,1023,25));
    bottom_bar_vitals(vitals);
}
