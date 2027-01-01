/* The character sheet on its walnut case, for the hero, for a companion and while a hero is
 * made. Included by modern_panels.inc; modern_sheet.inc has what the sheet knows and what its
 * controls do. tools/game-hero makes the pieces. Places are units of the old sheet, 800 x 400. */
enum { SHEET_LOW = 184, SHEET_FIELD = 152, SHEET_BUTTON = 198 }; /* units of the screen: they do not grow with the sheet */

/* As large as before. Enlarged letters make it larger, but a controller needs the room for its tips. */
static float sheet_scale(void)
{
    float enlarged = gamepad.active ? 0 : SDL_max(0, text_scale - 100);
    return fminf(1.5485f + .00207f * enlarged, (canvas_w - 12) / 818);
}

/* The note of a lesson lies at the bottom: the window goes up as far as the controller's tips allow. */
static SDL_FRect sheet_box(void)
{
    const float scale = sheet_scale(), width = 818 * scale, height = 399 * scale + SHEET_LOW;
    float y = fmaxf(48, (canvas_h - height) / 2 - 1);
    if (play_sheet() && tutorial_note_height > 0 && !gamepad.active) y = fminf(y, fmaxf(6, canvas_h - height - tutorial_note_height - 13));
    return (SDL_FRect) { (canvas_w - width) / 2, y, width, height };
}

static SDL_FRect sheet_at(SDL_FRect board, float x, float y, float w, float h)
{
    const float s = board.w / 800;
    return (SDL_FRect) { board.x + x * s, board.y + y * s, w * s, h * s };
}

static void sheet_piece_tinted(int piece, SDL_FRect rect, SDL_Color tint)
{
    game_sheet_piece(game_hero_sheet, &game_hero[piece], rect, tint);
}

static void sheet_piece(int piece, SDL_FRect rect)
{
    sheet_piece_tinted(piece, rect, (SDL_Color) { 255, 255, 255, 255 });
    aptitude_on_piece(piece, rect);
}

/* Adds the piece once more: light falls on it. */
static void sheet_piece_light(int piece, SDL_FRect rect, Uint8 strength)
{
    game_sheet_light(game_hero_sheet, &game_hero[piece], rect, strength);
}

/* Where the hint stands that is now in button_overflow_hint: under the part it explains, over it
 * where another control is under that, or on a shortened word itself. It covers no neighbour. */
typedef enum SheetHint {
    HINT_POINTER,
    HINT_UNDER,
    HINT_OVER,
    HINT_OVER_RIGHT, /* clear of the tab on the left of the part */
    HINT_ON,
} SheetHint;

static SDL_FRect sheet_hint_part;
static SheetHint sheet_hint_side;

static void sheet_hint_at(SDL_FRect r, const char* text, SheetHint side)
{
    if (!inside(r, mouse_x, mouse_y)) return;
    sheet_hint(r, text);
    sheet_hint_part = r;
    sheet_hint_side = side;
}

static SDL_FRect sheet_hint_anchor(void)
{
    const SDL_FRect r = sheet_hint_part;
    const float gap = HUD_HINT_GAP, height = text_line_height() + (slip_sheet ? 4.7f : 20); /* of hud_control_hint() */
    if (sheet_hint_side == HINT_POINTER) return (SDL_FRect) { mouse_x, mouse_y - 20, 1, 44 };
    const bool over = sheet_hint_side == HINT_OVER || sheet_hint_side == HINT_OVER_RIGHT;
    const float half = ceilf(button_text_bounds(0, button_overflow_hint).w) / 2 + (slip_sheet ? 14.2f : 12);
    float y = sheet_hint_side == HINT_UNDER ? r.y + r.h + 4 : over ? r.y - 4 - height : r.y + (r.h - height) / 2;
    /* A long one has no room on the right of the tab, and goes over it: the tab begins 14 of 34 parts higher.
     * There the controller's tips would cover it, so that it goes under the part. */
    if (sheet_hint_side == HINT_OVER_RIGHT && r.x + 2 * half > canvas_w - 8) y = gamepad.active ? r.y + r.h + 4 : y - r.w * 14 / 34;
    /* A shortened word grows to the left: on its right stands its number. */
    const float x = sheet_hint_side == HINT_ON ? r.x + r.w - half : sheet_hint_side == HINT_OVER_RIGHT ? fmaxf(mouse_x, r.x + half) : mouse_x;
    return (SDL_FRect) { x, y + height + gap > canvas_h / 2 ? y + height + gap : y - gap, 1, 0 };
}

/* The signs of disciplines and colleges stand in two rows. The hint of the lower one goes over both of
 * them: under it are the name of what is chosen and the key that takes a point back. */
static void sheet_hint_over(SDL_FRect r, float above, const char* text)
{
    if (!inside(r, mouse_x, mouse_y)) return;
    sheet_hint_at(r, text, HINT_OVER);
    sheet_hint_part.y -= above - 4; /* close to the signs: the tabs are right over them */
}

/* One line of letters. Words of one row stand on one line, whether they have tails or not; only the
 * short names of the attributes (font 3) have a plate each, and stand in its middle. Too
 * long a word gets smaller and is told whole under the pointer, as in sheet_readout(). */
static void sheet_word(int font, const char* text, SDL_FRect r, float align, SDL_Color color)
{
    const SDL_FRect ink = button_text_bounds(font, text), capital = button_text_bounds(font, "H"), tail = button_text_bounds(font, font == 3 ? text : "Hg");
    if (ink.w <= 0 || ink.h <= 0) return;
    const float scale = fminf(1, fminf(r.w / ink.w, r.h / ink.h));
    if (scale < .8f) sheet_hint_at(r, text, HINT_ON);
    if (scale < (font == 2 ? .6f : .72f) && align == 0 && ink.h <= r.h) {
        if (font == 2) {
            const SDL_FRect high = button_text_bounds(0, "H"), low = button_text_bounds(0, "Hg");
            text_compact(text, r.x, r.y + fminf((r.h - high.h) / 2 - high.y, r.h - low.y - low.h), r.w, false, color);
        } else button_label(font, text, r, false, color);
        return;
    }
    const float line = fminf((r.h - capital.h * scale) / 2 - capital.y * scale, r.h - (tail.y + tail.h) * scale);
    text_draw_scaled(font, text, r.x + (r.w - ink.w * scale) * align - (align > 0 ? ink.x * scale : 0), r.y + fmaxf(line, -ink.y * scale), color, scale);
}

