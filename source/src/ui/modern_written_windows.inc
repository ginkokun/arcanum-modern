/* Letters, books, newspapers, telegrams and plaques: on the case of the other windows lies
 * the thing one reads, and under it the buttons. Included by modern_panels.inc after the
 * former look, which measures and draws the same paragraphs, and after
 * modern_work_windows.inc, which has the case, the keys that turn pages and the tips.
 * tools/game-papers makes the pieces: one pixel of theirs is one of the case. */

static void written_piece_tinted(int paper, SDL_FRect r, SDL_Color tint)
{
    const GamePiece* p = &game_papers[paper];
    if (!p->ends[0] && !p->ends[1]) {
        game_sheet_piece(game_papers_sheet, p, r, tint);
        return;
    }
    SDL_SetTextureColorMod(game_papers_sheet, tint.r, tint.g, tint.b);
    game_slices(game_papers_sheet, (SDL_FRect) { p->x, p->y, p->w, p->h }, p->ends, p->edge, GAME_BOARD_SCALE, r);
    SDL_SetTextureColorMod(game_papers_sheet, 255, 255, 255);
}

static void written_piece(int paper, SDL_FRect r)
{
    written_piece_tinted(paper, r, (SDL_Color) { 255, 255, 255, 255 });
}

/* A printed line, never thinner than a pixel. */
static void written_line(float x, float y, float w, float h, SDL_Color color)
{
    SDL_FRect r = menu_pixels(x, y, x + w, y + h);
    r.w = fmaxf(r.w, 1 / density);
    r.h = fmaxf(r.h, 1 / density);
    fill(r, color);
}

/* As many pieces as the edge needs, none of them stretched by more than a few pixels. */
static void written_row(int paper, float x, float y, float length, bool down)
{
    const GamePiece* p = &game_papers[paper];
    const float wide = (down ? p->w : p->h) / GAME_BOARD_SCALE;
    const int count = SDL_max(1, (int)roundf(length * GAME_BOARD_SCALE / (down ? p->h : p->w)));
    const float step = length / count;
    for (int i = 0; i < count; i++)
        written_piece(paper, down ? (SDL_FRect) { x - wide / 2, y + i * step, wide, step } : (SDL_FRect) { x + i * step, y - wide / 2, step, wide });
}

/* Leather shows its grain where it is drawn out: the middle of the piece is laid as often as
 * the width needs. As with the covers of a book, the edges that game_slices() adds are a part
 * of the leather here. */
static void written_leather(SDL_FRect r, SDL_Color tint)
{
    const GamePiece* p = &game_papers[PAPER_PAD];
    const short ends[4] = { 0, p->ends[1], 0, p->ends[3] };
    const float edge = p->edge / GAME_BOARD_SCALE, end = p->ends[0] / GAME_BOARD_SCALE, own = p->w - 2 * p->ends[0];
    const int count = SDL_max(1, (int)roundf((r.w - 2 * end) * GAME_BOARD_SCALE / own));
    const float step = (r.w - 2 * end) / count;
    SDL_FRect src = { p->x, p->y, p->ends[0] - p->edge, p->h };
    SDL_SetTextureColorMod(game_papers_sheet, tint.r, tint.g, tint.b);
    game_slices(game_papers_sheet, src, ends, p->edge, GAME_BOARD_SCALE, (SDL_FRect) { r.x, r.y, end - edge, r.h });
    src.x = p->x + p->w - src.w;
    game_slices(game_papers_sheet, src, ends, p->edge, GAME_BOARD_SCALE, (SDL_FRect) { r.x + r.w - end + edge, r.y, end - edge, r.h });
    src.x = p->x + p->ends[0] + p->edge;
    src.w = own - 2 * p->edge;
    for (int i = 0; i < count; i++)
        game_slices(game_papers_sheet, src, ends, p->edge, GAME_BOARD_SCALE, (SDL_FRect) { r.x + end + i * step + edge, r.y, step - 2 * edge, r.h });
    SDL_SetTextureColorMod(game_papers_sheet, 255, 255, 255);
}

