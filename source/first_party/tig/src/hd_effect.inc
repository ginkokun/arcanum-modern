/* Draws that need the locked art path. The stock blitter computes every pixel,
 * or, for an HD image, the light of every pixel. Only the checkerboard and the
 * sum of an added draw are repeated here; ambient.py compares them with stock. */

/* These modes write a value that depends only on the source texel, and only
 * where its index is not zero and the stipple lets it through. The written
 * texels are repeated 2x2. */
static bool hd_effect_opaque(const TigArtBlitInfo* b)
{
    return !(b->flags & (TIG_ART_BLT_FLIP_Y | (TIG_ART_BLT_BLEND_ALPHA_ANY & ~HD_STIPPLE)))
        && b->src_rect->width == b->dst_rect->width && b->src_rect->height == b->dst_rect->height;
}

/* The HD image for a draw that is lit, stippled or added, or NULL. `tint` is
 * the single colour that the palette of this draw already carries. */
static const HdImage* hd_effect_image(int index, const TigArtBlitInfo* b, unsigned* tint)
{
    const TigArtCacheEntry* e = &tig_art_cache_entries[index];
    if (!hd_static_enabled() || !hd_ambient_enabled() || !hd_static_art(b->art_id) || !hd_static_draws(b)
        || !(b->flags & (HD_LIGHT | HD_STIPPLE | TIG_ART_BLT_BLEND_ADD))
        || b->src_rect->width != b->dst_rect->width || b->src_rect->height != b->dst_rect->height) return NULL;
    int d = tig_art_id_rotation_get(b->art_id), p = tig_art_id_palette_get(b->art_id), f = art_frame_get(index, b->art_id);
    if (!e->hdr.palette_tbl[p]) p = 0;
    const HdImage* image = hd_static_frame(e->hdr.hd, p, d, f);
    const TigArtFileFrameData* frame = &e->hdr.frames_tbl[d][f];
    if (!image || image->w != 2 * frame->width || image->h != 2 * frame->height) return NULL;
    *tint = 0xffffff;
    if (b->flags & TIG_ART_BLT_PALETTE_OVERRIDE) return hd_override_tint(e->hdr.palette_tbl[p], b->palette, tint) ? image : NULL;
    if (b->flags & TIG_ART_BLT_PALETTE_ORIGINAL) return image;
    return hd_palette_tint(e, p, tig_art_type(b->art_id), tint) ? image : NULL;
}

/* White art drawn by the stock blitter is the light itself. Classic is put
 * back, because the caller's own draw may skip or add to these texels. */
static bool hd_effect_light(int index, const TigArtBlitInfo* b, SDL_Surface* s, const HdTarget* t, uint32_t* light)
{
    static TigPalette white;
    int w = t->clip.w / 2, h = t->clip.h / 2, pitch = s->pitch / 4;
    if (!(b->flags & HD_LIGHT)) {
        SDL_memset(light, 0xff, (size_t)w * h * 4);
        return true;
    }
    SDL_memset(&white, 0xff, sizeof(white));
    TigArtBlitInfo lit = *b;
    lit.flags = (b->flags & (HD_LIGHT | TIG_ART_BLT_FLIP_X | TIG_ART_BLT_SCRATCH_VALID)) | TIG_ART_BLT_PALETTE_OVERRIDE;
    lit.palette = &white;
    uint32_t* classic = (uint32_t*)s->pixels + (size_t)(t->clip.y / 2) * pitch + t->clip.x / 2;
    for (int y = 0; y < h; ++y)
        SDL_memcpy(light + (size_t)y * w, classic + (size_t)y * pitch, (size_t)w * 4);
    if (art_blit(index, &lit) != TIG_OK) return false;
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
            uint32_t old = light[(size_t)y * w + x];
            light[(size_t)y * w + x] = classic[(size_t)y * pitch + x];
            classic[(size_t)y * pitch + x] = old;
        }
    return true;
}

