/* The spells on their walnut case. Included by modern_combat.inc after the lists it
 * shows; modern_work_windows.inc has the case, the rows and the tips. */
typedef struct SpellPlaces {
    SDL_FRect box, name, tray, label, kept, dock, tips, previous, next, cancel;
} SpellPlaces;

/* The window keeps its size on every page, so that no control moves under the pointer. */
static SpellPlaces spell_places(void)
{
    SpellPlaces p;
    p.box = work_box(868, 760);
    /* The largest letters keep clear of the brass with an accent on a capital too. */
    float x = p.box.x, y = p.box.y, accent = text_scale > 125 ? 2 : 0;
    p.name = (SDL_FRect) { x + 440, y + 22, 398, 40 };
    p.tray = (SDL_FRect) { x + 33, y + 82, 802, 381 };
    p.label = (SDL_FRect) { x + 32, y + 463, 804, 42 + accent };
    p.kept = (SDL_FRect) { x + 29, y + 505 + accent, 810, 67 };
    p.dock = (SDL_FRect) { x + 137, y + 586, 600, 48 };
    p.tips = (SDL_FRect) { x + 32, y + 637, 804, 40 };
    p.previous = (SDL_FRect) { x + 29, y + 679, 48, 48 };
    p.next = (SDL_FRect) { x + 165, y + 679, 48, 48 };
    /* As wide as the former one: from the maintained spells the way down leads to the pages as before. */
    p.cancel = (SDL_FRect) { x + 634, y + 679, 205, 48 };
    return p;
}

static SDL_FRect spell_row(const SpellPlaces* p, int i)
{
    float height = (p->tray.h - 6) / 5;
    return (SDL_FRect) { p->tray.x + (i & 1) * p->tray.w / 2, p->tray.y + 3 + i / 2 * height, p->tray.w / 2, height };
}

static SDL_FRect spell_kept(const SpellPlaces* p, int i)
{
    float width = (p->kept.w - 15) / 10;
    return (SDL_FRect) { p->kept.x + 7.5f + i * width + 2.5f, p->kept.y + 10, width - 5, p->kept.h - 20 };
}

static void draw_spell_sign(int spell, SDL_FRect rect, bool available)
{
    draw_art(spell_icon(spell), rect, true);
    if (!available) fill(rect, (SDL_Color) { 12, 9, 6, 130 });
}

