#ifdef ARC_HD_SLICE
#include "hd_group.h"
SDL_Surface *hd_art_surface(TigVideoBuffer *b) { return b->surface; }
static SDL_AtomicInt device_lost;
static SDL_Texture *physical, *shifted; /* the second one only while scrolling */
enum { HD_STILL_PRESENTS = 120 };
static unsigned still_presents;
static HdPublication published;
static HdLayer world_ui, world_cursor;
static bool watching, armed;
static struct HdSwitch {
    bool desired, attempted, drawing, restore_after_resize;
    bool held; /* a resize left the set open; choosing Classic must still close it */
    uint64_t queued, start, generation;
    uint64_t settled; /* no HD redraw before this time */
    size_t previous_bytes;
} live;
/* Measured in successful TIG presents, not time or held flip attempts. The
 * first retry is immediate; repeated failures skip progressively more
 * physical work without changing the selected graphics mode or pack. */
enum { HD_RETRY_FIRST = 2,
    HD_RETRY_MAX = 120 };
static struct HdRecovery {
    bool pending, rebuilding;
    unsigned wait, backoff;
} recovery;
/* One successful TIG present, one world outcome. Held/reset attempts do not
 * present. Never infer pack sampling or other layers from a world outcome. */
static struct HdWorldCounts {
    unsigned long long requested, count[HD_MEMORY+1];
} world_counts;
static void hd_world_format(char *line, size_t size) {
    const unsigned long long *n = world_counts.count;
    SDL_snprintf(line,size,"world_requested=%llu world_shown=%llu world_incomplete=%llu world_rejected=%llu"
        " world_output=%llu world_texture=%llu world_pack=%llu world_memory=%llu",
        world_counts.requested,n[HD_READY],n[HD_INCOMPLETE],n[HD_REJECTED],
        n[HD_OUTPUT],n[HD_TEXTURE],n[HD_PACK],n[HD_MEMORY]);
}
static void hd_world_end(void) {
    if (world_counts.requested > 1) {
        char line[320];
        hd_world_format(line,sizeof(line));
        SDL_Log("Graphics generation=%llu summary=1 %s",(unsigned long long)live.generation,line);
    }
    world_counts = (struct HdWorldCounts){0};
}
bool tig_video_hd_desired(void) { return live.desired; }
void tig_video_hd_map_loaded(void) { hd_store_refresh(); }
bool tig_video_hd_dropped(void) { return hd_live_dropped(); }
void tig_video_hd_request(bool hd) {
    if (live.desired != hd) {
        live.queued = SDL_GetTicksNS();
        live.restore_after_resize = false;
    }
    live.desired = hd;
}
bool tig_video_hd_pending(void) { return live.desired != live.attempted || (live.held && !live.desired); }

bool tig_video_hd_resize_pending(void)
{
    return live.restore_after_resize && live.desired && !live.attempted;
}
/* A complete HD redraw takes much longer than one frame. Drawing it for every
 * wheel step made the zoom stutter, and each picture was replaced at once. */
enum { HD_SETTLE_MS = 150 };
void tig_video_hd_settle(void)
{
    if (live.restore_after_resize) live.settled = SDL_GetTicksNS() + SDL_MS_TO_NS(HD_SETTLE_MS);
}

bool tig_video_hd_settling(void)
{
    return tig_video_hd_resize_pending() && SDL_GetTicksNS() < live.settled;
}

/* Block nested flips until both world draw and full D0 repair succeed. */
void tig_video_hd_begin(void) {
    hd_world_end();
    live.restore_after_resize = false;
    recovery = (struct HdRecovery) { 0 };
    live.start = live.queued; ++live.generation;
    live.drawing = hd_transition = armed = true;
    hd_transition_peak = hd_targets_bytes();
    live.attempted = live.desired;
    live.held = false;
    live.previous_bytes = hd_targets_bytes() + hd_live_bytes() + (physical ? (size_t)physical->w*physical->h*4 : 0);
    hd_targets_configure(0,0);
    SDL_PropertiesID props = SDL_GetRendererProperties(tig_video_state.renderer);
    int axis = SDL_clamp(SDL_GetNumberProperty(props, SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER, 16384), 0, 16384);
    if (hd_live_pack(live.attempted, axis)) hd_targets_configure(hd_targets_budget(tig_video_state.surface), axis);
}
void tig_video_hd_redrawn(void) { live.drawing = false; hd_front_incomplete = true; }

