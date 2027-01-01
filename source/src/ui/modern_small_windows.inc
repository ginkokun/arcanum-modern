/* Sleep, the points of fate, and the amount of a thing to take, on the walnut of the other
 * windows. Included by modern_panels.inc after modern_work_windows.inc, which has the case,
 * the rows and the tips. */

enum { RING_PARTS = 32 };

/* A ring whose light changes from its inner to its outer edge. */
static void work_ring(SDL_FPoint middle, float inner, float outer, SDL_Color from, SDL_Color to)
{
    SDL_Vertex corners[2 * (RING_PARTS + 1)];
    int order[6 * RING_PARTS];
    const SDL_Color ends[2] = { from, to };
    for (int i = 0; i <= RING_PARTS; i++) {
        float turn = i * 6.2831853f / RING_PARTS;
        for (int j = 0; j < 2; j++) {
            float reach = j ? outer : inner;
            const SDL_Color c = ends[j];
            corners[2 * i + j] = (SDL_Vertex) { { middle.x + cosf(turn) * reach, middle.y + sinf(turn) * reach },
                { c.r / 255.f, c.g / 255.f, c.b / 255.f, c.a / 255.f }, { 0, 0 } };
        }
        if (i == RING_PARTS) break;
        const int quad[6] = { 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 1, 2 * i + 3, 2 * i + 2 };
        for (int j = 0; j < 6; j++) order[6 * i + j] = quad[j];
    }
    SDL_RenderGeometry(renderer, NULL, corners, 2 * (RING_PARTS + 1), order, 6 * RING_PARTS);
}

/* ---- sleep ---- */

/* One hand of the clock, narrow at the axle and widest near its end. */
static void work_hand(SDL_FPoint axle, float turn, float length, float width, float tail, SDL_FPoint shift, SDL_FColor color)
{
    const float shape[3][2] = { { .45f * width, -tail }, { width, .62f * length }, { 0, length } };
    SDL_FPoint sides[3][2];
    for (int i = 0; i < 3; i++) {
        for (int side = 0; side < 2; side++) {
            float across = side ? shape[i][0] : -shape[i][0], along = shape[i][1];
            sides[i][side] = (SDL_FPoint) { axle.x + along * sinf(turn) + across * cosf(turn), axle.y - along * cosf(turn) + across * sinf(turn) };
        }
    }
    draw_menu_strip((SDL_FRect) { 0, 0, 0, 941 }, sides, 3, shift, &color);
}

/* The lines of the clock are thinner than the pixels of most screens, where a smaller picture
 * would break them: its face is laid four times, half a pixel apart, each time so much fainter
 * that the mean of all is seen. */
static void work_clock_face(SDL_FRect r)
{
    const GamePiece* p = &game_fittings[FITTING_CLOCK];
    const float half = p->w / 2.f, reach = .87f, turn = 6.2831853f;
    work_piece(FITTING_CLOCK, r);
    if (r.w * density >= p->w) return;
    for (int pass = 0; pass < 4; pass++) {
        SDL_Vertex corners[RING_PARTS + 1];
        int order[3 * RING_PARTS];
        const float x = r.x + r.w / 2 + (pass % 2 ? .25f : -.25f) / density, y = r.y + r.h / 2 + (pass / 2 ? .25f : -.25f) / density;
        for (int i = 0; i <= RING_PARTS; i++) {
            float across = i ? reach * cosf(i * turn / RING_PARTS) : 0, along = i ? reach * sinf(i * turn / RING_PARTS) : 0;
            corners[i] = (SDL_Vertex) { { x + across * r.w / 2, y + along * r.h / 2 }, { 1, 1, 1, 1.f / (pass + 1) },
                { (p->x + half * (1 + across)) / GAME_FITTINGS_WIDTH, (p->y + half * (1 + along)) / GAME_FITTINGS_HEIGHT } };
            if (!i) continue;
            order[3 * i - 3] = 0;
            order[3 * i - 2] = i;
            order[3 * i - 1] = i < RING_PARTS ? i + 1 : 1;
        }
        SDL_RenderGeometry(renderer, game_fittings_sheet, corners, RING_PARTS + 1, order, 3 * RING_PARTS);
    }
}

/* The time of the game, and in red the hour the hero gets up again. The red hand turns there
 * from the present hour, over the others: after a whole day it is where it started. There is
 * no hand for the seconds: the time of the game runs eight times faster than ours. */
