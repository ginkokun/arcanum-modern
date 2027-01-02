/* The finish of the panels over the world follows what the hero has learned: copper, lamps and gauges for
 * technology, old silver, stones and balls for magick. Metal and wood change with every point, fittings come
 * at five steps. Only the look depends on it: nothing here is pressed, read or measured. tools/aptitude-look
 * makes the pictures. Without them, and with a hero between the two, the panels stay as they are.
 *
 * What stands still is laid on world_sheet once, when the points change or the renderer has lost it. What
 * moves is drawn every frame, under all items, figures and letters. */
#include "modern_aptitude_pieces.inc"

enum { APTITUDE_CALM = 10 };
static const int APTITUDE_STEPS[] = { APTITUDE_CALM, 15, 30, 45, 60, 75 };
/* Places on the bottom panel are halves of the picture that bottom_bar_rect measures with. */
static const float APTITUDE_HALVES = 1040, APTITUDE_ROUND = 25.4f, APTITUDE_BALL = 20.32f, APTITUDE_STONE = 50;
static const SDL_FRect APTITUDE_TRAIN = { 71.5f, 18, 30, 58 };
/* The small balls of the top panel, in the places of its former picture, which was so wide. */
static const float APTITUDE_TOP = 1370;
static const SDL_FPoint APTITUDE_BEADS[] = { { 13.5f, 15 }, { 13.5f, 77.5f }, { 463, 15 }, { 884, 15 }, { 1356.5f, 15 }, { 1356.5f, 77.5f } };
static const float APTITUDE_BEAD = 7;
static const SDL_FPoint APTITUDE_ROUNDS[] = { { 242, 28 }, { 802.5f, 28 } }, APTITUDE_STONES[] = { { 233, 136 }, { 810.4f, 136 } };

/* The signs beside the flask are the game's own, from the icons of three colleges. An icon shows its sign in
 * one flat colour: color is that colour, and both points lie on the sign. */
enum { COLLEGE_SIGN_SIDE = 64, COLLEGE_SIGN_COUNT = 6, COLLEGE_SIGN_PANEL = 3 }; /* the panel has the first three, the character sheet all */
static const struct {
    short college, r, g, b, x1, y1, x2, y2;
} APTITUDE_SIGNS[COLLEGE_SIGN_COUNT] = {
    { COLLEGE_FIRE, 121, 0, 0, 32, 40, 43, 22 },
    { COLLEGE_FORCE, 255, 247, 222, 27, 20, 43, 38 },
    { COLLEGE_CONVEYANCE, 228, 199, 241, 29, 29, 35, 55 },
    { COLLEGE_DIVINATION, 37, 19, 2, 23, 15, 24, 42 },
    { COLLEGE_MENTAL, 132, 254, 226, 20, 27, 32, 40 },
    { COLLEGE_SUMMONING, 233, 209, 247, 34, 32, 24, 27 },
};
static const SDL_FRect APTITUDE_SIGN = { 77.5f, 58.5f, 22, 22 }; /* the lowest; each next is 21.5 higher */

static SDL_Texture* aptitude_signs; /* white shapes in a row, or NULL */
static SDL_Texture* aptitude_live; /* NULL: the panels are as they are */
static bool aptitude_laid; /* world_sheet carries a finish */
static bool aptitude_lost, look_lost; /* the renderer has lost what was laid, for the panels and for the windows */
static bool aptitude_watched; /* aptitude_watch hears of it */
static int aptitude; /* what the panels show: 0, or from -100, all technology, to 100, all magick */
static bool aptitude_hint; /* what is drawn lies on a hint over the panel */
static SDL_FRect aptitude_board; /* the panel that is drawn, without its shade, as it lies on the screen */

/* Only the points the hero has spent count. stat_level_get would add the hour, the ground and every spell,
 * and the panels would flicker on the road. */
static int aptitude_own(int64_t pc)
{
    int value = pc ? (50 * stat_base_get(pc, STAT_MAGICK_POINTS) - 55 * stat_base_get(pc, STAT_TECH_POINTS)) / 10 : 0;
    return abs(value) <= APTITUDE_CALM ? 0 : SDL_clamp(value, -100, 100);
}

static const AptitudeSide* aptitude_side(void) { return &aptitude_sides[aptitude > 0]; }

/* 0 before the step is reached, then from a half to all of it at the end of the scale. */
static float aptitude_power_at(int value, int step)
{
    int beyond = abs(value) - APTITUDE_STEPS[step];
    return beyond < 0 ? 0 : 0.5f + 0.5f * beyond / (100 - APTITUDE_STEPS[step]);
}

