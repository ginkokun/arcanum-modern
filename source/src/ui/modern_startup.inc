/* The invitations before a game: a title, a few lines and the choices below them. */
typedef struct StartupLine {
    const char* text;
    SDL_Color color;
    float gap;
    float top, height;
} StartupLine;

static void confirmation_button(SDL_FRect rect,int action,const char* label,int key_choice);
static int startup_key_choice = -1;

/* The first line is the title. The short board is enough for a few lines; more
 * of them, larger letters or a longer language take the next wider one. */
static float startup_lines(StartupLine* lines,int count,SDL_FRect body,float scale,bool draw)
{
    float step=text_line_height(),top=body.y;
    for(int i=1;i<count;i++) {
        if(!lines[i].text)continue;
        if(i>1)top+=lines[i].gap;
        SDL_FRect rect={body.x/scale,top/scale,body.w/scale,0};
        int rows=text_paragraph(0,step,lines[i].text,rect,0,lines[i].color,true);
        rect.h=rows*step+1;
        if(draw)text_paragraph(0,step,lines[i].text,rect,0,lines[i].color,true);
        lines[i].top=top;
        lines[i].height=rows*step*scale;
        top+=lines[i].height;
    }
    return top-body.y;
}

static void draw_startup_panel(StartupLine* lines,int count,SDL_FRect* choices,const char* const* labels,int choice_count)
{
    SDL_FRect bounds=main_menu_bounds();
    float unit=bounds.w/1672,scale=1;
    SDL_FRect body={bounds.x+632*unit,bounds.y+262*unit,408*unit,0};
    float first=(704-72-(choice_count-1)*84)*unit,height=startup_lines(lines,count,body,1,false);
    menu_choice_size=0;
    if(height<=first-262*unit-10 && text_measure(4,lines[0].text)*28/fonts[4].size<=400*unit) {
        menu_short_board(lines[0].text);
        for(int i=0;i<choice_count;i++)choices[i]=(SDL_FRect){bounds.x+645*unit,bounds.y+first+i*84*unit,382*unit,72*unit};
        menu_choice_size=1e9f;
        for(int i=0;i<choice_count;i++)menu_choice_size=fminf(menu_choice_size,menu_label_scale(labels[i],MENU_BOARD_LABEL,menu_board_label_width()));
        body.y+=(first-262*unit-10-height)/2;
    } else {
        MenuWindow m=menu_window(false,lines[0].text);
        for(int i=0;i<choice_count;i++)choices[i]=menu_choice(m,i,choice_count);
        body=(SDL_FRect){m.x,m.y,m.w,0};
        float room=choices[0].y-14-m.y;
        while((height=startup_lines(lines,count,body,scale,false))>room && scale>.5f)scale-=.05f;
        body.y+=fmaxf(0,(room-height)/2);
    }
    float old_x,old_y;
    SDL_GetRenderScale(renderer,&old_x,&old_y);
    if(scale<1)SDL_SetRenderScale(renderer,old_x*scale,old_y*scale);
    startup_lines(lines,count,body,scale,true);
    if(scale<1)SDL_SetRenderScale(renderer,old_x,old_y);
}

static bool startup_key_event(const SDL_Event* event,bool expert)
{
    if(event->type!=SDL_EVENT_KEY_DOWN && event->type!=SDL_EVENT_KEY_UP)return false;
    if(event->type==SDL_EVENT_KEY_UP || event->key.repeat)return true;
    int first=expert?688:680, last=expert?689:682;
    switch(event->key.scancode) {
    case SDL_SCANCODE_ESCAPE: pending_action=expert?683:681;break;
    case SDL_SCANCODE_LEFT: if(expert)startup_key_choice=first;break;
    case SDL_SCANCODE_RIGHT: if(expert)startup_key_choice=last;break;
    case SDL_SCANCODE_UP:
        startup_key_choice=startup_key_choice<=first?last:startup_key_choice-1;
        break;
    case SDL_SCANCODE_DOWN:
    case SDL_SCANCODE_TAB:
        startup_key_choice=startup_key_choice<first || startup_key_choice==last?first:startup_key_choice+1;
        break;
    case SDL_SCANCODE_RETURN:
    case SDL_SCANCODE_KP_ENTER:
        if(expert && startup_key_choice<0)startup_key_choice=first;
        else pending_action=startup_key_choice<0?first:startup_key_choice;
        break;
    default:break;
    }
    return true;
}
