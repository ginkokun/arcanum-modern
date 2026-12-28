/* Keep the layer in town-map space. Panning and zooming only change the crop. */
static bool map_exits_visible=true;
static ModernMapExits* map_exits;
static SDL_Texture* map_exit_layer;
static int map_exit_town, map_exit_map;
static const SDL_Color map_exit_blue={90,143,255,255};
static const SDL_Color map_exit_tint={28,65,255,63};

static void map_exits_clear(void)
{
    SDL_DestroyTexture(map_exit_layer);map_exit_layer=NULL;
    free(map_exits);map_exits=NULL;
    map_exit_town=map_exit_map=0;
}

static SDL_Texture* map_exit_texture(int width,int height)
{
    float ratio=fminf(1,1280.0f/fmaxf(width,height));
    int w=(int)ceilf(width*ratio),h=(int)ceilf(height*ratio);
    if(w<1 || h<1)return NULL;
    SDL_Surface* surface=SDL_CreateSurface(w,h,SDL_PIXELFORMAT_RGBA32);
    if(!surface)return NULL;
    for(int y=0;y<h;y++){
        SDL_Color* row=(SDL_Color*)((Uint8*)surface->pixels+y*surface->pitch);
        for(int x=0;x<w;x++){
            int mx=(int)(((int64_t)x*2+1)*width/(2*w));
            int my=(int)(((int64_t)y*2+1)*height/(2*h));
            if(modern_map_zone(map_exits,mx,my)==MAP_EXIT)row[x]=map_exit_tint;
        }
    }
    SDL_Texture* texture=SDL_CreateTextureFromSurface(renderer,surface);
    SDL_DestroySurface(surface);
    if(texture)SDL_SetTextureBlendMode(texture,SDL_BLENDMODE_BLEND);
    return texture;
}

static void map_exits_prepare(const ModernMap* map,bool local)
{
    if(map_exit_town && (!local || map->townmap!=map_exit_town || map->map!=map_exit_map))map_exits_clear();
    if(!local || !map->townmap || map_exit_town)return;
    map_exit_town=map->townmap;map_exit_map=map->map;
    map_exits=modern_map_exits_create();
}

/* Brass compass, blue north needle when the travel layer is active. */
static void map_compass(float x,float y,float radius,bool active)
{
    SDL_FPoint rim[33];
    for(int i=0;i<=32;i++) {
        float a=i*.19634954f;
        rim[i]=(SDL_FPoint){x+radius*cosf(a),y+radius*sinf(a)};
    }
    SDL_SetRenderDrawColor(renderer,211,167,84,255);
    SDL_RenderLines(renderer,rim,33);
    for(int i=0;i<4;i++) {
        float a=i*1.57079633f;
        SDL_RenderLine(renderer,x+cosf(a)*radius*.72f,y+sinf(a)*radius*.72f,
            x+cosf(a)*(radius+2),y+sinf(a)*(radius+2));
    }
    SDL_FColor needle=active?(SDL_FColor){map_exit_blue.r/255.f,map_exit_blue.g/255.f,map_exit_blue.b/255.f,1}
        :(SDL_FColor){.91f,.74f,.42f,1};
    SDL_FColor brass={.88f,.64f,.29f,1},shade={.51f,.31f,.12f,1};
    float a=radius*.60f,b=radius*.94f,c=radius*.28f;
    SDL_Vertex points[]={
        {{x+a,y-b},needle,{0,0}},{{x-c,y-c*.64f},needle,{0,0}},{{x+c,y+c*.64f},needle,{0,0}},
        {{x-a,y+b},brass,{0,0}},{{x-c,y-c*.64f},shade,{0,0}},{{x+c,y+c*.64f},brass,{0,0}}};
    SDL_RenderGeometry(renderer,NULL,points,6,NULL,0);
    fill((SDL_FRect){x-1,y-1,3,3},(SDL_Color){52,32,14,255});
}

static void map_exit_borders(const ModernMap* map,SDL_FRect dest,float scale)
{
    ModernMapEdge edge;
    int cursor=0;
    while(modern_map_exit_edge(map_exits,&cursor,&edge)) {
        float x=dest.x+(edge.x-map->offset_x)*scale,y=dest.y+(edge.y-map->offset_y)*scale;
        float dx=edge.dx*scale,dy=edge.dy*scale;
        if(y>dest.y+dest.h || y+dy<dest.y || fmaxf(x,x+dx)<dest.x || fminf(x,x+dx)>dest.x+dest.w)continue;
        int count=(int)fmaxf(1,roundf(fabsf(dx)/13));
        for(int n=0;n<count;n++) {
            float t=(n+.5f)/count;
            if(!(edge.open&((uint64_t)1<<(int)(t*64))))continue;
            float cx=x+t*dx,cy=y+t*dy;
            if(cx<dest.x-8 || cx>dest.x+dest.w+8 || cy<dest.y-8 || cy>dest.y+dest.h+8)continue;
            float ax=dx*.30f/count,ay=dy*.30f/count;
            SDL_SetRenderDrawColor(renderer,28,21,6,205);
            SDL_RenderLine(renderer,cx-ax,cy-ay+1,cx+ax,cy+ay+1);
            SDL_SetRenderDrawColor(renderer,245,206,125,235);
            SDL_RenderLine(renderer,cx-ax,cy-ay,cx+ax,cy+ay);
        }
    }
}
