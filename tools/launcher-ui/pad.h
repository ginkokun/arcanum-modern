/* ---- The controller ---- */
/* It works as keys do: the ring goes from key to key, and A presses. SDL reports it only while the
 * window has the focus, and the launcher closes the window before the game starts. */

enum { PAD_FIRST = 400, PAD_NEXT = 120 }; // Milliseconds until a held direction goes on.

/* First along the row, and up or down to the nearest row that has something there. */
static int next_item(int from, int x, int y)
{
    SDL_FRect a = items[from].r;
    float best = 1e9f;
    int found = from;
    for (int i = 0; i < ITEM_COUNT; ++i) {
        if (i == from || !(items[i].is & ENABLED)) continue;
        SDL_FRect b = items[i].r;
        float dx = b.x + b.w / 2 - a.x - a.w / 2, dy = b.y + b.h / 2 - a.y - a.h / 2, ahead = dx * x + dy * y;
        if (ahead <= 1) continue;
        bool aligned = x ? b.y < a.y + a.h && b.y + b.h > a.y : b.x < a.x + a.w && b.x + b.w > a.x;
        float aside = SDL_fabsf(dx * y - dy * x);
        float score = ahead + (aligned && y ? .02f : 3) * aside + (aligned ? 0 : 10000);
        if (score < best) {
            best = score;
            found = i;
        }
    }
    return found;
}

static int open_tab(void) { return view() == FEEDBACK_VIEW ? FEEDBACKS : view() == IMPROVEMENTS_VIEW ? IMPROVEMENTS : NEWS; }

/* The ring is never on a key that cannot be pressed. From a grey Play it goes to what can be done
 * now, and back once Play works again, unless the player has moved it meanwhile. */
static void place_ring(void)
{
    enum { PATIENCE = 1000 };
    if (!pad.shown || !ring_shown || picker_tab) return;
    bool lost = focus_item == NOTHING || (!(items[focus_item].is & ENABLED) && focus_item != SEND);
    Uint64 now = SDL_GetTicks();
    if (lost) {
        pad.waits |= focus_item == PLAY;
        focus_item = pad.waits && items[AGAIN].is ? AGAIN : picker_pending ? LANGUAGE : open_tab();
        pad.moved = now;
    } else if (pad.waits && playable && !(pad.answered && open_questions()) && now - SDL_max(pad.moved, pad.pressed) >= PATIENCE) {
        // While a card still asks, Play would be an answer to it.
        pad.waits = pad.answered = false;
        focus_item = PLAY;
        pad.moved = now;
    }
}

static bool pad_key(SDL_Keycode key)
{
    SDL_Event e = {.key = {.type = SDL_EVENT_KEY_DOWN, .key = key}};
    return picker_event(&e);
}

static void pad_go(int x, int y)
{
    if (pad_key(x < 0 ? SDLK_LEFT : x > 0 ? SDLK_RIGHT : y < 0 ? SDLK_UP : SDLK_DOWN)) return;
    pad.waits = pad.answered = false;
    if (focus_item != NOTHING) focus_item = next_item(focus_item, x, y);
}

/* One step, or the first look at where the ring is. */
static void pad_step(int x, int y)
{
    bool lit = ring_shown;
    if (!pad.shown) {
        pad.shown = true;
        arrange();
    }
    ring_shown = true;
    pad.pressed = SDL_GetTicks();
    place_ring();
    if (lit) pad_go(x, y);
}

static void pad_turn_page(int step, const char* path)
{
    static const int tabs[] = {NEWS, IMPROVEMENTS, FEEDBACKS};
    const int last = SDL_arraysize(tabs) - 1;
    int before = focus_item, i = 0;
    while (tabs[i] != open_tab()) ++i;
    do i += step; while (i >= 0 && i <= last && !items[tabs[i]].is);
    if (i < 0 || i > last) return;
    press(tabs[i], path);
    // The ring stays on what every page has. From anything else it goes to the tab.
    if (before == PLAY || before == LANGUAGE || before == AGAIN || before >= AUTO_START) focus_item = before;
}