static float aptitude_power(int step) { return aptitude_power_at(aptitude, step); }

/* The highest step there is at this aptitude. */
static int aptitude_reached(void)
{
    int step = SDL_arraysize(APTITUDE_STEPS) - 1;
    while (step > 0 && abs(aptitude) < APTITUDE_STEPS[step]) step--;
    return step;
}

static SDL_Texture* aptitude_picture(const char* path, int height)
{
    float w = 0, h = 0;
    SDL_Texture* texture = menu_picture_load(path);
    if (texture) SDL_GetTextureSize(texture, &w, &h);
    if (w == WORLD_PIECES_WIDTH && h == height) return texture;
    SDL_DestroyTexture(texture);
    return NULL;
}

static int aptitude_sign_distance(Uint32 color, int sign)
{
    int r = abs((int)(color >> 16 & 255) - APTITUDE_SIGNS[sign].r), g = abs((int)(color >> 8 & 255) - APTITUDE_SIGNS[sign].g), b = abs((int)(color & 255) - APTITUDE_SIGNS[sign].b);
    return SDL_max(r, SDL_max(g, b));
}

/* Writes the shape of a sign: everything of its colour that hangs together with one of its two points. */
static void aptitude_sign_cut(const Uint32* icon, int sign, Uint32* row)
{
    static short queue[COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE];
    static bool seen[COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE];
    int count = 0;
    memset(seen, 0, sizeof(seen));
    for (int k = 0; k < 2; k++) {
        int x = k ? APTITUDE_SIGNS[sign].x2 : APTITUDE_SIGNS[sign].x1, y = k ? APTITUDE_SIGNS[sign].y2 : APTITUDE_SIGNS[sign].y1, best = -1, least = 40;
        for (int i = y - 3; i <= y + 3; i++) {
            for (int j = x - 3; j <= x + 3; j++) {
                int d = aptitude_sign_distance(icon[i * COLLEGE_SIGN_SIDE + j], sign) + 2 * (abs(i - y) + abs(j - x));
                if (d < least) {
                    least = d;
                    best = i * COLLEGE_SIGN_SIDE + j;
                }
            }
        }
        if (best < 0 || seen[best]) continue;
        seen[best] = true;
        queue[count++] = best;
    }
    for (int i = 0; i < count; i++) {
        int at = queue[i], x = at % COLLEGE_SIGN_SIDE, y = at / COLLEGE_SIGN_SIDE, alpha = SDL_clamp((72 - aptitude_sign_distance(icon[at], sign)) * 255 / 48, 0, 255);
        row[y * COLLEGE_SIGN_SIDE * COLLEGE_SIGN_COUNT + sign * COLLEGE_SIGN_SIDE + x] = (Uint32)alpha << 24 | 0xffffff;
        if (alpha < 128 || x < 1 || y < 1 || x > COLLEGE_SIGN_SIDE - 2 || y > COLLEGE_SIGN_SIDE - 2) continue;
        const int next[] = { at - 1, at + 1, at - COLLEGE_SIGN_SIDE, at + COLLEGE_SIGN_SIDE };
        for (int k = 0; k < 4; k++) {
            if (seen[next[k]]) continue;
            seen[next[k]] = true;
            queue[count++] = next[k];
        }
    }
}

static void aptitude_signs_load(void)
{
    Uint32* row = aptitude_signs ? NULL : calloc(COLLEGE_SIGN_SIDE * COLLEGE_SIGN_SIDE * COLLEGE_SIGN_COUNT, sizeof(Uint32));
    if (!row) return;
    for (int i = 0; i < COLLEGE_SIGN_COUNT; i++) {
        tig_art_id_t id;
        TigArtFrameData size;
        Uint32* icon = tig_art_interface_id_create(spell_college_large_icon(APTITUDE_SIGNS[i].college), 0, 0, 0, &id) == TIG_OK ? art_pixels(id, &size) : NULL;
        if (icon && size.width == COLLEGE_SIGN_SIDE && size.height == COLLEGE_SIGN_SIDE) aptitude_sign_cut(icon, i, row);
        free(icon);
    }
    aptitude_signs = rgba_texture(COLLEGE_SIGN_SIDE * COLLEGE_SIGN_COUNT, COLLEGE_SIGN_SIDE, row);
    free(row);
}

