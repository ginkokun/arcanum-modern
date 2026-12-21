/* Actual native scroll branches with synthetic geometry; no SDL or game install. */
static struct {
    bool editor;
} scroll_init_info;
static bool is_scrolling, map_blocked;
/* OBSERVATION */
static void (*scroll_func)(int);
static unsigned gamelib_ping_time, scroll_fps = 30, native_calls;
static int x, y, scroll_speed_x = 20, scroll_speed_y = 10, projected_x, projected_y, rotation, distance;
static int64_t scroll_center;
static struct {
    int width, height;
} scroll_iso_content_rect = { 1720, 720 };
enum { TIG_OK,
    OBJ_F_LOCATION };
enum { SCROLL_DIAG_X = 4,
    SCROLL_DIAG_Y = 2 };
typedef int tig_art_id_t;
typedef struct {
    int width, height;
} TigArtFrameData;
static unsigned tig_timer_between(unsigned prior, unsigned now) { return now - prior; }
static void tig_art_interface_id_create(int art, int a, int b, int c, tig_art_id_t* id)
{
    (void)a;
    (void)b;
    (void)c;
    *id = art;
}
static bool scroll_cursor_art_set(tig_art_id_t art)
{
    (void)art;
    return false;
}
static int tig_art_frame_data(tig_art_id_t art, TigArtFrameData* data)
{
    (void)art;
    (void)data;
    return -1;
}
static void tig_mouse_cursor_set_offset(int cx, int cy)
{
    (void)cx;
    (void)cy;
}
static int scroll_distance_get(void) { return distance; }
static int64_t modern_party_selected(void) { return 1; }
static int64_t obj_field_int64_get(int64_t actor, int field)
{
    assert(actor == 1 && field == OBJ_F_LOCATION);
    return 2;
}
static void location_xy(int64_t loc, int64_t* cx, int64_t* cy)
{
    assert(loc == 2);
    *cx = projected_x;
    *cy = projected_y;
}
static int location_rot(int64_t center, int64_t actor)
{
    assert(center == 3 && actor == 2);
    return rotation;
}
static bool location_at(int cx, int cy, int64_t* loc)
{
    assert(cx == 860 && cy == 360);
    *loc = 3;
    return true;
}
static void location_origin_get(int64_t* ox, int64_t* oy)
{
    *ox = x;
    *oy = y;
}
static void scroll_by(int dx, int dy)
{
    ++native_calls;
    if (!map_blocked) {
        x += dx;
        y += dy;
    }
}
static void custom_scroll(int direction)
{
    (void)direction;
    assert(false);
}
/* NATIVE SCROLL START */
/* BENCH BRIDGE */

int main(void)
{
    const ScrollBenchStep planned = { 24, 12 };
    ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS];
    ScrollBenchObservation obs;
    assert(scroll_bench_steps(steps) && steps[SCROLL_DIRECTION_UP_LEFT].x == planned.x
        && steps[SCROLL_DIRECTION_UP_LEFT].y == planned.y);
    gamelib_ping_time = 29;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_RATE_LIMITED);
    assert(!is_scrolling && !native_calls && !x && !y && obs.branch == SCROLL_BENCH_NATIVE_NONE);
    gamelib_ping_time = 30;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_ATTEMPTED);
    assert(is_scrolling && native_calls == 1 && x == 24 && y == 12);
    assert(obs.branch == SCROLL_BENCH_NATIVE_UNLIMITED && obs.requested.x == 24 && obs.requested.y == 12);
    gamelib_ping_time = 60;
    map_blocked = true;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_ATTEMPTED);
    assert(native_calls == 2 && x == 24 && y == 12);
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, (ScrollBenchStep) { 1, 2 }, &obs) == SCROLL_BENCH_UNAVAILABLE);
    scroll_func = custom_scroll;
    assert(!scroll_bench_steps(steps));
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_UNAVAILABLE);
    scroll_func = NULL;
    scroll_init_info.editor = true;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_UNAVAILABLE);
    assert(native_calls == 2 && x == 24 && y == 12);
    scroll_init_info.editor = false;
    map_blocked = false;
    distance = 8;
    const struct {
        int cx, cy, rot, dx, dy;
        bool h, v;
        ScrollBenchNative branch;
    } cases[] = {
        { 150, 300, 4, 0, 12, true, false, SCROLL_BENCH_NATIVE_BOUNDARY },
        { 800, 0, 4, 24, 0, false, true, SCROLL_BENCH_NATIVE_BOUNDARY },
        { 150, 0, 4, 0, 0, true, true, SCROLL_BENCH_NATIVE_BLOCKED },
        { 150, 0, 7, 24, 12, true, true, SCROLL_BENCH_NATIVE_TOWARD_ANCHOR },
        { 800, 300, 4, 24, 12, false, false, SCROLL_BENCH_NATIVE_INSIDE_PERCEPTION },
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        projected_x = cases[i].cx;
        projected_y = cases[i].cy;
        rotation = cases[i].rot;
        x = y = 0;
        gamelib_ping_time += scroll_fps;
        assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned, &obs) == SCROLL_BENCH_ATTEMPTED);
        assert(x == cases[i].dx && y == cases[i].dy && obs.requested.x == x && obs.requested.y == y);
        assert(obs.branch == cases[i].branch && obs.effective_distance == distance);
        assert(obs.horizontal_limit == cases[i].h && obs.vertical_limit == cases[i].v);
    }
    gamelib_ping_time += scroll_fps;
    scroll_start(SCROLL_DIRECTION_UP_LEFT); // An ordinary call records no bench observation.
    assert(!scroll_bench_observation && x == 48 && y == 24);
    puts("{\"native_scroll_rate_fixture\":\"pass\",\"native_perception_fixture\":\"pass\",\"game_launched\":false}");
}
