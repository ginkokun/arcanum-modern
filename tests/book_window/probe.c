/* Draws the log book with the game's own code and writes down where everything goes, in the lines
 * of tests/work_windows, whose world is used here. Nothing else is open. check.py builds and reads it.
 */
#include <SDL3/SDL.h>
static void probe_leaf(SDL_FRect rect);
static void probe_hint(void);
static void probe_sheet(void);
static void probe_row(int line, float x, float y);
static void probe_book_tip(SDL_GamepadButton glyph);
#define PROBE_BOOK
#include "../work_windows/probe.c"

enum { RUMOURS, QUESTS, ILLS = 3, NOTHING = 6, COMPANIONS };
typedef enum { STARRED = 1 << 12, TYPING = 1 << 13, FOUND = 1 << 14, NONE = 1 << 15, LAST = 1 << 16, LONG = 1 << 17 } BookTraits;

/* count: the entries of the chapter. on: the control under the pointer or in the controller's focus. */
static const struct {
    const char* name;
    int chapter, count, traits, on;
} books[] = {
    { "log-rumours", RUMOURS, 14, 0, 205 },
    { "log-rumours-pad", RUMOURS, 40, PAD, 102 },
    { "log-quests", QUESTS, 24, 0, 211 },
    { "log-quests-pad", QUESTS, 24, PAD | LAST, 204 },
    { "log-quests-starred", QUESTS, 24, STARRED, 2300 },
    { "log-quests-typing", QUESTS, 24, TYPING, 201 },
    { "log-quests-found", QUESTS, 24, FOUND | TYPING | PAD, 201 },
    { "log-quests-none", QUESTS, 24, NONE | PAD, 200 },
    { "log-quests-long", QUESTS, 3, LONG, 203 },
    { "log-ills", ILLS, 9, 0, 103 },
    { "log-nothing", NOTHING, 0, PAD, 106 },
    { "log-companions", COMPANIONS, 7, 0, 107 },
    { "log-companions-pad", COMPANIONS, 2, PAD, 202 },
    { "log-quests-lesson", QUESTS, 24, LESSON, 101 },
    { "log-quests-lesson-pad", QUESTS, 24, LESSON | PAD, 213 },
    { "log-companions-lesson", COMPANIONS, 7, LESSON, 200 },
};

static int shown_book, chapter_asked, leaves, hints;

static bool book_has(int trait) { return books[shown_book].traits & trait; }
static void probe_leaf(SDL_FRect rect)
{
    const JournalPlaces p = journal_places();
    assert(rect.x >= p.book.x && rect.x + rect.w <= p.book.x + p.book.w);
    leaves++;
}

static void probe_hint(void) { hints++; }

/* Where the rows of the pages, of the leaf and of the page that it will cover were drawn last, on the screen. */
typedef struct Rows {
    int count, line[256];
    SDL_FPoint at[256];
} Rows;

static Rows pages_rows, leaf_rows, kept_rows;
static int papers, under; /* the sheets over the pages, and the fewest rows that lay there before one of them */

static void probe_sheet(void)
{
    under = papers++ ? SDL_min(under, pages_rows.count) : pages_rows.count;
}

static void probe_row(int line, float x, float y)
{
    Rows* rows = !papers ? &pages_rows : leaves ? &leaf_rows : &kept_rows;
    assert(rows->count < 256);
    rows->line[rows->count] = line;
    rows->at[rows->count++] = (SDL_FPoint) { x * zoom_x, y * zoom_y };
}

/* ---- What the log book asks the engine -------------------------------------- */

int modern_logbook_select(int tab)
{
    chapter_asked = tab;
    return tab == books[shown_book].chapter ? books[shown_book].count : 0;
}

int modern_logbook_id(int index) { return 300 + index; }
int quest_state_get(int64_t pc, int quest)
{
    static const int states[] = { QUEST_STATE_ACCEPTED, QUEST_STATE_MENTIONED, QUEST_STATE_COMPLETED, QUEST_STATE_ACCEPTED, QUEST_STATE_BOTCHED, QUEST_STATE_ACHIEVED };
    (void)pc;
    return states[(quest - 300) % SDL_arraysize(states)];
}

