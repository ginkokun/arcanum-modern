/* What the buttons of a controller do: the sign of each and its word, side by side on a
 * shade without edges. Over the world they take as few rows as fit between the party and
 * the tracked quest, over a window always one. A sign never parts from its word. */
typedef struct PadTip {
    int signs[2], count;
    bool frame; /* the mark of the camera's target stands before the name */
    char text[256];
} PadTip;

static PadTip pad_tips[12];
static int pad_tip_count;
static float pad_tip_sign(float letters);
static const float PAD_TIP_GAP = 25, PAD_TIP_SIDE = 31.7f;

/* Every prompt of the game is written "LB: quick slots · LT / RT: zoom", "LB/RB (member)",
 * or so, in each language. With a sign before the word nothing has to join the two. */
static const char* pad_tip_joint(const char* text)
{
    static const char* const joints[] = { " ", "\xc2\xa0", "\xe2\x80\xaf", ":", "/", ",", "(", "\xef\xbc\x9a", "\xef\xbc\x88", "\xe3\x81\xa7" /* the "with" of Japanese */ };
    for (size_t i = 0; i < SDL_arraysize(joints); i++) {
        size_t length = strlen(joints[i]);
        if (strncmp(text, joints[i], length)) continue;
        text += length;
        i = (size_t)-1;
    }
    return text;
}

/* The capital of a small letter: Latin with its accents, Greek excepted, and Cyrillic. */
static int pad_tip_capital(int c)
{
    if ((c >= 'a' && c <= 'z') || (c >= 0xe0 && c <= 0xfe && c != 0xf7) || (c >= 0x430 && c <= 0x44f)) return c - 32;
    if (c >= 0x450 && c <= 0x45f) return c - 80;
    if (c == 0x131) return 'I';
    bool even = (c >= 0x139 && c <= 0x148) || (c >= 0x179 && c <= 0x17e); /* here small letters are even */
    if ((c >= 0x100 && c <= 0x17e) || (c >= 0x490 && c <= 0x4bf)) return (c & 1) != even ? c - 1 : c;
    return c;
}

static void pad_tip_add(int sign, const char* text)
{
    if (pad_tip_count >= (int)SDL_arraysize(pad_tips)) return;
    PadTip* tip = &pad_tips[pad_tip_count++];
    *tip = (PadTip) { { sign, 0 }, 1, false, "" };
    SDL_strlcpy(tip->text, text, sizeof(tip->text));
}

/* Takes a prompt apart at its dots. sign stands before the first part, if that has none. */
static void pad_tips_read(const char* prompt, int sign)
{
    char line[1024];
    pad_format_prompt(line, sizeof(line), prompt);
    for (char* part = line; part && pad_tip_count < (int)SDL_arraysize(pad_tips); sign = -1) {
        PadTip* tip = &pad_tips[pad_tip_count++];
        const char* text = part;
        size_t length = 0;
        int brackets = 0;
        part = strstr(part, " · ");
        if (part) {
            *part = 0;
            part += strlen(" · ");
        }
        *tip = (PadTip) { { sign, 0 }, sign >= 0, false, "" };
        while (sign < 0 && tip->count < 2) {
            const char* next = pad_tip_joint(text);
            int c = codepoint(&next);
            if (c < PAD_MARK_FIRST || c >= PAD_MARK_FIRST + PAD_MARK_COUNT) break;
            tip->signs[tip->count++] = c - PAD_MARK_FIRST;
            text = next;
        }
        bool first = tip->count > 0;
        if (first) text = pad_tip_joint(text);
        while (*text && length + 5 < sizeof(tip->text)) {
            const char* next = text;
            int c = codepoint(&next);
            /* The bracket that closes the word went with the one before it. "left (-)" keeps its own. */
            const bool closes = c == ')' || c == 0xff09;
            if (!closes || brackets > 0) {
                brackets += closes ? -1 : c == '(' || c == 0xff08;
                if (first) length = SDL_UCS4ToUTF8(pad_tip_capital(c), tip->text + length) - tip->text;
                else for (; text < next; text++) tip->text[length++] = *text;
                first = false;
            }
            text = next;
        }
        tip->text[length] = 0;
    }
}

