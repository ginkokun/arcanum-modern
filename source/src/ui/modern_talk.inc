/* The two boards of a conversation on "Wood": what the other one says, and the answers,
 * strapped to the bottom panel. They lie where the former boxes lay and are as large, so
 * every answer, arrow and line stays at its place. tools/world-panels makes the pieces;
 * without them, or on "Transparent", nothing here is drawn. */
static bool talk_look(void) { return world_sheet && !modern_dialogue_transparent(); }

/* These pieces are as fine as the boards of the windows, not as the rest of their sheet. */
static void talk_piece(int piece, SDL_FRect r)
{
    const GamePiece* p = &world_pieces[piece];
    SDL_SetTextureColorMod(world_sheet, 255, 255, 255);
    SDL_SetTextureAlphaMod(world_sheet, 255);
    game_slices(world_sheet, (SDL_FRect) { p->x, p->y, p->w, p->h }, p->ends, p->edge, GAME_BOARD_SCALE, r);
}

static void talk_answers(SDL_FRect board, SDL_FRect view)
{
    talk_piece(PANEL_TALK_ANSWERS, board);
    talk_piece(PANEL_TALK_GLASS, (SDL_FRect) { view.x - 3, view.y - 1, view.w + 8, view.h + 2 });
    if (!hud || hud_hidden) return;
    SDL_FRect panel = bottom_bar_rect(0, 0, BOTTOM_BAR_SOURCE_WIDTH, BOTTOM_BAR_SOURCE_HEIGHT);
    /* Bent over its upper edge, between the collar of a button and the brass let in before the gears. */
    for (int side = -1; side <= 1; side += 2)
        world_piece(PANEL_TALK_STRAP, (SDL_FRect) { panel.x + panel.w * (.5f + .328f * side) - 10.8f, panel.y - 29.3f, 21.6f, 45 });
}

/* Arrows stand on the wood, so the glass ends before them. */
static void talk_words(SDL_FRect board, SDL_FRect view, int portrait, bool arrows)
{
    talk_piece(PANEL_TALK_WORDS, board);
    talk_piece(PANEL_TALK_GLASS, (SDL_FRect) { view.x - 5, view.y - 6, arrows ? view.w + 12 : 414, view.h + 12 });
    /* Wood is seen between its frame and the steel corner, the glass and the name. */
    world_piece(PANEL_EYE, (SDL_FRect) { view.x + 3.5f, view.y - 60.7f, 40.5f, 49 });
    portrait_laid(portrait, (SDL_FRect) { view.x + 5.5f, view.y - 58.7f, 36.5f, 45 }, true);
}

/* The plate of an arrow in the place that answers: on the wood, clear of the steel corners. */
static SDL_FRect talk_plate(SDL_FRect zone, int action)
{
    bool up = action == 820 || action == 822;
    if (action < 822) return (SDL_FRect) { zone.x, zone.y + (up ? 10 : 0), 30, 38 };
    return (SDL_FRect) { zone.x + 1, zone.y + (up ? 2 : 0), 28, 35.5f };
}

/* The former place of an arrow answers, and so does its plate. With nothing to show it is dim
 * and does not answer. */
static void talk_arrow(SDL_FRect r, int action, bool active)
{
    bool up = action == 820 || action == 822, answers = action < 822;
    float high = answers ? 48 : up ? 37.5f : 39.5f;
    SDL_FRect zone = { answers ? r.x - 4 : r.x, up ? r.y : r.y + r.h - high, answers ? 36 : 30, high };
    int count = button_count;
    world_button(up ? PANEL_TALK_UP : PANEL_TALK_DOWN, talk_plate(zone, action), zone, action, active, 255);
    if (!active) button_count = count;
}
