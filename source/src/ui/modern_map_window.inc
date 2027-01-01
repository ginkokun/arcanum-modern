/* The map of a town, of the world and of the continent on the walnut case, and the note one
 * writes on it. Only the look and the places are here: draw_map() draws the map itself, and
 * modern_map_memo_coordinates.inc has what a note does. Included by modern_panels.inc.
 * All three have the same frame. Only the way out of a town takes a little of the upper row. */

typedef struct MapPlaces {
    SDL_FRect box, view[2], note, show, compass, less, more, field;
    SDL_FRect position, exit, cursor, tips, message, close, hd, clear, follow;
} MapPlaces;

static MapPlaces map_places(bool exits, bool local)
{
    MapPlaces p;
    p.box = work_map_box();
    /* Large letters may need two rows on a button: these take a little of the map. */
    const float more = button_scale > 125 ? 9 : 0, high = 48 + more;
    const float l = p.box.x + 30, inner = p.box.w - 60, r = l + inner, top = p.box.y + 21.3f, bottom = p.box.y + p.box.h - 85 - more;
    /* Two rows under the frame of the map, which is 4 units wide: the signs of the controller
     * stand in the upper one. */
    const float under = fmaxf(66, 47 + .19f * text_scale), line = bottom - under + 8, head = p.box.y + 88.6f + more;
    const float wide = (inner - 146 - (exits ? 58 : 0)) / 4, narrow = local ? fminf(1, (inner - 45) / 1050) : 1;
    float words = 0; /* the widest place, so that nothing moves with the pointer */
    for (int i = 0; i < 2; i++) {
        char sample[128];
        snprintf(sample, sizeof(sample), i ? tr("Survol : %d O, %d S", "Cursor: %d W, %d S") : tr("Position : %d O, %d S", "Position: %d W, %d S"), 8888, 8888);
        words = fmaxf(words, ceilf(button_text_bounds(0, sample).w) + 4);
    }
    words = fminf(words, inner / 2 - 40);
    /* On a narrow screen the last of the large buttons needs a little more for its words. */
    const float half = wide + (exits && inner < 1300 ? 3 : 5);
    p.view[0] = (SDL_FRect) { l, top, half, high };
    p.view[1] = (SDL_FRect) { l + half, top, half, high };
    p.note = (SDL_FRect) { l + 2 * half + 10, top, wide, high };
    p.show = (SDL_FRect) { l + 2 * half + 20 + wide, top, 2 * (wide - half) + wide + 10, high };
    p.compass = (SDL_FRect) { r - 164, top + more / 2, 48, 48 };
    p.less = (SDL_FRect) { r - 106, top + more / 2, 48, 48 };
    p.more = (SDL_FRect) { r - 48, top + more / 2, 48, 48 };
    /* Whole units, which is all that a clip knows: the map ends where its frame begins. */
    p.field = (SDL_FRect) { ceilf(l + 4), ceilf(head), 0, 0 };
    p.field.w = floorf(l + inner - 4) - p.field.x;
    p.field.h = floorf(bottom - under) - p.field.y;
    p.position = (SDL_FRect) { l + 5, line, words, 30 };
    p.exit = (SDL_FRect) { l + words + 13, line + 5, 20, 20 };
    p.cursor = (SDL_FRect) { l + fmaxf(words + 41, inner * .234f), line, words, 30 };
    p.tips = (SDL_FRect) { p.cursor.x + words + 24, line - 2, r - 5 - p.cursor.x - words - 24, 34 };
    p.message = (SDL_FRect) { l + 5, bottom - 20 - .095f * text_scale, inner - 10, 30 };
    p.close = (SDL_FRect) { l, bottom, 230 * narrow, 50 + more };
    p.hd = (SDL_FRect) { l + 230 * narrow + 15, bottom, 280 * narrow, 50 + more };
    p.follow = (SDL_FRect) { r - 320 * narrow, bottom, 320 * narrow, 50 + more };
    p.clear = (SDL_FRect) { p.follow.x - 12.5f - 220 * narrow, bottom, 220 * narrow, 50 + more };
    return p;
}

/* Its place for the words: two rows of large ones stay clear of the brass. */
static SDL_FRect map_label(SDL_FRect r, float side)
{
    return work_inset(r, side, r.h > 50 ? 9 : 3);
}

static void map_text_button(SDL_FRect r, int action, const char* label, bool available)
{
    button(r, action, "", -1, false, available);
    button_label(MENU_BUTTON_FONT, label, map_label(r, 10), true, menu_control_color(r, false, available));
}

