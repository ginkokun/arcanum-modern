/* Town maps without the generated HD cache are drawn from the game's own
 * 256 x 256 tiles. Big towns have thousands (Caladon 3193, Tarant 6191), and
 * zooming out brings them all into view at once. Converting each on first
 * sight on the UI thread stalled the game, and keeping every full-size
 * texture took hundreds of megabytes. So:
 * - convert for at most MAP_BITMAP_FRAME_BUDGET_NS per frame (always at least
 *   one tile) and let later frames fill in the rest;
 * - zoomed out, draw 1/4-size copies of the tiles;
 * - keep at most MAP_BITMAP_FULL_LIMIT full-size tiles, evicting the least
 *   recently drawn;
 * - while a tile's texture for this zoom is missing, draw its other size. */
#define MAP_BITMAP_FRAME_BUDGET_NS 4000000
#define MAP_BITMAP_FULL_LIMIT 512
#define MAP_BITMAP_SMALL_DIVISOR 4
/* Use the small copies while they are magnified at most this much. */
#define MAP_BITMAP_SMALL_MAGNIFICATION 1.5f

static SDL_Texture **map_bitmap_tiles,**map_bitmap_small;
static Uint64* map_bitmap_used;
static Uint64 map_bitmap_frame;
static int map_bitmap_count,map_bitmap_full_count,map_bitmap_id=-1;
static int map_bitmap_evicted,map_bitmap_pending;

/* ArcanumModern/map-tiles.log: frames that left visible tiles for later
 * ("budget", at most once per second) and the frame that completed the view
 * ("complete"). Records hold timing and counts only. */
static void map_bitmap_log(const char* event,int townmap,bool small,int converted,int pending,Uint64 elapsed_ns)
{
    static Uint64 last_ms;static bool logged;
    Uint64 now=SDL_GetTicks();
    if(strcmp(event,"complete") && logged && now-last_ms<1000)return;
    last_ms=now;logged=true;
    char line[192];
    snprintf(line,sizeof(line),"ticks_ms=%llu event=%s townmap=%d size=%s converted=%d pending=%d elapsed_us=%llu full=%d evicted=%d",
        (unsigned long long)now,event,townmap,small?"small":"full",converted,pending,
        (unsigned long long)(elapsed_ns/1000),map_bitmap_full_count,map_bitmap_evicted);
    modern_diagnostic_log_append("ArcanumModern/map-tiles.log","ArcanumModern/map-tiles.previous.log",line);
}

static void map_bitmap_clear(void)
{
    for(int i=0;i<map_bitmap_count;i++) {
        SDL_DestroyTexture(map_bitmap_tiles[i]);
        SDL_DestroyTexture(map_bitmap_small[i]);
    }
    free(map_bitmap_tiles);free(map_bitmap_small);free(map_bitmap_used);
    map_bitmap_tiles=map_bitmap_small=NULL;map_bitmap_used=NULL;
    map_bitmap_count=map_bitmap_full_count=map_bitmap_evicted=map_bitmap_pending=0;map_bitmap_id=-1;
}

/* Box-filtered copy of a tile at 1/divisor size; divisor 1 keeps it whole. */
static SDL_Texture* map_bitmap_texture(TigVideoBuffer* buffer,int divisor)
{
    if(!buffer || tig_video_buffer_lock(buffer)!=TIG_OK)return NULL;
    TigVideoBufferData data;SDL_Texture* texture=NULL;
    if(tig_video_buffer_data(buffer,&data)==TIG_OK && data.width>=divisor && data.height>=divisor) {
        int w=data.width/divisor,h=data.height/divisor,area=divisor*divisor;
        Uint32* pixels=malloc((size_t)w*h*sizeof(*pixels));
        if(pixels) {
            for(int y=0;y<h;y++)for(int x=0;x<w;x++) {
                unsigned r=0,g=0,b=0;
                for(int dy=0;dy<divisor;dy++) {
                    const Uint32* row=(const Uint32*)((const unsigned char*)data.pixels+(size_t)(y*divisor+dy)*data.pitch);
                    for(int dx=0;dx<divisor;dx++) {
                        Uint32 c=row[x*divisor+dx];
                        r+=(c>>16)&0xFF;g+=(c>>8)&0xFF;b+=c&0xFF;
                    }
                }
                pixels[y*w+x]=0xFF000000u|(r/area)<<16|(g/area)<<8|(b/area);
            }
            texture=rgba_texture(w,h,pixels);free(pixels);
        }
    }
    tig_video_buffer_unlock(buffer);
    return texture;
}

/* Make room for one more full-size tile: drop the least recently drawn one
 * that this frame has not used. */
static void map_bitmap_evict_full(void)
{
    if(map_bitmap_full_count<MAP_BITMAP_FULL_LIMIT)return;
    int oldest=-1;
    for(int i=0;i<map_bitmap_count;i++)
        if(map_bitmap_tiles[i] && map_bitmap_used[i]!=map_bitmap_frame
            && (oldest<0 || map_bitmap_used[i]<map_bitmap_used[oldest]))oldest=i;
    if(oldest<0)return;
    SDL_DestroyTexture(map_bitmap_tiles[oldest]);map_bitmap_tiles[oldest]=NULL;
    map_bitmap_full_count--;map_bitmap_evicted++;
}

