/* World copy for builds without HD: the upstream fractional-scale fix, guarded.
 *
 * Default view (window target, no clip or viewport, scale 1): copy the world
 * in output pixels, then restore the logical presentation used by input and
 * overlays. Otherwise:
 *   skip     another view state, a recovery frame or the latch: logical copy
 *   refusal  disabling was refused and the original mode verified: logical copy
 *   failure  a failed pixel draw, an unverified restore or re-assert: the frame
 *            is withheld (no overlays, no present) and the caller gets an error
 * Invariant: nothing is drawn over a presentation that differs from the one
 * saved before the last change. After a failure the next frame re-asserts the
 * saved presentation and uses the logical copy, then pixels again. Three pixel
 * failures without a successful pixel frame between them latch the logical
 * copy until the next successful tig_video_resize_logical. */

typedef struct WorldCopyPresentation {
    int width, height;
    SDL_RendererLogicalPresentation mode;
    SDL_FRect rect;
} WorldCopyPresentation;

enum { WORLD_COPY_FAILURE_LIMIT = 3 };

static struct {
    bool recover, restore_pending, latched;
    int failures_in_row;
    WorldCopyPresentation saved;
    unsigned long long pixel, skipped, refused, failed;
} world_copy_state;

/* Logs the 1st, 2nd, 4th, 8th... occurrence of each kind: bounded output. */
static void world_copy_log(const char* what, unsigned long long count)
{
    if ((count & (count - 1)) == 0) {
        SDL_Log("World copy: %s (count=%llu)", what, count);
    }
}

static bool world_copy_default_view(SDL_Renderer* renderer)
{
    float scale_x, scale_y;
    return !SDL_RenderClipEnabled(renderer)
        && !SDL_RenderViewportSet(renderer)
        && SDL_GetRenderScale(renderer, &scale_x, &scale_y)
        && scale_x == 1.0f && scale_y == 1.0f;
}

static bool world_copy_read(SDL_Renderer* renderer, WorldCopyPresentation* p)
{
    return SDL_GetRenderLogicalPresentation(renderer, &p->width, &p->height, &p->mode)
        && SDL_GetRenderLogicalPresentationRect(renderer, &p->rect);
}

static bool world_copy_verified(SDL_Renderer* renderer, const WorldCopyPresentation* saved)
{
    WorldCopyPresentation now;
    return world_copy_read(renderer, &now)
        && now.width == saved->width && now.height == saved->height && now.mode == saved->mode
        && now.rect.x == saved->rect.x && now.rect.y == saved->rect.y
        && now.rect.w == saved->rect.w && now.rect.h == saved->rect.h;
}

static bool world_copy_restore(SDL_Renderer* renderer, const WorldCopyPresentation* saved)
{
    return SDL_SetRenderLogicalPresentation(renderer, saved->width, saved->height, saved->mode)
        && world_copy_verified(renderer, saved);
}

/* Re-assert on a later frame. The window may have been resized since the
 * presentation was saved, so the rectangle is checked against the output
 * size reported by the backend: STRETCH (the only mode saved here) fills it.
 * SDL_GetCurrentRenderOutputSize comes from the same cached view state as the
 * rectangle and could not detect a stale one. */
static bool world_copy_reassert(SDL_Renderer* renderer, const WorldCopyPresentation* saved)
{
    WorldCopyPresentation now;
    int output_w, output_h;
    return SDL_SetRenderLogicalPresentation(renderer, saved->width, saved->height, saved->mode)
        && world_copy_read(renderer, &now)
        && SDL_GetRenderOutputSize(renderer, &output_w, &output_h)
        && now.width == saved->width && now.height == saved->height && now.mode == saved->mode
        && now.rect.x == 0.0f && now.rect.y == 0.0f
        && now.rect.w == (float)output_w && now.rect.h == (float)output_h;
}

static void world_copy_logical(SDL_Renderer* renderer, SDL_Texture* texture, const char* why,
    unsigned long long* count)
{
    world_copy_log(why, ++*count);
    SDL_RenderTexture(renderer, texture, NULL, NULL);
}

/* A failed pixel attempt: withhold the frame, recover next frame, maybe latch. */
static bool world_copy_failed(const char* what, const WorldCopyPresentation* unrestored)
{
    if (unrestored != NULL) {
        world_copy_state.saved = *unrestored;
        world_copy_state.restore_pending = true;
    }
    world_copy_state.recover = true;
    if (++world_copy_state.failures_in_row >= WORLD_COPY_FAILURE_LIMIT) {
        world_copy_state.latched = true;
        SDL_Log("World copy: pixel copy off until the next resize after %d failures",
            WORLD_COPY_FAILURE_LIMIT);
    }
    world_copy_log(what, ++world_copy_state.failed);
    return false;
}

/* A successful tig_video_resize_logical set a fresh presentation. */
static void world_copy_rearm(void)
{
    world_copy_state.recover = world_copy_state.restore_pending = world_copy_state.latched = false;
    world_copy_state.failures_in_row = 0;
}

/* Returns false when the frame must not be presented. */
static bool world_copy(SDL_Renderer* renderer, SDL_Texture* texture)
{
    /* A texture target left active has its own presentation; the window's
     * cannot be read or re-asserted here. */
    if (SDL_GetRenderTarget(renderer) != NULL) {
        world_copy_logical(renderer, texture, "pixel copy skipped, logical copy used",
            &world_copy_state.skipped);
        return true;
    }
    if (world_copy_state.restore_pending) {
        if (!world_copy_reassert(renderer, &world_copy_state.saved)) {
            world_copy_log("saved presentation not re-asserted", ++world_copy_state.failed);
            return false;
        }
        world_copy_state.restore_pending = false;
    }

    WorldCopyPresentation saved;
    if (!world_copy_read(renderer, &saved) || saved.mode != SDL_LOGICAL_PRESENTATION_STRETCH) {
        SDL_RenderTexture(renderer, texture, NULL, NULL);
        return true;
    }
    if (world_copy_state.latched || world_copy_state.recover || !world_copy_default_view(renderer)) {
        world_copy_state.recover = false;
        world_copy_logical(renderer, texture, "pixel copy skipped, logical copy used",
            &world_copy_state.skipped);
        return true;
    }

    if (!SDL_SetRenderLogicalPresentation(renderer, 0, 0, SDL_LOGICAL_PRESENTATION_DISABLED)) {
        if (!world_copy_verified(renderer, &saved)) {
            return world_copy_failed("disable refused, presentation changed", &saved);
        }
        world_copy_logical(renderer, texture, "disable refused, logical copy used",
            &world_copy_state.refused);
        return true;
    }
    bool drawn = SDL_RenderTexture(renderer, texture, NULL, NULL);
    if (!world_copy_restore(renderer, &saved)) {
        return world_copy_failed("logical presentation not restored", &saved);
    }
    if (!drawn) {
        return world_copy_failed("pixel copy failed", NULL);
    }
    world_copy_state.failures_in_row = 0;
    ++world_copy_state.pixel;
    return true;
}
