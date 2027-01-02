/* What people say over their heads. A plate is as long as its words and a small tail under
 * it points at the speaker. Where several speak at once no plate lies on another, nor on
 * the panels, the party or the quest, while there is another place for it: it stands aside
 * or higher, or below the speaker where there is no room above. It gets its place when it
 * appears and keeps it beside its speaker; only when it comes to cover something, or to
 * leave the screen, does it look for another and glide there.
 * modern_bubbles gives the lines; without world-panels.png they have their former look. */
static const float SPEECH_WORDS = 358.34f; /* the longest row, at the usual size of letters */
static const float SPEECH_ROW = 20.84f;
static const float SPEECH_SIDE = 12.5f, SPEECH_ABOVE = 6.25f;
static const float SPEECH_TAIL = 8.34f; /* how far the tail hangs out */
static const float SPEECH_GAP = 6.67f;
static const float SPEECH_STEP = 10 / 3.0f; /* places are tried this far apart */
static const float SPEECH_FAR = 125; /* never further up, or nobody could tell who speaks */

typedef struct SpeechPlate {
    int64_t speaker;
    float w, h;
    float dx, dy; /* its place from the head of the speaker */
    float seen_x, seen_y; /* where it is on its way there */
    float again; /* when a plate that found no free place, or none beside its speaker, looks once more */
} SpeechPlate;

typedef struct Speech {
    const ModernBubble* line;
    SpeechPlate plate;
    SDL_FPoint head;
    float foot, row, room;
} Speech;

static SpeechPlate speech_plates[8];
static int speech_count;
static SDL_FRect pad_prompt_over; /* the name over what the controller would take, in the frame before */

/* The longest of the rows that text_paragraph makes of the text. */
static float speech_widest(const char* text, float room)
{
    float widest = 0;
    while (*text) {
        while (*text == ' ' || *text == '\t' || *text == '\r') text++;
        if (!*text) break;
        const char* end = text_line_end(1, text, room);
        char line[1024];
        SDL_strlcpy(line, text, (size_t)(end - text) + 1);
        widest = fmaxf(widest, text_measure(1, line));
        text = end;
        if (*text == '\r' && text[1] == '\n') text += 2;
        else if (*text == '\n') text++;
    }
    return widest;
}

/* What a plate leaves free. The top panel, or the order of a fight, is out of its reach. */
static int speech_taken(SDL_FRect* taken)
{
    int count = 0;
    if (hud && !hud_hidden) {
        taken[count++] = bottom_bar_rect(0, 0, BOTTOM_BAR_SOURCE_WIDTH, BOTTOM_BAR_SOURCE_HEIGHT);
        if (party_visible()) {
            int rows = SDL_min(party_count, party_companion_rows());
            SDL_FRect plates = party_rect(0), last = party_rect(rows);
            plates.h = last.y + last.h - plates.y + (party_count > rows ? 28 : 0);
            taken[count++] = plates;
            if (party_menu_obj) taken[count++] = party_menu_rect();
        }
        if (quest_tracker_shown()) taken[count++] = quest_tracker_rect();
        if (tactical_log_open && !native_panel()) taken[count++] = fight_log_rect();
        if (combat_points_rect().w > 0) taken[count++] = combat_points_rect();
        if (maintained_rect.w > 0) taken[count++] = maintained_rect;
    }
    if (pad_tips_over.w > 0) taken[count++] = pad_tips_over;
    if (pad_prompt_over.w > 0) taken[count++] = pad_prompt_over;
    if (tutorial_over.w > 0) taken[count++] = tutorial_over;
    if (modern_dialog_state()) {
        /* the boards of the conversation, as far as they reach around their words */
        taken[count++] = (SDL_FRect) { dialogue_reply_view.x - 16, dialogue_reply_view.y - 74, 444, dialogue_reply_view.h + 94 };
        taken[count++] = (SDL_FRect) { dialogue_view.x - 18, dialogue_view.y - 16, dialogue_view.w + 76, dialogue_view.h + 32 };
    }
    return count;
}

/* How much of what is taken a plate here would cover. */
static float speech_cover(float x, float y, float w, float h, const SDL_FRect* taken, int count, float aside, float above)
{
    float cover = 0;
    for (int i = 0; i < count; i++) {
        float wide = fminf(x + w, taken[i].x + taken[i].w) + aside - fmaxf(x, taken[i].x);
        float high = fminf(y + h, taken[i].y + taken[i].h) + above - fmaxf(y, taken[i].y);
        if (wide > 0 && high > 0) cover += wide * high;
    }
    return cover;
}

static SDL_FPoint speech_at(const Speech* s, float dx, float dy)
{
    const SpeechPlate* p = &s->plate;
    return (SDL_FPoint) { fmaxf(20, fminf(canvas_w - 20 - p->w, s->head.x + dx)), fmaxf(90, fminf(canvas_h - 150 - p->h, s->head.y + dy)) };
}

/* Whether the tail of a plate at x points at the speaker, as far as the screen allows. */
static bool speech_points(const Speech* s, float x)
{
    return x > speech_at(s, 15 - s->plate.w, 0).x - .5f && x < speech_at(s, -15, 0).x + .5f;
}

