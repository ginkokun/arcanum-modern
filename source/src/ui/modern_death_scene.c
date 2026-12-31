#include "ui/modern_death_scene.h"

#include <math.h>

/* The painting is taken apart into layers, and one wind moves what is loose: clouds,
 * leaves, mist, grass and falling leaves. tools/death-scene/export.js makes the pictures.
 * Positions are pixels of the 16:9 painting, 1672 x 941. For wider screens it goes on
 * for 262 pixels on both sides, so x runs from -262 to 1934. */
#define SCENE_W 2196
#define SCENE_H 941
#define SCENE_LEFT (-262)
#define SCENE_MIDDLE 836
#define SKY_H 340

#define WIND .45f /* a light wind; 1 is a windy evening */
#define TURN 6.283f

/* The layers are stored this much brighter, because drawing can only darken them. */
#define STAND_BRIGHT 1.08f
#define LEAF_BRIGHT 1.25f

/* The leaves lie on a mesh of squares, starting at MESH_X, MESH_Y. */
#define MESH_X (-268)
#define MESH_Y (-12)
#define MESH_STEP 10
#define MESH_COLS 222
#define MESH_ROWS 31
#define CORNERS (MESH_COLS * MESH_ROWS)

/* Clouds and mist are small pictures, made anew for every frame and stretched. */
#define CLOUD_W 183
#define CLOUD_H 57
#define MIST_W 275
#define FAR_H 48
#define NEAR_H 52

/* Places in death-front.png. */
#define FRONT_W 2196
#define FRONT_H 793
#define FRONT_BIG_Y 194
#define FRONT_STALKS_Y 401
#define FRONT_MAPS_X 715
#define FRONT_BRIGHT_Y 443
#define FRONT_SHADE_Y 485
#define FRONT_HOLD_Y 544
#define FRONT_DRY_X 940

#define JOINTS 10
#define MAX_BRANCHES 96
#define MAX_STALKS 7
#define BLADE_PARTS 7
#define FIELD_BLADES 1500
#define MAX_BLADES 2600
#define PROFILE 64
#define PROFILE_HALF 8 /* half the width of the widest blade in it, in output pixels */
#define GUSTS 4096
#define LATTICE 128
#define MAX_VERTICES (MAX_BLADES * (BLADE_PARTS + 1) * 2)
#define MAX_INDICES (MAX_BLADES * BLADE_PARTS * 6)

typedef struct Line {
    float bend, hertz;
    int parent;
    float at;
    int points;
    float line[30];
} Line;

#include "ui/modern_death_branches.inc"

/* Bends under a push and swings back with its own stiffness. */
typedef struct Spring {
    float angle, speed, rate, damping;
} Spring;

/* A branch or a stalk is a line of joints that turn more towards the tip. */
typedef struct Branch {
    Spring spring;
    int parent;
    float at, bend, phase, gust;
    float along_x, along_y, half;
    float x[JOINTS], y[JOINTS];
    float now_x[JOINTS], now_y[JOINTS], sine[JOINTS], cosine[JOINTS];
} Branch;

/* A place next to a branch: the piece it belongs to, how far along, and the way to it. */
typedef struct Hold {
    float distance, along, dx, dy, weight;
    int branch, joint;
} Hold;

typedef struct Corner {
    float x, y, loose, phase, hertz;
} Corner;

typedef struct Blade {
    Spring spring;
    float x, y, length, lean, droop, half, gain, phase;
    SDL_FColor root, tip;
} Blade;

static SDL_Thread* preparing;
static SDL_Surface *sky_picture, *leaf_picture, *scene_picture, *front_picture;
static SDL_Texture *sky, *leaves, *scene, *front, *clouds, *far_mist, *near_mist, *profile;

static Branch branches[MAX_BRANCHES], stalks[MAX_STALKS];
static Corner corners[CORNERS];
static Hold holds[CORNERS * 3];
static Blade blades[MAX_BLADES];
static int branch_count, stalk_count, blade_count, leaf_index_count;
static int leaf_indices[(MESH_COLS - 1) * (MESH_ROWS - 1) * 6];

static float gusts[GUSTS], lattice[LATTICE * LATTICE];
static float cloud_light[CLOUD_W * CLOUD_H];
static Uint8 cloud_shade[CLOUD_W * CLOUD_H * 3];
static Uint8 weather_pixels[MIST_W * CLOUD_H * 4];
static float blade_curve[BLADE_PARTS + 1], blade_width[BLADE_PARTS + 1];

static SDL_Vertex vertices[MAX_VERTICES];
static int indices[MAX_INDICES];
static int vertex_count, index_count;

/* Where the scene is on the screen, the moment the scene shows, and the moment of the springs. */
static float scale, left, top;
static double started, moved;
static bool shown;

static float clamped(float v)
{
    return SDL_clamp(v, 0.f, 1.f);
}

static float smooth(float from, float to, float v)
{
    v = clamped((v - from) / (to - from));
    return v * v * (3 - 2 * v);
}

/* The same number between 0 and 1 for the same argument. */
static float chance(double n)
{
    double v = sin(n * 91.7 + 47.3) * 24634.6345;
    return (float)(v - floor(v));
}

static float gust_noise(float x)
{
    float whole = floorf(x), part = x - whole;
    int i = (int)whole;
    part = part * part * (3 - 2 * part);
    return gusts[i & (GUSTS - 1)] * (1 - part) + gusts[(i + 1) & (GUSTS - 1)] * part;
}

static float noise(float x, float y)
{
    float whole_x = floorf(x), whole_y = floorf(y), u = x - whole_x, v = y - whole_y;
    int i = (int)whole_x & (LATTICE - 1), j = (int)whole_y & (LATTICE - 1);
    int next = (i + 1) & (LATTICE - 1), row = j * LATTICE, below = ((j + 1) & (LATTICE - 1)) * LATTICE;
    u = u * u * (3 - 2 * u);
    v = v * v * (3 - 2 * v);
    return (lattice[row + i] * (1 - u) + lattice[row + next] * u) * (1 - v)
        + (lattice[below + i] * (1 - u) + lattice[below + next] * u) * v;
}