/* A round key. Its brass shines under the pointer and it is darker while it is held down. */
static void sheet_key(int piece, SDL_FRect face, SDL_FRect area, int action, bool chosen, bool available)
{
    const bool under = available && inside(area, mouse_x, mouse_y);
    const Uint8 shade = !available ? 110 : under && pressed_action == action ? 170 : 255;
    sheet_piece_tinted(piece, face, (SDL_Color) { shade, shade, shade, 255 });
    if (under && !pad_focus_shown()) sheet_piece_light(piece, face, 90);
    if (chosen) sheet_piece(HERO_RING, work_inset(face, -face.w * .1f, -face.h * .1f));
    game_control(area, action, available);
}

/* Around cx, cy: a key of the given radius that answers to w x h units, as large as before. */
static void sheet_round_key(SDL_FRect board, int piece, float cx, float cy, float radius, float w, float h, int action, bool available)
{
    sheet_key(piece, sheet_at(board, cx - radius, cy - radius, 2 * radius, 2 * radius), sheet_at(board, cx - w / 2, cy - h / 2, w, h), action, false, available);
}

static void sheet_need(int64_t obj, int stat, int minimum, SDL_FRect r, float align)
{
    char text[128];
    const SDL_Color color = sheet_requirement_text(obj, stat, minimum, text, sizeof(text));
    sheet_word(0, text, r, align, color);
}

static void sheet_head(int64_t obj, SDL_FRect board, bool playing)
{
    const SDL_FRect glass = sheet_at(board, 57.3f - 42.625f, 53.2f - 42.625f, 85.25f, 85.25f), lens = sheet_at(board, 9.3f, 5.2f, 96, 96);
    const SDL_FRect portrait = sheet_at(board, 134.5f, 16.5f, 67, 67);
    sheet_piece(HERO_LENS, lens);
    if (playing) panel_lens = lens;
    if (!playing || !sheet_draw_glass(obj, glass)) {
        sheet_piece(HERO_ORNAMENT, glass);
        tig_art_id_t actor = obj_field_int32_get(obj, OBJ_F_CURRENT_AID);
        if (tig_art_type(actor) == TIG_ART_TYPE_CRITTER)
            draw_art_id(tig_art_id_frame_set(tig_art_id_rotation_set(actor, 4), 0), sheet_at(board, 26.8f, 14.2f, 61, 78), true);
    }
    sheet_piece(HERO_LENS_GLASS, glass);

    sheet_piece(HERO_NAMES, sheet_at(board, 115, 7, 371, 87.6f));
    sheet_piece(HERO_PORTRAIT, sheet_at(board, 131.8f, 13.8f, 72.4f, 72.4f));
    portrait_laid(portrait_get(obj), portrait, false);
    sheet_piece(HERO_PORTRAIT_GLASS, portrait);
    sheet_portrait_controls(obj, sheet_at(board, 134, 16, 68, 68), playing);
    char name[MAX_STRING], line[512];
    sub_57CD60(player_get_local_pc_obj(), obj, name);
    sheet_word(3, game_text(name), sheet_at(board, 212, 12, 243, 20), 0, GAME_NAME);
    for (int i = 0; i < 6; i++) {
        sheet_identity_line(obj, i, line, sizeof(line));
        sheet_word(2, line, sheet_at(board, i < 3 ? 212 : 338, 32.5f + 18 * (i % 3), i < 3 ? 123 : 118, 17), 0,
            i == 1 && stat_level_get(obj, STAT_UNSPENT_POINTS) > 0 ? GAME_NAME : GAME_TEXT);
    }
}

/* Good and evil: a hand with its shade on the dial. */
static void sheet_dial(int64_t obj, SDL_FRect board)
{
    const int alignment = stat_level_get(obj, STAT_ALIGNMENT) / 10;
    const float s = board.w / 800, k = s / 2.3229f;
    const SDL_FRect dial = sheet_at(board, 8.4f, 131.9f, 97.2f, 97.2f);
    char number[32];
    sheet_piece(HERO_DIAL, dial);
    /* The former needle had a picture for every ten points, 9.4 degrees apart. */
    const float angle = SDL_clamp(alignment, -100, 100) * .94f;
    const GamePiece* p = &game_hero[HERO_NEEDLE];
    const SDL_FRect src = { p->x, p->y, p->w, p->h };
    const SDL_FPoint pivot = { p->w * k / 2, 91.3f * k };
    for (int i = 0; i < 2; i++) {
        const float off = i ? 0 : 1.6f * s;
        SDL_FRect hand = { board.x + 57 * s - pivot.x + off, board.y + 179 * s - pivot.y + off * 1.1f, p->w * k, p->h * k };
        SDL_SetTextureColorMod(game_hero_sheet, i ? 255 : 0, i ? 255 : 0, i ? 255 : 0);
        SDL_SetTextureAlphaMod(game_hero_sheet, i ? 255 : 70);
        SDL_RenderTextureRotated(renderer, game_hero_sheet, &src, &hand, angle, &pivot, SDL_FLIP_NONE);
    }
    SDL_SetTextureAlphaMod(game_hero_sheet, 255);
    sheet_piece(HERO_CAP, sheet_at(board, 50.6f, 172.6f, 12.8f, 12.8f));
    snprintf(number, sizeof(number), "%d", alignment);
    sheet_readout(1, number, text_scale > 100 ? sheet_at(board, 43, 201.3f, 28, 13) : sheet_at(board, 44.5f, 202.3f, 25, 11), true, GAME_TEXT);
    sheet_hint_at(dial, game_text(stat_name(STAT_ALIGNMENT)), HINT_UNDER);
}

