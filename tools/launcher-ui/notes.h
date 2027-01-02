/* Text that wraps and scrolls: the news, the pages of the launcher and the texts on the cards.
 * Release text and UTF-8 byte ranges come from tools/launcher/src/notes.rs. */
enum NoteStyle {
    NOTE_STRONG = 1, NOTE_ITALIC = 2, NOTE_HEADING = 4, NOTE_CODE = 8,
    NOTE_LINK = 16, NOTE_STRIKE = 32, NOTE_VERSION = 64
};
static const float HEADING_SIZE = 1.06f, LINE_HEIGHT = 1.42f, BULLET_INDENT = 14, FADE = 16;

typedef struct Line { size_t start, end; float x, y, height; bool bullet, rule; } Line;
typedef struct Flow {
    char* text;
    unsigned char* styles; // NoteStyle of each byte, or none.
    SDL_FRect box;
    float size, pitch;
    Line* lines;
    int count, capacity;
    int top, last_top;  // The first line in the box, and the last one that it can be.
    size_t anchor;      // What the player put on top. It stays through changes of width.
    float drag;         // Where the rod is held.
    bool tight; // Something stands right below the box.
    size_t lit, lit_end; // The link below the mouse.
} Flow;

/* Takes over the text and its styles. A new text starts from its beginning. */
static void flow_set(Flow* f, char* text, unsigned char* styles)
{
    size_t size = text ? strlen(text) + 1 : 0;
    if (f->text && text && !strcmp(f->text, text)
        && (styles && f->styles ? !memcmp(f->styles, styles, size) : styles == f->styles)) {
        SDL_free(text);
        SDL_free(styles);
        return;
    }
    if (!f->text || !text || strcmp(f->text, text)) {
        f->top = 0;
        f->anchor = 0;
    }
    SDL_free(f->text);
    SDL_free(f->styles);
    f->text = text;
    f->styles = styles;
    f->count = -1;
    f->drag = -1;
}

static int flow_style(const Flow* f, size_t at) { return f->styles ? f->styles[at] : 0; }
static bool is_wide(unsigned c) { return c >= 0x2e80 && c < 0x1f000; }
/* No line starts with a closing mark, a long vowel or a small gap of a sentence. */
static bool can_break(unsigned before, unsigned c)
{
    if (before == ' ') return true;
    if (!is_wide(before) && !is_wide(c)) return false;
    switch (c) {
    case ' ': case '.': case ',': case ')': case '!': case '?': case ':':
    case 0x3001: case 0x3002: case 0x300d: case 0x300f: case 0x30fc: case 0xff01: case 0xff09: case 0xff0c: case 0xff1f:
        return false;
    default: return before != 0x300c && before != 0x300e && before != 0xff08 && before != '(';
    }
}

static Line* add_line(Flow* f, size_t start, float x, float* y, float gap)
{
    if (f->count == f->capacity) {
        int capacity = f->capacity ? f->capacity * 2 : 32;
        Line* lines = SDL_realloc(f->lines, sizeof(Line) * (size_t)capacity);
        if (!lines) return NULL;
        f->lines = lines;
        f->capacity = capacity;
    }
    Line* line = &f->lines[f->count++];
    *line = (Line){.start = start, .end = start, .x = x, .y = *y + gap, .height = f->pitch};
    *y = line->y + line->height;
    return line;
}

/* Wraps at spaces, and between characters where a language has none or a word is too long. */
static void wrap(Flow* f)
{
    const char* p = f->text ? f->text : "";
    float y = 0, gap = 0;
    bool after_heading = false;
    f->count = 0;
    while (*p) {
        if (*p == '\n') {
            // An empty line is half a line, and a heading belongs to what follows it.
            if (!after_heading && f->count) gap = f->pitch / 2;
            ++p;
            continue;
        }
        const char* end = p + strcspn(p, "\n");
        float indent = 0;
        Pen pen = {.face = BOOK, .size = f->size};
        while (*p == ' ') {
            indent += put_letter(&pen, ' ', 0, NULL);
            ++p;
        }
        bool bullet = strncmp(p, "•", 3) == 0;
        if (bullet) {
            indent += BULLET_INDENT;
            p += 3;
            while (*p == ' ') ++p;
        }
        int style = flow_style(f, (size_t)(p - f->text));
        bool title = (style & (NOTE_HEADING | NOTE_VERSION)) != 0;
        pen = (Pen){.face = BOOK, .size = title ? f->size * HEADING_SIZE : f->size};
        Line* line = add_line(f, (size_t)(p - f->text), indent, &y, gap);
        if (!line) return;
        line->bullet = bullet;
        gap = 0;
        float x = indent;
        const char* word = p; // Where this line can be broken.
        float word_x = x;
        unsigned before = 0;
        while (p < end) {
            const char* start = p;
            unsigned c = codepoint(&p);
            if (start > word && can_break(before, c)) {
                word = start;
                word_x = x;
            }
            float step = put_letter(&pen, c, x, NULL);
            if (x + step > f->box.w && c != ' ') {
                if (word_x <= indent) { // The word alone is longer than the line.
                    word = start;
                    word_x = x;
                }
                if (word_x > indent) {
                    line->end = (size_t)(word - f->text);
                    line = add_line(f, line->end, indent, &y, 0);
                    if (!line) return;
                    p = word;
                    x = word_x = indent;
                    pen.last = 0;
                    before = 0;
                    continue;
                }
            }
            x += step;
            before = c;
        }
        line->end = (size_t)(end - f->text);
        after_heading = title;
        if (title) {
            // All lines of a title are a little higher.
            float more = f->pitch * (HEADING_SIZE - 1);
            int first = f->count - 1;
            while (first > 0 && f->lines[first - 1].end == f->lines[first].start) --first;
            for (int i = first; i < f->count; ++i) {
                f->lines[i].y += more * (i - first);
                f->lines[i].height += more;
            }
            line->rule = (flow_style(f, line->end - 1) & NOTE_VERSION) != 0;
            y = line->y + line->height + (line->rule ? 1 : 0);
        }
        p = *end ? end + 1 : end;
    }
}

