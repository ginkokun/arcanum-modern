/* One look for every window of the menu: the painted board in three widths, the
 * same title, rows, plaques and footer on each. docs/design-reference.md has the
 * reasons for the numbers. The windows of the game itself have
 * theirs in modern_game_windows.inc: drawing_menu_window is set only while one of
 * these is drawn. */
enum {
    MENU_ROW = 40, /* one setting */
    MENU_BUTTON = 44, /* a button of the footer */
    MENU_CONTROL = 34, /* a button, an arrow or a field inside a row */
    MENU_LABEL = 448, /* controls begin here, on every page */
    MENU_VALUE = 448, /* the width of a control in a row */
    MENU_LIST = 352,
    MENU_BACK = 160,
    MENU_CHOICE = 400, /* the buttons of a dialog, one below the other */
    MENU_CHOICE_STEP = 56,
    MENU_FOOT = 795, /* of the wide board */
    MENU_TITLE = 36,
};

/* The lines of every window: under a row, and under a heading or above the footer. */
static const SDL_Color MENU_ROW_LINE = { 104, 78, 48, 90 };
static const SDL_Color MENU_LINE = { 151, 114, 65, 190 };

typedef struct MenuWindow {
    float x, y, w; /* the column of the content */
    float foot; /* the top of the footer's buttons */
} MenuWindow;

static SDL_Texture *menu_board_middle, *menu_board_middle_shade, *menu_board_wide, *menu_board_wide_shade, *menu_divider,
    *menu_logo;

static void menu_windows_release(void)
{
    SDL_Texture** pictures[] = { &menu_board_middle, &menu_board_middle_shade, &menu_board_wide, &menu_board_wide_shade, &menu_divider, &menu_logo, &menu_plaques };
    for (int i = 0; i < SDL_arraysize(pictures); i++) {
        SDL_DestroyTexture(*pictures[i]);
        *pictures[i] = NULL;
    }
}

/* A board and its shadow on the table, both or none. */
static void menu_board_load(SDL_Texture** board, SDL_Texture** shade, const char* board_path, const char* shade_path)
{
    *board = menu_picture_load(board_path);
    *shade = menu_picture_load(shade_path);
    if (*board && *shade) {
        SDL_SetTextureBlendMode(*shade, SDL_BLENDMODE_MOD);
        return;
    }
    SDL_DestroyTexture(*board);
    SDL_DestroyTexture(*shade);
    *board = *shade = NULL;
}

static void menu_windows_load(void)
{
    menu_board_load(&menu_board_middle, &menu_board_middle_shade, "modern-ui/menu-board-middle.png", "modern-ui/menu-board-middle-shade.png");
    menu_board_load(&menu_board_wide, &menu_board_wide_shade, "modern-ui/menu-board-wide.png", "modern-ui/menu-board-wide-shade.png");
    menu_divider = menu_picture_load("modern-ui/menu-divider.png");
    menu_logo = menu_picture_load("modern-ui/menu-logo.png");
    menu_plaques = menu_picture_load("modern-ui/menu-plaques.png");
}

/* The pieces of a plaque meet on whole pixels of the screen. Otherwise a renderer
 * without subpixels leaves a gap between them. The hundredths survive its rounding. */
static SDL_FRect menu_pixels(float left, float top, float right, float bottom)
{
    float x = roundf(left * density), y = roundf(top * density);
    return (SDL_FRect) { (x + 0.01f) / density, (y + 0.01f) / density, (roundf(right * density) - x + 0.02f) / density,
        (roundf(bottom * density) - y + 0.02f) / density };
}

/* One of the two painted plaques, dark or lit, in one scale: the corners keep
 * their shape and only the straight middle gets longer. Its wood may be drawn out
 * by a half; a longer plaque repeats a part of it mirrored, so that no edge jumps.
 * The lower half of the picture has both plaques mirrored. */