/* Gives the plate the nearest free place: over the head, aside as far as the tail still
 * points at the speaker, or, dearer, up. Where there is none it stands below the speaker,
 * or beside one who stands behind a panel, the first of what is taken, and with no room
 * at all where it covers least. Returns how much it covers. */
static float speech_place(Speech* s, const SDL_FRect* taken, int count, int panels)
{
    SpeechPlate* p = &s->plate;
    const float above = SPEECH_TAIL + 10 / 3.0f, heavy = 11;
    SDL_FPoint first = speech_at(s, -p->w / 2, -p->h);
    bool room = s->head.y - p->h >= 90;
    const float under = fmaxf(90, s->foot + SPEECH_TAIL);
    /* A panel stands where his plate could go: over him or higher, or below him where there is no room above.
     * The plate of somebody beyond the edge of the screen is at that edge. */
    const float highest = fminf(first.y, s->head.y - p->h) - SPEECH_FAR, lowest = room ? s->foot : under + p->h;
    const float lost = speech_cover(fmaxf(20, fminf(canvas_w - 20, s->head.x)) - 15, highest, 30, lowest - highest, taken, panels, 0, 0) > 0 ? 39 * SPEECH_STEP : 9 * SPEECH_STEP;
    float low = speech_at(s, 15 - p->w, 0).x, high = speech_at(s, -15, 0).x;
    float cover = speech_cover(first.x, first.y, p->w, p->h, taken, count, SPEECH_GAP, above);
    /* Over the speaker lies only what has no other place. */
    float best = cover * heavy + (room ? 0 : 2000);
    SDL_FPoint found = first;
    if (!room || cover > 0) {
        if (room) best = 1e9f;
        for (int side = room ? 0 : 1; side < 2; side++) {
            float from = side ? under : first.y;
            for (float way = 0; way <= SPEECH_FAR; way += SPEECH_STEP) {
                float y = side ? from + way : from - way;
                if (y < 89.9f || y + p->h > canvas_h - 149.9f) break;
                for (float x = low - lost; x <= high + lost; x += SPEECH_STEP) {
                    if (x < 20 || x + p->w > canvas_w - 20) continue;
                    float astray = fmaxf(0, fmaxf(low - x, x - high) - .1f);
                    float price = way * 2 + fabsf(x - first.x) * .6f + side * 500 + (astray > 0 ? 600 + astray : 0);
                    if (price >= best) continue;
                    float covers = speech_cover(x, y, p->w, p->h, taken, count, SPEECH_GAP, above);
                    price += covers * heavy;
                    if (price < best) {
                        best = price;
                        cover = covers;
                        found = (SDL_FPoint) { x, y };
                    }
                }
            }
        }
    }
    p->dx = found.x - s->head.x;
    p->dy = found.y - s->head.y;
    return cover;
}

/* One stretch of the painted plate; its picture has a tail above and one below, and
 * straight edges beside them. */
static void speech_part(float u, float v, float w, float h, float left, float top, float right, float bottom)
{
    const GamePiece* p = &world_pieces[PANEL_SPEECH];
    SDL_FRect src = { p->x + u * WORLD_SCALE, p->y + v * WORLD_SCALE, w * WORLD_SCALE, h * WORLD_SCALE };
    SDL_FRect dst = menu_pixels(left, top, right, bottom);
    if (right > left && bottom > top) SDL_RenderTexture(renderer, world_sheet, &src, &dst);
}

static void speech_plate(SDL_FRect r, float tail, int side)
{
    /* On the picture, in units: the plate lies at 1, 10 and is 40 wide and 15 high; the
     * corners are 5 units, the tails 16 wide in its middle. */
    const float right = r.x + r.w, below = r.y + r.h;
    world_piece(PANEL_SPEECH_SHADE, (SDL_FRect) { r.x + 2.5f, r.y + 3.33f, r.w, r.h });
    if (side) world_piece(PANEL_SPEECH_TAIL_SHADE, (SDL_FRect) { tail - 6.67f + 2.5f, (side > 0 ? below : r.y - SPEECH_TAIL) + 3.33f, 13.34f, SPEECH_TAIL });
    for (int i = 0; i < 2; i++) {
        float u = i ? 36 : 0, from = i ? right - 5 : r.x - 1, to = i ? right + 1 : r.x + 5;
        speech_part(u, 9, 6, 6, from, r.y - 1, to, r.y + 5);
        speech_part(u, 15, 6, 5, from, r.y + 5, to, below - 5);
        speech_part(u, 20, 6, 6, from, below - 5, to, below + 1);
    }
    speech_part(6, 15, 7, 5, r.x + 5, r.y + 5, right - 5, below - 5);
    for (int i = 0; i < 2; i++) {
        float v = i ? 20 : 9, from = i ? below - 5 : r.y - 1, to = i ? below + 1 : r.y + 5;
        bool cut = side == (i ? 1 : -1);
        speech_part(6, v, 7, 6, r.x + 5, from, cut ? tail - 8 : right - 5, to);
        if (!cut) continue;
        speech_part(6, v, 7, 6, tail + 8, from, right - 5, to);
        speech_part(13, i ? 20 : 0, 16, 15, tail - 8, i ? from : r.y - 10, tail + 8, i ? below + 10 : to);
    }
}

