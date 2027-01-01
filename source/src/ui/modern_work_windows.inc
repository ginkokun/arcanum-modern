/* The windows of skills and schematics on their walnut case, and what they share with
 * modern_spell_window.inc and modern_small_windows.inc. Included by modern_panels.inc.
 * Only the look and the places are here: what a control does is the same with and
 * without the pictures.
 * tools/game-fittings makes the pieces the inventory does not have. */
#include "modern_game_fittings.inc"
#include "modern_game_papers.inc"
#include "modern_game_hero.inc"

static SDL_Texture* game_fittings_sheet;
static SDL_Texture* game_papers_sheet; /* what one reads */
enum { SCHEMATIC_KEYS = 734 }; /* where the lowest row of the schematics begins, in their case */

static SDL_FRect work_tips; /* where the controller's tips stand, empty without one */
static SDL_FRect work_tips_back; /* the tip of the way back, if it stands apart */
static bool work_tips_above;

static bool pad_work_focus(int action);
static float pad_work_tips(SDL_FRect r, bool draw);
static float pad_work_tip(bool back, SDL_FRect r, bool draw);
static float game_tips_height(void);
static SDL_FRect sheet_box(void);
static void sheet_tips_place(SDL_FRect box, bool above);

static void work_windows_release(void)
{
    SDL_DestroyTexture(game_fittings_sheet);
    SDL_DestroyTexture(game_papers_sheet);
    SDL_DestroyTexture(game_hero_sheet);
    game_fittings_sheet = game_papers_sheet = game_hero_sheet = NULL;
}

static SDL_Texture* work_sheet_load(const char* name, int width, int height)
{
    float w = 0, h = 0;
    SDL_Texture* sheet = menu_picture_load(name);
    if (!sheet) return NULL;
    SDL_GetTextureSize(sheet, &w, &h);
    if (w == width && h == height) return sheet;
    SDL_DestroyTexture(sheet);
    return NULL;
}

/* Without their sheet, or without the case, these windows keep their former look. */
static void work_windows_load(void)
{
    if (game_sheet) game_fittings_sheet = work_sheet_load("modern-ui/game-fittings.png", GAME_FITTINGS_WIDTH, GAME_FITTINGS_HEIGHT);
    if (game_fittings_sheet) game_papers_sheet = work_sheet_load("modern-ui/game-papers.png", GAME_PAPERS_WIDTH, GAME_PAPERS_HEIGHT);
    if (game_fittings_sheet) game_hero_sheet = work_sheet_load("modern-ui/game-hero.png", GAME_HERO_WIDTH, GAME_HERO_HEIGHT);
}

static void work_piece_tinted(int fitting, SDL_FRect rect, SDL_Color tint)
{
    game_sheet_piece(game_fittings_sheet, &game_fittings[fitting], rect, tint);
}

static void work_piece(int fitting, SDL_FRect rect)
{
    work_piece_tinted(fitting, rect, (SDL_Color) { 255, 255, 255, 255 });
}

/* The character sheet, the map, spells and skills, sleep, schematics, the points of fate, and what one reads. */
static bool work_window_shown(void)
{
    const int panel = native_panel();
    if (panel == 1) return game_hero_sheet && !portrait_editor.active;
    return panel == 9 || panel == 3 ? game_papers_sheet != NULL : game_fittings_sheet && panel >= 5 && panel <= 8;
}

/* The amount of a thing to take, over the inventory. */
static bool work_quantity_shown(void)
{
    return game_fittings_sheet && native_panel() == 2 && intgame_mode_get() == INTGAME_MODE_QUANTITY;
}

/* In the middle of the screen, or higher while the note of a lesson lies at the bottom. */
static SDL_FRect work_box(float width, float height)
{
    float y = (canvas_h - height) / 2;
    if (tutorial_note_height > 0) y = fminf(y, fmaxf(6, canvas_h - height - tutorial_note_height - 13));
    return (SDL_FRect) { (canvas_w - width) / 2, y, width, height };
}

/* The schematics are so high that they make room for a short note only. A longer one lies
 * higher itself, over the row of buttons, and leaves the case where it is. */
static bool work_schematic_rises(float note)
{
    return note <= canvas_h - 816;
}

static SDL_FRect work_schematic_box(void)
{
    const float width = fminf(1640 / 1.2f, canvas_w - 28), height = 1000 / 1.2f;
    if (work_schematic_rises(tutorial_note_height)) return work_box(width, height);
    return (SDL_FRect) { (canvas_w - width) / 2, (canvas_h - height) / 2, width, height };
}

