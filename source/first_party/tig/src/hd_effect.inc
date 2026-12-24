/* Draws that need the locked art path: the stock code computes and writes the pixels, then
 * only the texels it wrote are repeated 2x2 in the HD copy. No effect formula
 * lives here, so Classic and HD cannot disagree. */

/* Ground as tile_draw_iso draws it: near a local light, or a mirrored tile
 * without one, which tig_art_blit turns into FLIP_X alone. A ground cell holds
 * either tile or facade art. Every other draw on this path still rejects HD. */
static bool hd_effect_supported(const TigArtBlitInfo* b)
{
    int type = tig_art_type(b->art_id);
    unsigned effect = b->flags & ~TIG_ART_BLT_FLIP_X;
    return (type == TIG_ART_TYPE_TILE || type == TIG_ART_TYPE_FACADE)
        && (effect == (TIG_ART_BLT_BLEND_COLOR_CONST | TIG_ART_BLT_PALETTE_ORIGINAL)
            || effect == (TIG_ART_BLT_BLEND_COLOR_LERP | TIG_ART_BLT_PALETTE_ORIGINAL)
            || (type == TIG_ART_TYPE_TILE && b->flags == TIG_ART_BLT_FLIP_X))
        && b->src_rect->width == b->dst_rect->width && b->src_rect->height == b->dst_rect->height;
}

/* False: nothing was drawn and the caller continues as before. */
static bool hd_effect_art(int index, TigArtBlitInfo* b, int* rc)
{
    if (!hd_targets_enabled() || hd_art_destination || tig_art_bits_per_pixel != 32 || !hd_effect_supported(b)) return false;
    SDL_Surface* s = hd_art_surface(b->dst_video_buffer);
    const HdTarget* t = hd_target_get(s);
    SDL_Rect clip;
    /* Without a valid HD copy there is nothing to keep in step. */
    if (!t || !t->valid || SDL_MUSTLOCK(s) || (s->flags & SDL_SURFACE_LOCKED)
        || !SDL_GetSurfaceClipRect(s, &clip) || clip.w != s->w || clip.h != s->h) return false;

    /* The same region as art_blit: request, frame and buffer. */
    int d = tig_art_id_rotation_get(b->art_id), f = tig_art_id_frame_get(b->art_id);
    const TigArtCacheEntry* e = &tig_art_cache_entries[index];
    int w = e->hdr.frames_tbl[d][f].width, h = e->hdr.frames_tbl[d][f].height;
    TigVideoBufferData data;
    if (tig_video_buffer_data(b->dst_video_buffer, &data) != TIG_OK) return false;
    const TigRect* z = b->dst_rect;
    int64_t ox = (int64_t)z->x - b->src_rect->x, oy = (int64_t)z->y - b->src_rect->y;
    int64_t left = SDL_max(0, SDL_max(z->x, ox)), top = SDL_max(0, SDL_max(z->y, oy));
    int64_t right = SDL_min(SDL_min(s->w, data.width), SDL_min((int64_t)z->x + z->width, ox + w));
    int64_t bottom = SDL_min(SDL_min(s->h, data.height), SDL_min((int64_t)z->y + z->height, oy + h));
    bool empty = left >= right || top >= bottom;
    if (!empty && !hd_target_begin(s, &(TigRect) { left, top, right - left, bottom - top })) return false;

    hd_art_destination = s;
    *rc = art_blit(index, b);
    if (*rc == TIG_OK && !empty) {
        const uint8_t* mask = e->pixels_tbl[d][f];
        bool flip = !!(b->flags & TIG_ART_BLT_FLIP_X) != !!(tig_art_id_flags_get(b->art_id) & 1);
        for (int y = (int)top; y < bottom; ++y) {
            const uint32_t* from = (const uint32_t*)((const Uint8*)s->pixels + (size_t)y * s->pitch);
            uint32_t* upper = t->pixels + 2 * y * (t->pitch / 4);
            uint32_t* lower = upper + t->pitch / 4;
            const uint8_t* row = mask + (y - oy) * w;
            for (int x = (int)left; x < right; ++x) {
                int u = (int)(x - ox);
                if (!row[flip ? w - 1 - u : u]) continue;
                upper[2 * x] = upper[2 * x + 1] = lower[2 * x] = lower[2 * x + 1] = from[x];
            }
        }
        hd_target_finish(s, t->order, false);
    }
    *rc = hd_art_complete(*rc);
    return true;
}