static void draw_spell_window(int64_t actor, bool ready, bool ap)
{
    SpellPlaces p = spell_places();
    int font = 2;
    const char* kept = NULL;
    work_backdrop();
    drawing_game_window = true;
    game_case(p.box);
    work_title(p.box, game_text(modern_intgame_text(1000)));
    const char* name = actor_name(actor);
    float width = fminf(p.name.w, button_text_bounds(1, name).w + 2);
    button_label(1, name, (SDL_FRect) { p.name.x + p.name.w - width, p.name.y, width, p.name.h }, false, GAME_TEXT);

    game_tray(p.tray);
    /* One size for all names of the page: the smaller one when a long name needs it. */
    for (int i = 0; i < selector_spell_count; i++)
        if (button_text_bounds(2, game_text(spell_name(selector_spells[i].spell))).w > p.tray.w / 2 - 86) font = 1;
    /* Two lines of letters, capitals with accents too, stay clear of the brass between the rows. */
    const float clear = 5, inner = (p.tray.h - 6) / 5 - 2 * clear;
    const SDL_FRect small = button_text_bounds(0, "Hg");
    if (button_text_bounds(2, "Ág").h + 1 + small.h > inner) font = 1;
    const SDL_FRect big = button_text_bounds(font, "Hg");
    float accent = big.y - button_text_bounds(font, "Á").y;
    float gap = SDL_clamp(inner - accent - big.h - small.h, 1, fonts[0].size * .5f), high = big.h + gap + small.h;
    for (int i = 0; i < selector_spell_count; i++) {
        SelectorSpell entry = selector_spells[i];
        SDL_FRect r = spell_row(&p, i), sign = { r.x + 15, r.y + (r.h - 50) / 2, 50, 50 }, lit = work_inset(r, 5, 3);
        lit.x += i & 1 ? -1 : 1; /* more room beside the brass than beside the line in the middle */
        char price[1024];
        bool available = selector_spell_price(actor, entry, ready, ap, price, sizeof(price));
        SDL_Color color = work_row(lit, entry.item ? 1540 + i : 1400 + entry.spell, available);
        const char* spell = game_text(spell_name(entry.spell));
        float room = r.w - 83, y = r.y + fmaxf((r.h - high) / 2, clear + accent);
        work_piece(FITTING_SIGN, sign);
        draw_spell_sign(entry.spell, (SDL_FRect) { sign.x + 3, sign.y + 3, 44, 44 }, available);
        if (font == 2) text_draw(2, spell, r.x + 78, y - big.y, color);
        else text_compact(spell, r.x + 78, y - big.y, room, false, color);
        text_compact(price, r.x + 78, y + big.h + gap - small.y, room, false, available ? GAME_GOLD : GAME_BAD);
    }
    if (!selector_spell_count) centered(1, "—", canvas_w / 2, p.tray.y + 20, GAME_QUIET);
    for (int i = 1; i < 5 && selector_spell_count; i++) game_seam((SDL_FRect) { p.tray.x + 11, spell_row(&p, 2 * i).y - 1, p.tray.w - 22, 2 });
    if (selector_spell_count) game_seam((SDL_FRect) { canvas_w / 2 - 1, p.tray.y + 11, 2, p.tray.h - 22 });

    game_piece(PIECE_WELL, p.kept);
    for (int i = 1; i < 10; i++) game_seam((SDL_FRect) { spell_kept(&p, i).x - 3.5f, p.kept.y + 7, 2, p.kept.h - 14 });
    for (int i = 0; i < tactical_maintained_count && i < 10; i++) {
        SDL_FRect r = spell_kept(&p, i);
        const char* spell = game_text(spell_name(tactical_maintained_spells[i]));
        SDL_Color color = work_row(r, 1500 + i, ready);
        draw_spell_sign(tactical_maintained_spells[i], (SDL_FRect) { r.x + 6, r.y + (r.h - 35) / 2, 35, 35 }, ready);
        button_label(3, "×", (SDL_FRect) { r.x + 44, r.y, r.w - 48, r.h }, true, color);
        if (work_hovered(r, 1500 + i)) kept = spell;
    }
    /* The spell under the pointer is named beside the words that are there anyway. */
    char label[1024];
    const char* maintained = tactical_text(TC_MAINTAINED);
    const SDL_FRect line = button_text_bounds(0, "Ág");
    float used = button_text_bounds(0, maintained).w, base = p.label.y + (p.label.h - line.h) / 2 - line.y;
    text_draw(0, maintained, p.label.x, base, GAME_QUIET);
    if (kept) {
        snprintf(label, sizeof(label), ":  %s", kept);
        text_compact(label, p.label.x + used, base, p.label.w - used, false, GAME_CHOSEN);
        if (text_measure(0, label) > p.label.w - used) SDL_strlcpy(button_overflow_hint, kept, sizeof(button_overflow_hint));
    }

    binding_dock = p.dock;
    work_slot_wood = p.tips;
    work_slot_case = p.box;
    work_turn(p.previous, 1110, false, tactical_spell_page > 0);
    work_turn(p.next, 1111, true, tactical_spell_page + 1 < selector_spell_pages);
    work_page(p.previous, p.next, tactical_spell_page + 1, selector_spell_pages);
    menu_button(p.cancel, 840, menu_text(54), true);
    work_tips_place(p.tips, true, p.box);
    if (work_tips.w > 0 && !work_tips_above) {
        float left = p.next.x + p.next.w + 12;
        work_slot_wood = (SDL_FRect) { left, p.next.y - 3, p.cancel.x - 12 - left, p.next.h + 6 };
    }
}