static float billows(float x, float y)
{
    float sum = 0, weight = .5f;
    for (int i = 0; i < 5; i++) {
        sum += weight * noise(x, y);
        x = x * 2.03f + 17.1f;
        y = y * 2.03f + 9.2f;
        weight *= .5f;
    }
    return sum;
}

/* A slow breath that crosses the clearing, and small eddies in it. */
static float wind(float x, float y, float t, float phase)
{
    float breath = gust_noise(t * .23f - x / 2600), eddy = gust_noise(t * .9f - x / 420 + y / 300 + phase) - .5f;
    return (.18f + 1.5f * powf(breath, 1.7f)) * (1 + .9f * eddy);
}

static void swing(Spring* s, float push, float dt)
{
    s->speed += (s->rate * s->rate * (push - s->angle) - 2 * s->damping * s->rate * s->speed) * dt;
    s->angle += s->speed * dt;
}

/* The wind blows to the right: what hangs swings right, what stands leans right, what lies flat bobs. */
static void push_branch(Branch* b, float t, float dt)
{
    float eddy = gust_noise(t * 1.1f - b->x[0] / 300 + b->phase * 7) - .5f;
    b->gust = wind(b->x[0], b->y[0], t, b->phase);
    swing(&b->spring, b->bend * WIND * (-b->along_y * (b->gust - .2f) + b->along_x * eddy * .8f), dt);
}

/* Moves all springs to the moment t. From rest, or after a pause, they first catch up with the wind. */
static void advance(double t)
{
    double longest = 1 / 90.;
    if (t - moved > .3) {
        moved = t - 6;
        longest = 1 / 30.;
        for (int i = 0; i < branch_count; i++) branches[i].spring.angle = branches[i].spring.speed = 0;
        for (int i = 0; i < stalk_count; i++) stalks[i].spring.angle = stalks[i].spring.speed = 0;
        for (int i = 0; i < blade_count; i++) blades[i].spring.angle = blades[i].spring.speed = 0;
    }
    while (t - moved > 1e-6) {
        float dt = (float)SDL_min(longest, t - moved);
        moved += dt;
        float now = (float)moved;
        for (int i = 0; i < branch_count; i++) push_branch(&branches[i], now, dt);
        for (int i = 0; i < stalk_count; i++) push_branch(&stalks[i], now, dt);
        for (int i = 0; i < blade_count; i++) {
            Blade* b = &blades[i];
            swing(&b->spring, b->gain * WIND * wind(b->x, b->y, now, b->phase), dt);
        }
    }
}

/* Divides the line into joints at even distances. */
static void make_branch(Branch* b, const Line* line, float dx, float dy, int parent, float phase)
{
    float length[16];
    int last = line->points - 1;
    length[0] = 0;
    for (int i = 1; i <= last; i++) {
        length[i] = length[i - 1] + hypotf(line->line[i * 2] - line->line[i * 2 - 2], line->line[i * 2 + 1] - line->line[i * 2 - 1]);
    }
    for (int k = 0, i = 1; k < JOINTS; k++) {
        float way = length[last] * k / (JOINTS - 1);
        while (i < last && length[i] < way) i++;
        float u = (way - length[i - 1]) / (length[i] - length[i - 1]);
        b->x[k] = dx + line->line[i * 2 - 2] + u * (line->line[i * 2] - line->line[i * 2 - 2]);
        b->y[k] = dy + line->line[i * 2 - 1] + u * (line->line[i * 2 + 1] - line->line[i * 2 - 1]);
    }
    b->along_x = (line->line[last * 2] - line->line[0]) / length[last];
    b->along_y = (line->line[last * 2 + 1] - line->line[1]) / length[last];
    b->spring.rate = TURN * line->hertz;
    b->bend = line->bend;
    b->parent = parent;
    b->at = line->at;
    b->phase = phase;
}

/* The sides are laid from parts of the painting, so the branches there are the same ones, moved. */
static void copy_branches(float dx, float dy, float from, float to)
{
    int copies[SDL_arraysize(branch_lines)];
    for (int i = 0; i < (int)SDL_arraysize(branch_lines); i++) {
        const Line* line = &branch_lines[i];
        float middle = 0;
        for (int k = 0; k < line->points; k++) middle += line->line[k * 2] / line->points;
        copies[i] = -1;
        if (middle < from || middle > to || (line->parent >= 0 && copies[line->parent] < 0)) continue;
        copies[i] = branch_count;
        make_branch(&branches[branch_count], line, dx, dy, line->parent < 0 ? -1 : copies[line->parent], branch_count * 3.1f);
        branches[branch_count++].spring.damping = .14f;
    }
}

static void make_branches(void)
{
    branch_count = stalk_count = 0;
    copy_branches(0, 0, -1e9f, 1e9f);
    copy_branches(-469, -24, 200, 500);
    copy_branches(1084, 0, 540, 870);
    /* The stalks stand in the order of drawing, the far ones first. */
    for (int i = 0; i < MAX_STALKS; i++) {
        bool copy = i == MAX_STALKS - 1;
        const Line* line = &stalk_lines[copy ? 0 : i];
        Branch stalk = { 0 };
        make_branch(&stalk, line, copy ? -469.f : 0.f, copy ? -24.f : 0.f, -1, (100 + i) * 3.1f);
        stalk.spring.damping = .12f;
        stalk.half = line->at;
        int place = stalk_count++;
        while (place > 0 && stalks[place - 1].y[0] > stalk.y[0]) {
            stalks[place] = stalks[place - 1];
            place--;
        }
        stalks[place] = stalk;
    }
}