/* One tip from x on, the middle of its signs at y. Returns its width. */
static float pad_tip_lay(const PadTip* tip, float x, float y, float sign, bool draw)
{
    const float start = x, width = button_text_bounds(0, tip->text).w, height = fmaxf(38, text_line_height());
    for (int i = 0; i < tip->count; i++) {
        float wide = sign * pad_mark_aspect(tip->signs[i]);
        if (draw) pad_mark_draw(tip->signs[i], (SDL_FRect) { x, y - sign / 2, wide, sign }, GOLD);
        x += wide + (i + 1 < tip->count ? 1.7f : 5.8f);
    }
    if (tip->frame) {
        const float middle = x + 12;
        for (int i = -1; draw && i <= 1; i += 2) for (int j = -1; j <= 1; j += 2) {
            fill((SDL_FRect) { middle + i * 8 - 4, y + j * 9 - 1, 8, 2 }, GOLD);
            fill((SDL_FRect) { middle + i * 11 - 1, y + j * 6 - 4, 2, 8 }, GOLD);
        }
        if (draw) fill((SDL_FRect) { middle - 2, y - 2, 4, 4 }, GOLD);
        x += 30;
    }
    if (draw) button_label(0, tip->text, (SDL_FRect) { roundf(x), y - height / 2, width + 1, height }, false, GAME_TEXT);
    return x + width - start;
}

/* Dark in the middle, gone at both ends, with a faint thread of brass above and below. */
static void pad_tips_shade(SDL_FRect r)
{
    static const float dark[][2] = { { 0, 0 }, { .5f, .55f }, { 1, .92f }, { 2, 1 } }, brass[][2] = { { 0, 0 }, { .12f, .62f }, { .5f, .8f } };
    const float end = fminf(43.3f, r.w / 4);
    for (int i = 0; i < 4; i++) {
        float from = dark[i][0] * end, to = i < 3 ? dark[i + 1][0] * end : r.w / 2;
        SDL_Color a = { 14, 9, 6, (Uint8)(204 * dark[i][1]) }, b = { 14, 9, 6, (Uint8)(204 * dark[i < 3 ? i + 1 : 3][1]) };
        game_gradient(menu_pixels(r.x + from, r.y, r.x + to, r.y + r.h), a, b, true);
        game_gradient(menu_pixels(r.x + r.w - to, r.y, r.x + r.w - from, r.y + r.h), b, a, true);
    }
    for (int i = 0; i < 4; i++) {
        float from = brass[i % 2][0] * r.w, to = brass[i % 2 + 1][0] * r.w, y = i < 2 ? r.y : r.y + r.h - 1 / density;
        SDL_Color a = { 206, 160, 88, (Uint8)(255 * brass[i % 2][1]) }, b = { 206, 160, 88, (Uint8)(255 * brass[i % 2 + 1][1]) };
        game_gradient(menu_pixels(r.x + from, y, r.x + to, y + 1 / density), a, b, true);
        game_gradient(menu_pixels(r.x + r.w - to, y, r.x + r.w - from, y + 1 / density), b, a, true);
    }
}

/* Lays the tips in rows no wider than limit. ends gets the tip after each row. Returns
 * how many rows they take, and in next the width with which the first row that broke
 * would have held one tip more. */
static int pad_tips_break(const float* widths, float gap, float limit, int* ends, float* next)
{
    int rows = 0;
    float width = 0;
    *next = 1e9f;
    for (int i = 0; i < pad_tip_count; i++) {
        float more = width > 0 ? width + gap + widths[i] : widths[i];
        if (width > 0 && more > limit) {
            *next = fminf(*next, more);
            ends[rows++] = i;
            more = widths[i];
        }
        width = more;
    }
    ends[rows++] = pad_tip_count;
    return rows;
}