/* From the note of a lesson down to the edge of the screen. */
static float work_lesson_footer(float note)
{
    if (native_panel() != 7 || work_schematic_rises(note)) return 5;
    return canvas_h - (canvas_h - 1000 / 1.2f) / 2 - SCHEMATIC_KEYS + 6;
}

/* What is read in two pages or in columns is wider. All of them are as high as the screen and
 * cannot rise over the note of a lesson: they get lower, and what has no room stands on the
 * next page. */
static SDL_FRect work_written_box(void)
{
    const int kind = modern_written_kind();
    const float note = tutorial_note_height > 0 ? tutorial_note_height + 5 : 7.3f;
    return work_box(fminf(kind == WRITTEN_TYPE_BOOK || kind == WRITTEN_TYPE_NEWSPAPER ? 1350 : 1020, canvas_w - 28), canvas_h - 16 - note);
}

/* A little higher than before, with its lower buttons where they were and room for the signs of
 * the controller above it. Over the note of a lesson it gets lower from below. */
static SDL_FRect work_map_box(void)
{
    const float width = fminf(1440, canvas_w - 28), top = (canvas_h - 826) / 2, high = (canvas_h + 833.3f) / 2 - top;
    return (SDL_FRect) { (canvas_w - width) / 2, top, width, tutorial_note_height > 0 ? fminf(high, canvas_h - top - 13 - tutorial_note_height) : high };
}

/* The world stays in view behind the window, darker and without the bars. Behind the
 * sheet, the schematics and the map, and behind a letter opened in the inventory, the engine still paints the
 * window of 2001, as game_window_over_world() has it for the inventory: where that would
 * look out from under the case, nothing is seen. */
static bool work_window_over_world(void)
{
    const int panel = native_panel();
    if (mainmenu_ui_is_active()) return false;
    if (panel != 1 && panel != 7 && panel != 3 && (panel != 9 || !inven_ui_is_created())) return true;
    SDL_FRect box = panel == 1 ? sheet_box() : panel == 7 ? work_schematic_box() : panel == 3 ? work_map_box() : work_written_box();
    return game_hides_former(box.w, canvas_h / 2 - box.y);
}

static void work_backdrop(void)
{
    inventory_hover_rect = (SDL_FRect) { 0 }; /* the controller's frame would go round the last thing of the inventory */
    if (native_panel() == 8) return; /* work_backdrop_early() was there */
    if (work_window_over_world()) fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 117 });
    else panel_backdrop();
}

/* What people say in the world can be read beside the points of fate, as before: the dark lies
 * under their words, not over them. */
static void work_backdrop_early(void)
{
    if (work_window_shown() && native_panel() == 8) fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 117 });
}

/* Letters with their ink, not their line, in the middle of r. */
static void work_ink(const char* text, SDL_FRect r, SDL_Color color, float scale)
{
    SDL_FRect ink = button_text_bounds(3, text);
    text_draw_scaled(3, text, r.x + (r.w - ink.w * scale) / 2 - ink.x * scale, r.y + (r.h - ink.h * scale) / 2 - ink.y * scale, color, scale);
}

/* Where the letters of the window's name stand. */
static float work_title_line;

/* A name on a brass plate with two screws. */
static void work_plate_title(SDL_FRect plate, const char* text, float scale)
{
    const SDL_FRect ink = button_text_bounds(3, text);
    work_piece(FITTING_TITLE, plate);
    for (int i = 0; i < 2; i++) work_piece(FITTING_SCREW, (SDL_FRect) { plate.x + (i ? plate.w - 8.8f : 8.8f) - 10 / 3.f, plate.y + plate.h / 2 - 10 / 3.f, 20 / 3.f, 20 / 3.f });
    work_ink(text, plate, GAME_GOLD, scale);
    work_title_line = plate.y + (plate.h - ink.h * scale) / 2 + (fonts[3].size - ink.y) * scale;
}

/* The name of the window on its brass plate, at the upper left corner of the wood. The
 * plate is higher for large letters, which stay clear of its brass and of the two screws,
 * and keeps clear of the steel corner, also where a small screen rounds both to its pixels.
 * Only a name that is too long or too high for the largest plate has smaller ones. */
static SDL_FRect work_title(SDL_FRect box, const char* text)
{
    const float side = 22, clear = 9, widest = box.w * .43f, highest = 54.8f;
    SDL_FRect ink = button_text_bounds(3, text), plate = { 0 };
    if (ink.w <= 0 || ink.h <= 0) return plate;
    float scale = fminf(1, fminf((widest - 2 * side) / ink.w, (highest - 2 * clear) / ink.h));
    plate.w = fmaxf(250, ceilf(ink.w * scale) + 2 * side);
    plate.h = SDL_clamp(ceilf(ink.h * scale) + 2 * clear, 40, highest);
    plate.x = floorf(box.x + 30);
    plate.y = fmaxf(box.y + 18.2f, floorf(box.y + 42 - plate.h / 2));
    work_plate_title(plate, text, scale);
    return plate;
}