/* Where every joint of the branch is now, and how far it is turned. */
static void pose(Branch* b)
{
    float turned = 0, x = b->x[0], y = b->y[0];
    if (b->parent >= 0) {
        const Branch* p = &branches[b->parent];
        float way = b->at * (JOINTS - 1);
        int i = SDL_min(JOINTS - 2, (int)way);
        float u = way - i, v = 1 - u;
        float s = p->sine[i] * v + p->sine[i + 1] * u, c = p->cosine[i] * v + p->cosine[i + 1] * u;
        float dx = x - (p->x[i] * v + p->x[i + 1] * u), dy = y - (p->y[i] * v + p->y[i + 1] * u);
        x = p->now_x[i] * v + p->now_x[i + 1] * u + dx * c - dy * s;
        y = p->now_y[i] * v + p->now_y[i + 1] * u + dx * s + dy * c;
        turned = asinf(SDL_clamp(s, -1.f, 1.f));
    }
    for (int k = 0; k < JOINTS; k++) {
        float rest = 1 - (float)k / (JOINTS - 1), angle = turned + b->spring.angle * (1 - rest * rest * rest);
        if (k > 0) {
            float half = 1 - (k - .5f) / (JOINTS - 1), between = turned + b->spring.angle * (1 - half * half * half);
            float s = sinf(between), c = cosf(between), dx = b->x[k] - b->x[k - 1], dy = b->y[k] - b->y[k - 1];
            x += dx * c - dy * s;
            y += dx * s + dy * c;
        }
        b->now_x[k] = x;
        b->now_y[k] = y;
        b->sine[k] = sinf(angle);
        b->cosine[k] = cosf(angle);
    }
}

static Hold nearest(int branch, float x, float y)
{
    const Branch* b = &branches[branch];
    Hold hold = { 0 };
    hold.distance = 1e9f;
    hold.branch = branch;
    for (int i = 0; i < JOINTS - 1; i++) {
        float ex = b->x[i + 1] - b->x[i], ey = b->y[i + 1] - b->y[i];
        float u = clamped(((x - b->x[i]) * ex + (y - b->y[i]) * ey) / (ex * ex + ey * ey));
        float dx = x - b->x[i] - u * ex, dy = y - b->y[i] - u * ey, distance = sqrtf(dx * dx + dy * dy);
        if (distance < hold.distance) {
            hold.distance = distance;
            hold.joint = i;
            hold.along = u;
            hold.dx = dx;
            hold.dy = dy;
        }
    }
    return hold;
}

static const Uint8* map_point(const SDL_Surface* maps, int x, int y)
{
    return (const Uint8*)maps->pixels + y * maps->pitch + x * 4;
}

/* Every corner of the mesh follows the one to three branches next to it. */
static void hang_leaves(const SDL_Surface* picture, const SDL_Surface* maps)
{
    for (int i = 0; i < CORNERS; i++) {
        int column = i % MESH_COLS, row = i / MESH_COLS;
        Corner* corner = &corners[i];
        Hold* hold = &holds[i * 3];
        corner->x = (float)(MESH_X + column * MESH_STEP);
        corner->y = (float)(MESH_Y + row * MESH_STEP);
        corner->loose = map_point(maps, FRONT_MAPS_X + column, FRONT_HOLD_Y + row)[0] / 255.f;
        corner->phase = chance(column * 7.7 + row * 31.3) * TURN;
        corner->hertz = 2.1f + 1.9f * chance(column * 3.1 + row * 17.9);
        if (corner->loose == 0) continue;
        for (int k = 0; k < 3; k++) hold[k].distance = 1e9f;
        for (int k = 0; k < branch_count; k++) {
            Hold found = nearest(k, corner->x, corner->y);
            int place = 3;
            while (place > 0 && hold[place - 1].distance > found.distance) place--;
            if (place == 3) continue;
            for (int m = 2; m > place; m--) hold[m] = hold[m - 1];
            hold[place] = found;
        }
        float sum = 0;
        for (int k = 0; k < 3; k++) {
            hold[k].weight = expf((hold[0].distance - hold[k].distance) / 5);
            if (hold[k].weight < .03f) hold[k].weight = 0;
            sum += hold[k].weight;
        }
        for (int k = 0; k < 3; k++) hold[k].weight /= sum;
    }
    /* Squares without a leaf are left out. */
    leaf_index_count = 0;
    for (int row = 0; row < MESH_ROWS - 1; row++) {
        for (int column = 0; column < MESH_COLS - 1; column++) {
            bool empty = true;
            for (int y = SDL_max(0, row * MESH_STEP - 1); empty && y < SDL_min(picture->h, (row + 1) * MESH_STEP + 1); y++) {
                for (int x = SDL_max(0, column * MESH_STEP - 1); empty && x < SDL_min(picture->w, (column + 1) * MESH_STEP + 1); x++) {
                    empty = map_point(picture, x, y)[3] == 0;
                }
            }
            if (empty) continue;
            int corner = row * MESH_COLS + column;
            leaf_indices[leaf_index_count++] = corner;
            leaf_indices[leaf_index_count++] = corner + 1;
            leaf_indices[leaf_index_count++] = corner + MESH_COLS;
            leaf_indices[leaf_index_count++] = corner + 1;
            leaf_indices[leaf_index_count++] = corner + MESH_COLS + 1;
            leaf_indices[leaf_index_count++] = corner + MESH_COLS;
        }
    }
}

