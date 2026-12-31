/* The module script owns the order and voice cues. */
#include "modern_credit_text_adapter.inc"
#include "modern_credit_pages.inc"
#include "modern_credit_team.h"
#include "modern_credit_team_labels.inc"
#include "modern_credit_sierra.h"
static void pad_glyph(SDL_FRect r,SDL_GamepadButton button);

/* Only Credits need the two semibold atlases; keep other UI startup cost,
 * font sizes, text rendering and geometry unchanged. */
static float credit_face_density;
static int credit_face_scale;
static void credit_discard_faces(void)
{
    SDL_DestroyTexture(fonts[CREDIT_ROLE_FONT].texture);
    SDL_DestroyTexture(fonts[CREDIT_SECTION_FONT].texture);
    fonts[CREDIT_ROLE_FONT]=(NativeFont){0};
    fonts[CREDIT_SECTION_FONT]=(NativeFont){0};
}
static bool credit_prepare_faces(void)
{
    if(credit_face_density==density && credit_face_scale==text_scale)
        return fonts[CREDIT_ROLE_FONT].texture && fonts[CREDIT_SECTION_FONT].texture;
    credit_face_density=density;credit_face_scale=text_scale;
    size_t bytes=0;
    unsigned char* data=SDL_LoadFile("modern-ui/Heading.ttf",&bytes);
    unsigned char* face=data && bytes?data:book_font_data;
    bool ok=face && make_font(&fonts[CREDIT_ROLE_FONT],face,22*text_scale/100.0f)
        && make_font(&fonts[CREDIT_SECTION_FONT],face,26*text_scale/100.0f);
    SDL_free(data);
    if(!ok) credit_discard_faces();
    return ok;
}
static SDL_Texture* credit_sierra_texture;
static int credit_sierra_w,credit_sierra_h;
static bool credit_sierra_attempted;
static bool credit_prepare_sierra(void)
{
    if(credit_sierra_attempted)return credit_sierra_texture!=NULL;
    credit_sierra_attempted=true;
    size_t size=0;unsigned char* data=SDL_LoadFile("modern-ui/Heading.ttf",&size);
    if(!data||!size){SDL_free(data);return false;}
    uint32_t* pixels=credit_sierra_pixels(data,&credit_sierra_w,&credit_sierra_h);
    SDL_free(data);
    if(pixels){credit_sierra_texture=rgba_texture(credit_sierra_w,credit_sierra_h,pixels);free(pixels);}
    return credit_sierra_texture!=NULL;
}
static void credit_discard_sierra(void)
{
    SDL_DestroyTexture(credit_sierra_texture);credit_sierra_texture=NULL;
    credit_sierra_w=credit_sierra_h=0;credit_sierra_attempted=false;
}

typedef struct CreditPage {
    int slide;
    char voice[TIG_MAX_PATH];
} CreditPage;

enum CreditAction { CREDIT_NONE, CREDIT_PREVIOUS, CREDIT_PAUSE, CREDIT_NEXT, CREDIT_RETURN, CREDIT_LINK };
static struct {
    CreditPage* pages;
    int index, count, original_count;
    bool paused, team_unavailable;
    SDL_FRect team_link;
    enum CreditAction pressed, action;
    Uint64 page_started;
} album;

static bool credit_is_team(void)
{
    return album.index==album.original_count && album.count>album.original_count;
}

static bool credit_is_extra(void)
{
    return album.index>=album.original_count && album.index<album.count;
}

static SDL_FRect credit_rect(CreditRect r)
{
    return (SDL_FRect){r.x,r.y,r.w,r.h};
}

static SDL_FRect credit_panel_rect(void)
{
    MenuWindow m=menu_window_place(true);
    return (SDL_FRect){m.x,m.y,m.w,m.foot-14-m.y};
}

static bool credit_prepare_extra(CreditExtraPage page,CreditTeamLayout* team)
{
    SDL_FRect panel=credit_panel_rect();
    return main_menu_texture && credit_prepare_faces()
        && credit_team_layout_in_panel_fallback(page,
            (CreditRect){panel.x,panel.y,panel.w,panel.h},
            credit_team_label,credit_native_measure,NULL,team);
}

