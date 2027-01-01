/* One look for the windows of the game itself: a case of dark walnut with everything
 * let into it. tools/game-windows makes the pictures: the case, and one sheet with
 * the pieces that lie on it, each with its own shade. docs/design-reference.md has the
 * reasons for the numbers. drawing_game_window is set only while one of these windows
 * is drawn; without the pictures it stays unset and the window keeps its former look. */
#include "modern_game_pieces.inc"
#include "modern_game_signs.inc"

static SDL_Texture *game_board, *game_sheet, *game_signs_sheet;

static SDL_Texture* menu_picture_load(const char* path);
static SDL_FRect menu_pixels(float left, float top, float right, float bottom);
/* modern_aptitude_windows.inc */
static void draw_aptitude_corners(SDL_FRect box);
static SDL_Color aptitude_metal(SDL_Color brass);

static const SDL_Color GAME_TEXT = { 240, 230, 204, 255 }; /* figures and names */
static const SDL_Color GAME_QUIET = { 183, 162, 121, 255 }; /* what a figure means */
static const SDL_Color GAME_GOLD = { 230, 196, 118, 255 }; /* money, speed */
static const SDL_Color GAME_NAME = { 255, 217, 104, 255 }; /* whom or what the window shows */
static const SDL_Color GAME_CHOSEN = { 255, 243, 214, 255 }; /* on red */
static const SDL_Color GAME_GOOD = { 155, 212, 138, 255 };
static const SDL_Color GAME_BAD = { 255, 154, 124, 255 };
static const float GAME_BOARD_SCALE = 1.2f; /* pixels of the picture in one unit */
static const float GAME_PIECE_SCALE = 1.5f;

static void game_windows_release(void)
{
    SDL_DestroyTexture(game_board);
    SDL_DestroyTexture(game_sheet);
    SDL_DestroyTexture(game_signs_sheet);
    game_board = game_sheet = game_signs_sheet = NULL;
    drawing_game_window = false;
}

/* A sheet of pieces, or NULL if it is not the one that its table was written for. */
static SDL_Texture* game_sheet_load(const char* path, int width, int height)
{
    float w = 0, h = 0;
    SDL_Texture* sheet = menu_picture_load(path);
    if (!sheet) return NULL;
    SDL_GetTextureSize(sheet, &w, &h);
    if (w == width && h == height) return sheet;
    SDL_DestroyTexture(sheet);
    return NULL;
}

/* Both pictures or none. */
static void game_windows_load(void)
{
    game_board = menu_picture_load("modern-ui/game-board.png");
    game_sheet = game_sheet_load("modern-ui/game-pieces.png", GAME_PIECES_WIDTH, GAME_PIECES_HEIGHT);
    if (!game_board || !game_sheet) game_windows_release();
    /* Without these the containers have the signs of the game. */
    else game_signs_sheet = game_sheet_load("modern-ui/game-signs.png", GAME_SIGNS_WIDTH, GAME_SIGNS_HEIGHT);
}

/* One direction of a piece: where its first end, its middle and its last end are in
 * the picture, and the four lines between them on the screen. The ends keep their
 * shape. The middle may be drawn out, or pressed together so many times; when even that is
 * too long, only the middle part of it is used. */
typedef struct GameSpan {
    float from[3], size[3], line[4];
} GameSpan;

static GameSpan game_span(float at, float size, float first, float last, float edge, float scale, float to, float length, float press)
{
    float fit = first + last > 0 ? fminf(1, length * scale / (first + last)) : 1;
    float middle = size - first - last, room = fmaxf(0, length - (first + last) * fit / scale);
    float used = fminf(middle, press * room * scale);
    GameSpan span = { 0 };
    span.from[0] = at - edge;
    span.size[0] = first + edge;
    span.from[1] = at + first + (middle - used) / 2;
    span.size[1] = used;
    span.from[2] = at + size - last;
    span.size[2] = last + edge;
    span.line[0] = to - edge / scale;
    span.line[1] = to + first * fit / scale;
    span.line[2] = to + length - last * fit / scale;
    span.line[3] = to + length + edge / scale;
    return span;
}

