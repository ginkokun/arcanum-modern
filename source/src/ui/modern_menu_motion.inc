/* What moves on the menu's table: the clockwork, the watch, the light of the lamp
 * and of the orb, and a little dust. It is drawn over the finished scene, which is
 * a still picture without it. tools/menu-scene/motion.js makes the pictures.
 * Positions are pixels of menu-scene.png at a height of 941. */
#define MENU_TURN 6.283185307179586

typedef struct MenuWheel {
    float x, y;
    int teeth;
    SDL_FRect picture;
} MenuWheel;

/* Places in menu-clockwork.png, 500 wide whatever its resolution. The wheels are lit
 * evenly; the light on them is a picture of its own, because it does not turn.
 * They stand in the order of drawing, those deep in the case first. */
enum { MENU_DEEP, MENU_LOW, MENU_AXLE, MENU_SIDE, MENU_RING, MENU_BIG, MENU_SMALL, MENU_WHEELS };
static const MenuWheel menu_wheels[MENU_WHEELS] = {
    [MENU_DEEP] = { 1272.8781f, 499.1392f, 36, { 328, 0, 92, 92 } },
    [MENU_LOW] = { 1189.1981f, 563.907f, 30, { 422, 0, 78, 78 } },
    [MENU_AXLE] = { 1235, 542.4f, 14, { 398, 258, 42, 42 } },
    [MENU_SIDE] = { 1334.8007f, 539.6f, 40, { 0, 0, 112, 112 } },
    [MENU_RING] = { 1235, 542.4f, 38, { 114, 0, 106, 106 } },
    [MENU_BIG] = { 1200.4f, 595.5f, 32, { 222, 0, 104, 104 } },
    [MENU_SMALL] = { 1201.5999f, 520.0055f, 20, { 328, 258, 68, 68 } },
};
static const SDL_FRect menu_case_back = { 0, 114, 162, 142 }, menu_deep_light = { 164, 258, 162, 142 },
                       menu_back_light = { 164, 114, 162, 142 }, menu_front_light = { 328, 114, 162, 142 },
                       menu_case_front = { 0, 258, 162, 142 }, menu_dial = { 0, 402, 184, 62 },
                       menu_dial_glass = { 186, 402, 184, 62 }, menu_cap = { 442, 258, 8, 8 },
                       menu_mote = { 452, 258, 8, 8 };
static const SDL_FPoint menu_case = { 1156, 488 }, menu_watch = { 1081.2f, 840.5f },
                        menu_lamp_light = { 1011, 273 }, menu_orb_light = { 2116.7f, 283.6f };

static SDL_Texture *menu_clockwork, *menu_lamp, *menu_orb;

static void menu_motion_release(void)
{
    SDL_DestroyTexture(menu_clockwork);
    SDL_DestroyTexture(menu_lamp);
    SDL_DestroyTexture(menu_orb);
    menu_clockwork = menu_lamp = menu_orb = NULL;
}

static void menu_motion_load(void)
{
    menu_clockwork = menu_picture_load("modern-ui/menu-clockwork.png");
    menu_lamp = menu_picture_load("modern-ui/menu-lamp.png");
    menu_orb = menu_picture_load("modern-ui/menu-orb.png");
    if (!menu_clockwork || !menu_lamp || !menu_orb) {
        menu_motion_release();
        return;
    }
    SDL_SetTextureBlendMode(menu_lamp, SDL_BLENDMODE_ADD);
    SDL_SetTextureBlendMode(menu_orb, SDL_BLENDMODE_ADD);
}

/* The ring wheel drives the side wheel and, through a pinion of 13 teeth behind the
 * big wheel, the big and the small one. The small one turns once in 90 seconds. A
 * pinion on the axle of the ring wheel drives the two wheels deep in the case.
 * Angles are clockwise. */
static double menu_meshed(const MenuWheel* driver, const MenuWheel* wheel, double angle)
{
    double toward = atan2(wheel->y - driver->y, wheel->x - driver->x);
    return toward + MENU_TURN / 2 - MENU_TURN / 2 / wheel->teeth + (toward - angle) * driver->teeth / wheel->teeth;
}

