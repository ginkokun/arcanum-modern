/* The production start-up dialog on a dummy display, driven by a script.
 * Only the map worker is replaced; movies go through the real helper process.
 *
 * probe WIDTH HEIGHT TEXT_SCALE offer|page|start STEP...
 *   `page` is the second page of Options, Graphics. There click:800 first turns to that movie size.
 *   `start` starts the game, which must ask nothing, and then opens that page.
 *   key:NAME pad:BUTTON click:ACTION   input (keys: up down left right enter esc)
 *   wait:CONDITION                     no request in flight: idle | screen=NAME | offer=media, maps or blocked | movies=STATE | maps=STATE |
 *                                      ready=PRESET | bytes=AT_LEAST | space=known|unknown
 *   maps:STATE                         finish the map worker with this outcome
 *   touch:FILE  delete:FILE            create or delete this file in the game folder
 *   leave  return                      go to another page of the options and back
 *   portrait:miss                      remember that a portrait has no HD version
 *   shot:FILE                          save the frame
 *   expect:NAME=VALUE                  compare the dialog state
 *   close                              close the window
 */
#undef NDEBUG
#include <SDL3/SDL.h>
static void probe_step(void);
static SDL_Window* probe_focus(void);
#define SDL_Delay(ms) probe_step()
#define SDL_GetKeyboardFocus probe_focus
#define modern_maps_start probe_maps_start
#define modern_maps_progress probe_maps_progress
#define modern_maps_ready probe_maps_ready
#define modern_maps_cached_ready probe_maps_ready
#define modern_maps_cleanup probe_maps_cleanup
#define modern_maps_executable probe_maps_executable
#include "../../source/src/ui/modern_ui.c"
#undef SDL_Delay
#undef SDL_GetKeyboardFocus

/* The only engine calls the dialog can reach; everything else is discarded by
 * the linker, so a new dependency shows up as a link error. */
bool mainmenu_ui_is_active(void) { return false; }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return MM_WINDOW_MAINMENU; }
bool slide_ui_is_active(void) { return false; }
ModernGraphics modern_graphics; /* no change of the display is being confirmed */
int name_resolve_path(tig_art_id_t aid, char* path, size_t maxlen)
{
    (void)aid;
    (void)path;
    (void)maxlen;
    return TIG_ERR_GENERIC;
}
bool combat_tactical_enabled(void) { return false; }
bool combat_turn_based_is_active(void) { return false; }
const char* modern_intgame_text(int id)
{
    (void)id;
    return "";
}
ProgressionRules modern_progression_rules(bool defaults)
{
    (void)defaults;
    return (ProgressionRules) { 0 };
}
void modern_progression_set_rules(ProgressionRules rules, bool defaults)
{
    (void)rules;
    (void)defaults;
}

static char** steps;
static int step_count, step, maps_total = 100;
static Uint64 step_started;
static bool maps_present;
static SDL_Joystick* joystick;
static int joystick_held = -1;
static const char* const states[] = { "off", "running", "done", "failed" };

static SDL_Window* probe_focus(void)
{
    return window;
}

bool probe_maps_ready(void)
{
    return maps_present;
}

void probe_maps_cleanup(void)
{
}

static const char* program;
char* probe_maps_executable(const char* argv0)
{
    (void)argv0;
    return SDL_strdup(program);
}

SDL_Process* probe_maps_start(const char* executable)
{
    /* Waits on its input, so closing or killing it ends it at once. */
    const char* args[] = { executable, "--map-worker", NULL };
    return SDL_CreateProcess(args, true);
}

void probe_maps_progress(ModernMapProgress* progress)
{
    if (!progress->total) *progress = (ModernMapProgress) { 42, maps_total, 1 };
}

static void probe_fail(const char* why)
{
    fprintf(stderr, "step %d (%s): %s\n", step, step < step_count ? steps[step] : "end", why);
    const ModernHdDownload* download = modern_hd_download_poll();
    fprintf(stderr, "  movies %s, helper code %d\n", states[download->state], download->code);
    for (int i = 0; i < hd_dialog_state.item_count; i++) {
        HdItem* item = &hd_dialog_state.items[i];
        fprintf(stderr, "  item %d available %d at %.0f,%.0f %.0fx%.0f\n", item->action, item->available,
            item->rect.x, item->rect.y, item->rect.w, item->rect.h);
    }
    exit(1);
}

