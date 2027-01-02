/* Draws the character sheet with the game's own code for somebody of magick or of technology. The screen, the
 * heroes and what the sheet says of them are those of tests/sheet_window; check.py builds and reads it, and
 * compares what can be pressed and read. Here is what has no words: the copies, their files and the fittings.
 */
#include <SDL3/SDL.h>
#include <stdint.h>
static int probe_points(int64_t object, int stat);
static Uint32* probe_icon_pixels(int id, void* size);
static void probe_finish(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst);
static void probe_load(const char* path);
#include "../sheet_window/probe.c"
#include "../aptitude_look/fakes.h"

/* Light falls no further than the piece it lies on. */
bool SDL_GetRectIntersectionFloat(const SDL_FRect* a, const SDL_FRect* b, SDL_FRect* part)
{
    const float x = fmaxf(a->x, b->x), y = fmaxf(a->y, b->y);
    *part = (SDL_FRect) { x, y, fminf(a->x + a->w, b->x + b->w) - x, fminf(a->y + a->h, b->y + b->h) - y };
    return part->w > 0 && part->h > 0;
}

static bool pictures; /* of the finish are all there */
static int magick, technology;

/* A companion leans as far to the other side: the sheet follows whose it is. */
static int probe_points(int64_t object, int stat)
{
    const bool other = object == FRIEND && pictures && magick + technology > 2; /* fewer points are no leaning */
    assert(object == HERO || object == FRIEND);
    return stat == STAT_MAGICK_POINTS ? (other ? technology : magick) : stat == STAT_TECH_POINTS ? (other ? magick : technology) : 8;
}

static int loads;
static void probe_load(const char* path) { loads += strstr(path, "aptitude") != NULL; }

/* What is laid on the sheet stays on its case. No picture is drawn larger than it is on a sheet of full size
 * times 1.5, and none is out of its shape; only the soft dot of light has any size. */
static int finished;
static void probe_finish(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst)
{
    const float across = dst.w / src.w * GAME_PIECE_SCALE, down = dst.h / src.h * GAME_PIECE_SCALE;
    const SDL_FRect dot = look_value > 0 ? look_find(LOOK_SPARK) : (SDL_FRect) { 0 };
    assert(look_worn && sheet == look_sheet && across > 0 && down > 0);
    assert(src.x > -.01f && src.y > -.01f && src.x + src.w < sheet->w + .01f && src.y + src.h < sheet->h + .01f);
    if (src.x != dot.x || src.y != dot.y) assert(across <= 1.5f && down <= 1.5f && across / down < 1.5f && down / across < 1.5f);
    /* the case is rounded to whole pixels of the screen */
    const float pixel = 1.01f / density;
    if (dst.x < look_box.x - pixel || dst.y < look_box.y - pixel || dst.x + dst.w > look_box.x + look_box.w + pixel || dst.y + dst.h > look_box.y + look_box.h + pixel) {
        fprintf(stderr, "%s: %g %g %g %g of the sheet lies at %g %g %g %g, outside %g %g %g %g\n", opened[scene].name, src.x, src.y, src.w, src.h, dst.x, dst.y, dst.w, dst.h, look_box.x, look_box.y, look_box.w, look_box.h);
        assert(!"a fitting lies outside the case");
    }
    finished++;
}

/* ---- Checks ------------------------------------------------------------------ */

static void hero(int value)
{
    magick = value > 0 ? (value * 10 + 49) / 50 : 0;
    technology = value < 0 ? (-value * 10 + 54) / 55 : 0;
}

/* Everything lies inside its sheet, and what stands for a piece covers that piece with its shade: where the
 * edge of a piece falls inside a pixel, its picture has that pixel too. */
static void sheets_check(void)
{
    for (int i = 0; i < 2; i++) {
        const SheetSide* side = &sheet_sides[i];
        for (int k = 0; k < side->count; k++) {
            const SheetLook* l = &side->rows[k];
            const bool works = l->layer == LOOK_LAID && l->owner >= HERO_WORKS0 && l->owner <= HERO_WORKS3;
            const GamePiece* p = works ? &game_hero[l->owner] : NULL;
            assert(l->x >= 0 && l->y >= 0 && l->w > 0 && l->h > 0 && l->x + l->w <= GAME_HERO_WIDTH && l->y + l->h <= side->height);
            assert(l->step >= 0 && l->step < SDL_arraysize(APTITUDE_STEPS));
            if (!p) continue;
            const int w = l->w - p->w - 2 * p->edge, h = l->h - p->h - 2 * p->edge;
            assert(w >= 0 && w <= 1 && h >= 0 && h <= 1 && l->left == -p->edge && l->top == -p->edge);
        }
    }
}

static SDL_Texture* plain[COAT_COUNT];

/* One frame of the game: the hero's windows, and among them the sheet of this one. Says how many pictures were
 * loaded for it. Whatever is worn, the plain pictures are in their places after it. */