/* Magick above, technology below. */
static void sheet_aptitude(int64_t obj, SDL_FRect board)
{
    const int value = stat_level_get(obj, STAT_MAGICK_TECH_APTITUDE);
    char number[32];
    sheet_piece(HERO_SCALE, sheet_at(board, 743, 66, 54, 319));
    for (int tick = -3; tick <= 3; tick++) {
        snprintf(number, sizeof(number), "%d", abs(tick) * 25);
        sheet_readout(0, number, sheet_at(board, 764.3f, 220.5f + tick * 31, 13, 11), true, INK);
    }
    sheet_piece(HERO_POINTER, sheet_at(board, 778.2f, 226 - SDL_clamp(value, -100, 100) * 1.24f - 3.9f, 13.4f, 7.8f));
    for (int i = 0; i < 2; i++) {
        snprintf(number, sizeof(number), "%d", SDL_max(0, i ? -value : value));
        sheet_readout(1, number, sheet_at(board, 757, i ? 368.5f : 69.5f, 26, 13), true, GAME_TEXT);
        sheet_hint(sheet_at(board, 750, 65 + i * 160, 40, 160), character_text(i ? 133 : 134));
    }
}

/* The eight attributes in two columns, then the two dials of life and fatigue. */
static void sheet_number(int64_t obj, int index, SDL_FRect board)
{
    const float rows[] = { 126, 165.5f, 205, 245 };
    const bool vital = index < 2, editable = modern_charedit_editable();
    const float cx = vital ? 446.75f : index < 6 ? 207 : 350, cy = vital ? 153.3f + 70.4f * index : rows[(index - 2) % 4];
    const float less = vital ? 419.6f : cx - 28, more = vital ? 474.6f : cx + 28;
    const char *name, *description;
    char number[32];
    int value;
    sheet_item(obj, 0, index, &name, &description, &value);
    snprintf(number, sizeof(number), "%d", value);
    if (vital) sheet_piece(index ? HERO_FATIGUE : HERO_LIFE, sheet_at(board, 409, cy - 28, 78, 56));
    else {
        const float wider = text_scale > 100 ? 7 : 0; /* enlarged letters need it on a narrow screen */
        const SDL_FRect plate = sheet_at(board, cx - 86.5f - wider, cy - 14.5f - wider * .3f, 44 + wider, 29 + wider * .6f);
        const char* label = stat_short_name(sheet_stats[index]);
        sheet_piece(HERO_PLATE, plate);
        sheet_word(3, label && *label ? game_text(label) : name, sheet_at(board, cx - 82.5f - wider * .85f, cy - 11 - wider * .15f, 36 + wider * .7f, 22 + wider * .3f), .5f, GAME_TEXT);
        sheet_piece(HERO_OVAL, sheet_at(board, cx - 36, cy - 17, 72, 34));
    }
    /* The controller's frame goes round this, clear of the brass. */
    const SDL_FRect area = vital ? sheet_at(board, 405, cy - 31, 84, 62) : sheet_at(board, cx - 95.5f, cy - 19.5f, 134.5f, 39);
    sheet_region(area, 690 + index);
    sheet_hover_detail(area, 0, index, -1);
    sheet_word(2, number, sheet_at(board, cx - 17.5f, cy - 10.5f, 35, 21), .5f, vital ? GAME_CHOSEN : sheet_stat_color(obj, sheet_stats[index]));
    sheet_round_key(board, HERO_LESS, less, cy, 9.2f, 19, 19, 620 + index * 2, editable);
    sheet_round_key(board, HERO_MORE, more, cy, 9.2f, 19, 19, 621 + index * 2, editable && stat_level_get(obj, STAT_UNSPENT_POINTS) > 0);
}

static void sheet_pair(const char* label, int value, SDL_FRect r)
{
    char number[32];
    snprintf(number, sizeof(number), "%d", value);
    const float width = fminf(r.w * .45f, button_text_bounds(1, number).w + 1);
    sheet_word(0, label, (SDL_FRect) { r.x, r.y, r.w - width - 8, r.h }, 0, GAME_TEXT);
    sheet_word(1, number, (SDL_FRect) { r.x + r.w - width, r.y, width, r.h }, 1, GAME_GOLD);
}

static void sheet_table(int64_t obj, SDL_FRect board)
{
    const int stats[] = { STAT_CARRY_WEIGHT, STAT_DAMAGE_BONUS, STAT_AC_ADJUSTMENT, STAT_SPEED,
        STAT_HEAL_RATE, STAT_POISON_RECOVERY, STAT_REACTION_MODIFIER, STAT_MAX_FOLLOWERS };
    const int resist[] = { RESISTANCE_TYPE_NORMAL, RESISTANCE_TYPE_MAGIC, RESISTANCE_TYPE_FIRE,
        RESISTANCE_TYPE_POISON, RESISTANCE_TYPE_ELECTRICAL };
    sheet_piece(HERO_TABLE, sheet_at(board, 18.5f, 277, 466, 113));
    sheet_word(2, character_text(7), sheet_at(board, 46, 285, 255, 18), .5f, GAME_TEXT);
    sheet_word(2, character_text(8), sheet_at(board, 315, 285, 138, 18), .5f, GAME_TEXT);
    /* What each of them means is told under the pointer, in places as wide as on the former sheet. */
    sheet_hover_detail(sheet_at(board, 42, 283, 259, 20), SHEET_DERIVED_HELP, 117, -1);
    sheet_hover_detail(sheet_at(board, 315, 283, 138, 20), SHEET_DERIVED_HELP, 126, -1);
    for (int i = 0; i < 8; i++) sheet_hover_detail(sheet_at(board, i < 4 ? 42 : 168, 307.4f + i % 4 * 17.8f, i < 4 ? 120 : 136, 17.8f), SHEET_DERIVED_HELP, 118 + i, -1);
    for (int i = 0; i < 5; i++) sheet_hover_detail(sheet_at(board, 320, 305.5f + i * 15.6f, 131, 15.6f), SHEET_DERIVED_HELP, 127 + i, -1);
    const float more = text_scale > 100 ? 1 : 0; /* enlarged letters go as near to the brass as they may */
    for (int i = 0; i < 8; i++)
        sheet_pair(game_text(stat_name(stats[i])), stat_level_get(obj, stats[i]), sheet_at(board, i < 4 ? 46 : 170 - 2 * more, 307.8f + i % 4 * 17.8f, i < 4 ? 113 + 3 * more : 131 + 5 * more, 17));
    for (int i = 0; i < 5; i++) sheet_pair(character_text(12 + i), object_get_resistance(obj, resist[i], true), sheet_at(board, 320, 305.5f + i * 15.6f, 130, 15.6f));
}