/* Old leather in a brass frame, with a seam along the edges that the paper leaves free. */
enum { SEAM_SIDES = 1, SEAM_ENDS = 2 };

static void written_pad(SDL_FRect r, int seams)
{
    const float inset = 8.5f;
    written_leather(r, (SDL_Color) { 255, 255, 255, 255 });
    for (int second = 0; second < 2; second++) {
        if (seams & SEAM_ENDS) written_row(PAPER_STITCH, r.x + inset, second ? r.y + r.h - inset : r.y + inset, r.w - 2 * inset, false);
        if (seams & SEAM_SIDES)
            written_row(PAPER_STITCH_DOWN, second ? r.x + r.w - inset : r.x + inset, r.y + inset, r.h - 2 * inset, true);
    }
}

/* A fold near this part of the paper, between two rows of its text: never through the letters. */
static void written_fold(SDL_FRect paper, float at, float text, float line)
{
    const float wide = game_papers[PAPER_FOLD].h / GAME_BOARD_SCALE;
    const SDL_FRect ink = button_text_bounds(1, "Ág");
    const float y = text + roundf((paper.y + paper.h * at - text) / line) * line + ink.y + (ink.h - line) / 2;
    written_piece(PAPER_FOLD, (SDL_FRect) { paper.x, y - wide / 2, paper.w, wide });
}

/* One half of the open book r. Each cover is drawn out between its brass corners and the shade
 * of the back. game_slices() adds the edge to either side of a piece: here it is a part of the
 * book as well, and so the two covers meet in the middle. In a narrow or a low book the whole
 * of the paper is pressed together, as a part cut out of it leaves a seam across the page. */
static void written_cover(SDL_FRect r, bool right)
{
    const GamePiece* p = &game_papers[PAPER_BOOK];
    const float half = p->w / 2.0f - p->edge, room = p->edge / GAME_BOARD_SCALE;
    const short ends[2][4] = { { 90, 90, 148, 90 }, { 148, 90, 90, 90 } };
    game_slices_pressed(game_papers_sheet, (SDL_FRect) { right ? p->x + p->w - half : p->x, p->y, half, p->h }, ends[right], p->edge, GAME_BOARD_SCALE,
        (SDL_FRect) { right ? r.x + r.w / 2 + room : r.x, r.y, r.w / 2 - room, r.h }, 8);
}

static void written_covers(SDL_FRect r)
{
    written_cover(r, false);
    written_cover(r, true);
}

/* A lozenge between two lines, in the empty row under the title of a chapter. */
static void written_ornament(SDL_FRect row)
{
    const GamePiece* p = &game_papers[PAPER_ORNAMENT];
    const float w = p->w / GAME_BOARD_SCALE, h = p->h / GAME_BOARD_SCALE, half = fminf(210, row.w * .42f), x = row.x + row.w / 2, y = row.y + row.h * .45f;
    written_piece(PAPER_ORNAMENT, (SDL_FRect) { x - w / 2, y - h / 2, w, h });
    written_line(x - half, y - .4f, half - 23, .8f, (SDL_Color) { 59, 44, 28, 130 });
    written_line(x + 23, y - .4f, half - 23, .8f, (SDL_Color) { 59, 44, 28, 130 });
}

/* Keeps the page that is open, whatever the size of the letters. */
static void written_pages(int rows, int step)
{
    written_step = SDL_max(step, 1);
    written_max = rows > 0 ? (rows - 1) / written_step * written_step : 0;
    if (written_scroll > written_max) written_scroll = written_max;
    written_scroll = written_scroll / written_step * written_step;
}

/* The letter is tucked under four corners of leather. The arrows stand beside it, and only
 * if it is longer than the sheet. */
