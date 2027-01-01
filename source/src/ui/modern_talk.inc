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
    for (int side = -1; side <= 1; side += 2)
        world_piece(PANEL_TALK_STRAP, (SDL_FRect) { panel.x + panel.w * (.5f + .34f * side) - 10.8f, panel.y - 29.3f, 21.6f, 45 });
}

/* Arrows stand on the wood, so the glass ends before them. */
static void talk_words(SDL_FRect board, SDL_FRect view, int portrait, bool arrows)
{
    talk_piece(PANEL_TALK_WORDS, board);
    talk_piece(PANEL_TALK_GLASS, (SDL_FRect) { view.x - 5, view.y - 6, arrows ? view.w + 12 : 414, view.h + 12 });
    /* Beside the steel corner and clear of the glass. */
    world_piece(PANEL_EYE, (SDL_FRect) { view.x + 1, view.y - 62.5f, 42, 50.8f });
    portrait_laid(portrait, (SDL_FRect) { view.x + 3.1f, view.y - 60.4f, 37.9f, 46.7f }, true);
}

/* The plate of an arrow stands clear of the steel corners. What answers is the former place and
 * the plate. With nothing to show it is dim and does not answer. */
static void talk_arrow(SDL_FRect r, int action, bool active)
{
    bool up = action == 820 || action == 822, answers = action < 822;
    SDL_FRect face = answers ? (SDL_FRect) { r.x - 4, up ? r.y + 10 : r.y + r.h - 48, 30, 38 }
                             : (SDL_FRect) { r.x + 1, up ? r.y + 2 : r.y + r.h - 39.5f, 28, 35.5f };
    SDL_FRect zone = { fminf(r.x, face.x), fminf(r.y, face.y), 0, 0 };
    zone.w = fmaxf(r.x + r.w, face.x + face.w) - zone.x;
    zone.h = fmaxf(r.y + r.h, face.y + face.h) - zone.y;
    int count = button_count;
    world_button(up ? PANEL_TALK_UP : PANEL_TALK_DOWN, face, zone, action, active, 255);
    if (!active) button_count = count;
}
