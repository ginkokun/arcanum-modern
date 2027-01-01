/* Draws the panels over the world with the game's own code for a hero of magick or of technology. The
 * screen and the party are those of tests/world_panels; check.py builds and reads it, and compares what
 * can be pressed and read. Here is what has no words: the points, the gauges, the signs, the sheets.
 */
#include <SDL3/SDL.h>
#include <stdint.h>
static int probe_points(int64_t pc, int stat);
static Uint32* probe_icon_pixels(int id, void* size);
static void probe_finish(SDL_FRect src, SDL_FRect dst);
static int probe_loads;
#include "../world_panels/probe.c"

static int magick, technology;
static int probe_points(int64_t pc, int stat)
{
    assert(pc == HERO);
    return stat == STAT_MAGICK_POINTS ? magick : stat == STAT_TECH_POINTS ? technology : 8;
}

/* ---- The fakes this finish needs beyond those of the panels ------------------ */

static SDL_Texture* target;
SDL_Texture* SDL_GetRenderTarget(SDL_Renderer* r)
{
    (void)r;
    return target;
}

bool SDL_SetRenderTarget(SDL_Renderer* r, SDL_Texture* texture)
{
    (void)r;
    target = texture;
    return true;
}

SDL_BlendMode SDL_ComposeCustomBlendMode(SDL_BlendFactor a, SDL_BlendFactor b, SDL_BlendOperation c, SDL_BlendFactor d, SDL_BlendFactor e, SDL_BlendOperation f)
{
    (void)a;
    (void)b;
    (void)c;
    (void)d;
    (void)e;
    (void)f;
    return SDL_BLENDMODE_BLEND;
}

bool SDL_SetTextureColorModFloat(SDL_Texture* texture, float r, float g, float b)
{
    assert(r >= 0 && r <= 1 && g >= 0 && g <= 1 && b >= 0 && b <= 1);
    return texture != NULL;
}

static SDL_EventFilter watching;
bool SDL_AddEventWatch(SDL_EventFilter filter, void* data)
{
    assert(filter && !watching && !data);
    watching = filter;
    return true;
}

void SDL_RemoveEventWatch(SDL_EventFilter filter, void* data)
{
    assert(filter == watching && !data);
    watching = NULL;
}

static int finished;
/* The finish of the board of the spells lies on that board and is as large as the picture of a slip. */
static bool slip_finish(SDL_FRect src, SDL_FRect dst)
{
    SDL_FRect board = aptitude_find(LOOK_BOARD), end = aptitude_find(LOOK_BOARD_END), r = maintained_rect;
    bool left = src.x == board.x && src.y == board.y;
    if (!left && (src.x != end.x || src.y != end.y)) return false;
    float pixel = 1.01f / density;
    assert(src.w <= board.w && src.h == board.h && board.h == end.h && board.h == r.h * SLIP_SCALE);
    assert(fabsf(dst.w - src.w / SLIP_SCALE) <= pixel && fabsf(dst.y - r.y) <= pixel && fabsf(dst.h - r.h) <= pixel);
    assert(left ? fabsf(dst.x - r.x) <= pixel && dst.x + dst.w < r.x + r.w : fabsf(dst.x + dst.w - r.x - r.w) <= pixel);
    finished++;
    return true;
}

/* Everything that moves lies on the panel and is drawn as large as its picture, measured on that of the panel:
 * nothing of glass, metal or stone is stretched. Only the soft dot of light has any size. */
static void probe_finish(SDL_FRect src, SDL_FRect dst)
{
    if (slip_finish(src, dst)) return;
    const GamePiece* p = &world_pieces[aptitude_board.w > 8 * aptitude_board.h ? PANEL_TOP : PANEL_BOTTOM];
    float pixel = aptitude_board.w / p->w, across = dst.w / src.w / pixel, down = dst.h / src.h / pixel, edge = (p->edge + 1) * pixel;
    SDL_FRect dot = aptitude > 0 ? aptitude_find(LOOK_DOT) : (SDL_FRect) { 0 };
    assert(across > 0 && down > 0);
    if (src.x != dot.x || src.y != dot.y) assert(across > 0.9f && across < 1.1f && down > 0.9f && down < 1.1f);
    assert(dst.x > aptitude_board.x - edge && dst.x + dst.w < aptitude_board.x + aptitude_board.w + edge);
    assert(dst.y > aptitude_board.y - edge && dst.y + dst.h < aptitude_board.y + aptitude_board.h + edge);
    finished++;
}