/* Two halves of one strip: the map that is open is lit. */
static void draw_map_views(const MapPlaces* p, bool continent)
{
    work_piece(FITTING_TABS, (SDL_FRect) { p->view[0].x, p->view[0].y, 2 * p->view[0].w, p->view[0].h });
    for (int i = 0; i < 2; i++) {
        const SDL_FRect r = p->view[i];
        const SDL_FRect lit = { r.x + (i ? 1 : 3.4f), r.y + 3.4f, r.w - 4.4f, r.h - 6.8f };
        const bool open = continent == (i == 1), hover = inside(r, mouse_x, mouse_y) && !pad_focus_shown();
        if (open || hover) game_row_light(lit);
        if (hover && !open) fill(lit, (SDL_Color) { 0, 0, 0, 90 }); /* the open one stays the brighter */
        if (i) game_piece(PIECE_STRIP_CUT, (SDL_FRect) { r.x - 1, r.y + r.h / 2 - 19, 2, 38 });
        button_label(MENU_BUTTON_FONT, game_text(modern_map_text(501 + i)), map_label(r, 10), true, game_control_color(false, open || hover, true));
        game_control(r, 741 + i, true);
    }
}

static void draw_map_header(const MapPlaces* p, const ModernMap* map, bool exits)
{
    const bool available = map_memo_count < 64 && !map->moving, open = memo_menu_open || memo_placing;
    work_backdrop();
    drawing_game_window = true;
    game_case(p->box);
    draw_map_views(p, map->mode == 1);
    button(p->note, 2199, "", -1, open, available);
    const SDL_Color color = menu_control_color(p->note, open, available);
    button_label(BUTTON_FONT, tr("Note", "Note"), map_label(p->note, 30), true, color);
    const float x = p->note.x + p->note.w - 21, y = p->note.y + p->note.h / 2 - 3;
    const SDL_FColor gold = available ? (SDL_FColor) { .79f, .60f, .29f, 1 } : (SDL_FColor) { .38f, .30f, .18f, 1 };
    const SDL_Vertex arrow[] = { { { x - 6, y }, gold, { 0, 0 } }, { { x + 6, y }, gold, { 0, 0 } }, { { x, y + 7 }, gold, { 0, 0 } } };
    SDL_RenderGeometry(renderer, NULL, arrow, 3, NULL, 0);
    button(p->show, 2191, "", -1, memos_visible, true);
    button_label(BUTTON_FONT, tr("Notes visibles", "Show notes"), map_label(p->show, 9), true, menu_control_color(p->show, memos_visible, true));
    if (exits) {
        button(p->compass, 752, "", -1, map_exits_visible, true);
        work_piece(map_exits_visible ? FITTING_COMPASS_ON : FITTING_COMPASS, work_inset(p->compass, 9, 9));
    }
    game_tray(p->field);
}

static void draw_map_footer(const MapPlaces* p, const ModernMap* map, bool local, bool hd, const char* position, const char* cursor, bool over_exit)
{
    if (map_camera_active) {
        work_sign_button(p->less, 749, FITTING_LESS, map_camera.scale > map_camera.min_scale + 0.001f);
        work_sign_button(p->more, 750, FITTING_MORE, map_camera.scale < map_camera.max_scale - 0.001f);
    }
    map_text_button(p->close, 740, menu_text(4003), true);
    if (local) {
        /* Nothing is left to do with a map that is ready: it only says so. */
        if (map->townmap > 0 && hd) {
            button_label(BUTTON_FONT, tr("Carte HD prête", "HD map ready"), map_label(p->hd, 12), false, GAME_QUIET);
            game_control(p->hd, 751, false);
        } else if (map->townmap > 0) map_text_button(p->hd, 751, tr("Convertir en HD", "Convert to HD"), !map->moving);
        map_text_button(p->clear, 748, menu_text(54), map_local.count > 0);
    }
    map_text_button(p->follow, 743, tr(game_text(modern_map_text(512)), "Follow the plotted route"), map->mode != 1);
    button_label(0, position, p->position, false, GAME_GOLD);
    button_label(0, cursor, p->cursor, false, GAME_GOLD);
    if (over_exit) work_piece(FITTING_COMPASS_ON, p->exit);
    game_seam((SDL_FRect) { p->close.x, p->position.y + 31, p->field.w + 8, 2 });
    if (memo_placing) button_label(0, tr("Cliquez sur la carte pour placer la note.", "Click the map to place your note."), p->message, false, GAME_CHOSEN);
    else if (*message_text && SDL_GetTicks() - message_time < 12000) button_label(0, message_text, p->message, false, GAME_CHOSEN);
}