static int probe_name(const char* text, const char* const* names, int count)
{
    for (int i = 0; i < count; i++)
        if (SDL_strcmp(text, names[i]) == 0) return i;
    probe_fail("unknown name");
    return -1;
}

static const char* const screens[] = { "offer", "progress", "page" };
static bool probe_left; /* the player is on another page */
static bool page; /* the rows in the options; the window for local maps opens over them */

static bool probe_on_page(void)
{
    return page && hd_dialog_state.screen == HD_PAGE;
}

static int probe_action(const char* text)
{
    static const char* const names[] = { "none", "movies", "start", "retry", "play", "advanced", "skip", "less", "more" };
    return probe_name(text, names, SDL_arraysize(names));
}

static int probe_part(const char* text)
{
    static const char* const names[] = { "800", "1080", "1440", "pictures" };
    return probe_name(text, names, SDL_arraysize(names));
}

static const Button* probe_button(int action)
{
    for (int i = 0; i < button_count; i++)
        if (buttons[i].action == action) return &buttons[i];
    return NULL;
}

static bool probe_row(int action)
{
    const Button* found = probe_on_page() ? probe_button(action) : NULL;
    return found && found->enabled;
}

/* Every item is on screen, and only the arrows overlap a row. */
static void probe_layout(void)
{
    const HdDialog* d = &hd_dialog_state;
    float bottom = 0;
    if (probe_on_page()) {
        for (int i = 0; i < button_count; i++) {
            SDL_FRect r = buttons[i].rect;
            if (r.x < 0 || r.y < 0 || r.x + r.w > canvas_w || r.y + r.h > canvas_h) probe_fail("button is off the screen");
            if (hit(r.x + r.w / 2, r.y + r.h / 2) != (buttons[i].enabled ? buttons[i].action : -1)) probe_fail("button is covered");
        }
        return;
    }
    for (int i = 0; i < d->item_count; i++) {
        SDL_FRect r = d->items[i].rect;
        if (d->items[i].action == HD_LESS || d->items[i].action == HD_MORE) continue;
        if (r.x < 0 || r.y < bottom || r.x + r.w > canvas_w || r.y + r.h > canvas_h) probe_fail("item is off the screen or overlaps");
        bottom = r.y + r.h;
    }
    if (hd_available(d, d->selected) == false && d->item_count) probe_fail("focus is on nothing");
}

static bool probe_offer(const char* value)
{
    static const char* const offers[] = { "media", "maps", "blocked" };
    const HdDialog* d = &hd_dialog_state;
    return d->screen == HD_OFFER && (d->maps_offered ? 1 : d->blocked ? 2
                                                                      : 0)
        == probe_name(value, offers, 3);
}

static bool probe_condition(const char* text)
{
    char kind[16], value[16];
    const HdDialog* d = &hd_dialog_state;
    if (SDL_strcmp(text, "idle") == 0) return !d->task;
    if (SDL_sscanf(text, "%15[a-z]=%15s", kind, value) != 2) probe_fail("bad condition");
    if (SDL_strcmp(kind, "screen") == 0) return (int)d->screen == probe_name(value, screens, 3);
    if (SDL_strcmp(kind, "offer") == 0) return probe_offer(value);
    if (SDL_strcmp(kind, "ready") == 0) {
        ModernHdPreset part = hd_part(d, probe_part(value));
        return !d->task && modern_hd_preset_ready(&part);
    }
    if (SDL_strcmp(kind, "movies") == 0) return (int)modern_hd_download_poll()->state == probe_name(value, states, 4);
    if (SDL_strcmp(kind, "bytes") == 0) return modern_hd_download_poll()->done >= SDL_strtoull(value, NULL, 10);
    if (SDL_strcmp(kind, "space") == 0) return d->files.known == (*value == 'k');
    if (SDL_strcmp(kind, "confirm") == 0) return d->confirm == (*value == '-' ? -1 : probe_part(value));
    if (SDL_strcmp(kind, "portrait") == 0) return !hd_portraits[0].age; /* looked up again */
    if (SDL_strcmp(kind, "maps") == 0) return (int)d->maps == probe_name(value, states, 4);
    probe_fail("unknown condition");
    return false;
}

