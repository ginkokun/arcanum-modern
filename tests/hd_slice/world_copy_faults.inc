/* Fault injection for world_copy.inc (non-HD oracle mode "worldcopy"). Real SDL
 * calls, except where a fault is armed. Included right before world_copy.inc;
 * the macros are removed right after it. */
static struct {
    int fail_disable, fail_restore, lie_restore, fail_draw;
    bool draw_always, lying;
} wcf;

static bool wcf_set(SDL_Renderer* r, int w, int h, SDL_RendererLogicalPresentation m)
{
    if (m == SDL_LOGICAL_PRESENTATION_DISABLED) {
        if (wcf.fail_disable) {
            --wcf.fail_disable;
            return false;
        }
    } else if (wcf.fail_restore) {
        --wcf.fail_restore; /* False result; the presentation stays disabled. */
        return false;
    }
    bool ok = SDL_SetRenderLogicalPresentation(r, w, h, m);
    wcf.lying = ok && m != SDL_LOGICAL_PRESENTATION_DISABLED && wcf.lie_restore > 0;
    if (wcf.lying) --wcf.lie_restore;
    return ok;
}

static bool wcf_get(SDL_Renderer* r, int* w, int* h, SDL_RendererLogicalPresentation* m)
{
    bool ok = SDL_GetRenderLogicalPresentation(r, w, h, m);
    if (wcf.lying) *m = SDL_LOGICAL_PRESENTATION_LETTERBOX; /* True result, another mode. */
    return ok;
}

static bool wcf_draw(SDL_Renderer* r, SDL_Texture* t, const SDL_FRect* src, const SDL_FRect* dst)
{
    int w, h;
    SDL_RendererLogicalPresentation m;
    CHECK(SDL_GetRenderLogicalPresentation(r, &w, &h, &m));
    if (m == SDL_LOGICAL_PRESENTATION_DISABLED) { /* Only the output-pixel copy fails. */
        if (wcf.draw_always) return false;
        if (wcf.fail_draw) {
            --wcf.fail_draw;
            return false;
        }
    }
    return SDL_RenderTexture(r, t, src, dst);
}

#define SDL_SetRenderLogicalPresentation wcf_set
#define SDL_GetRenderLogicalPresentation wcf_get
#define SDL_RenderTexture wcf_draw