static void menu_plaque_part(float left, float top, float right, float bottom, float scale, float x, float y, float height)
{
    const float cap = 44, whole = 260, start = x + cap, end = start + whole;
    SDL_Texture* texture = menu_plaques ? menu_plaques : main_menu_texture;
    float sx = menu_plaques ? 1 : main_menu_width / 1672, sy = menu_plaques ? 1 : main_menu_height / 941;
    float at = left + cap * scale, stop = right - cap * scale, length = (stop - at) / scale;
    float stretch = menu_plaques ? SDL_clamp(length / whole, 1, 1.5f) : fmaxf(length / whole, 1), rest = length / stretch;
    SDL_FRect src = { x * sx, y * sy, cap * sx, height * sy }, dst = menu_pixels(left, top, at, bottom);
    SDL_RenderTexture(renderer, texture, &src, &dst);
    src.x = end * sx;
    dst = menu_pixels(stop, top, right, bottom);
    SDL_RenderTexture(renderer, texture, &src, &dst);
    /* The way through the wood: forward to a, back to b, and so on to the right end. */
    int turns = rest > whole + 1 ? 2 * (int)ceilf((rest - whole) / 440) - 1 : 0;
    float back = (rest - whole) / (turns + 1), a = start + (whole + back) / 2, b = a - back;
    for (int i = 0; i < turns + 2; i++) {
        bool mirrored = i % 2 && i <= turns;
        float from = i == 0 ? start : b, to = i == turns + 1 ? end : a, next = at + (to - from) * scale * stretch;
        src = (SDL_FRect) { (mirrored ? cap + whole + cap - to : from) * sx, (mirrored ? y + 168 : y) * sy, (to - from) * sx, height * sy };
        dst = menu_pixels(at, top, i == turns + 1 ? stop : next, bottom);
        SDL_RenderTexture(renderer, texture, &src, &dst);
        at = next;
    }
}

static void menu_window_plaque(SDL_FRect rect, bool lit)
{
    float x = menu_plaques ? 0 : 662, y = menu_plaques ? (lit ? 85 : 0) : lit ? 333 : 432;
    float scale = fminf(rect.h / 83, rect.w / 92), right = rect.x + rect.w, bottom = rect.y + rect.h;
    if (rect.h <= 83 * scale + .5f) {
        menu_plaque_part(rect.x, rect.y, right, bottom, scale, x, y, 83);
        return;
    }
    /* A square: its short sides get longer, the corners do not. */
    float upper = rect.y + 34 * scale, lower = bottom - 37 * scale;
    menu_plaque_part(rect.x, rect.y, right, upper, scale, x, y, 34);
    menu_plaque_part(rect.x, upper, right, lower, scale, x, y + 34, 12);
    menu_plaque_part(rect.x, lower, right, bottom, scale, x, y + 46, 37);
}

/* A place cut into the board: for a list, a text, a picture or a field. */
static void menu_well(SDL_FRect rect)
{
    fill(rect, (SDL_Color) { 7, 4, 2, 150 });
    rule(rect.x, rect.y, rect.w, (SDL_Color) { 0, 0, 0, 230 });
    rule(rect.x, rect.y + 1, rect.w, (SDL_Color) { 0, 0, 0, 120 });
    fill((SDL_FRect) { rect.x, rect.y, 1, rect.h }, (SDL_Color) { 0, 0, 0, 200 });
    fill((SDL_FRect) { rect.x + rect.w - 1, rect.y, 1, rect.h }, (SDL_Color) { 128, 92, 48, 70 });
    rule(rect.x, rect.y + rect.h - 1, rect.w, (SDL_Color) { 128, 92, 48, 120 });
}

/* A value or a progress: a brass rod in a groove that is cut into the wood. The
 * light comes from above, so the groove is darkest under its upper edge. */