/* Whole lines that the box can show from this one on. */
static int flow_rows(const Flow* f, int top)
{
    int n = top;
    while (n < f->count && f->lines[n].y + f->lines[n].height - f->lines[top].y <= f->box.h + .01f) ++n;
    return SDL_max(n - top, 1);
}

static void flow_scroll(Flow* f, int top)
{
    top = SDL_clamp(top, 0, f->last_top);
    if (top == f->top) return;
    f->top = top;
    f->anchor = f->lines[top].start;
}

static void flow_fit(Flow* f, SDL_FRect box, float size, float pitch)
{
    bool same = f->count >= 0 && f->box.w == box.w && f->size == size && f->pitch == pitch;
    bool at_end = f->count > 0 && f->top > 0 && f->top == f->last_top;
    f->box = box;
    f->size = size;
    f->pitch = pitch;
    if (!same) wrap(f);
    f->last_top = SDL_max(f->count - 1, 0);
    while (f->last_top > 0 && flow_rows(f, f->last_top - 1) > f->count - f->last_top) --f->last_top;
    if (at_end) f->top = f->last_top;
    else if (!same) {
        f->top = 0;
        while (f->top + 1 < f->count && f->lines[f->top + 1].start <= f->anchor) ++f->top;
    }
    f->top = SDL_clamp(f->top, 0, f->last_top);
}

/* The byte of the text whose letter is at this point. */
#define NO_LETTER ((size_t)-1)
static size_t flow_at(const Flow* f, float x, float y)
{
    if (f->count <= 0 || !inside(f->box, x, y)) return NO_LETTER;
    float from = f->box.y - f->lines[f->top].y;
    for (int i = f->top; i < f->count; ++i) {
        const Line* line = &f->lines[i];
        if (y < line->y + from || y >= line->y + from + line->height) continue;
        Pen pen = {.face = BOOK, .size = f->size * (line->height > f->pitch ? HEADING_SIZE : 1)};
        float left = f->box.x + line->x;
        for (const char *p = f->text + line->start, *end = f->text + line->end; p < end;) {
            const char* letter = p;
            left += put_letter(&pen, codepoint(&p), left, NULL);
            if (x < left) return x < f->box.x + line->x ? NO_LETTER : (size_t)(letter - f->text);
        }
    }
    return NO_LETTER;
}

