#include "hd_ops.h"
#include "tig/video.h"

static uint32_t *row(const HdTarget *t, int y)
{
    return t->pixels + y * (t->pitch / 4);
}

bool hd_ops_fill(SDL_Surface *dst, const SDL_Rect *rect, uint32_t color)
{
    bool ok = SDL_FillSurfaceRect(dst, rect, color);
    SDL_Rect clip;
    hd_write(NULL, dst, ok, ok && hd_failed_count && SDL_GetSurfaceClipRect(dst, &clip)
        && clip.w == dst->w && clip.h == dst->h && (!rect || SDL_RectsEqual(rect, &clip)));
    if (!hd_targets_follow(NULL, dst)) return ok;
    if (!ok || (dst->flags & SDL_SURFACE_LOCKED)) {
        hd_targets_reject();
        return ok;
    }
    const HdTarget *out = hd_target_begin(dst, rect ? &(TigRect){rect->x, rect->y, rect->w, rect->h} : NULL);
    if (out) {
        SDL_Rect c = out->clip;
        for (int y = c.y; y < c.y + c.h; ++y)
            SDL_memset4(row(out, y) + c.x, color, c.w);
        hd_target_finish(dst, out->order, true);
    }
    return ok;
}

static const Uint8 *original(SDL_Surface *src, int x, int y)
{
    return (Uint8 *)src->pixels + (size_t)y * src->pitch + (size_t)x * 4;
}

static void expand(const Uint8 *s, uint32_t *d, int width)
{
    for (int k = 0; k < width; k += 2, s += 4) {
        SDL_memcpy(d + k, s, sizeof(*d));
        d[k + 1] = d[k];
    }
}

/* Source coordinates are logical. Expand only an original, never a tracked
 * intermediate. Reverse rows as well as handling horizontal overlap. */
static void copy(const HdTarget *in, SDL_Surface *src, int x, int y, const HdTarget *out)
{
    SDL_Rect c = out->clip;
    for (int i = 0; i < c.h; ++i) {
        int j = in == out && c.y > 2*y ? c.h - 1 - i : i;
        uint32_t *d = row(out, c.y + j) + c.x;
        if (in) {
            SDL_memmove(d, row(in, 2*y + j) + 2*x, c.w * sizeof(*d));
        } else {
            expand(original(src, x, y + j/2), d, c.w);
        }
    }
}

/* SDL's SIMD tail can round or write differently from the vector loop.
 * Blend four sample planes at exactly the logical clipped width, with
 * two bounded scanlines; no uninitialised destination is ever read. */
static bool over(const HdTarget *in, SDL_Surface *src, int x, int y, const HdTarget *out,
    SDL_BlendMode mode, Uint8 alpha, bool keyed)
{
    SDL_Rect c = out->clip;
    SDL_Surface *s = SDL_CreateSurface(c.w/2, 1, src->format);
    SDL_Surface *d = SDL_CreateSurface(c.w/2, 1, SDL_PIXELFORMAT_XRGB8888);
    Uint32 key;
    bool ok = s && d && SDL_SetSurfaceBlendMode(s, mode) && SDL_SetSurfaceAlphaMod(s, alpha)
        && (!keyed || (SDL_GetSurfaceColorKey(src, &key) && SDL_SetSurfaceColorKey(s, true, key)));
    for (int j = 0; ok && j < c.h; ++j) {
        if (!in) SDL_memcpy(s->pixels, original(src, x, y + j/2), (c.w/2)*sizeof(uint32_t));
        for (int p = 0; p < 2; ++p) {
            uint32_t *target = row(out, c.y + j) + c.x + p;
            for (int k = 0; k < c.w/2; ++k) {
                if (in) ((uint32_t *)s->pixels)[k] = row(in, 2*y + j)[2*(x+k) + p];
                ((uint32_t *)d->pixels)[k] = target[2*k];
            }
            if (!SDL_BlitSurface(s, NULL, d, NULL)) {
                ok = false;
                break;
            }
            for (int k = 0; k < c.w/2; ++k) target[2*k] = ((uint32_t *)d->pixels)[k];
        }
    }
    SDL_DestroySurface(d);
    SDL_DestroySurface(s);
    return ok;
}