static void menu_wheel_angles(double seconds, double* angles)
{
    angles[MENU_RING] = seconds * MENU_TURN / (90 * (38 / 13.0) * (32 / 20.0));
    angles[MENU_SIDE] = menu_meshed(&menu_wheels[MENU_RING], &menu_wheels[MENU_SIDE], angles[MENU_RING]);
    angles[MENU_BIG] = .31 - angles[MENU_RING] * 38 / 13;
    angles[MENU_SMALL] = menu_meshed(&menu_wheels[MENU_BIG], &menu_wheels[MENU_SMALL], angles[MENU_BIG]);
    angles[MENU_AXLE] = angles[MENU_RING];
    angles[MENU_DEEP] = menu_meshed(&menu_wheels[MENU_AXLE], &menu_wheels[MENU_DEEP], angles[MENU_AXLE]);
    angles[MENU_LOW] = menu_meshed(&menu_wheels[MENU_AXLE], &menu_wheels[MENU_LOW], angles[MENU_AXLE]);
}

static SDL_FRect menu_scene_rect(SDL_FRect scene, float x, float y, float w, float h)
{
    float scale = scene.h / 941;
    return (SDL_FRect) { scene.x + x * scale, scene.y + y * scale, w * scale, h * scale };
}

static SDL_FRect menu_clockwork_source(SDL_FRect picture)
{
    float scale = 1;
    SDL_GetTextureSize(menu_clockwork, &scale, NULL);
    scale /= 500;
    return (SDL_FRect) { picture.x * scale, picture.y * scale, picture.w * scale, picture.h * scale };
}

static void draw_menu_part(SDL_FRect scene, SDL_FRect picture, float x, float y, SDL_BlendMode blend, double angle)
{
    SDL_FRect source = menu_clockwork_source(picture), rect = menu_scene_rect(scene, x, y, picture.w, picture.h);
    SDL_SetTextureBlendMode(menu_clockwork, blend);
    SDL_RenderTextureRotated(renderer, menu_clockwork, &source, &rect, fmod(angle, MENU_TURN) * 360 / MENU_TURN, NULL, SDL_FLIP_NONE);
}

/* A wheel is a thick plate: behind its face one sees the sides that look to the lamp,
 * the darker the deeper. They stay on the upper left while the wheel turns. */
static void draw_menu_wheel(SDL_FRect scene, int index, double angle)
{
    static const Uint8 dim[] = { 255, 204, 145, 99 }, lit[] = { 255, 255, 235, 179 };
    const MenuWheel* wheel = &menu_wheels[index];
    for (int depth = 3; depth >= 0; depth--) {
        Uint8 light = index < MENU_SIDE ? dim[depth] : lit[depth];
        SDL_SetTextureColorMod(menu_clockwork, light, light, light);
        draw_menu_part(scene, wheel->picture, wheel->x - wheel->picture.w / 2 - .6f * depth,
            wheel->y - wheel->picture.h / 2 - .38f * depth, SDL_BLENDMODE_BLEND, angle);
    }
}

/* The wheels reach out of the window in the case: its front covers them, and the
 * clip keeps them off everything else. Their light swells with the lamp's, and
 * between them the case stays dark. */
static void draw_menu_clockwork(SDL_FRect scene, double seconds, double lamp)
{
    double angles[MENU_WHEELS];
    menu_wheel_angles(seconds, angles);
    SDL_FRect window = menu_scene_rect(scene, menu_case.x, menu_case.y, menu_case_front.w, menu_case_front.h);
    SDL_Rect old_clip, clip = { (int)ceilf(window.x), (int)ceilf(window.y), 0, 0 };
    clip.w = (int)floorf(window.x + window.w) - clip.x;
    clip.h = (int)floorf(window.y + window.h) - clip.y;
    bool clipped = SDL_RenderClipEnabled(renderer);
    SDL_GetRenderClipRect(renderer, &old_clip);
    SDL_SetRenderClipRect(renderer, &clip);
    draw_menu_part(scene, menu_case_back, menu_case.x, menu_case.y, SDL_BLENDMODE_BLEND, 0);
    for (int i = 0; i < MENU_WHEELS; i++) {
        if (i == MENU_SIDE) draw_menu_part(scene, menu_deep_light, menu_case.x, menu_case.y, SDL_BLENDMODE_MOD, 0);
        if (i == MENU_BIG) draw_menu_part(scene, menu_back_light, menu_case.x, menu_case.y, SDL_BLENDMODE_MOD, 0);
        draw_menu_wheel(scene, i, angles[i]);
    }
    Uint8 light = (Uint8)(235 + 20 * lamp);
    SDL_SetTextureColorMod(menu_clockwork, light, light, light);
    draw_menu_part(scene, menu_front_light, menu_case.x, menu_case.y, SDL_BLENDMODE_MOD, 0);
    SDL_SetTextureColorMod(menu_clockwork, 255, 255, 255);
    draw_menu_part(scene, menu_case_front, menu_case.x, menu_case.y, SDL_BLENDMODE_BLEND, 0);
    SDL_SetRenderClipRect(renderer, clipped ? &old_clip : NULL);
}