/* The controller's ring is 3 units wide and runs along the edge of a control: with 6 units
 * from there to the brass of a frame, 4 stay free. */
static SDL_FRect work_inset(SDL_FRect cell, float x, float y)
{
    return (SDL_FRect) { cell.x + x, cell.y + y, cell.w - 2 * x, cell.h - 2 * y };
}

/* Under the pointer, or in the controller's focus: then a pointer left behind counts for nothing. */
static bool work_hovered(SDL_FRect rect, int action)
{
    return pad_focus_shown() ? pad_work_focus(action) : inside(rect, mouse_x, mouse_y);
}

/* A row on the wool: red light on it under the pointer and in the controller's focus, as in
 * a trade, darker while it is held down, and the control. The ring of the focus and the
 * words of the row come later. */
static SDL_Color work_row(SDL_FRect rect, int action, bool available)
{
    bool hover = available && work_hovered(rect, action);
    if (hover) game_row_light(rect);
    if (hover && pressed_action == action) fill(rect, (SDL_Color) { 0, 0, 0, 90 });
    game_control(rect, action, available);
    return game_control_color(false, hover, available);
}

/* A key of a size of its own: the shared one would be drawn out. Red light falls on the wood in
 * its brass collar while it is chosen or under the pointer. */
static SDL_Color work_plate(int fitting, SDL_FRect rect, int action, bool chosen, bool available)
{
    const bool under = available && inside(rect, mouse_x, mouse_y), hover = under && !pad_focus_shown();
    const Uint8 shade = !available ? 110 : under && pressed_action == action ? 170 : 255;
    work_piece_tinted(fitting, rect, (SDL_Color) { shade, shade, shade, 255 });
    if (chosen || hover) game_row_light(work_inset(rect, 5.8f, 5.8f));
    game_control(rect, action, available);
    return game_control_color(false, chosen || hover, available);
}

/* The key that turns a page. The triangle fills eight tenths of its cell, and is as large
 * as on the former keys: 28 units on a wide one, 21 on a narrow one. */
static void work_turn(SDL_FRect rect, int action, bool next, bool available)
{
    const float side = fminf(28, rect.w * .45f) * 30 / 24;
    button(rect, action, "", -1, false, available);
    SDL_FRect mark = { rect.x + (rect.w - side) / 2, rect.y + (rect.h - side) / 2, side, side };
    Uint8 shade = available ? 255 : 110;
    work_piece_tinted(next ? FITTING_NEXT : FITTING_PREVIOUS, mark, (SDL_Color) { shade, shade, shade, 255 });
}

/* The number of the page between two controls. */
static void work_page(SDL_FRect left, SDL_FRect right, int page, int count)
{
    char text[32];
    snprintf(text, sizeof(text), "%d / %d", page, count);
    button_label(1, text, (SDL_FRect) { left.x + left.w, left.y, right.x - left.x - left.w, left.h }, true, GAME_TEXT);
}

/* The spell, skill or item of a quick slot is named under the slots: on the free wood of
 * the spells, where the controller's tips leave it, and under the case of the skills. A name
 * too long for the wood goes under the case as well, with the letters the player chose.
 * Over the slots it would cover the window. */
static SDL_FRect work_slot_wood, work_slot_case;

static SDL_FRect work_slot_slip(const char* text, SDL_FRect slot)
{
    const SDL_FRect r = work_slot_case;
    float width = fminf(ceilf(text_measure(1, text)) + 30, canvas_w - 24), side = fminf(r.x, (canvas_w - width) / 2);
    float x = SDL_clamp(slot.x + slot.w / 2 - width / 2, side, canvas_w - side - width);
    float height = menu_paragraph(text, (SDL_FRect) { 0, 0, width - 28, 0 }, 0, GAME_TEXT) * text_line_height() + 12;
    /* One line of the largest letters has just enough room under the case of the spells. */
    return (SDL_FRect) { x, fminf(r.y + r.h + 8, canvas_h - height - 4), width, height };
}

static bool work_slot_hint(const char* text, SDL_FRect slot)
{
    if (native_panel() != 5 || !drawing_game_window) return false;
    ButtonTextLayout layout;
    if (work_slot_wood.w > 0 && button_label_scale(1, text, work_slot_wood.w, work_slot_wood.h, &layout) == 1 && !layout.shortened) {
        button_label(1, text, work_slot_wood, true, GAME_CHOSEN);
        return true;
    }
    SDL_FRect slip = work_slot_slip(text, slot);
    hud_slip(slip);
    menu_paragraph(text, work_inset(slip, 14, 6), 0, GAME_TEXT);
    return true;
}