static bool blit(SDL_Surface *src, const SDL_Rect *from, SDL_Surface *dst, const SDL_Rect *to)
{
    /* SDL ignores destination size. Source cropping moves the destination;
     * clipping that destination then advances the source by the same amount. */
    SDL_Rect bounds = {0,0,src->w,src->h}, r;
    if (!from) from = &bounds;
    if (!to) to = &bounds; /* only the origin is used */
    if (!SDL_GetRectIntersection(from, &bounds, &r)) return true;
    int64_t x = (int64_t)to->x + r.x - from->x, y = (int64_t)to->y + r.y - from->y;
    if (x >= dst->w || y >= dst->h) return true;
    SDL_BlendMode mode;
    bool keyed = SDL_SurfaceHasColorKey(src);
    if (src == dst) {
        /* A scrolled view: the renderer can move its own copy in the same way. */
        int dx = (int)x - r.x, dy = (int)y - r.y;
        SDL_Rect clip;
        if (r.x == SDL_max(0, -dx) && r.y == SDL_max(0, -dy) && r.w == dst->w - SDL_abs(dx) && r.h == dst->h - SDL_abs(dy) && SDL_GetSurfaceClipRect(dst, &clip)
            && clip.w == dst->w && clip.h == dst->h) hd_target_move(dst, dx, dy);
    } else {
        hd_target_unshare(src);
    }
    bool shared = x == r.x && y == r.y && !keyed && SDL_GetSurfaceBlendMode(src, &mode) && mode == SDL_BLENDMODE_NONE
        && hd_target_share(dst, src, &r);
    const HdTarget *prev = hd_target_get(dst);
    bool valid = prev && prev->valid;
    const HdTarget *out = hd_target_begin(dst, &(TigRect){x,y,r.w,r.h});
    if (!out) return true; /* fully clipped or pool suspended */
    const HdTarget *in = hd_target_get(src);
    if (!hd_target_get(dst)) return false; /* alias suspended the pool */
    Uint8 red, green, blue, alpha;
    if ((in && !(in == out ? valid : in->valid)) || !src->pixels || SDL_MUSTLOCK(src)
        || SDL_GetSurfaceColorspace(src) != SDL_COLORSPACE_SRGB
        || SDL_GetSurfaceColorspace(dst) != SDL_COLORSPACE_SRGB
        || !SDL_GetSurfaceBlendMode(src, &mode) || (mode != SDL_BLENDMODE_NONE && mode != SDL_BLENDMODE_BLEND)
        || !SDL_GetSurfaceColorMod(src, &red, &green, &blue) || red != 255 || green != 255 || blue != 255
        || !SDL_GetSurfaceAlphaMod(src, &alpha) || (mode == SDL_BLENDMODE_NONE && alpha != 255)
        || (src->format != SDL_PIXELFORMAT_XRGB8888
            && !(src->format == SDL_PIXELFORMAT_ARGB8888 && mode == SDL_BLENDMODE_BLEND && !keyed))) return false;

    int sx = (int)(r.x + (out->clip.x/2 - x)), sy = (int)(r.y + (out->clip.y/2 - y));
    bool opaque = !keyed && mode == SDL_BLENDMODE_NONE;
    if (shared)
        (void)0;
    else if (opaque)
        copy(in, src, sx, sy, out);
    else if (!valid || in == out || !over(in, src, sx, sy, out, mode, alpha, keyed)) return false;
    hd_target_finish(dst, out->order, opaque);
    return true;
}

bool hd_ops_blit(SDL_Surface *src, const SDL_Rect *from, SDL_Surface *dst, const SDL_Rect *to, unsigned flags)
{
    /* Floating text sets ALPHA_CONST, but SDL_BlitSurface below never uses the
     * flag or its opacity, so the ordinary keyed copy is already exact. */
    bool plain = !(flags & ~TIG_VIDEO_BUFFER_BLIT_BLEND_ALPHA_CONST);
    const HdTarget *in = hd_target_get(src), *out = hd_target_get(dst);
    bool valid = out && out->valid;
    /* A source whose HD copy is incomplete still has all its original pixels. */
    bool original = !plain || (in && !in->valid);
    SDL_Rect r = { to ? to->x : 0, to ? to->y : 0, from ? from->w : src->w, from ? from->h : src->h };
    if (original) hd_original_begin(src, dst, &r);
    bool ok = SDL_BlitSurface(src, from, dst, to);
    if (original) hd_original_end(dst);
    SDL_Rect clip;
    SDL_BlendMode mode;
    hd_write(src, dst, ok, ok && hd_failed_count && !flags && src->format == dst->format && SDL_GetSurfaceClipRect(dst, &clip)
        && clip.w == dst->w && clip.h == dst->h && src->w == dst->w && src->h == dst->h
        && (!from || SDL_RectsEqual(from, &clip)) && (!to || SDL_RectsEqual(to, &clip))
        && !SDL_SurfaceHasColorKey(src) && SDL_GetSurfaceBlendMode(src, &mode) && mode == SDL_BLENDMODE_NONE);
    if (!hd_targets_follow(src, dst)) return ok;
    if (!ok)
        hd_targets_reject();
    else if (!original && !blit(src, from, dst, to))
        hd_original_region(dst, &r, valid);
    return ok;
}
