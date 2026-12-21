#include <tig/bench_trace.h>
#include "game/scroll.h"
#include "ui/follower_ui.h"

#include "game/gamelib.h"
#include "game/gsound.h"
#include "game/location.h"
#include "game/name.h"
#include "game/object.h"
#include "game/player.h"
#include "game/stat.h"
#include "game/tc.h"
#include "game/ui.h"

#define SCROLL_DIAG_X 4
#define SCROLL_DIAG_Y 2

static void scroll_origin_changed(int64_t loc);
static void scroll_speed_changed(void);
static bool scroll_cursor_art_set(tig_art_id_t art_id);

/**
 * The minimum time (in milliseconds) between scroll updates.
 *
 * 0x59F050
 */
static unsigned int scroll_fps = 1000;

/**
 * A copy of initialization info.
 *
 * 0x5D1168
 */
static GameInitInfo scroll_init_info;

/**
 * The current scrolling center location.
 *
 * 0x5D1180
 */
static int64_t scroll_center;

/**
 * Scroll speed.
 *
 * 0x5D1188
 */
static ScrollSpeed scroll_speed;

/**
 * Parent window bounds.
 *
 * 0x5D1190
 */
static TigRect scroll_iso_content_rect;

/**
 * Vertical scroll speed (in pixels per update).
 *
 * 0x5D11A0
 */
static int scroll_speed_y;

/**
 * Horizontal scroll speed (in pixels per update).
 *
 * 0x5D11A4
 */
static int scroll_speed_x;

/**
 * Editor view options.
 *
 * 0x5D11A8
 */
static ViewOptions scroll_view_options;

/**
 * Last known listener location for sound positioning.
 *
 * 0x5D11B8
 */
static int64_t scroll_origin;

/**
 * Flag indicating if scrolling is active.
 *
 * 0x5D11C0
 */
static bool is_scrolling;
#ifdef ARC_BENCH_SCENARIO_LINUX
static bool scroll_bench_record_rate;
static bool scroll_bench_rate_limited;
static ScrollBenchObservation* scroll_bench_observation;

static void scroll_bench_record(ScrollBenchNative branch, int dx, int dy)
{
    if (scroll_bench_observation) {
        scroll_bench_observation->branch = branch;
        scroll_bench_observation->requested = (ScrollBenchStep) { dx, dy };
    }
}

bool scroll_bench_active(void)
{
    return is_scrolling;
}
#endif

/**
 * The maximum scroll distance from the scroll center.
 *
 * See `scroll_distance_set` for actual meaning.
 *
 * 0x5D11C4
 */
static int scroll_distance;

/**
 * Custom scroll function callback.
 *
 * 0x5D11C8
 */
static ScrollFunc scroll_func;

/**
 * Called when the game is initialized.
 *
 * 0x40DF50
 */
bool scroll_init(GameInitInfo* init_info)
{
    TigWindowData window_data;

    if (tig_window_data(init_info->iso_window_handle, &window_data) != TIG_OK) {
        return false;
    }

    scroll_iso_content_rect.width = window_data.rect.width;
    scroll_iso_content_rect.height = window_data.rect.height;
    scroll_iso_content_rect.y = 0;
    scroll_iso_content_rect.x = 0;

    // Keep a copy of initialization info for later use. All props are being
    // used, so there is no point splitting it into individual variables.
    scroll_init_info = *init_info;

    scroll_view_options.type = VIEW_TYPE_ISOMETRIC;

    // Set the default scroll speed.
    scroll_speed = SCROLL_SPEED_NORMAL;
    scroll_speed_changed();

    location_origin_significant_change_callback_set(scroll_origin_changed);

    return true;
}

/**
 * Called when the game shuts down.
 *
 * 0x40E000
 */
void scroll_exit(void)
{
}

/**
 * Called when the game is being reset.
 *
 * 0x40E010
 */
void scroll_reset(void)
{
    scroll_func = NULL;
}

/**
 * Called when the window size has changed.
 *
 * 0x40E020
 */