static int game_frame(int64_t object, int value)
{
    const int former = loads;
    aptitude_dress();
    LookSuit* hers = look_worn;
    assert(look_value == (hers ? aptitude_own(HERO) : 0) && !look_worn == !look_suits[LOOK_HERO].coats[0]);
    for (int i = 0; i < COAT_COUNT; i++) assert((*look_plain(i) != plain[i]) == !!hers);
    look_wear(NULL);
    look_wear(look_suit(object));
    assert(look_value == value && !look_worn == !value && !look_sheet == !value);
    for (int i = 0; i < COAT_FITTINGS; i++) assert((*look_plain(i) != plain[i]) == !!value);
    look_wear(hers);
    aptitude_undress();
    assert(!look_worn && !look_sheet && !target);
    for (int i = 0; i < COAT_COUNT; i++) assert(*look_plain(i) == plain[i]);
    return loads - former;
}

/* Shows the sheet of this one twice, and says how many pictures were loaded for it. */
static int looked_at(int64_t object, int value)
{
    const int found = game_frame(object, value);
    assert(!game_frame(object, value));
    return found;
}

static void probe_event(Uint32 type)
{
    SDL_Event event = { .type = type };
    assert(watching && watching(NULL, &event));
}

/* The pictures are loaded when a side is shown first. Nobody's are laid again because somebody else's sheet was open. */
static void changes_check(void)
{
    enum { ALL = 4, COLOURS = 3 };
    SDL_Texture *hers[COAT_COUNT], **coats = look_suits[LOOK_HERO].coats, **others = look_suits[LOOK_OTHER].coats;
    for (int i = 0; i < COAT_COUNT; i++) {
        float width, height;
        plain[i] = *look_plain(i);
        assert(SDL_GetTextureSize(plain[i], &width, &height));
        for (int k = 0; k < 2; k++)
            for (int n = 0; n < window_sides[k].count; n++) {
                const WindowTone* t = &window_sides[k].rows[n];
                assert(t->x >= 0 && t->y >= 0 && t->w > 0 && t->h > 0 && t->x + t->w <= GAME_PIECES_WIDTH && t->y + t->h <= window_sides[k].height);
                if (t->coat == i) assert(t->left >= 0 && t->top >= 0 && t->left + t->w <= width && t->top + t->h <= height);
            }
    }
    hero(0);
    assert(!looked_at(HERO, 0) && !coats[0] && !watching);
    hero(-100);
    assert(looked_at(HERO, -100) == ALL && coats[0]);
    hero(-55);
    assert(!looked_at(HERO, -55));
    memcpy(hers, coats, sizeof(hers));
    assert(looked_at(FRIEND, 50) == ALL && others[0] && !others[COAT_PAPERS] && !others[COAT_SLIP]);
    assert(!looked_at(HERO, -55) && !looked_at(FRIEND, 50) && !memcmp(hers, coats, sizeof(hers)));

    /* What only a change of points needs is given back. */
    look_laid = SDL_GetTicks() - 2001;
    aptitude_undress();
    assert(!look_tones[0][0] && !look_tones[1][0] && coats[0] && others[0] && look_sheets[0] && look_sheets[1]);
    assert(!looked_at(HERO, -55) && !looked_at(FRIEND, 50));
    hero(-100);
    assert(looked_at(HERO, -100) == COLOURS);

    /* So is the sheet of somebody who was not looked at for long. */
    look_suits[LOOK_OTHER].seen = SDL_GetTicks() - 60001;
    aptitude_undress();
    assert(!others[0] && !look_sheets[1] && coats[0] && look_sheets[0]);

    /* What the renderer has lost is laid again from the files. */
    static const Uint32 events[] = { SDL_EVENT_RENDER_TARGETS_RESET, SDL_EVENT_RENDER_DEVICE_RESET };
    for (int i = 0; i < SDL_arraysize(events); i++) {
        probe_event(SDL_EVENT_MOUSE_MOTION);
        assert(!looked_at(HERO, -100));
        probe_event(events[i]);
        assert(looked_at(HERO, -100) == ALL && coats[0]);
    }

    /* Nothing can be drawn on: everything stays plain, and it is not tried in every frame. */
    hero(100);
    no_target = true;
    assert(looked_at(HERO, 0) == ALL && !coats[0] && !look_sheets[1] && !look_tones[1][0]);
    no_target = false;
    hero(50);
    assert(looked_at(HERO, 50) == ALL && coats[0]);
    hero(0);
    assert(!looked_at(HERO, 0) && !coats[0] && !look_sheets[1]);
    hero(100);
    aptitude_dress();
    assert(look_worn);
    aptitude_release();
    assert(!look_value && !look_worn && !coats[0] && !look_sheets[1] && !look_tones[1][0] && !watching);
    for (int i = 0; i < COAT_COUNT; i++) assert(*look_plain(i) == plain[i]);
    loads = 0;
}

static void after_sheets(void)
{
    assert(!look_worn && !target);
    assert(!finished == (aptitude_own(HERO) == 0 || !pictures));
    aptitude_release();
}

/* The main of tests/sheet_window draws the screens. These checks come before and after it. */
__attribute__((constructor)) static void before_sheets(void)
{
    sheets_check();
    pictures = !strstr(getenv("PROBE_WITHOUT"), "aptitude");
    if (pictures) {
        game_windows_load();
        work_windows_load();
        slip_load();
        changes_check();
        slip_release();
        work_windows_release();
        game_windows_release();
    }
    hero(atoi(getenv("PROBE_APTITUDE")));
    atexit(after_sheets);
    puts("SCREENS"); /* what the checks above drew is nobody's sheet */
}