static uint32_t hd_effect_lit(const unsigned char* sample, unsigned tint, uint32_t light, uint32_t old, bool add)
{
    unsigned char lit[4] = { 0, 0, 0, sample[3] };
    for (int c = 0; c < 3; ++c) {
        int shift = 16 - 8 * c;
        unsigned value = tig_color_mult_table[256 * sample[c] + ((tint >> shift) & 255)];
        value = tig_color_mult_table[256 * value + ((light >> shift) & 255)];
        /* The same saturating sum as tig_color_add, thinned at soft edges. */
        if (add) value = SDL_min(255, ((old >> shift) & 255) + (value * sample[3] + 127) / 255);
        lit[c] = (unsigned char)value;
    }
    if (add) lit[3] = 255;
    return hd_over(lit, old);
}

/* With an image, `light` holds the colour of every texel inside the clip. */
static void hd_effect_copy(int index, const TigArtBlitInfo* b, SDL_Surface* s, const HdTarget* t, const HdImage* image, unsigned tint, const uint32_t* light)
{
    const TigArtCacheEntry* e = &tig_art_cache_entries[index];
    int d = tig_art_id_rotation_get(b->art_id), f = art_frame_get(index, b->art_id);
    int w = e->hdr.frames_tbl[d][f].width, h = e->hdr.frames_tbl[d][f].height;
    int64_t ox = (int64_t)b->dst_rect->x - b->src_rect->x, oy = (int64_t)b->dst_rect->y - b->src_rect->y;
    const SDL_Rect* c = &t->clip;
    int left = (int)SDL_max(c->x / 2, ox), right = (int)SDL_min((c->x + c->w) / 2, ox + w);
    int top = (int)SDL_max(c->y / 2, oy), bottom = (int)SDL_min((c->y + c->h) / 2, oy + h);
    bool flip = !!(b->flags & TIG_ART_BLT_FLIP_X) != !!(tig_art_id_flags_get(b->art_id) & 1);
    /* A draw lit from four corners ignores the other modes, as in art_blit. */
    bool corners = (b->flags & HD_LIGHT) == TIG_ART_BLT_BLEND_COLOR_LERP;
    bool add = !corners && (b->flags & TIG_ART_BLT_BLEND_ADD);
    /* art_blit adds without a stipple when both are asked for. */
    unsigned stipple = add || corners ? 0 : b->flags & HD_STIPPLE;
    for (int y = top; y < bottom; ++y) {
        const uint32_t* from = (const uint32_t*)((const Uint8*)s->pixels + (size_t)y * s->pitch);
        uint32_t* upper = t->pixels + 2 * y * (t->pitch / 4);
        uint32_t* lower = upper + t->pitch / 4;
        const uint8_t* row = e->pixels_tbl[d][f] + (y - oy) * w;
        for (int x = left; x < right; ++x) {
            int u = (int)(x - ox);
            if (!row[flip ? w - 1 - u : u]) continue;
            /* The checkerboard of art_blit: in the art, or else on the screen. */
            if (stipple && !((stipple & TIG_ART_BLT_BLEND_ALPHA_STIPPLE_S ? u ^ (y - oy) : x ^ y) & 1)) continue;
            if (image) {
                uint32_t color = light[(size_t)(y - c->y / 2) * (c->w / 2) + x - c->x / 2];
                for (int k = 0; k < 4; ++k) {
                    int hx = 2 * u + k % 2;
                    uint32_t* out = (k < 2 ? upper : lower) + 2 * x + k % 2;
                    *out = hd_effect_lit(image->rgba + 4 * ((size_t)image->w * (2 * (y - oy) + k / 2) + (flip ? 2 * w - 1 - hx : hx)), tint, color, *out, add);
                }
                continue;
            }
            upper[2 * x] = upper[2 * x + 1] = lower[2 * x] = lower[2 * x + 1] = from[x];
        }
    }
}