void scroll_resize(GameResizeInfo* resize_info)
{
    scroll_iso_content_rect = resize_info->content_rect;
    scroll_init_info.iso_window_handle = resize_info->window_handle;
}

/**
 * Called when view settings have changed.
 *
 * 0x40E060
 */
void scroll_update_view(ViewOptions* view_options)
{
    scroll_view_options = *view_options;
    scroll_speed_changed();
}

/**
 * Sets the scroll speed.
 *
 * 0x40E080
 */
void scroll_speed_set(ScrollSpeed value)
{
    scroll_speed = value;
    scroll_speed_changed();
}

/**
 * Retrieves the scroll speed.
 *
 * 0x40E090
 */
ScrollSpeed scroll_speed_get(void)
{
    return scroll_speed;
}

/**
 * Checks that a step along one axis ends inside the limit, or at least does not
 * move further out of it.
 */
static bool scroll_axis_allows(int offset, int step, int limit)
{
    int next = abs(offset - step);
    return next < limit || next <= abs(offset);
}

/**
 * Scrolls by a native step enlarged to `percent`.
 *
 * Falls back to the native step where the larger one would cross the perception
 * limit or the map edge, so the camera can still reach exactly as far.
 * `offset_x` and `offset_y` are the distance (in pixels) from the scroll center,
 * `distance` is the effective scroll distance, `0` if there is no limit.
 */
static void scroll_by_scaled(int dx, int dy, int percent, int offset_x, int offset_y, int distance)
{
    int fast_dx = dx * percent / 100;
    int fast_dy = dy * percent / 100;

    if ((fast_dx != dx || fast_dy != dy)
        && (distance == 0
            || (scroll_axis_allows(offset_x, fast_dx, 80 * distance)
                && scroll_axis_allows(offset_y, fast_dy, 40 * distance)))) {
        int64_t old_x;
        int64_t old_y;
        int64_t new_x;
        int64_t new_y;

        location_origin_get(&old_x, &old_y);
        scroll_by(fast_dx, fast_dy);
        location_origin_get(&new_x, &new_y);
        if (new_x != old_x || new_y != old_y) {
            return;
        }
    }

    scroll_by(dx, dy);
}