static void menu_groove(SDL_FRect rect, float start, float length)
{
    fill((SDL_FRect) { rect.x - 1, rect.y - 1, rect.w + 2, rect.h + 2 }, (SDL_Color) { 112, 76, 36, 255 });
    fill(rect, (SDL_Color) { 5, 3, 2, 255 });
    fill((SDL_FRect) { rect.x, rect.y + rect.h * .55f, rect.w, rect.h * .45f }, (SDL_Color) { 24, 13, 8, 255 });
    if (length <= 0) return;
    static const SDL_Color rod[] = { { 96, 58, 22, 255 }, { 190, 136, 62, 255 }, { 232, 192, 116, 255 }, { 206, 152, 72, 255 },
        { 164, 110, 46, 255 }, { 124, 78, 30, 255 }, { 78, 46, 18, 255 } };
    const int last = SDL_arraysize(rod) - 1;
    SDL_FRect bar = { rect.x + 1 + (rect.w - 2) * start, rect.y + 1, (rect.w - 2) * length, rect.h - 2 };
    /* One band for each line of the screen. Every band reaches the lower edge, so
     * no gap can open between two of them. */
    const int bands = SDL_max(last + 1, (int)(bar.h * density + 0.5f));
    for (int i = 0; i < bands; i++) {
        float tone = (float)last * i / (bands - 1), above = bar.h * i / bands;
        int k = SDL_min((int)tone, last - 1);
        SDL_Color from = rod[k], to = rod[k + 1];
        tone -= k;
        fill((SDL_FRect) { bar.x, bar.y + above, bar.w, bar.h - above },
            (SDL_Color) { from.r + (to.r - from.r) * tone, from.g + (to.g - from.g) * tone, from.b + (to.b - from.b) * tone, 255 });
    }
}

/* The largest scale, up to the given size, at which the label fits. */
static float menu_label_scale(const char* label, float size, float width)
{
    float natural = text_measure(4, label);
    return fminf(size / fonts[4].size, natural > 0 ? width / natural : 1);
}

/* Every label of a window stands on the same line of its plaque, with or without
 * letters that hang below it. */
static void menu_label(SDL_FRect rect, const char* label, SDL_Color color, bool pressed, float scale)
{
    float x = rect.x + (rect.w - text_measure(4, label) * scale) / 2;
    float cap = button_text_bounds(4, "H").h * scale;
    float y = rect.y + (rect.h + cap) / 2 - fonts[4].size * scale + (pressed ? 1 : 0);
    text_draw_scaled(4, label, x, y + 1.5f, (SDL_Color) { 12, 7, 3, 220 }, scale);
    text_draw_scaled(4, label, x, y, color, scale);
}

/* Larger letters grow upwards: the divider under them stays in its place. */
static void menu_title(float top, float width, const char* title)
{
    float center = canvas_w / 2, scale = menu_label_scale(title, MENU_TITLE, width - 120);
    menu_label((SDL_FRect) { center - width / 2, top, width, 48 }, title, GOLD, false, scale);
    if (!menu_divider) return;
    float w, h;
    SDL_GetTextureSize(menu_divider, &w, &h);
    w *= 900 / 941.0f * 940 / 941;
    h *= 900 / 941.0f;
    SDL_RenderTexture(renderer, menu_divider, NULL, &(SDL_FRect) { center - w / 2, top + 50 - h / 2, w, h });
}

static float menu_window_field(bool wide)
{
    return (canvas_h - 900) / 2 + (wide ? 99 : 121);
}

/* The places of a window with a title. */
static MenuWindow menu_window_place(bool wide)
{
    float width = wide ? 896 : 632;
    return (MenuWindow) { (canvas_w - width) / 2, menu_window_field(wide) + 72, width, (canvas_h - 900) / 2 + (wide ? MENU_FOOT : 657) };
}

/* The painted name of the game, lifted off the board of the main menu; the scale
 * is that of the painting. Without the picture the name is written. */
static void menu_name(float top, float width, float scale)
{
    if (!menu_logo) {
        menu_title(top, width, "Arcanum");
        return;
    }
    SDL_FRect rect = { canvas_w / 2 - 218 * scale, top - 28 * scale, 440 * scale, 172 * scale };
    SDL_RenderTexture(renderer, menu_logo, NULL, &rect);
}

/* Puts the table and one of the wide boards on the screen. The middle one stands on
 * the round stand of the pause menu, behind the gun; its picture has all three. The
 * wide one stands in front of everything: its lower edge is below the screen, so that
 * nothing of the table shows under it. Without the pictures the same places are inside
 * a plain frame. */