/* A day, a time and a state with the gaps of the game, about as long as in the published languages, and
 * what happened then, in one to several lines. */
int modern_logbook_entry(int index, char* text, size_t size)
{
    static const int styles[] = { 1, 0, 2, 1, 3, 4 };
    snprintf(text, size, "%s  10:45pm    %s", words(1000 + index, 11 + index % 5), chapter_asked == QUESTS ? words(1020 + index, 8 + index % 4) : "");
    SDL_strlcat(text, "\n", size);
    for (int i = 0; i < (book_has(LONG) ? 40 : 1); i++) {
        if (i) SDL_strlcat(text, " ", size);
        SDL_strlcat(text, sentence(1100 + 7 * index + i, 30 + index * 53 % 160), size);
    }
    SDL_strlcat(text, "\n\n", size);
    return chapter_asked == QUESTS ? styles[index % SDL_arraysize(styles)] : chapter_asked == ILLS ? 3 : 0;
}

/* The longest names of the published languages. */
const char* modern_logbook_tab_label(int tab) { return words(1300 + tab, tab % 2 ? 21 : 14); }
const char* modern_logbook_state_label(int state) { return words(1320 + state, 11); }

void modern_companions_refresh(void) { }
int modern_companions_count(void) { return books[shown_book].chapter == COMPANIONS ? books[shown_book].count : 0; }
const CompanionEntry* modern_companions_get(int index)
{
    static CompanionEntry entry;
    entry = (CompanionEntry) { .description = index, .map = index + 1, .state = COMPANION_PRESENT + index % 6, .recovered = index % 2, .location = 7 };
    return &entry;
}

bool modern_companions_coordinates(int map, int64_t location, int* west, int* south)
{
    (void)location;
    *west = 1200 + map;
    *south = 900 + map;
    return map % 3 != 0;
}

bool map_get_area(int map, int* area)
{
    *area = map;
    return true;
}

char* area_get_name(int area) { return words(1360 + area, 10 + area * 3 % 9); }

/* ---- The log book ----------------------------------------------------------- */

static bool confirm_tip, back_tip;
static void probe_book_tip(SDL_GamepadButton glyph)
{
    if (glyph == modern_pad_confirm(&gamepad)) confirm_tip = true;
    if (glyph == modern_pad_back(&gamepad)) back_tip = true;
}

static void book_draw(void)
{
    printf("R\n");
    pages_rows.count = leaf_rows.count = kept_rows.count = 0;
    leaves = hints = papers = 0;
    button_count = 0;
    button_overflow_hint[0] = '\0';
    update_geometry();
    drawing_game_window = false;
    drawing_play_panel = true;
    draw_journal();
    item_menu_hold_pointer();
    draw_play_panels();
    draw_binding_bar();
    drawing_play_panel = false;
    confirm_tip = back_tip = false;
    pad_draw();
}