/* A laid sheet lives in the memory of the graphics card alone, and no file brings it back. SDL pushes these two
 * events from the renderer, on the thread that draws. A watch hears them whoever takes them from the queue. */
static bool SDLCALL aptitude_watch(void* data, SDL_Event* event)
{
    (void)data;
    if (event->type == SDL_EVENT_RENDER_TARGETS_RESET || event->type == SDL_EVENT_RENDER_DEVICE_RESET) aptitude_lost = look_lost = true;
    return true;
}

static void aptitude_listen(void)
{
    if (!aptitude_watched) aptitude_watched = SDL_AddEventWatch(aptitude_watch, NULL);
}

static void aptitude_sheet_release(void); /* modern_aptitude_windows.inc */

static void aptitude_release(void)
{
    aptitude_sheet_release();
    if (aptitude_watched) SDL_RemoveEventWatch(aptitude_watch, NULL);
    aptitude_watched = aptitude_lost = look_lost = false;
    SDL_DestroyTexture(aptitude_signs);
    aptitude_signs = NULL;
    SDL_DestroyTexture(aptitude_live);
    aptitude_live = NULL;
    aptitude_laid = false;
    aptitude = 0;
}

/* Below the panels their sheet keeps the frame of a face in plain brass, for the hints. */
static SDL_FRect aptitude_brass(void)
{
    const GamePiece* p = &world_pieces[PANEL_EYE];
    return (SDL_FRect) { 1, WORLD_PIECES_HEIGHT + 1, p->w + 2 * p->edge, p->h + 2 * p->edge };
}

/* The frame of whoever lies under the pointer. In the panel it has the metal of the panel, on a hint it is brass. */
static void aptitude_frame(SDL_FRect r)
{
    const GamePiece* p = &world_pieces[PANEL_EYE];
    if (!aptitude_laid || !aptitude_hint) {
        world_piece(PANEL_EYE, r);
        return;
    }
    float x = p->edge * r.w / p->w, y = p->edge * r.h / p->h;
    SDL_FRect src = aptitude_brass(), dst = menu_pixels(r.x - x, r.y - y, r.x + r.w + x, r.y + r.h + y);
    SDL_RenderTexture(renderer, world_sheet, &src, &dst);
}

/* Lays the finish on a copy of the clean sheet. The outline of a panel never changes: its wood and metal
 * only take another colour, whatever their edge lets through. A renderer that cannot do that keeps the plain panels. */
static bool aptitude_lay(SDL_Texture* still)
{
    const GamePiece* eye = &world_pieces[PANEL_EYE];
    SDL_FRect board = { 0, 0, WORLD_PIECES_WIDTH, WORLD_PIECES_HEIGHT }, brass = aptitude_brass();
    /* with the clear line around it, or its edge would take in whatever is there */
    brass = (SDL_FRect) { brass.x - 1, brass.y - 1, brass.w + 2, brass.h + 2 };
    SDL_FRect clean = { eye->x - eye->edge - 1, eye->y - eye->edge - 1, brass.w, brass.h };
    SDL_Texture* sheet = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_TARGET, WORLD_PIECES_WIDTH, (int)(brass.y + brass.h));
    SDL_Texture* target = SDL_GetRenderTarget(renderer);
    if (!sheet || !SDL_SetRenderTarget(renderer, sheet)) {
        SDL_DestroyTexture(sheet);
        return false;
    }
    SDL_SetTextureBlendMode(world_sheet, SDL_BLENDMODE_NONE);
    bool whole = SDL_RenderTexture(renderer, world_sheet, &board, &board) && SDL_RenderTexture(renderer, world_sheet, &clean, &brass);
    SDL_SetTextureBlendMode(world_sheet, SDL_BLENDMODE_BLEND);
    SDL_BlendMode tone = SDL_ComposeCustomBlendMode(SDL_BLENDFACTOR_SRC_ALPHA, SDL_BLENDFACTOR_ONE_MINUS_SRC_ALPHA, SDL_BLENDOPERATION_ADD,
        SDL_BLENDFACTOR_ZERO, SDL_BLENDFACTOR_ONE, SDL_BLENDOPERATION_ADD);
    const AptitudeSide* side = aptitude_side();
    for (int i = 0; i < side->fitting_count; i++) {
        const AptitudeFitting* f = &side->fittings[i];
        const GamePiece* p = &world_pieces[f->panel];
        if (abs(aptitude) < APTITUDE_STEPS[f->step]) continue;
        whole &= SDL_SetTextureBlendMode(still, f->step ? SDL_BLENDMODE_BLEND : tone);
        SDL_SetTextureAlphaModFloat(still, f->step ? 1 : (abs(aptitude) - APTITUDE_CALM) / (100.0f - APTITUDE_CALM));
        SDL_FRect src = { f->x, f->y, f->w, f->h }, dst = { p->x + f->left, p->y + f->top, f->w, f->h };
        whole &= SDL_RenderTexture(renderer, still, &src, &dst);
    }
    if (aptitude >= APTITUDE_STEPS[2]) {
        /* the signs are cut into the wood: a dark cut, and its lower edge catches the light */
        float pixel = world_pieces[PANEL_BOTTOM].w / APTITUDE_HALVES;
        aptitude_signs_load();
        for (int i = 0; i < 2 * COLLEGE_SIGN_PANEL && aptitude_signs; i++) {
            SDL_FRect src = { i / 2 * COLLEGE_SIGN_SIDE, 0, COLLEGE_SIGN_SIDE, COLLEGE_SIGN_SIDE }, at = APTITUDE_SIGN;
            float off = i % 2 ? 0 : 0.5f;
            SDL_FRect dst = { world_pieces[PANEL_BOTTOM].x + (at.x + off) * pixel, world_pieces[PANEL_BOTTOM].y + (at.y - i / 2 * 21.5f + off) * pixel, at.w * pixel, at.h * pixel };
            SDL_SetTextureColorMod(aptitude_signs, i % 2 ? 7 : 120, i % 2 ? 9 : 92, i % 2 ? 20 : 78);
            SDL_SetTextureAlphaModFloat(aptitude_signs, i % 2 ? 0.9f : 0.45f);
            SDL_RenderTexture(renderer, aptitude_signs, &src, &dst);
        }
    }
    SDL_SetRenderTarget(renderer, target);
    if (!whole) {
        SDL_DestroyTexture(sheet);
        return false;
    }
    SDL_SetTextureBlendMode(sheet, SDL_BLENDMODE_BLEND);
    SDL_SetTextureScaleMode(sheet, SDL_SCALEMODE_LINEAR);
    SDL_DestroyTexture(world_sheet);
    world_sheet = sheet;
    return true;
}