bool tig_video_hd_recovery_pending(void)
{
    return recovery.pending && !recovery.wait && live.desired && live.attempted
        && !live.drawing && !SDL_GetAtomicInt(&device_lost)
        && hd_inputs_ready(tig_video_state.surface) && !hd_targets_rejected() && !hd_live_failed();
}

void tig_video_hd_recover(TigVideoBuffer* world)
{
    recovery.pending = false;
    recovery.rebuilding = live.drawing = true;
    hd_targets_pause(false);

    /* Preserve target identities: another unsupported write into a known
     * world target (even before its first new sprite) must still reject.
     * Only the authoritative logical world can seed; invalid scratch inputs
     * still require an opaque covering write. No packs or pins are reopened. */
    SDL_Surface* s = hd_art_surface(world);
    if (hd_target_get(s)) hd_target_seed_original(s);
}

bool hd_rebuilding_front(void) { return hd_transition || recovery.rebuilding; }

static void hd_recovery_presented(const HdPublication* next)
{
    bool retried = recovery.rebuilding;
    recovery.rebuilding = false;
    if (next->hd) {
        recovery = (struct HdRecovery) { 0 };
    } else if (next->reason == HD_REJECTED && hd_targets_rejected() && live.desired && live.attempted) {
        recovery.pending = true;
        if (retried) {
            recovery.backoff = recovery.backoff ? SDL_min(recovery.backoff * 2, (unsigned)HD_RETRY_MAX) : HD_RETRY_FIRST;
            recovery.wait = recovery.backoff;
            hd_targets_pause(true);
            SDL_LogDebug(SDL_LOG_CATEGORY_APPLICATION, "HD recovery: retry in %u presents", recovery.wait);
        }
    } else if (recovery.wait) {
        --recovery.wait;
    }
}
/* Initialize only the backing, before the guarded full D0 partition writes. */
void hd_seed_front(void) {
    SDL_Surface *s = tig_video_state.surface;
    const HdTarget *t = hd_targets_pending() ? NULL : hd_target_begin(s,NULL);
    if (!t) return;
    SDL_memset(t->pixels,0,(size_t)t->pitch*t->h);
    hd_target_finish(s,t->order,true);
}
static void hd_switched(void) {
    if (!live.attempted && !hd_transition) return;
    char line[320];
    if (live.attempted) {
        ++world_counts.requested;
        ++world_counts.count[published.reason];
        /* Avoid per-frame I/O in ordinary play. S5 opts into app=verbose. */
        if (!hd_transition && SDL_GetLogPriority(SDL_LOG_CATEGORY_APPLICATION) > SDL_LOG_PRIORITY_VERBOSE) return;
        hd_world_format(line,sizeof(line));
        if (!hd_transition) {
            SDL_LogVerbose(SDL_LOG_CATEGORY_APPLICATION,"Graphics generation=%llu reason=%d %s",
                (unsigned long long)live.generation,published.reason,line);
            return;
        }
    } else line[0] = 0;
    hd_transition = false;
    size_t texture_bytes = physical ? (size_t)physical->w*physical->h*4 : 0;
    SDL_Log("Graphics generation=%llu desired=%s presented=%s reason=%d latency_ns=%llu old_bytes=%zu new_bytes=%zu peak_target_bytes=%zu%s%s",
        (unsigned long long)live.generation, live.attempted ? "HD" : "Classic", published.hd ? "HD" : "Classic",
        published.reason, (unsigned long long)(SDL_GetTicksNS()-live.start),
        live.previous_bytes, hd_targets_bytes()+hd_live_bytes()+texture_bytes, hd_transition_peak, live.attempted ? " " : "", line);
}