/* Every other mode also depends on the pixel below. The HD copy is four
 * logical planes: each one takes the place of the surface for one stock draw.
 * Classic is restored first, so the caller's own draw is unaffected. */
static int hd_effect_planes(int index, TigArtBlitInfo* b, SDL_Surface* s, const HdTarget* t, uint32_t* saved)
{
    int x0 = t->clip.x / 2, y0 = t->clip.y / 2, w = t->clip.w / 2, h = t->clip.h / 2;
    int pitch = s->pitch / 4, step = t->pitch / 4, rc = TIG_OK;
    uint32_t* classic = (uint32_t*)s->pixels + (size_t)y0 * pitch + x0;
    for (int y = 0; y < h; ++y)
        SDL_memcpy(saved + (size_t)y * w, classic + (size_t)y * pitch, (size_t)w * 4);
    for (int p = 0; p < 4 && rc == TIG_OK; ++p) {
        uint32_t* plane = t->pixels + (size_t)(2 * y0 + p / 2) * step + 2 * x0 + p % 2;
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                classic[(size_t)y * pitch + x] = plane[(size_t)2 * y * step + 2 * x];
        rc = art_blit(index, b);
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                plane[(size_t)2 * y * step + 2 * x] = classic[(size_t)y * pitch + x];
    }
    for (int y = 0; y < h; ++y)
        SDL_memcpy(classic + (size_t)y * pitch, saved + (size_t)y * w, (size_t)w * 4);
    return rc;
}

/* False: nothing was drawn and the caller continues as before. */
static bool hd_effect_art(int index, TigArtBlitInfo* b, int* rc)
{
    if (!hd_targets_enabled() || hd_art_destination || tig_art_bits_per_pixel != 32) return false;
    SDL_Surface* s = hd_art_surface(b->dst_video_buffer);
    const HdTarget* t = hd_target_get(s);
    SDL_Rect clip;
    /* Without a valid HD copy there is nothing to keep in step. */
    if (!t || !t->valid || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)
        || !SDL_GetSurfaceClipRect(s, &clip) || clip.w != s->w || clip.h != s->h) return false;

    TigVideoBufferData data;
    if (tig_video_buffer_data(b->dst_video_buffer, &data) != TIG_OK) return false;
    bool opaque = hd_effect_opaque(b);
    /* The stock blitter stays inside the request. When it scales, rounding can
     * move the result by one pixel. */
    int pad = b->src_rect->width != b->dst_rect->width || b->src_rect->height != b->dst_rect->height;
    const TigRect* z = b->dst_rect;
    int64_t left = SDL_max(0, (int64_t)z->x - pad), top = SDL_max(0, (int64_t)z->y - pad);
    int64_t right = SDL_min(SDL_min(s->w, data.width), (int64_t)z->x + z->width + pad);
    int64_t bottom = SDL_min(SDL_min(s->h, data.height), (int64_t)z->y + z->height + pad);
    bool empty = left >= right || top >= bottom;
    uint32_t* saved = NULL;
    unsigned tint;
    const HdImage* image = hd_effect_image(index, b, &tint);
    if (!empty && (!opaque || image)) {
        saved = SDL_malloc((size_t)(right - left) * (size_t)(bottom - top) * 4);
        if (!saved) return false;
    }
    if (!empty && !hd_target_begin(s, &(TigRect) { left, top, right - left, bottom - top })) {
        SDL_free(saved);
        return false;
    }

    hd_art_destination = s;
    *rc = TIG_OK;
    if (empty || (image && !hd_effect_light(index, b, s, t, saved))) image = NULL;
    if (!empty && !opaque && !image) *rc = hd_effect_planes(index, b, s, t, saved);
    if (*rc == TIG_OK) *rc = art_blit(index, b);
    if (*rc == TIG_OK && !empty) {
        if (opaque || image) hd_effect_copy(index, b, s, t, image, tint, saved);
        hd_target_finish(s, t->order, false);
    }
    SDL_free(saved);
    *rc = hd_art_complete(*rc);
    return true;
}