/* The text of a note on a slip of paper that points to its mark. */
static void draw_map_slip(const char* label, SDL_FRect anchor)
{
    const float side = 14, w = game_papers[PAPER_POINT].w / GAME_BOARD_SCALE, h = game_papers[PAPER_POINT].h / GAME_BOARD_SCALE;
    const float width = fminf(524, ceilf(button_text_bounds(0, label).w) + 2 * side), middle = anchor.x + anchor.w / 2;
    const int rows = menu_paragraph(label, (SDL_FRect) { 0, 0, width - 2 * side, 0 }, 0, INK);
    const SDL_FRect ink = button_text_bounds(0, "AgÉjy");
    const float height = fmaxf(36, (rows - 1) * text_line_height() + ink.h + 20);
    const bool above = anchor.y > canvas_h / 2;
    SDL_FRect tip = { SDL_clamp(middle - 26, map_viewport.x + 6, map_viewport.x + map_viewport.w - width - 6), above ? anchor.y - height - h - 1 : anchor.y + anchor.h + h + 1, width, height };
    tip.y = SDL_clamp(tip.y, 8, canvas_h - height - 8);
    const SDL_FRect point = { SDL_clamp(middle - w / 2, tip.x + 8, tip.x + width - w - 8), above ? tip.y + height - 1.5f : tip.y - h + 1.5f, w, h };
    written_piece(PAPER_SLIP, tip);
    written_piece(above ? PAPER_POINT : PAPER_POINT_UP, point);
    menu_paragraph(label, (SDL_FRect) { tip.x + side, tip.y + (height - (rows - 1) * text_line_height() - ink.h) / 2 - ink.y, width - 2 * side, rows * text_line_height() }, 0, INK);
}

/* The two ways to place a note, under their button: a slip, as the menu of an item. It is wider
 * than the former list by what its button is, so that the next button still has it below. Without
 * the picture of the slip it is a box, whose rail and corners are broader. */
static void draw_memo_choices(SDL_FRect anchor, const char* click, const char* coordinates)
{
    const float width = fmaxf(anchor.w, ceilf(button_text_bounds(BUTTON_FONT, coordinates).w) + 51) - 16, side = slip_sheet ? 8 : 24, top = slip_sheet ? 8 : 18;
    const SDL_FRect slip = { fminf(anchor.x + 8, map_viewport.x + map_viewport.w - width - side) - side, anchor.y + anchor.h + 4, width + 2 * side, 100 + 2 * top };
    hud_slip(slip);
    for (int i = 0; i < 2; i++) {
        const int action = i ? 2195 : 2190;
        const SDL_FRect r = { slip.x + side, slip.y + top + i * 50, width, 50 }, light = work_inset(r, slip_sheet ? -4 : 0, 0); /* from thread to thread */
        const bool chosen = work_hovered(r, action);
        if (chosen) game_row_light(light);
        if (chosen && pressed_action == action) fill(light, (SDL_Color) { 0, 0, 0, 90 });
        button_label(BUTTON_FONT, i ? coordinates : click, work_inset(r, 8, 3), true, chosen ? GAME_CHOSEN : MENU_IVORY);
        game_control(r, action, true);
    }
}

/* The last row of the note, and how far it reaches. It begins at the first place, from the
 * end, before which there is one row less: after a space, or before a Japanese letter. A word
 * longer than a row goes on wherever that is full. */
static SDL_FPoint memo_text_end(const char* text, float width)
{
    const SDL_FRect field = { 0, 0, width, 0 };
    const int rows = menu_paragraph(text, field, 0, INK);
    char before[sizeof(memo_draft.text)];
    int start = (int)strlen(text);
    while (start > 0) {
        do start--;
        while (start > 0 && text[start - 1] != ' ' && text[start - 1] != '\n' && ((unsigned char)text[start] < 0xe3 || (unsigned char)text[start] > 0xef));
        snprintf(before, sizeof(before), "%.*s", start, text);
        if (menu_paragraph(before, field, 0, INK) < rows) break;
    }
    const char* last = text + start;
    const int broken = menu_paragraph(last, field, 0, INK);
    int end = (int)strlen(last);
    while (broken > 1 && end > 0) {
        do end--;
        while (end > 0 && ((unsigned char)last[end] & 0xc0) == 0x80);
        snprintf(before, sizeof(before), "%.*s", end, last);
        if (menu_paragraph(before, field, 0, INK) < broken) break;
    }
    if (broken > 1) last += end;
    return (SDL_FPoint) { fminf(width, text_measure(0, last)), (float)SDL_max(0, rows - 1) };
}

/* The note stands on paper, a coordinate in a dark window. The one being written to is lighter
 * than the others and has the cursor. */