HdPublication tig_video_publication(void) { return published; }
void tig_video_world_layers(HdLayer ui, HdLayer cursor) { world_ui = ui; world_cursor = cursor; }
/* The window compositor partitions the screen into opaque copies and solid fills. */
bool hd_covers(TigVideoBuffer *src, const TigRect *r) {
    SDL_Surface *s = src ? src->surface : tig_video_state.surface;
    SDL_Rect clip;
    SDL_BlendMode mode;
    if (!SDL_GetSurfaceClipRect(s,&clip) || clip.w != s->w || clip.h != s->h) return false;
    if (!src) return hd_inputs_ready(s) && !r->x && !r->y && r->width == s->w && r->height == s->h;
    return r->x >= 0 && r->y >= 0 && r->x <= s->w-r->width && r->y <= s->h-r->height
        && !SDL_SurfaceHasColorKey(s) && SDL_GetSurfaceBlendMode(s,&mode) && mode == SDL_BLENDMODE_NONE;
}
/* Only renderer reinitialization can vouch for native caches after reset. */
static bool SDLCALL hd_reset_watch(void *data, SDL_Event *event) {
    (void)data;
    if (event->type == SDL_EVENT_RENDER_DEVICE_LOST || event->type == SDL_EVENT_RENDER_DEVICE_RESET
        || event->type == SDL_EVENT_RENDER_TARGETS_RESET) SDL_SetAtomicInt(&device_lost, 1);
    return true;
}
static void hd_start_watch(void) {
    SDL_SetAtomicInt(&device_lost, 0);
    watching = SDL_AddEventWatch(hd_reset_watch, NULL);
    if (!watching) SDL_SetAtomicInt(&device_lost, 1);
}
static void hd_release_texture(void) {
    if (physical) SDL_DestroyTexture(physical);
    if (shifted) SDL_DestroyTexture(shifted);
    physical = shifted = NULL;
}
static bool hd_current(const HdPublication *frame) {
    if (live.drawing || hd_front_incomplete || hd_failed_count || SDL_GetAtomicInt(&device_lost)) return false;
    if (!frame->hd) return true;
    const HdTarget *t = hd_target_get(tig_video_state.surface);
    return !hd_live_failed() && t && t->valid && t->generation == frame->generation && t->order == frame->order
        && !hd_targets_pending() && !hd_targets_rejected();
}
static bool hd_fits(SDL_Renderer* r, const HdTarget* t, SDL_ScaleMode* sampling)
{
    SDL_FRect d;
    int width, height, w, h;
    float x, y;
    SDL_RendererLogicalPresentation mode;
    if (!SDL_GetRenderOutputSize(r, &width, &height)
        || !SDL_GetRenderLogicalPresentation(r, &w, &h, &mode)
        || mode != SDL_LOGICAL_PRESENTATION_LETTERBOX || w != t->w / 2 || h != t->h / 2
        || !SDL_GetRenderLogicalPresentationRect(r, &d)
        || !(d.w > 0 && d.h > 0 && d.x >= 0 && d.y >= 0 && d.x + d.w <= width && d.y + d.h <= height)
        || !SDL_GetRenderScale(r, &x, &y) || x != 1 || y != 1)
        return false;

    /* Keep SDL's original letterbox (including half-pixel margins) for input
     * and overlays. Only the world's 2x backing changes its sampling filter. */
    float multiple = SDL_floorf(d.w / t->w);
    *sampling = multiple >= 1 && d.w == multiple * t->w && d.h == multiple * t->h
        ? SDL_SCALEMODE_NEAREST
        : SDL_SCALEMODE_LINEAR;
    return true;
}
/* A scrolled map is mostly the previous picture in another place. The graphics
 * chip moves it, and only the uncovered edges have to be sent. */
