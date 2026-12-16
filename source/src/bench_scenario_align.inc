/* Bench only: precompute an exact route in the rectangle between load and reference.
 * Use the real native deltas. Edges/perception limits are checked after each call;
 * the algebraic route's existence does not prove that the loaded map permits it. */
enum { SC_ALIGN_DISTANCE = 2048,
    SC_ALIGN_CLOCK_BATCH = 64 };
#define SC_ALIGN_TIME_NS UINT64_C(20000000000)
#define SC_ALIGN_NO_PROGRESS_NS UINT64_C(2000000000)

typedef struct {
    ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS];
    uint8_t* route;
    unsigned count, next;
    int64_t x, y, target_x, target_y, min_x, max_x, min_y, max_y;
    uint64_t start, progress, deadline;
    struct {
        unsigned route_step;
        ScrollDirection direction;
        ScrollBenchStep predicted, observed;
        ScrollBenchObservation native;
    } mismatch;
} ScenarioAlign;

static uint64_t scenario_now(void);

static const char* scenario_align_timeout(const ScenarioAlign* align, uint64_t now)
{
    if (!now || now < align->start) return "monotonic_clock_unavailable";
    if (now >= align->deadline) return "time_limit";
    if (now - align->start >= SC_ALIGN_TIME_NS) return "align_time_limit";
    return NULL;
}

static unsigned scenario_align_gcd(unsigned a, unsigned b)
{
    while (b) {
        unsigned rest = a % b;
        a = b;
        b = rest;
    }
    return a;
}

static unsigned scenario_align_parent(unsigned cell, unsigned width, ScrollBenchStep step)
{
    /* Every recorded parent was already within this grid. */
    return (unsigned)((int)cell - step.x - step.y * (int)width);
}

static const char* scenario_align_prepare(ScenarioAlign* align, int64_t x, int64_t y,
    int32_t target_x, int32_t target_y, uint64_t now, uint64_t deadline)
{
    align->start = align->progress = now;
    align->deadline = deadline;
    const char* error = scenario_align_timeout(align, now);
    if (error) return error;
    if (x < INT32_MIN || x > INT32_MAX || y < INT32_MIN || y > INT32_MAX)
        return "align_invalid_origin";
    int64_t dx = llabs((int64_t)target_x - x);
    int64_t dy = llabs((int64_t)target_y - y);
    if (dx > SC_ALIGN_DISTANCE || dy > SC_ALIGN_DISTANCE) return "align_distance_limit";

    align->min_x = x < target_x ? x : target_x;
    align->max_x = x > target_x ? x : target_x;
    align->min_y = y < target_y ? y : target_y;
    align->max_y = y > target_y ? y : target_y;
    align->x = x;
    align->y = y;
    align->target_x = target_x;
    align->target_y = target_y;
    if (!dx && !dy) return NULL;
    if (!scroll_bench_steps(align->steps)) return "align_scroll_unavailable";

    unsigned gx = 0, gy = 0;
    for (unsigned i = 0; i < SCROLL_BENCH_DIRECTIONS; ++i) {
        ScrollBenchStep step = align->steps[i];
        if (step.x < -SC_ALIGN_DISTANCE || step.x > SC_ALIGN_DISTANCE
            || step.y < -SC_ALIGN_DISTANCE || step.y > SC_ALIGN_DISTANCE || (!step.x && !step.y))
            return "align_scroll_unavailable";
        gx = scenario_align_gcd(gx, (unsigned)abs(step.x));
        gy = scenario_align_gcd(gy, (unsigned)abs(step.y));
    }
    if (!gx || !gy || dx % gx || dy % gy) {
        error = scenario_align_timeout(align, scenario_now());
        return error ? error : "align_no_exact_route";
    }

    unsigned width = (unsigned)(dx / gx) + 1;
    unsigned height = (unsigned)(dy / gy) + 1;
    unsigned cells = width * height; // <= 2049 * 2049; normal game steps compress the grid.
    unsigned origin = (unsigned)((y - align->min_y) / gy) * width + (unsigned)((x - align->min_x) / gx);
    unsigned target = (unsigned)((target_y - align->min_y) / gy) * width + (unsigned)((target_x - align->min_x) / gx);
    ScrollBenchStep unit[SCROLL_BENCH_DIRECTIONS];
    for (unsigned i = 0; i < SCROLL_BENCH_DIRECTIONS; ++i)
        unit[i] = (ScrollBenchStep) { align->steps[i].x / (int)gx, align->steps[i].y / (int)gy };

    uint8_t* parent = malloc(cells);
    uint32_t* open = malloc((size_t)cells * sizeof(*open));
    uint8_t* route = NULL;
    if (!parent || !open) {
        error = "align_route_allocation_failed";
        goto finish;
    }
    memset(parent, UINT8_MAX, cells);
    parent[origin] = SCROLL_BENCH_DIRECTIONS;
    open[0] = origin;
    for (unsigned read = 0, write = 1; read < write && parent[target] == UINT8_MAX; ++read) {
        if (read % SC_ALIGN_CLOCK_BATCH == 0) {
            error = scenario_align_timeout(align, scenario_now());
            if (error) goto finish;
        }
        unsigned cell = open[read];
        for (unsigned direction = 0; direction < SCROLL_BENCH_DIRECTIONS; ++direction) {
            int nx = (int)(cell % width) + unit[direction].x;
            int ny = (int)(cell / width) + unit[direction].y;
            if ((unsigned)nx >= width || (unsigned)ny >= height) continue;
            unsigned next = (unsigned)ny * width + (unsigned)nx;
            if (parent[next] != UINT8_MAX) continue;
            parent[next] = (uint8_t)direction;
            open[write++] = next;
        }
    }
    free(open);
    open = NULL;
    // A search that just exhausted the grid must still report an expired deadline.
    error = scenario_align_timeout(align, scenario_now());
    if (error) goto finish;
    if (parent[target] == UINT8_MAX) {
        error = "align_no_exact_route";
        goto finish;
    }
    unsigned count = 0;
    for (unsigned cell = target; cell != origin; cell = scenario_align_parent(cell, width, unit[parent[cell]])) {
        if (count % SC_ALIGN_CLOCK_BATCH == 0) {
            error = scenario_align_timeout(align, scenario_now());
            if (error) goto finish;
        }
        ++count;
    }
    route = malloc(count);
    if (!route) {
        error = "align_route_allocation_failed";
        goto finish;
    }
    unsigned cell = target;
    for (unsigned i = count; i > 0; --i) {
        if ((count - i) % SC_ALIGN_CLOCK_BATCH == 0) {
            error = scenario_align_timeout(align, scenario_now());
            if (error) goto finish;
        }
        uint8_t direction = parent[cell];
        route[i - 1] = direction;
        cell = scenario_align_parent(cell, width, unit[direction]);
    }
    error = scenario_align_timeout(align, scenario_now());
    if (!error) {
        align->count = count;
        align->route = route;
        route = NULL;
    }
finish:
    free(route);
    free(open);
    free(parent);
    return error;
}

