static uint32_t hd_over(const unsigned char *p, uint32_t old)
{
    unsigned a = p[3], color = 0;
    /* Most texels are one of these two, and the result is the same. */
    if (a == 255) return (uint32_t)p[0] << 16 | (uint32_t)p[1] << 8 | p[2];
    if (!a) return old & 0xffffff;
    for (int i = 0; i < 3; ++i) {
        unsigned bg = (old >> (16 - 8*i)) & 255;
        color = (color << 8) | ((a*p[i] + (255-a)*bg + 127) / 255);
    }
    return color;
}

/* World art without an owner. */
static bool hd_static_family(int type)
{
    switch (type) {
    case TIG_ART_TYPE_TILE:
    case TIG_ART_TYPE_WALL:
    case TIG_ART_TYPE_PORTAL:
    case TIG_ART_TYPE_SCENERY:
    case TIG_ART_TYPE_ITEM:
    case TIG_ART_TYPE_CONTAINER:
    case TIG_ART_TYPE_ROOF:
    case TIG_ART_TYPE_FACADE:
    case TIG_ART_TYPE_EYE_CANDY:
        return true;
    default:
        return false;
    }
}

/* An item has other pictures for the inventory; those belong to the interface. */
static bool hd_static_art(tig_art_id_t id)
{
    int type = tig_art_type(id);
    return hd_static_family(type) && (type != TIG_ART_TYPE_ITEM || tig_art_item_id_disposition_get(id) == TIG_ART_ITEM_DISPOSITION_GROUND);
}

/* Draws that show the HD image: the plain ones here, and those that
 * hd_effect_art lights, thins out or adds to the picture below. */
enum {
    HD_LIGHT = TIG_ART_BLT_BLEND_COLOR_ANY,
    HD_STIPPLE = TIG_ART_BLT_BLEND_ALPHA_STIPPLE_S | TIG_ART_BLT_BLEND_ALPHA_STIPPLE_D,
};
/* Flags only: the rectangles of a queued draw are not valid yet. */
static bool hd_static_draws(const TigArtBlitInfo* b)
{
    unsigned drawn = TIG_ART_BLT_FLIP_X | TIG_ART_BLT_SCRATCH_VALID | TIG_ART_BLT_PALETTE_ORIGINAL;
    if (hd_ambient_enabled()) drawn |= TIG_ART_BLT_PALETTE_OVERRIDE | HD_LIGHT | HD_STIPPLE | TIG_ART_BLT_BLEND_ADD;
    return !(b->flags & ~drawn);
}

static bool hd_ambient_family(int type)
{
    return hd_static_family(type) || type == TIG_ART_TYPE_CRITTER
        || type == TIG_ART_TYPE_UNIQUE_NPC || type == TIG_ART_TYPE_MONSTER;
}

/* Validate both before pinning and at draw; never mutate pinned straight RGBA. */
static bool hd_palette_tint(const TigArtCacheEntry* entry, int p, int type, unsigned* rgb)
{
    const TigPalette *src = entry->hdr.palette_tbl[p], *dst = entry->palette_tbl[p];
    if (!src || !dst) return false;
    *rgb = 0xffffff;
    if (!hd_ambient_enabled() || !hd_ambient_family(type)) return !memcmp(src, dst, sizeof(*src));
    const HdAmbient* a = &entry->hdr.ambient[p];
    if (a->generation != ambient_generation || a->kind == HD_UNKNOWN) return false;
    /* A plain source can be shared across types in the cache. An adjusted
     * palette must instead come from this same supported outdoor family. */
    if (a->kind == HD_UNLIT) return !memcmp(src, dst, sizeof(*src));
    if (a->type != type) return false;
    if (a->rgb == 0xffffff) return !memcmp(src, dst, sizeof(*src));
    for (unsigned i = 0; i < 256; ++i)
        if (tig_color_mul(src->colors[i], a->rgb) != dst->colors[i]) return false;
    *rgb = a->rgb;
    return true;
}

/* A previously unpaired world contains only Classic samples. Seed before
 * the first accepted draw; never reconstruct a lost or partial backing. */