static bool map_bitmap_draw(const ModernMap* map,SDL_FRect dest,float scale)
{
    if(map_bitmap_id!=map->townmap) {
        map_bitmap_clear();
        /* Only publish the count once both texture arrays can be indexed by clear. */
        int count=map_local.columns*map_local.rows;
        map_bitmap_tiles=calloc(count,sizeof(*map_bitmap_tiles));
        map_bitmap_small=calloc(count,sizeof(*map_bitmap_small));
        map_bitmap_used=calloc(count,sizeof(*map_bitmap_used));
        if(!map_bitmap_tiles || !map_bitmap_small || !map_bitmap_used) {
            map_bitmap_log("allocation_failed",map->townmap,false,0,count,0);
            map_bitmap_clear();
            return false;
        }
        map_bitmap_count=count;
        map_bitmap_id=map->townmap;
    }
    map_bitmap_frame++;
    float width=(float)map_local.width/map_local.columns,height=(float)map_local.height/map_local.rows;
    int left=(int)fmaxf(0,floorf(map->offset_x/width));
    int top=(int)fmaxf(0,floorf(map->offset_y/height));
    int right=(int)fminf(map_local.columns,ceilf((map->offset_x+map->width)/width));
    int bottom=(int)fminf(map_local.rows,ceilf((map->offset_y+map->height)/height));
    bool waitable=townmap_is_waitable(map->townmap),ok=true;
    bool small=width*scale<=width/MAP_BITMAP_SMALL_DIVISOR*MAP_BITMAP_SMALL_MAGNIFICATION;
    Uint64 budget_start=SDL_GetTicksNS();bool converted=false;int conversions=0,pending=0;
    SDL_Rect saved_clip;bool clipped=SDL_RenderClipEnabled(renderer);
    SDL_GetRenderClipRect(renderer,&saved_clip);
    SDL_Rect clip={(int)dest.x,(int)dest.y,(int)dest.w,(int)dest.h};
    if(clipped) {
        /* A frame closes the edge: the last part of a unit is still the map. */
        clip.w=(int)ceilf(dest.x+dest.w)-clip.x;clip.h=(int)ceilf(dest.y+dest.h)-clip.y;
        SDL_GetRectIntersection(&clip,&saved_clip,&clip);
    }
    SDL_SetRenderClipRect(renderer,&clip);
    fill(dest,(SDL_Color){0,0,0,255});
    SDL_BlendMode blend;SDL_GetRenderDrawBlendMode(renderer,&blend);
    SDL_SetRenderDrawBlendMode(renderer,SDL_BLENDMODE_BLEND);
    for(int row=top;row<bottom;row++)for(int col=left;col<right;col++) {
        int index=col+row*map_local.columns;
        TigVideoBufferBlitInfo fog={0};
        bool known=waitable || townmap_tile_blit_info(map->townmap,index,&fog);
        if(!known)continue;
        SDL_Texture** wanted=small?&map_bitmap_small[index]:&map_bitmap_tiles[index];
        if(!*wanted && (!converted || SDL_GetTicksNS()-budget_start<MAP_BITMAP_FRAME_BUDGET_NS)) {
            converted=true;conversions++;
            if(!small)map_bitmap_evict_full();
            TigVideoBuffer* buffer=modern_map_local_tile(index);
            if(buffer) {
                *wanted=map_bitmap_texture(buffer,small?MAP_BITMAP_SMALL_DIVISOR:1);
                modern_map_local_tile_release(index);
                if(*wanted && !small)map_bitmap_full_count++;
            }
            if(!*wanted)ok=false;
        } else if(!*wanted)pending++;
        /* Until this zoom's copy exists, show the other one. */
        SDL_Texture* texture=*wanted?*wanted:small?map_bitmap_tiles[index]:map_bitmap_small[index];
        if(!texture)continue;
        if(texture==map_bitmap_tiles[index])map_bitmap_used[index]=map_bitmap_frame;
        SDL_FRect rect={dest.x+(col*width-map->offset_x)*scale,
            dest.y+(row*height-map->offset_y)*scale,width*scale,height*scale};
        rect=map_pixel_rect(rect);
        SDL_RenderTexture(renderer,texture,NULL,&rect);
        if(!fog.flags)continue;
        float xs[4]={rect.x,rect.x+rect.w,rect.x+rect.w,rect.x};
        float ys[4]={rect.y,rect.y,rect.y+rect.h,rect.y+rect.h};
        SDL_Vertex vertices[4];
        for(int i=0;i<4;i++)vertices[i]=(SDL_Vertex){{xs[i],ys[i]},
            {0,0,0,1-tig_color_get_red(fog.lerp_colors[i])/255.0f},{0,0}};
        const int indices[]={0,1,2,0,2,3};
        SDL_RenderGeometry(renderer,NULL,vertices,4,indices,6);
    }
    SDL_SetRenderDrawBlendMode(renderer,blend);
    SDL_SetRenderClipRect(renderer,clipped?&saved_clip:NULL);
    if(pending)map_bitmap_log("budget",map->townmap,small,conversions,pending,SDL_GetTicksNS()-budget_start);
    else if(map_bitmap_pending)map_bitmap_log("complete",map->townmap,small,conversions,0,SDL_GetTicksNS()-budget_start);
    map_bitmap_pending=pending;
    return ok;
}