/* An icon of our own: the two points of a sign and a bar between them in its colour, and a patch of the
 * same colour that stands apart. */
static Uint32 icon_color(int sign, int x, int y)
{
    int ax = APTITUDE_SIGNS[sign].x1, ay = APTITUDE_SIGNS[sign].y1, bx = APTITUDE_SIGNS[sign].x2, by = APTITUDE_SIGNS[sign].y2;
    bool on = (abs(x - ax) < 2 && y >= SDL_min(ay, by) && y <= SDL_max(ay, by)) || (abs(y - by) < 2 && x >= SDL_min(ax, bx) && x <= SDL_max(ax, bx)) || (x > 50 && y > 56);
    return on ? 0xff000000 | (Uint32)APTITUDE_SIGNS[sign].r << 16 | (Uint32)APTITUDE_SIGNS[sign].g << 8 | (Uint32)APTITUDE_SIGNS[sign].b : 0xff505a50;
}

static bool icons_missing;
static int icons_asked;
static Uint32* probe_icon_pixels(int id, void* size)
{
    for (int i = 0; i < COLLEGE_SIGN_COUNT; i++) {
        if (id != SIGN_ART + spell_college_large_icon(APTITUDE_SIGNS[i].college)) continue;
        icons_asked++;
        if (icons_missing) return NULL;
        Uint32* pixels = malloc(COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE * sizeof(Uint32));
        for (int k = 0; k < COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE; k++) pixels[k] = icon_color(i, k % COLLEGE_SIGN_SIDE, k / COLLEGE_SIGN_SIDE);
        *(TigArtFrameData*)size = (TigArtFrameData) { .width = COLLEGE_SIGN_SIDE, .height = COLLEGE_SIGN_SIDE };
        return pixels;
    }
    assert(!"another icon than those of the three colleges");
    return NULL;
}

int spell_college_large_icon(int college) { return 446 + college; }

/* ---- Checks ------------------------------------------------------------------ */

static void points_check(void)
{
    /* magick, technology, what the panels show */
    static const int cases[][3] = { { 0, 0, 0 }, { 2, 0, 0 }, { 3, 0, 15 }, { 0, 1, 0 }, { 0, 2, -11 }, { 3, 2, 0 }, { 9, 2, 34 }, { 2, 9, -39 },
        { 20, 0, 100 }, { 40, 0, 100 }, { 0, 20, -100 }, { 0, 40, -100 } };
    for (int i = 0; i < SDL_arraysize(cases); i++) {
        magick = cases[i][0];
        technology = cases[i][1];
        assert(aptitude_own(HERO) == cases[i][2]);
    }
    assert(aptitude_own(0) == 0);
    for (int side = -1; side < 2; side += 2) {
        for (int step = 1; step < SDL_arraysize(APTITUDE_STEPS); step++) {
            float last = 0;
            for (int value = APTITUDE_CALM + 1; value <= 100; value++) {
                aptitude = side * value;
                float power = aptitude_power(step);
                assert((power > 0) == (value >= APTITUDE_STEPS[step]) && power >= last && power <= 1);
                last = power;
            }
            assert(last > 0.999f);
            aptitude = side * APTITUDE_STEPS[step];
            assert(aptitude_reached() == step);
            aptitude -= side;
            assert(aptitude_reached() == step - 1);
        }
    }
    aptitude = 0;
}

/* The more there is in a flask, the further right the needle and the brighter the ball. */
static void gauges_check(void)
{
    for (float now = 0; now < 40; now += 0.37f) {
        float angle = -10, light = 0;
        for (int left = 0; left <= 10; left++) {
            float next = aptitude_angle(left / 10.0f, now), glow = aptitude_ember(left / 10.0f, now);
            assert(next > angle && fabsf(next) < 2.35f && glow > 0 && glow <= 1);
            if (left > 2) assert(glow > light);
            angle = next;
            light = glow;
        }
        assert(aptitude_angle(0, now) < -2 && aptitude_angle(1, now) > 2 && aptitude_ember(0, now) < 0.25f && aptitude_ember(1, now) > 0.99f);
    }
}