/* Called before the panels are drawn; it works only when the points have changed or the laid sheet is lost. */
static void aptitude_update(void)
{
    int value = aptitude_own(player_get_local_pc_obj());
    bool lost = aptitude_laid && aptitude_lost;
    if (!world_sheet || (value == aptitude && !lost)) return;
    if (lost) {
        SDL_DestroyTexture(aptitude_signs);
        aptitude_signs = NULL;
    }
    SDL_Texture* clean = aptitude_laid ? aptitude_picture("modern-ui/world-panels.png", WORLD_PIECES_HEIGHT) : NULL;
    if (aptitude_laid && !clean && !lost) return; /* keep the previous finish intact */
    SDL_DestroyTexture(aptitude_live);
    aptitude_live = NULL;
    if (aptitude_laid) {
        if (!clean) return; /* still lost: retry even if the points stay the same */
        SDL_DestroyTexture(world_sheet);
        world_sheet = clean;
        aptitude_laid = false;
    }
    aptitude = value;
    aptitude_lost = false;
    if (!value) return;
    aptitude_listen();
    SDL_Texture* still = aptitude_picture(aptitude_side()->still, aptitude_side()->still_height);
    if (still) aptitude_live = aptitude_picture(aptitude_side()->live, aptitude_side()->live_height);
    if (aptitude_live) aptitude_laid = aptitude_lay(still);
    if (!aptitude_laid) {
        SDL_DestroyTexture(aptitude_live);
        aptitude_live = NULL;
    }
    SDL_DestroyTexture(still);
}

/* ---- What moves ---- */

static SDL_FRect aptitude_find(int kind)
{
    const AptitudeSide* side = aptitude_side();
    int i = 0;
    while (side->lights[i].kind != kind) i++;
    const AptitudeLight* l = &side->lights[i];
    return (SDL_FRect) { l->x, l->y, l->w, l->h };
}

static SDL_FRect aptitude_place(float x, float y, float w, float h)
{
    float unit = aptitude_board.w / APTITUDE_HALVES;
    return (SDL_FRect) { aptitude_board.x + x * unit, aptitude_board.y + y * unit, w * unit, h * unit };
}

static void aptitude_draw_from(SDL_Texture* sheet, SDL_FRect src, SDL_FRect dst, float light, float alpha)
{
    SDL_SetTextureColorModFloat(sheet, light, light, light);
    SDL_SetTextureAlphaModFloat(sheet, alpha);
    SDL_RenderTexture(renderer, sheet, &src, &dst);
}

