/* The log book on the walnut case: the chapters on the left, an open book on the right and the
 * filters under it. Included by modern_panels.inc after modern_written_windows.inc, which has the
 * covers of the book. Only the look and the places are here: the entries, their pages and what a
 * control does are those of draw_journal(), which keeps its former look without the pictures.
 * tools/game-book makes the ribbon and the marks in ink. */
#include "modern_game_book.inc"

static SDL_Texture* game_book_sheet;
/* The leaf in the air, and the pages that were seen last. */
static Uint64 journal_leaf_from, journal_seen;
static int journal_leaf_way, journal_seen_chapter, journal_seen_spread, journal_seen_lines;
enum { JOURNAL_LEAF_TIME = 260 };

typedef struct JournalPlaces {
    SDL_FRect box, book;
    float left, column; /* the chapters */
    float line; /* the ornament under the name of a chapter */
    float marks; /* the star of an entry, from the left edge of its page's rows */
    SDL_FRect text[2]; /* the rows of each page */
} JournalPlaces;

static void journal_window_release(void)
{
    SDL_DestroyTexture(game_book_sheet);
    game_book_sheet = NULL;
}

static void journal_window_load(void)
{
    if (game_papers_sheet) game_book_sheet = game_sheet_load("modern-ui/game-book.png", GAME_BOOK_WIDTH, GAME_BOOK_HEIGHT);
}

static bool journal_painted(void)
{
    return game_book_sheet != NULL;
}

/* A lesson asks for the filters: the window gets lower and leaves its note the room under them. */
static JournalPlaces journal_places(void)
{
    JournalPlaces p;
    const float high = 802.1f;
    p.box = work_box(fminf(1266.7f, canvas_w - 20), tutorial_note_height > 0 ? fminf(high, canvas_h - 21 - tutorial_note_height) : high);
    p.left = p.box.x + 28.3f;
    p.column = 209.1f;
    p.book = (SDL_FRect) { p.box.x + 260.9f, p.box.y + 73.5f, p.box.w - 287.1f, p.box.h - 214.4f };
    /* Larger letters need a higher line for the name of the chapter and for the number. */
    p.line = p.book.y + 47.6f + fonts[2].size;
    const float top = p.line + 11, bottom = p.book.y + p.book.h - 38 - fonts[0].size, half = p.book.w / 2, outer = 52.7f, inner = 45.2f;
    p.text[0] = (SDL_FRect) { p.book.x + outer, top, half - outer - inner, bottom - top };
    p.text[1] = (SDL_FRect) { p.book.x + half + inner - 1.9f, top, half - outer - inner, bottom - top };
    /* The marks end with the rows. Where the first row of an entry is long for its page, they stand a little
     * in the margin, and it has as much room as in the former look. Only a quest has the pin beside the star. */
    p.marks = p.text[0].w - 50 + (text_scale > 100 || p.text[0].w < 360 || chapter != 1 ? 25.6f : 0) + (chapter == 1 ? 0 : 29);
    return p;
}

static void journal_geometry(void)
{
    static float width;
    static int rows;
    const JournalPlaces p = journal_places();
    text_width = p.text[0].w;
    lines_per_page = SDL_max(1, (int)(p.text[0].h / text_line_height()));
    /* The ink of a star begins a little inside its control. */
    journal_marks_room = chapter == 7 ? 0 : text_width - p.marks - 1;
    if (width != text_width || rows != lines_per_page) dirty = true;
    width = text_width;
    rows = lines_per_page;
}

static void journal_piece(int piece, SDL_FRect r, SDL_Color tint)
{
    game_sheet_piece(game_book_sheet, &game_book[piece], r, tint);
}

/* A star or a pin in the ink of the book, gold or red once it is set. */
static void journal_ink(SDL_FRect r, bool pin, bool active, bool available)
{
    const SDL_Color ink = { 74, 48, 24, 255 }, pale = { 74, 48, 24, 95 }, red = { 158, 28, 16, 255 }, gold = { 196, 134, 34, 255 };
    const bool hover = available && !pad_focus_shown() && inside(r, mouse_x, mouse_y);
    const float side = 22;
    r = (SDL_FRect) { r.x + (r.w - side) / 2, r.y + (r.h - side) / 2, side, side };
    if (active) journal_piece(pin ? BOOK_PIN_FULL : BOOK_STAR_FULL, r, pin ? red : gold);
    journal_piece(pin ? BOOK_PIN : BOOK_STAR, r, !available ? pale : hover ? red : ink);
}