/* Hour, minute and second hand, clockwise from twelve. The watch beats five times a second. */
static void menu_watch_angles(const SDL_DateTime* time, double* angles)
{
    double second = time->second + time->nanosecond / 200000000 / 5.0;
    double minute = time->minute + second / 60;
    angles[0] = (time->hour % 12 + minute / 60) * MENU_TURN / 12;
    angles[1] = minute * MENU_TURN / 60;
    angles[2] = second * MENU_TURN / 60;
}

/* A point of the dial, across and along a hand that shows the given angle; the rim is
 * at 1. The watch lies on the table, so its circle is seen in perspective. */
static SDL_FPoint menu_dial_point(double angle, double across, double along, double lift)
{
    double twelve = angle + 12 * MENU_TURN / 360;
    double u = sin(twelve) * along + cos(twelve) * across, v = cos(twelve) * along - sin(twelve) * across;
    double x = 78.1208 * u / (1 + .045 * v), y = -1.0215 - 22.654 * v / (1 + .045 * v) - lift;
    return (SDL_FPoint) { (float)(menu_watch.x + x * cos(.047) + y * sin(.047)),
        (float)(menu_watch.y - x * sin(.047) + y * cos(.047)) };
}

/* A strip between two rows of points with soft edges, since shapes are not smoothed.
 * Without a color it is blued steel, warmer on the side of the lamp. */
static void draw_menu_strip(SDL_FRect scene, SDL_FPoint (*sides)[2], int count, SDL_FPoint offset, const SDL_FColor* color)
{
    static const SDL_FColor warm = { .227f, .141f, .09f, 1 }, steel = { .094f, .078f, .125f, 1 }, cold = { .063f, .063f, .098f, 1 };
    SDL_Vertex corners[6 * 4];
    int order[5 * 3 * 6], used = 0;
    float along_x = sides[count - 1][0].x + sides[count - 1][1].x - sides[0][0].x - sides[0][1].x;
    float along_y = sides[count - 1][0].y + sides[count - 1][1].y - sides[0][0].y - sides[0][1].y;
    float length = hypotf(along_x, along_y);
    SDL_FPoint out = { along_y / length, -along_x / length };
    if ((sides[0][0].x - sides[0][1].x) * out.x + (sides[0][0].y - sides[0][1].y) * out.y < 0)
        out = (SDL_FPoint) { -out.x, -out.y };
    for (int i = 0; i < count; i++) {
        SDL_FPoint a = sides[i][0], b = sides[i][1];
        float inner = fminf(.5f, fabsf((a.x - b.x) * out.x + (a.y - b.y) * out.y) / 2);
        const float reach[] = { .5f, -inner, inner, -.5f };
        for (int j = 0; j < 4; j++) {
            float x = (j < 2 ? a.x : b.x) + out.x * reach[j], y = (j < 2 ? a.y : b.y) + out.y * reach[j];
            float side = SDL_clamp((x - menu_watch.x) / 70, -1.0f, 1.0f), tint = fabsf(side);
            const SDL_FColor* end = side < 0 ? &warm : &cold;
            SDL_FColor c = color ? *color : (SDL_FColor) { steel.r + (end->r - steel.r) * tint,
                steel.g + (end->g - steel.g) * tint, steel.b + (end->b - steel.b) * tint, 1 };
            if (j == 0 || j == 3) c.a = 0;
            SDL_FRect at = menu_scene_rect(scene, x + offset.x, y + offset.y, 0, 0);
            corners[i * 4 + j] = (SDL_Vertex) { { at.x, at.y }, c, { 0, 0 } };
            if (i + 1 == count || j == 3) continue;
            int p = i * 4 + j;
            const int quad[] = { p, p + 1, p + 4, p + 1, p + 5, p + 4 };
            for (int k = 0; k < 6; k++) order[used++] = quad[k];
        }
    }
    SDL_RenderGeometry(renderer, NULL, corners, count * 4, order, used);
}