static bool hd_seed_world(SDL_Surface *s)
{
    return hd_target_seed_original(s);
}

/* Optional, per-present diagnostic; no resource paths or frame data.
 * Count attempts for enabled replacement families, not indexed foreground.
 * Draws and publication are deliberately distinct (a later write may reject). */
typedef struct {
    unsigned flags, override, palette, missing, geometry, target, clipped, masked, sampled, tinted;
} AmbientCounts;
static AmbientCounts ambient_counts;
static bool ambient_stats;
static unsigned ambient_remaining;
void hd_ambient_stats_begin(void)
{
    const char* opt = SDL_getenv("ARC_HD_AMBIENT_STATS");
    ambient_stats = opt && !strcmp(opt, "1");
    ambient_remaining = 8192;
    ambient_counts = (AmbientCounts) { 0 };
}

void hd_ambient_present(uint64_t serial, int reason, bool requested, bool shown)
{
    if (!ambient_stats) return;
    if (!ambient_remaining || !serial) {
        fprintf(stderr, "{\"event\":\"ambient_invalid\",\"reason\":%d}\n", serial ? -1 : reason);
        ambient_stats = false;
        return;
    }
    --ambient_remaining;
    AmbientCounts c = ambient_counts;
    {
        unsigned attempts = c.flags + c.override + c.palette + c.missing + c.geometry + c.target + c.clipped + c.masked + c.sampled;
        fprintf(stderr, "{\"event\":\"ambient_world\",\"serial\":%llu,\"requested\":%d,\"hd\":%d,\"reason\":%d,"
                        "\"attempts\":%u,\"rejected\":{\"flags\":%u,\"override\":%u,\"palette\":%u,\"missing\":%u,"
                        "\"geometry\":%u,\"target\":%u,\"clipped\":%u,\"masked\":%u},\"sampled\":%u,\"tinted\":%u,"
                        "\"peak_backing_bytes\":%zu}\n",
            (unsigned long long)serial, requested, shown, reason, attempts, c.flags, c.override, c.palette,
            c.missing, c.geometry, c.target, c.clipped, c.masked, c.sampled, c.tinted, hd_targets_peak_bytes());
    }
    ambient_counts = (AmbientCounts) { 0 };
}

/* Light near an object reaches a sprite as an override palette: the original
 * one times a single colour. Find that colour and prove it for all 256
 * entries. Any other palette (a petrified creature) has none. */
static bool hd_override_tint(const TigPalette* src, const TigPalette* dst, unsigned* rgb)
{
    if (!src || !dst) return false;
    *rgb = 0;
    for (int shift = 0; shift < 24; shift += 8) {
        unsigned best = 0, c, i;
        for (i = 1; i < 256; ++i)
            if (((src->colors[i] >> shift) & 255) > ((src->colors[best] >> shift) & 255)) best = i;
        unsigned row = 256 * ((src->colors[best] >> shift) & 255), lit = (dst->colors[best] >> shift) & 255;
        for (c = 256; c-- > 0;) {
            if (tig_color_mult_table[row + c] != lit) continue;
            for (i = 0; i < 256; ++i)
                if (tig_color_mult_table[256 * ((src->colors[i] >> shift) & 255) + c] != ((dst->colors[i] >> shift) & 255)) break;
            if (i == 256) break;
        }
        if (c > 255) return false;
        *rgb |= c << shift;
    }
    return true;
}