static const char* scenario_align_tick(ScenarioAlign* align, int64_t x, int64_t y, uint64_t now, bool* done)
{
    *done = false;
    const char* error = scenario_align_timeout(align, now);
    if (error) return error;
    if (now < align->progress) return "monotonic_clock_unavailable";
    if (x != align->x || y != align->y) return "align_camera_drift";
    if (align->next == align->count) {
        *done = x == align->target_x && y == align->target_y;
        return *done ? NULL : "align_wrong_reference";
    }
    if (now - align->progress >= SC_ALIGN_NO_PROGRESS_NS) return "align_no_progress";

    ScrollDirection direction = (ScrollDirection)align->route[align->next];
    ScrollBenchStep step = align->steps[direction];
    ScrollBenchObservation observation;
    ScrollBenchResult result = scroll_bench_step(direction, step, &observation);
    if (result == SCROLL_BENCH_UNAVAILABLE) return "align_scroll_unavailable";

    int64_t moved_x, moved_y;
    location_origin_get(&moved_x, &moved_y);
    if (result == SCROLL_BENCH_RATE_LIMITED)
        return moved_x == x && moved_y == y ? NULL : "align_camera_drift";
    if (moved_x == x && moved_y == y) return "align_edge_blocked";
    if (moved_x < align->min_x || moved_x > align->max_x || moved_y < align->min_y || moved_y > align->max_y)
        return "align_overshoot";
    if (moved_x != x + step.x || moved_y != y + step.y) {
        align->mismatch.route_step = align->next + 1;
        align->mismatch.direction = direction;
        align->mismatch.predicted = step;
        align->mismatch.observed = (ScrollBenchStep) { (int)(moved_x - x), (int)(moved_y - y) };
        align->mismatch.native = observation;
        return "align_wrong_step";
    }
    align->x = moved_x;
    align->y = moved_y;
    align->progress = now;
    ++align->next;
    if (align->next == align->count) {
        *done = moved_x == align->target_x && moved_y == align->target_y;
        if (!*done) return "align_wrong_reference";
    }
    return NULL;
}

enum { SC_ALIGN_MISMATCH_RECEIPT_BYTES = 512 };

static void scenario_align_format_mismatch(const ScenarioAlign* align, char receipt[SC_ALIGN_MISMATCH_RECEIPT_BYTES])
{
    const ScrollBenchObservation* native = &align->mismatch.native;
    const char* branches[] = { "none", "unlimited", "inside_perception", "toward_anchor",
        "perception_boundary", "perception_blocked" };
    char requested[32] = "null";
    if (native->branch != SCROLL_BENCH_NATIVE_NONE && native->branch != SCROLL_BENCH_NATIVE_BLOCKED) {
        snprintf(requested, sizeof(requested), "[%d,%d]", native->requested.x, native->requested.y);
    }
    int length = snprintf(receipt, SC_ALIGN_MISMATCH_RECEIPT_BYTES,
        ",\"align_mismatch\":{\"route_step\":%u,\"direction\":%d,\"native_branch\":\"%s\","
        "\"predicted\":[%d,%d],\"observed\":[%d,%d],\"effective_distance\":%d,"
        "\"horizontal_limit\":%s,\"vertical_limit\":%s,\"requested\":%s}",
        align->mismatch.route_step, (int)align->mismatch.direction, branches[native->branch],
        align->mismatch.predicted.x, align->mismatch.predicted.y,
        align->mismatch.observed.x, align->mismatch.observed.y, native->effective_distance,
        native->horizontal_limit ? "true" : "false", native->vertical_limit ? "true" : "false", requested);
    if (length < 0 || length >= SC_ALIGN_MISMATCH_RECEIPT_BYTES) receipt[0] = '\0';
}
