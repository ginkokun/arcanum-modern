#ifndef ARCANUM_GAME_SCROLL_H_
#define ARCANUM_GAME_SCROLL_H_

#include "game/context.h"
#include "game/location.h"

// Mouse edge speed in percent; an absent preference is the original speed.
#define SCROLL_EDGE_SPEED_KEY "modern edge scroll speed"
#define SCROLL_EDGE_SPEED_DEFAULT 100
#define SCROLL_EDGE_SPEED_MIN 100
#define SCROLL_EDGE_SPEED_MAX 300

typedef enum ScrollSpeed {
    SCROLL_SPEED_SLOW,
    SCROLL_SPEED_NORMAL,
    SCROLL_SPEED_FAST,
    SCROLL_SPEED_VERY_FAST,
} ScrollSpeed;

typedef enum ScrollDirection {
    SCROLL_DIRECTION_UP,
    SCROLL_DIRECTION_UP_RIGHT,
    SCROLL_DIRECTION_RIGHT,
    SCROLL_DIRECTION_DOWN_RIGHT,
    SCROLL_DIRECTION_DOWN,
    SCROLL_DIRECTION_DOWN_LEFT,
    SCROLL_DIRECTION_LEFT,
    SCROLL_DIRECTION_UP_LEFT,
} ScrollDirection;

typedef void (*ScrollFunc)(int direction);

bool scroll_init(GameInitInfo* init_info);
void scroll_exit(void);
void scroll_reset(void);
void scroll_resize(GameResizeInfo* resize_info);
void scroll_update_view(ViewOptions* view_options);
void scroll_speed_set(ScrollSpeed value);
ScrollSpeed scroll_speed_get(void);
void scroll_start(int direction);
void scroll_start_edge(int direction);
int scroll_edge_speed_get(void);
void scroll_stop(void);
#ifdef ARC_BENCH_SCENARIO_LINUX
enum { SCROLL_BENCH_DIRECTIONS = SCROLL_DIRECTION_UP_LEFT + 1 };
typedef struct {
    int x, y;
} ScrollBenchStep;
typedef enum {
    SCROLL_BENCH_UNAVAILABLE,
    SCROLL_BENCH_ATTEMPTED,
    SCROLL_BENCH_RATE_LIMITED,
} ScrollBenchResult;
typedef enum {
    SCROLL_BENCH_NATIVE_NONE,
    SCROLL_BENCH_NATIVE_UNLIMITED,
    SCROLL_BENCH_NATIVE_INSIDE_PERCEPTION,
    SCROLL_BENCH_NATIVE_TOWARD_ANCHOR,
    SCROLL_BENCH_NATIVE_BOUNDARY,
    SCROLL_BENCH_NATIVE_BLOCKED,
} ScrollBenchNative;
typedef struct {
    ScrollBenchNative branch;
    ScrollBenchStep requested;
    int effective_distance;
    bool horizontal_limit, vertical_limit;
} ScrollBenchObservation;

bool scroll_bench_active(void);
void scroll_bench_start(int direction);
bool scroll_bench_steps(ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS]);
ScrollBenchResult scroll_bench_step(ScrollDirection direction, ScrollBenchStep planned, ScrollBenchObservation* observation);
#endif
void scroll_by(int64_t dx, int64_t dy);
void scroll_view_by(int64_t dx, int64_t dy, void (*move)(int64_t dx, int64_t dy));
void scroll_fps_set(int fps);
void scroll_distance_set(int distance);
int scroll_distance_get(void);
void scroll_set_center(int64_t location);
void scroll_set_scroll_func(ScrollFunc func);

#endif /* ARCANUM_GAME_SCROLL_H_ */