static void draw_memo_entry(SDL_FRect r, int field, const char* value, const char* placeholder)
{
    const bool active = memo_field == field, chosen = active && memo_select_all && *value;
    const float line = text_line_height();
    SDL_FRect content = field ? (SDL_FRect) { r.x + 13, r.y + 4, r.w - 26, r.h - 8 } : (SDL_FRect) { r.x + 19, r.y + 9, r.w - 38, 4.1f * line };
    if (field) {
        game_piece(PIECE_STRIP, r);
        if (active || (inside(r, mouse_x, mouse_y) && !pad_focus_shown())) game_piece_light(PIECE_STRIP, r, active ? 200 : 90);
        if (chosen) fill(work_inset(r, 7, 7), (SDL_Color) { 150, 98, 40, 110 });
        button_label(0, *value ? value : placeholder, content, false, *value ? GAME_TEXT : GAME_QUIET);
    } else {
        const Uint8 shade = active ? 255 : 226;
        fill(work_inset(r, -3.3f, -3.3f), (SDL_Color) { 16, 10, 6, 215 }); /* it lies in a bed in the wood */
        written_piece_tinted(PAPER_SLIP, r, (SDL_Color) { shade, shade, shade, 255 });
        if (chosen) fill(work_inset(r, 11, 8), (SDL_Color) { 122, 74, 28, 80 });
        menu_paragraph(*value ? value : placeholder, content, 0, *value ? INK : (SDL_Color) { 122, 98, 66, 255 });
    }
    if (active && !memo_select_all && (SDL_GetTicks() / 450) % 2 == 0) {
        SDL_FPoint end = field || !*value ? (SDL_FPoint) { fminf(text_measure(0, value), content.w), 0 } : memo_text_end(value, content.w);
        const float height = fminf(line, r.h - 16), top = field ? r.y + (r.h - height) / 2 : content.y + end.y * line;
        if (end.y < 4) fill((SDL_FRect) { content.x + end.x + 1, top, 2, height }, field ? GAME_TEXT : INK);
    }
    game_control(r, 2196 + field, true);
}

static void draw_memo_window(const char* help)
{
    const float text_h = fmaxf(96, 4 * text_line_height() + 12) + 6.7f, w = fminf(836.7f, canvas_w - 44), h = text_h + 336.7f;
    const SDL_FRect box = { (canvas_w - w) / 2, (canvas_h - h) / 2, w, h };
    const float high = SDL_max(text_scale, button_scale) > 125 ? 47 : 44.6f;
    const float l = box.x + 28.3f, inner = w - 56.6f, column = (inner - 13.3f) / 2, third = (inner - 20) / 3, fields = box.y + text_h + 120, bottom = box.y + h - 71.7f;
    game_case(box);
    button_count = panel_region_count = 0;
    button_overflow_hint[0] = 0; /* what lies behind says nothing */
    const SDL_FRect title = work_title(box, tr("Note personnelle", "Personal note"));
    draw_memo_entry((SDL_FRect) { l, box.y + 78.3f, inner, text_h }, 0, memo_draft.text, tr("Texte de la note...", "Note text..."));
    button_label(0, tr("Ouest (O)", "West (W)"), (SDL_FRect) { l + 4, fields - 35.6f, column - 4, 34 }, false, GAME_QUIET);
    button_label(0, tr("Sud (S)", "South (S)"), (SDL_FRect) { l + column + 17.3f, fields - 35.6f, column - 4, 34 }, false, GAME_QUIET);
    /* A unit wider, or up from the button in the middle would lead now to the one and now to the other. */
    draw_memo_entry((SDL_FRect) { l, fields, column + 1, high }, 1, memo_west, "0");
    draw_memo_entry((SDL_FRect) { l + column + 13.3f, fields, column, high }, 2, memo_south, "0");
    button_label(0, help, (SDL_FRect) { l + 4, fields + 48, inner - 8, button_text_bounds(0, help).w > inner - 8 ? 72 : 36 }, false, memo_error ? GAME_BAD : GAME_GOLD);
    button((SDL_FRect) { l, bottom, third, high }, 2192, menu_text(260), -1, false, *memo_draft.text != 0);
    button((SDL_FRect) { l + third + 10, bottom, third, high }, 2193, tr("Supprimer", "Delete"), -1, false, memo_edit < map_memo_count);
    button((SDL_FRect) { l + 2 * third + 20, bottom, third, high }, 2194, menu_text(54), -1, false, true);
    const float free_x = title.x + title.w + 20;
    work_tips_place((SDL_FRect) { free_x, title.y, l + inner - free_x, title.h }, false, box);
    /* Over the map, not over the names of its buttons. */
    if (work_tips_above) work_tips.y = floorf(box.y - work_tips.h - 8);
}
