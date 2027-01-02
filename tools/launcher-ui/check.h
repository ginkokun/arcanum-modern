/* tests/test_launcher_ui.py drives the real window, hidden: `--check step step ...`.
 * Each step is a word, or a word and a value after `=`. */
static const char* const item_names[ITEM_COUNT] = {
    "play", "language", "again", "news", "improvements", "feedbacks", "releases",
    "message", "email", "send", "privacy", "star",
    "previous", "next", "apply", "remove", "refresh",
    "movie-1", "movie-2", "movie-3", "movie-4", "movie-5", "movie-6",
    "install-hd", "install-patch", "patch-only", "auto", "website", "discord", "github",
};

static bool place_of(const char* name, SDL_FRect* r)
{
    int row;
    if (sscanf(name, "row-%d", &row) == 1) {
        *r = picker_row(row - 1);
        return picker_tab && row > 0 && row <= picker_count();
    }
    static const struct { const char* name; int cell; } cells[] = {
        {"update-%d", UPDATE_CELL}, {"bin-%d", BIN_CELL}, {"remove-%d", REMOVE_CELL}, {"keep-%d", KEEP_CELL},
    };
    for (size_t i = 0; i < SDL_arraysize(cells); ++i)
        if (sscanf(name, cells[i].name, &row) == 1) {
            *r = picker_area(picker_scroll + row - 1, cells[i].cell);
            return picker_tab && r->w > 0;
        }
    bool zip = !strcmp(name, "list-zip");
    if (zip || !strcmp(name, "list-refresh")) {
        *r = picker_area(picker_count(), zip ? ZIP_CELL : REFRESH_CELL);
        return picker_tab && r->w > 0;
    }
    if (!strcmp(name, "sky")) { // Between the lamp and the orb.
        *r = (SDL_FRect){canvas_w * .4f, 0, canvas_w * .2f, stage.top - 12};
        return true;
    }
    if (!strcmp(name, "row-state")) {
        *r = picker_state_area(picker_row(0));
        return true;
    }
    bool end = !strncmp(name, "link-end-", 9);
    if (end || !strncmp(name, "link-", 5)) { // Its first or its last letter in view.
        bool found = false;
        int link = atoi(name + (end ? 9 : 5)) - 1;
        for (float y = news.box.y + 2; y < news.box.y + news.box.h; y += 4)
            for (float x = news.box.x + 1; x < news.box.x + news.box.w && (end || !found); x += 2)
                if (link_at(x, y) == link) {
                    *r = (SDL_FRect){x, y, 0, 0};
                    found = true;
                }
        return found;
    }
    for (int i = 0; i < ITEM_COUNT; ++i)
        if (!strcmp(name, item_names[i]) && items[i].is) {
            *r = items[i].r;
            return true;
        }
    return false;
}

/* Compares visible pixels, not only successful SDL calls. */
static bool report_frame(const char* part)
{
    SDL_FRect area = {0}, all;
    if (part && !place_of(part, &area)) return false;
    update_stage(true);
    draw();
    SDL_Surface* pixels = SDL_RenderReadPixels(renderer, NULL);
    SDL_Surface* rgba = pixels ? SDL_ConvertSurface(pixels, SDL_PIXELFORMAT_RGBA32) : NULL;
    SDL_DestroySurface(pixels);
    if (!rgba || !SDL_GetRenderLogicalPresentationRect(renderer, &all)) return false;
    SDL_FRect inner = {area.x + 1, area.y + 1, area.w - 2, area.h - 2};
    Uint32 hash = 2166136261u, within = hash, around = hash;
    for (int y = 0; y < rgba->h; ++y) {
        const unsigned char* row = (const unsigned char*)rgba->pixels + y * rgba->pitch;
        for (int x = 0; x < rgba->w * 4; ++x) {
            hash = (hash ^ row[x]) * 16777619u;
            Uint32* side = inside(inner, (x / 4 + .5f - all.x) / density, (y + .5f - all.y) / density) ? &within : &around;
            *side = (*side ^ row[x]) * 16777619u;
        }
    }
    SDL_DestroySurface(rgba);
    printf("frame %08x", (unsigned)hash);
    if (part) printf(" inside %08x outside %08x", (unsigned)within, (unsigned)around);
    puts("");
    SDL_RenderPresent(renderer);
    return true;
}