static void probe_expect(const char* text)
{
    char name[16], value[16];
    const HdDialog* d = &hd_dialog_state;
    if (SDL_sscanf(text, "%15[a-z_]=%15s", name, value) != 2) probe_fail("bad expectation");
    bool ok = false;
    if (SDL_strcmp(name, "preset") == 0)
        ok = d->preset == probe_part(value);
    else if (SDL_strcmp(name, "suggested") == 0)
        ok = d->suggested == probe_part(value);
    else if (SDL_strcmp(name, "selected") == 0)
        ok = (int)d->selected == probe_action(value);
    else if (SDL_strcmp(name, "offer") == 0)
        ok = probe_offer(value);
    else if (SDL_strcmp(name, "movies") == 0)
        ok = d->take_movies == (*value == '1');
    else if (SDL_strcmp(name, "maps_row") == 0)
        ok = probe_row(GRAPHICS_HD_MAPS_ACTION) == (*value == '1');
    else if (SDL_strcmp(name, "movies_row") == 0)
        ok = (page ? probe_row(GRAPHICS_HD_MOVIES_ACTION) : hd_available(d, HD_MOVIES)) == (*value == '1');
    else if (SDL_strcmp(name, "all_row") == 0)
        ok = probe_row(GRAPHICS_HD_ALL_ACTION) == (*value == '1');
    else if (SDL_strcmp(name, "pictures_row") == 0)
        ok = probe_row(GRAPHICS_HD_PICTURES_ACTION) == (*value == '1');
    else if (SDL_strcmp(name, "advanced") == 0)
        ok = hd_available(d, HD_ADVANCED) == (*value == '1');
    else if (SDL_strcmp(name, "start") == 0)
        ok = hd_available(d, HD_START) == (*value == '1');
    else if (SDL_strcmp(name, "mapjob") == 0)
        ok = (int)d->maps == probe_name(value, states, 4);
    else if (SDL_strcmp(name, "space") == 0)
        ok = d->files.known == (*value == 'k');
    else if (SDL_strcmp(name, "remove_failed") == 0)
        ok = (d->remove_code != 0) == (*value == '1');
    else if (SDL_strcmp(name, "retry") == 0)
        ok = hd_available(d, HD_RETRY) == (*value == '1');
    else if (SDL_strcmp(name, "confirm") == 0)
        ok = d->confirm == (*value == '-' ? -1 : probe_part(value));
    else if (SDL_strcmp(name, "busy_row") == 0) {
        GraphicsHdRow row = { 0 };
        hd_page_all_row(d, &row);
        ok = (SDL_strstr(row.help, tr("Forte demande, réessayez plus tard", "High demand, try again later")) != NULL) == (*value == '1');
    } else if (SDL_strcmp(name, "busy_picture") == 0) {
        GraphicsHdRow row = { 0 };
        hd_page_part_row(d, MODERN_HD_PRESETS, &row);
        ok = (SDL_strstr(row.help, tr("Forte demande, réessayez plus tard", "High demand, try again later")) != NULL) == (*value == '1');
    } else if (SDL_strcmp(name, "busy_error") == 0) {
        ok = (SDL_strstr(hd_failure(MODERN_HD_OVERLOADED), tr("Forte demande, réessayez plus tard", "High demand, try again later")) != NULL
                 && !modern_hd_helper_blocked())
            == (*value == '1');
    } else if (SDL_strcmp(name, "source") == 0) {
        static const char* const sources[] = { "none", "offline", "busy", "cached", "ready" };
        ok = (int)d->files.source == probe_name(value, sources, SDL_arraysize(sources));
    } else if (SDL_strcmp(name, "running") == 0)
        ok = hd_row_running(d, probe_part(value));
    else if (SDL_strcmp(name, "unasked") == 0) /* not asked for */
        ok = !hd_part(d, probe_part(value)).wanted;
    else if (SDL_strcmp(name, "joined") == 0) { /* no line can begin with the dot */
        GraphicsHdRow rows[GRAPHICS_HD_ROWS];
        int count = graphics_hd_rows(rows), dots = 0;
        ok = true;
        for (int i = 0; i < count; i++) {
            ok = ok && !SDL_strstr(rows[i].help, " \xC2\xB7");
            dots += SDL_strstr(rows[i].help, "\xC2\xA0\xC2\xB7\xC2\xA0 ") != NULL;
        }
        ok = ok && dots > 0;
    } else if (SDL_strcmp(name, "parts") == 0) { /* how many are named in the offer */
        char contents[256];
        int parts = 1;
        for (const char* c = hd_contents(d, contents, sizeof(contents)); *c; c++)
            parts += *c == ',';
        ok = parts == SDL_atoi(value);
    } else if (SDL_strcmp(name, "code") == 0)
        ok = modern_hd_download_poll()->code == SDL_atoi(value);
    else
        probe_fail("unknown field");
    if (!ok) probe_fail("not as expected");
}