/* The same button cancels one thing and begins another. Right after a change it does neither: the
 * press was meant for what was there before. */
static void watch_x(void)
{
    Uint32 does = picker_pending ? 1 : items[AGAIN].is ? checksum(extra.again_command) : 0;
    if (does == pad.x_does) return;
    pad.x_does = does;
    pad.x_since = SDL_GetTicks();
}

static void pad_press(int button, const char* path, SDL_Window* window)
{
    enum { A = SDL_GAMEPAD_BUTTON_SOUTH, B = SDL_GAMEPAD_BUTTON_EAST, X = SDL_GAMEPAD_BUTTON_WEST, Y = SDL_GAMEPAD_BUTTON_NORTH, CAREFUL = 500 };
    Uint64 now = SDL_GetTicks();
    bool lit = ring_shown;
    if (pad.swapped) button = button == A ? B : button == B ? A : button == X ? Y : button == Y ? X : button;
    pad.pressed = now;
    if (!pad.shown) {
        pad.shown = true;
        arrange();
    }
    ring_shown = true;
    place_ring();
    watch_x();
    switch (button) {
    case A:
        // Nobody has seen yet what would be pressed.
        if (!lit && (picker_tab || focus_item != PLAY)) break;
        if (pad_key(SDLK_RETURN)) break;
        // Meant for what was there a moment ago.
        if (pad.moved && now - pad.moved < CAREFUL) break;
        if (focus_item == MESSAGE || focus_item == EMAIL) {
            // Brings the keyboard of the screen.
            SDL_StopTextInput(window);
            SDL_StartTextInput(window);
        } else press(focus_item, path);
        break;
    case B:
        if (!pad_key(SDLK_ESCAPE) && privacy.text) show_privacy(path);
        break;
    case X:
        if (picker_tab || now - pad.x_since < CAREFUL) break;
        if (picker_pending) action("cancel-picker");
        else if (items[AGAIN].is) press(AGAIN, path);
        break;
    case Y:
        if (picker_tab) action("close-picker");
        else if (!picker_pending) activate_language();
        break;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER:
        if (!picker_tab) pad_turn_page(button == SDL_GAMEPAD_BUTTON_LEFT_SHOULDER ? -1 : 1, path);
        break;
    default: break;
    }
}

static void pad_open(SDL_JoystickID id)
{
    enum { SETTLE = 500 };
    if (pad.device || !(pad.device = SDL_OpenGamepad(id))) return;
    pad.id = id;
    SDL_GamepadType type = SDL_GetRealGamepadType(pad.device);
    if (type == SDL_GAMEPAD_TYPE_UNKNOWN) type = SDL_GetGamepadType(pad.device);
    pad.swapped = SDL_GetGamepadButtonLabel(pad.device, SDL_GAMEPAD_BUTTON_EAST) == SDL_GAMEPAD_BUTTON_LABEL_A
        || (type >= SDL_GAMEPAD_TYPE_NINTENDO_SWITCH_PRO && type <= SDL_GAMEPAD_TYPE_NINTENDO_SWITCH_JOYCON_PAIR);
    // A button held since before the launcher is no press.
    pad.ready = SDL_GetTicks() + SETTLE;
}

static void pad_let_go(void)
{
    pad.way_x = pad.way_y = pad.held_x = pad.held_y = 0;
    pad.stick_x = pad.stick_y = pad.scroll = pad.rest = 0;
}

static void pad_any(void)
{
    int count = 0;
    SDL_JoystickID* ids = SDL_GetGamepads(&count);
    for (int i = 0; i < count; ++i) pad_open(ids[i]);
    SDL_free(ids);
}

static bool game_mode(void);
static void pad_start(void)
{
    if (!SDL_InitSubSystem(SDL_INIT_GAMEPAD)) return;
    pad_any();
    if (pad.device && game_mode()) {
        pad.shown = ring_shown = true;
        arrange();
    }
}