/* Every entry that begins on these pages has its marks, beside the first line, which ends before them. */
static void marks_check(void)
{
    const int first = spread * 2 * lines_per_page;
    int entries = 0;
    for (int i = first; i < first + 2 * lines_per_page && i < (int)line_count; i++) entries += lines[i].entry_start && lines[i].entry >= 0;
    assert(journal_target_count == entries);
    if (!journal_painted()) return;
    const JournalPlaces p = journal_places();
    assert(lines_per_page * text_line_height() <= p.text[0].h + .01f);
    for (int i = 0; i < (int)line_count; i++) {
        const float wide = text_measure(lines[i].heading ? 0 : 1, lines[i].text);
        assert(wide <= p.text[0].w - (lines[i].entry_start ? journal_marks_room : 0) + .01f);
    }
    /* No heading takes more rows than it did, and the marks stay on their page. */
    const float former = (fminf(1270, canvas_w - 56) - 355) / 2 - 70;
    for (int i = 0; chapter < 4 && i < (int)line_count; i++) {
        if (!lines[i].entry_start || lines[i].entry < 0) continue;
        for (int k = 0; k < books[shown_book].count; k++) {
            char text[8192];
            if (modern_logbook_id(k) != lines[i].entry) continue;
            modern_logbook_entry(k, text, sizeof(text));
            *strchr(text, '\n') = '\0';
            if (text_measure(0, text) <= former) assert(i + 1 >= (int)line_count || !lines[i + 1].heading);
        }
    }
    assert(p.text[0].x + p.marks + (chapter == 1 ? 56 : 27) < p.book.x + p.book.w / 2 - 1);
    assert(p.text[1].x + p.marks + (chapter == 1 ? 56 : 27) < p.book.x + p.book.w - 20);
    assert(chapter < 4 || p.marks >= former);
    for (int side = 0; side < 2; side++) assert(p.text[side].x > p.book.x + 21 && p.text[side].x + p.text[side].w < p.book.x + p.book.w - 21);
    /* The ribbon lies between the two columns. */
    assert(p.text[0].x + p.text[0].w < p.book.x + p.book.w / 2 - 1 && p.text[1].x > p.book.x + p.book.w / 2 + 27);
}

/* All that the chapter says, as rebuild_book() gets it. */
static const char* all_entries(void)
{
    static char all[65536];
    char text[32768], needle[256], folded[65536];
    all[0] = '\0';
    fold_search(search, needle, sizeof(needle));
    for (int i = 0; i < books[shown_book].count; i++) {
        if (books[shown_book].chapter == COMPANIONS) companion_journal_entry(i, text, sizeof(text));
        else modern_logbook_entry(i, text, sizeof(text));
        fold_search(text, folded, sizeof(folded));
        if (journal_favorites && journal_mark_index(chapter, modern_logbook_id(i)) < 0) continue;
        if (*needle && !strstr(folded, needle)) continue;
        assert(SDL_strlcat(all, text, sizeof(all)) < sizeof(all));
    }
    return all;
}

static void book_read(void)
{
    int turns = 0;
    printf("Y\n");
    for (spread = 0;; turns++) {
        journal_leaf_from = SDL_GetTicks(); /* read settled pages */
        book_draw();
        marks_check();
        if (spread + 1 >= spread_count) break;
        spread++;
        assert(turns < 200);
    }
    printf("Q\t%d\t", turns);
    probe_words(all_entries());
    if (!book_has(LAST)) spread = 0;
}

static void book_show(void)
{
    static int controller;
    SDL_FRect place = { 0 };
    reset();
    memset(&gamepad, 0, sizeof(gamepad));
    scene = selector = 0;
    pad_cursor_mode = false;
    pad_focus_count = 0;
    pad_focus_index = -1;
    pad_draw_context = 0;
    message_text[0] = search[0] = '\0';
    objid_id_to_str(notebook_identity, obj_get_id(HERO)); /* no file of notes is read */
    journal = dirty = true;
    chapter = books[shown_book].chapter;
    spread = quest_filter = 0;
    searching = book_has(TYPING);
    if (book_has(FOUND)) strcpy(search, "dolor");
    if (book_has(NONE)) strcpy(search, "zzz");
    tracked_quest = 303;
    for (journal_mark_count = 0; journal_mark_count < 9; journal_mark_count++) journal_marks[journal_mark_count] = (JournalMark) { chapter, 300 + 2 * journal_mark_count };
    journal_favorites = book_has(STARRED);
    if (book_has(PAD)) {
        gamepad.active = gamepad.enabled = true;
        gamepad.device = (SDL_Gamepad*)&controller;
    }
    tutorial_note_height = book_has(LESSON) ? 3 * text_line_height() + 16 : 0;
    book_read();
    book_draw();
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == books[shown_book].on) place = buttons[i].rect;
    assert(place.w > 0);
    mouse_x = place.x + place.w / 2;
    mouse_y = place.y + place.h / 2;
    for (int i = 0; i < pad_focus_count; i++)
        if (pad_focus_nodes[i].action == books[shown_book].on) pad_focus_index = i;
    book_draw();
    for (int i = 0; i < button_count; i++) probe_control(buttons[i].rect, buttons[i].enabled, "", buttons[i].action);
    /* The controller's tips have the free wood, at any size of the letters and over a lesson too. */
    if (journal_painted() && book_has(PAD)) assert(!work_tips_above && work_tips.w > 0 && confirm_tip && back_tip);
    steps_write();
    tutorial_note_height = 0;
}