static bool inside(const float* outline, int points, float x, float y)
{
    bool in = false;
    for (int i = 0, j = points - 1; i < points; j = i++) {
        float ax = outline[i * 2], ay = outline[i * 2 + 1], bx = outline[j * 2], by = outline[j * 2 + 1];
        if ((ay > y) != (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) in = !in;
    }
    return in;
}

/* Grows one blade at x, if grass is painted there, in the colours of that grass. The sides
 * of the wide scene are grass everywhere. Near blades are longer and stand closer. */
static void grow_blade(float x, bool sides, const SDL_Surface* maps, int* seed)
{
    static const float grass[] = { 0, 470, 110, 480, 250, 470, 330, 440, 430, 430, 560, 440, 520, 490, 380, 540, 240, 610, 170, 680, 300, 800, 420, 850, 700, 885, 960, 885, 1110, 850, 1250, 760, 1420, 640, 1510, 540, 1500, 430, 1540, 390, 1672, 380, 1672, 941, 0, 941 };
    float y = 505 + 500 * powf(chance((*seed)++ * 1.37), .75f);
    if (!sides && !inside(grass, SDL_arraysize(grass) / 2, x, SDL_min(y, 940.f))) return;
    float close = clamped((y - 480) / 480);
    if (chance((*seed)++ * 1.37) > .35f + .65f * close + (y < 640 ? .25f : 0)) return;
    int column = SDL_clamp((int)((x - SCENE_LEFT) / 12), 0, 182);
    int row = SDL_clamp((int)((SDL_min(y, 925.f) - 10 - 40 * chance((*seed)++ * 1.37) - 448) / 12), 0, 39);
    const Uint8* usual = map_point(maps, FRONT_MAPS_X + column, FRONT_STALKS_Y + row);
    const Uint8* bright = map_point(maps, FRONT_MAPS_X + column, FRONT_BRIGHT_Y + row);
    if (usual[3] == 0 || blade_count == MAX_BLADES) return;
    float r[11];
    for (int i = 0; i < 11; i++) r[i] = chance((*seed)++ * 1.37);
    Blade* b = &blades[blade_count++];
    SDL_zerop(b);
    b->x = x;
    b->y = y;
    b->length = (34 + 176 * close) * (.55f + .75f * r[0]) * (1 - .42f * expf(-(x - 760) * (x - 760) / (420 * 420)));
    b->lean = (r[2] + r[3] + r[4] - 1.5f) * .95f + .1f;
    b->droop = (b->lean > 0 ? 1 : -1) * (.25f + r[5] * r[6]);
    b->half = (.55f + 1.75f * close) * (.6f + .6f * r[7]);
    b->spring.rate = TURN * (.62f + .75f * r[8]) * (1.25f - .35f * close);
    b->spring.damping = .13f + .12f * r[9];
    b->gain = .13f + .13f * r[10];
    b->phase = chance((*seed)++ * 1.37) * 50;
    float light = r[1] > .8f ? 1.35f : .72f + .42f * r[1];
    b->tip = (SDL_FColor) { SDL_min(1, bright[0] / 255.f * light), SDL_min(1, bright[1] / 255.f * light), SDL_min(1, bright[2] / 255.f * light), 1 };
    b->root = (SDL_FColor) { usual[0] / 255.f * .34f, usual[1] / 255.f * .34f, usual[2] / 255.f * .34f, 1 };
}

static int SDLCALL farther(const void* a, const void* b)
{
    float first = ((const Blade*)a)->y, second = ((const Blade*)b)->y;
    return first < second ? -1 : first > second;
}

static void grow_grass(const SDL_Surface* maps)
{
    int seed = 1, tries = 0;
    blade_count = 0;
    for (; tries < 9000 && blade_count < FIELD_BLADES; tries++) grow_blade(-20 + 1712 * chance(seed++ * 1.37), false, maps, &seed);
    for (int i = tries * 524 / 1712; i > 0; i--) {
        float place = chance(seed++ * 1.37) * 524;
        grow_blade(place < 262 ? place - 282 : place + 1430, true, maps, &seed);
    }
    SDL_qsort(blades, blade_count, sizeof(Blade), farther);
    for (int i = 0; i <= BLADE_PARTS; i++) {
        float way = (float)i / BLADE_PARTS;
        blade_curve[i] = powf(way, 1.35f);
        blade_width[i] = powf(1 - way, .62f) * (way < .2f ? .75f + 1.25f * way : 1);
    }
}

static SDL_FPoint on_screen(float x, float y)
{
    SDL_FPoint point = { left + x * scale, top + y * scale };
    return point;
}

static void add_vertex(SDL_FPoint place, SDL_FColor color, float u, float v)
{
    SDL_Vertex* vertex = &vertices[vertex_count++];
    vertex->position = place;
    vertex->color = color;
    vertex->tex_coord.x = u;
    vertex->tex_coord.y = v;
}

/* Two triangles between the last four vertices. */
static void add_square(void)
{
    static const int order[] = { 4, 3, 2, 3, 1, 2 };
    for (int i = 0; i < 6; i++) indices[index_count++] = vertex_count - order[i];
}

static void draw_shapes(SDL_Renderer* renderer, SDL_Texture* texture)
{
    if (index_count > 0) SDL_RenderGeometry(renderer, texture, vertices, vertex_count, indices, index_count);
    vertex_count = index_count = 0;
}

/* Lays a picture, or a part of it, on a place of the scene. */
static void lay(SDL_Renderer* renderer, SDL_Texture* texture, const SDL_FRect* part, float x, float y, float w, float h)
{
    SDL_FPoint place = on_screen(x, y);
    SDL_FRect rect = { place.x, place.y, w * scale, h * scale };
    SDL_RenderTexture(renderer, texture, part, &rect);
}

static Uint8 to_byte(float v)
{
    return (Uint8)(clamped(v) * 255 + .5f);
}

/* Bands of shade and light pass over the sky, the lower ones slower. 0 is shade, 1 is light. */
static void draw_clouds(SDL_Renderer* renderer, float t)
{
    for (int i = 0; i < CLOUD_W * CLOUD_H; i++) {
        float x = SCENE_LEFT + (i % CLOUD_W + .5f) * 12, y = (i / CLOUD_W + .5f) * 6;
        float u = x * .0021f - t * (.085f - .04f * y / 280), v = y * .0125f + .6f * noise(x * .002f - t * .03f, t * .03f);
        float light = smooth(.27f, .66f, .65f * billows(u, v) + .35f * billows(u * 2.1f - t * .05f, v * 2.1f + 4));
        const Uint8* shade = &cloud_shade[i * 3];
        cloud_light[i] = light;
        for (int c = 0; c < 3; c++) weather_pixels[i * 4 + c] = (Uint8)(shade[c] + (255 - shade[c]) * light + .5f);
        weather_pixels[i * 4 + 3] = 255;
    }
    SDL_UpdateTexture(clouds, NULL, weather_pixels, CLOUD_W * 4);
    lay(renderer, sky, NULL, SCENE_LEFT, 0, SCENE_W, SKY_H);
    lay(renderer, clouds, NULL, SCENE_LEFT, 0, SCENE_W, CLOUD_H * 6);
}

static float cloud_over(float x, float y)
{
    float u = SDL_clamp((x - SCENE_LEFT) / 12 - .5f, 0.f, CLOUD_W - 1.01f), v = SDL_clamp(y / 6 - .5f, 0.f, CLOUD_H - 1.01f);
    int i = (int)u, j = (int)v;
    const float* light = &cloud_light[j * CLOUD_W + i];
    u -= i;
    v -= j;
    return (light[0] * (1 - u) + light[1] * u) * (1 - v) + (light[CLOUD_W] * (1 - u) + light[CLOUD_W + 1] * u) * v;
}

/* The leaves keep their shape and turn with the piece of the branch they hang on. Single
 * ones tremble and turn their pale or dark side, stronger in a gust. They darken with the
 * cloud above them. */
static void draw_leaves(SDL_Renderer* renderer, float t, float glow)
{
    for (int i = 0; i < branch_count; i++) pose(&branches[i]);
    for (int i = 0; i < CORNERS; i++) {
        const Corner* corner = &corners[i];
        const Hold* hold = &holds[i * 3];
        float x = corner->x, y = corner->y, light = 1;
        if (corner->loose > 0) {
            float to_x = 0, to_y = 0;
            for (int k = 0; k < 3; k++) {
                if (hold[k].weight == 0) continue;
                const Branch* b = &branches[hold[k].branch];
                int j = hold[k].joint;
                float u = hold[k].along, v = 1 - u;
                float s = b->sine[j] * v + b->sine[j + 1] * u, c = b->cosine[j] * v + b->cosine[j + 1] * u;
                to_x += hold[k].weight * (b->now_x[j] * v + b->now_x[j + 1] * u + hold[k].dx * c - hold[k].dy * s);
                to_y += hold[k].weight * (b->now_y[j] * v + b->now_y[j + 1] * u + hold[k].dx * s + hold[k].dy * c);
            }
            float shake = SDL_min(1.2f, branches[hold[0].branch].gust) * WIND * SDL_min(1.f, (hold[0].joint + hold[0].along) / 3) * corner->loose;
            float angle = t * TURN * corner->hertz + corner->phase;
            x += (to_x - x) * corner->loose + .7f * shake * sinf(angle);
            y += (to_y - y) * corner->loose + .5f * shake * sinf(angle * .83f + 1.3f);
            light += .17f * shake * sinf(angle * .71f + corner->phase);
        }
        light *= (1 + .16f * glow) * (.66f + .4f * cloud_over(corner->x, corner->y)) / LEAF_BRIGHT;
        light = SDL_min(light, 1.f);
        SDL_FColor color = { light, light, light, 1 };
        add_vertex(on_screen(x, y), color, (float)(i % MESH_COLS) / (MESH_COLS - 1), (float)(i / MESH_COLS) / (MESH_ROWS - 1));
    }
    if (leaf_index_count > 0) SDL_RenderGeometry(renderer, leaves, vertices, vertex_count, leaf_indices, leaf_index_count);
    vertex_count = 0;
}

static void draw_mist(SDL_Renderer* renderer, SDL_Texture* mist, float y, int rows, SDL_FColor color)
{
    for (int i = 0; i < MIST_W * rows; i++) {
        float cover = weather_pixels[i * 4 + 3] / 255.f;
        weather_pixels[i * 4] = to_byte(color.r * cover);
        weather_pixels[i * 4 + 1] = to_byte(color.g * cover);
        weather_pixels[i * 4 + 2] = to_byte(color.b * cover);
    }
    SDL_UpdateTexture(mist, NULL, weather_pixels, MIST_W * 4);
    lay(renderer, mist, NULL, SCENE_LEFT, y, MIST_W * 8, rows * 4.f);
}

/* In the hollow behind the trees. */
static void draw_far_mist(SDL_Renderer* renderer, float t, float glow)
{
    for (int i = 0; i < MIST_W * FAR_H; i++) {
        float x = SCENE_LEFT + (i % MIST_W + .5f) * 8, y = 200 + (i / MIST_W + .5f) * 4, height = (y - 296) / 36;
        float band = expf(-height * height);
        weather_pixels[i * 4 + 3] = to_byte(band * .92f * smooth(.32f, .62f, billows(x * .0046f - t * .062f, y * .017f + t * .012f)));
    }
    float light = 1 + .3f * glow;
    SDL_FColor color = { .42f * light, .42f * light, .435f * light, 1 };
    draw_mist(renderer, far_mist, 200, FAR_H, color);
}

/* Over the ground behind the grave, in front of the far trunks. */
static void draw_near_mist(SDL_Renderer* renderer, float t, float glow)
{
    for (int i = 0; i < MIST_W * NEAR_H; i++) {
        float x = SCENE_LEFT + (i % MIST_W + .5f) * 8, y = 290 + (i / MIST_W + .5f) * 4;
        float ground = 425 - 15 * smooth(700, 1400, x);
        float band = smooth(ground - 120, ground - 35, y) * (1 - smooth(ground - 5, ground + 70, y));
        float curl = band > 0 ? billows(x * .0056f - t * .115f, y * .02f + t * .03f + 3.7f * noise(x * .003f - t * .05f, t * .03f)) : 0;
        weather_pixels[i * 4 + 3] = to_byte(band * .66f * smooth(.34f, .66f, curl));
    }
    float light = 1 + .3f * glow;
    SDL_FColor color = { .36f * light, .365f * light, .38f * light, 1 };
    draw_mist(renderer, near_mist, 290, NEAR_H, color);
}

static void add_blade(const Blade* b)
{
    float x = b->x, y = b->y, part = b->length / BLADE_PARTS, bend = b->droop + b->spring.angle * 2.2f;
    for (int i = 0; i <= BLADE_PARTS; i++) {
        float angle = b->lean + bend * blade_curve[i], dx = sinf(angle), dy = -cosf(angle);
        if (i > 0) {
            x += dx * part;
            y += dy * part;
        }
        /* The picture of a blade is a little wider than the blade, for a soft edge of one output pixel. */
        float half = b->half * blade_width[i], wide = half + .8f / scale, tone = SDL_min(1.f, 1.25f * i / BLADE_PARTS);
        float v = (SDL_min(half * scale / PROFILE_HALF, 1.f) * (PROFILE - 1) + .5f) / PROFILE;
        SDL_FColor color = { b->root.r + (b->tip.r - b->root.r) * tone, b->root.g + (b->tip.g - b->root.g) * tone, b->root.b + (b->tip.b - b->root.b) * tone, 1 };
        add_vertex(on_screen(x + dy * wide, y - dx * wide), color, 0, v);
        add_vertex(on_screen(x - dy * wide, y + dx * wide), color, 1, v);
        if (i > 0) add_square();
    }
}

static void draw_stalk(SDL_Renderer* renderer, Branch* b)
{
    pose(b);
    for (int i = 0; i < JOINTS; i++) {
        int before = SDL_max(0, i - 1), after = SDL_min(JOINTS - 1, i + 1);
        float dx = b->x[after] - b->x[before], dy = b->y[after] - b->y[before], length = sqrtf(dx * dx + dy * dy);
        for (int side = -1; side <= 1; side += 2) {
            float nx = -dy / length * b->half * side, ny = dx / length * b->half * side, x = b->x[i] + nx, y = b->y[i] + ny;
            SDL_FColor white = { 1, 1, 1, 1 };
            /* Two pieces of the picture: the left side of the scene, where one stalk begins outside of it, and the right side. */
            bool on_left = b->x[0] < SCENE_MIDDLE;
            float u = on_left ? SDL_max(0.f, x - SCENE_LEFT) : x - 1535 + 556, v = y - 380;
            add_vertex(on_screen(b->now_x[i] + nx * b->cosine[i] - ny * b->sine[i], b->now_y[i] + nx * b->sine[i] + ny * b->cosine[i]),
                white, u / FRONT_W, (v + FRONT_STALKS_Y) / FRONT_H);
        }
        if (i > 0) add_square();
    }
    draw_shapes(renderer, front);
}

/* The blades from far to near, each stalk among those that grow behind and in front of it. */
static void draw_grass(SDL_Renderer* renderer)
{
    int next = 0;
    for (int i = 0; i < blade_count; i++) {
        while (next < stalk_count && blades[i].y > stalks[next].y[0] + 8) {
            draw_shapes(renderer, profile);
            draw_stalk(renderer, &stalks[next++]);
        }
        add_blade(&blades[i]);
    }
    draw_shapes(renderer, profile);
    while (next < stalk_count) draw_stalk(renderer, &stalks[next++]);
}

static float leaf_chance(double leaf, int which)
{
    double v = sin((leaf * 7.3 + which * 13.7) * 127.1 + 311.7) * 43758.5453;
    return (float)(v - floor(v));
}

static void add_dry_leaf(float x, float y, float w, float h, float angle, float flat, int picture, SDL_FColor color)
{
    float s = sinf(angle), c = cosf(angle);
    for (int i = 0; i < 4; i++) {
        float px = i % 2 ? w : -w, py = i / 2 ? h : -h;
        add_vertex(on_screen(x + px * c - py * s, y + (px * s + py * c) * flat), color,
            (FRONT_DRY_X + (picture + i % 2) * 64.f) / FRONT_W, (FRONT_STALKS_Y + i / 2 * 48.f) / FRONT_H);
    }
    add_square();
}

/* Every leaf is torn off, sinks and turns over in the wind, lies for a while where it fell,
 * and is blown away. Those that lie are under the grass, those that fly before it. */
static void draw_dry_leaves(SDL_Renderer* renderer, double t, bool flying)
{
    static const float earth[] = { 440, 560, 560, 500, 700, 452, 780, 470, 880, 476, 960, 430, 1100, 425, 1300, 425, 1330, 470, 1160, 500, 1090, 560, 1110, 610, 1160, 640, 1050, 680, 1040, 770, 960, 760, 880, 720, 790, 720, 700, 690, 620, 690, 560, 680, 480, 680, 440, 640, 380, 660, 360, 610 };
    const double every = .86;
    const float rest = 40, often = .35f + .65f * WIND;
    for (double leaf = floor((t - rest - 14) / every); leaf <= t / every; leaf++) {
        float r[10];
        for (int i = 0; i < 10; i++) r[i] = leaf_chance(leaf, i);
        float age = (float)(t - (leaf + .8 * r[0]) * every), fall = 4.2f + 1.8f * r[3], away = age - fall - rest;
        if (r[9] > often || age < 0 || away > 6 || flying != (age < fall || away > 0)) continue;

        float land = 470 + 400 * powf(r[4], .8f), close = (land - 470) / 400, size = (8 + 4 * r[1]) * (.75f + .85f * close);
        float drift = (260 + 260 * r[5]) * (.6f + .6f * close) * often, way = SDL_min(1.f, age / fall), landing = clamped((way - .86f) / .14f);
        float loose = (1 - landing) * SDL_min(1.f, way * 4), rate = TURN * (.55f + .25f * r[6]), lying = .78f + .2f * r[6];
        float x = -170 + 2030 * r[2] - drift + drift * (way * .75f + .25f * way * way) + 30 * (.7f + close) * loose * sinf(rate * age + 6 * r[7]);
        float y = -30 + (land + 30) * (way + .02f * loose * sinf(2 * rate * age + 1)), above = (1 - way) * (land + 30);
        float tilt = (1 - landing) * cosf(rate * age * (1.2f + .8f * r[7]) + 5 * r[8]) + landing * lying;
        float angle = 6.28f * r[6] + loose * .8f * sinf(rate * age * .9f), flat = .55f + .45f * (1 - landing);
        if (away > 0) {
            x += 45 * away + 70 * away * away;
            above = 26 * fabsf(sinf(away * 3.1f)) * SDL_min(1.f, away);
            y -= above;
            angle += away * 3;
        }
        int picture = SDL_min(3, (int)(r[1] * 4));
        if (above < 60) {
            SDL_FColor shadow = { 0, 0, 0, .55f * (1 - above / 60) };
            add_dry_leaf(x + 1.5f + above * .12f, (away > 0 ? land : y + above) + 2.5f, size * 1.45f * (1 + above * .012f), size * 1.05f * lying * (1 + above * .02f), angle, flat, picture, shadow);
        }
        float light = (tilt > 0 ? 1 : .66f) * (.92f + .1f * r[8]) * (inside(earth, SDL_arraysize(earth) / 2, x, land) ? .8f : .72f) + (1 - landing) * .12f;
        SDL_FColor color = { light, light, light, 1 };
        add_dry_leaf(x, y, size * 1.45f, size * 1.05f * SDL_max(.12f, fabsf(tilt)), angle, flat, picture, color);
    }
    draw_shapes(renderer, front);
}

/* As high as the screen and in the middle of it. 21:9 is a little wider than the scene,
 * so it may grow by 6 %; beyond that its sides fade to black. */
static void place_scene(int width, int height)
{
    float high = (float)height / SCENE_H;
    scale = SDL_clamp((float)width / SCENE_W, high, high * 1.06f);
    left = width / 2.f - SCENE_MIDDLE * scale;
    top = (height - SCENE_H * scale) / 2;
}

static void fade_sides(SDL_Renderer* renderer)
{
    const SDL_FColor black = { 0, 0, 0, 1 }, clear = { 0, 0, 0, 0 };
    for (int side = 0; side < 2; side++) {
        float edge = side ? SCENE_LEFT + SCENE_W : SCENE_LEFT, inward = side ? -1 : 1;
        /* Black from far outside up to the edge, then clearing: grass and leaves reach over the edge. */
        const float columns[] = { edge - inward * 4 * SCENE_W, edge, edge + inward * SCENE_H / 4 };
        for (int i = 0; i < 3; i++) {
            add_vertex(on_screen(columns[i], 0), i < 2 ? black : clear, 0, 0);
            add_vertex(on_screen(columns[i], SCENE_H), i < 2 ? black : clear, 0, 0);
            if (i > 0) add_square();
        }
    }
    SDL_BlendMode mode;
    SDL_GetRenderDrawBlendMode(renderer, &mode);
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
    draw_shapes(renderer, NULL);
    SDL_SetRenderDrawBlendMode(renderer, mode);
}

void modern_death_scene_draw(SDL_Renderer* renderer, int width, int height)
{
    if (!scene || width <= 0 || height <= 0) return;
    /* The evening goes on from the moment it was prepared for. */
    if (!shown) started = moved - SDL_GetTicks() / 1000.0;
    shown = true;
    double now = started + SDL_GetTicks() / 1000.0;
    float t = (float)now, glow = noise(t * .16f, 3) - .5f;
    const SDL_FRect trees = { 0, 0, SCENE_W, 192 }, big = { 0, FRONT_BIG_Y, SCENE_W, 205 };
    place_scene(width, height);
    advance(now);

    draw_clouds(renderer, t);
    draw_leaves(renderer, t, glow);
    /* The light of the gaps in the clouds reaches the ground. */
    float light = (1 + .16f * glow) / STAND_BRIGHT;
    SDL_SetTextureColorModFloat(scene, light, light, light);
    SDL_SetTextureColorModFloat(front, light, light, light);
    lay(renderer, scene, NULL, SCENE_LEFT, 0, SCENE_W, SCENE_H);
    draw_far_mist(renderer, t, glow);
    lay(renderer, front, &trees, SCENE_LEFT, 200, SCENE_W, trees.h);
    draw_near_mist(renderer, t, glow);
    lay(renderer, front, &big, SCENE_LEFT, 290, SCENE_W, big.h);
    draw_dry_leaves(renderer, now, false);
    draw_grass(renderer);
    draw_dry_leaves(renderer, now, true);
    if (left + SCENE_LEFT * scale > .5f) fade_sides(renderer);
}

static void close_pictures(void)
{
    SDL_DestroySurface(sky_picture);
    SDL_DestroySurface(leaf_picture);
    SDL_DestroySurface(scene_picture);
    SDL_DestroySurface(front_picture);
    sky_picture = leaf_picture = scene_picture = front_picture = NULL;
}

void modern_death_scene_release(void)
{
    SDL_WaitThread(preparing, NULL);
    preparing = NULL;
    close_pictures();
    SDL_DestroyTexture(sky);
    SDL_DestroyTexture(leaves);
    SDL_DestroyTexture(scene);
    SDL_DestroyTexture(front);
    SDL_DestroyTexture(clouds);
    SDL_DestroyTexture(far_mist);
    SDL_DestroyTexture(near_mist);
    SDL_DestroyTexture(profile);
    sky = leaves = scene = front = clouds = far_mist = near_mist = profile = NULL;
    shown = false;
}

static SDL_Surface* open_picture(const char* path, int width, int height)
{
    SDL_Surface* png = SDL_LoadPNG(path);
    SDL_Surface* picture = png && png->w == width && png->h == height ? SDL_ConvertSurface(png, SDL_PIXELFORMAT_RGBA32) : NULL;
    SDL_DestroySurface(png);
    if (!picture) SDL_Log("Death scene: %s is not usable; showing the still picture", path);
    return picture;
}

static SDL_Texture* smooth_texture(SDL_Texture* texture, SDL_BlendMode mode)
{
    if (!texture) return NULL;
    SDL_SetTextureScaleMode(texture, SDL_SCALEMODE_LINEAR);
    SDL_SetTextureBlendMode(texture, mode);
    return texture;
}

static SDL_Texture* picture_texture(SDL_Renderer* renderer, SDL_Surface* picture)
{
    return smooth_texture(SDL_CreateTextureFromSurface(renderer, picture), SDL_BLENDMODE_BLEND_PREMULTIPLIED);
}

static SDL_Texture* weather_texture(SDL_Renderer* renderer, int width, int height, SDL_BlendMode mode)
{
    return smooth_texture(SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STREAMING, width, height), mode);
}

