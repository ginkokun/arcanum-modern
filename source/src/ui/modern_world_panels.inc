/* The panels over the living world, of the same wood, steel and brass as the windows of
 * the game. tools/world-panels makes the picture: the top and bottom panels as they are
 * with nothing on them, and beside them all that changes, the faces of the buttons, the
 * liquid, the sand. Without the picture, or without that of the windows, the panels keep
 * their former look; world_sheet is then NULL. */
#include "modern_world_pieces.inc"

static SDL_Texture* world_sheet;
static const float WORLD_SCALE = 2; /* pixels of the picture in one unit */
static const SDL_Color WORLD_LIGHT = { 255, 255, 255, 255 };
static const Uint8 WORLD_DIM = 140; /* what cannot be pressed, as dim as in the former look */

static void world_panels_release(void)
{
    SDL_DestroyTexture(world_sheet);
    world_sheet = NULL;
}

static void world_panels_load(void)
{
    float width = 0, height = 0;
    if (game_sheet) world_sheet = menu_picture_load("modern-ui/world-panels.png");
    if (world_sheet) SDL_GetTextureSize(world_sheet, &width, &height);
    if (width != WORLD_PIECES_WIDTH || height != WORLD_PIECES_HEIGHT) world_panels_release();
}

/* The part of a piece from left to right and from top to bottom, all four from 0 to 1.
 * rect is where the whole piece would lie; a whole piece brings its shade along. */
static void world_part(int piece, SDL_FRect rect, float left, float top, float right, float bottom, SDL_Color tint)
{
    const GamePiece* p = &world_pieces[piece];
    if (right <= left || bottom <= top) return;
    float edge = left > 0 || top > 0 || right < 1 || bottom < 1 ? 0 : p->edge, x = edge * rect.w / p->w, y = edge * rect.h / p->h;
    SDL_FRect src = { p->x + left * p->w - edge, p->y + top * p->h - edge, (right - left) * p->w + 2 * edge, (bottom - top) * p->h + 2 * edge };
    SDL_FRect dst = menu_pixels(rect.x + left * rect.w - x, rect.y + top * rect.h - y, rect.x + right * rect.w + x, rect.y + bottom * rect.h + y);
    SDL_SetTextureColorMod(world_sheet, tint.r, tint.g, tint.b);
    SDL_SetTextureAlphaMod(world_sheet, tint.a);
    if (p->ends[0] || p->ends[1]) game_slices(world_sheet, (SDL_FRect) { p->x, p->y, p->w, p->h }, p->ends, p->edge, WORLD_SCALE, rect);
    else SDL_RenderTexture(renderer, world_sheet, &src, &dst);
    SDL_SetTextureColorMod(world_sheet, 255, 255, 255);
    SDL_SetTextureAlphaMod(world_sheet, 255);
}

static void world_piece(int piece, SDL_FRect rect)
{
    world_part(piece, rect, 0, 0, 1, 1, WORLD_LIGHT);
}

/* A face in one of its states: dim when it cannot be pressed, dark while it is held,
 * under a lamp when the pointer is on it. zone is what answers, never less than the face. */
static void world_button(int piece, SDL_FRect rect, SDL_FRect zone, int action, bool available, Uint8 strength)
{
    bool hover = available && !pad_focus_shown() && inside(zone, mouse_x, mouse_y);
    Uint8 shade = !available ? WORLD_DIM : hover && pressed_action == action ? 170 : strength;
    world_part(piece, rect, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 255 });
    if (hover && pressed_action != action) {
        SDL_BlendMode blend;
        SDL_GetTextureBlendMode(world_sheet, &blend);
        SDL_SetTextureBlendMode(world_sheet, SDL_BLENDMODE_ADD);
        world_part(piece, rect, 0, 0, 1, 1, (SDL_Color) { 255, 255, 255, 95 });
        SDL_SetTextureBlendMode(world_sheet, blend);
    }
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { zone, action, available };
}

/* A small key with a painted sign of this size. */
static void world_key_sign(int sign, float size, SDL_FRect rect, SDL_FRect zone, int action, bool available)
{
    bool hover = available && !pad_focus_shown() && inside(zone, mouse_x, mouse_y);
    Uint8 shade = !available ? WORLD_DIM : hover && pressed_action == action ? 170 : 255;
    bool tiny = rect.w < 22;
    SDL_Color tint = { shade, shade, shade, 255 };
    world_part(tiny ? PANEL_TINY : PANEL_KEY, rect, 0, 0, 1, 1, tint);
    if (hover) world_part(tiny ? PANEL_TINY_ON : PANEL_KEY_ON, rect, 0, 0, 1, 1, (SDL_Color) { shade, shade, shade, 150 });
    world_part(sign, (SDL_FRect) { rect.x + (rect.w - size) / 2, rect.y + (rect.h - size) / 2, size, size }, 0, 0, 1, 1, tint);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { zone, action, available };
}

static void world_key(int sign, SDL_FRect rect, SDL_FRect zone, int action, bool available)
{
    world_key_sign(sign, rect.w < 22 ? 13.8f : rect.h * 0.75f, rect, zone, action, available);
}

/* A figure in its window: whole at any length, only smaller. */
static void world_number(int font, const char* label, SDL_FRect r, SDL_Color color)
{
    SDL_FRect ink = button_text_bounds(font, label);
    float scale = fminf(1, fminf(r.w / fmaxf(1, ink.w), r.h / fmaxf(1, ink.h)));
    text_draw_scaled(font, label, r.x + (r.w - ink.w * scale) / 2 - ink.x * scale, r.y + (r.h - ink.h * scale) / 2 - ink.y * scale, color, scale);
}

/* Too small for whole pixels: it glides between them. */
static void world_bubble(float x, float y, float size)
{
    const GamePiece* p = &world_pieces[PANEL_BUBBLE];
    SDL_RenderTexture(renderer, world_sheet, &(SDL_FRect) { p->x, p->y, p->w, p->h }, &(SDL_FRect) { x - size / 2, y - size / 2, size, size });
}

/* Seconds for what moves on the panels. They stand still while a window covers the world
 * or a question stops it. */
static float world_seconds(void)
{
    static Uint64 seen, spent;
    Uint64 now = SDL_GetTicks();
    if (!journal && !native_panel() && !asking_world) spent += SDL_min(now - seen, 100);
    seen = now;
    return spent / 1000.0f;
}

/* How bright a calling sign is just now. It breathes slowly. */
static Uint8 world_breath(void) { return (Uint8)(237 + 18 * sinf(world_seconds() * 1.5f)); }