/* Letters have one size in points in every window. */
static bool report_letters(void)
{
    SDL_FRect r = {0, 0, 200, 22};
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    text_in(r, BOOK, TEXT, "An ordinary line", color(INK), LEFT);
    SDL_Rect pixels = {0, 0, 200, 22};
    SDL_Surface* surface = SDL_RenderReadPixels(renderer, &pixels);
    if (!surface) return false;
    Uint32 hash = 2166136261u;
    for (int y = 0; y < surface->h; ++y)
        for (int x = 0; x < surface->w * SDL_BYTESPERPIXEL(surface->format); ++x)
            hash = (hash ^ ((unsigned char*)surface->pixels)[y * surface->pitch + x]) * 16777619u;
    printf("letters %08x\n", (unsigned)hash);
    SDL_DestroySurface(surface);
    return true;
}

static bool push_key(const char* name, bool repeat)
{
    static const struct { const char* name; SDL_Keycode key; SDL_Keymod mod; } keys[] = {
        {"tab", SDLK_TAB, 0}, {"back-tab", SDLK_TAB, SDL_KMOD_SHIFT}, {"return", SDLK_RETURN, 0}, {"space", SDLK_SPACE, 0},
        {"escape", SDLK_ESCAPE, 0}, {"backspace", SDLK_BACKSPACE, 0}, {"up", SDLK_UP, 0}, {"down", SDLK_DOWN, 0},
        {"left", SDLK_LEFT, 0}, {"right", SDLK_RIGHT, 0},
        {"page-up", SDLK_PAGEUP, 0}, {"page-down", SDLK_PAGEDOWN, 0},
    };
    for (size_t i = 0; i < SDL_arraysize(keys); ++i)
        if (!strcmp(name, keys[i].name)) {
            SDL_Event e = {.key = {.type = SDL_EVENT_KEY_DOWN, .key = keys[i].key, .mod = keys[i].mod, .repeat = repeat}};
            return SDL_PushEvent(&e);
        }
    return false;
}

