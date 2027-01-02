/* The generated material is a skin only. Controls, counts and the clock use
 * native game data/art. Coordinates below refer to the tightly cropped skin. */
static SDL_Texture* top_bar_texture;
#define TOP_BAR_WIDTH 930.0f
#define TOP_BAR_SOURCE_WIDTH 1370.0f
#define TOP_BAR_SOURCE_HEIGHT 92.0f

static SDL_FRect top_bar_rect(float x,float y,float w,float h)
{
    float scale=TOP_BAR_WIDTH/TOP_BAR_SOURCE_WIDTH;
    return (SDL_FRect){(canvas_w-TOP_BAR_WIDTH)/2+x*scale,y*scale,w*scale,h*scale};
}

/* The light falls on the face; the rest of r only answers. */
static void top_bar_control(SDL_FRect r,int action,bool available,SDL_FRect face)
{
    if(!available)fill(face,(SDL_Color){0,0,0,95});
    else if(inside(r,mouse_x,mouse_y)) {
        if(pressed_action==action)fill(face,(SDL_Color){0,0,0,80});
        fill(face, (SDL_Color) { 255, 190, 90, 46 });
    }
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,available};
}

/* Use the original normal, pressed and hovered art frames, especially for
 * circular buttons: highlighting must not add a square around their rim. */
static void top_bar_native_button(SDL_FRect r,int action,int number,bool round,bool available)
{
    int state=available && inside(r,mouse_x,mouse_y)?(pressed_action==action?1:2):0;
    tig_art_id_t id;
    if(tig_art_interface_id_create(number,0,0,0,&id)==TIG_OK) {
        /* Native highlighted art can contain fewer frames than regular buttons. */
        for(int i=0;i<state;i++)id=tig_art_id_frame_inc(id);
        ArtTexture* art=art_get(id);
        if(!art && tig_art_interface_id_create(number,0,0,0,&id)==TIG_OK)art=art_get(id);
        if(art) {
            if(!available)SDL_SetTextureColorMod(art->texture,140,140,140);
            draw_art_id(id,r,round);
            SDL_SetTextureColorMod(art->texture,255,255,255);
        }
    }
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,action,available};
}

/* The painted day, 24 hours from half past three to half past three. The middle of the window is now, as on
 * the strip of the original game, and as many hours lie on both sides of it. seconds counts from half past three. */
static void top_bar_sky(SDL_FRect r, int seconds, int moon)
{
    const float hour = 46.5f, day = 24 * hour, seen = 7.3f * hour, midnight = 20.5f * hour;
    const GamePiece *sky = &world_pieces[PANEL_SKY], *pane = &world_pieces[PANEL_SKY_PANE], *shade = &world_pieces[PANEL_MOON_0 + moon];
    float from = fmodf(seconds / 3600.0f * hour - seen / 2 + day, day);
    SDL_FRect dst = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);
    SDL_RenderTexture(renderer, world_sheet, &(SDL_FRect) { sky->x + from, sky->y, seen, sky->h }, &dst);
    /* The strip has a full moon; the shade of its age goes with it as far as the frame. */
    float x = midnight - from - shade->w / 2.0f, left = fmaxf(0, -x), right = fminf(shade->w, seen - x), scale = dst.w / seen, tall = dst.h / sky->h;
    if (right > left)
        SDL_RenderTexture(renderer, world_sheet, &(SDL_FRect) { shade->x + left, shade->y, right - left, shade->h },
            &(SDL_FRect) { dst.x + (x + left) * scale, dst.y + 9.7f * tall, (right - left) * scale, shade->h * tall });
    SDL_RenderTexture(renderer, world_sheet, &(SDL_FRect) { pane->x, pane->y, pane->w, pane->h }, &dst);
}

