/* A running sprite travels different distances on each animation frame.
 * Keep a continuous camera velocity across poses, never advancing past the
 * last confirmed position. All coordinates here are independent of zoom. */
typedef struct FollowAxis {
    double position, velocity;
    int64_t goal;
} FollowAxis;

typedef struct CameraMotion {
    Uint64 frame_time, pose_time;
    FollowAxis x, y;
    double horizon;
} CameraMotion;

static void follow_axis_advance(FollowAxis* axis, double dt)
{
    if (axis->position==axis->goal) return;
    double next=axis->position+axis->velocity*dt;
    axis->position=axis->velocity>0 ? fmin(next,axis->goal) : fmax(next,axis->goal);
}

static void follow_axis_aim(FollowAxis* axis, int64_t goal, double horizon, double gain)
{
    if (goal==axis->goal) return;
    double speed=(goal-axis->position)/horizon;
    /* Start and reverse immediately. A short last step must still finish
     * promptly even if no more animation events arrive. */
    if (speed*axis->velocity<=0 || (goal-axis->goal)*axis->velocity<0) {
        axis->velocity=speed;
    } else {
        axis->velocity+=(speed-axis->velocity)*gain;
        if (fabs(axis->velocity)<fabs(goal-axis->position)/0.15)
            axis->velocity=(goal-axis->position)/0.15;
    }
    axis->goal=goal;
}

static void follow_camera_target(CameraMotion* motion, Uint64 now, int64_t x, int64_t y,
    bool edge_return, double* target_x, double* target_y)
{
    double dt=(now-motion->frame_time)*1e-9;
    if (!motion->frame_time || dt > 0.20 || (!edge_return && (llabs(x - motion->x.goal) > 48 || llabs(y - motion->y.goal) > 48))) {
        *motion=(CameraMotion){now,0,{(double)x,0,x},{(double)y,0,y},0.095};
    } else {
        follow_axis_advance(&motion->x,dt);
        follow_axis_advance(&motion->y,dt);
        motion->frame_time=now;
        if (x!=motion->x.goal || y!=motion->y.goal) {
            double interval=(now-motion->pose_time)*1e-9;
            bool starting=!motion->pose_time || interval>0.20;
            double gain=starting ? 1.0 : 1.0-exp(-interval/0.22);
            /* Allow about two poses of headroom for uneven footfalls.
             * Adapt to walking and running without chasing frame jitter. */
            if (starting) motion->horizon=0.095;
            else motion->horizon+=(fmin(0.14,fmax(0.065,interval*1.85))-motion->horizon)*gain;
            follow_axis_aim(&motion->x,x,motion->horizon,gain);
            follow_axis_aim(&motion->y,y,motion->horizon,gain);
            motion->pose_time=now;
        }
    }
    *target_x=motion->x.position;
    *target_y=motion->y.position;
}

/* Aggregate moving frames only. Keep disk I/O out of the per-pose path
 * and omit actor identities and world positions. */
static void follow_camera_log(Uint64 now, Uint64 previous, bool pose, int64_t dx, int64_t dy,
    int lag_x, int lag_y, bool blocked)
{
    static Uint64 since;
    static unsigned frames, poses, held, limited;
    static double max_ms, max_step;
    if (!previous || now-previous>200000000 || !(pose || dx || dy || lag_x || lag_y)) return;
    if (!since) since=previous;
    frames++;
    poses+=pose;
    held+=!dx && !dy;
    limited+=blocked;
    max_ms=fmax(max_ms,(now-previous)*1e-6);
    max_step=fmax(max_step,fmax(fabs((double)dx),fabs((double)dy)));
    if (now-since<1000000000) return;
    char line[240];
    snprintf(line,sizeof(line),"ticks_ms=%llu window_ms=%llu moving_frames=%u poses=%u held_frames=%u limited=%u max_frame_ms=%.2f max_step_px=%.0f",
        (unsigned long long)(now/1000000),(unsigned long long)((now-since)/1000000),
        frames,poses,held,limited,max_ms,max_step);
    modern_diagnostic_log_append("ArcanumModern/follow-camera.log","ArcanumModern/follow-camera.previous.log",line);
    since=now;
    frames=poses=held=limited=0;
    max_ms=max_step=0;
}
