/* The table behind every menu: one picture for all of them, as high as the
 * screen, with the wooden board on top. A wider screen shows more of the table.
 * tools/menu-scene makes the pictures. Positions are pixels of the 1672x941
 * menu pictures; the files themselves may have any resolution. */
typedef struct MenuLayout {
    SDL_FRect menu; /* where a 1672x941 menu picture lies; plaques and titles follow it */
    SDL_FRect scene;
    SDL_FRect board;
    SDL_FRect shade; /* the rows of the table, which the board keeps the light off */
} MenuLayout;

static SDL_Texture *menu_scene, *menu_board, *menu_board_plain, *menu_board_shade;

static MenuLayout menu_layout(float width, float height)
{
    float scale = height / 941, left = width / 2 - 836 * scale;
    return (MenuLayout) {
        .menu = { left, 0, 1672 * scale, height },
        .scene = { width / 2 - 1673 * scale, 0, 3346 * scale, height },
        .board = { left + 476 * scale, 0, 720 * scale, height },
        .shade = { width / 2 - 1673 * scale, 579 * scale, 3346 * scale, 362 * scale },
    };
}

static SDL_Texture* menu_picture_load(const char* path)
{
    SDL_Surface* surface = SDL_LoadPNG(path);
    if (!surface) return NULL;
    SDL_Texture* texture = SDL_CreateTextureFromSurface(renderer, surface);
    SDL_DestroySurface(surface);
    if (texture) SDL_SetTextureScaleMode(texture, SDL_SCALEMODE_LINEAR);
    return texture;
}

#include "modern_menu_motion.inc"

static void menu_scene_release(void)
{
    menu_motion_release();
    SDL_DestroyTexture(menu_scene);
    SDL_DestroyTexture(menu_board);
    SDL_DestroyTexture(menu_board_plain);
    SDL_DestroyTexture(menu_board_shade);
    menu_scene = menu_board = menu_board_plain = menu_board_shade = NULL;
}

/* All four or none: without one of them every menu keeps its own picture. */
static void menu_scene_load(void)
{
    menu_scene = menu_picture_load("modern-ui/menu-scene.png");
    menu_board = menu_picture_load("modern-ui/menu-board.png");
    menu_board_plain = menu_picture_load("modern-ui/menu-board-plain.png");
    menu_board_shade = menu_picture_load("modern-ui/menu-board-shade.png");
    if (!menu_scene || !menu_board || !menu_board_plain || !menu_board_shade) menu_scene_release();
    else {
        SDL_SetTextureBlendMode(menu_board_shade, SDL_BLENDMODE_MOD);
        menu_motion_load();
    }
}

/* On a screen wider than 32:9 the table ends inside it and fades to black. */
static void menu_scene_fade(SDL_FRect scene)
{
    const SDL_FColor black = { 0, 0, 0, 1 }, clear = { 0, 0, 0, 0 };
    const int order[] = { 0, 1, 2, 2, 1, 3 };
    float bottom = scene.y + scene.h;
    for (int side = 0; side < 2; side++) {
        float edge = side ? scene.x + scene.w : scene.x;
        float inner = side ? edge - scene.h / 4 : edge + scene.h / 4;
        SDL_Vertex corners[] = {
            { { edge, scene.y }, black, { 0, 0 } },
            { { edge, bottom }, black, { 0, 0 } },
            { { inner, scene.y }, clear, { 0, 0 } },
            { { inner, bottom }, clear, { 0, 0 } },
        };
        SDL_RenderGeometry(renderer, NULL, corners, 4, order, 6);
    }
}

/* Fills the screen with the table and puts the given board, if any, on it, with
 * its shadow: without the board the light falls on the whole table.
 * False without the pictures: the caller then draws the menu's own one. */
static bool draw_menu_scene(SDL_Texture* board)
{
    if (!menu_scene) return false;
    MenuLayout layout = menu_layout(canvas_w, canvas_h);
    fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 255 });
    SDL_RenderTexture(renderer, menu_scene, NULL, &layout.scene);
    draw_menu_motion(layout.scene);
    if (layout.scene.x > 0) menu_scene_fade(layout.scene);
    if (board) {
        SDL_RenderTexture(renderer, menu_board_shade, NULL, &layout.shade);
        SDL_RenderTexture(renderer, board, NULL, &layout.board);
    }
    return true;
}
