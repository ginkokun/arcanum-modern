/* Round combat controls on the game's own blank button. Glyphs are drawn here:
 * the interface art has no lit and dark pair for these settings, and its
 * dithered arrow changes brightness with the window size. */
enum {COMBAT_ICON_COMPANIONS,COMBAT_ICON_TURNS,COMBAT_ICON_END,COMBAT_ICON_COUNT};
static SDL_Texture* combat_icons[COMBAT_ICON_COUNT];
#define COMBAT_CONTROL_SIZE 34.0f

static bool combat_icon_person(float u,float v,float grow)
{
    float body_x=u/(.56f+grow),body_y=(v-.8f)/(.78f+grow);
    return hypotf(u,v+.4f)<.32f+grow || (v<.8f+grow && body_x*body_x+body_y*body_y<1);
}

/* Shapes over -1..1: two companions, an hourglass with sand left, an arrow. */
static bool combat_icon_ink(int icon,float u,float v)
{
    if(icon==COMBAT_ICON_COMPANIONS)
        return combat_icon_person(u+.36f,v-.08f,0)
            || (combat_icon_person((u-.44f)*1.15f,(v+.12f)*1.15f,0) && !combat_icon_person(u+.36f,v-.08f,.12f));
    if(icon==COMBAT_ICON_END)return (fabsf(v)<.3f && u>-.9f && u<.1f) || (u>=.05f && u<.92f && fabsf(v)<.92f-u);
    float height=fabsf(v),glass=.07f+.72f*height;
    if(height>.74f)return height<.94f && fabsf(u)<.7f;
    return fabsf(u)<glass && !(v<-.38f && fabsf(u)<glass-.15f);
}

static void combat_icons_load(void)
{
    const int size=48,samples=4;
    for(int icon=0;icon<COMBAT_ICON_COUNT;icon++) {
        SDL_Surface* surface=SDL_CreateSurface(size,size,SDL_PIXELFORMAT_RGBA32);
        if(!surface)continue;
        for(int y=0;y<size;y++)for(int x=0;x<size;x++) {
            int ink=0;
            for(int i=0;i<samples*samples;i++)
                ink+=combat_icon_ink(icon,(x+(i%samples+.5f)/samples)*2/size-1,(y+(i/samples+.5f)/samples)*2/size-1);
            SDL_WriteSurfacePixel(surface,x,y,255,255,255,(Uint8)(ink*255/(samples*samples)));
        }
        combat_icons[icon]=SDL_CreateTextureFromSurface(renderer,surface);
        SDL_DestroySurface(surface);
        if(combat_icons[icon])SDL_SetTextureScaleMode(combat_icons[icon],SDL_SCALEMODE_LINEAR);
    }
}

static void combat_icon_draw(int icon,SDL_FRect rect,SDL_Color color)
{
    if(!combat_icons[icon])return;
    SDL_SetTextureColorMod(combat_icons[icon],color.r,color.g,color.b);
    SDL_RenderTexture(renderer,combat_icons[icon],NULL,&rect);
}

static void combat_icons_free(void)
{
    for(int i=0;i<COMBAT_ICON_COUNT;i++){SDL_DestroyTexture(combat_icons[i]);combat_icons[i]=NULL;}
}

/* Companions and turn-based: a column at the right of the panel. */
static SDL_FRect combat_control_rect(SDL_FRect content,int slot)
{
    return (SDL_FRect){content.x+content.w-COMBAT_CONTROL_SIZE,content.y+8+slot*46,COMBAT_CONTROL_SIZE,COMBAT_CONTROL_SIZE};
}

/* Lit when on and dark when off, like the character and inventory buttons.
 * Hovering brightens the face only, so it never looks like the other state. */