static void draw_journal_keys(const JournalPlaces* p)
{
    const float high = 52.7f, y = p->box.y + p->box.h - 75.9f, half = 98, second = p->left + p->column - half;
    button_label(0, tr("Taille du texte", "Text size"), (SDL_FRect) { p->left, y - 38, p->column, 32 }, true, GAME_QUIET);
    button((SDL_FRect) { p->left, y, half, high }, 202, "A-", -1, false, text_scale > 75);
    button((SDL_FRect) { second, y, half, high }, 203, "A+", -1, false, text_scale < 150);
    const float first = p->book.x + 7.5f, last = p->book.x + p->book.w - 6.6f;
    const bool narrow = last - first < 900;
    const float turn = 180, closing = narrow ? 130 : 195, gap = narrow ? 8 : 16;
    SDL_FRect previous = { first, y, turn, high }, close = { last - closing, y, closing, high }, next = { close.x - gap - turn, y, turn, high };
    button(previous, 204, tr("< Précédent", "< Previous"), -1, false, spread > 0);
    button(next, 205, tr("Suivant >", "Next >"), -1, false, spread + 1 < spread_count);
    /* A number of its own: the controller's focus knows a control by it, and the cross has the other. */
    button(close, 206, tr("Fermer", "Close"), -1, false, true);
    char footer[100];
    snprintf(footer, sizeof(footer), "%d %s   ·   %d / %d", matched_count, matched_count == 1 ? tr("entrée", "entry") : tr("entrées", "entries"), spread + 1, spread_count);
    button_label(0, footer, (SDL_FRect) { previous.x + turn + 8, y, next.x - previous.x - turn - 16, high }, true, GAME_GOLD);
}

static void draw_journal_filters(const JournalPlaces* p)
{
    const float first = p->book.x + 7.5f, width = p->book.w - 18.5f, gap = width < 900 ? 6 : 9.1f, y = p->box.y + p->box.h - 130.5f, high = 40.5f;
    const float last = fmaxf(148, (width - 5 * gap) / 6), step = (width - last) / 5;
    if (chapter == 7) {
        button_label(0, tr("Derniers lieux connus. Certaines séparations anciennes restent inconnues.", "Last known locations. Some earlier separations cannot be recovered."),
            (SDL_FRect) { first, y, width, high }, true, GAME_QUIET);
        return;
    }
    if (chapter == 1) {
        const char* filters[] = { tr("Toutes", "All"), tr("En cours", "In progress"), game_text(modern_logbook_state_label(QUEST_STATE_COMPLETED)),
            game_text(modern_logbook_state_label(QUEST_STATE_BOTCHED)), game_text(modern_logbook_state_label(QUEST_STATE_MENTIONED)) };
        for (int i = 0; i < 5; i++) {
            const SDL_FRect key = { first + i * step, y, step - gap, high };
            button(key, 210 + i, "", -1, quest_filter == i, true);
            /* Two lines only where they stay clear of the brass. */
            button_label(BUTTON_FONT, filters[i], (SDL_FRect) { key.x + 8, y + 6, key.w - 16, high - 12 }, true, menu_control_color(key, quest_filter == i, true));
        }
    }
    SDL_FRect favorites = { first + width - last, y, last, high };
    button(favorites, 2300, "", -1, journal_favorites, true);
    SDL_Color color = menu_control_color(favorites, journal_favorites, true);
    SDL_FRect star = { favorites.x + (fonts[BUTTON_FONT].size > 20 ? 11 : 18), favorites.y + (high - 24) / 2, 24, 24 };
    if (journal_favorites) journal_piece(BOOK_STAR_FULL, star, GAME_GOLD);
    journal_piece(BOOK_STAR, star, color);
    button_label(BUTTON_FONT, tr("Favoris", "Favorites"), (SDL_FRect) { favorites.x + 40, favorites.y + 3, favorites.w - 50, high - 6 }, true, color);
}

/* One page with its title and its number, moved by so much. Without a hint it has no controls. */
static void journal_page(const JournalPlaces* p, int page, float right, float down, const char** hint, SDL_FRect* hovered)
{
    SDL_FRect text = p->text[page % 2];
    char number[32];
    text.x += right;
    text.y += down;
    button_label(2, journal_chapter_label(chapter), (SDL_FRect) { text.x, p->book.y + down + 30, text.w, fonts[2].size + 14 }, true, INK);
    written_ornament((SDL_FRect) { text.x - text.w * .095f, p->line + down - 9, text.w * 1.19f, 20 });
    journal_rows(page, text.x, text.y, text.x + p->marks, hint, hovered);
    snprintf(number, sizeof(number), "- %d -", page + 1);
    button_label(0, number, (SDL_FRect) { text.x, text.y + text.h + 2, text.w, fonts[0].size + 8 }, true, (SDL_Color) { 92, 70, 44, 255 });
}