static void draw_letter(SDL_FRect pad)
{
    const float out = 6.7f, corner = 53.3f;
    SDL_FRect paper = { pad.x + (pad.w - 880) / 2, pad.y + 13.3f, 880, pad.h - 26.6f };
    SDL_FRect content = { paper.x + 55, paper.y + 28, 770, paper.h - 56 };
    char* body = written_utf8_body();
    const char* text = body ? body : game_text(modern_written_text());
    written_pad(pad, SEAM_SIDES | SEAM_ENDS);
    written_piece(PAPER_SHEET, paper);
    written_fold(paper, .345f, content.y, text_line_height());
    written_fold(paper, .675f, content.y, text_line_height());
    for (int i = 0; i < 4; i++) {
        SDL_FRect r = { i % 2 ? paper.x + paper.w + out - corner : paper.x - out, i / 2 ? paper.y + paper.h + out - corner : paper.y - out, corner, corner };
        written_piece(PAPER_HOLDER_LEFT + i, r);
    }
    int rows = menu_paragraph(text, (SDL_FRect) { 0, 0, content.w, 0 }, 0, INK);
    written_step = 3;
    written_max = SDL_max(0, rows - (int)(content.h / text_line_height()));
    if (written_scroll > written_max) written_scroll = written_max;
    menu_paragraph(text, content, written_scroll, INK);
    SDL_free(body);
    if (!written_max) return;
    const float x = paper.x + paper.w + (pad.x + pad.w - 4.4f - paper.x - paper.w - 36) / 2;
    game_arrow((SDL_FRect) { x, paper.y + 70, 36, 42 }, 991, true, written_scroll > 0);
    game_arrow((SDL_FRect) { x, paper.y + paper.h - 112, 36, 42 }, 992, false, written_scroll < written_max);
}

/* The name of the paper, as large as the room between the date and the price allows, and
 * never smaller than it was: font 4 has the size of the buttons, the others that of the text.
 * Gives the height down to the articles: two rows under the name have as much room as before. */
static float written_masthead(SDL_FRect paper, SDL_FRect text, bool draw)
{
    const char* motto = game_text(modern_written_heading(1));
    const float line = text_line_height(), rows = SDL_clamp(menu_paragraph(motto, (SDL_FRect) { 0, 0, text.w, 0 }, 0, INK), 1, SDL_max(1, (int)(54 / line)));
    const float under = 74.5f + rows * line;
    if (!draw) return under + 19;
    const char* price = game_text(modern_written_heading(3));
    const float side = text_measure(0, price);
    text_draw(0, price, text.x + text.w - side, paper.y + 18, INK);
    const char* date = game_text(modern_written_heading(2));
    const float room = text.w - 2 * fmaxf(side, text_measure(0, date)) - 40;
    text_draw(0, date, text.x, paper.y + 18, INK);
    const char* name = game_text(modern_written_heading(0));
    int font = 2;
    for (int i = 3; i <= 4; i++) {
        SDL_FRect larger = button_text_bounds(i, name);
        if (fonts[i].size > fonts[font].size && larger.w <= room && larger.h <= 54) font = i;
    }
    SDL_FRect ink = button_text_bounds(font, name);
    text_draw(font, name, text.x + (text.w - ink.w) / 2 - ink.x, paper.y + 40 - ink.h / 2 - ink.y, INK);
    menu_paragraph_aligned(motto, (SDL_FRect) { text.x, paper.y + 67, text.w, rows * line + 1 }, 0, INK, true);
    written_line(text.x, paper.y + under, text.w, 2.4f, INK);
    written_line(text.x, paper.y + under + 5, text.w, .8f, INK);
    return under + 19;
}

static void draw_newspaper(SDL_FRect pad)
{
    const SDL_Color tint = { 250, 246, 234, 255 };
    SDL_FRect paper = work_inset(pad, 7.5f, 6.4f), text = { paper.x + 32, 0, paper.w - 64, 0 };
    const float head = written_masthead(paper, text, false);
    text.y = paper.y + head;
    text.h = paper.h - head - 17;
    WrittenStyle style = { .font = 1, .line = text_line_height(), .ink = INK, .title = { 104, 54, 20, 255 }, .page = (int)(text.h / text_line_height()) };
    SDL_FRect column = { text.x, text.y, (text.w - 88) / 3, text.h };
    const SDL_FRect flow = { 0, 0, column.w, 0 };
    const int rows = style.page, most = written_document_page(flow, 0, &style, NULL);
    /* A title goes over to the next column with its article, unless that costs a page. */
    style.close = true;
    if (written_document_page(flow, 0, &style, NULL) > SDL_max(1, (most + 3 * rows - 1) / (3 * rows)) * 3 * rows) style.close = false;
    written_pad(pad, 0);
    written_piece_tinted(PAPER_SHEET, paper, tint);
    written_fold(paper, .5f, text.y, style.line);
    written_masthead(paper, text, true);
    written_pages(written_document_page(flow, 0, &style, NULL), 3 * rows);
    for (int i = 0; i < 3; i++) {
        written_document_page(column, written_scroll + i * rows, &style, NULL);
        column.x += column.w + 44;
        if (i < 2) written_line(column.x - 22, column.y, .8f, column.h, (SDL_Color) { 59, 44, 28, 130 });
    }
}