static void credit_render_team(const CreditTeamLayout* team,Uint8 light)
{
    SDL_FRect src=credit_rect(team->logo_src),dst=credit_rect(team->logo_dst);
    if(dst.w>0){
        src.x*=main_menu_width/1672;src.w*=main_menu_width/1672;
        src.y*=main_menu_height/941;src.h*=main_menu_height/941;
        SDL_SetTextureColorMod(main_menu_texture,light,light,light);
        SDL_RenderTexture(renderer,main_menu_texture,&src,&dst);
        SDL_SetTextureColorMod(main_menu_texture,255,255,255);
    }
    SDL_Color divider={(Uint8)(75u*light/255),(Uint8)(64u*light/255),(Uint8)(49u*light/255),255};
    fill(credit_rect(team->divider),divider);
    SDL_Color edge={(Uint8)(119u*light/255),(Uint8)(92u*light/255),(Uint8)(60u*light/255),255};
    if(dst.w>0)outline((SDL_FRect){dst.x-2,dst.y-2,dst.w+4,dst.h+4},edge);
    for(size_t i=0;i<team->count;i++){
        const CreditTeamPlaced* row=&team->rows[i];
        SDL_Color color=row->gold?GOLD:MENU_IVORY;
        color.r=(Uint8)((unsigned)color.r*light/255);
        color.g=(Uint8)((unsigned)color.g*light/255);
        color.b=(Uint8)((unsigned)color.b*light/255);
        text_draw_scaled(row->row.font,row->row.text,row->row.x,row->row.y,color,row->scale);
    }
}

static SDL_FRect credit_button(enum CreditAction action)
{
    MenuWindow m=menu_window_place(true);
    const int index=(int)action-(int)CREDIT_PREVIOUS;
    /* Four existing controls in their existing order, with room for the counter. */
    const float counter_w=96, width=(m.w-counter_w)/4;
    return (SDL_FRect){m.x+index*width+(index>=2?counter_w:0)+3,
        m.foot,width-6,MENU_BUTTON};
}

static bool credit_available(enum CreditAction action)
{
    return (action!=CREDIT_PREVIOUS || album.index>0)
        && (action!=CREDIT_NEXT || album.index+1<album.count);
}

static enum CreditAction credit_pad_action(const ModernPadState* pad)
{
    Uint32 pressed=pad->pressed;
    if(pressed & PAD_BUTTON(modern_pad_back(pad))) return CREDIT_RETURN;
    if(pressed & PAD_BUTTON(modern_pad_confirm(pad))) return CREDIT_PAUSE;
    if(pressed & (PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_LEFT)|PAD_BUTTON(SDL_GAMEPAD_BUTTON_LEFT_SHOULDER)))
        return CREDIT_PREVIOUS;
    if(pressed & (PAD_BUTTON(SDL_GAMEPAD_BUTTON_DPAD_RIGHT)|PAD_BUTTON(SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER)))
        return CREDIT_NEXT;
    if((pressed & PAD_BUTTON(SDL_GAMEPAD_BUTTON_NORTH)) && credit_is_team() && album.team_link.w>0)
        return CREDIT_LINK;
    return CREDIT_NONE;
}

static bool credit_event(SDL_Event* event)
{
    if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) {
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
            switch(event->key.scancode) {
            case SDL_SCANCODE_KP_4:
            case SDL_SCANCODE_LEFT: album.action=CREDIT_PREVIOUS; break;
            case SDL_SCANCODE_KP_6:
            case SDL_SCANCODE_RIGHT: album.action=CREDIT_NEXT; break;
            case SDL_SCANCODE_RETURN:
                if(credit_is_team() && album.team_link.w>0) album.action=CREDIT_LINK;
                break;
            case SDL_SCANCODE_SPACE: album.action=CREDIT_PAUSE; break;
            case SDL_SCANCODE_ESCAPE: album.action=CREDIT_RETURN; break;
            default: break;
            }
        }
        return true;
    }
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST) album.pressed=CREDIT_NONE;
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {
        int w,h;
        SDL_GetWindowSize(window,&w,&h);
        enum CreditAction hit=CREDIT_NONE;
        if(w>0 && h>0 && event->button.button==SDL_BUTTON_LEFT) {
            for(int i=CREDIT_PREVIOUS;i<=CREDIT_RETURN;i++)
                if(credit_available(i) && inside(credit_button(i),event->button.x*canvas_w/w,event->button.y*canvas_h/h)) hit=i;
            if(hit==CREDIT_NONE && credit_is_team() && album.team_link.w>0
                && inside(album.team_link,event->button.x*canvas_w/w,event->button.y*canvas_h/h)) hit=CREDIT_LINK;
        }
        if(event->button.down) album.pressed=hit;
        else {
            if(hit!=CREDIT_NONE && hit==album.pressed) album.action=hit;
            album.pressed=CREDIT_NONE;
        }
        return true;
    }
    return event->type==SDL_EVENT_MOUSE_MOTION || event->type==SDL_EVENT_MOUSE_WHEEL;
}