static bool push_button(const char* name, bool down)
{
    static const struct { const char* name; int button; } buttons[] = {
        {"a", SDL_GAMEPAD_BUTTON_SOUTH}, {"b", SDL_GAMEPAD_BUTTON_EAST}, {"x", SDL_GAMEPAD_BUTTON_WEST}, {"y", SDL_GAMEPAD_BUTTON_NORTH},
        {"lb", SDL_GAMEPAD_BUTTON_LEFT_SHOULDER}, {"rb", SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER},
        {"up", SDL_GAMEPAD_BUTTON_DPAD_UP}, {"down", SDL_GAMEPAD_BUTTON_DPAD_DOWN},
        {"left", SDL_GAMEPAD_BUTTON_DPAD_LEFT}, {"right", SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
    };
    for (size_t i = 0; i < SDL_arraysize(buttons); ++i)
        if (!strcmp(name, buttons[i].name)) {
            SDL_Event e = {.gbutton = {.type = down ? SDL_EVENT_GAMEPAD_BUTTON_DOWN : SDL_EVENT_GAMEPAD_BUTTON_UP, .button = (Uint8)buttons[i].button, .down = down}};
            return SDL_PushEvent(&e);
        }
    return false;
}

/* What the ring cannot come to from where it is. */
static void report_reach(void)
{
    bool reached[ITEM_COUNT] = {0};
    int queue[ITEM_COUNT], count = 0;
    if (focus_item == NOTHING) return;
    reached[queue[count++] = focus_item] = true;
    for (int i = 0; i < count; ++i)
        for (int way = 0; way < 4; ++way) {
            int next = next_item(queue[i], way == 0 ? 1 : way == 1 ? -1 : 0, way == 2 ? 1 : way == 3 ? -1 : 0);
            if (!reached[next]) reached[queue[count++] = next] = true;
        }
    printf("reached %d", count);
    for (int i = 0; i < ITEM_COUNT; ++i)
        if ((items[i].is & ENABLED) && !reached[i]) printf(", not %s", item_names[i]);
    puts("");
}

static bool push_mouse(SDL_Window* window, SDL_EventType type, float x, float y)
{
    SDL_Event e = {.type = type};
    if (!SDL_RenderCoordinatesToWindow(renderer, x, y, &x, &y)) return false;
    if (type == SDL_EVENT_MOUSE_MOTION) {
        e.motion.windowID = SDL_GetWindowID(window);
        e.motion.x = x;
        e.motion.y = y;
    } else {
        e.button.windowID = SDL_GetWindowID(window);
        e.button.button = SDL_BUTTON_LEFT;
        e.button.x = x;
        e.button.y = y;
    }
    return SDL_PushEvent(&e);
}

/* As when the window comes to a desktop of this scale, with the title bar that it has at 200%. */
static bool move_to(const char* desktop, SDL_Window* window)
{
    SDL_Rect work;
    if (sscanf(desktop, "%f,%d,%d,%d,%d", &forced_scale, &work.x, &work.y, &work.w, &work.h) != 5) return false;
    SDL_Rect area = launcher_client_area(work, 64, 16, 16, 16);
    int units = first_size(area, forced_scale), w, h;
    follow_display_scale(window, area);
    if (!SDL_SyncWindow(window) || !update_layout(window) || !SDL_GetWindowSize(window, &w, &h)) return false;
    printf("window %d by %d, %d by %d units, would open at %d by %d\n", w, h, canvas_w, canvas_h, 45 * units, 31 * units);
    return true;
}

static bool check_step(const char* step, const char** path, SDL_Window* window)
{
    const char* value = strchr(step, '=');
    size_t length = value ? (size_t)(value - step) : strlen(step);
    char name[32];
    if (length >= sizeof(name)) return false;
    memcpy(name, step, length);
    name[length] = 0;
    if (value) ++value;
    SDL_FRect r;
    int w, h;
    if (!strcmp(name, "state") && value) *path = value;
    else if (!strcmp(name, "frame")) return report_frame(value);
    else if (!strcmp(name, "letters")) return report_letters();
    else if (!strcmp(name, "width") && value) printf("width %.2f\n", text_width(BOOK, TEXT, value));
    else if (!strcmp(name, "wait") && value) SDL_Delay((Uint32)atoi(value));
    else if (!strcmp(name, "stage")) printf("stage %u\n", (unsigned)stage_due);
    else if (!strcmp(name, "reach")) report_reach();
    else if (!strcmp(name, "pad") && value) return push_button(value, true) && push_button(value, false);
    else if (!strcmp(name, "hold") && value) return push_button(value, true);
    else if (!strcmp(name, "let-go") && value) return push_button(value, false);
    else if ((!strcmp(name, "stick") || !strcmp(name, "scroll")) && value) {
        SDL_GamepadAxis axis = *name == 's' && name[1] == 'c' ? SDL_GAMEPAD_AXIS_RIGHTY : SDL_GAMEPAD_AXIS_LEFTY;
        SDL_Event e = {.gaxis = {.type = SDL_EVENT_GAMEPAD_AXIS_MOTION, .axis = (Uint8)axis, .value = (Sint16)atoi(value)}};
        return SDL_PushEvent(&e);
    } else if (!strcmp(name, "unplug")) {
        SDL_Event e = {.gdevice = {.type = SDL_EVENT_GAMEPAD_REMOVED}};
        return SDL_PushEvent(&e);
    } else if (!strcmp(name, "mouse")) puts(hand ? "hand" : "arrow");
    else if (!strcmp(name, "message")) printf("message %s\n", feedback_text);
    else if (!strcmp(name, "ring")) printf("ring %s\n", !ring_shown ? "hidden" : focus_item == NOTHING ? "nothing" : item_names[focus_item]);
    else if (!strcmp(name, "focus")) puts(focus_item == NOTHING ? "focus nothing" : item_names[focus_item]);
    else if (!strcmp(name, "text"))
        printf("text line %d of %d, %d in view, %.0f wide\n", news.top, news.count, flow_rows(&news, news.top), news.box.w);
    else if (!strcmp(name, "cards")) printf("below the end: %d %d\n", card_text[HD_CARD].last_top, card_text[PATCH_CARD].last_top);
    else if (!strcmp(name, "targets")) {
        for (int i = 0; i < ITEM_COUNT; ++i)
            if (items[i].is) printf("target %s %.2f %.2f %.2f %.2f %s\n", item_names[i], items[i].r.x, items[i].r.y,
                items[i].r.w, items[i].r.h, items[i].is & ENABLED ? "on" : "off");
    } else if (!strcmp(name, "size") && value && sscanf(value, "%dx%d", &w, &h) == 2)
        return SDL_SetWindowSize(window, w, h) && SDL_SyncWindow(window) && update_layout(window);
    else if (!strcmp(name, "desktop") && value) return move_to(value, window);
    else if (!strcmp(name, "key") && value) return push_key(value, false);
    else if (!strcmp(name, "held") && value) return push_key(value, true);
    else if (!strcmp(name, "type") && value) {
        SDL_Event e = {.text = {.type = SDL_EVENT_TEXT_INPUT, .text = value}};
        return SDL_PushEvent(&e);
    } else if (!strcmp(name, "wheel") && value) {
        SDL_Event e = {.wheel = {.type = SDL_EVENT_MOUSE_WHEEL, .windowID = SDL_GetWindowID(window), .y = (float)atoi(value)}};
        return SDL_PushEvent(&e);
    } else if (!strcmp(name, "point") && value) {
        return place_of(value, &r) && push_mouse(window, SDL_EVENT_MOUSE_MOTION, r.x + r.w / 2, r.y + r.h / 2);
    } else if (!strcmp(name, "press") && value) {
        return place_of(value, &r) && push_mouse(window, SDL_EVENT_MOUSE_BUTTON_DOWN, r.x + r.w / 2, r.y + r.h / 2);
    } else if (!strcmp(name, "click") && value) {
        if (!strcmp(value, "outside")) return push_mouse(window, SDL_EVENT_MOUSE_BUTTON_UP, 2, 2);
        return place_of(value, &r) && push_mouse(window, SDL_EVENT_MOUSE_BUTTON_UP, r.x + r.w / 2, r.y + r.h / 2);
    } else if (!strcmp(name, "drag-to-end")) {
        SDL_FRect track = flow_track(flow_wells[NEWS_FLOW]);
        return push_mouse(window, SDL_EVENT_MOUSE_BUTTON_DOWN, track.x + 3, track.y + 3)
            && push_mouse(window, SDL_EVENT_MOUSE_MOTION, track.x + 3, track.y + track.h)
            && push_mouse(window, SDL_EVENT_MOUSE_BUTTON_UP, track.x + 3, track.y + track.h);
    } else return false;
    return true;
}

static int run_check(int argc, char** argv, SDL_Window* window)
{
    const char* path = argv[1];
    for (int i = 5; i < argc; ++i) {
        read_state(path);
        if (!check_step(argv[i], &path, window)) {
            fprintf(stderr, "Step %d failed: %s\n", i - 4, argv[i]);
            return 1;
        }
        read_state(path);
        if (!state) return 1;
        watch_cards(window);
        keep_draft(false);
        pad_tick();
        if (!handle_events(path, window)) break;
        watch_mouse();
    }
    fflush(stdout);
    return 0;
}