static bool leaf_after(int ticks)
{
    journal_leaf_from = SDL_GetTicks() - ticks;
    book_draw();
    assert(leaves || !kept_rows.count);
    /* Both lie on paper of their own, over the rows of the new pages. */
    assert(papers == 2 * leaves && (!leaves || under == pages_rows.count));
    return leaves > 0;
}

/* These are the rows of this page, every one of them and nothing else, on its side of the book.
 * still: the pages as they lie; then they have to lie there as well. */
static bool rows_are(const Rows* rows, int page, const Rows* still)
{
    const JournalPlaces p = journal_places();
    const float back = p.book.x + p.book.w / 2;
    if (rows->count != SDL_clamp((int)line_count - page * lines_per_page, 0, lines_per_page)) return false;
    for (int i = 0; i < rows->count; i++) {
        const float x = rows->at[i].x;
        bool found = !still;
        if (rows->line[i] != page * lines_per_page + i || (page % 2 ? x < back : x > back)) return false;
        for (int j = 0; still && j < still->count; j++)
            if (still->line[j] == rows->line[i]) found = fabsf(still->at[j].x - x) <= .1f && fabsf(still->at[j].y - rows->at[i].y) <= .1f;
        if (!found) return false;
    }
    return true;
}

/* The leaf in the air shows this page, over one that keeps the words it had. Neither adds anything that
 * can be pressed until the turn ends. */
static bool leaf_shows(int ticks, int page, const Rows* still, int kept, const Rows* former)
{
    if (!leaf_after(ticks) || !rows_are(&leaf_rows, page, still) || !rows_are(&kept_rows, kept, former)) return false;
    assert(!journal_target_count);
    for (int i = 0; i < button_count; i++) assert(buttons[i].action < 2000 || buttons[i].action >= 2128);
    if (leaf_after(JOURNAL_LEAF_TIME)) return false;
    marks_check();
    return true;
}