/* Across a blade: the shaded and the lit half and a soft edge of one output pixel. The rows are for blades of any width. */
static SDL_Texture* blade_profile(SDL_Renderer* renderer)
{
    static Uint8 pixels[PROFILE * PROFILE * 4];
    for (int i = 0; i < PROFILE * PROFILE; i++) {
        float half = (float)(i / PROFILE) / (PROFILE - 1) * PROFILE_HALF, side = (i % PROFILE + .5f) * 2 / PROFILE - 1;
        float cover = clamped(half + .5f - fabsf(side) * (half + .8f));
        pixels[i * 4] = pixels[i * 4 + 1] = pixels[i * 4 + 2] = to_byte(cover * (side > 0 ? 1 : .69f));
        pixels[i * 4 + 3] = to_byte(cover);
    }
    SDL_Texture* texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, PROFILE, PROFILE);
    if (texture) SDL_UpdateTexture(texture, NULL, pixels, PROFILE * 4);
    return smooth_texture(texture, SDL_BLENDMODE_BLEND_PREMULTIPLIED);
}

/* All that can be done without the renderer. */
static int SDLCALL prepare(void* unused)
{
    (void)unused;
    sky_picture = open_picture("modern-ui/death-sky.png", SCENE_W, SKY_H);
    leaf_picture = open_picture("modern-ui/death-leaves.png", (MESH_COLS - 1) * MESH_STEP, (MESH_ROWS - 1) * MESH_STEP);
    scene_picture = open_picture("modern-ui/death-scene.png", SCENE_W, SCENE_H);
    front_picture = open_picture("modern-ui/death-front.png", FRONT_W, FRONT_H);
    if (!sky_picture || !leaf_picture || !scene_picture || !front_picture) return 0;
    for (int i = 0; i < GUSTS; i++) gusts[i] = chance(i);
    for (int i = 0; i < LATTICE * LATTICE; i++) lattice[i] = chance(i + .5);
    for (int i = 0; i < CLOUD_W * CLOUD_H; i++) {
        SDL_memcpy(&cloud_shade[i * 3], map_point(front_picture, FRONT_MAPS_X + i % CLOUD_W, FRONT_SHADE_Y + i / CLOUD_W), 3);
    }
    make_branches();
    hang_leaves(leaf_picture, front_picture);
    grow_grass(front_picture);
    /* Another moment of the evening every time, but never one without fallen leaves. */
    moved = -1e9;
    advance(60 + SDL_GetTicks() % 60000 / 1000.0);
    /* Edges stay clean when the colour is multiplied by the cover before a picture is stretched. */
    return SDL_PremultiplySurfaceAlpha(leaf_picture, false) && SDL_PremultiplySurfaceAlpha(scene_picture, false)
        && SDL_PremultiplySurfaceAlpha(front_picture, false);
}