/* ---- the panel of skills, technology, magick and schemes ---- */

/* The wheels behind a tube. They turn when the skill changes, and slowly under the pointer or in the controller's focus. */
typedef struct SheetWorks {
    float phase, speed, shown;
} SheetWorks;

static SheetWorks sheet_works[4];

static void sheet_works_step(int64_t obj, const int ranks[4], int turning)
{
    static int64_t whose;
    static int group = -1;
    static Uint64 last;
    const Uint64 now = SDL_GetTicks();
    const float dt = now - last < 100 ? (now - last) / 1000.f : .1f;
    const bool fresh = whose != obj || group != sheet_page || now - last > 500;
    last = now;
    whose = obj;
    group = sheet_page;
    for (int i = 0; i < 4; i++) {
        SheetWorks* w = &sheet_works[i];
        const float way = ranks[i] - w->shown, wanted = i == turning ? .018f : 0;
        if (fresh) {
            w->shown = ranks[i];
            w->speed = wanted;
            continue;
        }
        if (fabsf(way) > .5f && fabsf(w->speed) < 1) w->speed = way > 0 ? 1.5f : -1.5f;
        w->shown = fabsf(way) < .02f ? ranks[i] : w->shown + way * fminf(1, dt * 5);
        w->speed += (wanted - w->speed) * fminf(1, dt * (fabsf(w->speed) > .1f ? 1.5f : 3));
        w->phase += w->speed * dt;
        w->phase -= floorf(w->phase);
    }
}

static void sheet_wheels(SDL_FRect works, int row)
{
    if (aptitude_rooted()) return;
    const GamePiece *p = &game_hero[HERO_WHEELS0 + row], *whole = &game_hero[HERO_WORKS0 + row];
    const int turn = (int)(sheet_works[row].phase * HERO_TURNS) % HERO_TURNS;
    const float k = works.w / whole->w, rim = 5.09f; /* the brass around the works, in pixels of the picture */
    SDL_FRect src = { p->x + turn * (HERO_WHEEL_WIDTH + 2 * HERO_WHEEL_EDGE) + HERO_WHEEL_EDGE, p->y + HERO_WHEEL_EDGE, HERO_WHEEL_WIDTH, HERO_WHEEL_HEIGHT };
    SDL_FRect dst = { works.x + (rim + hero_wheels[row]) * k, works.y + rim * k, src.w * k, src.h * k };
    SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst);
}

/* Twenty ranks. Each point spent normally gives four. */
static void sheet_tube(SDL_FRect r, float rank)
{
    const GamePiece* p = &game_hero[HERO_LIQUID];
    const float part = SDL_clamp(rank, 0, 20) / 20;
    r = menu_pixels(r.x, r.y, r.x + r.w, r.y + r.h);
    if (part > 0) {
        SDL_FRect src = { p->x, p->y, p->w * part, p->h }, dst = { r.x, r.y, r.w * part, r.h };
        SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst);
        fill((SDL_FRect) { dst.x + dst.w - 1 / density, r.y + r.h * .1f, 1 / density, r.h * .8f }, (SDL_Color) { 255, 205, 180, 110 });
    }
    sheet_piece(HERO_TUBE, r);
}

/* The dark ground of a skill's words. A long one needs more of it, so that the wheels do not show through. */
static void sheet_works_shade(SDL_FRect r, float left, float right)
{
    const GamePiece* p = &game_hero[HERO_SHADE];
    const float unit = r.w / 214, name = 79.1f, count = 54.8f; /* what the picture shades on each side */
    left = fmaxf(name * unit, left);
    right = fmaxf(count * unit, right);
    SDL_FRect src = { p->x, p->y, p->w * name / 214, p->h }, dst = { r.x, r.y, left, r.h };
    SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst);
    if (left > name * unit) SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst); /* it lies on the wheels */
    src = (SDL_FRect) { p->x + p->w * (1 - count / 214), p->y, p->w * count / 214, p->h };
    dst = (SDL_FRect) { r.x + r.w - right, r.y, right, r.h };
    SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst);
    if (right > count * unit) SDL_RenderTexture(renderer, game_hero_sheet, &src, &dst);
}