/* These windows have few tips: they stand on the wood, in the middle or from the right.
 * On narrow wood they stand one under the other, and where that is too low as well they
 * hang over the window, as before. */
static void work_tips_place(SDL_FRect wood, bool center, SDL_FRect box)
{
    work_tips = work_tips_back = (SDL_FRect) { 0 };
    if (!gamepad.active || !gamepad.enabled || !gamepad.device) return;
    float height = game_tips_height(), width = pad_work_tips((SDL_FRect) { 0, 0, 0, height }, false);
    if (width > wood.w && wood.h >= 2.3f * height + 12) {
        height *= 2.3f;
        width = pad_work_tips((SDL_FRect) { 0, 0, 0, height }, false);
    }
    work_tips_above = width > wood.w;
    if (!work_tips_above) work_tips = (SDL_FRect) { wood.x + (wood.w - width) / (center ? 2 : 1), wood.y + (wood.h - height) / 2, width, height };
    else {
        height = fminf(height, fmaxf(28, box.y - 9)); /* the letters need less than their row */
        work_tips = (SDL_FRect) { fmaxf(12, (canvas_w - width) / 2), fmaxf(0, (box.y - height) / 2), width, height };
    }
    work_tips.x = floorf(work_tips.x);
    work_tips.y = floorf(work_tips.y);
}

/* One tip on either side of a button in the middle. */
static void work_tips_sides(SDL_FRect left, SDL_FRect right)
{
    work_tips = work_tips_back = (SDL_FRect) { 0 };
    work_tips_above = false;
    if (!gamepad.active || !gamepad.enabled || !gamepad.device) return;
    const float height = game_tips_height(), confirm = pad_work_tip(false, (SDL_FRect) { 0, 0, 0, height }, false), back = pad_work_tip(true, (SDL_FRect) { 0, 0, 0, height }, false);
    work_tips = (SDL_FRect) { floorf(left.x + (left.w - confirm) / 2), floorf(left.y + (left.h - height) / 2), confirm, height };
    work_tips_back = (SDL_FRect) { floorf(right.x + (right.w - back) / 2), work_tips.y, back, height };
}

/* ---- skills ---- */

typedef struct SkillPlaces {
    SDL_FRect box, tray, dock, cancel;
} SkillPlaces;

static SkillPlaces skill_places(void)
{
    SkillPlaces p;
    p.box = work_box(1100, 610);
    p.tray = (SDL_FRect) { p.box.x + 34, p.box.y + 86, 1032, 422 };
    p.dock = (SDL_FRect) { p.box.x + 30, p.box.y + 535, 600, 48 };
    p.cancel = (SDL_FRect) { p.box.x + 832, p.box.y + 534, 238, 50 };
    return p;
}

static SDL_FRect skill_row(const SkillPlaces* p, int i)
{
    float height = (p->tray.h - 6) / 4;
    return (SDL_FRect) { p->tray.x, p->tray.y + 3 + i * height, p->tray.w, height };
}

/* The picture of a skill without its own silver frame, in a frame like the others. */
static void draw_skill_picture(int number, SDL_FRect frame_rect)
{
    const float rim = 10.4f;
    SDL_FRect window_rect = { frame_rect.x + rim, frame_rect.y + rim, frame_rect.w - 2 * rim, frame_rect.h - 2 * rim }, cell;
    work_piece(FITTING_SKILL, frame_rect);
    if (number < 0) return;
    if (skill_icons_texture && skill_icon_cell(number, &cell)) {
        cell = (SDL_FRect) { cell.x + 58, cell.y + 49, 430, 430 };
        SDL_RenderTexture(renderer, skill_icons_texture, &cell, &window_rect);
    } else draw_art(number, work_inset(frame_rect, 4, 4), true); /* with the frame of its own */
}