/* The form of a telegram: a printed border and a line under every row but the last, which
 * stands on the border. The border lies well inside the sheet and the words well inside the
 * border. Only words that would need more than one page take the room of both. */
static void draw_telegram(SDL_FRect pad)
{
    const SDL_Color tint = { 255, 248, 235, 255 }, print = { 59, 44, 28, 255 }, ruled = { 59, 44, 28, 110 };
    SDL_FRect paper = { pad.x + (pad.w - 920) / 2, pad.y + 8.3f, 920, pad.h - 16.6f }, form = work_inset(paper, 20, 20);
    const WrittenStyle style = { .font = 1, .line = text_line_height(), .ink = INK, .title = INK };
    const float band = game_papers[PAPER_LOZENGES].h / GAME_BOARD_SCALE;
    char* body = written_utf8_body();
    float wide = 800;
    int all = written_document_page((SDL_FRect) { 0, 0, wide, 0 }, 0, &style, body);
    int rows = (int)((form.h - 2 * band - 6) / style.line);
    if (all > rows) {
        wide = 840;
        all = written_document_page((SDL_FRect) { 0, 0, wide, 0 }, 0, &style, body);
        rows = (int)((paper.h - 45) / style.line);
        form = work_inset(paper, 20, 12);
    }
    SDL_FRect text = { paper.x + (paper.w - wide) / 2, paper.y + (paper.h - rows * style.line) / 2, wide, (rows + .5f) * style.line };
    written_pad(pad, SEAM_SIDES);
    written_piece_tinted(PAPER_SHEET, paper, tint);
    written_fold(paper, .5f, text.y, style.line);
    for (int second = 0; second < 2; second++) {
        const float x = second ? form.x + form.w : form.x, y = second ? form.y + form.h : form.y, inner = second ? -band : band;
        written_row(PAPER_LOZENGES, form.x + band, y + inner / 2, form.w - 2 * band, false);
        written_row(PAPER_LOZENGES_DOWN, x + inner / 2, form.y + band, form.h - 2 * band, true);
        written_line(form.x, second ? y - 1.6f : y, form.w, 1.6f, print);
        written_line(second ? x - 1.6f : x, form.y, 1.6f, form.h, print);
        written_line(form.x + band, y + inner, form.w - 2 * band, .8f, print);
        written_line(x + inner, form.y + band, .8f, form.h - 2 * band, print);
        written_line(x + inner / 2 - 2.5f, form.y + band / 2 - 2.5f, 5, 5, print);
        written_line(x + inner / 2 - 2.5f, form.y + form.h - band / 2 - 2.5f, 5, 5, print);
    }
    for (int i = 1; i < rows; i++) written_line(text.x, text.y + i * style.line - 1, text.w, .8f, ruled);
    written_pages(all, rows);
    written_document_page(text, written_scroll, &style, body);
    SDL_free(body);
}

/* Letters cast in iron, in the middle of the plate and as large as they fit there. Only a
 * long text has the size of the other papers, a larger plate, and pages. */
