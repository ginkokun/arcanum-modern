/* Button labels use a separate scale from reading text.
 * Fit by wrapping/truncating, never by shrinking the requested character size.
 * Only in the windows of the menu enlarged letters give way before a label is
 * cut, and never below their normal size. */
static char button_overflow_hint[1024];

typedef struct ButtonTextLayout {
    char lines[2][1024];
    SDL_FRect ink[2];
    int count;
    float step, height, top;
    bool shortened;
} ButtonTextLayout;

static SDL_FRect button_text_bounds(int font_id,const char* text)
{
    NativeFont* font=&fonts[font_id];
    float pen=0,left=0,right=0,top=font->size,bottom=0;
    while(*text) {
        int c=codepoint(&text);stbtt_packedchar* g=&font->glyphs[glyph_index(c)];
        if(g->x1>g->x0 && g->y1>g->y0) {
            left=fminf(left,pen+g->xoff/font->density);
            right=fmaxf(right,pen+g->xoff2/font->density);
            top=fminf(top,font->size+g->yoff/font->density);
            bottom=fmaxf(bottom,font->size+g->yoff2/font->density);
        }
        pen+=g->xadvance/font->density;
    }
    return (SDL_FRect){left,top,fmaxf(right,pen)-left,fmaxf(0,bottom-top)};
}

static void button_text_pop(char* text)
{
    size_t n=strlen(text);
    if(n) {do {n--;}while(n && ((unsigned char)text[n]&0xc0)==0x80);text[n]=0;}
}

static bool button_text_fit(int font_id,char* text,float width)
{
    if(button_text_bounds(font_id,text).w<=width)return false;
    char prefix[1024];SDL_strlcpy(prefix,text,sizeof(prefix));
    do {
        button_text_pop(prefix);
        SDL_strlcpy(text,prefix,1024);SDL_strlcat(text,"...",1024);
    } while(*prefix && button_text_bounds(font_id,text).w>width);
    if(button_text_bounds(font_id,text).w>width)text[0]=0;
    return true;
}

static ButtonTextLayout button_text_layout(int font_id,const char* text,float width,float height)
{
    ButtonTextLayout layout={0};layout.count=1;
    /* Copy complete UTF-8 codepoints, including at the buffer boundary. */
    const char* end=text;
    while(*end) {
        const char* next=end;codepoint(&next);
        if(next-text>=(int)sizeof(layout.lines[0])-4)break;
        end=next;
    }
    memcpy(layout.lines[0],text,end-text);layout.lines[0][end-text]=0;
    layout.shortened=*end!=0;
    if(layout.shortened)SDL_strlcat(layout.lines[0],"...",sizeof(layout.lines[0]));
    SDL_FRect full=button_text_bounds(font_id,layout.lines[0]);
    float best=full.w;
    int split=-1;
    if(full.w>width)for(int i=1;layout.lines[0][i];i++) {
        if(layout.lines[0][i]!=' ' || !layout.lines[0][i+1])continue;
        layout.lines[0][i]=0;
        SDL_FRect a=button_text_bounds(font_id,layout.lines[0]);
        SDL_FRect b=button_text_bounds(font_id,layout.lines[0]+i+1);
        layout.lines[0][i]=' ';
        float widest=fmaxf(a.w,b.w);
        if(a.h+b.h+2<=height && widest<best) {best=widest;split=i;}
    }
    if(split>0) {
        SDL_strlcpy(layout.lines[1],layout.lines[0]+split+1,sizeof(layout.lines[1]));
        layout.lines[0][split]=0;layout.count=2;
    }
    for(int i=0;i<layout.count;i++) {
        if(button_text_fit(font_id,layout.lines[i],width))layout.shortened=true;
        layout.ink[i]=button_text_bounds(font_id,layout.lines[i]);
    }
    layout.step=layout.ink[0].h+2;
    layout.height=layout.ink[0].h+(layout.count==2?2+layout.ink[1].h:0);
    layout.top = (height - layout.height) / 2;
    /* Marks such as "*" or "+" have no baseline to share: keep them centered. */
    bool word = false;
    for (const char* c = layout.lines[0]; *c; c++)
        word |= (*c >= '0' && *c <= '9') || ((*c | 32) >= 'a' && (*c | 32) <= 'z') || (unsigned char)*c >= 0x80;
    if (word && layout.count == 1 && layout.height <= height) {
        /* Center one line by its capitals: centering the ink itself lifts "Log"
         * above "Real Time" because of its tail. Leave room for a tail in every
         * label, so that a row of buttons keeps one baseline. */
        SDL_FRect capital = button_text_bounds(font_id, "H"), tail = button_text_bounds(font_id, "Hg");
        float line = (height - capital.h) / 2 - capital.y;
        line = fminf(line, height - tail.y - tail.h);
        layout.top = fmaxf(0, fminf(height - layout.height, line + layout.ink[0].y));
    }
    return layout;
}