static float speech_snap(float at) { return roundf(at * density) / density; }

static void draw_speech(const ModernBubble* bubbles, int count, const SDL_Color* colors)
{
    static float last;
    const float size = text_scale / 100.0f, sx = canvas_w / hrp_iso_window_width_get(), sy = canvas_h / hrp_iso_window_height_get();
    /* Also while a conversation stops the world. */
    float now = SDL_GetTicks() / 1000.0f, glide = 1 - expf(-20 * fmaxf(0, fminf(.1f, now - last)));
    SDL_FRect taken[24]; /* twelve of the panels and the plates */
    Speech speech[8];
    last = now;
    for (int i = 0; i < count; i++) {
        const ModernBubble* b = &bubbles[i];
        const char* text = game_text(b->text);
        Speech s = { .line = b, .head = { b->head_x * sx, b->head_y * sy }, .foot = (b->head_y + 100) * sy, .row = SPEECH_ROW * size };
        s.room = fminf(SPEECH_WORDS * size, canvas_w - 2 * SPEECH_SIDE - 40);
        int rows = text_paragraph(1, s.row, text, (SDL_FRect) { 0, 0, s.room, 0 }, 0, GOLD, false);
        /* Unusually long lines of a script take more width instead of being cut. */
        while (rows * s.row > canvas_h - 250 && s.room < canvas_w - 2 * SPEECH_SIDE - 40) {
            s.room = fminf(canvas_w - 2 * SPEECH_SIDE - 40, s.room + 120);
            rows = text_paragraph(1, s.row, text, (SDL_FRect) { 0, 0, s.room, 0 }, 0, GOLD, false);
        }
        s.plate = (SpeechPlate) { .speaker = b->speaker, .w = speech_widest(text, s.room) + 2 * SPEECH_SIDE, .h = rows * s.row + 2 * SPEECH_ABOVE };
        s.plate.w = ceilf(s.plate.w * density) / density;
        s.plate.h = speech_snap(s.plate.h);
        /* The shortest has the least room to move and is placed first. */
        int at = i;
        while (at > 0 && speech[at - 1].plate.w > s.plate.w) {
            speech[at] = speech[at - 1];
            at--;
        }
        speech[at] = s;
    }
    const int panels = speech_taken(taken);
    int busy = panels;
    for (int i = 0; i < count; i++) {
        Speech* s = &speech[i];
        SpeechPlate* p = &s->plate;
        bool known = false;
        for (int j = 0; j < speech_count && !known; j++) {
            const SpeechPlate* old = &speech_plates[j];
            known = old->speaker == p->speaker && old->w == p->w && old->h == p->h;
            if (known) *p = *old;
        }
        SDL_FPoint at = speech_at(s, p->dx, p->dy);
        /* It stands where it was put and still points at its speaker. */
        bool stays = known && (now < p->again || (fabsf(s->head.y + p->dy - at.y) < 1 && speech_points(s, at.x)
            && speech_cover(at.x, at.y, p->w, p->h, taken, busy, 5, SPEECH_TAIL) <= 0));
        if (!stays) {
            float cover = speech_place(s, taken, busy, panels);
            at = speech_at(s, p->dx, p->dy);
            /* Not all of them at once, for that search is the longest. */
            p->again = cover > 0 || !speech_points(s, at.x) ? now + .25f + i * .03f : 0;
        }
        p->seen_x = known ? p->seen_x + (p->dx - p->seen_x) * glide : p->dx;
        p->seen_y = known ? p->seen_y + (p->dy - p->seen_y) * glide : p->dy;
        taken[busy++] = (SDL_FRect) { at.x, at.y, p->w, p->h };
    }
    speech_count = count;
    for (int i = count - 1; i >= 0; i--) {
        const Speech* s = &speech[i];
        const SpeechPlate* p = &s->plate;
        const ModernBubble* b = s->line;
        SDL_FPoint at = speech_at(s, p->seen_x, p->seen_y);
        SDL_FRect plate = { speech_snap(at.x), speech_snap(at.y), p->w, p->h };
        float tail = speech_snap(fmaxf(plate.x + 15, fminf(plate.x + plate.w - 15, s->head.x)));
        int side = plate.y + plate.h + SPEECH_TAIL <= s->foot ? 1 : plate.y - SPEECH_TAIL >= s->foot - 1 ? -1 : 0;
        speech_plates[i] = *p;
        speech_plate(plate, tail, side);
        SDL_FRect words = { plate.x + SPEECH_SIDE, plate.y + SPEECH_ABOVE - 5.42f * size, s->room, p->h };
        SDL_FRect shadow = { words.x + .5f, words.y + .75f, words.w, words.h };
        const char* text = game_text(b->text);
        text_paragraph(1, s->row, text, shadow, 0, (SDL_Color) { 0, 0, 0, 191 }, false);
        text_paragraph(1, s->row, text, words, 0, colors[b->type >= 0 && b->type < 4 ? b->type : 0], false);
    }
}