static void aptitude_draw(SDL_FRect src, SDL_FRect dst, float light, float alpha) { aptitude_draw_from(aptitude_live, src, dst, light, alpha); }

/* A film lies in cells with an edge of one pixel. Each picture fades into the next, so eight in a second are enough. */
static void aptitude_frames(SDL_Texture* sheet, SDL_FRect film, int columns, int frames, float w, float h, float when, SDL_FRect dst, float light)
{
    int first = (int)when;
    for (int i = 0; i < 2; i++) {
        int n = (first + i) % frames;
        SDL_FRect src = { film.x + n % columns * (w + 2) + 1, film.y + n / columns * (h + 2) + 1, w, h };
        aptitude_draw_from(sheet, src, dst, light, i ? when - first : 1);
    }
}

static void aptitude_film(int kind, int columns, int frames, float w, float h, float when, SDL_FRect dst, float light)
{
    aptitude_frames(aptitude_live, aptitude_find(kind), columns, frames, w, h, when, dst, light);
}

/* A number between 0 and 1 that is always the same for the same n. */
static float aptitude_chance(float n)
{
    double s = sin(n * 127.1) * 43758.5453;
    return (float)(s - floor(s));
}

/* A soft blue dot, r halves of the panel wide. */
static void aptitude_dot(float x, float y, float r, float strength)
{
    aptitude_draw(aptitude_find(LOOK_DOT), aptitude_place(x - r, y - r, 2 * r, 2 * r), 1, strength);
}

static float aptitude_breath(float now, float phase) { return 0.5f + 0.4f * sinf(now * 0.9f + phase) + 0.1f * sinf(now * 2.3f + phase * 3); }

/* How bright a ball is over a flask with so much in it. Nearly empty it only smoulders. */
static float aptitude_ember(float left, float now)
{
    float calm = 0.06f + 0.94f * powf(left, 1.35f);
    if (left < 0.25f) calm += (1 - left * 4) * 0.15f * powf(fmaxf(0, sinf(now * 3.1f)), 6);
    return fminf(1, calm);
}

/* Full to the right, empty to the left; in the red the needle trembles. */
static float aptitude_angle(float left, float now)
{
    float unrest = left < 0.25f ? 2.2f : 1;
    return (20 * left - 10) * 0.216f + unrest * (0.02f * sinf(now * 7.3f) * sinf(now * 1.9f) + 0.012f * sinf(now * 3.1f));
}

static void aptitude_gauge(float x, float y, float angle)
{
    for (int i = 0; i < 2; i++) {
        SDL_FRect src = aptitude_find(i ? LOOK_NEEDLE : LOOK_NEEDLE_SHADE);
        float half = APTITUDE_HALVES / world_pieces[PANEL_BOTTOM].w, off = i ? 0 : 1.5f, foot = APTITUDE_ROUND * 0.64f + 0.5f;
        SDL_FRect dst = aptitude_place(x + off - 1.7f, y + off * 1.1f - foot, src.w * half, src.h * half), middle = aptitude_place(1.7f, foot, 0, 0);
        SDL_FPoint center = { middle.x - aptitude_board.x, middle.y - aptitude_board.y };
        if (i) SDL_SetTextureColorMod(aptitude_live, 92, 19, 13);
        else SDL_SetTextureColorMod(aptitude_live, 25, 14, 5);
        SDL_SetTextureAlphaModFloat(aptitude_live, i ? 1 : 0.5f);
        SDL_RenderTextureRotated(renderer, aptitude_live, &src, &dst, angle * 180 / SDL_PI_F, &center, SDL_FLIP_NONE);
    }
    SDL_FRect cap = aptitude_find(LOOK_CAP);
    float r = cap.w / 2 * APTITUDE_HALVES / world_pieces[PANEL_BOTTOM].w;
    aptitude_draw(cap, aptitude_place(x - r, y - r, 2 * r, 2 * r), 1, 1);
}