/* Where the tips may stand: top is their upper edge, left and right the neighbours they
 * keep clear of. A window gives them one row between threads height apart. */
typedef struct PadTipsPlace {
    float top, left, right, height;
} PadTipsPlace;

/* Makes the longest word shorter. False when none can give way any more. */
static bool pad_tips_shorten(const float* widths)
{
    int longest = 0;
    char line[1024];
    for (int i = 1; i < pad_tip_count; i++) if (widths[i] > widths[longest]) longest = i;
    SDL_strlcpy(line, pad_tips[longest].text, sizeof(line));
    if (!button_text_fit(0, line, button_text_bounds(0, line).w - 12) || !*line) return false;
    SDL_strlcpy(pad_tips[longest].text, line, sizeof(pad_tips[longest].text));
    return true;
}

static SDL_FRect pad_tips_lay(PadTipsPlace place, bool draw)
{
    float widths[SDL_arraysize(pad_tips)], all = 0, limit = 0, gap = PAD_TIP_GAP, next;
    float sign = pad_tip_sign(1), step = sign + 3.67f;
    int ends[SDL_arraysize(pad_tips)], rows = 1;
    if (!pad_tip_count) return (SDL_FRect) { 0 };
    if (place.height > 0) sign = fminf(sign, place.height - 3);
    for (int i = 0; i < pad_tip_count; i++) {
        widths[i] = pad_tip_lay(&pad_tips[i], 0, 0, sign, false);
        all += widths[i];
        limit = fmaxf(limit, widths[i]);
    }
    if (place.height > 0) {
        /* One row, come what may: at first the gaps give way, then the longest word. */
        if (all + (pad_tip_count - 1) * 8 > place.right - place.left && pad_tips_shorten(widths)) return pad_tips_lay(place, draw);
        if (pad_tip_count > 1) gap = SDL_clamp((place.right - place.left - all) / (pad_tip_count - 1), 8, gap);
        limit = all + (pad_tip_count - 1) * gap;
        pad_tips_break(widths, gap, limit + 1, ends, &next);
    } else {
        /* One or two rows in the middle of the screen, where only the soft ends of the shade may
         * reach under a neighbour. If these are too wide, they use the whole way between the two. */
        const float narrow = limit, middle = 2 * fminf(canvas_w / 2 - place.left, place.right - canvas_w / 2) + 66.7f;
        for (int turn = 0; turn < 5; turn++) {
            limit = narrow;
            while ((rows = pad_tips_break(widths, gap, limit, ends, &next)) > (turn < 2 ? turn + 1 : turn)) limit = next;
            if (limit + 2 * PAD_TIP_SIDE <= (turn < 2 ? middle : place.right - place.left)) break;
        }
    }
    const float width = limit + 2 * PAD_TIP_SIDE, height = place.height > 0 ? place.height : rows * step + 5;
    float x = (canvas_w - width) / 2;
    if (width > place.right - place.left) x = (place.left + place.right - width) / 2;
    else if (place.height <= 0) x = SDL_clamp(x, place.left, place.right - width);
    const SDL_FRect r = { x, place.top, width, height };
    if (!draw) return r;
    pad_tips_shade(r);
    for (int row = 0, tip = 0; row < rows; row++) {
        float wide = (ends[row] - tip - 1) * gap, y = rows > 1 ? r.y + 2.5f + (row + .5f) * step : r.y + r.h / 2;
        for (int i = tip; i < ends[row]; i++) wide += widths[i];
        for (x = r.x + (r.w - wide) / 2; tip < ends[row]; tip++) x += pad_tip_lay(&pad_tips[tip], x, y, sign, true) + gap;
    }
    return r;
}