static void probe_page_draw(void)
{
    hd_canvas_clear();
    draw_menu_background();
    button_count = 0;
    float w = fminf(1010, canvas_w - 32), x = (canvas_w - w) / 2, y = (canvas_h - 830) / 2;
    fill((SDL_FRect) { x, y, w, 830 }, (SDL_Color) { 33, 24, 15, 255 });
    draw_graphics_visual_page(x + 64, y, w - 128, false);
}

/* What the options do in the game, without the rest of the menu. */
static bool probe_page(void)
{
    bool proceed = true, open = true;
    HdCanvas canvas = hd_canvas_open();
    options_tab = pending_action = -1;
    graphics_page = 1;
    while (open) {
        graphics_hd_tick(!probe_left);
        probe_page_draw();
        probe_step();
        int action = pending_action;
        pending_action = -1;
        if (action >= 0) graphics_hd_action(MM_WINDOW_OPTIONS, action);
        SDL_Event event;
        while (SDL_PollEvent(&event)) {
            if (event.type == SDL_EVENT_QUIT) proceed = open = false;
            if (event.type == SDL_EVENT_KEY_UP && event.key.scancode == SDL_SCANCODE_ESCAPE) open = false;
        }
    }
    Uint64 deadline = SDL_GetTicks() + 10000;
    do {
        graphics_hd_tick(false);
        SDL_DelayNS(2000000);
    } while (hd_dialog_state.task && SDL_GetTicks() < deadline);
    hd_canvas_close(&canvas);
    return proceed;
}

static void probe_page_press(int action)
{
    const Button* found = probe_button(action);
    if (!found) probe_fail("no such button");
    SDL_FRect r = found->rect;
    if (hit(r.x + r.w / 2, r.y + r.h / 2) != action) return;
    if (action == GRAPHICS_HD_MAPS_ACTION)
        pending_action = action; /* its window runs its own loop, so it starts after this step */
    else if (!graphics_hd_action(MM_WINDOW_OPTIONS, action))
        menu_media_action(MM_WINDOW_OPTIONS, action);
}

static void probe_page_click(const char* text)
{
    static const char* const names[] = { "800", "1080", "1440", "pictures", "all", "size", "maps", "switch" };
    static const int actions[] = { 0, 0, 0, GRAPHICS_HD_PICTURES_ACTION, GRAPHICS_HD_ALL_ACTION, GRAPHICS_HD_SIZE_ACTION, GRAPHICS_HD_MAPS_ACTION, VISUAL_MASTER_ACTION };
    int name = probe_name(text, names, SDL_arraysize(names));
    if (name >= MODERN_HD_PRESETS) {
        probe_page_press(actions[name]);
        return;
    }
    for (int i = 0; hd_dialog_state.preset != name; i++) {
        if (i == MODERN_HD_PRESETS) probe_fail("this size is not offered");
        probe_page_press(GRAPHICS_HD_SIZE_ACTION);
    }
    /* The button of the new size is drawn with the next frame. */
    probe_page_draw();
    probe_page_press(GRAPHICS_HD_MOVIES_ACTION);
}