/* A leaf turns only after one press, for a quarter of a second, and never holds up the pages. */
static void leaf_check(void)
{
    shown_book = 1;
    spread = 0;
    dirty = true;
    chapter = books[shown_book].chapter;
    search[0] = '\0';
    journal_favorites = false;
    journal_leaf_way = 0;
    book_draw();
    assert(spread_count > 2 && !leaf_after(100));
    /* Different entries at exactly the same star position on successive spreads. */
    lines[0].entry_start = lines[2 * lines_per_page].entry_start = true;
    lines[0].entry = 300;
    lines[2 * lines_per_page].entry = 301;
    book_draw();
    int first = 0;
    while (first < button_count && buttons[first].action != 2000) first++;
    assert(first < button_count && journal_targets[0].id == 300);
    const SDL_FRect at = buttons[first].rect;
    mouse_x = at.x + at.w / 2;
    mouse_y = at.y + at.h / 2;
    SDL_Event click = { .type = SDL_EVENT_MOUSE_BUTTON_DOWN };
    click.button.button = SDL_BUTTON_LEFT;
    click.button.down = true;
    click.button.x = mouse_x * screen_w / canvas_w;
    click.button.y = mouse_y * screen_h / canvas_h;
    pending_action = -1;
    /* Holding the star while scrolling must not mark the next entry, even on a rapid return. */
    SDL_Event wheel = { .type = SDL_EVENT_MOUSE_WHEEL };
    SDL_Event release = click;
    release.type = SDL_EVENT_MOUSE_BUTTON_UP;
    release.button.down = false;
    journal_leaf_from = 0;
    for (int turn = 0; turn < 2; turn++) {
        assert(handle_ui_event(&click) && click_captured && pressed_action == 2000);
        wheel.wheel.y = turn ? 1 : -1;
        assert(handle_ui_event(&wheel) && spread == 1 - turn);
        book_draw();
        assert(leaves == !turn);
        assert(!leaf_after(JOURNAL_LEAF_TIME) && hit(mouse_x, mouse_y) == 2000);
        assert(journal_targets[0].id == 301 - turn);
        assert(handle_ui_event(&release) && !click_captured && pending_action == -1);
    }
    /* A stack previously under the pointer overlaps the first star. */
    static int controller;
    gamepad.active = gamepad.enabled = true;
    gamepad.device = (SDL_Gamepad*)&controller;
    for (int i = 0; i < pad_focus_count; i++)
        if (pad_focus_nodes[i].action == 2000) pad_focus_index = i;
    inventory_hover = 42;
    inventory_hover_rect = (SDL_FRect) { at.x - 10, at.y - 10, 64, 64 };
    book_draw();
    assert(pad_focus_index >= 0 && pad_focus_nodes[pad_focus_index].action == 2000);
    assert(!inventory_hover && !inventory_hover_rect.w && !inventory_hover_rect.h);
    memset(&gamepad, 0, sizeof(gamepad));
    journal_leaf_from = 0;
    spread++;
    book_draw();
    assert(leaf_after(50));
    assert(handle_ui_event(&click) && click_captured && pressed_action == -1);
    assert(handle_ui_event(&release) && !click_captured && pending_action == -1);
    pad_cursor_mode = true;
    pad_draw_context = pad_screen();
    pad_collect_focus();
    pad_activate_focus(false);
    assert(pending_action == -1);
    assert(!leaf_after(JOURNAL_LEAF_TIME) && journal_targets[0].id == 301);
    pad_activate_focus(false);
    assert(pending_action == 2000);
    pending_action = -1;
    pad_cursor_mode = false;
    spread = 0;
    dirty = true;
    book_draw();
    for (int way = 1; way >= -1; way -= 2) {
        journal_leaf_from = 0;
        const Rows former = pages_rows;
        /* In front of the leaf is the right page of the earlier spread, on its back the left one of the next. */
        const int front = 2 * SDL_min(spread, spread + way) + 1, kept = way > 0 ? front - 1 : front + 2;
        spread += way;
        book_draw();
        assert(journal_leaf_way == way);
        assert(leaf_after(0) && leaf_after(JOURNAL_LEAF_TIME / 2 + 9) && !leaf_after(JOURNAL_LEAF_TIME));
        const Rows now = pages_rows;
        assert(former.count && now.count);
        assert(leaf_shows(0, way > 0 ? front : front + 1, &former, kept, &former));
        assert(leaf_shows(JOURNAL_LEAF_TIME / 4, way > 0 ? front : front + 1, NULL, kept, &former));
        assert(leaf_shows(JOURNAL_LEAF_TIME * 3 / 4, way > 0 ? front + 1 : front, NULL, kept, &former));
        assert(leaf_shows(JOURNAL_LEAF_TIME - 1, way > 0 ? front + 1 : front, &now, kept, &former));
        /* A star that is not seen yet says nothing under the pointer. */
        const float back = journal_places().book.x + journal_places().book.w / 2, pointer_x = mouse_x, pointer_y = mouse_y;
        int star = 0;
        while (star < button_count && (buttons[star].action < 2000 || buttons[star].action >= 2128 || (buttons[star].rect.x < back) != (way > 0))) star++;
        assert(star < button_count);
        mouse_x = buttons[star].rect.x + buttons[star].rect.w / 2;
        mouse_y = buttons[star].rect.y + buttons[star].rect.h / 2;
        const int action = buttons[star].action;
        assert(hit(mouse_x, mouse_y) == action);
        assert(leaf_after(50) && !hints);
        assert(hit(mouse_x, mouse_y) == -1 && !journal_target_count);
        pad_collect_focus();
        for (int i = 0; i < pad_focus_count; i++) assert(pad_focus_nodes[i].action != action);
        assert(!leaf_after(JOURNAL_LEAF_TIME) && hints == 1);
        assert(hit(mouse_x, mouse_y) == action);
        mouse_x = pointer_x;
        mouse_y = pointer_y;
        /* The next press comes soon after: the pages change, without a leaf. */
        journal_leaf_from = SDL_GetTicks() - JOURNAL_LEAF_TIME;
        spread += way;
        book_draw();
        assert(!leaf_after(50));
        spread = 2;
        book_draw();
    }
    /* The last pages may be short. */
    spread = spread_count - 2;
    book_draw();
    journal_leaf_from = 0;
    book_draw();
    const Rows former = pages_rows;
    spread++;
    book_draw();
    assert(journal_leaf_way == 1);
    assert(leaf_shows(0, 2 * spread - 1, &former, 2 * spread - 2, &former));
    assert(leaf_shows(JOURNAL_LEAF_TIME * 3 / 4, 2 * spread, NULL, 2 * spread - 2, &former));
    /* Several steps of the wheel at once take the leaf out of the air, in either direction. */
    for (int way = 1; way >= -1; way -= 2) {
        spread = way > 0 ? 0 : 1;
        book_draw();
        journal_leaf_from = 0;
        spread++;
        book_draw();
        assert(leaf_after(50));
        spread += 2 * way;
        book_draw();
        assert(!leaves && !kept_rows.count && !leaf_after(50));
    }
    /* Nor has a jump, another chapter, or a window that was closed in the meantime one. */
    spread = 2;
    book_draw();
    journal_leaf_from = 0;
    spread = 0;
    book_draw();
    assert(!leaf_after(50));
    journal_leaf_from = 0;
    spread = 1;
    dirty = true; /* other entries, as many lines */
    book_draw();
    assert(!leaf_after(50));
    spread = 0;
    book_draw();
    journal_leaf_from = 0;
    spread = 1;
    journal_seen = SDL_GetTicks() - 300;
    book_draw();
    assert(!leaf_after(50));
}