static void sheet_skills_works(int64_t obj, SDL_FRect board)
{
    const float groups[] = { 540.3f, 595.3f, 649, 702 };
    const SheetDetail shown = sheet_footer_detail();
    const bool editable = modern_charedit_editable();
    SkillProgress progress[4];
    int ranks[4], lit = shown.category == 1 && shown.index / 4 == sheet_page ? shown.index % 4 : -1, turning = -1;
    for (int i = 0; i < 4; i++) {
        const SDL_FRect face = sheet_at(board, groups[i] - 15.6f, 80, 31.2f, 31.2f), area = sheet_at(board, groups[i] - 17, 79.6f, 34, 32);
        sheet_key(HERO_COMBAT + i, face, area, 684 + i, sheet_page == i, true);
        sheet_hint_at(area, character_text(135 + i), HINT_OVER);
        progress[i] = sheet_progress(obj, sheet_page * 4 + i);
        ranks[i] = SDL_clamp(progress[i].rank, 0, 20);
        if (pad_focus_shown() ? pad_focus_on(660 + i) : inside(sheet_at(board, 515, 126 + 66.1f * i, 214, 57.5f), mouse_x, mouse_y)) turning = i;
    }
    sheet_works_step(obj, ranks, turning);
    const float raised = text_scale > 100 ? .6f : 0; /* enlarged letters stand off the tube */
    for (int row = 0; row < 4; row++) {
        const int index = sheet_page * 4 + row, skill = sheet_skills[index];
        const float y = 126 + 66.1f * row;
        const char *label, *description;
        char caption[512];
        int value;
        sheet_item(obj, 1, index, &label, &description, &value);
        const int training = index < 12 ? basic_skill_training_get(obj, skill) : tech_skill_training_get(obj, skill);
        const SDL_FRect works = sheet_at(board, 512.8f, y - 2.2f, 218.4f, 61.9f), r = sheet_at(board, 515, y, 214, 57.5f);
        const bool active = gamepad.active && sheet_detail_category == 1 && sheet_detail_index == index;
        sheet_region(r, 660 + row);
        sheet_hover_detail(r, 1, index, -1);
        sheet_piece(HERO_WORKS0 + row, works);
        sheet_wheels(works, row);
        if (row == lit || active || inside(r, mouse_x, mouse_y)) sheet_piece_light(HERO_LIGHT, r, 255);
        snprintf(caption, sizeof(caption), "%s%s%s", label, training ? " · " : "", training ? game_text(training_name(training)) : "");
        const SDL_FRect name = sheet_at(board, 522.3f, y + 1.8f - raised, progress[row].required ? 119 : 163, 18);
        sheet_works_shade(r, (name.x - r.x + fminf(name.w, button_text_bounds(2, caption).w)) * 1.55f, progress[row].required ? 105 * board.w / 800 : 0);
        sheet_word(2, caption, name, 0, active || row == lit ? GAME_NAME : GAME_TEXT);
        if (progress[row].required) sheet_need(obj, progress[row].stat, progress[row].required, sheet_at(board, 641.5f, y + 2 - raised, 45, 18), 1);
        snprintf(caption, sizeof(caption), "%d / 5", value);
        sheet_word(0, caption, sheet_at(board, 687.5f, y + 2 - raised, text_scale > 100 ? 35.5f : 33.5f, 18), 1, GAME_TEXT);
        sheet_tube(sheet_at(board, 561.4f, y + 27, 121.8f, 21), sheet_works[row].shown);
        sheet_round_key(board, HERO_LARGE_LESS, 535, y + 35, 14.4f, 29, 30, 600 + row * 2, editable);
        sheet_round_key(board, HERO_LARGE_MORE, 710, y + 35, 14.4f, 29, 30, 601 + row * 2,
            editable && progress[row].required && stat_level_get(obj, STAT_UNSPENT_POINTS) > 0);
    }
}

/* One degree of a discipline, or one spell of a college. */
static void sheet_degree_row(int64_t obj, int i, bool learned, SDL_FRect r, float unit)
{
    const bool tech = sheet_category == 2, chosen = gamepad.active && sheet_detail_category == sheet_category && sheet_degree == i;
    const char* title = game_text(tech ? schematic_ui_learned_schematic_product_name(sheet_selected, i + 1) : spell_name(sheet_selected * 5 + i));
    const SDL_Color color = learned ? GAME_NAME : GAME_TEXT;
    const float indent = tech ? 35 : 41;
    SDL_FRect words = { r.x + indent * unit, r.y + 1.5f * unit, r.w - (indent + 2) * unit, r.h - 3 * unit };
    sheet_region(r, 676 + i);
    sheet_hover_detail(r, sheet_category, sheet_selected, i);
    if (chosen || inside(r, mouse_x, mouse_y)) game_row_light(r);
    if (tech) {
        /* The parts of the schematic are named under it where two lines have room. */
        const bool components = r.h >= 2 * text_size() + 6;
        const float need = 46 * unit;
        char rank[12];
        snprintf(rank, sizeof(rank), "%d", i + 1);
        sheet_word(2, rank, (SDL_FRect) { r.x + 3 * unit, r.y, 28 * unit, r.h }, .5f, color);
        if (components) {
            char first[2048] = { 0 }, second[2048] = { 0 }, items[8192];
            schematic_ui_learned_schematic_component_names(sheet_selected, i + 1, first, second);
            snprintf(items, sizeof(items), "%s + %s", game_text(first), game_text(second));
            words.h /= 2;
            button_label(0, items, (SDL_FRect) { words.x, words.y + words.h, words.w, words.h }, false, MENU_IVORY);
        }
        words.w -= need;
        sheet_need(obj, STAT_INTELLIGENCE, tech_degree_min_intelligence_get(i + 1), (SDL_FRect) { words.x + words.w + unit, words.y, need - 2.5f * unit, words.h }, 1);
    } else {
        const int spell = sheet_selected * 5 + i;
        const int stats[] = { STAT_WILLPOWER, STAT_INTELLIGENCE, STAT_LEVEL };
        const int minimum[] = { spell_min_willpower(spell), spell_min_intelligence(spell), spell_min_level(spell) };
        const SDL_FRect sign = { r.x + 4 * unit, r.y + r.h / 2 - 15 * unit - 2, 30 * unit + 4, 30 * unit + 4 };
        float x = words.x;
        work_piece(FITTING_SIGN, sign);
        draw_art(spell_icon(spell), work_inset(sign, 2, 2), true);
        words.h /= 2;
        for (int j = 0; j < 3; j++) {
            if (minimum[j] <= 0) continue;
            sheet_need(obj, stats[j], minimum[j], (SDL_FRect) { x, words.y + words.h, 56 * unit, words.h }, 0);
            x += 58 * unit;
        }
    }
    sheet_word(2, title, words, 0, color);
}