static void game_slices_pressed(SDL_Texture* texture, SDL_FRect src, const short ends[4], float edge, float scale, SDL_FRect rect, float press)
{
    GameSpan h = game_span(src.x, src.w, ends[0], ends[2], edge, scale, rect.x, rect.w, press);
    GameSpan v = game_span(src.y, src.h, ends[1], ends[3], edge, scale, rect.y, rect.h, press);
    for (int y = 0; y < 3; y++) {
        for (int x = 0; x < 3; x++) {
            if (h.line[x + 1] - h.line[x] < .01f || v.line[y + 1] - v.line[y] < .01f) continue;
            SDL_FRect part = { h.from[x], v.from[y], h.size[x], v.size[y] };
            SDL_FRect dst = menu_pixels(h.line[x], v.line[y], h.line[x + 1], v.line[y + 1]);
            SDL_RenderTexture(renderer, texture, &part, &dst);
        }
    }
}

static void game_slices(SDL_Texture* texture, SDL_FRect src, const short ends[4], float edge, float scale, SDL_FRect rect)
{
    game_slices_pressed(texture, src, ends, edge, scale, rect, 2);
}

/* Lays one piece on the wood. rect is the piece itself; its shade falls outside.
 * A piece without ends is one drawing and is scaled as a whole. scale is that of the others:
 * so many pixels of the sheet in one unit. */
static void game_sheet_scaled(SDL_Texture* sheet, const GamePiece* p, float scale, SDL_FRect rect, SDL_Color tint)
{
    SDL_FRect src = { p->x, p->y, p->w, p->h };
    if (!sheet || rect.w <= 0 || rect.h <= 0) return;
    SDL_SetTextureColorMod(sheet, tint.r, tint.g, tint.b);
    SDL_SetTextureAlphaMod(sheet, tint.a);
    if (p->ends[0] || p->ends[1]) game_slices(sheet, src, p->ends, p->edge, scale, rect);
    else {
        float x = p->edge * rect.w / p->w, y = p->edge * rect.h / p->h;
        src = (SDL_FRect) { src.x - p->edge, src.y - p->edge, src.w + 2 * p->edge, src.h + 2 * p->edge };
        SDL_FRect dst = menu_pixels(rect.x - x, rect.y - y, rect.x + rect.w + x, rect.y + rect.h + y);
        SDL_RenderTexture(renderer, sheet, &src, &dst);
    }
    SDL_SetTextureColorMod(sheet, 255, 255, 255);
    SDL_SetTextureAlphaMod(sheet, 255);
}

static void game_sheet_piece(SDL_Texture* sheet, const GamePiece* p, SDL_FRect rect, SDL_Color tint)
{
    game_sheet_scaled(sheet, p, GAME_PIECE_SCALE, rect, tint);
}

/* Adds the piece once more: light falls on it. */
static void game_sheet_light(SDL_Texture* sheet, const GamePiece* p, SDL_FRect rect, Uint8 strength)
{
    SDL_BlendMode blend;
    SDL_GetTextureBlendMode(sheet, &blend);
    SDL_SetTextureBlendMode(sheet, SDL_BLENDMODE_ADD);
    game_sheet_piece(sheet, p, rect, (SDL_Color) { 255, 255, 255, strength });
    SDL_SetTextureBlendMode(sheet, blend);
}

static void game_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)
{
    game_sheet_piece(game_sheet, &game_pieces[piece], rect, tint);
}

static void game_piece(int piece, SDL_FRect rect)
{
    game_piece_tinted(piece, rect, (SDL_Color) { 255, 255, 255, 255 });
}

static void game_piece_light(int piece, SDL_FRect rect, Uint8 strength)
{
    game_sheet_light(game_sheet, &game_pieces[piece], rect, strength);
}

/* The line between two rows or two columns: a cut and the brass at its bottom. Both are
 * one row of pixels on the sheet. Scaled with their cell, they fell between the pixels
 * of the screen in one place and not in the next, so each gets whole pixels of its own:
 * at 1920x1080 one, and the brass two in a place that is three units thick. */
static void game_seam(SDL_FRect r)
{
    const GamePiece* p = &game_pieces[PIECE_SEAM];
    bool upright = r.h > r.w;
    float length = upright ? r.h : r.w, thick = fmaxf(1, roundf(density * .8f)) / density;
    float brass = fmaxf(1, roundf(density * .7f * ((upright ? r.w : r.h) - 1))) / density;
    float across = roundf((upright ? r.x + r.w / 2 : r.y + r.h / 2) * density - thick * density / 2) / density;
    if (!game_sheet || length <= 0) return;
    for (int row = 0; row < 2; row++) {
        /* The middle of the row, so that its neighbours are not mixed in. */
        SDL_FRect src = { p->x, p->y + row + .49f, fminf(p->w, length * GAME_PIECE_SCALE), .02f };
        float from = row ? across : across - thick, to = row ? across + brass : across;
        SDL_FRect dst = upright ? menu_pixels(from, r.y, to, r.y + r.h) : menu_pixels(r.x, from, r.x + r.w, to);
        if (!upright) SDL_RenderTexture(renderer, game_sheet, &src, &dst);
        else {
            SDL_FRect flat = { dst.x + (dst.w - dst.h) / 2, dst.y + (dst.h - dst.w) / 2, dst.h, dst.w };
            SDL_RenderTextureRotated(renderer, game_sheet, &src, &flat, 90, NULL, SDL_FLIP_NONE);
        }
    }
}

