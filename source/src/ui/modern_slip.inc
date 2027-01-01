/* The slip: thin dark wood with one thread of brass, for what pops up over the world or
 * only tells something. What holds buttons and gauges keeps a rail and steel corners.
 * tools/world-panels makes the picture. Without it hud_panel draws the former box. */
static SDL_Texture* slip_sheet;
static const float SLIP_SCALE = 2; /* pixels of the picture in one unit */

static void slip_release(void)
{
    SDL_DestroyTexture(slip_sheet);
    slip_sheet = NULL;
}

static void slip_load(void)
{
    float width = 0, height = 0;
    slip_sheet = menu_picture_load("modern-ui/game-slip.png");
    if (slip_sheet) SDL_GetTextureSize(slip_sheet, &width, &height);
    if (width != 1272 || height != 604) slip_release();
}

/* Lays a stretch of the picture, again and again where it is shorter than its place. */
static void slip_lay(SDL_FRect src, float x, float y, float w, float h)
{
    for (float v = 0; v < h * SLIP_SCALE - .01f; v += src.h) {
        for (float u = 0; u < w * SLIP_SCALE - .01f; u += src.w) {
            SDL_FRect part = { src.x, src.y, fminf(src.w, w * SLIP_SCALE - u), fminf(src.h, h * SLIP_SCALE - v) };
            SDL_FRect dst = menu_pixels(x + u / SLIP_SCALE, y + v / SLIP_SCALE, x + (u + part.w) / SLIP_SCALE, y + (v + part.h) / SLIP_SCALE);
            SDL_RenderTexture(renderer, slip_sheet, &part, &dst);
        }
    }
}

static void hud_slip(SDL_FRect r)
{
    const short shade[4] = { 30, 30, 30, 30 };
    const float edge = 7.5f, w = r.w - 2 * edge, h = r.h - 2 * edge, right = r.x + r.w - edge, below = r.y + r.h - edge;
    if (!slip_sheet) {
        hud_panel(r);
        return;
    }
    game_slices(slip_sheet, (SDL_FRect) { 1206, 2, 64, 64 }, shade, 0, 1, (SDL_FRect) { r.x - 16, r.y - 16, r.w + 32, r.h + 32 });
    /* The wood reaches under the edge, which fades into it. */
    slip_lay((SDL_FRect) { 17, 17, 1170, 570 }, r.x + edge / 2, r.y + edge / 2, r.w - edge, r.h - edge);
    slip_lay((SDL_FRect) { 17, 0, 1170, 15 }, r.x + edge, r.y, w, edge);
    slip_lay((SDL_FRect) { 17, 589, 1170, 15 }, r.x + edge, below, w, edge);
    slip_lay((SDL_FRect) { 0, 17, 15, 570 }, r.x, r.y + edge, edge, h);
    slip_lay((SDL_FRect) { 1189, 17, 15, 570 }, right, r.y + edge, edge, h);
    slip_lay((SDL_FRect) { 0, 0, 15, 15 }, r.x, r.y, edge, edge);
    slip_lay((SDL_FRect) { 1189, 0, 15, 15 }, right, r.y, edge, edge);
    slip_lay((SDL_FRect) { 0, 589, 15, 15 }, r.x, below, edge, edge);
    slip_lay((SDL_FRect) { 1189, 589, 15, 15 }, right, below, edge, edge);
}

/* The line between two rows of a menu on a slip. It fades towards its ends. */
static void hud_slip_line(float x, float y, float w)
{
    const SDL_Color none = { 206, 160, 88, 0 }, full = { 206, 160, 88, 77 };
    SDL_FRect r = menu_pixels(x, y, x + w, y + 1 / density);
    r.w = w * .22f;
    game_gradient(r, none, full, true);
    fill((SDL_FRect) { r.x + r.w, r.y, w - 2 * r.w, r.h }, full);
    r.x += w - r.w;
    game_gradient(r, full, none, true);
}

static int menu_paragraph(const char* text, SDL_FRect rect, int offset, SDL_Color color);

/* How large a tip of several lines is; column is the room for its words. The slip has the
 * margins of a short hint. Without it the tip keeps those of its former box. */
static SDL_FRect hud_tip_size(const char* text, float column, int most, float side, float above)
{
    int rows = menu_paragraph(text, (SDL_FRect) { 0, 0, column, 0 }, 0, GOLD);
    if (slip_sheet) {
        side = 14.2f;
        above = 2.35f;
    }
    return (SDL_FRect) { 0, 0, column + 2 * side, SDL_min(rows, most) * text_line_height() + 2 * above };
}

static void hud_tip(const char* text, SDL_FRect box, float side, float above)
{
    if (slip_sheet) {
        side = 14.2f;
        above = 3;
    }
    hud_slip(box);
    /* A hair more than the words need, or a rounding would wrap them once more. */
    menu_paragraph(text, (SDL_FRect) { box.x + side, box.y + above, box.w - 2 * side + .01f, box.h - above }, 0, slip_sheet ? GAME_TEXT : GOLD);
}