/* Now and then a spark jumps from a thorn to the stone. */
static void aptitude_spark(float x, float y, float now, float phase)
{
    float turn = (now + phase * 3.1f) / 5.3f, n = floorf(turn), age = (turn - n) * 5.3f;
    if (age >= 0.34f) return;
    float side = aptitude_chance(n + phase) > 0.5f ? 1 : -1, high = aptitude_chance(n * 3 + phase) > 0.5f ? 1 : -1, seed = floorf(now * 22);
    SDL_FPoint last = { x + side * 11.6f, y + high * 6 }, end = { x + side * 7.5f, y + high * 10 }, from = last;
    for (int i = 1; i <= 4; i++) {
        float t = i / 4.0f;
        SDL_FPoint next = { last.x + (end.x - last.x) * t, last.y + (end.y - last.y) * t };
        if (i < 4) {
            next.x += (aptitude_chance(seed + i * 7) - 0.5f) * 3;
            next.y += (aptitude_chance(seed + i * 13) - 0.5f) * 5;
        }
        for (int k = 0; k < 4; k++) aptitude_dot(from.x + (next.x - from.x) * k / 4, from.y + (next.y - from.y) * k / 4, 1.6f, (1 - age / 0.34f) * 0.9f);
        from = next;
    }
}

/* Light that runs along a root, from the flask to the stone and on to the ball, with a tail behind it. */
static void aptitude_comet(const AptitudeWay* way, float now, float phase, float strength)
{
    float head = fmodf(now * 46 + phase * 53, way->length + 70 + 40 * aptitude_chance(phase));
    for (int i = 0; i < 26; i++) {
        float u = head - i * 1.7f;
        if (u < 0 || u > way->length) continue;
        float at = u / way->length * (way->count - 1);
        int n = SDL_min((int)at, way->count - 2);
        const SDL_FPoint *a = &magick_points[way->first + n], *b = &magick_points[way->first + n + 1];
        float ends = fminf(1, fminf(u / 14, (way->length - u) / 10 + 0.15f)), tail = i ? 0.34f * powf(1 - i / 26.0f, 1.6f) : 0.85f;
        aptitude_dot(a->x + (b->x - a->x) * (at - n), a->y + (b->y - a->y) * (at - n), i ? 2.9f : 3.9f, strength * ends * tail);
    }
}

/* Small sparks that leave a ball and go up. */
static void aptitude_motes(float x, float y, float now, float phase, float strength)
{
    for (int i = 0; i < 4; i++) {
        float turn = now / (3.6f + 2 * aptitude_chance(i + phase)) + aptitude_chance(i * 5 + phase), n = floorf(turn), age = turn - n;
        float a = (aptitude_chance(n * 7 + i + phase) - 0.5f) * 2.4f, r = (0.8f + 0.9f * aptitude_chance(n + i)) * (1 - 0.4f * age);
        aptitude_dot(x + sinf(a) * APTITUDE_BALL * 0.9f + sinf(age * 7 + i) * 2, y - cosf(a) * APTITUDE_BALL * 0.8f - age * 12, r, strength * sinf(age * SDL_PI_F) * 0.85f);
    }
}

/* left is how much there is in the two flasks, from 0 to 1: health, then fatigue. */
static void aptitude_technology(const float* left, float now)
{
    if (aptitude_power(2) > 0)
        aptitude_film(LOOK_TRAIN, 20, 120, 57, 110, now * 8, aptitude_place(APTITUDE_TRAIN.x, APTITUDE_TRAIN.y, APTITUDE_TRAIN.w, APTITUDE_TRAIN.h), 1);
    for (int i = 0; i < 2 && aptitude_power(3) > 0; i++) aptitude_gauge(APTITUDE_ROUNDS[i].x, APTITUDE_ROUNDS[i].y, aptitude_angle(left[i], now));
}