static void probe_click(const char* text)
{
    HdDialog* d = &hd_dialog_state;
    if (probe_on_page()) {
        probe_page_click(text);
        return;
    }
    int action = probe_action(text);
    for (int i = 0; i < d->item_count; i++) {
        if ((int)d->items[i].action != action) continue;
        SDL_FRect r = d->items[i].rect;
        SDL_Event event = { 0 };
        /* The left part of a movie row is clear of its arrows. */
        float x = r.x + SDL_min(r.w / 2, 60), y = r.y + r.h / 2;
        SDL_RenderCoordinatesToWindow(renderer, x, y, &event.button.x, &event.button.y);
        event.button.button = SDL_BUTTON_LEFT;
        event.type = SDL_EVENT_MOUSE_BUTTON_DOWN;
        SDL_PushEvent(&event);
        event.type = SDL_EVENT_MOUSE_BUTTON_UP;
        SDL_PushEvent(&event);
        return;
    }
    probe_fail("no such item");
}

static void probe_key(const char* text)
{
    static const char* const names[] = { "up", "down", "left", "right", "enter", "esc", "tab" };
    static const SDL_Scancode codes[] = { SDL_SCANCODE_UP, SDL_SCANCODE_DOWN, SDL_SCANCODE_LEFT, SDL_SCANCODE_RIGHT,
        SDL_SCANCODE_RETURN, SDL_SCANCODE_ESCAPE, SDL_SCANCODE_TAB };
    SDL_Event event = { 0 };
    event.key.scancode = codes[probe_name(text, names, SDL_arraysize(names))];
    event.type = SDL_EVENT_KEY_DOWN;
    SDL_PushEvent(&event);
    event.type = SDL_EVENT_KEY_UP;
    SDL_PushEvent(&event);
}

static void probe_shot(const char* file)
{
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
    if (probe_on_page())
        probe_page_draw();
    else
        hd_draw(&hd_dialog_state);
    SDL_Surface* surface = SDL_RenderReadPixels(renderer, NULL);
    if (!surface || !SDL_SavePNG(surface, file)) probe_fail(SDL_GetError());
    SDL_DestroySurface(surface);
}

static void probe_step(void)
{
    Uint64 now = SDL_GetTicks();
    if (!hd_dialog_state.item_count && !probe_on_page()) { /* still asking the helper what to offer */
        SDL_DelayNS(2000000);
        return;
    }
    if (!step_started) step_started = now;
    SDL_DelayNS(2000000);
    if (now - step_started > 8000) probe_fail(step < step_count ? "timed out" : "the dialog is still open");
    probe_layout();
    if (joystick_held >= 0) {
        SDL_SetJoystickVirtualButton(joystick, joystick_held, false);
        joystick_held = -1;
        return;
    }
    if (step >= step_count) return; /* it should close by itself now */
    const char* text = steps[step];
    const char* value = SDL_strchr(text, ':');
    value = value ? value + 1 : "";
    if (SDL_strncmp(text, "wait:", 5) == 0) {
        if (!probe_condition(value)) return;
    } else if (SDL_strncmp(text, "key:", 4) == 0)
        probe_key(value);
    else if (SDL_strncmp(text, "pad:", 4) == 0) {
        static const char* const names[] = { "a", "b", "x", "y" };
        joystick_held = SDL_strlen(value) == 1 ? probe_name(value, names, 4) : (int)SDL_GetGamepadButtonFromString(value);
        SDL_SetJoystickVirtualButton(joystick, joystick_held, true);
    } else if (SDL_strncmp(text, "click:", 6) == 0)
        probe_click(value);
    else if (SDL_strncmp(text, "shot:", 5) == 0)
        probe_shot(value);
    else if (SDL_strncmp(text, "expect:", 7) == 0)
        probe_expect(value);
    else if (SDL_strncmp(text, "maps:", 5) == 0) {
        bool ok = SDL_strcmp(value, "done") == 0;
        hd_dialog_state.map_progress = (ModernMapProgress) { maps_total, maps_total, ok ? 2 : 1 };
        SDL_IOStream* input = SDL_GetProcessInput(hd_dialog_state.map_process);
        if (!input) probe_fail("the map worker is not running");
        SDL_WriteIO(input, ok ? "0" : "3", 1);
        SDL_FlushIO(input);
    } else if (SDL_strncmp(text, "touch:", 6) == 0) {
        if (!SDL_SaveFile(value, "", 0)) probe_fail("cannot create the file");
    } else if (SDL_strncmp(text, "delete:", 7) == 0) {
        if (!SDL_RemovePath(value)) probe_fail("cannot delete the file");
    } else if (SDL_strcmp(text, "leave") == 0 || SDL_strcmp(text, "return") == 0) {
        probe_left = *text == 'l';
    } else if (SDL_strcmp(text, "portrait:miss") == 0) {
        hd_portraits[0] = (HdPortrait) { .number = 1, .age = 7 };
    } else if (SDL_strcmp(text, "close") == 0) {
        SDL_Event event = { .type = SDL_EVENT_QUIT };
        SDL_PushEvent(&event);
    } else
        probe_fail("unknown step");
    step++;
    step_started = now;
}