/* A leaf turns where the pages were turned one by one. Pages that are leafed through
 * quickly stay without it. */
static bool journal_leaf_notice(bool other_entries)
{
    const Uint64 now = SDL_GetTicks();
    const int way = spread - journal_seen_spread;
    /* Stars and pins reuse their action numbers on every spread. */
    if ((way || other_entries || chapter != journal_seen_chapter) && pressed_action >= 2000 && pressed_action < 2128)
        pressed_action = -1;
    if (now > journal_seen + 200 || other_entries || chapter != journal_seen_chapter || (int)line_count != journal_seen_lines) journal_leaf_way = 0;
    else if (way) {
        /* A wheel may turn several pages between two pictures. */
        const bool alone = (way == 1 || way == -1) && now >= journal_leaf_from + 2 * JOURNAL_LEAF_TIME;
        journal_leaf_way = alone ? way : 0;
        journal_leaf_from = now;
    }
    journal_seen = now;
    journal_seen_chapter = chapter;
    journal_seen_spread = spread;
    journal_seen_lines = (int)line_count;
    return journal_leaf_way && now < journal_leaf_from + JOURNAL_LEAF_TIME;
}

/* The paper of a page with its words, moved by so much, over whatever lies there. It has no controls. */
static void journal_paper(const JournalPlaces* p, int page, float right, float down)
{
    const SDL_FRect r = { p->book.x + right, p->book.y + down, p->book.w, p->book.h };
    const float width = r.w / 2 - 21.7f, height = r.h - 35.8f, x = r.x + r.w / 2 - (page % 2 ? 0 : width), y = r.y + 17.9f, pointer = mouse_x;
    const SDL_Rect clip = { (int)ceilf(x), (int)ceilf(y), (int)floorf(x + width) - (int)ceilf(x), (int)floorf(y + height) - (int)ceilf(y) };
    SDL_SetRenderClipRect(renderer, &clip);
    mouse_x = -1000;
    written_cover(r, page % 2);
    journal_page(p, page, right, down, NULL, NULL);
    mouse_x = pointer;
    SDL_SetRenderClipRect(renderer, NULL);
}

/* The leaf has the former page in front and the new one on its back, and the page that it will cover
 * keeps its former words until then: the first moment looks like the former pages and the last like the
 * new ones. The marks under the leaf have no controls until the turn is over. */
static void journal_leaf(const JournalPlaces* p)
{
    const Uint64 now = journal_seen;
    journal_paper(p, (spread - journal_leaf_way) * 2 + (journal_leaf_way < 0), 0, 0);
    const float t = (now - journal_leaf_from) / (float)JOURNAL_LEAF_TIME, e = t * t * (3 - 2 * t);
    const float angle = SDL_PI_F * (journal_leaf_way > 0 ? e : 1 - e), across = cosf(angle), up = sinf(angle);
    const SDL_FRect r = p->book;
    const bool right = across > 0;
    const float back = r.x + r.w / 2, middle = r.y + r.h / 2, width = r.w / 2 - 21.7f, height = r.h - 35.8f;
    const float narrow = fabsf(across), high = 1 + 24 * up / height;
    const SDL_FRect leaf = { right ? back : back - width * narrow, middle - height * high / 2, width * narrow, height * high };
    const SDL_Color dark = { 20, 8, 0, (Uint8)(110 * up) }, none = { 20, 8, 0, 0 };
    const float shade = 14 + 34 * up;
    game_gradient((SDL_FRect) { right ? leaf.x + leaf.w : leaf.x - shade, leaf.y, shade, leaf.h }, right ? dark : none, right ? none : dark, true);
    if (leaf.w < 1) return;
    /* The back of the book stays where it is when everything gets narrower. */
    const float aside = back * (1 - narrow) / narrow, down = middle * (1 - high) / high;
    const int first = SDL_min(spread, spread - journal_leaf_way);
    float x, y;
    SDL_GetRenderScale(renderer, &x, &y);
    SDL_SetRenderScale(renderer, x * narrow, y * high);
    journal_paper(p, first * 2 + (right ? 1 : 2), aside, down);
    SDL_SetRenderScale(renderer, x, y);
    fill(leaf, (SDL_Color) { 24, 12, 2, (Uint8)(70 * up) });
}