static void draw_sleep_clock(SDL_FRect r, int hours, bool opened)
{
    static float ahead;
    static Uint64 before;
    static const SDL_FColor soft = { .08f, .04f, 0, .15f }, shadow = { .08f, .04f, 0, .25f }, ink = { .14f, .11f, .086f, 1 }, red = { .61f, .133f, .09f, 1 };
    Uint64 now = SDL_GetTicks();
    float passed = SDL_min(now - before, 100), radius = r.w * .43f, minute = datetime_current_minute(), hour = datetime_current_hour() % 12 + minute / 60;
    const float turn = 6.2831853f;
    SDL_FPoint axle = { r.x + r.w / 2, r.y + r.h / 2 };
    if (opened) ahead = 0;
    before = now;
    ahead = hours ? ahead + (hours - ahead) * (1 - expf(-passed / 90)) : 0;
    if (fabsf(hours - ahead) < .01f) ahead = hours;
    work_clock_face(r);
    for (int pass = 0; pass < 3; pass++) {
        const SDL_FPoint shift = { pass < 2 ? 2.2f : 0, pass < 2 ? 2.4f : 0 };
        const SDL_FColor dark = pass == 2 ? ink : pass ? shadow : soft;
        const float wide = pass ? 0 : 1.2f;
        work_hand(axle, hour / 12 * turn, .55f * radius, .0388f * radius + wide, .14f * radius, shift, dark);
        work_hand(axle, minute / 60 * turn, .82f * radius, .0264f * radius + wide, .14f * radius, shift, dark);
        if (hours) work_hand(axle, (hour + ahead) / 12 * turn, .60f * radius, .026f * radius + wide, .14f * radius, shift, pass == 2 ? red : dark);
    }
    work_piece(FITTING_AXLE, (SDL_FRect) { axle.x - 7, axle.y - 7, 14, 14 });
}

/* The same in figures. The present time keeps its place while a row is under the pointer. */
static void draw_sleep_time(SDL_FRect r, int hours)
{
    char text[32];
    const float half = r.w / 2;
    const SDL_FColor gold = { GAME_GOLD.r / 255.f, GAME_GOLD.g / 255.f, GAME_GOLD.b / 255.f, hours ? 1 : .3f };
    SDL_FPoint middle = { r.x + half, r.y + r.h / 2 };
    game_piece(PIECE_WELL, r);
    snprintf(text, sizeof(text), "%02d:%02d", datetime_current_hour(), datetime_current_minute());
    button_label(1, text, (SDL_FRect) { r.x + 8, r.y + 5, half - 30, r.h - 10 }, true, GAME_TEXT);
    const float shape[4][2] = { { -16.7f, .75f }, { 10, .75f }, { 10, 5 }, { 20, 0 } };
    SDL_FPoint sides[4][2];
    for (int i = 0; i < 8; i++) sides[i / 2][i % 2] = (SDL_FPoint) { middle.x + shape[i / 2][0], middle.y + (i % 2 ? shape[i / 2][1] : -shape[i / 2][1]) };
    draw_menu_strip((SDL_FRect) { 0, 0, 0, 941 }, sides, 4, (SDL_FPoint) { 0 }, &gold);
    if (!hours) return;
    snprintf(text, sizeof(text), "%02d:%02d", (datetime_current_hour() + hours) % 24, datetime_current_minute());
    button_label(1, text, (SDL_FRect) { middle.x + 22, r.y + 5, half - 30, r.h - 10 }, true, GAME_BAD);
}

static const float SLEEP_ROW = 190 / 3.f;

typedef struct SleepPlaces {
    SDL_FRect box, tray, clock, time, cancel;
} SleepPlaces;

static SleepPlaces sleep_places(void)
{
    const float rows = SLEEP_ROW * modern_sleep_count() + 6.6f;
    SleepPlaces p;
    p.box = work_box(1240 / 1.2f, rows + 56.7f);
    p.tray = (SDL_FRect) { p.box.x + 27.3f, p.box.y + 28.9f, 712, rows };
    p.clock = (SDL_FRect) { p.box.x + 755, p.box.y + 35, 250, 250 };
    p.time = (SDL_FRect) { p.clock.x, p.box.y + 305, 250, 46.7f };
    p.cancel = (SDL_FRect) { p.clock.x, p.box.y + p.box.h - 77.5f, 250, 48.3f };
    return p;
}