static bool pad_event(const SDL_Event* event, const char* path, SDL_Window* window)
{
    switch (event->type) {
    case SDL_EVENT_GAMEPAD_ADDED: pad_open(event->gdevice.which); return true;
    case SDL_EVENT_GAMEPAD_REMOVED:
        if (event->gdevice.which != pad.id) return true;
        SDL_CloseGamepad(pad.device);
        pad.device = NULL;
        pad.id = 0;
        pad_let_go();
        pad_any();
        if (!pad.device && pad.shown) {
            pad.shown = pad.waits = ring_shown = false;
            arrange();
        }
        return true;
    case SDL_EVENT_WINDOW_FOCUS_GAINED: pad.ready = SDL_GetTicks() + 500; return false;
    case SDL_EVENT_WINDOW_FOCUS_LOST: pad_let_go(); return false;
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN: case SDL_EVENT_GAMEPAD_BUTTON_UP: {
        if (event->gbutton.which != pad.id) return true;
        bool down = event->type == SDL_EVENT_GAMEPAD_BUTTON_DOWN;
        int button = event->gbutton.button, x = 0, y = 0;
        if (button == SDL_GAMEPAD_BUTTON_DPAD_UP) y = -1;
        if (button == SDL_GAMEPAD_BUTTON_DPAD_DOWN) y = 1;
        if (button == SDL_GAMEPAD_BUTTON_DPAD_LEFT) x = -1;
        if (button == SDL_GAMEPAD_BUTTON_DPAD_RIGHT) x = 1;
        if (x && (down || pad.held_x == x)) pad.held_x = down ? x : 0;
        if (y && (down || pad.held_y == y)) pad.held_y = down ? y : 0;
        if (!down || SDL_GetTicks() < pad.ready) return true;
        if (x || y) {
            pad_step(x, y);
            pad.way_x = x;
            pad.way_y = y;
            pad.again = SDL_GetTicks() + PAD_FIRST;
        } else pad_press(button, path, window);
        return true;
    }
    case SDL_EVENT_GAMEPAD_AXIS_MOTION: {
        if (event->gaxis.which != pad.id) return true;
        float value = event->gaxis.value / 32767.f;
        if (event->gaxis.axis == SDL_GAMEPAD_AXIS_LEFTX) pad.stick_x = value;
        if (event->gaxis.axis == SDL_GAMEPAD_AXIS_LEFTY) pad.stick_y = value;
        if (event->gaxis.axis == SDL_GAMEPAD_AXIS_RIGHTY) pad.scroll = SDL_fabsf(value) > .25f ? value : 0;
        return true;
    }
    default: return false;
    }
}

/* What is held goes on. */
static void pad_tick(void)
{
    Uint64 now = SDL_GetTicks();
    place_ring();
    watch_x();
    // A stick that has gone a step has to come back further than it went.
    float least = pad.way_x || pad.way_y ? .4f : .55f;
    int x = pad.held_x, y = pad.held_y;
    if (!x && !y) {
        bool across = SDL_fabsf(pad.stick_x) > SDL_fabsf(pad.stick_y);
        float value = across ? pad.stick_x : pad.stick_y;
        if (SDL_fabsf(value) > least) *(across ? &x : &y) = value < 0 ? -1 : 1;
    }
    if (x && y) *(pad.way_x ? &y : &x) = 0;
    bool begins = x != pad.way_x || y != pad.way_y;
    pad.way_x = x;
    pad.way_y = y;
    if ((x || y) && now >= pad.ready && (begins || now >= pad.again)) {
        pad_step(x, y);
        pad.again = now + (begins ? PAD_FIRST : PAD_NEXT);
    }
    if (pad.scroll == 0) {
        pad.rest = 0;
        return;
    }
    pad.rest += pad.scroll * .5f;
    int lines = (int)pad.rest;
    if (!lines) return;
    pad.rest -= (float)lines;
    Flow* text = focus_item == INSTALL + PATCH_CARD || focus_item == PATCH_ONLY ? &card_text[PATCH_CARD] : scrolled_flow(false);
    if (picker_tab) picker_wheel(lines);
    else if (text) flow_scroll(text, text->top + lines);
}