static void draw_journal_window(void)
{
    const JournalPlaces p = journal_places();
    const char* hint = NULL;
    SDL_FRect hovered = { 0 };
    fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 117 });
    /* Controller focus belongs to the book, even where an inventory stack used to be. */
    inventory_hover = 0;
    inventory_hover_rect = (SDL_FRect) { 0 };
    drawing_game_window = true;
    game_case(p.box);
    const char* name = game_text(modern_intgame_text(1004));
    /* The plate is higher for large letters, as on the other windows, and what is under it moves down. */
    const SDL_FRect ink = button_text_bounds(3, name);
    const float scale = ink.w > 0 && ink.h > 0 ? fminf(1, fminf((p.column - 44) / ink.w, 36.8f / ink.h)) : 1;
    SDL_FRect plate = { p.left, p.box.y + 21.4f, p.column, SDL_clamp(ceilf(ink.h * scale) + 18, 42, 54.8f) };
    plate.y -= fminf(3.2f, (plate.h - 42) / 2);
    const float down = plate.y + plate.h - p.box.y - 63.4f;
    if (ink.w > 0 && ink.h > 0) work_plate_title(plate, name, scale);
    button_label(0, tr("CARNET DE VOYAGE", "TRAVEL JOURNAL"), (SDL_FRect) { p.left, p.box.y + down + 62.5f, p.column, 30 }, true, GAME_QUIET);
    /* High enough for two lines of the largest letters, clear of the brass. Where the controller's tips
     * need their wood over the note of a lesson, they are a little lower, but never lower than formerly. */
    const float tips = gamepad.active ? 2.3f * game_tips_height() + 13 : 0, step = SDL_clamp((p.box.h - 213 - down - tips) / 8, 49.5f, 57.5f), high = step - 5.5f, above = fminf(6, (high - 38) / 2);
    for (int i = 0; i < 8; i++) {
        const SDL_FRect key = { p.left, p.box.y + down + 96 + i * step, p.column, high };
        const float side = i < 7 ? high : 5;
        button(key, 100 + i, "", i < 7 ? chapter_art[i] : -1, chapter == i, true);
        button_label(BUTTON_FONT, journal_chapter_label(i), (SDL_FRect) { key.x + side + 3, key.y + above, key.w - side - 11, key.h - 2 * above }, i == 7, menu_control_color(key, chapter == i, true));
    }
    const float under = down + 93 + 8 * step;
    work_tips_place((SDL_FRect) { p.left, p.box.y + under, p.column, p.box.h - 120 - under }, true, p.box);

    SDL_FRect cross = { p.box.x + p.box.w - 64.9f, p.box.y + 23.5f, 37, 37 }, field = { p.book.x + 7.5f, p.box.y + 22.6f, cross.x - 10 - p.book.x - 7.5f, 38.6f };
    button(cross, 200, "X", -1, false, true);
    game_search(field, 201, *search ? search : tr("Rechercher dans cette rubrique...", "Search this section..."), !*search, searching);
    if (searching && SDL_GetTicks() / 450 % 2 == 0) {
        float caret = fminf(field.x + field.w - 9, field.x + 15 + text_measure(0, search));
        fill((SDL_FRect) { caret, field.y + 9, 1.5f, 20 }, GAME_GOLD);
    }

    written_covers(p.book);
    const bool other_entries = dirty; /* another filter, other letters */
    if (dirty) rebuild_book();
    const bool turning = journal_leaf_notice(other_entries);
    for (int side = 0; side < 2; side++) journal_page(&p, spread * 2 + side, 0, 0, turning ? NULL : &hint, &hovered);
    if (turning) journal_leaf(&p);
    /* The ribbon lies in the back of the book, between the two columns. */
    const GamePiece* ribbon = &game_book[BOOK_RIBBON];
    journal_piece(BOOK_RIBBON, (SDL_FRect) { p.book.x + p.book.w / 2 - 1, p.book.y + 9, ribbon->w / GAME_BOARD_SCALE, p.book.h - 6 }, (SDL_Color) { 255, 255, 255, 255 });
    draw_journal_filters(&p);
    draw_journal_keys(&p);
    if (hint) hud_control_hint(hint, hovered, hovered.x + hovered.w / 2, 450);
}