// 0x40E0A0
static void scroll_start_scaled(int direction, int percent)
{
    // 0x5D117C
    static unsigned int scroll_ping_time;

    int dx;
    int dy;
    tig_art_id_t art_id;
    TigArtFrameData art_frame_data;
    int distance;
    int64_t center_x;
    int64_t center_y;
    int viewport_center_x;
    int viewport_center_y;
    int hor;
    int vert;
    bool blocked;
    int64_t viewport_center_loc;
    int rot;

    // In non-editor mode, enforce scroll rate limit.
    if (!scroll_init_info.editor) {
        if ((unsigned int)tig_timer_between(scroll_ping_time, gamelib_ping_time) < scroll_fps) {
#ifdef ARC_BENCH_SCENARIO_LINUX
            if (scroll_bench_record_rate) {
                scroll_bench_rate_limited = true;
            }
#endif
            return;
        }

        scroll_ping_time = gamelib_ping_time;
    }

    // Delegate to custom scroll function if set.
    if (scroll_func != NULL) {
        scroll_func(direction);
        return;
    }

    dx = 0;
    dy = 0;

#include "scroll_delta.inc"

    // In editor mode, perform the scroll immediately.
    if (scroll_init_info.editor) {
        scroll_by(dx, dy);
        return;
    }

    // Begin continuous scrolling.
    is_scrolling = true;

    // Retrieve the effective scroll distance.
    distance = scroll_distance_get();
#ifdef ARC_BENCH_SCENARIO_LINUX
    if (scroll_bench_observation) scroll_bench_observation->effective_distance = distance;
#endif
    if (distance == 0) {
        // No distance limit.
        tig_art_interface_id_create(direction + 679, 0, 0, 0, &art_id);
        scroll_cursor_art_set(art_id);
#ifdef ARC_BENCH_SCENARIO_LINUX
        scroll_bench_record(SCROLL_BENCH_NATIVE_UNLIMITED, dx, dy);
#endif
        scroll_by_scaled(dx, dy, percent, 0, 0, 0);
        return;
    }

    // Manual control uses the companion as the perception-limited camera anchor.
    int64_t selected=modern_party_selected();
    int64_t center=selected ? obj_field_int64_get(selected,OBJ_F_LOCATION) : scroll_center;
    location_xy(center, &center_x, &center_y);
    center_x += 40;
    center_y += 20;

    // Calculate viewport center.
    viewport_center_x = scroll_iso_content_rect.width / 2;
    viewport_center_y = scroll_iso_content_rect.height / 2;

    // Calculate horizontal and vertical distance (in pixels) from the scroll
    // center.
    hor = abs(viewport_center_x - dx - (int)center_x);
    vert = abs(viewport_center_y - dy - (int)center_y);
#ifdef ARC_BENCH_SCENARIO_LINUX
    if (scroll_bench_observation) {
        scroll_bench_observation->horizontal_limit = hor >= 80 * distance;
        scroll_bench_observation->vertical_limit = vert >= 40 * distance;
    }
#endif

    // Check if scrolling is within perception-based limits.
    if (hor < 80 * distance && vert < 40 * distance) {
        tig_art_interface_id_create(direction + 679, 0, 0, 0, &art_id);
        scroll_cursor_art_set(art_id);
#ifdef ARC_BENCH_SCENARIO_LINUX
        scroll_bench_record(SCROLL_BENCH_NATIVE_INSIDE_PERCEPTION, dx, dy);
#endif
        scroll_by_scaled(dx, dy, percent, viewport_center_x - (int)center_x, viewport_center_y - (int)center_y, distance);
        return;
    }

    location_at(viewport_center_x, viewport_center_y, &viewport_center_loc);

    rot = location_rot(viewport_center_loc, center);
    if (rot == (direction - 1) % 8
        || rot == (direction + 1) % 8
        || rot == direction) {
        tig_art_interface_id_create(direction + 679, 0, 0, 0, &art_id);
        scroll_cursor_art_set(art_id);
#ifdef ARC_BENCH_SCENARIO_LINUX
        scroll_bench_record(SCROLL_BENCH_NATIVE_TOWARD_ANCHOR, dx, dy);
#endif
        scroll_by_scaled(dx, dy, percent, viewport_center_x - (int)center_x, viewport_center_y - (int)center_y, distance);
        return;
    }

    blocked = false;

    // Adjust direction if horizontal distance exceeds scroll distance limit.
    if (hor >= 80 * distance) {
        switch (direction) {
        case SCROLL_DIRECTION_UP_RIGHT:
            direction = SCROLL_DIRECTION_UP;
            dx += scroll_speed_x + SCROLL_DIAG_X;
            break;
        case SCROLL_DIRECTION_RIGHT:
        case SCROLL_DIRECTION_LEFT:
            blocked = true;
            break;
        case SCROLL_DIRECTION_DOWN_RIGHT:
            direction = SCROLL_DIRECTION_DOWN;
            dx += scroll_speed_x + SCROLL_DIAG_X;
            break;
        case SCROLL_DIRECTION_DOWN_LEFT:
            direction = SCROLL_DIRECTION_DOWN;
            dx -= scroll_speed_x + SCROLL_DIAG_X;
            break;
        case SCROLL_DIRECTION_UP_LEFT:
            direction = SCROLL_DIRECTION_UP;
            dx -= scroll_speed_x + SCROLL_DIAG_X;
            break;
        }
    }

    // Adjust direction if vertical distance exceeds scroll distance limit.
    if (vert >= 40 * distance) {
        switch (direction) {
        case SCROLL_DIRECTION_UP:
        case SCROLL_DIRECTION_DOWN:
            blocked = true;
            break;
        case SCROLL_DIRECTION_UP_RIGHT:
            direction = SCROLL_DIRECTION_RIGHT;
            dy -= scroll_speed_y + SCROLL_DIAG_Y;
            break;
        case SCROLL_DIRECTION_DOWN_RIGHT:
            direction = SCROLL_DIRECTION_RIGHT;
            dy += scroll_speed_y + SCROLL_DIAG_Y;
            break;
        case SCROLL_DIRECTION_DOWN_LEFT:
            direction = SCROLL_DIRECTION_LEFT;
            dy += scroll_speed_y + SCROLL_DIAG_Y;
            break;
        case SCROLL_DIRECTION_UP_LEFT:
            direction = SCROLL_DIRECTION_LEFT;
            dy -= scroll_speed_y + SCROLL_DIAG_Y;
            break;
        }
    }

    // Perform scroll unless blocked.
    if (!blocked) {
        tig_art_interface_id_create(direction + 679, 0, 0, 0, &art_id);
        scroll_cursor_art_set(art_id);
#ifdef ARC_BENCH_SCENARIO_LINUX
        scroll_bench_record(SCROLL_BENCH_NATIVE_BOUNDARY, dx, dy);
#endif
        scroll_by_scaled(dx, dy, percent, viewport_center_x - (int)center_x, viewport_center_y - (int)center_y, distance);
        return;
    }

#ifdef ARC_BENCH_SCENARIO_LINUX
    scroll_bench_record(SCROLL_BENCH_NATIVE_BLOCKED, 0, 0);
#endif
    // Scrolling is blocked. Update the mouse cursor and set appropriate offsets
    // so it appears sticked to the relevant edge.
    tig_art_interface_id_create(678, 0, 0, 0, &art_id);
    if (scroll_cursor_art_set(art_id)
        && tig_art_frame_data(art_id, &art_frame_data) == TIG_OK) {
        switch (direction) {
        case SCROLL_DIRECTION_UP:
            tig_mouse_cursor_set_offset(art_frame_data.width / 2, 0);
            break;
        case SCROLL_DIRECTION_UP_RIGHT:
            tig_mouse_cursor_set_offset(art_frame_data.width - 1, 0);
            break;
        case SCROLL_DIRECTION_RIGHT:
            tig_mouse_cursor_set_offset(art_frame_data.width - 1, art_frame_data.height / 2);
            break;
        case SCROLL_DIRECTION_DOWN_RIGHT:
            tig_mouse_cursor_set_offset(art_frame_data.width - 1, art_frame_data.height - 1);
            break;
        case SCROLL_DIRECTION_DOWN:
            tig_mouse_cursor_set_offset(art_frame_data.width / 2, art_frame_data.height - 1);
            break;
        case SCROLL_DIRECTION_DOWN_LEFT:
            tig_mouse_cursor_set_offset(art_frame_data.width / 2, art_frame_data.height - 1);
            break;
        case SCROLL_DIRECTION_LEFT:
            tig_mouse_cursor_set_offset(0, art_frame_data.height / 2);
            break;
        case SCROLL_DIRECTION_UP_LEFT:
            tig_mouse_cursor_set_offset(0, 0);
            break;
        }
    }
}