static void sheet_colleges(int64_t obj, SDL_FRect board)
{
    const bool tech = sheet_category == 2, editable = modern_charedit_editable();
    const int count = tech ? 8 : 16, rows = tech ? 7 : 5;
    const float unit = board.w / 800;
    const char *label, *description;
    char caption[512];
    int value;
    for (int i = 0; i < count; i++) {
        const float cx = tech ? 527.6f + 26.75f * i : 521.9f + 26.5f * (i % 8) + i / 8 * 13.25f;
        const float cy = tech ? 85.5f + i % 2 * 22.5f : 88.75f + i / 8 * 25.5f, radius = tech ? 16.5f : 12.5f, side = tech ? 30 : 23;
        const SDL_FRect seat = sheet_at(board, cx - radius, cy - radius, 2 * radius, 2 * radius), sign = sheet_at(board, cx - side / 2, cy - side / 2, side, side);
        const int art = tech ? 306 + i : spell_college_small_icon(i);
        const bool chosen = sheet_selected == i, under = inside(sign, mouse_x, mouse_y);
        sheet_hover_detail(sign, sheet_category, i, -1);
        sheet_piece(tech ? HERO_SEAT : HERO_SMALL_SEAT, seat);
        draw_art(art, sign, true);
        if (under && pressed_action == 660 + i) ellipse(sign.x + sign.w / 2, sign.y + sign.h / 2, sign.w / 2, sign.h / 2, (SDL_Color) { 0, 0, 0, 85 });
        else if (under && !pad_focus_shown()) ellipse(sign.x + sign.w / 2, sign.y + sign.h / 2, sign.w / 2, sign.h / 2, (SDL_Color) { 255, 215, 100, 50 });
        if (chosen) sheet_piece(HERO_RING, work_inset(seat, -seat.w * .1f, -seat.h * .1f));
        game_control(sign, 660 + i, true);
        sheet_hint_over(sign, tech ? i % 2 * 22.5f * unit : i / 8 * 25.5f * unit, game_text(tech ? tech_discipline_name_get(i) : spell_college_name(i)));
    }
    sheet_item(obj, sheet_category, sheet_selected, &label, &description, &value);
    snprintf(caption, sizeof(caption), "%s  %d / %d", label, value, rows);
    const float higher = text_scale > 100 ? 3.5f : 0;
    const SDL_FRect name = sheet_at(board, 538.9f, 130 - higher, 164.7f, 27 + higher * 1.2f);
    sheet_hover_detail(sheet_at(board, 509, 130, 224.5f, 27), sheet_category, sheet_selected, -1);
    game_piece(PIECE_WELL, name);
    sheet_word(2, caption, work_inset(name, 7.5f, 4 + higher * .8f), .5f, GAME_NAME);
    sheet_round_key(board, HERO_LARGE_LESS, 523.5f, 143.5f, 13.2f, 27, 27, 640, editable && value > 0);
    sheet_round_key(board, HERO_LARGE_MORE, 719, 143.5f, 13.2f, 27, 27, 641, editable && stat_level_get(obj, STAT_UNSPENT_POINTS) > 0 && value < rows);

    const SDL_FRect field = sheet_at(board, 508.7f, 159.7f, 225.1f, 225);
    const SDL_FRect inner = work_inset(field, 3.4f, 3.4f);
    const float height = inner.h / rows;
    game_piece(PIECE_CARD, field);
    for (int i = 0; i < rows; i++) sheet_degree_row(obj, i, i < value, (SDL_FRect) { inner.x, inner.y + i * height, inner.w, height }, unit);
    for (int i = 1; i < rows; i++) game_seam((SDL_FRect) { inner.x + 6, inner.y + i * height - 1, inner.w - 12, 2 });
}

static void sheet_scheme_list(int64_t obj, SDL_FRect board)
{
    if (sheet_scheme_object != obj) sheet_scheme_focus();
    sheet_hover_detail(sheet_at(board, 510, 70, 220, 310), 4, 0, -1);
    const int count = modern_charedit_scheme_count(), pages = SDL_max(1, (count + 7) / 8), current = auto_level_scheme_get(obj);
    const char* name = auto_level_scheme_name(current);
    const bool editable = modern_charedit_scheme_editable();
    const SDL_FRect title = sheet_at(board, 523, 73, 196.5f, 31), field = sheet_at(board, 508.7f, 110, 225.1f, 227), inner = work_inset(field, 3.4f, 3.4f);
    const SDL_FRect previous = sheet_at(board, 509, 341.5f, 37, 29), next = sheet_at(board, 696.5f, 341.5f, 37, 29);
    if (sheet_scheme_page >= pages) sheet_scheme_page = pages - 1;
    game_piece(PIECE_WELL, title);
    sheet_word(1, name ? game_text(name) : "", work_inset(title, 10, 7), .5f, GAME_NAME);
    game_piece(PIECE_CARD, field);
    for (int row = 0; row < 8 && sheet_scheme_page * 8 + row < count; row++) {
        const int id = modern_charedit_scheme_id(sheet_scheme_page * 8 + row);
        const SDL_FRect r = { inner.x, inner.y + row * inner.h / 8, inner.w, inner.h / 8 };
        if (editable) sheet_region(r, 660 + row);
        const bool lit = id == current || (editable && inside(r, mouse_x, mouse_y));
        if (lit) game_row_light(r);
        button_label(BUTTON_FONT, game_text(auto_level_scheme_name(id)), work_inset(r, 9, 2), true, lit ? GAME_CHOSEN : GAME_TEXT);
        if (row) game_seam((SDL_FRect) { r.x + 6, r.y - 1, r.w - 12, 2 });
    }
    work_turn(previous, 655, false, sheet_scheme_page > 0);
    work_turn(next, 656, true, sheet_scheme_page + 1 < pages);
    /* On bare steel the number is hard to read. */
    const float high = text_scale > 100 ? 30 : 22;
    game_piece(PIECE_WELL, sheet_at(board, 621.25f - 33, 356 - high / 2, 66, high));
    work_page(previous, next, sheet_scheme_page + 1, pages);
}

