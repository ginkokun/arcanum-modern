# Q4 render-only walk/run trial

The engine build option `-DARC_WALK_SMOOTHING_TRIAL=ON` is experimental and
off by default. It affects ordinary WALK/RUN pose transitions only; it changes
no art IDs, gameplay positions, rules, input, saves, or animation scheduling.
It is independent of the Classic/HD world renderer. It has not been accepted
for distribution.

The trial records a projected world-anchor change (not the raw pixel-offset
field difference) around the existing movement callback. A valid original
pose advances by at most 48 logical pixels per axis in 30–800 ms. The figure
is drawn behind its real position by that displacement and the offset shrinks
linearly to zero. Follow's existing actor compensation takes precedence: the
followed actor does not get the new walk offset. The visible art ring, shadow,
underlays, overlays, sprite and visual UI placements share one offset. With
the trial on, the previously uncompensated art ring also follows the existing
Follow offset, matching its outline; the followed sprite rectangle is unchanged.
With the trial off, the old art-ring position is unchanged.
Baseline picking including existing Follow compensation, gamepad target
eligibility, object rectangles and wall/light queries remain unchanged.

On exclusions (modal or invalid map, hidden/invalid object, Follow, Classic
fast turn, discontinuity, overlapping non-zero whole-pixel step, missing or
changed pose) the figure uses the original position, without a new queue.
Damage includes prior and current visual bounds and baseline bounds before
redraw. The trial's one-per-exit `ARC_WALK_TRIAL` stderr line counts exclusions
by reason. `ARC_WALK_PICK lag=x,y` is limited to 20 lines/sec, only near
a lagged actor's baseline or picture; it never changes the pick result.

Run `python3 tests/test_walk_smoothing.py` to exercise the actual offset,
exclusion and damage functions in an authored fixture with and without the
build option. The fixture raster is not the native tile renderer. Actual
incremental/full pixel parity in Classic and HD, wall/roof overlap, timing
with twenty walkers (p95 frame interval at most 1 ms worse), and blind owner
comparison after existing Q3/F1/S5 gates are separate required checks. Stop
on incorrect wall overlap, visible foot sliding or combat lag; do not broaden
the trial to rules, order, additional poses or art changes.