/* Larger letters, a smaller screen and a lesson never leave the chapter without room for its rows. */
static void rows_check(void)
{
    journal = true;
    for (int lesson = 0; lesson <= 3; lesson++) {
        tutorial_note_height = lesson ? fmaxf(60, lesson * text_line_height() + 16) : 0;
        update_geometry();
        const JournalPlaces p = journal_places();
        assert(p.box.y >= 6 && p.box.x >= 8 && p.box.y + p.box.h <= canvas_h - 6);
        if (lesson) assert(p.box.y + p.box.h < canvas_h - 5 - tutorial_note_height);
        assert(lines_per_page >= 5);
    }
    tutorial_note_height = 0;
    journal = false;
    update_geometry();
    assert(journal_marks_room == 0);
}

int main(int argc, char** argv)
{
    probe_start();
    journal_window_load();
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        journal = false;
        update_geometry();
        for (shown_book = 0; shown_book < (int)SDL_arraysize(books); shown_book++) {
            printf("W\t%s\t%s\t%.2f\t%.2f\n", books[shown_book].name, argv[i], canvas_w, canvas_h);
            book_show();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
        printf("W\tlog-check\t%s\t%.2f\t%.2f\n", argv[i], canvas_w, canvas_h);
        if (journal_painted()) {
            leaf_check();
            rows_check();
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
        printf("R\n");
    }
    journal_window_release();
    work_windows_release();
    game_windows_release();
    assert(!game_book_sheet && !journal_painted());
    return 0;
}