static void aptitude_magick(const float* left, float now)
{
    static float turned[2], before; /* a ball turns more slowly over a flask that runs out */
    float passed = SDL_clamp(now - before, 0, 0.1f), glass = APTITUDE_STONE / 2.8f;
    before = now;
    for (int i = 0; i < 2; i++) {
        float r = APTITUDE_BALL * 1.04f, power = aptitude_power(3);
        turned[i] = fmodf(turned[i] + passed * 9 * (0.3f + 0.7f * left[i]), 96);
        if (power > 0)
            aptitude_film(LOOK_BALL, 16, 96, 80, 80, turned[i] + 84.94f + i * 42.47f, aptitude_place(APTITUDE_ROUNDS[i].x - r, APTITUDE_ROUNDS[i].y - r, 2 * r, 2 * r), (0.38f + 0.62f * power) * aptitude_ember(left[i], now));
    }
    const AptitudeSide* side = aptitude_side();
    float pixel = aptitude_board.w / world_pieces[PANEL_BOTTOM].w;
    for (int i = 0; i < side->light_count && aptitude_power(3) > 0; i++) {
        const AptitudeLight* l = &side->lights[i];
        if (l->kind == LOOK_OVER)
            aptitude_draw((SDL_FRect) { l->x, l->y, l->w, l->h }, (SDL_FRect) { aptitude_board.x + l->left * pixel, aptitude_board.y + l->top * pixel, l->w * pixel, l->h * pixel }, 1, 1);
    }
    for (int i = 0; i < 2 && aptitude_power(1) > 0; i++) {
        float phase = i * 1.37f, power = aptitude_power(1), x = APTITUDE_STONES[i].x, y = APTITUDE_STONES[i].y + 1.7f * sinf(now * 0.85f + phase), h = APTITUDE_STONE;
        SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_ADD);
        aptitude_draw(aptitude_find(LOOK_DOT), aptitude_place(x - h / 2, y - h * 0.66f, h, h * 1.32f), 1, 0.3f * power * (0.75f + 0.25f * aptitude_breath(now, phase)));
        SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_BLEND);
        aptitude_film(LOOK_STONE, 24, 72, 34, 95, now * 6 + phase * 17, aptitude_place(x - glass / 2, y - h / 2, glass, h), 1);
    }
    SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_ADD);
    for (int i = 0; i < 2 && aptitude_power(1) > 0; i++) aptitude_spark(APTITUDE_STONES[i].x, APTITUDE_STONES[i].y + 1.7f * sinf(now * 0.85f + i * 1.37f), now, i * 1.37f);
    for (int i = 0; i < (int)SDL_arraysize(magick_ways) && aptitude_power(4) > 0; i++)
        aptitude_comet(&magick_ways[i], now, (i + 4) * 1.37f, aptitude_power(4) * (0.15f + 0.85f * left[i > 2]));
    for (int i = 0; i < 2 && aptitude_power(3) > 0; i++)
        aptitude_motes(APTITUDE_ROUNDS[i].x, APTITUDE_ROUNDS[i].y, now, (i + 2) * 1.37f, aptitude_power(3) * left[i]);
    /* the signs smoulder one after another, from below */
    if (aptitude_signs) SDL_SetTextureBlendMode(aptitude_signs, SDL_BLENDMODE_ADD);
    for (int i = 0; i < COLLEGE_SIGN_PANEL && aptitude_signs && aptitude_power(2) > 0; i++) {
        SDL_FRect src = { i * COLLEGE_SIGN_SIDE, 0, COLLEGE_SIGN_SIDE, COLLEGE_SIGN_SIDE }, dst = aptitude_place(APTITUDE_SIGN.x, APTITUDE_SIGN.y - i * 21.5f, APTITUDE_SIGN.w, APTITUDE_SIGN.h);
        float wave = fmaxf(0, sinf(now * 1.25f - i * 0.9f));
        SDL_SetTextureColorMod(aptitude_signs, 26, 92, 250);
        SDL_SetTextureAlphaModFloat(aptitude_signs, aptitude_power(2) * (0.42f + 0.58f * wave * wave));
        SDL_RenderTexture(renderer, aptitude_signs, &src, &dst);
    }
    if (aptitude_signs) SDL_SetTextureBlendMode(aptitude_signs, SDL_BLENDMODE_BLEND);
    SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_BLEND);
}

/* What the lamps, the stones and the balls add: to a panel, or to the round faces that lie on the bottom one. */
static void aptitude_lights(int kind, const float* left, float now, int covered)
{
    const AptitudeSide* side = aptitude_side();
    int reached = aptitude_reached();
    float pixel = aptitude_board.w / world_pieces[kind == LOOK_TOP || kind == LOOK_TOP_FACE ? PANEL_TOP : PANEL_BOTTOM].w;
    SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_ADD);
    for (int i = 0; i < side->light_count; i++) {
        const AptitudeLight* l = &side->lights[i];
        float power = l->kind == kind ? aptitude_power(l->step) : 0;
        if (power <= 0 || reached < l->from || reached > l->to || (kind == LOOK_FACE && l->face == covered)) continue;
        if (aptitude < 0) power *= 0.95f + 0.035f * sinf(now * 9.1f + l->step) * sinf(now * 2.3f) + 0.02f * sinf(now * 23);
        else power *= 0.66f + 0.34f * aptitude_breath(now, 0);
        if (aptitude > 0 && l->step == 3) power *= aptitude_ember(left[l->left > world_pieces[PANEL_BOTTOM].w / 2], now);
        aptitude_draw((SDL_FRect) { l->x, l->y, l->w, l->h }, (SDL_FRect) { aptitude_board.x + l->left * pixel, aptitude_board.y + l->top * pixel, l->w * pixel, l->h * pixel }, 1, fminf(1, power));
    }
    SDL_SetTextureBlendMode(aptitude_live, SDL_BLENDMODE_BLEND);
}