/* Match the original scrolling clock, including its eight moon phases. */
static void top_bar_clock(SDL_FRect r,DateTime now)
{
    int64_t seconds=datetime_seconds_since_reference_date(&now);
    const int phase_limits[]={0,4,9,13,14,18,23,27};
    int phase=((seconds+43200)/84600)%28,moon=0;
    while(moon<7 && phase>phase_limits[moon])moon++;
    if(world_sheet){top_bar_sky(r,(seconds+73800)%86400,moon);return;}
    ArtTexture* strips[2];tig_art_id_t id;
    if(tig_art_interface_id_create(207,0,0,0,&id)!=TIG_OK)return;
    strips[0]=art_get(id);
    if(tig_art_interface_id_create(208+moon,0,0,0,&id)!=TIG_OK)return;
    strips[1]=art_get(id);
    if(!strips[0] || !strips[1])return;
    int total=strips[0]->width+strips[1]->width;
    int offset=(total+(seconds+73800)%86400*total/86400-64)%total;
    fill(r,(SDL_Color){0,0,0,255});
    int remaining=128,drawn=0,cycle=0;
    for(int n=0;n<3 && remaining>0;n++,cycle=1-cycle) {
        ArtTexture* art=strips[cycle];
        if(offset>=art->width){offset-=art->width;continue;}
        int width=SDL_min(art->width-offset,remaining);
        SDL_FRect src={offset,0,width,30};
        SDL_FRect dst={r.x+drawn*r.w/128,r.y,width*r.w/128,r.h};
        SDL_RenderTexture(renderer,art->texture,&src,&dst);
        remaining-=width;drawn+=width;offset=0;
    }
    if(tig_art_interface_id_create(216,0,0,0,&id)==TIG_OK) {
        ArtTexture* pointer=art_get(id);
        if(pointer) {
            /* Limit the original marker to the clock aperture. */
            float w=fminf(pointer->width,68),h=fminf(pointer->height,29);
            SDL_FRect src={0,0,w,h},dst={r.x+60*r.w/128,r.y+r.h/30,w*r.w/128,h*r.h/30};
            SDL_RenderTexture(renderer,pointer->texture,&src,&dst);
        }
    }
}

/* The signs that the engine asks for by the number of its own picture. The map has two. */
static int top_bar_sign(int icon)
{
    switch (icon) {
    case 169: return PANEL_KEY_GEAR;
    case 561: return PANEL_LIT_GEAR;
    case 187: return PANEL_KEY_BOOK;
    case 560: return PANEL_LIT_BOOK;
    case 194: return PANEL_KEY_GLOBE;
    case 195: return PANEL_LIT_GLOBE;
    case 558: return PANEL_LIT_MAP;
    case 186: return PANEL_KEY_BAG;
    case 559: return PANEL_LIT_BAG;
    default: return PANEL_KEY_MAP;
    }
}

/* One key of the top panel or, in a fight, of the bottom one. A sign that calls breathes. */
static void top_bar_key(int slot, SDL_FRect face, SDL_FRect zone, int action, bool available)
{
    int sign = top_bar_sign(modern_intgame_icon(slot));
    world_button(sign, face, zone, action, available, sign >= PANEL_LIT_GEAR && sign <= PANEL_LIT_BAG ? world_breath() : 255);
}

/* The sand shows the minutes of the hour: a picture for every four of them, and grains
 * that fall by the clock of the game, so that they hang still when it stands. */
static void top_bar_sand(DateTime now)
{
    SDL_FRect r = top_bar_rect(945.1f, 10.7f, 47.9f, 70);
    int state = datetime_current_minute() * (PANEL_SAND_14 - PANEL_SAND_0 + 1) / 60;
    world_piece(PANEL_SAND_0 + state, r);
    for (int i = 0; i < 2; i++) {
        float fallen = (now.milliseconds % 8000 / 8000.f + i) / 2;
        fill((SDL_FRect) { r.x + r.w / 2 - .6f, r.y + r.h * (.5f + .30f * fallen * (1 - state / 15.f)), 1.2f, 1.4f }, (SDL_Color) { 255, 226, 160, 220 });
    }
}

