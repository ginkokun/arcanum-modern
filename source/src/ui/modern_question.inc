/* A question over the world, in a small case of the game's windows. The world stands still
 * until it is answered. The first of the two answers changes nothing: the ring is on it from
 * the start, so Enter gives it, and so do Escape and the back button of a controller. */
static struct {
    const char *title, *text, *keep, *act;
    int focus; /* the answer with the ring, 451 or 450 as in confirmation_wait */
} question;

static bool world_question(const char* title, const char* text, const char* keep, const char* act)
{
    question.title = title;
    question.text = text;
    question.keep = keep;
    question.act = act;
    question.focus = 451;
    asking_world = true;
    bool agreed = confirmation_wait();
    asking_world = false;
    pressed_action = -1;
    pad_target_mode = INTGAME_MODE_MAIN; /* who was aiming with a controller gets the pointer back */
    /* The world did not hear that the key was let go which lights up what lies about. */
    if (!SDL_GetKeyboardState(NULL)[SDL_SCANCODE_LALT]) object_highlight_mode_set(false);
    return agreed;
}

static bool question_event(const SDL_Event* event)
{
    switch (event->type) {
    case SDL_EVENT_KEY_DOWN:
        if (event->key.repeat) break;
        switch (event->key.scancode) {
        case SDL_SCANCODE_ESCAPE: pending_action = 451; break;
        case SDL_SCANCODE_RETURN:
        case SDL_SCANCODE_KP_ENTER:
        case SDL_SCANCODE_SPACE: pending_action = question.focus; break;
        case SDL_SCANCODE_LEFT: question.focus = 451; break;
        case SDL_SCANCODE_RIGHT: question.focus = 450; break;
        case SDL_SCANCODE_TAB:
            if (!(event->key.mod & SDL_KMOD_ALT)) question.focus = question.focus == 450 ? 451 : 450;
            break;
        default: break;
        }
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
    case SDL_EVENT_MOUSE_BUTTON_UP: {
        int ww, wh;
        click_captured = event->button.down; /* a key may answer before the release, which is not for the world */
        SDL_GetWindowSize(window, &ww, &wh);
        if (ww <= 0 || wh <= 0 || event->button.button != SDL_BUTTON_LEFT) break;
        int action = hit(event->button.x * canvas_w / ww, event->button.y * canvas_h / wh);
        if (event->button.down) pressed_action = action;
        else {
            if (action >= 0 && action == pressed_action) pending_action = action;
            pressed_action = -1;
        }
        break;
    }
    case SDL_EVENT_KEY_UP:
    case SDL_EVENT_TEXT_INPUT:
    case SDL_EVENT_MOUSE_MOTION:
    case SDL_EVENT_MOUSE_WHEEL: break;
    default: return false;
    }
    return true;
}

/* One ring for all: a controller that lays it on the other answer leaves it there for the
 * keyboard, and takes it over where it stands. Nobody gives another answer than the lit one. */
static void question_ring(void)
{
    if (pad_draw_context != pad_screen()) return;
    if (pad_focus_shown()) {
        if (pad_focus_index >= 0) question.focus = pad_focus_nodes[pad_focus_index].action;
    } else for (int i = 0; i < pad_focus_count; i++)
        if (pad_focus_nodes[i].action == question.focus) pad_focus_index = i;
}

static void draw_world_question(void)
{
    question_ring();
    const float side = 25, top = 23.3f, key = 50, step = 32 * text_scale / 100.0f, line = text_line_height();
    bool pad = gamepad.active && gamepad.enabled && gamepad.device;
    SDL_Color name = game_sheet ? GAME_NAME : GOLD, plain = game_sheet ? GAME_TEXT : GOLD;
    SDL_FRect box = { 0, 0, fminf(583.3f, canvas_w - 24), 0 };
    SDL_FRect r = { 0, 0, box.w - 2 * side, 0 };
    float title = text_paragraph(2, step, question.title, r, 0, name, true) * step;
    float text = menu_paragraph_aligned(question.text, r, 0, plain, true) * line;
    float tips = pad ? game_tips_height() + 12 : 0;
    box.h = top + title + 10 + text + 24 + key + tips + side;
    box.x = (canvas_w - box.w) / 2;
    box.y = (canvas_h - box.h) / 2;
    fill((SDL_FRect) { 0, 0, canvas_w, canvas_h }, (SDL_Color) { 0, 0, 0, 150 });
    /* Nothing that lies under the veil answers or explains itself. */
    button_count = 0;
    button_overflow_hint[0] = 0;
    inventory_hover_rect = (SDL_FRect) { 0 };
    drawing_game_window = game_sheet != NULL;
    hud_panel(box);
    r = (SDL_FRect) { box.x + side, box.y + top, r.w, title + 1 };
    text_paragraph(2, step, question.title, r, 0, name, true);
    r.y += title + 10;
    r.h = text + 1;
    menu_paragraph_aligned(question.text, r, 0, plain, true);
    SDL_FRect keep = { r.x, r.y + text + 24, (r.w - 16) / 2, key }, act = keep;
    act.x += keep.w + 16;
    menu_button(keep, 451, question.keep, true);
    menu_button(act, 450, question.act, true);
    if (pad) {
        SDL_GamepadButton signs[2] = { modern_pad_confirm(&gamepad), modern_pad_back(&gamepad) };
        const char* labels[2] = { tr("Valider", "Confirm"), tr("Retour", "Back") };
        SDL_FRect row = { 0, keep.y + key + 12, 0, game_tips_height() };
        game_tips_letters[0] = game_tips_letters[1] = 1;
        row.x = (canvas_w - pad_tips_line(signs, labels, NULL, 2, row, false)) / 2;
        pad_tips_line(signs, labels, NULL, 2, row, true);
    }
    if (!pad_focus_shown()) pad_draw_focus(question.focus == 450 ? act : keep);
    drawing_game_window = false;
}