static void draw_credits(SDL_Renderer* target)
{
    renderer=target;
    update_geometry();
    credit_prepare_faces(); /* Refresh the heading atlases after a resize. */
    int old_w,old_h,w,h;
    SDL_RendererLogicalPresentation old_mode;
    SDL_GetRenderLogicalPresentation(renderer,&old_w,&old_h,&old_mode);
    SDL_SetRenderLogicalPresentation(renderer,(int)canvas_w,(int)canvas_h,SDL_LOGICAL_PRESENTATION_LETTERBOX);
    menu_window(true,menu_text(sub_5496C0(MM_WINDOW_MAINMENU)->num+2));

    CreditTeamLayout team_layout;
    bool extra=credit_is_extra();
    album.team_link=(SDL_FRect){0};
    bool native_team=extra && credit_prepare_extra(credit_is_team()?CREDIT_TEAM:CREDIT_LOCALIZATIONS,&team_layout);
    if(extra && !native_team) album.team_unavailable=true;
    SDL_FRect panel=credit_panel_rect();
    menu_well(panel);
    Uint64 age=SDL_GetTicks()-album.page_started;
    Uint8 light=age>=320?255:(Uint8)(255*age/320);
    if(native_team) {
        credit_render_team(&team_layout,light);
        album.team_link=credit_rect(team_layout.link);
        if(gamepad.active && album.team_link.w>0) {
            SDL_FRect link=album.team_link;
            pad_glyph((SDL_FRect){link.x-38,link.y+link.h/2-15,30,30},SDL_GAMEPAD_BUTTON_NORTH);
        }
    } else {
        int slide=album.pages[extra?album.original_count-1:album.index].slide;
        if(slide==45 || slide>=48) {
            if(slide>=48 && credit_prepare_sierra()) {
                float scale=fminf(288.0f/credit_sierra_w,72.0f/credit_sierra_h);
                float w=credit_sierra_w*scale,h=credit_sierra_h*scale;
                SDL_FRect label={(canvas_w-w)/2,panel.y+54-h/2,w,h};
                SDL_SetTextureColorMod(credit_sierra_texture,(Uint8)(214u*light/255),
                    (Uint8)(64u*light/255),(Uint8)(61u*light/255));
                SDL_RenderTexture(renderer,credit_sierra_texture,NULL,&label);
            } else {
                centered(4,slide==45?"TROIKA":"SIERRA",canvas_w/2,panel.y+30,
                    (SDL_Color){light,light,light,255});
            }
            panel.y+=82;panel.h-=82;
        }
        CreditLayout layout;
        if(credit_original_text(slide,true,panel,&layout) || credit_original_text(slide,false,panel,&layout))
            credit_render_native_text(&layout,light);
    }

    char number[32];
    snprintf(number,sizeof(number),"%d / %d",album.index+1,album.count);
    SDL_FRect counter={canvas_w/2-48,menu_window_place(true).foot,96,MENU_BUTTON};
    button_label(1,number,counter,true,GOLD);
    SDL_GetWindowSize(window,&w,&h);
    float x,y;
    SDL_GetMouseState(&x,&y);
    if(w>0 && h>0) {mouse_x=x*canvas_w/w;mouse_y=y*canvas_h/h;}
    const char* labels[]={NULL,tr("Précédente","Previous"),
        album.paused?tr("Reprendre","Resume"):tr("Pause","Pause"),
        tr("Suivante","Next"),tr("Retour","Back")};
    for(int i=CREDIT_PREVIOUS;i<=CREDIT_RETURN;i++) {
        SDL_FRect rect=credit_button(i);
        bool available=credit_available(i), down=album.pressed==i;
        bool hot=available && inside(rect,mouse_x,mouse_y);
        menu_button_surface(rect,available,down,hot);
        SDL_Color color=menu_control_color(rect,false,available);
        if(gamepad.active && available) {
            const SDL_GamepadButton buttons[]={SDL_GAMEPAD_BUTTON_LEFT_SHOULDER,modern_pad_confirm(&gamepad),
                SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,modern_pad_back(&gamepad)};
            pad_glyph((SDL_FRect){rect.x+10,rect.y+10,32,32},buttons[i-CREDIT_PREVIOUS]);
            rect.x+=36;rect.w-=36;
        }
        button_label(MENU_BUTTON_FONT,labels[i],
            (SDL_FRect){rect.x+10,rect.y+3+(down?1:0),rect.w-20,rect.h-6},true,color);
    }
    drawing_menu_window=false;
    if(!gamepad.active && SDL_GetMouseFocus()==window) draw_art(0,(SDL_FRect){mouse_x,mouse_y,28,35},true);
    SDL_SetRenderLogicalPresentation(renderer,old_w,old_h,old_mode);
}