static bool hd_shift_texture(SDL_Point by)
{
    SDL_Renderer* r = tig_video_state.renderer;
    if (!shifted) shifted = SDL_CreateTexture(r, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_TARGET, physical->w, physical->h);
    const SDL_FRect to = { by.x, by.y, physical->w, physical->h };
    if (!shifted || !SDL_SetTextureScaleMode(physical, SDL_SCALEMODE_NEAREST) || !SDL_SetRenderTarget(r, shifted)) return false;
    bool ok = SDL_RenderTexture(r, physical, NULL, &to);
    ok &= SDL_SetRenderTarget(r, NULL);
    if (!ok) return false;
    SDL_Texture* old = physical;
    physical = shifted;
    shifted = old;
    return true;
}
static bool hd_draw_base(SDL_Texture* texture, const void* pixels, int width, int height, int pitch,
    const SDL_Rect* changed, int count)
{
    SDL_Renderer *r = tig_video_state.renderer;
    if (armed && (!texture || texture->w != width || texture->h != height || pitch/4 < width)) return false;
    (void)bench_stage(BS_UPLOAD);
    bool ok = true;
    for (int i = 0; ok && i < count; ++i) {
        const SDL_Rect* c = &changed[i];
        ok = SDL_UpdateTexture(texture, c->w == width && c->h == height ? NULL : c,
            (const Uint8*)pixels + (size_t)c->y * pitch + (size_t)c->x * 4, pitch);
        bench_upload(c->w, c->h, pitch, SDL_PIXELFORMAT_XRGB8888, ok);
    }
    (void)bench_stage(BS_FINAL);
    /* Overlays leave their last colour on the renderer. The letterbox can miss
     * an edge column or row, which would show that colour instead of black. */
    ok &= SDL_SetRenderDrawColor(r, 0, 0, 0, SDL_ALPHA_OPAQUE);
    if (!armed) { SDL_RenderClear(r); SDL_RenderTexture(r,texture,NULL,NULL); return true; }
    return ok && SDL_RenderClear(r) && SDL_RenderTexture(r,texture,NULL,NULL) && SDL_FlushRenderer(r);
}
/* Select Classic before any unknown callback: never replay a layer. */
static bool hd_publish_frame(HdPublication *next) {
    SDL_Surface *s = tig_video_state.surface;
    SDL_Renderer *r = tig_video_state.renderer;
    SDL_ScaleMode sampling;
    armed |= hd_targets_enabled();
    if (!r || !s || !s->pixels || (s->flags & SDL_SURFACE_LOCKED) || !hd_current(next)) return false;
    if (armed && (SDL_GetRenderTarget(r) || SDL_RenderViewportSet(r) || SDL_RenderClipEnabled(r))) return false;
    const HdTarget *t = hd_target_get(s);
    if (live.attempted && (hd_live_failed() || (!hd_targets_enabled() && !hd_targets_paused())))
        next->reason = HD_PACK;
    else if (hd_targets_paused())
        next->reason = HD_REJECTED;
    else if (!hd_targets_enabled()) next->reason = HD_CLASSIC;
    else if (hd_targets_exhausted()) next->reason = HD_MEMORY;
    else if (hd_targets_rejected() || slide_overlay || (native_overlay && native_overlay != world_ui)
        || (cursor_overlay && cursor_overlay != world_cursor)) next->reason = HD_REJECTED;
    else if (!t || !t->valid || hd_targets_pending()) next->reason = HD_INCOMPLETE;
    else if (!hd_fits(r, t, &sampling)) next->reason = HD_OUTPUT;
    else {
        /* At 3440x1440 this picture is up to 80 MiB. Sending it again for every
         * frame kept the processor busy in a menu where nothing moved. */
        HdTargetUpdate update = { 0 };
        bool fresh = hd_target_take_update(s, &update);
        if (fresh && !physical) {
            physical = SDL_CreateTexture(r, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_TARGET, t->w, t->h);
            update.moved = (SDL_Point) { 0, 0 };
            update.count = 1;
            update.regions[0] = (SDL_Rect) { 0, 0, t->w, t->h };
        }
        if (fresh && physical && (update.moved.x || update.moved.y) && !hd_shift_texture(update.moved)) {
            update.count = 1;
            update.regions[0] = (SDL_Rect) { 0, 0, t->w, t->h };
        }
        if (update.moved.x || update.moved.y)
            still_presents = 0;
        else if (shifted && ++still_presents > HD_STILL_PRESENTS) {
            SDL_DestroyTexture(shifted);
            shifted = NULL;
        }
        /* The output can resize without invalidating the logical surface. */
        if (physical && !SDL_SetTextureScaleMode(physical, sampling)) hd_release_texture();
        *next = (HdPublication){next->serial, t->generation, t->order, true, HD_READY};
        if (fresh && physical && hd_draw_base(physical, update.pixels, t->w, t->h, t->pitch, update.regions, update.count) && hd_current(next)) return true;
        /* The taken regions may not have arrived: the next copy starts whole. */
        hd_release_texture();
        *next = (HdPublication){.serial=next->serial, .reason=HD_TEXTURE};
    }
    return hd_current(next) && hd_draw_base(tig_video_state.texture, s->pixels, s->w, s->h, s->pitch, &(SDL_Rect) { 0, 0, s->w, s->h }, 1);
}
#endif