void modern_death_scene_prepare(void)
{
    if (!preparing) preparing = SDL_CreateThread(prepare, "Death scene", NULL);
}

void modern_death_scene_load(SDL_Renderer* renderer)
{
    /* Without a graphics card a frame takes so long that the fades, which count frames, would drag on. */
    if (!SDL_strcmp(SDL_GetRendererName(renderer), SDL_SOFTWARE_RENDERER)) {
        modern_death_scene_release();
        return;
    }
    int prepared = 0;
    if (preparing) {
        SDL_WaitThread(preparing, &prepared);
    } else {
        prepared = prepare(NULL);
    }
    preparing = NULL;
    bool ready = prepared == 1;
    if (ready) {
        sky = smooth_texture(SDL_CreateTextureFromSurface(renderer, sky_picture), SDL_BLENDMODE_NONE);
        leaves = picture_texture(renderer, leaf_picture);
        scene = picture_texture(renderer, scene_picture);
        front = picture_texture(renderer, front_picture);
        clouds = weather_texture(renderer, CLOUD_W, CLOUD_H, SDL_BLENDMODE_MOD);
        far_mist = weather_texture(renderer, MIST_W, FAR_H, SDL_BLENDMODE_BLEND_PREMULTIPLIED);
        near_mist = weather_texture(renderer, MIST_W, NEAR_H, SDL_BLENDMODE_BLEND_PREMULTIPLIED);
        profile = blade_profile(renderer);
        ready = sky && leaves && scene && front && clouds && far_mist && near_mist && profile;
        if (!ready) SDL_Log("Death scene: %s; showing the still picture", SDL_GetError());
    }
    close_pictures();
    if (!ready) {
        modern_death_scene_release();
        return;
    }
    /* A renderer takes longest for the first picture. It is drawn here, and cleared away before anything is shown. */
    modern_death_scene_draw(renderer, SCENE_W, SCENE_H);
    SDL_FlushRenderer(renderer);
    shown = false;
}

bool modern_death_scene_ready(void)
{
    return scene != NULL;
}