static void sheet_panel(int64_t obj, SDL_FRect board)
{
    const float tabs[] = { 547.5f, 615.5f, 683.7f };
    for (int i = 0; i < 3; i++) {
        const SDL_FRect face = sheet_at(board, tabs[i] - 24.6f, 6.1f, 49.2f, 49.2f);
        sheet_key(HERO_SKILLS + i, face, face, 651 + i, sheet_category == i + 1, true);
        sheet_hint_at(face, character_text(132 + i), HINT_UNDER);
    }
    const SDL_FRect schemes = sheet_at(board, 753, 20, 34, 34);
    sheet_key(HERO_SCHEMES, schemes, schemes, 654, false, true);
    if (sheet_category == 4) sheet_piece(HERO_SQUARE, work_inset(schemes, -schemes.w * .1f, -schemes.h * .1f));
    sheet_hint_at(schemes, character_text(140), HINT_OVER_RIGHT);
    sheet_piece(HERO_PANEL, sheet_at(board, 503, 63, 236.5f, 326));
    /* The screws of the steel, where nothing stands over them or next to them. */
    for (int i = sheet_category == 1 || sheet_category == 4 ? 0 : 4; i < (sheet_category == 1 ? 2 : 4); i++)
        sheet_piece(HERO_SCREW, sheet_at(board, i % 2 ? 725.5f : 507, i / 2 ? 375.5f : 67, 10, 10));
    if (sheet_category == 1) sheet_skills_works(obj, board);
    else if (sheet_category == 4) sheet_scheme_list(obj, board);
    else sheet_colleges(obj, board);
}

/* ---- the field that describes what is chosen, and the way out ---- */

static int sheet_rows_seen;

/* The description goes on by three rows, or by as many as the note of a lesson leaves in sight. */
static int description_step(void)
{
    return pad_sheet() && game_hero_sheet ? SDL_clamp(sheet_rows_seen, 1, 3) : 3;
}

/* Where the words of the field begin if a lesson or a message takes a part of it, and how many rows then fit:
 * they go up to the brass and stand a little closer, by an eighth of a line at most. One stays in any case. */
static float sheet_words_edge(void) { return fmaxf(0, 10 - text_line_height() * .26f); }
static int sheet_words_rows(float room)
{
    const int most = SDL_max(1, (int)((SHEET_FIELD - 28) / text_line_height()));
    return SDL_clamp((int)((room - sheet_words_edge()) / (text_line_height() * .88f)), 1, most);
}

/* room: how much of the field is left over the note of a lesson, and over a message that lies on the note.
 * beside: the lower arrow would be under the note, so that the arrows stand side by side. */
static void sheet_words(const char* text, SDL_FRect r, bool heading, float room, bool beside)
{
    const float line = text_line_height(), edge = room < r.h ? sheet_words_edge() : 14;
    const int seen = room < r.h ? sheet_words_rows(room) : SDL_max(1, (int)((r.h - 28) / line));
    const float foot = room - line * .86f - 3; /* where the last row begins, so that its tails stay clear of what is under it */
    const float pitch = room < r.h && seen > 1 ? fminf(line, (foot - edge) / (seen - 1)) : line;
    const float top = room < r.h ? SDL_clamp(foot - (seen - 1) * pitch, edge - 1.5f, 14) : edge, wide = r.w - (beside ? 107 : 67);
    const SDL_FRect up = { r.x + r.w - (beside ? 84 : 44), r.y + 12, 36, 46 }, down = { r.x + r.w - 44, beside ? up.y : r.y + r.h - 58, 36, 46 };
    const int rows = menu_paragraph(text, (SDL_FRect) { 0, 0, wide, 0 }, 0, GOLD);
    sheet_rows_seen = seen;
    description_max = SDL_max(0, rows - seen);
    description_scroll = SDL_min(description_scroll, description_max);
    /* The name of the thing stands out from what is said of it. */
    for (int i = 0; i < seen; i++)
        menu_paragraph(text, (SDL_FRect) { r.x + 12, r.y + top + i * pitch, wide, line }, description_scroll + i, heading && description_scroll + i == 0 ? GAME_NAME : GOLD);
    menu_button(up, 540, "^", description_scroll > 0);
    menu_button(down, 541, "v", description_scroll < description_max);
}

/* Where a control stood on the former sheet, 1200 x 600 units over its description. The direction
 * pad goes by these places, so that from each control it leads to the same one as ever. */
static SDL_FRect sheet_former_place(int action, SDL_FRect now)
{
    const SDL_FRect board = { 0, 0, 1200, 600 }, box = sheet_box();
    const float groups[] = { 540, 594.5f, 648.5f, 702 }, tabs[] = { 547.25f, 615.25f, 684 };
    const float k = 1.5f * 818 / box.w, edge = 9 * box.w / 818;
    const bool tech = sheet_category == 2;
    const int row = action - (action < 676 ? 660 : action < 684 ? 676 : action < 690 ? 684 : action < 692 ? 690 : 692);
    if (action >= 692 && action < 700) return sheet_at(board, row < 4 ? 119 : 261, 109 + 40 * (row % 4), 125, 35);
    if (action >= 690 && action < 692) return sheet_at(board, 409, 136 + 70 * row, 76, 35);
    if (action >= 684 && action < 688) return sheet_centered(board, groups[row], 95.5f, 32, 32);
    if (action >= 676 && action < 683) return sheet_at(board, 510, 159 + row * (tech ? 33 : 45), 220, tech ? 31 : 43);
    if (action >= 660 && action < 676) {
        if (sheet_category == 1) return sheet_at(board, 515, 126 + 66 * row, 213, 56);
        if (sheet_category == 4) return sheet_at(board, 518, 123 + 27 * row, 209, 27);
        if (tech) return sheet_centered(board, 503 + tech_center[row % 8], row % 2 ? 106.75f : 84.5f, 30, 30);
        return sheet_centered(board, 503 + college_center[row], row < 8 ? 88.75f : 114.25f, 23, 23);
    }
    switch (action) {
    case 651:
    case 652:
    case 653: return sheet_centered(board, tabs[action - 651], action == 653 ? 31.25f : 30.5f, 39, 39);
    case 654: return sheet_at(board, 754, 21, 32, 32);
    case 640:
    case 641: return sheet_at(board, 517, 130, 209, 24); /* both of them are one stop */
    case 655: return sheet_at(board, 519, 344, 37, 29);
    case 656: return sheet_at(board, 689, 344, 37, 29);
    case 540: return (SDL_FRect) { 937, 622, 36, 46 };
    case 541: return (SDL_FRect) { 937, 704, 36, 46 };
    case 501: return (SDL_FRect) { 999, 628, SHEET_BUTTON, 54 };
    case 720: return (SDL_FRect) { 999, 659, SHEET_BUTTON, 54 };
    case 500: return (SDL_FRect) { 999, 690, SHEET_BUTTON, 54 };
    }
    return (SDL_FRect) { (now.x - box.x - edge) * k, (now.y - box.y - edge) * k, now.w * k, now.h * k };
}

