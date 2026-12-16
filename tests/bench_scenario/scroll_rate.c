/* Native rate gate and direction table; no SDL, display, or game install. */
static struct {
    bool editor;
} scroll_init_info;
static bool is_scrolling, map_blocked, scroll_bench_record_rate, scroll_bench_rate_limited;
static void (*scroll_func)(int);
static unsigned gamelib_ping_time, scroll_fps = 30, native_calls;
static int x, y, scroll_speed_x = 20, scroll_speed_y = 10;
enum { SCROLL_DIAG_X = 4,
    SCROLL_DIAG_Y = 2 };
typedef int tig_art_id_t;
static unsigned tig_timer_between(unsigned prior, unsigned now) { return now - prior; }
static void tig_art_interface_id_create(int art, int a, int b, int c, tig_art_id_t* id)
{
    (void)a;
    (void)b;
    (void)c;
    *id = art;
}
static void scroll_cursor_art_set(tig_art_id_t art) { (void)art; }
static int scroll_distance_get(void) { return 0; }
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
    assert(scroll_bench_steps(steps) && steps[SCROLL_DIRECTION_UP_LEFT].x == planned.x
        && steps[SCROLL_DIRECTION_UP_LEFT].y == planned.y);
    gamelib_ping_time = 29;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned) == SCROLL_BENCH_RATE_LIMITED);
    assert(!is_scrolling && !native_calls && !x && !y);
    gamelib_ping_time = 30;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned) == SCROLL_BENCH_ATTEMPTED);
    assert(is_scrolling && native_calls == 1 && x == 24 && y == 12);
    gamelib_ping_time = 60;
    map_blocked = true;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned) == SCROLL_BENCH_ATTEMPTED);
    assert(native_calls == 2 && x == 24 && y == 12);
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, (ScrollBenchStep) { 1, 2 }) == SCROLL_BENCH_UNAVAILABLE);
    scroll_func = custom_scroll;
    assert(!scroll_bench_steps(steps));
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned) == SCROLL_BENCH_UNAVAILABLE);
    scroll_func = NULL;
    scroll_init_info.editor = true;
    assert(scroll_bench_step(SCROLL_DIRECTION_UP_LEFT, planned) == SCROLL_BENCH_UNAVAILABLE);
    assert(native_calls == 2 && x == 24 && y == 12);
    puts("{\"native_scroll_rate_fixture\":\"pass\",\"game_launched\":false}");
}