/* The line under the head of a card stands out from it: its upper edge takes the light.
 * On that black ground the green of the old brass would show as stripes, so it is evened out. */
static void game_rule(SDL_FRect r)
{
    const GamePiece* p = &game_pieces[PIECE_SEAM];
    SDL_FRect src = { p->x, p->y + 1.49f, fminf(p->w, r.w * GAME_PIECE_SCALE), .02f };
    float thick = fmaxf(1, roundf(density * .8f)) / density, top = roundf(r.y * density) / density;
    if (!game_sheet) return;
    SDL_FRect dst = menu_pixels(r.x, top, r.x + r.w, top + 2 * thick);
    SDL_RenderTexture(renderer, game_sheet, &src, &dst);
    fill(dst, aptitude_metal((SDL_Color) { 75, 50, 21, 170 }));
    fill(menu_pixels(r.x, top, r.x + r.w, top + thick), aptitude_metal((SDL_Color) { 112, 88, 60, 215 }));
}

/* The case. Its shade falls to the lower right, away from the lamp. */
static void game_case(SDL_FRect rect)
{
    const short corners[4] = { 44, 44, 44, 44 };
    float width, height;
    SDL_GetTextureSize(game_board, &width, &height);
    game_piece(PIECE_HALO, (SDL_FRect) { rect.x - 24, rect.y - 24, rect.w + 72, rect.h + 74 });
    game_slices(game_board, (SDL_FRect) { 0, 0, width, height }, corners, 0, GAME_BOARD_SCALE, rect);
    draw_aptitude_corners(rect);
}

/* A small case for a menu or a hint. */
static void game_box(SDL_FRect rect)
{
    game_piece(PIECE_HALO, (SDL_FRect) { rect.x - 18, rect.y - 18, rect.w + 42, rect.h + 43 });
    /* The steel corners would cover the letters of a short hint. */
    game_piece(rect.h < 60 ? PIECE_PLATE : PIECE_SMALL_BOARD, rect);
}

static void game_button_surface(SDL_FRect rect, bool chosen, bool available, bool hover, bool pressed)
{
    Uint8 shade = !available ? 110 : pressed ? 170 : 255;
    game_piece_tinted(chosen ? PIECE_BUTTON_ON : PIECE_BUTTON, rect, (SDL_Color) { shade, shade, shade, 255 });
    if (hover && !chosen) game_piece_tinted(PIECE_BUTTON_ON, rect, (SDL_Color) { shade, shade, shade, 105 });
}

static SDL_Color game_control_color(bool chosen, bool hover, bool available)
{
    if (!available) return (SDL_Color) { 138, 120, 90, 255 };
    return chosen || hover ? GAME_CHOSEN : GAME_TEXT;
}

/* A fill that changes from its upper to its lower edge, or from left to right. */
static void game_gradient(SDL_FRect r, SDL_Color from, SDL_Color to, bool sideways)
{
    SDL_FColor a = { from.r / 255.f, from.g / 255.f, from.b / 255.f, from.a / 255.f };
    SDL_FColor b = { to.r / 255.f, to.g / 255.f, to.b / 255.f, to.a / 255.f };
    SDL_Vertex v[4] = { { { r.x, r.y }, a, { 0, 0 } }, { { r.x + r.w, r.y }, sideways ? b : a, { 0, 0 } },
        { { r.x + r.w, r.y + r.h }, b, { 0, 0 } }, { { r.x, r.y + r.h }, sideways ? a : b, { 0, 0 } } };
    const int indices[6] = { 0, 1, 2, 0, 2, 3 };
    SDL_RenderGeometry(renderer, NULL, v, 4, indices, 6);
}