static bool hd_pair_art(TigArtCacheEntry *e, const TigArtBlitInfo *b, SDL_Surface *cache)
{
    if ((!hd_static_enabled() && !hd_actor_enabled()) || !hd_targets_enabled() || hd_art_destination || tig_art_bits_per_pixel != 32)
        return false;
    int type = tig_art_type(b->art_id);
    bool actor = type == TIG_ART_TYPE_CRITTER || type == TIG_ART_TYPE_MONSTER || type == TIG_ART_TYPE_UNIQUE_NPC;
    bool eligible = actor ? hd_actor_enabled() : hd_static_art(b->art_id) && hd_static_enabled();
    bool count = eligible && ambient_stats;
    bool override = eligible && hd_ambient_enabled() && (b->flags & TIG_ART_BLT_PALETTE_OVERRIDE);
    unsigned plain = TIG_ART_BLT_SCRATCH_VALID | TIG_ART_BLT_PALETTE_ORIGINAL | TIG_ART_BLT_FLIP_X;
    if (override) plain |= TIG_ART_BLT_PALETTE_OVERRIDE;
    if (b->flags & ~plain) {
        /* hd_effect_art draws the original sprite into the HD frame instead. */
        if (count) {
            if (b->flags & TIG_ART_BLT_PALETTE_OVERRIDE)
                ++ambient_counts.override;
            else
                ++ambient_counts.flags;
        }
        return false;
    }
    if (!actor && !hd_static_art(b->art_id)) return false;
    int d = tig_art_id_rotation_get(b->art_id), f = art_frame_bound(tig_art_id_frame_get(b->art_id), e->hdr.num_frames);
    int p = tig_art_id_palette_get(b->art_id);
    bool mirrored = tig_art_id_flags_get(b->art_id) & 1;
    /* The same choices as art_get_video_buffer makes for its cached copy. */
    if (cache && type == TIG_ART_TYPE_ROOF) {
        f = art_frame_bound(f, 9);
        mirrored = mirrored && f < 4;
        p = mirrored;
    } else if (cache && (type == TIG_ART_TYPE_WALL || type == TIG_ART_TYPE_PORTAL)) {
        /* An odd rotation also changes the mirror flag and the palette. */
        if (d & 1) {
            tig_art_id_t even = tig_art_id_rotation_set(b->art_id, d - 1);
            d = tig_art_id_rotation_get(even);
            p = tig_art_id_palette_get(even);
            mirrored = tig_art_id_flags_get(even) & 1;
        }
    }
    if (!e->hdr.palette_tbl[p]) p = 0;
    TigPalette *palette = e->hdr.palette_tbl[p];
    unsigned tint;
    if (override) {
        if (!hd_override_tint(palette, b->palette, &tint)) {
            if (count) ++ambient_counts.override;
            return false;
        }
    } else if (!hd_palette_tint(e, p, type, &tint)) {
        /* Returning false alone can still copy cached Classic over prior HD. */
        if (count) ++ambient_counts.palette;
#ifdef ARC_BENCH_SCENARIO_LINUX
        if (eligible) bench_f1_count(F1_PALETTE);
#endif
        /* Ground lies below everything else, so its doubled original is safe. */
        if (eligible && type != TIG_ART_TYPE_TILE && type != TIG_ART_TYPE_FACADE && hd_ambient_enabled()) hd_targets_reject();
        return false;
    }
    if (override)
        palette = b->palette;
    else if (b->flags & TIG_ART_BLT_PALETTE_ORIGINAL)
        tint = 0xffffff;
    else
        palette = e->palette_tbl[p]; /* indexed foreground is already lit */
    const HdImage* image = actor ? NULL : hd_static_frame(e->hdr.hd, p, d, f);
    if (actor) image = hd_action_frame(e->path,e->hdr.hd_stamp,p,d,f);
    /* Plain indexed foreground samples retain the original mask. Cached
     * non-replacements already use the ordered SDL color-key copy. */
    if (count && !image) ++ambient_counts.missing;
    count = count && image;
    if (!image && (cache || override)) return false;
    SDL_Surface *s = hd_art_surface(b->dst_video_buffer);
    SDL_Rect clip;
    const HdTarget *prior = hd_target_get(s);
    if ((!prior && !image) || (prior && !prior->valid) || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)
        || !SDL_GetSurfaceClipRect(s,&clip) || clip.w != s->w || clip.h != s->h
        || SDL_GetSurfaceColorspace(s) != SDL_COLORSPACE_SRGB || SDL_SurfaceHasColorKey(s)) {
        if (count) ++ambient_counts.target;
        return false;
    }
    const TigRect *a = b->src_rect, *z = b->dst_rect;
    TigArtFileFrameData *frm = &e->hdr.frames_tbl[d][f];
    int w = frm->width, h = frm->height;
    if (a->width != z->width || a->height != z->height || w <= 0 || h <= 0 || w > 8192 || h > 8192
        || (image && (image->w != w * 2 || image->h != h * 2))) {
        if (count) ++ambient_counts.geometry;
        return false;
    }
    Uint32 key;
    if (cache && (cache->w != w || cache->h != h || SDL_MUSTLOCK(cache) || (cache->flags & SDL_SURFACE_LOCKED) || cache->format != SDL_PIXELFORMAT_XRGB8888 || !SDL_GetSurfaceColorKey(cache, &key))) {
        if (count) ++ambient_counts.geometry;
        return false;
    }
    /* Intersection in destination space: viewport, request and translated original frame. */
    int64_t ox = (int64_t)z->x-a->x, oy = (int64_t)z->y-a->y;
    int64_t l = SDL_max(0,SDL_max(z->x,ox)), top = SDL_max(0,SDL_max(z->y,oy));
    int64_t r = SDL_min(s->w,SDL_min((int64_t)z->x+z->width,ox+w));
    int64_t bottom = SDL_min(s->h,SDL_min((int64_t)z->y+z->height,oy+h));
    if (l >= r || top >= bottom) {
        if (count) ++ambient_counts.clipped;
        hd_art_destination = s; /* indexed no-op still takes a logical lock */
        return true;
    }
    if (!prior && !hd_seed_world(s)) {
        if (count) ++ambient_counts.target;
        return false;
    }
    const HdTarget *t = hd_target_begin(s,&(TigRect){l,top,r-l,bottom-top});
    if (!t) {
        if (count) ++ambient_counts.target;
        return false;
    }
    bool sampled = false;
    bool flip = !!(b->flags & TIG_ART_BLT_FLIP_X) != mirrored;
    /* One draw has one tint, so three short tables replace a lookup in the
     * large shared one for every texel. */
    unsigned char lit[3][256];
    if (image)
        for (int c = 0; c < 3; ++c)
            for (int k = 0; k < 256; ++k)
                lit[c][k] = tint == 0xffffff ? k : tig_color_mult_table[256 * k + ((tint >> (16 - 8 * c)) & 255)];
    /* The clip has whole logical pixels: decide once for each, then draw its
     * two texels in this row. A zoom step redraws tens of millions of them. */
    int first = t->clip.x / 2, last = (t->clip.x + t->clip.w) / 2;
    for (int y = t->clip.y; y < t->clip.y + t->clip.h; ++y) {
        int v = (int)(y - 2 * oy);
        uint32_t *row = t->pixels + y*(t->pitch/4);
        const uint8_t* indexes = e->pixels_tbl[d][f] + (v / 2) * w;
        /* SDL keys the cached source, never the replacement or indexed path.
         * Mirrored art is already mirrored there. */
        const uint32_t* cached = cache ? (const uint32_t*)cache->pixels + v / 2 * (cache->pitch / 4) : NULL;
        const unsigned char* texels = image ? image->rgba + 4 * (size_t)image->w * v : NULL;
        for (int x = first; x < last; ++x) {
            int c = (int)(x - ox), u = flip ? w - 1 - c : c;
            if (cached && cached[c] == key) continue;
            if (!image) {
                if (indexes[u]) row[2 * x] = row[2 * x + 1] = palette->colors[indexes[u]];
                continue;
            }
            if ((actor || override) && !indexes[u]) continue;
            for (int k = 0; k < 2; ++k) {
                const unsigned char* sample = texels + 4 * (2 * u + (flip ? 1 - k : k));
                if (!sample[3]) continue;
                sampled = true;
                row[2 * x + k] = hd_over((unsigned char[4]) { lit[0][sample[0]], lit[1][sample[1]], lit[2][sample[2]], sample[3] }, row[2 * x + k]);
            }
        }
    }
#ifdef ARC_BENCH_SCENARIO_LINUX
    if (eligible && sampled) {
        bench_f1_count(F1_SAMPLED);
        if (tint != 0xffffff) bench_f1_count(F1_TINTED);
    }
#endif
    if (count) {
        if (!sampled)
            ++ambient_counts.masked;
        else {
            ++ambient_counts.sampled;
            if (tint != 0xffffff) ++ambient_counts.tinted;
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