static void draw_plaque(SDL_FRect pad)
{
    const SDL_Color dark = { 128, 116, 108, 255 }, light = { 223, 219, 203, 255 };
    WrittenStyle style = { .font = 3, .ink = light, .title = light, .raised = true };
    SDL_FRect plate = work_inset(pad, 18.3f, 13.3f);
    SDL_FRect text = { plate.x + (plate.w - 840) / 2, plate.y + 24.5f, 840, plate.h - 49 };
    int rows;
    for (;;) {
        style.line = style.font == 1 ? text_line_height() : fonts[style.font].size * 1.4f;
        rows = written_document_page((SDL_FRect) { 0, 0, text.w, 0 }, 0, &style, NULL);
        if (style.font == 1 || rows * style.line <= text.h) break;
        style.font--;
    }
    if (style.font == 1) { /* its rows begin beside the screws */
        plate = work_inset(pad, 6.5f, 6.5f);
        text.y = plate.y + 24.5f;
        text.h = plate.h - 49;
    }
    written_leather(pad, dark);
    written_piece(PAPER_PLAQUE, plate);
    written_pages(rows, (int)(text.h / style.line));
    if (!written_max && rows > 0) {
        text.y += (text.h - rows * style.line) / 2;
        text.h = (rows + .5f) * style.line;
    }
    written_document_page(text, written_scroll, &style, NULL);
}

/* Two pages and their numbers. */
static void draw_book(SDL_FRect book)
{
    const float cover = 17.5f, width = fminf(1280, canvas_w - 80) / 2 - 80, room = book.w / 2 - cover - width;
    const float bottom = book.y + book.h - 20;
    const WrittenStyle style = { .font = 1, .line = text_line_height(), .ink = INK, .title = INK, .ornament = true, .page = (int)((book.h - 85) / text_line_height()) };
    SDL_FRect page = { book.x + cover + room * .556f, book.y + 30, width, book.h - 85 };
    const int rows = style.page;
    char number[24];
    written_covers(book);
    written_pages(written_document_page((SDL_FRect) { 0, 0, page.w, 0 }, 0, &style, NULL), 2 * rows);
    for (int side = 0; side < 2; side++) {
        if (side) page.x = book.x + book.w / 2 + room * .444f;
        written_document_page(page, written_scroll + side * rows, &style, NULL);
        snprintf(number, sizeof(number), "- %d -", written_scroll / rows + side + 1);
        centered(1, number, page.x + page.w / 2, bottom - 9 - fonts[1].size, (SDL_Color) { 92, 70, 44, 255 });
    }
}

static void draw_written_window(void)
{
    const int kind = modern_written_kind();
    const float side = kind == WRITTEN_TYPE_BOOK ? 30 : 25, high = button_scale > 125 ? 48 : kind == WRITTEN_TYPE_NOTE ? 45 : 42;
    SDL_FRect box = work_written_box(), pad = { box.x + side, box.y + 21.7f, box.w - 2 * side, box.h - (kind == WRITTEN_TYPE_BOOK ? 86.7f : 85) };
    /* The keys keep clear of the steel corners. */
    const float first = box.x + 43.5f, last = box.x + box.w - 43.5f;
    SDL_FRect done = { box.x + box.w / 2 - 115, box.y + box.h - 13.3f - high, 230, high };
    work_backdrop();
    drawing_game_window = true;
    game_case(box);
    if (kind == WRITTEN_TYPE_NOTE) {
        done.x = last - done.w;
        draw_letter(pad);
        menu_button(done, 990, menu_text(4003), true);
        work_tips_place((SDL_FRect) { first, done.y, done.x - 14 - first, done.h }, true, box);
        return;
    }
    if (kind == WRITTEN_TYPE_BOOK) draw_book(pad);
    else if (kind == WRITTEN_TYPE_NEWSPAPER) draw_newspaper(pad);
    else if (kind == WRITTEN_TYPE_TELEGRAM) draw_telegram(pad);
    else draw_plaque(pad);
    SDL_FRect previous = { first, done.y + (high - 42) / 2, 80, 42 }, next = { last - 80, previous.y, 80, 42 };
    work_turn(previous, 991, false, written_scroll > 0);
    work_turn(next, 992, true, written_scroll < written_max);
    menu_button(done, 990, menu_text(4003), true);
    const float left = previous.x + previous.w, right = done.x + done.w;
    work_tips_sides((SDL_FRect) { left, done.y, done.x - left, done.h }, (SDL_FRect) { right, done.y, next.x - right, done.h });
}