/* A sign is what hangs together with its points; the patch apart and the ground are not. */
static void signs_cut_check(void)
{
    static Uint32 row[COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE * COLLEGE_SIGN_COUNT];
    for (int i = 0; i < COLLEGE_SIGN_COUNT; i++) {
        TigArtFrameData size;
        Uint32* icon = probe_icon_pixels(SIGN_ART + spell_college_large_icon(APTITUDE_SIGNS[i].college), &size);
        aptitude_sign_cut(icon, i, row);
        for (int k = 0; k < COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE; k++) {
            int x = k % COLLEGE_SIGN_SIDE, y = k / COLLEGE_SIGN_SIDE;
            bool on = icon[k] != 0xff505a50 && !(x > 50 && y > 56);
            assert(row[y * COLLEGE_SIGN_SIDE * COLLEGE_SIGN_COUNT + i * COLLEGE_SIGN_SIDE + x] >> 24 == (on ? 255 : 0));
        }
        free(icon);
    }
}

/* Every piece lies inside its sheet, and on the panel with the edge that world_part draws. */
static void sheets_check(void)
{
    for (int i = 0; i < 2; i++) {
        const AptitudeSide* side = &aptitude_sides[i];
        int step = 0;
        for (int k = 0; k < side->fitting_count; k++) {
            const AptitudeFitting* f = &side->fittings[k];
            const GamePiece* p = &world_pieces[f->panel];
            assert(f->step >= step && f->step < SDL_arraysize(APTITUDE_STEPS));
            step = f->step;
            assert(f->x > 0 && f->y > 0 && f->x + f->w < WORLD_PIECES_WIDTH && f->y + f->h < side->still_height);
            assert(f->left >= -p->edge && f->top >= -p->edge && f->left + f->w <= p->w + p->edge && f->top + f->h <= p->h + p->edge);
            if (!step) assert(f->w == p->w + 2 * p->edge && f->h == p->h + 2 * p->edge);
        }
        for (int k = 0; k < side->light_count; k++) {
            const AptitudeLight* l = &side->lights[k];
            assert(l->x > 0 && l->y > 0 && l->x + l->w < WORLD_PIECES_WIDTH && l->y + l->h < side->live_height);
            assert(l->step <= l->from && l->from <= l->to && l->to < SDL_arraysize(APTITUDE_STEPS));
            /* No lamp lights what is not there yet. The pipes of technology are traced and bring their own light. */
            int panel = l->kind == LOOK_LIGHT ? PANEL_BOTTOM : l->kind == LOOK_TOP ? PANEL_TOP : -1;
            for (int j = 0; j < side->fitting_count; j++) {
                const AptitudeFitting* f = &side->fittings[j];
                if (f->panel != panel || f->step <= l->from || f->step > l->to || (!i && f->step == 4)) continue;
                assert(f->left >= l->left + l->w || f->left + f->w <= l->left || f->top >= l->top + l->h || f->top + f->h <= l->top);
            }
        }
    }
    const AptitudeWay* last = &magick_ways[SDL_arraysize(magick_ways) - 1];
    assert(last->first + last->count == SDL_arraysize(magick_points));
}

static void hero(int value)
{
    magick = value > 0 ? (value * 10 + 49) / 50 : 0;
    technology = value < 0 ? (-value * 10 + 54) / 55 : 0;
}

/* Three frames with the same points: how many pictures they load. */
static int probe_frames(void)
{
    int former = probe_loads;
    for (int frame = 0; frame < 3; frame++) aptitude_update();
    return probe_loads - former;
}

static void probe_event(Uint32 type)
{
    SDL_Event event = { .type = type };
    assert(watching && watching(NULL, &event));
}

