#ifdef ARC_HD_ROUTE
#include "hd_route.h"

#define ROUTE_STAGE(reason) do { if (observe) hd_route_reason = (reason); } while (0)
#else
#define ROUTE_STAGE(reason) ((void)0)
#endif

static uint32_t hd_over(const unsigned char *p, uint32_t old)
{
    unsigned a = p[3], color = 0;
    for (int i = 0; i < 3; ++i) {
        unsigned bg = (old >> (16 - 8*i)) & 255;
        color = (color << 8) | ((a*p[i] + (255-a)*bg + 127) / 255);
    }
    return color;
}

#if defined(ARC_HD_AMBIENT_POC) || defined(ARC_HD_ROUTE)
static bool hd_ambient_family(int type)
{
    return type == TIG_ART_TYPE_SCENERY || type == TIG_ART_TYPE_CRITTER
        || type == TIG_ART_TYPE_UNIQUE_NPC || type == TIG_ART_TYPE_MONSTER;
}

/* Validate both before pinning and at draw; never mutate pinned straight RGBA. */
static bool hd_palette_tint(const TigArtCacheEntry *entry, int p, int type, unsigned *rgb)
{
    const TigPalette *src = entry->hdr.palette_tbl[p], *dst = entry->palette_tbl[p];
    if (!src || !dst) return false;
    *rgb = 0xffffff;
    if (!hd_ambient_family(type)) return !memcmp(src,dst,sizeof(*src));
    const HdAmbient *a = &entry->hdr.ambient[p];
    if (a->generation != ambient_generation || a->kind == HD_UNKNOWN) return false;
    /* A plain source can be shared across types in the cache. An adjusted
     * palette must instead come from this same supported outdoor family. */
    if (a->kind == HD_UNLIT) return !memcmp(src,dst,sizeof(*src));
    if (a->type != type) return false;
    if (a->rgb == 0xffffff) return !memcmp(src,dst,sizeof(*src));
    for (unsigned i = 0; i < 256; ++i)
        if (tig_color_mul(src->colors[i],a->rgb) != dst->colors[i]) return false;
    *rgb = a->rgb;
    return true;
}
#endif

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
#ifdef ARC_HD_ROUTE
    const bool observe = hd_route_world;
#else
    const bool observe = false;
#endif
    bool pairing = (hd_static_enabled() || hd_actor_enabled()) && hd_targets_enabled();
    ROUTE_STAGE(HR_TARGET);
    if ((!pairing && !observe) || hd_art_destination || tig_art_bits_per_pixel != 32) return false;
    if (b->flags & ~(TIG_ART_BLT_SCRATCH_VALID | TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_FLIP_X)) {
        ROUTE_STAGE(b->flags & TIG_ART_BLT_PALETTE_OVERRIDE ? HR_OVERRIDE :
            b->flags & TIG_ART_BLT_BLEND_COLOR_ANY ? HR_COLOR :
            b->flags & TIG_ART_BLT_BLEND_ANY ? HR_BLEND : HR_FLAGS);
#ifdef ARC_HD_AMBIENT_POC
        /* An early override cannot be proven equivalent by seeding Classic later. */
        if (pairing && hd_ambient_family(tig_art_type(b->art_id))) hd_targets_reject();
#endif
        return false;
    }
    int type = tig_art_type(b->art_id);
    bool actor = type == TIG_ART_TYPE_CRITTER || type == TIG_ART_TYPE_MONSTER || type == TIG_ART_TYPE_UNIQUE_NPC;
    if (!actor && type != TIG_ART_TYPE_ROOF && type != TIG_ART_TYPE_SCENERY)
        return false;
    if (type == TIG_ART_TYPE_ROOF && tig_art_id_flags_get(b->art_id)) return false;
    int d = tig_art_id_rotation_get(b->art_id), f = tig_art_id_frame_get(b->art_id);
    int p = tig_art_id_palette_get(b->art_id);
    if (!e->hdr.palette_tbl[p]) p = 0;
    TigPalette *palette = e->hdr.palette_tbl[p];
    ROUTE_STAGE(HR_NO_PALETTE);
    bool missing = !palette || !e->palette_tbl[p];
    if (!missing) ROUTE_STAGE(HR_CHANGED);
#if defined(ARC_HD_AMBIENT_POC) || defined(ARC_HD_ROUTE)
    unsigned tint;
    bool witnessed = hd_palette_tint(e,p,type,&tint);
#endif
#ifdef ARC_HD_AMBIENT_POC
    if (pairing) {
        if (!witnessed) {
            /* Returning false alone can still copy cached Classic over prior HD. */
            if (hd_ambient_family(type)) hd_targets_reject();
            return false;
        }
        if (b->flags & TIG_ART_BLT_PALETTE_ORIGINAL) tint = 0xffffff;
        else palette = e->palette_tbl[p]; /* indexed foreground is already lit */
    } else
