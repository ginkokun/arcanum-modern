/* Draws the character sheet with the game's own code for somebody of magick or of technology. The screen, the
 * heroes and what the sheet says of them are those of tests/sheet_window; check.py builds and reads it, and
 * compares what can be pressed and read. Here is what has no words: the copies, their files and the fittings.
 */
#include <SDL3/SDL.h>
#include <stdint.h>
static int probe_points(int64_t object, int stat);
static Uint32* probe_icon_pixels(int id, void* size);
static void probe_finish(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst);
static void probe_piece(SDL_Texture* sheet, int low);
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

/* The copy of the fittings has only their upper part. */
static void probe_piece(SDL_Texture* sheet, int low) { assert(low <= sheet->h); }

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
            const GamePiece* p = l->layer == LOOK_PIECE ? &game_pieces[l->owner] : l->layer == LOOK_FITTING ? &game_fittings[l->owner] : works ? &game_hero[l->owner] : NULL;
            assert(l->x >= 0 && l->y >= 0 && l->w > 0 && l->h > 0 && l->x + l->w <= GAME_HERO_WIDTH && l->y + l->h <= side->height);
            assert(l->step >= 0 && l->step < SDL_arraysize(APTITUDE_STEPS));
            if (!p) continue;
            const int w = l->w - p->w - 2 * p->edge, h = l->h - p->h - 2 * p->edge;
            assert(w >= 0 && w <= 1 && h >= 0 && h <= 1 && l->left == -p->edge && l->top == -p->edge);
        }
    }
}

static SDL_Texture* plain[COAT_COUNT];

/* Shows the sheet of this one twice, and says how many pictures were loaded for it. */
static int looked_at(int64_t object, int value)
{
    const int former = loads;
    look_update(object);
    const int found = loads - former;
    look_update(object);
    assert(loads == former + found && look_value == value && !look_worn && !target);
    for (int i = 0; i < COAT_COUNT; i++) assert(*look_plain(i) == plain[i] && !look_coats[i] == !look_coats[0]);
    return found;
}

static void probe_event(Uint32 type)
{
    SDL_Event event = { .type = type };
    assert(watching && watching(NULL, &event));
}

/* The pictures are loaded when a side is shown first, and not once more while the sheet stays open. */
static void changes_check(void)
{
    enum { ALL = 3, COLOURS = 2 };
    for (int i = 0; i < COAT_COUNT; i++) plain[i] = *look_plain(i);
    hero(0);
    assert(!looked_at(HERO, 0) && !look_coats[0] && !watching);
    hero(-100);
    assert(looked_at(HERO, -100) == ALL && look_coats[0]);
    hero(-55);
    assert(!looked_at(HERO, -55));
    assert(looked_at(FRIEND, 50) == ALL && looked_at(HERO, -55) == ALL);

    /* While the sheet is drawn the copies lie in place of the plain pictures, and after it these are back. */
    look_wear();
    for (int i = 0; i < COAT_COUNT; i++) assert(look_worn && *look_plain(i) != plain[i] && look_coats[i] == plain[i]);
    look_wear();

    /* A closed sheet gives back what only a change of points needs. */
    aptitude_sheet_rest();
    assert(look_tones[0]);
    look_seen = SDL_GetTicks() - 2001;
    aptitude_sheet_rest();
    assert(!look_tones[0] && !look_tones[1] && look_coats[0] && look_sheet);
    assert(!looked_at(HERO, -55));
    hero(-100);
    assert(looked_at(HERO, -100) == COLOURS);

    /* What the renderer has lost is laid again from the files. */
    static const Uint32 events[] = { SDL_EVENT_RENDER_TARGETS_RESET, SDL_EVENT_RENDER_DEVICE_RESET };
    for (int i = 0; i < SDL_arraysize(events); i++) {
        probe_event(SDL_EVENT_MOUSE_MOTION);
        assert(!looked_at(HERO, -100));
        probe_event(events[i]);
        assert(looked_at(HERO, -100) == ALL && look_coats[0]);
    }

    /* Nothing can be drawn on: the sheet stays plain, and it is not tried in every frame. */
    hero(100);
    no_target = true;
    assert(looked_at(HERO, 100) == ALL && !look_coats[0] && !look_sheet && !look_tones[0]);
    no_target = false;
    hero(50);
    assert(looked_at(HERO, 50) == ALL && look_coats[0]);
    hero(0);
    assert(!looked_at(HERO, 0) && !look_coats[0] && !look_sheet);
    hero(100);
    look_update(HERO);
    aptitude_release();
    assert(!look_value && !look_coats[0] && !look_sheet && !look_tones[0] && !watching);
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
        changes_check();
        work_windows_release();
        game_windows_release();
    }
    hero(atoi(getenv("PROBE_APTITUDE")));
    atexit(after_sheets);
    puts("SCREENS"); /* what the checks above drew is nobody's sheet */
}
