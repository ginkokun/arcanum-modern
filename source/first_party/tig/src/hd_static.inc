static uint32_t hd_over(const unsigned char *p, uint32_t old)
{
    unsigned a = p[3], color = 0;
    for (int i = 0; i < 3; ++i) {
        unsigned bg = (old >> (16 - 8*i)) & 255;
        color = (color << 8) | ((a*p[i] + (255-a)*bg + 127) / 255);
    }
    return color;
}

/* A previously unpaired world contains only Classic samples. Seed before
 * the first accepted draw; never reconstruct a lost or partial backing. */
static bool hd_seed_world(SDL_Surface *s)
{
    const HdTarget *t = hd_target_begin(s, NULL);
    if (!t) return false;
    for (int y = 0; y < t->h; ++y) {
        const uint32_t *p = (uint32_t *)s->pixels + y/2 * (s->pitch/4);
        uint32_t *q = t->pixels + y * (t->pitch/4);
        for (int x = 0; x < t->w; ++x) q[x] = p[x/2];
    }
    hd_target_finish(s,t->order,true);
    return t->valid;
}

static bool hd_pair_art(TigArtCacheEntry *e, const TigArtBlitInfo *b, SDL_Surface *cache)
{
    if ((!hd_static_enabled() && !hd_actor_enabled()) || !hd_targets_enabled() || hd_art_destination || tig_art_bits_per_pixel != 32
        || (b->flags & ~(TIG_ART_BLT_SCRATCH_VALID | TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_FLIP_X)))
        return false;
    int type = tig_art_type(b->art_id);
    bool actor = type == TIG_ART_TYPE_CRITTER || type == TIG_ART_TYPE_MONSTER || type == TIG_ART_TYPE_UNIQUE_NPC;
    if (!actor && type != TIG_ART_TYPE_ROOF && type != TIG_ART_TYPE_SCENERY)
        return false;
    if (type == TIG_ART_TYPE_ROOF && tig_art_id_flags_get(b->art_id)) return false;
    int d = tig_art_id_rotation_get(b->art_id), f = tig_art_id_frame_get(b->art_id);
    int p = tig_art_id_palette_get(b->art_id);
    if (!e->hdr.palette_tbl[p]) p = 0;
    TigPalette *palette = e->hdr.palette_tbl[p];
    if (!palette || !e->palette_tbl[p] || memcmp(palette,e->palette_tbl[p],sizeof(*palette))) return false;
    const HdImage *image = type == TIG_ART_TYPE_SCENERY && !f ? hd_static_frame(e->hdr.hd,p,d) : NULL;
    if (actor) image = hd_action_frame(e->path,e->hdr.hd_stamp,p,d,f);
    /* Plain indexed foreground samples retain the original mask. Cached
     * non-replacements already use the ordered SDL color-key copy. */
    if (!image && cache) return false;
    SDL_Surface *s = hd_art_surface(b->dst_video_buffer);
    SDL_Rect clip;
    const HdTarget *prior = hd_target_get(s);
    if ((!prior && !image) || (prior && !prior->valid) || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)
        || !SDL_GetSurfaceClipRect(s,&clip) || clip.w != s->w || clip.h != s->h
        || SDL_GetSurfaceColorspace(s) != SDL_COLORSPACE_SRGB || SDL_SurfaceHasColorKey(s)) return false;
    const TigRect *a = b->src_rect, *z = b->dst_rect;
    TigArtFileFrameData *frm = &e->hdr.frames_tbl[d][f];
    int w = frm->width, h = frm->height;
    if (a->width != z->width || a->height != z->height || w <= 0 || h <= 0 || w > 8192 || h > 8192
        || (image && (image->w != w*2 || image->h != h*2))) return false;
    Uint32 key;
    if (cache && (cache->w != w || cache->h != h || SDL_MUSTLOCK(cache) || (cache->flags & SDL_SURFACE_LOCKED)
        || cache->format != SDL_PIXELFORMAT_XRGB8888 || !SDL_GetSurfaceColorKey(cache,&key))) return false;
    /* Intersection in destination space: viewport, request and translated original frame. */
    int64_t ox = (int64_t)z->x-a->x, oy = (int64_t)z->y-a->y;
    int64_t l = SDL_max(0,SDL_max(z->x,ox)), top = SDL_max(0,SDL_max(z->y,oy));
    int64_t r = SDL_min(s->w,SDL_min((int64_t)z->x+z->width,ox+w));
    int64_t bottom = SDL_min(s->h,SDL_min((int64_t)z->y+z->height,oy+h));
    if (l >= r || top >= bottom) {
        hd_art_destination = s; /* indexed no-op still takes a logical lock */
        return true;
    }
    if (!prior && !hd_seed_world(s)) return false;
    const HdTarget *t = hd_target_begin(s,&(TigRect){l,top,r-l,bottom-top});
    if (!t) return false;
    bool flip = !!(b->flags & TIG_ART_BLT_FLIP_X) != !!(tig_art_id_flags_get(b->art_id) & 1);
    for (int y = t->clip.y; y < t->clip.y + t->clip.h; ++y) {
        int v = y - 2*oy;
        uint32_t *row = t->pixels + y*(t->pitch/4);
        for (int x = t->clip.x; x < t->clip.x + t->clip.w; ++x) {
            int u = x - 2*ox;
            if (flip) u = 2*w-1-u;
            /* SDL keys the cached source, never the replacement or indexed path. */
            if (cache && ((uint32_t *)cache->pixels)[v/2 * (cache->pitch/4) + u/2] == key) continue;
            if (actor && image && !e->pixels_tbl[d][f][(v/2)*w + u/2]) continue;
            if (image) row[x] = hd_over(image->rgba + 4*(image->w*v + u), row[x]);
            else {
                uint8_t index = e->pixels_tbl[d][f][(v/2)*w + u/2];
                if (index) row[x] = palette->colors[index];
            }
        }
    }
    hd_target_finish(s,t->order,false);
    hd_art_destination = s;
    return true;
}

static int hd_art_complete(int rc)
{
    if (rc != TIG_OK) {
        hd_write(NULL,hd_art_destination,false,false);
        hd_targets_reject();
    }
    hd_art_destination = NULL;
    return rc;
}