static MenuWindow menu_window(bool wide, const char* title)
{
    SDL_Texture *board = wide ? menu_board_wide : menu_board_middle, *shade = wide ? menu_board_wide_shade : menu_board_middle_shade;
    float center = canvas_w / 2, scale = 900 / 941.0f, top = (canvas_h - 900) / 2;
    SDL_FRect plain = wide ? (SDL_FRect) { center - 500, top + 74, 1000, 800 } : (SDL_FRect) { center - 366, top + 95, 732, 644 };
    MenuWindow m = menu_window_place(wide);
    /* The character sheet opens the portrait windows during the game: they keep its frame and buttons. */
    if (drawing_play_panel) {
        frame(plain);
        button_label(3, title, (SDL_FRect) { m.x, menu_window_field(wide), m.w, 52 }, true, GOLD);
        return m;
    }
    drawing_menu_window = true;
    draw_menu_background();
    if (menu_scene && board) {
        MenuLayout layout = menu_layout(canvas_w, canvas_h);
        SDL_FRect rect = wide ? (SDL_FRect) { center - 578 * scale, top + 24.5f * scale, 1156 * scale, 928 * scale }
                              : (SDL_FRect) { center - 440 * scale, top, 880 * scale, 941 * scale };
        SDL_RenderTexture(renderer, shade, NULL, &layout.shade);
        SDL_RenderTexture(renderer, board, NULL, &rect);
    } else
        frame(plain);
    if (title)
        menu_title(menu_window_field(wide), m.w, title);
    else {
        menu_name(menu_window_field(wide) + 28, m.w, 0.7f * scale);
        if (menu_logo) m.y += 60;
    }
    return m;
}

static void menu_window_rule(MenuWindow m)
{
    rule(m.x, m.foot - 12, m.w, MENU_LINE);
}

/* A row of a list: text on the dark ground, the chosen one is a lit plaque. */
static void menu_list_row(SDL_FRect rect, int action, const char* label, bool selected)
{
    bool hot = inside(rect, mouse_x, mouse_y) && !pad_focus_shown();
    if (selected) menu_window_plaque(rect, true);
    button_label(MENU_BUTTON_FONT, label, (SDL_FRect) { rect.x + 20, rect.y + 3, rect.w - 40, rect.h - 6 }, false,
        selected ? FOCUS_IVORY : hot ? UI_RED : MENU_IVORY);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, action, true, selected ? BRASS_WINDOW : BRASS_NONE };
}

/* A field for typing: a well, not a button. */
static void menu_field(SDL_FRect rect, int action, const char* text, bool focused, bool available)
{
    menu_well(rect);
    if (focused) outline(rect, GOLD);
    button_label(MENU_BUTTON_FONT, text, (SDL_FRect) { rect.x + 14, rect.y + 3, rect.w - 28, rect.h - 6 }, false,
        focused ? FOCUS_IVORY : MENU_IVORY);
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, action, available, BRASS_NONE };
}

/* Arrows around "2 / 5", in the middle of the given place. */
static void menu_pager(float center, float y, int less, int more, int page, int pages)
{
    char text[32];
    snprintf(text, sizeof(text), "%d / %d", page + 1, pages);
    button((SDL_FRect) { center - 92, y, MENU_BUTTON, MENU_BUTTON }, less, "<", -1, false, page > 0);
    button_label(1, text, (SDL_FRect) { center - 46, y, 92, MENU_BUTTON }, true, GOLD);
    button((SDL_FRect) { center + 48, y, MENU_BUTTON, MENU_BUTTON }, more, ">", -1, false, page + 1 < pages);
}

/* The short board: the main menu, the pause and the questions. Its places are
 * those of the painted menus, 1672 pixels wide. */
#define MENU_BOARD_LABEL 34

static float menu_board_label_width(void)
{
    return 306 * canvas_h / 941;
}

static SDL_FRect menu_board_row(int slot, int row)
{
    SDL_FRect bounds = main_menu_bounds();
    float scale = bounds.w / 1672;
    return (SDL_FRect) { bounds.x + 645 * scale, bounds.y + (296 + slot * 42 + row * 84) * scale, 382 * scale, 72 * scale };
}