void scroll_start(int direction)
{
    scroll_start_scaled(direction, 100);
}

/**
 * Starts scrolling because the mouse pointer is at a screen edge.
 *
 * Same as `scroll_start`, but honours the player's edge scrolling speed.
 */
void scroll_start_edge(int direction)
{
    scroll_start_scaled(direction, scroll_edge_speed_get());
}

/**
 * Retrieves the edge scrolling speed (in percent of the native speed).
 *
 * The setting is deliberately not registered: registration would write the
 * default to disk as if the player had chosen it.
 */
int scroll_edge_speed_get(void)
{
    int value = settings_get_value(&settings, SCROLL_EDGE_SPEED_KEY);
    if (value == 0) {
        return SCROLL_EDGE_SPEED_DEFAULT;
    }
    return SDL_clamp(value, SCROLL_EDGE_SPEED_MIN, SCROLL_EDGE_SPEED_MAX);
}

#ifdef ARC_BENCH_SCENARIO_LINUX
bool scroll_bench_steps(ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS])
{
    if (scroll_init_info.editor || scroll_func != NULL || scroll_speed_x < 1 || scroll_speed_y < 1) {
        return false;
    }
    for (int direction = 0; direction < SCROLL_BENCH_DIRECTIONS; ++direction) {
        int dx = 0;
        int dy = 0;
#include "scroll_delta.inc"
        steps[direction] = (ScrollBenchStep) { dx, dy };
    }
    return true;
}