static void draw_top_bar_pieces(bool available, DateTime now)
{
    const int slots[] = { 0, 2, 3, 1 }, actions[] = { 1, 0, 3, 2 };
    const float zones[] = { 134, 206, 277, 349 };
    world_piece(PANEL_TOP, top_bar_rect(0, 0, TOP_BAR_SOURCE_WIDTH, TOP_BAR_SOURCE_HEIGHT));
    draw_aptitude_top(top_bar_rect(0, 0, TOP_BAR_SOURCE_WIDTH, TOP_BAR_SOURCE_HEIGHT));
    for (int i = 0; i < 4; i++)
        top_bar_key(slots[i], top_bar_rect(137.2f + i * 70.7f, 14.2f, 62.6f, 62.6f), top_bar_rect(zones[i], 6, 71, 76), actions[i], available);
    world_button(PANEL_FACE_BLANK, top_bar_rect(15.1f, 21.1f, 47.9f, 47.9f), top_bar_rect(10, 16, 58, 58), 4, available, 255);
    draw_aptitude_top_face();
    char value[24];
    snprintf(value, sizeof(value), "%02d", stat_level_get(player_get_local_pc_obj(), STAT_FATE_POINTS));
    world_number(1, value, top_bar_rect(77, 39.5f, 43, 26), GAME_GOLD);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { top_bar_rect(72, 36, 53, 34), 4, available };
    world_button(PANEL_FACE_BLANK, top_bar_rect(1004.1f, 22.1f, 47.9f, 47.9f), top_bar_rect(998, 15, 60, 62), 9, available, 255);
    top_bar_sand(now);
}

static void draw_top_bar(bool available)
{
    DateTime now=sub_45A7C0();
    if(world_sheet)draw_top_bar_pieces(available,now);
    else {
        SDL_FRect r=top_bar_rect(0,0,TOP_BAR_SOURCE_WIDTH,TOP_BAR_SOURCE_HEIGHT);
        if(top_bar_texture)SDL_RenderTexture(renderer,top_bar_texture,NULL,&r);
        else hud_frame(r,false);
        /* Replace the entire generated pictograms, including their borders. */
        const int slots[]={0,2,3,1},actions[]={1,0,3,2};
        const float positions[]={134,206,277,349};
        for(int i=0;i<4;i++) {
            r=top_bar_rect(positions[i],6,71,76);
            fill(r,(SDL_Color){12,13,9,255});
            top_bar_native_button(r,actions[i],modern_intgame_icon(slots[i]),false,available);
        }
        r=top_bar_rect(10,16,58,58);
        top_bar_native_button(r,4,137,true,available);
        r=top_bar_rect(76,36,43,25);
        fill(r,(SDL_Color){0,0,0,255});
        char value[24];snprintf(value,sizeof(value),"%02d",stat_level_get(player_get_local_pc_obj(),STAT_FATE_POINTS));
        button_label(1,value,r,true,GOLD);
        if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,4,available};
        r=top_bar_rect(998,15,60,62);
        top_bar_native_button(r,9,137,true,available);
    }
    top_bar_clock(top_bar_rect(1076,17,250,57),now);
}

/* The date and the hour, drawn after the tracked quest, which is near on a narrow screen. */
static void draw_clock_hint(void)
{
    SDL_FRect clock_rect=top_bar_rect(1076,17,250,57);
    if(!inside(clock_rect,mouse_x,mouse_y))return;
    DateTime now=sub_45A7C0();
    char raw[256],label[1024];datetime_format_datetime(&now,raw,sizeof(raw));
    SDL_strlcpy(label,game_text(raw),sizeof(label));
    hud_control_hint(label,clock_rect,clock_rect.x+clock_rect.w/2,540);
}

static SDL_FRect top_bar_spell_rect(int slot)
{
    return top_bar_rect(541+slot*70,16,60,61);
}