static void draw_sheet_window(int64_t obj, bool playing)
{
    const SDL_FRect box = sheet_box();
    const float s = box.w / 818;
    const SDL_FRect board = { box.x + 9 * s, box.y + 9 * s, 800 * s, 400 * s };
    const SDL_FRect field = { box.x + 30, box.y + box.h - 23 - SHEET_FIELD, box.w - 60 - SHEET_BUTTON - 8, SHEET_FIELD };
    if (playing) work_backdrop();
    else inventory_hover_rect = (SDL_FRect) { 0 }; /* as in work_backdrop() */
    drawing_game_window = true;
    sheet_hint_side = HINT_POINTER;
    draw_aptitude_case(obj, box, playing);
    sheet_head(obj, board, playing);
    sheet_dial(obj, board);
    sheet_aptitude(obj, board);
    for (int i = 0; i < 10; i++) sheet_number(obj, i, board);
    sheet_table(obj, board);
    sheet_panel(obj, board);
    const SheetDetail shown = sheet_footer_detail(); /* of what was drawn just now, under the pointer */

    /* A message stands over the window, or under it for a controller, whose tips are over it. The note of a
     * lesson takes that room: then the message lies in the field, over the note, and the words scroll over it. */
    const bool message = *message_text && SDL_GetTicks() - message_time < 12000, below = playing && gamepad.active;
    const bool inside_field = message && (below ? tutorial_note_height > 0 : box.y < 48);
    SDL_FRect notice = { box.x + 9 * s, below ? box.y + box.h + 4 : box.y - 46, 800 * s, 44 };
    const float note = playing && tutorial_note_height > 0 ? canvas_h - work_lesson_footer(tutorial_note_height) - tutorial_note_height : canvas_h;
    const float under = fmaxf(0, field.y + field.h - note);
    float room = field.h - under;
    if (inside_field) {
        /* As high as its one line of words asks for. A long one may have the height it has elsewhere, but takes no row away. */
        const float wide = field.w - (under > 12 ? 101 : 61);
        const float low = fminf(field.y + field.h - 8, note - 3), one = fminf(44, text_line_height() * .6f + 14);
        const float spare = low - field.y - sheet_words_edge() - sheet_words_rows(low - one - field.y) * text_line_height() * .88f - .1f;
        const float high = text_measure(1, message_text) > wide - 32 ? SDL_clamp(spare, one, 44) : one;
        notice = (SDL_FRect) { field.x + 8, low - high, wide, high };
        room = notice.y - field.y;
    }

    sheet_piece(HERO_WORDS, field);
    const bool derived = shown.category == SHEET_DERIVED_HELP;
    if (sheet_category == 4 && shown.category != 0 && !derived) {
        const char* scheme = auto_level_scheme_name(auto_level_scheme_get(obj));
        description_scroll = description_max = 0;
        /* The two names stand closer where there is less room, and side by side where there is the least. */
        const bool close = room < 112, one = room < 76;
        const char* title = character_text(140);
        const float aside = one ? text_measure(2, title) + 20 : 0;
        button_label(2, title, (SDL_FRect) { field.x + 12, field.y + (one ? 8 : close ? 10 : 17), field.w - 24, one ? room - 9 : close ? 33 : 40 }, false, GAME_NAME);
        button_label(1, scheme ? game_text(scheme) : "", (SDL_FRect) { field.x + 12 + aside, field.y + (one ? 8 : close ? 45 : 60), field.w - 24 - aside, one ? room - 9 : close ? 32 : 52 }, false, GAME_TEXT);
    } else {
        char detail[8192];
        if (derived) SDL_strlcpy(detail, game_text(modern_charedit_text(shown.index)), sizeof(detail));
        else sheet_detail_text(obj, shown, detail, sizeof(detail));
        sheet_words(detail, field, shown.category != 0 && !derived, room, under > 12);
    }
    SDL_FRect leave = { box.x + box.w - 30 - SHEET_BUTTON, field.y + field.h - 54, SHEET_BUTTON, 54 };
    /* The note of a lesson would lie on the button: it stands higher then. */
    if (playing && tutorial_note_height > 0 && leave.y + leave.h > canvas_h - tutorial_note_height - 13) leave.y = field.y;
    if (!playing) menu_button((SDL_FRect) { leave.x, leave.y - 62, leave.w, leave.h }, 501, menu_text(7002), true);
    menu_button(leave, playing ? 720 : 500, menu_text(playing ? 260 : 7003), true);

    draw_aptitude_end();
    /* While a hero is made the controller's tips stand under the window, in the game over it. */
    sheet_tips_place(box, playing);
    if (message) {
        hud_slip(notice);
        button_label(1, message_text, work_inset(notice, 16, 4), true, GAME_NAME);
    }
}