/* The player's own time. The clean dial covers the painted hands of the still picture,
 * and the gleam of the glass lies over the hands. */
static void draw_menu_watch(SDL_FRect scene)
{
    /* Half width and distance from the axle. */
    static const float spade[][2] = { { .0252f, -.13f }, { .036f, 0 }, { .0223f, .31f }, { .0756f, .36f }, { .054f, .4f }, { 0, .5f } };
    static const float baton[][2] = { { .024f, -.16f }, { .03f, 0 }, { .0225f, .645f }, { 0, .86f } };
    static const SDL_FColor shadow = { .157f, .071f, .031f, .34f }, ink = { .09f, .067f, .055f, .9f };
    SDL_Time now;
    SDL_DateTime time;
    if (!SDL_GetCurrentTime(&now) || !SDL_TimeToDateTime(now, &time, true)) return;
    double angles[3];
    menu_watch_angles(&time, angles);
    draw_menu_part(scene, menu_dial, 989, 809, SDL_BLENDMODE_BLEND, 0);

    /* The small dial of the seconds sits at VI. */
    SDL_FPoint sides[6][2];
    double x = sin(angles[2]), y = cos(angles[2]);
    SDL_FPoint tail = menu_dial_point(0, -.09 * x, -.56 - .09 * y, .4), tip = menu_dial_point(0, .25 * x, -.56 + .25 * y, .4);
    float length = hypotf(tip.x - tail.x, tip.y - tail.y);
    float dx = (tip.y - tail.y) / length * .375f, dy = (tail.x - tip.x) / length * .375f;
    sides[0][0] = (SDL_FPoint) { tail.x + dx, tail.y + dy };
    sides[0][1] = (SDL_FPoint) { tail.x - dx, tail.y - dy };
    sides[1][0] = (SDL_FPoint) { tip.x + dx, tip.y + dy };
    sides[1][1] = (SDL_FPoint) { tip.x - dx, tip.y - dy };
    draw_menu_strip(scene, sides, 2, (SDL_FPoint) { 0, 0 }, &ink);

    /* Both shadows fall away from the lamp, then the hands lie over them. */
    for (int pass = 0; pass < 2; pass++) for (int hand = 0; hand < 2; hand++) {
        const float(*shape)[2] = hand ? baton : spade;
        int count = hand ? 4 : 6;
        float lift = hand ? 1.1f : .7f;
        for (int i = 0; i < count; i++) for (int side = 0; side < 2; side++)
            sides[i][side] = menu_dial_point(angles[hand], side ? shape[i][0] : -shape[i][0], shape[i][1], pass ? lift : 0);
        if (pass) draw_menu_strip(scene, sides, count, (SDL_FPoint) { 0, 0 }, NULL);
        else draw_menu_strip(scene, sides, count, (SDL_FPoint) { lift * 1.1f, lift * .35f }, &shadow);
    }
    SDL_FPoint axle = menu_dial_point(0, 0, 0, 1.2);
    draw_menu_part(scene, menu_cap, axle.x - 4, axle.y - 4, SDL_BLENDMODE_BLEND, 0);
    draw_menu_part(scene, menu_dial_glass, 989, 809, SDL_BLENDMODE_BLEND, 0);
}

/* From 0 to 1 and back: smooth, without a flicker, and never quite the same. */
static double menu_swell(double seconds, double period)
{
    double turn = seconds * MENU_TURN / period;
    return .5 + .5 * (.55 * sin(turn) + .3 * sin(turn / .43 + 1.7) + .15 * sin(turn / .19 + .4));
}

/* The glow pictures are three times as bright as what they add at most. */
static void draw_menu_glow(SDL_FRect scene, SDL_Texture* glow, double strength)
{
    SDL_SetTextureAlphaModFloat(glow, (float)(strength / 3));
    SDL_RenderTexture(renderer, glow, NULL, &scene);
}