static void combat_toggle(SDL_FRect r,int action,int icon,bool on,bool pending,bool available)
{
    top_bar_native_button(r,action,357,true,available);
    float side=r.w*.56f;
    SDL_FRect glyph={r.x+(r.w-side)/2,r.y+(r.h-side)/2,side,side};
    float cx=r.x+r.w/2,cy=r.y+r.h/2;
    if(available && inside(r,mouse_x,mouse_y))ellipse(cx,cy,r.w*.43f,r.h*.43f,(SDL_Color){255,220,140,38});
    if(on && available)for(int i=0;i<3;i++)ellipse(cx,cy,r.w*(.42f-.07f*i),r.h*(.42f-.07f*i),(SDL_Color){255,40,25,34});
    SDL_Color color=on?(available?(SDL_Color){255,74,56,255}:(SDL_Color){158,58,46,255})
        :(available?(SDL_Color){134,100,46,255}:(SDL_Color){88,70,40,255});
    combat_icon_draw(icon,glyph,color);
    /* The choice waits for the action in progress. */
    if(pending) {
        ellipse(r.x+r.w-6,r.y+6,5,5,(SDL_Color){20,14,8,255});
        ellipse(r.x+r.w-6,r.y+6,3.5f,3.5f,GOLD);
    }
}

/* During turns these controls name their key in their own hint. */
static bool combat_control_has_hint(int action){return tactical_active() && (action==1112 || action==1100);}

static void combat_toggle_hint(SDL_FRect r,const char* name,bool on,const char* key,const char* note)
{
    if(!inside(r,mouse_x,mouse_y))return;
    char hint[512];snprintf(hint,sizeof(hint),"%s : %s%s%s%s%s%s",name,on?tr("Oui","On"):tr("Non","Off"),
        *key?"  [":"",key,*key?"]":"",*note?"  ·  ":"",note);
    hud_control_hint(hint,bottom_bar_rect(0,0,0,0),r.x+r.w/2,700);
}

static void combat_toggle_hints(SDL_FRect companions,SDL_FRect turns,bool ai,bool pending)
{
    combat_toggle_hint(companions,tr("Compagnons manuels","Manual companions"),!ai,"",
        pending?tr("Compagnons : changement après l’action en cours","Companions: change after the current action"):"");
    combat_toggle_hint(turns,combat_mode_text(1),true,!gamepad.active && key_binding[KB_MODE]?key_name(KB_MODE):"","");
}

static void draw_combat_toggles(SDL_FRect content)
{
    bool available=!tig_net_is_active(),manual=!combat_companion_ai_get(),pending=combat_companion_ai_pending();
    SDL_FRect companions=combat_control_rect(content,0),turns=combat_control_rect(content,1);
    combat_toggle(companions,1109,COMBAT_ICON_COMPANIONS,manual,pending,available);
    combat_toggle(turns,1112,COMBAT_ICON_TURNS,true,false,available && intgame_mode_get()!=INTGAME_MODE_DIALOG);
    combat_toggle_hints(companions,turns,!manual,pending);
}

static void combat_end_turn_hint(SDL_FRect r)
{
    if(!inside(r,mouse_x,mouse_y))return;
    char hint[256];const char* key=gamepad.active?"L3":key_binding[KB_END]?key_name(KB_END):"";
    snprintf(hint,sizeof(hint),"%s%s%s%s",tactical_text(TC_END),*key?"  [":"",key,*key?"]":"");
    hud_control_hint(hint,bottom_bar_rect(0,0,0,0),r.x+r.w/2,700);
}

/* An action, not a setting: a green arrow, never lit red. A gold rim marks it
 * as the main control while the turn can be ended. */
static void draw_end_turn_button(SDL_FRect r,bool ready)
{
    float cx=r.x+r.w/2,cy=r.y+r.h/2,side=r.w*.6f;
    SDL_FRect glyph={cx-side/2,cy-side/2,side,side};
    bool hovered=inside(r,mouse_x,mouse_y);
    if(ready)ellipse(cx,cy,r.w/2+3,r.h/2+3,GOLD);
    ellipse(cx,cy,r.w/2+1,r.h/2+1,(SDL_Color){10,9,7,255});
    top_bar_native_button(r,1100,357,true,ready);
    if(ready && hovered && pressed_action!=1100)ellipse(cx,cy,r.w*.43f,r.h*.43f,(SDL_Color){255,220,140,38});
    combat_icon_draw(COMBAT_ICON_END,glyph,ready?(SDL_Color){88,205,98,255}:(SDL_Color){44,74,40,255});
    combat_end_turn_hint(r);
}