static void draw_skill_window(void)
{
    SkillPlaces p = skill_places();
    work_backdrop();
    drawing_game_window = true;
    game_case(p.box);
    work_title(p.box, character_text(132));
    game_tray(p.tray);
    for (int i = 0; i < 4; i++) {
        SDL_FRect row = skill_row(&p, i);
        int number = sub_579F50(i);
        SDL_Color color = work_row(work_inset(row, 6, 3), 880 + i, number != -1);
        if (i) game_seam((SDL_FRect) { row.x + 11, row.y - 1, row.w - 22, 2 });
        draw_skill_picture(number, (SDL_FRect) { row.x + 14, row.y + (row.h - 86) / 2, 86, 86 });
        button_label(3, game_text(sub_57A700(i)), (SDL_FRect) { row.x + 118, row.y + 4, row.w - 136, row.h - 8 }, false, color);
    }
    binding_dock = p.dock;
    work_slot_wood = (SDL_FRect) { 0 };
    work_slot_case = p.box;
    menu_button(p.cancel, 840, menu_text(54), true);
    work_tips_place((SDL_FRect) { p.box.x + 520, p.box.y + 22, p.box.w - 550, 40 }, false, p.box);
}

/* ---- schematics ---- */

typedef struct SchematicPlaces {
    SDL_FRect box, field, view[2], slate, paper, up, down, need, part[2], notice, previous, next, combine, help, close;
} SchematicPlaces;

static SchematicPlaces schematic_places(void)
{
    SchematicPlaces p;
    p.box = work_schematic_box();
    float y = p.box.y, l = p.box.x + 30, inner = p.box.w - 60;
    float half = (inner - 40 / 3.f) / 2, right = l + 1160 / 3.f, rest = inner - 1160 / 3.f, part = (rest - 20) / 2;
    /* Larger letters need a little more than the drawing gives them. */
    float more = text_scale > 100 ? 5 : 0, needs = y + 604.2f - more;
    p.field = (SDL_FRect) { l, y + 75, inner, 104.2f };
    p.view[0] = (SDL_FRect) { l, y + 192.4f - more, half, 132 + 2 * more };
    p.view[1] = (SDL_FRect) { l + inner - half, y + 192.4f - more, half, 132 + 2 * more };
    p.slate = (SDL_FRect) { l, y + 339.2f, 1100 / 3.f, 250 };
    p.paper = (SDL_FRect) { right, y + 342.5f, rest - 50, 243.3f };
    /* The painted arrows end with the paper; their places are a little higher than they are. */
    p.up = (SDL_FRect) { l + inner - 36.7f, y + 340.4f, 36.7f, 46 };
    p.down = (SDL_FRect) { l + inner - 36.7f, y + 541.9f, 36.7f, 46 };
    p.need = (SDL_FRect) { l, needs, 1100 / 3.f, 80 + more };
    p.part[0] = (SDL_FRect) { right, needs, part, 80 + more };
    p.part[1] = (SDL_FRect) { right + part + 20, needs, part, 80 + more };
    p.notice = (SDL_FRect) { l, y + 686, inner, 40 };
    p.previous = (SDL_FRect) { l, y + 745, 70, 48.3f };
    p.next = (SDL_FRect) { l + 158.3f, y + 745, 70, 48.3f };
    p.combine = (SDL_FRect) { l + 255, y + SCHEMATIC_KEYS, 80, 70 };
    p.close = (SDL_FRect) { l + inner - 225, y + 745, 225, 48.3f };
    p.help = (SDL_FRect) { l + 355, y + 732, p.close.x - 20 - l - 355, 80 };
    /* The note of a lesson under the case leaves the last line of it free too. */
    if (tutorial_note_height > 0 && work_schematic_rises(tutorial_note_height)) p.help.y = fminf(p.help.y, canvas_h - 6 - tutorial_note_height - p.help.h);
    return p;
}

static SDL_FRect schematic_tab(const SchematicPlaces* p, int i)
{
    const float rim = 10 / 3.f, wide = (p->field.w - 2 * rim) / 4, high = (p->field.h - 2 * rim) / 2;
    return (SDL_FRect) { p->field.x + rim + (i % 4) * wide, p->field.y + rim + i / 4 * high, wide, high };
}

static void draw_schematic_tabs(const SchematicPlaces* p, int chosen)
{
    work_piece(FITTING_FIELD, p->field);
    game_seam((SDL_FRect) { p->field.x + 3, p->field.y + p->field.h / 2 - 1, p->field.w - 6, 2 });
    for (int i = 0; i < 8; i++) {
        SDL_FRect r = schematic_tab(p, i);
        bool hover = work_hovered(r, 930 + i);
        if (i == chosen || hover) game_row_light(r);
        button_label(MENU_BUTTON_FONT, game_text(tech_discipline_name_get(i)), (SDL_FRect) { r.x + 12, r.y + 3, r.w - 24, r.h - 6 }, true,
            i == chosen || hover ? GAME_CHOSEN : GAME_TEXT);
        game_control(r, 930 + i, true);
    }
    for (int i = 1; i < 4; i++) {
        SDL_FRect r = schematic_tab(p, i);
        work_piece(FITTING_BAR, (SDL_FRect) { r.x - 5 / 6.f, p->field.y + 3, 5 / 3.f, p->field.h - 6 });
    }
}