static void draw_sleep_window(void)
{
    static int last = -1;
    static Uint64 drawn;
    SleepPlaces p = sleep_places();
    const bool opened = SDL_GetTicks() - drawn > 1000;
    drawn = SDL_GetTicks();
    /* Between two rows the clock still shows the last one, and its hand goes straight to the next. */
    if (opened || pad_focus_shown() || !inside(p.tray, mouse_x, mouse_y)) last = -1;
    work_backdrop();
    drawing_game_window = true;
    game_case(p.box);
    game_tray(p.tray);
    for (int i = 0; i < modern_sleep_count(); i++) {
        SDL_FRect cell = { p.tray.x, p.tray.y + 3.3f + SLEEP_ROW * i, p.tray.w, SLEEP_ROW }, row = work_inset(cell, 6, 2.6f);
        SDL_Color color = work_row(row, 900 + i, true);
        if (i) game_seam((SDL_FRect) { cell.x + 11, cell.y - 1, cell.w - 22, 2 });
        button_label(MENU_BUTTON_FONT, game_text(modern_sleep_text(i)), work_inset(row, 12, 3), true, color);
        if (work_hovered(row, 900 + i)) last = i;
    }
    const int hours = last >= 0 ? modern_sleep_hours(last) : 0;
    draw_sleep_clock(p.clock, hours, opened);
    draw_sleep_time(p.time, hours);
    menu_button(p.cancel, 908, menu_text(54), true);
    work_tips_place((SDL_FRect) { p.clock.x, p.time.y + p.time.h, 250, p.cancel.y - p.time.y - p.time.h }, true, p.box);
}

/* ---- the points of fate ---- */

/* A red glass in a brass ring. Its light falls on the ring and on the wool around it. */
static void work_lamp(SDL_FRect r, bool lit)
{
    SDL_FPoint middle = { r.x + r.w / 2, r.y + r.h / 2 };
    work_piece(FITTING_LAMP, r);
    if (!lit) return;
    const SDL_Color core = { 255, 190, 130, 255 }, glass = { 235, 60, 28, 230 }, rim = { 150, 14, 6, 178 };
    const SDL_Color near = { 190, 30, 14, 102 }, half = { 130, 18, 8, 51 }, far = { 60, 6, 2, 0 };
    /* Light adds to what it falls on: the brass stays brass. */
    SDL_BlendMode blend;
    SDL_GetRenderDrawBlendMode(renderer, &blend);
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_ADD);
    work_ring(middle, 0, .71f * r.w, near, half);
    work_ring(middle, .71f * r.w, 2.1f * r.w, half, far);
    work_ring(middle, 0, .15f * r.w, core, glass);
    work_ring(middle, .15f * r.w, .33f * r.w, glass, rim);
    SDL_SetRenderDrawBlendMode(renderer, blend);
}

/* The plus of the former window, in the colour of the words in its row. */
static void work_plus(SDL_FPoint middle, SDL_Color color)
{
    const float x = roundf(middle.x * density) / density, y = roundf(middle.y * density) / density;
    const float half = ceilf(7.4f * density) / density, arm = roundf(2.5f * density) / density;
    fill((SDL_FRect) { x - half, y - arm, 2 * half, 2 * arm }, color);
    fill((SDL_FRect) { x - arm, y - half, 2 * arm, half - arm }, color);
    fill((SDL_FRect) { x - arm, y + arm, 2 * arm, half - arm }, color);
}

typedef struct FatePlaces {
    SDL_FRect box, tray, close;
} FatePlaces;

static FatePlaces fate_places(void)
{
    const float rows = 40 * modern_fate_count() + 8;
    FatePlaces p;
    p.box = work_box(992 / 1.2f, rows + 188.7f);
    p.tray = (SDL_FRect) { p.box.x + 26.3f, p.box.y + 83.3f, 774, rows };
    p.close = (SDL_FRect) { p.box.x + p.box.w - 247.3f, p.box.y + p.box.h - 70.5f, 225, 47 };
    return p;
}