#endif
    if (missing) return false;
    else if (memcmp(palette,e->palette_tbl[p],sizeof(*palette))) {
#ifdef ARC_HD_ROUTE
        /* No-store Classic prepass only. Never count this as an admitted draw. */
        if (!observe || pairing || hd_groups_enabled() || (!actor && type != TIG_ART_TYPE_SCENERY)) return false;
        if (b->flags & TIG_ART_BLT_PALETTE_ORIGINAL) hd_route_shadow = HS_SOURCE;
        else if (witnessed) hd_route_shadow = HS_AMBIENT;
        else return false;
#else
        return false;
#endif
    }
    const HdImage *image = type == TIG_ART_TYPE_SCENERY && !f ? hd_static_frame(e->hdr.hd,p,d) : NULL;
    if (actor && pairing) image = hd_action_frame(e->path,e->hdr.hd_stamp,p,d,f);
    /* Plain indexed foreground samples retain the original mask. Cached
     * non-replacements already use the ordered SDL color-key copy. */
    bool skip = !pairing || (!image && cache);
    if (skip && !observe) return false;
    SDL_Surface *s = hd_art_surface(b->dst_video_buffer);
    SDL_Rect clip;
    const HdTarget *prior = skip ? NULL : hd_target_get(s);
    skip |= !prior && !image;
    ROUTE_STAGE(HR_SURFACE);
    if ((skip && !observe) || (prior && !prior->valid) || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)
        || !SDL_GetSurfaceClipRect(s,&clip) || clip.w != s->w || clip.h != s->h
        || SDL_GetSurfaceColorspace(s) != SDL_COLORSPACE_SRGB || SDL_SurfaceHasColorKey(s)) return false;
    const TigRect *a = b->src_rect, *z = b->dst_rect;
    TigArtFileFrameData *frm = &e->hdr.frames_tbl[d][f];
    int w = frm->width, h = frm->height;
    ROUTE_STAGE(HR_SCALE);
    if (a->width != z->width || a->height != z->height) return false;
    ROUTE_STAGE(HR_SHAPE);
    if (w <= 0 || h <= 0 || w > 8192 || h > 8192
        || (image && (image->w != w*2 || image->h != h*2))) return false;
    ROUTE_STAGE(HR_CACHE);
    Uint32 key;
    if (cache && (cache->w != w || cache->h != h || SDL_MUSTLOCK(cache) || (cache->flags & SDL_SURFACE_LOCKED)
        || cache->format != SDL_PIXELFORMAT_XRGB8888 || !SDL_GetSurfaceColorKey(cache,&key))) return false;
    /* Intersection in destination space: viewport, request and translated original frame. */
    int64_t ox = (int64_t)z->x-a->x, oy = (int64_t)z->y-a->y;
    int64_t l = SDL_max(0,SDL_max(z->x,ox)), top = SDL_max(0,SDL_max(z->y,oy));
    int64_t r = SDL_min(s->w,SDL_min((int64_t)z->x+z->width,ox+w));
    int64_t bottom = SDL_min(s->h,SDL_min((int64_t)z->y+z->height,oy+h));
#ifdef ARC_HD_ROUTE
    /* Reuse the physical path's palette, geometry and clip checks even in Classic.
     * Never create a target or touch an action pin just for observation. */
    if (observe) {
        if (l >= r || top >= bottom) hd_route_reason = HR_CLIP;
        else if ((!actor && (type != TIG_ART_TYPE_SCENERY || f || e->hdr.num_frames != 1))
            || e->hdr.num_frames < 1 || e->hdr.num_frames > 4096 || f < 0 || f >= e->hdr.num_frames)
            hd_route_reason = HR_SEQUENCE;
        else if (e->hdr.fps < 1 || e->hdr.fps > 1000 || e->hdr.action_frame < -1 || e->hdr.action_frame >= e->hdr.num_frames)
            hd_route_reason = HR_TIMING;
        else hd_route_candidate(e->path, e->hdr.hd_stamp, actor, p, (e->hdr.flags & TIG_ART_0x01) ? 1 : 8,
                e->hdr.num_frames, d, f, w, h);
    }
    if (skip) return false;
#endif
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
            if (image) {
                const unsigned char *sample = image->rgba + 4*(image->w*v + u);
#ifdef ARC_HD_AMBIENT_POC
                unsigned char lit[4];
                if (tint != 0xffffff) {
                    for (int c = 0; c < 3; ++c)
                        lit[c] = tig_color_mult_table[256*sample[c] + ((tint >> (16-8*c)) & 255)];
                    lit[3] = sample[3];
                    sample = lit;
                }
#endif
#ifdef ARC_HD_ROUTE
                if (observe && sample[3]) {
                    hd_route_sample = true;
#ifdef ARC_HD_AMBIENT_POC
                    if (tint != 0xffffff) hd_route_lit = true;
#endif
                }
#endif
                row[x] = hd_over(sample, row[x]);
            } else {
                uint8_t index = e->pixels_tbl[d][f][(v/2)*w + u/2];
                if (index) row[x] = palette->colors[index];
            }
        }
    }
    hd_target_finish(s,t->order,false);
    hd_art_destination = s;
    return true;
}

#undef ROUTE_STAGE

static int hd_art_complete(int rc)
{
    if (rc != TIG_OK) {
        hd_write(NULL,hd_art_destination,false,false);
        hd_targets_reject();
    }
    hd_art_destination = NULL;
    return rc;
}
