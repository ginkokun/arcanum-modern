/* The answers of every question the menu asks. */
static void confirmation_button_face(SDL_FRect rect,const char* label,bool hot,bool pressed)
{
    if(!main_menu_texture) {
        fill(rect,(SDL_Color){54,38,21,255});
        outline(rect,hot?GOLD:MUTED);
    } else menu_button_surface(rect,true,pressed,hot);
    if(fonts[4].texture && menu_choice_size>0)menu_label(rect,label,hot?UI_RED:MENU_IVORY,pressed,menu_choice_size);
    else button_label(MENU_BUTTON_FONT,label,(SDL_FRect){rect.x+20,rect.y+3+(pressed?1:0),rect.w-40,rect.h-6},true,hot?UI_RED:MENU_IVORY);
}

static void confirmation_button(SDL_FRect rect,int action,const char* label,int key_choice)
{
    bool focus=gamepad.active && gamepad.enabled && gamepad.device && !pad_cursor_mode;
    int selected=pad_draw_context==pad_screen() && pad_focus_index>=0
        ?pad_focus_nodes[pad_focus_index].action:450;
    bool hot=focus?selected==action:inside(rect,mouse_x,mouse_y);
    if(!focus && key_choice>=0)hot=key_choice==action;
    bool pressed=hot && pressed_action==action;
    confirmation_button_face(rect, label, hot && !focus, pressed);
    if (hot && focus) focus_glow(rect, main_menu_texture ? BRASS_WINDOW : BRASS_NONE);
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){rect,action,true};
}

/* A question stands on the short board above its two answers. When large letters
 * or a long language need more room, it moves to the next wider board. */
static void draw_choice(const char* question,const char* left,const char* right)
{
    SDL_FRect bounds=main_menu_bounds();
    float scale=bounds.w/1672,step=40*text_scale/100.0f,room=(536-330)*scale;
    SDL_FRect body={bounds.x+632*scale,bounds.y+330*scale,408*scale,0},choices[2];
    int font=3,lines=text_paragraph(font,step,question,body,0,MENU_IVORY,true);
    if(lines>3 || lines*step>room) {
        font=2;
        step=32*text_scale/100.0f;
        lines=text_paragraph(font,step,question,body,0,MENU_IVORY,true);
    }
    if(lines*step<=room) {
        menu_short_board(NULL);
        for(int i=0;i<2;i++)choices[i]=menu_board_row(0,3+i);
        menu_choice_size=fminf(menu_label_scale(left,MENU_BOARD_LABEL,menu_board_label_width()),menu_label_scale(right,MENU_BOARD_LABEL,menu_board_label_width()));
    } else {
        MenuWindow m=menu_window(false,NULL);
        body=(SDL_FRect){m.x,m.y,m.w,0};
        lines=text_paragraph(font,step,question,body,0,MENU_IVORY,true);
        for(int i=0;i<2;i++)choices[i]=menu_choice(m,i,2);
        room=choices[0].y-m.y-16;
        menu_choice_size=0;
    }
    body.h=lines*step+1;
    body.y+=fmaxf(0,(room-body.h)/2);
    text_paragraph(font,step,question,body,0,MENU_IVORY,true);
    int key_choice=tutorial_choosing?tutorial_key_choice:-1;
    confirmation_button(choices[0],450,left,key_choice);
    confirmation_button(choices[1],451,right,key_choice);
}