/* An explanation keeps the letters the player chose. Its lines stand closer together when
 * there are many; what still does not fit ends in dots, as on a button, and while its
 * control is under the pointer or in the focus the whole text lies on a slip beside part. */
static char work_slip_text[4096];
static SDL_FRect work_slip_part;

static void work_paragraph(int font, const char* text, SDL_FRect rect, SDL_Color color, SDL_FRect part, bool hovered)
{
    const SDL_FRect letters = button_text_bounds(font, "Ág"), field = { 0, 0, rect.w, 0 };
    const float size = fonts[font].size;
    const int most = SDL_max(1, (int)((rect.h - letters.h) / size + 1.01f));
    int rows = text_paragraph(font, size, text, field, 0, color, false);
    char cut[2048];
    if (rows > most) {
        size_t low = 0, high = SDL_min(strlen(text), sizeof(cut) - 4);
        while (low < high) {
            size_t middle = (low + high + 1) / 2;
            snprintf(cut, sizeof(cut), "%.*s...", (int)middle, text);
            if (text_paragraph(font, size, cut, field, 0, color, false) <= most) low = middle;
            else high = middle - 1;
        }
        while (low && (((unsigned char)text[low] & 0xc0) == 0x80 || text[low - 1] == ' ')) low--;
        snprintf(cut, sizeof(cut), "%.*s...", (int)low, text);
        if (hovered) {
            if (*work_slip_text) SDL_strlcat(work_slip_text, "\n", sizeof(work_slip_text));
            SDL_strlcat(work_slip_text, text, sizeof(work_slip_text));
            work_slip_part = part;
        }
        text = cut;
        rows = most;
    }
    float step = SDL_clamp((rect.h - letters.h) / SDL_max(1, rows - 1), size, size * 1.25f);
    float top = rect.y + (rect.h - (rows - 1) * step - letters.h) / 2 - letters.y;
    text_paragraph(font, step, text, (SDL_FRect) { rect.x, top, rect.w, (rows + .01f) * step }, 0, color, false);
}

/* The slip hides nothing of the part: it lies over or under it, where there is more room.
 * Over the schematic it covers the two kinds as a whole, not half of their words. Under a kind
 * there is the schematic, which one chose that kind to see: right after the press no slip
 * covers it, and the slip is back with the next look at the words. */
static SDL_FRect work_slip_place(void)
{
    const SDL_FRect part = work_slip_part;
    const float step = text_line_height(), over = part.y - 14, under = canvas_h - part.y - part.h - 14;
    float height = text_paragraph(1, step, work_slip_text, (SDL_FRect) { 0, 0, part.w - 36, 0 }, 0, GAME_TEXT, false) * step + 24;
    height = fminf(height, fmaxf(over, under));
    if (under >= over) return (SDL_FRect) { part.x, part.y + part.h + 6, part.w, height };
    height = fmaxf(height, part.y - 6 - (schematic_places().view[0].y - 3));
    return (SDL_FRect) { part.x, part.y - 6 - height, part.w, height };
}

static void work_slip(void)
{
    if (!*work_slip_text) return;
    SDL_FRect slip = work_slip_place();
    const float step = text_line_height();
    float spare = slip.h - 24 - text_paragraph(1, step, work_slip_text, (SDL_FRect) { 0, 0, slip.w - 36, 0 }, 0, GAME_TEXT, false) * step;
    hud_slip(slip);
    text_paragraph(1, step, work_slip_text, work_inset(slip, 18, 12 + fmaxf(0, spare / 2)), 0, GAME_TEXT, false);
    *work_slip_text = 0;
}

/* The game's own drawing lies on the board; faint lines help to measure it. */
static void draw_schematic_slate(SDL_FRect r, const ModernSchematic* scheme)
{
    const SDL_Color line = { 160, 190, 190, 12 };
    SDL_FRect inner = { r.x + 5, r.y + 5, r.w - 10, r.h - 10 };
    work_piece(FITTING_SLATE, r);
    for (float x = 18; x < inner.w; x += 18) fill((SDL_FRect) { inner.x + x, inner.y, 1, inner.h }, line);
    for (float y = 17.2f; y < inner.h; y += 17.2f) fill((SDL_FRect) { inner.x, inner.y + y, inner.w, 1 }, line);
    if (scheme->id >= 0) draw_art(scheme->art, (SDL_FRect) { inner.x + 4, inner.y + 4, inner.w - 8, inner.h - 8 }, true);
}