int main(int argc, char** argv)
{
    if (argc == 2 && SDL_strcmp(argv[1], "--map-worker") == 0) return getchar() - '0';
    if (argc < 5) return 2;
    program = argv[0];
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "software");
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD)
        || !SDL_CreateWindowAndRenderer("hd files", SDL_atoi(argv[1]), SDL_atoi(argv[2]), 0, &window, &renderer)) {
        fprintf(stderr, "%s\n", SDL_GetError());
        return 1;
    }
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.name = "probe gamepad";
    joystick = SDL_OpenJoystick(SDL_AttachVirtualJoystick(&desc));
    if (!joystick) return 1;
    /* The parts of modern_ui_init that need no game data. */
    book_font_data = SDL_LoadFile("modern-ui/Book.ttf", &book_font_size);
    if (!book_font_data) return 1;
    load_settings();
    text_scale = button_scale = SDL_atoi(argv[3]);
    modern_pad_init(&gamepad);
    gamepad.enabled = true;
    update_geometry();
    SDL_Surface* image = SDL_LoadPNG("modern-ui/menu-background.png");
    menu_background_width = (float)image->w;
    menu_background_height = (float)image->h;
    menu_background = SDL_CreateTextureFromSurface(renderer, image);
    SDL_DestroySurface(image);
    image = SDL_LoadPNG("modern-ui/main-menu.png");
    main_menu_width = (float)image->w;
    main_menu_height = (float)image->h;
    main_menu_texture = SDL_CreateTextureFromSurface(renderer, image);
    SDL_DestroySurface(image);
    confirmation_load();
    enabled = true;
    maps_present = SDL_getenv("PROBE_MAPS_READY") != NULL;
    steps = argv + 5;
    step_count = argc - 5;
    /* Left over from skipping the logo movies. */
    bool proceed = true, start = SDL_strcmp(argv[4], "start") == 0;
    page = SDL_strcmp(argv[4], "page") == 0;
    if (!page) probe_key("esc");
    if (!page) proceed = modern_ui_prepare_maps(argv[0]);
    if (start) {
        if (step) probe_fail("the start asked something");
        page = true;
        SDL_FlushEvents(SDL_EVENT_KEY_DOWN, SDL_EVENT_KEY_UP);
    }
    if (page) proceed = probe_page();
    if (step < step_count) probe_fail("the dialog closed early or never opened");
    /* The download goes on behind the game. */
    if (SDL_getenv("PROBE_FINISH")) {
        Uint64 deadline = SDL_GetTicks() + 20000;
        while (modern_hd_download_poll()->state == MODERN_HD_JOB_RUNNING && SDL_GetTicks() < deadline)
            SDL_Delay(5);
    }
    const char* world = "none"; /* this build has no world switch */
#ifdef ARC_HD_SLICE
    world = tig_video_hd_desired() ? "hd" : "classic";
#endif
    printf("{\"proceed\": %s, \"skip_maps\": %d, \"skip_offer\": %d, \"offered\": %d, \"download\": \"%s\", \"code\": %d, \"world\": \"%s\"}\n",
        proceed ? "true" : "false", skip_map_generation, skip_hd_offer, hd_presets_offered,
        states[modern_hd_download_poll()->state], modern_hd_download_poll()->code, world);
    modern_hd_download_stop();
    return 0;
}