ScrollBenchResult scroll_bench_step(ScrollDirection direction, ScrollBenchStep planned, ScrollBenchObservation* observation)
{
    *observation = (ScrollBenchObservation) { 0 };
    ScrollBenchStep steps[SCROLL_BENCH_DIRECTIONS];
    if ((unsigned)direction >= SCROLL_BENCH_DIRECTIONS || !scroll_bench_steps(steps)
        || steps[direction].x != planned.x || steps[direction].y != planned.y) {
        return SCROLL_BENCH_UNAVAILABLE;
    }
    scroll_bench_record_rate = true;
    scroll_bench_rate_limited = false;
    scroll_bench_observation = observation;
    scroll_start(direction);
    scroll_bench_observation = NULL;
    scroll_bench_record_rate = false;
    return scroll_bench_rate_limited ? SCROLL_BENCH_RATE_LIMITED : SCROLL_BENCH_ATTEMPTED;
}
#endif

/**
 * Ends scrolling and resets the cursor.
 *
 * 0x40E610
 */
void scroll_stop(void)
{
    if (is_scrolling) {
        ui_refresh_cursor();
        is_scrolling = false;
    }
}

/**
 * Scrolls the game view by the specified offsets.
 *
 * 0x40E630
 */
void scroll_by(int64_t dx, int64_t dy)
{
    int64_t old_origin_x;
    int64_t old_origin_y;
    int64_t new_origin_x;
    int64_t new_origin_y;
    TigRect rect;

    BENCH_BEGIN(parent, BS_SCROLL);
    // Redraw the view to prepare for scrolling.
    scroll_init_info.draw_func();

    // Update the view origin and check for actual movement.
    location_origin_get(&old_origin_x, &old_origin_y);
    location_origin_scroll(dx, dy);
    location_origin_get(&new_origin_x, &new_origin_y);

    // Exit if no actual movement occurred (at map edges).
    if (old_origin_x == new_origin_x && old_origin_y == new_origin_y) {
        BENCH_END(parent);
        return;
    }

    // Calculate effective scroll offsets.
    dx = new_origin_x - old_origin_x;
    dy = new_origin_y - old_origin_y;

    // Scroll the window content.
    BENCH_DO(BS_MOVE, tig_window_scroll(scroll_init_info.iso_window_handle, (int)dx, (int)dy));

    // Invalidate newly revealed areas (horizontal scroll).
    if (dx > 0) {
        rect = scroll_iso_content_rect;
        rect.width = (int)dx;
        scroll_init_info.invalidate_rect_func(&rect);
    } else if (dx < 0) {
        rect = scroll_iso_content_rect;
        rect.x = rect.width + (int)dx;
        rect.width = -((int)dx);
        scroll_init_info.invalidate_rect_func(&rect);
    }

    // Force redraw when scrolling in both directions.
    if (dx != 0 && dy != 0) {
        scroll_init_info.draw_func();
    }

    // Invalidate newly revealed areas (vertical scroll).
    if (dy < 0) {
        rect = scroll_iso_content_rect;
        rect.y += rect.height + (int)dy;
        rect.height = -(int)dy;
        scroll_init_info.invalidate_rect_func(&rect);
    } else if (dy > 0) {
        rect = scroll_iso_content_rect;
        rect.height = (int)dy;
        scroll_init_info.invalidate_rect_func(&rect);
    }

    // Notify text conversation system of the scroll, so it can update it's
    // dimming overlay.
    tc_scroll((int)dx, (int)dy);

    if (!scroll_init_info.editor) {
        int64_t loc;

        // Update the sound listener position.
        location_at(scroll_iso_content_rect.width / 2, scroll_iso_content_rect.height / 2, &loc);
        if (loc != scroll_origin) {
            gsound_listener_set(loc);
            scroll_origin = loc;
        }
    }
    BENCH_END(parent);
}