/* A name over a thin rule with a small diamond in the middle. */
static float work_paper_title(SDL_FRect paper, const char* text)
{
    const SDL_Color faint = { 74, 42, 16, 140 }, dark = { 74, 42, 16, 178 };
    float height = fmaxf(30, fonts[3].size), top = fmaxf(5, 13 - (height - 30) / 2), y = paper.y + top + height + 4, middle = paper.x + paper.w / 2, long_ = paper.w / 2 - 42;
    int font = button_text_bounds(3, text).w > paper.w - 60 ? 2 : 3;
    button_label(font, text, (SDL_FRect) { paper.x + 30, paper.y + top, paper.w - 60, height }, true, INK);
    rule(middle - long_, y, long_ - 25, faint);
    rule(middle + 25, y, long_ - 25, faint);
    for (int i = -3; i <= 3; i++) {
        float half = 7.5f - 2.1f * abs(i);
        fill((SDL_FRect) { middle - half, y + i, 2 * half, 1 }, dark);
    }
    return y + 9;
}

static void draw_schematic_paper(const SchematicPlaces* p, const ModernSchematic* scheme)
{
    work_piece(FITTING_PAPER, p->paper);
    description_max = 0;
    if (scheme->id >= 0) {
        char description[8192] = "";
        if (*scheme->firearms) {
            from_game(scheme->firearms, description, sizeof(description));
            SDL_strlcat(description, "\n", sizeof(description));
        }
        SDL_strlcat(description, game_text(scheme->description), sizeof(description));
        float y = work_paper_title(p->paper, game_text(scheme->name)), bottom = p->paper.y + p->paper.h - 8;
        SDL_FRect text = { p->paper.x + 24.5f, y, p->paper.w - 49, bottom - y };
        int rows = menu_paragraph(description, (SDL_FRect) { 0, 0, text.w, 0 }, 0, INK);
        description_max = SDL_max(0, rows - (int)(text.h / text_line_height()));
        menu_paragraph(description, text, SDL_min(description_scroll, description_max), INK);
    }
    description_scroll = SDL_min(description_scroll, description_max); /* an empty sheet has nothing to scroll */
    menu_button(p->up, 540, "^", description_scroll > 0);
    menu_button(p->down, 541, "v", description_scroll < description_max);
}

/* What a found schematic asks for, a row each. draw_requirements() has the same for an item. */
static void draw_schematic_needs(const ModernRequirements* needs, SDL_FRect row)
{
    for (int i = 0; i < needs->count; i++, row.y += row.h) {
        const ModernExpertise* need = &needs->entries[i];
        const char* name = game_text(tech_discipline_name_get(need->discipline));
        char value[48];
        snprintf(value, sizeof(value), "%d / %d+", need->current, need->minimum);
        if (button_text_bounds(0, name).w + button_text_bounds(0, value).w + 12 > row.w) snprintf(value, sizeof(value), "%d/%d+", need->current, need->minimum);
        float width = ceilf(button_text_bounds(0, value).w) + 2;
        button_label(0, name, (SDL_FRect) { row.x, row.y, row.w - width - 6, row.h }, false, GAME_TEXT);
        button_label(0, value, (SDL_FRect) { row.x + row.w - width, row.y, width, row.h }, true, need->current >= need->minimum ? GAME_TEXT : GAME_BAD);
        if (inside(row, mouse_x, mouse_y)) snprintf(button_overflow_hint, sizeof(button_overflow_hint), "%s  %d / %d+", name, need->current, need->minimum);
    }
}

static void draw_schematic_parts(const SchematicPlaces* p, const ModernSchematic* scheme)
{
    int64_t parts[] = { scheme->component1, scheme->component2 };
    if (scheme->id < 0) return; /* the title page of a discipline has parts too, but shows none */
    if (scheme->requirements.count) {
        /* Large letters with a tail or an accent stay clear of the brass over and under them. */
        const float row = text_scale > 100 ? 39.5f : 40;
        game_piece(PIECE_WELL, p->need);
        if (scheme->requirements.count > 1) game_seam((SDL_FRect) { p->need.x + 12, p->need.y + p->need.h / 2 - 1, p->need.w - 24, 2 });
        draw_schematic_needs(&scheme->requirements, (SDL_FRect) { p->need.x + 14, p->need.y + p->need.h / 2 - scheme->requirements.count * row / 2, p->need.w - 28, row });
    }
    for (int i = 0; i < 2; i++) {
        SDL_FRect r = p->part[i];
        float gap = r.w > 400 ? 24 : 8;
        if (!parts[i]) continue;
        game_piece(PIECE_TRAY, r);
        game_item(obj_field_int32_get(parts[i], OBJ_F_ITEM_INV_AID), (SDL_FRect) { r.x + gap, r.y + (r.h - 64) / 2, 64, 64 }, 0);
        button_label(1, actor_name(parts[i]), (SDL_FRect) { r.x + 2 * gap + 66, r.y + 4, r.w - 3 * gap - 66, r.h - 8 }, false, GAME_TEXT);
    }
    if (parts[0] && parts[1]) work_piece(FITTING_PLUS, (SDL_FRect) { p->part[1].x - 17.5f, p->part[1].y + (p->part[1].h - 15) / 2, 15, 15 });
}