static void aptitude_flasks(int64_t vitals, float* left)
{
    left[0] = left[1] = 0;
    if (!vitals || !obj_handle_is_valid(vitals)) return;
    int whole[] = { object_hp_max(vitals), critter_fatigue_max(vitals) }, now[] = { object_hp_current(vitals), critter_fatigue_current(vitals) };
    for (int i = 0; i < 2; i++) left[i] = whole[i] > 0 ? SDL_clamp((float)now[i] / whole[i], 0, 1) : 0;
}

/* rect is where world_piece has just laid a whole panel. */
static void aptitude_lie(int panel, SDL_FRect rect)
{
    const GamePiece* p = &world_pieces[panel];
    float x = p->edge * rect.w / p->w, y = p->edge * rect.h / p->h;
    SDL_FRect whole = menu_pixels(rect.x - x, rect.y - y, rect.x + rect.w + x, rect.y + rect.h + y);
    float pixel = whole.w / (p->w + 2 * p->edge);
    aptitude_board = (SDL_FRect) { whole.x + p->edge * pixel, whole.y + p->edge * pixel, p->w * pixel, p->h * pixel };
}

/* Everything that moves on the top panel. Technology has only rivets and nuts there. */
static void draw_aptitude_top(SDL_FRect rect)
{
    if (!aptitude_live || aptitude < 0) return;
    float now = world_seconds(), power = aptitude_power(4);
    aptitude_lie(PANEL_TOP, rect);
    for (int i = 0; i < (int)SDL_arraysize(APTITUDE_BEADS) && power > 0; i++) {
        float unit = aptitude_board.w / APTITUDE_TOP, r = APTITUDE_BEAD * unit;
        aptitude_film(LOOK_BEAD, 24, 96, 20, 20, now * 9 + i * 42.47f, (SDL_FRect) { aptitude_board.x + APTITUDE_BEADS[i].x * unit - r, aptitude_board.y + APTITUDE_BEADS[i].y * unit - r, 2 * r, 2 * r }, 0.38f + 0.62f * power);
    }
    aptitude_lights(LOOK_TOP, NULL, now, -1);
}

/* The light on the round button at the left of it, once that is drawn. */
static void draw_aptitude_top_face(void)
{
    if (aptitude_live && aptitude > 0) aptitude_lights(LOOK_TOP_FACE, NULL, world_seconds(), -1);
}

/* Everything that moves on the bottom panel. */
static void draw_aptitude_bar(SDL_FRect rect, int64_t vitals)
{
    if (!aptitude_live) return;
    float left[2], now = world_seconds();
    aptitude_lie(PANEL_BOTTOM, rect);
    aptitude_flasks(vitals, left);
    if (aptitude < 0) aptitude_technology(left, now);
    else aptitude_magick(left, now);
    aptitude_lights(LOOK_LIGHT, left, now, -1);
}

/* The light on the faces of the round buttons. In a fight the last of them is under its cover. */
static void draw_aptitude_faces(int64_t vitals, bool combat)
{
    if (!aptitude_live) return;
    float left[2];
    aptitude_flasks(vitals, left);
    aptitude_lights(LOOK_FACE, left, world_seconds(), combat ? 3 : -1);
}

/* The board of the maintained spells in a fight, over what hud_slip has just drawn. Only for a slip in its
 * plain colours: one that is worn (modern_aptitude_windows.inc) has the same wood and metal already. */
static void draw_aptitude_slip(SDL_FRect r)
{
    if (!aptitude_live) return;
    SDL_FRect board = aptitude_find(LOOK_BOARD), end = aptitude_find(LOOK_BOARD_END);
    float tone = (abs(aptitude) - APTITUDE_CALM) / (100.0f - APTITUDE_CALM), right = r.x + r.w, edge = end.w / SLIP_SCALE;
    board.w = (r.w - edge / 2) * SLIP_SCALE; /* the wood goes on under the edge, which fades into it */
    aptitude_draw(board, menu_pixels(r.x, r.y, right - edge / 2, r.y + r.h), 1, tone);
    aptitude_draw(end, menu_pixels(right - edge, r.y, right, r.y + r.h), 1, tone);
}
