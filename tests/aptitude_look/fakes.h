/* What the finish for magick and technology asks for beyond the other windows: a target to draw on, somebody
 * who listens to the renderer, and the icons that the signs are cut from. Shared with tests/aptitude_sheet.
 * Each probe has its own probe_points() and probe_finish(). */
static SDL_Texture* target;
static bool no_target;
SDL_Texture* SDL_GetRenderTarget(SDL_Renderer* r)
{
    (void)r;
    return target;
}

bool SDL_SetRenderTarget(SDL_Renderer* r, SDL_Texture* texture)
{
    (void)r;
    if (texture && no_target) return false;
    target = texture;
    return true;
}

SDL_BlendMode SDL_ComposeCustomBlendMode(SDL_BlendFactor a, SDL_BlendFactor b, SDL_BlendOperation c, SDL_BlendFactor d, SDL_BlendFactor e, SDL_BlendOperation f)
{
    (void)a;
    (void)b;
    (void)c;
    (void)d;
    (void)e;
    (void)f;
    return SDL_BLENDMODE_BLEND;
}

bool SDL_SetTextureColorModFloat(SDL_Texture* texture, float r, float g, float b)
{
    assert(r >= 0 && r <= 1 && g >= 0 && g <= 1 && b >= 0 && b <= 1);
    return texture != NULL;
}

static SDL_EventFilter watching;
bool SDL_AddEventWatch(SDL_EventFilter filter, void* data)
{
    assert(filter && !watching && !data);
    watching = filter;
    return true;
}

void SDL_RemoveEventWatch(SDL_EventFilter filter, void* data)
{
    assert(filter == watching && !data);
    watching = NULL;
}

/* An icon of our own: the two points of a sign and a bar between them in its colour, and a patch of the
 * same colour that stands apart. */
static Uint32 icon_color(int sign, int x, int y)
{
    int ax = APTITUDE_SIGNS[sign].x1, ay = APTITUDE_SIGNS[sign].y1, bx = APTITUDE_SIGNS[sign].x2, by = APTITUDE_SIGNS[sign].y2;
    bool on = (abs(x - ax) < 2 && y >= SDL_min(ay, by) && y <= SDL_max(ay, by)) || (abs(y - by) < 2 && x >= SDL_min(ax, bx) && x <= SDL_max(ax, bx)) || (x > 50 && y > 56);
    return on ? 0xff000000 | (Uint32)APTITUDE_SIGNS[sign].r << 16 | (Uint32)APTITUDE_SIGNS[sign].g << 8 | (Uint32)APTITUDE_SIGNS[sign].b : 0xff505a50;
}

static bool icons_missing;
static int icons_asked;
static Uint32* probe_icon_pixels(int id, void* size)
{
    for (int i = 0; i < COLLEGE_SIGN_COUNT; i++) {
        if (id != SIGN_ART + spell_college_large_icon(APTITUDE_SIGNS[i].college)) continue;
        icons_asked++;
        if (icons_missing) return NULL;
        Uint32* pixels = malloc(COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE * sizeof(Uint32));
        for (int k = 0; k < COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE; k++) pixels[k] = icon_color(i, k % COLLEGE_SIGN_SIDE, k / COLLEGE_SIGN_SIDE);
        *(TigArtFrameData*)size = (TigArtFrameData) { .width = COLLEGE_SIGN_SIDE, .height = COLLEGE_SIGN_SIDE };
        return pixels;
    }
    assert(!"another icon than those of the colleges");
    return NULL;
}

int spell_college_large_icon(int college) { return 446 + college; }