static void draw_flow(const Flow* f, SDL_Color plain)
{
    if (f->count <= 0) return;
    bool more = f->top < f->last_top;
    SDL_FRect shown = {f->box.x - 4, f->box.y - 4, f->box.w + 8, f->box.h + (f->tight ? 4 : 8)};
    clip_to(shown);
    fade_to = more ? f->box.y + f->box.h + (f->tight ? 2 : 4) : 0; // Just above the edge of the well.
    fade_from = fade_to - FADE;
    float above = f->lines[f->top].y - f->box.y;
    for (int i = f->top; i < f->count; ++i) {
        const Line* line = &f->lines[i];
        float y = line->y - above, x = f->box.x + line->x;
        if (y >= shown.y + shown.h) break;
        bool title = line->height > f->pitch;
        float size = f->size * (title ? HEADING_SIZE : 1), baseline = baseline_in((SDL_FRect){0, y, 0, line->height}, size);
        if (line->bullet) {
            SDL_Color c = plain;
            c.a = (Uint8)(255 * fading(baseline - 5.2f));
            fill((SDL_FRect){x - 10, baseline - 7.7f, 5, 5}, c);
        }
        if (line->rule) fill((SDL_FRect){f->box.x, y + line->height, f->box.w, 1}, color(0x624423));
        Pen pen = {.face = BOOK, .size = size};
        const char *p = f->text + line->start, *end = f->text + line->end;
        while (p < end) {
            size_t at = (size_t)(p - f->text);
            int style = flow_style(f, at);
            unsigned c = codepoint(&p);
            SDL_Color ink = plain;
            if (at >= f->lit && at < f->lit_end) ink = color(0xf03728);
            else if (style & NOTE_CODE) ink = color(0xffdea0);
            else if (style & NOTE_LINK) ink = color(0x94cccd);
            else if (style & NOTE_VERSION) ink = color(0xe0a356);
            else if (style & (NOTE_STRONG | NOTE_HEADING)) ink = color(0xffd99a);
            pen.color = ink;
            ink.a = (Uint8)(255 * fading(baseline - .3f * size));
            pen.slant = (style & NOTE_ITALIC) ? .22f : 0;
            if (style & NOTE_CODE) {
                Pen measure = pen;
                float w = put_letter(&measure, c, x, NULL) + .5f;
                fill((SDL_FRect){x, baseline - .8f * size, w, 1.1f * size}, (SDL_Color){63, 46, 29, ink.a});
            }
            float step = put_letter(&pen, c, x, &baseline);
            if (style & NOTE_LINK) fill((SDL_FRect){x, baseline + 2, step + .5f, 1}, ink);
            if (style & NOTE_STRIKE) fill((SDL_FRect){x, baseline - .3f * size, step + .5f, 1}, ink);
            x += step;
        }
    }
    fade_to = 0;
    SDL_SetRenderClipRect(renderer, NULL);
}

/* ---- The brass rod in the well of a text ---- */
enum { ROD_ROOM = 18 };
static SDL_FRect flow_track(SDL_FRect well)
{
    return (SDL_FRect){well.x + well.w - 12, well.y + 6, 7, well.h - 12};
}
static float flow_thumb(const Flow* f, SDL_FRect track)
{
    float rows = (float)flow_rows(f, f->top);
    return SDL_max(20.f, track.h * rows / (f->last_top + rows));
}

static void draw_rod(const Flow* f, SDL_FRect well)
{
    if (!f->last_top) return;
    SDL_FRect track = flow_track(well);
    float thumb = flow_thumb(f, track) / track.h, from = (1 - thumb) * f->top / f->last_top;
    draw_groove(track, from, from + thumb, true);
}

static bool flow_event(Flow* f, SDL_FRect well, const SDL_Event* e)
{
    if (f->count <= 0) return false;
    if (e->type == SDL_EVENT_MOUSE_BUTTON_UP || e->type == SDL_EVENT_WINDOW_FOCUS_LOST) {
        bool dragging = f->drag >= 0;
        f->drag = -1;
        return dragging;
    }
    if (!f->last_top) return false;
    SDL_FRect track = flow_track(well);
    float thumb = flow_thumb(f, track), travel = track.h - thumb;
    if (e->type == SDL_EVENT_MOUSE_BUTTON_DOWN && e->button.button == SDL_BUTTON_LEFT
        && inside((SDL_FRect){well.x + well.w - ROD_ROOM, track.y, ROD_ROOM, track.h}, e->button.x, e->button.y)) {
        float offset = e->button.y - track.y - travel * f->top / f->last_top;
        if (offset >= 0 && offset <= thumb) f->drag = offset;
        else flow_scroll(f, f->top + (offset < 0 ? -1 : 1) * flow_rows(f, f->top));
        return true;
    }
    if (e->type == SDL_EVENT_MOUSE_MOTION && f->drag >= 0) {
        float fraction = (e->motion.y - track.y - f->drag) / travel;
        flow_scroll(f, (int)(SDL_clamp(fraction, 0.f, 1.f) * f->last_top + .5f));
        return true;
    }
    return false;
}

/* The styles of a body, from a list of ranges. A damaged list means plain text. */
static unsigned char* read_note_styles(const char* field, const char* body)
{
    if (!field || strncmp(field, "|md1:", 5)) return NULL;
    field += 5;
    size_t size = strlen(body), last = 0;
    unsigned char* styles = SDL_calloc(size + 1, 1);
    if (!styles) return NULL;
    while (*field && *field != '\t') {
        char* end;
        unsigned long first = strtoul(field, &end, 10);
        if (end == field || *end != ',' || first < last) goto invalid;
        field = end + 1;
        unsigned long limit = strtoul(field, &end, 10);
        if (*end != ',' || limit <= first || limit > size) goto invalid;
        field = end + 1;
        unsigned long style = strtoul(field, &end, 10);
        if (*end != ';' || !style || style > 127) goto invalid;
        memset(styles + first, (int)style, limit - first);
        last = limit;
        field = end + 1;
    }
    return styles;
invalid:
    SDL_free(styles);
    return NULL;
}