/* What the renderer has lost is laid again from the files, once for all that was lost until then. */
static void lost_check(void)
{
    static const Uint32 events[] = { SDL_EVENT_RENDER_TARGETS_RESET, SDL_EVENT_RENDER_DEVICE_RESET };
    enum { CLEAN_STILL_LIVE = 3 };
    assert(aptitude == 100 && aptitude_laid && !probe_frames());
    for (int i = 0; i < SDL_arraysize(events); i++) {
        probe_event(SDL_EVENT_MOUSE_MOTION);
        probe_event(SDL_EVENT_WINDOW_RESIZED);
        assert(!probe_frames());
        for (int times = 1; times <= 2; times++) {
            icons_asked = 0;
            for (int k = 0; k < times; k++) probe_event(events[i]);
            assert(probe_frames() == CLEAN_STILL_LIVE && icons_asked == COLLEGE_SIGN_COUNT && !probe_frames());
            assert(aptitude == 100 && aptitude_laid && aptitude_live && aptitude_signs && !target);
        }
    }
    /* New points in the same frame: still once. */
    probe_event(events[0]);
    hero(-100);
    assert(probe_frames() == CLEAN_STILL_LIVE && aptitude == -100 && aptitude_laid);
    /* Plain panels are a picture like all others, and nothing of ours is lost with them. */
    hero(0);
    aptitude_update();
    probe_event(events[0]);
    assert(!probe_frames() && !aptitude_laid);
    hero(100);
    assert(probe_frames() == CLEAN_STILL_LIVE - 1 && aptitude_laid);
}

/* The sheets are loaded when the points change and not once more. */
static void changes_check(void)
{
    static const int values[] = { 0, -100, -55, 50, 0 };
    FILE* lines = stdout;
    stdout = fopen("/dev/null", "w");
    assert(stdout);
    world_panels_load();
    SDL_Texture* first = world_sheet;
    aptitude_update();
    assert(world_sheet == first && !probe_loads);
    for (int i = 1; i < SDL_arraysize(values); i++) {
        int former = probe_loads;
        hero(values[i]);
        aptitude_update();
        assert(world_sheet && probe_loads > former && !aptitude_live == !values[i] && !target);
        former = probe_loads;
        for (int frame = 0; frame < 3; frame++) aptitude_update();
        assert(probe_loads == former);
    }
    /* Without the icons of the game there are no signs, and all else is there. */
    SDL_DestroyTexture(aptitude_signs);
    aptitude_signs = NULL;
    icons_missing = true;
    icons_asked = 0;
    hero(100);
    aptitude_update();
    icons_missing = false;
    assert(icons_asked == COLLEGE_SIGN_COUNT && aptitude_laid && aptitude_live);
    lost_check();
    /* In the panel the frame of a face is a piece with the metal of the panel. On a hint it is another one, in brass. */
    for (int i = 0; i < 2; i++) {
        laid_count = 0;
        aptitude_hint = i;
        aptitude_frame((SDL_FRect) { 500, 500, 45, 54.4f });
        assert(laid_count == !i);
    }
    aptitude_hint = laid_count = 0;
    SDL_FRect brass = aptitude_brass();
    assert(brass.x >= 1 && brass.y > WORLD_PIECES_HEIGHT && brass.x + brass.w < world_sheet->w && brass.y + brass.h < world_sheet->h);
    /* If the clean sheet cannot be read again, the panels stay as they are until it can. */
    char* without = strdup(getenv("PROBE_WITHOUT"));
    setenv("PROBE_WITHOUT", "modern-ui/world-panels.png", 1);
    first = world_sheet;
    hero(-100);
    aptitude_update();
    assert(world_sheet == first && aptitude_laid && !aptitude_live);
    setenv("PROBE_WITHOUT", without, 1);
    free(without);
    hero(0);
    aptitude_update();
    assert(world_sheet && !aptitude_laid && !aptitude_live);
    aptitude_release();
    world_panels_release();
    assert(!aptitude && !aptitude_laid && !aptitude_live && !aptitude_signs && !watching);
    probe_loads = 0;
    fclose(stdout);
    stdout = lines;
}

static bool pictures;
static void after_panels(void)
{
    /* What is missing is not asked for again in every frame. */
    assert(probe_loads <= 2);
    assert(!finished == (aptitude_own(HERO) == 0 || !pictures));
}

/* The main of tests/world_panels draws the screens. These checks come before and after it. */
__attribute__((constructor)) static void before_panels(void)
{
    points_check();
    gauges_check();
    signs_cut_check();
    sheets_check();
    pictures = !strstr(getenv("PROBE_WITHOUT"), "aptitude");
    hero(0);
    game_windows_load();
    if (*getenv("PROBE_CHANGES")) changes_check();
    game_windows_release();
    hero(atoi(getenv("PROBE_APTITUDE")));
    atexit(after_panels);
}