/* Four slow clouds inside the glass of the orb, between the dragon and the cup. */
static void draw_menu_mist(SDL_FRect scene, double seconds)
{
    enum { RINGS = 6, SPOKES = 28, POINTS = 1 + RINGS * SPOKES };
    SDL_Vertex points[POINTS];
    int order[(2 * RINGS - 1) * SPOKES * 3], used = 0;
    SDL_FPoint clouds[4];
    for (int i = 0; i < 4; i++) {
        double turn = seconds * .16 * (i % 2 ? 1 : -.7) + i * 1.9;
        clouds[i] = (SDL_FPoint) { (float)(menu_orb_light.x + cos(turn) * 50), (float)(menu_orb_light.y - 28 + sin(turn * 1.3) * 30) };
    }
    for (int p = 0; p < POINTS; p++) {
        int ring = (p + SPOKES - 1) / SPOKES, next = p % SPOKES ? p + 1 : p + 1 - SPOKES;
        float angle = (float)(p * MENU_TURN / SPOKES);
        float x = menu_orb_light.x + cosf(angle) * 92 * ring / RINGS, y = menu_orb_light.y - 28 + sinf(angle) * 56 * ring / RINGS;
        float inside = 1 - (float)(ring * ring) / (RINGS * RINGS);
        SDL_FColor c = { 0, 0, 0, 1 };
        for (int i = 0; i < 4; i++) {
            float size = 44 + 8.0f * i, share = SDL_clamp((size - hypotf(x - clouds[i].x, y - clouds[i].y)) / (size - 2), 0.0f, 1.0f);
            float light = .34f * (i % 2 ? .5f : .45f) * share * share * inside;
            c.r += light * (i % 2 ? .47f : .59f);
            c.g += light * (i % 2 ? .75f : .51f);
            c.b += light;
        }
        SDL_FRect at = menu_scene_rect(scene, x, y, 0, 0);
        points[p] = (SDL_Vertex) { { at.x, at.y }, c, { 0, 0 } };
        if (!ring) continue;
        const int mesh[] = { ring > 1 ? p - SPOKES : 0, p, next, p - SPOKES, next, next - SPOKES };
        for (int k = 0; k < (ring > 1 ? 6 : 3); k++) order[used++] = mesh[k];
    }
    SDL_BlendMode blend;
    SDL_GetRenderDrawBlendMode(renderer, &blend);
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_ADD);
    SDL_RenderGeometry(renderer, NULL, points, POINTS, order, used);
    SDL_SetRenderDrawBlendMode(renderer, blend);
}

/* Six specks drift through the light of the lamp. */
static void draw_menu_dust(SDL_FRect scene, double seconds)
{
    SDL_FRect source = menu_clockwork_source(menu_mote);
    SDL_SetTextureBlendMode(menu_clockwork, SDL_BLENDMODE_ADD);
    SDL_SetTextureColorMod(menu_clockwork, 255, 207, 138);
    for (int i = 0; i < 6; i++) {
        double turn = i * 2.4 + .6, drift = seconds * (.022 + .004 * (i % 3)), reach = 95 + i * 37;
        double x = cos(turn + drift) * reach * 1.25, y = 40 + sin(turn * 1.7 + drift * .8) * reach * .7;
        double share = SDL_max(0, 1 - hypot(x, y) / 430), size = (.75 + .35 * (i % 3)) * 1.3 * 8 / 3;
        SDL_FRect speck = menu_scene_rect(scene, (float)(menu_lamp_light.x + x - size / 2), (float)(menu_lamp_light.y + y - size / 2),
            (float)size, (float)size);
        SDL_SetTextureAlphaModFloat(menu_clockwork, (float)(.36 * share * (.5 + .5 * sin(seconds * .4 + i * 1.9))));
        SDL_RenderTexture(renderer, menu_clockwork, &source, &speck);
    }
    SDL_SetTextureColorMod(menu_clockwork, 255, 255, 255);
    SDL_SetTextureAlphaModFloat(menu_clockwork, 1);
}

static void draw_menu_motion(SDL_FRect scene)
{
    if (!menu_clockwork) return;
    double seconds = SDL_GetTicks() / 1000.0, lamp = menu_swell(seconds, 7);
    draw_menu_clockwork(scene, seconds, lamp);
    draw_menu_watch(scene);
    draw_menu_glow(scene, menu_lamp, lamp);
    draw_menu_glow(scene, menu_orb, menu_swell(seconds + 3, 11));
    draw_menu_mist(scene, seconds);
    draw_menu_dust(scene, seconds);
}