static void draw_fate_window(void)
{
    FatePlaces p = fate_places();
    char number[32];
    work_backdrop();
    drawing_game_window = true;
    game_case(p.box);
    SDL_FRect points = work_title((SDL_FRect) { p.box.x - 6.6f, p.box.y + 1.4f, p.box.w, p.box.h }, game_text(stat_name(STAT_FATE_POINTS)));
    points.x += points.w + 10;
    points.w = 80;
    game_piece(PIECE_WELL, points);
    snprintf(number, sizeof(number), "%d", stat_level_get(player_get_local_pc_obj(), STAT_FATE_POINTS));
    SDL_FRect ink = button_text_bounds(3, number);
    const float scale = fminf(1, fminf((points.w - 18) / fmaxf(ink.w, 1), (points.h - 18) / fmaxf(ink.h, 1)));
    /* On one line with the name, as far as the brass lets it. */
    const float y = SDL_clamp(work_title_line - fonts[3].size * scale, points.y + 9 - ink.y * scale, points.y + points.h - 9 - (ink.y + ink.h) * scale);
    text_draw_scaled(3, number, points.x + (points.w - ink.w * scale) / 2 - ink.x * scale, y, GAME_NAME, scale);
    game_tray(p.tray);
    for (int i = 0; i < modern_fate_count(); i++) {
        SDL_FRect cell = { p.tray.x, p.tray.y + 4 + 40 * i, p.tray.w, 40 }, row = work_inset(cell, 6, 2);
        SDL_FRect lamp = { cell.x + cell.w - 44.5f, cell.y + (cell.h - 21.7f) / 2, 21.7f, 21.7f };
        bool active = modern_fate_active(i);
        SDL_Color color = work_row(row, 970 + i, true);
        if (active) color = (SDL_Color) { 255, 210, 180, 255 }; /* on the dark tray, not on red */
        if (i) game_seam((SDL_FRect) { cell.x + 11, cell.y - 1, cell.w - 22, 2 });
        button_label(1, game_text(modern_fate_text(i)), (SDL_FRect) { cell.x + 22.6f, row.y + 2, cell.w - 102, row.h - 4 }, false, color);
        work_lamp(lamp, active);
        if (active) work_plus((SDL_FPoint) { lamp.x - 17.5f, cell.y + cell.h / 2 }, color);
    }
    menu_button(p.close, 969, menu_text(260), true);
    work_tips_place((SDL_FRect) { p.tray.x, p.close.y, p.close.x - 14 - p.tray.x, p.close.h }, false, p.box);
}

/* ---- the amount of a thing ---- */

static void work_sign_button(SDL_FRect rect, int action, int sign, bool available)
{
    const GamePiece* piece = &game_fittings[sign];
    const Uint8 shade = available ? 255 : 110;
    SDL_FRect mark = { 0, 0, piece->w / GAME_PIECE_SCALE, piece->h / GAME_PIECE_SCALE };
    button(rect, action, "", -1, false, available);
    mark.x = rect.x + (rect.w - mark.w) / 2;
    mark.y = rect.y + (rect.h - mark.h) / 2;
    work_piece_tinted(sign, mark, (SDL_Color) { shade, shade, shade, 255 });
}

/* Over the inventory, which answers to nothing meanwhile. */
static void draw_quantity_window(void)
{
    int amount, most;
    char number[80];
    SDL_FRect box = work_box(700 / 1.2f, 260);
    const float left = box.x + 25, top = box.y + 23.3f, inner = box.w - 50;
    modern_quantity_state(&amount, &most);
    fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 150 });
    button_count = panel_region_count = 0;
    button_overflow_hint[0] = 0;
    inventory_hover_rect = (SDL_FRect) { 0 };
    drawing_game_window = true;
    game_piece(PIECE_HALO, (SDL_FRect) { box.x - 18, box.y - 18, box.w + 42, box.h + 43 });
    work_piece(FITTING_BOX, box);
    /* The controller's ring goes around both keys and the number between them. */
    SDL_FRect field = { left + 78.3f, top, inner - 156.6f, 58 };
    game_piece(PIECE_WELL, field);
    snprintf(number, sizeof(number), "%d / %d", amount, most);
    button_label(3, number, work_inset(field, 10, 5), true, GAME_NAME);
    work_sign_button((SDL_FRect) { left, top, 65, 58 }, 760, FITTING_LESS, amount > 0);
    work_sign_button((SDL_FRect) { left + inner - 65, top, 65, 58 }, 761, FITTING_MORE, amount < most);
    /* A little nearer to the first of the two keys below: the direction pad goes down to that one. */
    work_sign_button((SDL_FRect) { left + inner / 2 - 90.5f, top + 73, 180, 41.7f }, 762, FITTING_MOST, true);
    menu_button((SDL_FRect) { left, top + 163.4f, 258.3f, 50 }, 763, menu_text(260), amount > 0);
    menu_button((SDL_FRect) { left + inner - 258.3f, top + 163.4f, 258.3f, 50 }, 764, menu_text(54), true);
    work_tips_place((SDL_FRect) { left, top + 114.7f, inner, 48.7f }, true, box);
}