/**
 * Sets the scroll frame rate.
 *
 * 0x40E890
 */
void scroll_fps_set(int fps)
{
    // FIX: Make sure `fps` is positive.
    if (fps <= 0) {
        return;
    }

    scroll_fps = 1000 / fps;
}

/**
 * Sets the maximum scroll distance.
 *
 * The value of `0` indicates that there is no scrolling limit. Any other value
 * indicates that scrolling limit is in effect, subject to player's perception
 * level.
 *
 * 0x40E8A0
 */
void scroll_distance_set(int distance)
{
    scroll_distance = distance;
}

/**
 * Retrieves the effective scrolling distance (in tiles), factoring in player
 * perception.
 *
 * The maximum scrolling distance is 13 tiles from the scrolling center
 * location.
 *
 * Returns `0` if there is no scrolling distance limit.
 *
 * 0x40E8B0
 */
int scroll_distance_get(void)
{
    int64_t pc_obj;

    if (scroll_distance == 0) {
        return 0;
    }

    pc_obj = modern_party_selected();
    if (!pc_obj) pc_obj = player_get_local_pc_obj();
    if (pc_obj == OBJ_HANDLE_NULL) {
        return 0;
    }

    return stat_level_get(pc_obj, STAT_PERCEPTION) / 2 + 3;
}

/**
 * Sets the center location which is used to determine maximum allowed scrolling
 * distance.
 *
 * 0x40E8E0
 */
void scroll_set_center(int64_t location)
{
    scroll_center = location;
}

/**
 * Sets a custom scroll function to override default behaviour.
 *
 * 0x40E900
 */
void scroll_set_scroll_func(ScrollFunc func)
{
    scroll_func = func;
}

/**
 * Called when location origin suddenly changes.
 *
 * 0x40E910
 */
void scroll_origin_changed(int64_t loc)
{
    if (!scroll_init_info.editor) {
        // Update listener location.
        gsound_listener_set(loc);
        scroll_origin = loc;
    }
}

/**
 * Internal helper to update scroll speeds based on view options and zoom level.
 *
 * 0x40E940
 */
void scroll_speed_changed(void)
{
    if (scroll_view_options.type == VIEW_TYPE_ISOMETRIC) {
        switch (scroll_speed) {
        case SCROLL_SPEED_SLOW:
            scroll_speed_x = 8;
            scroll_speed_y = 4;
            break;
        case SCROLL_SPEED_NORMAL:
            scroll_speed_x = 20;
            scroll_speed_y = 10;
            break;
        case SCROLL_SPEED_FAST:
            scroll_speed_x = 28;
            scroll_speed_y = 14;
            break;
        case SCROLL_SPEED_VERY_FAST:
            scroll_speed_x = 56;
            scroll_speed_y = 28;
            break;
        }
    } else {
        switch (scroll_speed) {
        case SCROLL_SPEED_SLOW:
            scroll_speed_x = scroll_view_options.zoom / 2;
            scroll_speed_y = scroll_view_options.zoom / 4;
            break;
        case SCROLL_SPEED_NORMAL:
            scroll_speed_x = scroll_view_options.zoom;
            scroll_speed_y = scroll_view_options.zoom / 2;
            break;
        case SCROLL_SPEED_FAST:
            scroll_speed_x = scroll_view_options.zoom * 2;
            scroll_speed_y = scroll_view_options.zoom;
            break;
        case SCROLL_SPEED_VERY_FAST:
            scroll_speed_x = scroll_view_options.zoom * 4;
            scroll_speed_y = scroll_view_options.zoom * 2;
            break;
        }
    }
}

/**
 * Internal helper to set the mouse cursor art.
 *
 * 0x40EA50
 */
bool scroll_cursor_art_set(tig_art_id_t art_id)
{
    // Check if the desired cursor is already set.
    if (name_normalize_aid(art_id) == name_normalize_aid(tig_mouse_cursor_get_art_id())) {
        return true;
    }

    // Attempt to set the new cursor art.
    if (tig_mouse_cursor_set_art_id(art_id) == TIG_OK) {
        return true;
    }

    return false;
}