/* Red light on the chosen row, darker towards its ends. */
static void game_row_light(SDL_FRect r)
{
    r = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);
    SDL_FRect half = { r.x, r.y, r.w, r.h / 2 }, end = { r.x, r.y, r.w / 10, r.h };
    game_gradient(half, (SDL_Color) { 150, 26, 14, 158 }, (SDL_Color) { 112, 16, 9, 143 }, false);
    half.y += half.h;
    game_gradient(half, (SDL_Color) { 112, 16, 9, 143 }, (SDL_Color) { 70, 8, 5, 153 }, false);
    game_gradient(end, (SDL_Color) { 0, 0, 0, 128 }, (SDL_Color) { 0, 0, 0, 0 }, true);
    end.x = r.x + r.w - end.w;
    game_gradient(end, (SDL_Color) { 0, 0, 0, 0 }, (SDL_Color) { 0, 0, 0, 128 }, true);
}

/* Lamplight on the cells of the item under the pointer. */
static void game_cell_light(SDL_FRect r)
{
    r = menu_pixels(r.x + 1, r.y + 1, r.x + r.w, r.y + r.h);
    game_gradient(r, (SDL_Color) { 196, 128, 44, 122 }, (SDL_Color) { 120, 70, 20, 82 }, false);
    outline(r, (SDL_Color) { 222, 176, 96, 190 });
}

/* A value beside its largest: the empty part stays visible. */
static void game_gauge(SDL_FRect r, float ratio, SDL_Color color)
{
    r = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);
    fill(r, (SDL_Color) { 84, 64, 31, 255 });
    fill((SDL_FRect) { r.x, r.y, r.w, r.h * .3f }, (SDL_Color) { 0, 0, 0, 102 });
    if (ratio <= 0) return;
    r.w *= SDL_min(ratio, 1);
    fill(r, color);
    fill((SDL_FRect) { r.x, r.y, r.w, r.h * .3f }, (SDL_Color) { 255, 240, 210, 80 });
}

/* The next or previous row. The painted arrow is never drawn out of shape. */
static void game_arrow(SDL_FRect rect, int action, bool up, bool available)
{
    bool hover = available && inside(rect, mouse_x, mouse_y);
    const GamePiece* p = &game_pieces[PIECE_UP];
    float scale = fminf(rect.w / p->w, rect.h / p->h);
    SDL_FRect face = { rect.x + (rect.w - p->w * scale) / 2, rect.y + (rect.h - p->h * scale) / 2, p->w * scale, p->h * scale };
    Uint8 shade = !available ? 120 : hover && pressed_action == action ? 170 : 255;
    game_piece_tinted(up ? PIECE_UP : PIECE_DOWN, face, (SDL_Color) { shade, shade, shade, 255 });
    if (hover && !pad_focus_shown()) game_piece_light(up ? PIECE_UP : PIECE_DOWN, face, 90);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, action, available };
}

/* Two arrows and a thumb between them, in a column. The arrows are as tall as the former ones. */
static void game_scrollbar(SDL_FRect r, int up, int down, int first, int last)
{
    const float arrow = 44, thumb = 50;
    SDL_FRect groove = { r.x + r.w / 2 - 5, r.y + arrow + 6, 10, r.h - 2 * arrow - 12 };
    game_arrow((SDL_FRect) { r.x, r.y, r.w, arrow }, up, true, first > 0);
    game_arrow((SDL_FRect) { r.x, r.y + r.h - arrow, r.w, arrow }, down, false, first < last);
    if (groove.h < thumb + 10) return;
    game_piece(PIECE_GROOVE, groove);
    if (last > 0) game_piece(PIECE_THUMB, (SDL_FRect) { r.x + r.w / 2 - 8.3f, groove.y + 4 + (groove.h - thumb - 8) * SDL_clamp(first, 0, last) / last, 16.6f, thumb });
}

/* Lines of small letters stand closer in these windows than on a page of the book. */
static float game_line(void)
{
    return ceilf(fonts[0].size * 1.04f);
}

/* The world stays in view behind the window, unless the window of 2001, which the
 * engine still paints there, would look out from under the case. It is 800 units wide
 * and reaches from 259 above the middle of the screen to 141 below it. */
static bool game_hides_former(float width, float above)
{
    float scale = canvas_w / hrp_iso_window_width_get();
    return 400 * scale < width / 2 - 4 && 259 * scale < above - 4;
}

static bool game_window_over_world(void)
{
    return game_sheet && native_panel() == 2 && !mainmenu_ui_is_active() && game_hides_former(fminf(1550, canvas_w - 28), 834 / 2 - 28);
}