static float button_label_scale(int font_id,const char* text,float width,float height,ButtonTextLayout* layout)
{
    int enlarged=font_id>=4?button_scale:text_scale;
    float scale=1,least=(drawing_menu_window || drawing_game_window) && enlarged>100?100.0f/enlarged:1;
    *layout=button_text_layout(font_id,text,width,height);
    /* Two lines that fill a whole button of the menu count as too large as well. The layout is
     * measured in full letters, and the button in the letters as they are drawn. */
    while((layout->shortened || layout->height*scale>height-(layout->count==2 && drawing_menu_window?8:0)) && scale>least) {
        scale=fmaxf(least,scale-.04f);
        *layout=button_text_layout(font_id,text,width/scale,height/scale);
    }
    return scale;
}

static bool button_label(int font_id,const char* text,SDL_FRect rect,bool center,SDL_Color color)
{
    if(!text || !*text || rect.w<=0 || rect.h<=0)return false;
    ButtonTextLayout layout;
    float scale=button_label_scale(font_id,text,rect.w,rect.h,&layout);
    const char* words=text;int first=codepoint(&words);
    if(drawing_game_window && (scale<1 || layout.count==2) && first>=PAD_MARK_FIRST && first<PAD_MARK_FIRST+PAD_MARK_COUNT && *words) {
        /* The sign of a button keeps its size when the words beside it give way, and stands before both of two lines. */
        char sign[8]={0};memcpy(sign,text,words-text);
        while(*words==' ')words++;
        SDL_FRect ink=button_text_bounds(font_id,sign);
        float beside=ink.w+fonts[font_id].size*.25f,wide=0;
        scale=button_label_scale(font_id,words,rect.w-beside,rect.h,&layout);
        for(int i=0;i<layout.count;i++)wide=fmaxf(wide,layout.ink[i].w*scale+1);
        float x=rect.x+(center?fmaxf(0,rect.w-beside-wide)/2:0);
        /* Two lines stay together, clear of the edges. */
        float high=layout.count==2?fminf(rect.h,layout.height*scale+6):rect.h;
        text_draw(font_id,sign,x-ink.x,rect.y+(rect.h-ink.h)/2-ink.y,color);
        return button_label(font_id,words,(SDL_FRect){x+beside,rect.y+(rect.h-high)/2,wide,high},center,color);
    }
    bool clipped=SDL_RenderClipEnabled(renderer);SDL_Rect old_clip,clip;
    SDL_GetRenderClipRect(renderer,&old_clip);
    clip=(SDL_Rect){(int)ceilf(rect.x),(int)ceilf(rect.y),
        (int)floorf(rect.x+rect.w)-(int)ceilf(rect.x),(int)floorf(rect.y+rect.h)-(int)ceilf(rect.y)};
    if(drawing_game_window) /* the edge of a letter must not be lost at a place between two units */
        clip=(SDL_Rect){(int)floorf(rect.x),(int)floorf(rect.y),(int)ceilf(rect.x+rect.w)-(int)floorf(rect.x),(int)ceilf(rect.y+rect.h)-(int)floorf(rect.y)};
    if(clipped)SDL_GetRectIntersection(&clip,&old_clip,&clip);
    SDL_SetRenderClipRect(renderer,&clip);
    if(drawing_game_window && layout.count==2) {
        /* Two lines of a name stand as far apart as the place allows, up to the pitch of a text. */
        float more=fmaxf(0,fminf(fonts[font_id].size*1.08f-layout.step,rect.h/scale-layout.height-4));
        layout.step+=more;layout.top-=more/2;
    }
    float y = rect.y + layout.top * scale;
    for(int i=0;i<layout.count;i++) {
        SDL_FRect ink=layout.ink[i];
        text_draw_scaled(font_id,layout.lines[i],rect.x+(center?(rect.w-ink.w*scale)/2:0)-ink.x*scale,
            y-ink.y*scale,color,scale);
        y+=layout.step*scale;
    }
    SDL_SetRenderClipRect(renderer,clipped?&old_clip:NULL);
    if(layout.shortened && inside(rect,mouse_x,mouse_y))
        SDL_strlcpy(button_overflow_hint,text,sizeof(button_overflow_hint));
    return layout.shortened;
}