/* The wheels shine when everything is at hand. When it is not, they are duller, and the game
 * says in words what is missing; the key still answers, as before. Without a schematic the
 * whole key is dark. */
static void draw_schematic_combine(const SchematicPlaces* p, const ModernSchematic* scheme)
{
    bool chosen = scheme->id >= 0, ready = chosen && !scheme->readiness;
    const char* reason = chosen && scheme->readiness > 0 && scheme->readiness < 3 ? game_text(modern_schematic_text(scheme->readiness - 1)) : "";
    Uint8 shade = ready ? 255 : chosen ? 148 : 80;
    work_plate(FITTING_KEY, p->combine, 922, false, chosen);
    work_piece_tinted(FITTING_GEARS, (SDL_FRect) { p->combine.x + 15.8f, p->combine.y + 10.8f, 53.3f, 43.3f }, (SDL_Color) { shade, shade, shade, 255 });
    /* What the game has just said does not hide what is missing. When it said what was
     * missing from this schematic or another one, only what is missing now counts. */
    const char* said = message_text;
    for (int i = 0; i < 2; i++) if (!strcmp(said, game_text(modern_schematic_text(i)))) said = "";
    char notice[2048];
    snprintf(notice, sizeof(notice), "%s%s%s", reason, *said && *reason ? "  ·  " : "", said);
    /* Whoever is about to combine looks at the drawing, the skills and the parts: the slip lies
     * over them, on the two kinds of schematics. Without a schematic the controller has no way
     * to the wheels: what the game said lies on the empty board then, under the two kinds. */
    SDL_FRect words = { p->notice.x, p->slate.y, p->notice.w, p->help.y + p->help.h - p->slate.y };
    if (!chosen) words = (SDL_FRect) { p->notice.x, p->view[0].y, p->notice.w, p->view[0].h };
    bool focus = work_hovered(p->combine, 922);
    work_paragraph(1, notice, p->notice, GAME_NAME, words, pad_focus_shown() ? focus || !chosen : inside(p->notice, mouse_x, mouse_y));
    work_paragraph(0, game_text(modern_schematic_text(3)), p->help, focus ? GAME_TEXT : GAME_QUIET, words, focus || (!pad_focus_shown() && inside(p->help, mouse_x, mouse_y)));
}

static void draw_schematic_window(const ModernSchematic* scheme)
{
    static int view, pressed = -1;
    SchematicPlaces p = schematic_places();
    if (view != scheme->view) view = pressed = scheme->view;
    work_backdrop();
    drawing_game_window = true;
    game_case(p.box);
    work_title((SDL_FRect) { p.box.x, p.box.y + (text_scale > 100 ? 0 : 1.7f), p.box.w, p.box.h }, character_text(133));
    draw_schematic_tabs(&p, scheme->tech);
    for (int i = 0; i < 2; i++) {
        SDL_FRect r = p.view[i];
        SDL_Color color = work_plate(FITTING_PLATE, r, 923 + i, scheme->view == i, true);
        bool hovered = work_hovered(r, 923 + i);
        if (pressed == i && !hovered) pressed = -1;
        work_paragraph(1, game_text(modern_schematic_text(4 + i)), work_inset(r, text_scale > 100 ? 15 : 20, 9), color, r, hovered && (pressed != i || scheme->id < 0));
    }
    draw_schematic_slate(p.slate, scheme);
    draw_schematic_paper(&p, scheme);
    draw_schematic_parts(&p, scheme);
    work_turn(p.previous, 920, false, scheme->page > 0);
    work_turn(p.next, 921, true, scheme->page + 1 < scheme->count);
    work_page(p.previous, p.next, scheme->count ? scheme->page + 1 : 0, scheme->count);
    draw_schematic_combine(&p, scheme);
    menu_button(p.close, 929, menu_text(260), true);
    work_tips_place((SDL_FRect) { p.box.x + p.box.w * .46f + 30, p.box.y + 22, p.box.w * .54f - 60, 40 }, false, p.box);
}