bool modern_ui_credits(const int* slides,int count,
    bool (*assets)(int,char*,size_t,char*,size_t))
{
    if(!enabled || !single_player_texture || !main_menu_texture || count<=0) return false;
    credit_face_density=0;credit_face_scale=0;
    CreditPage* pages=calloc(count,sizeof(*pages));
    if(!pages) return false;
    int loaded=0;
    for(;loaded<count;loaded++) {
        int slide=slides[loaded];
        if(slide<45 || slide>55) break; /* Custom slide sequences use the module's viewer. */
        pages[loaded].slide=slide;
        char unused[TIG_MAX_PATH];
        assets(slide,unused,sizeof(unused),pages[loaded].voice,sizeof(pages[loaded].voice));
    }
    bool ready=loaded==count && credit_prepare_faces();
    if(ready) {
        modern_pad_barrier(&gamepad);
        album.pages=pages;
        album.original_count=count;
        CreditTeamLayout team_layout;
        album.count=count+((credit_prepare_extra(CREDIT_TEAM,&team_layout)
            && credit_prepare_extra(CREDIT_LOCALIZATIONS,&team_layout))?2:0);
        tig_video_set_slide_overlay(draw_credits);
        gsound_stop_all(25);
        tig_sound_handle_t music=gsound_play_music_indefinitely("sound\\music\\DwarvenMusic.mp3",25);
        bool quit=false;
        while(album.index<album.count && !quit) {
            album.page_started=SDL_GetTicks();
            Uint64 elapsed=0,previous=album.page_started;
            tig_sound_handle_t voice=credit_is_extra() || !pages[album.index].voice[0]?TIG_SOUND_HANDLE_INVALID:gsound_play_voice(pages[album.index].voice,0);
            for(;;) {
                tig_ping();
                modern_pad_sample(&gamepad,SDL_GetKeyboardFocus()==window);
                enum CreditAction pad_action=credit_pad_action(&gamepad);
                modern_pad_clear_edges(&gamepad);
                if(pad_action!=CREDIT_NONE && credit_available(pad_action)) {
                    album.action=pad_action;
                    modern_pad_menu_pulse(&gamepad);
                }
                TigMessage msg;
                while(tig_message_dequeue(&msg)==TIG_OK) {
                    if(msg.type==TIG_MESSAGE_QUIT) {
                        tig_message_enqueue(&msg);
                        quit=true;
                        break;
                    }
                }
                Uint64 now=SDL_GetTicks();
                if(!album.paused) elapsed+=now-previous;
                previous=now;
                enum CreditAction action=album.action;
                album.action=CREDIT_NONE;
                if(quit || action==CREDIT_RETURN) {quit=true;break;}
                if(album.team_unavailable) {
                    /* Optional extra pages cannot displace an original on resize. */
                    album.team_unavailable=false;
                    album.count=album.original_count;
                    album.index=album.original_count-1;
                    album.team_link=(SDL_FRect){0};
                    break;
                }
                if(action==CREDIT_LINK && credit_is_team() && album.team_link.w>0) SDL_OpenURL(CREDIT_TEAM_URL);
                if(action==CREDIT_PAUSE) album.paused=!album.paused;
                if((action==CREDIT_NEXT || action==CREDIT_PREVIOUS) && credit_available(action)) {
                    album.paused=true;
                    album.index+=action==CREDIT_NEXT?1:-1;
                    break;
                }
                if(!album.paused && elapsed>=(credit_is_extra()?30000:10000)
                    && (voice==TIG_SOUND_HANDLE_INVALID || !tig_sound_is_playing(voice))) {
                    album.index++;
                    break;
                }
                tig_video_flip();
                SDL_Delay(10);
            }
            if(voice!=TIG_SOUND_HANDLE_INVALID) tig_sound_destroy(voice);
        }
        tig_video_set_slide_overlay(NULL);
        if(music!=TIG_SOUND_HANDLE_INVALID) tig_sound_destroy(music);
        modern_pad_barrier(&gamepad);
        memset(&album,0,sizeof(album));
        if(!gamepad.active && SDL_GetMouseFocus()==window) {
            SDL_FRect credits=main_menu_plaque(main_menu_bounds(),2);
            int w,h;
            SDL_GetWindowSize(window,&w,&h);
            SDL_WarpMouseInWindow(window,(credits.x+credits.w/2)*w/canvas_w,
                (credits.y+credits.h/2)*h/canvas_h);
        }
    }

    credit_discard_faces();credit_face_density=0;credit_face_scale=0;
    credit_discard_sierra();
    free(pages);
    return ready;
}