static void menu_board_button(SDL_FRect rect, int action, const char* label, float size, bool available)
{
    button(rect, action, "", -1, false, available);
    menu_label(rect, label, menu_control_color(rect, false, available), available && pressed_action == action, size);
}

static void menu_short_board(const char* title)
{
    SDL_FRect bounds = main_menu_bounds();
    float scale = bounds.w / 1672;
    drawing_menu_window = true;
    if (!draw_menu_scene(menu_board_plain)) {
        fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 255 });
        SDL_RenderTexture(renderer, single_player_texture, NULL, &bounds);
    }
    if (title) menu_title(bounds.y + 176 * scale, 440 * scale, title);
    else menu_name(bounds.y + 176 * scale, 440 * scale, scale);
}

/* The buttons of a dialog stand one below the other at the end of its board.
 * menu_choice_size is the scale of their painted letters, 0 for the plain ones. */
static float menu_choice_size;

static SDL_FRect menu_choice(MenuWindow m, int index, int count)
{
    const float height = MENU_CHOICE_STEP - 8;
    return (SDL_FRect) { m.x + (m.w - MENU_CHOICE) / 2, m.foot + MENU_BUTTON - height - (count - 1 - index) * MENU_CHOICE_STEP, MENU_CHOICE, height };
}

/* The height of a text whose letters take this part of their chosen size. */
static float menu_explanation_height(const char* text, float width, float size)
{
    return menu_paragraph(text, (SDL_FRect) { 0, 0, width / size, 0 }, 0, MUTED) * text_line_height() * size;
}

/* A short text with a fixed place. Enlarged letters give way until all of it fits. */
static void menu_explanation(const char* text, SDL_FRect rect, SDL_Color color)
{
    float scale = 1, least = text_scale > 100 ? 100.0f / text_scale : 1, x, y;
    while (scale > least && menu_explanation_height(text, rect.w, scale) > rect.h + 0.5f)
        scale = fmaxf(least, scale - 0.04f);
    SDL_GetRenderScale(renderer, &x, &y);
    SDL_SetRenderScale(renderer, x * scale, y * scale);
    menu_paragraph(text, (SDL_FRect) { rect.x / scale, rect.y / scale, rect.w / scale, (rect.h + 0.5f) / scale }, 0, color);
    SDL_SetRenderScale(renderer, x, y);
}

/* "- 12 +" at the end of a row. */
static void menu_stepper(float right, float y, const char* value, int less, int more, bool can_less, bool can_more)
{
    const float width = 180;
    button((SDL_FRect) { right - width, y, MENU_CONTROL, MENU_CONTROL }, less, "-", -1, false, can_less);
    button_label(1, value, (SDL_FRect) { right - width + MENU_CONTROL + 4, y, width - 2 * MENU_CONTROL - 8, MENU_CONTROL }, true, MENU_IVORY);
    button((SDL_FRect) { right - MENU_CONTROL, y, MENU_CONTROL, MENU_CONTROL }, more, "+", -1, false, can_more);
}

/* A longer text in its well, with arrows only when it does not fit. */
static int menu_text_well(SDL_FRect rect, const char* text, int* scroll, SDL_Color color, int up, int down)
{
    menu_well(rect);
    SDL_FRect content = { rect.x + 14, rect.y + 12, rect.w - 28 - MENU_CONTROL - 8, rect.h - 24 };
    int rows = menu_paragraph(text, (SDL_FRect) { content.x, content.y, content.w, 0 }, 0, color);
    int most = SDL_max(0, rows - (int)(content.h / text_line_height()));
    if (*scroll > most) *scroll = most;
    menu_paragraph(text, content, *scroll, color);
    if (most > 0) {
        float x = rect.x + rect.w - MENU_CONTROL - 8;
        button((SDL_FRect) { x, rect.y + 8, MENU_CONTROL, MENU_CONTROL }, up, "^", -1, false, *scroll > 0);
        button((SDL_FRect) { x, rect.y + rect.h - MENU_CONTROL - 8, MENU_CONTROL, MENU_CONTROL }, down, "v", -1, false, *scroll < most);
    }
    return most;
}
