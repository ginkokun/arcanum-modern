/* Shared by the native scroll path and its bench-only exact-step planner. */
// Calculate scroll deltas based on direction.
switch (direction) {
case SCROLL_DIRECTION_UP:
    dy = scroll_speed_y;
    break;
case SCROLL_DIRECTION_UP_RIGHT:
    dx = -(scroll_speed_x + SCROLL_DIAG_X);
    dy = scroll_speed_y + SCROLL_DIAG_Y;
    break;
case SCROLL_DIRECTION_RIGHT:
    dx = -scroll_speed_x;
    break;
case SCROLL_DIRECTION_DOWN_RIGHT:
    dx = -(scroll_speed_x + SCROLL_DIAG_X);
    dy = -(scroll_speed_y + SCROLL_DIAG_Y);
    break;
case SCROLL_DIRECTION_DOWN:
    dy = -scroll_speed_y;
    break;
case SCROLL_DIRECTION_DOWN_LEFT:
    dx = scroll_speed_x + SCROLL_DIAG_X;
    dy = -(scroll_speed_y + SCROLL_DIAG_Y);
    break;
case SCROLL_DIRECTION_LEFT:
    dx = scroll_speed_x;
    break;
case SCROLL_DIRECTION_UP_LEFT:
    dx = scroll_speed_x + SCROLL_DIAG_X;
    dy = scroll_speed_y + SCROLL_DIAG_Y;
    break;
default:
    break;
}
