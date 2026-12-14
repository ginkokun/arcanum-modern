# Classic oracle (PLAN-001 #01)

After configuring the Linux engine build, run `cmake --build build/linux-x64 --target check-classic-ref`, then `python3 tests/hd_slice/classic_ref.py build/linux-x64/check-classic-ref`. This offline test uses the engine's pinned SDL software renderer, not a game installation.

The runner compiles the checked-out Classic world-dispatch, art dispatch and indexed CPU blit, hit-mask and screen-to-object picker, animation-step, window-composition and flip functions. Only the scene inputs, in-memory actor and two generated tiles, object fields, clock and pointer are synthetic. W is the logical world; D0 is the actual padded XRGB upload after the second window; F is the 2× renderer readback immediately before present, after the fade and cursor. Only RGB is saved. P records the handle returned by the real picker, including empty and roof-covered screen points; E records a fixed update index, resulting frame, action flags and whether the action continues. A records each rising action marker, its tick, target and bit ID.

The checked-in transcript comes from unmodified engine functions at fork commit `f6caaf727b6016905e36f5c076b61574b503a1a5`. For an audit, redirect the executable's stdout to a **new temporary file** and diff it; never automatically bless output from candidate code. Independent hand-computed samples guard the golden itself. Tiny geometry and a synthetic object table are not a full scene replay, hardware/compositor capture, or Deck sign-off.

## Bounded trace (#02)

Configure with `-DARC_BENCH=ON`, then build `check-bench-trace` and run the executable in a new empty directory. To capture a segment, launch the instrumented game with `ARC_BENCH=1 ARC_BENCH_FILE=/new/path.csv` (parent must exist; default: `arc-bench.csv`). Existing files are never overwritten. Normal builds have no recorder.
Each main-thread loop entry has its own ID, including early continues. TIG present returns have independent attempt IDs; loop ID 0 means outside the loop. Success is -1/0/1 for loop/failure/success. Compare only files with both `valid=1` and a final `# end`. Failure, overflow, clock reversal or truncation invalidates the segment. Main-thread storage is bounded; a writer drains asynchronously. One segment per video lifetime: the writer finishes at 30 minutes even if the game stays open. Later events are ignored, not counted as drops. Output is capped at 64 MiB.

## Work counters (#03)

CSV v2 keeps loop rows sparse. Present paths: 1 = TIG, caller unknown; 2 = main display; 3 = map preparation (not gameplay map travel); 4/5 = movie frame/end. A direct present does not imply a world draw or a TIG upload. Uninstrumented work is unknown, not zero.
Each present row covers the previous return (or capture start) through this return. The stage columns are **exclusive main-thread wall ns**, including a residual `other_ns`; scopes survive nested presents. `entry_ns` is a timestamp, not a duration. `final_ns` includes the ordered overlay submissions; `present_ns` is SDL entry-to-return, not scanout or GPU time. Loop rows partition no work. `ticks` counts simulation calls; `last_tick_ms` is meaningful only when nonzero calls were observed.
World/window counts and summed clipped areas measure submitted rects, not unique pixels. TIG's full XRGB update records attempted and successful payload (width × height × 4), actual SDL format and row stride, **not** stride × height or measured bus traffic. Zero attempts means the row has no TIG upload geometry; direct YUV uploads are not measured. Run `python3 tests/hd_slice/work_trace.py <check-classic-ref>` with the bench build for padded, clean, failing, tight 1720×720 and 3440×1440 fixtures. No hardware baseline is implied.

## Physical targets (#09)

With `-DARC_HD_SLICE=ON`, the Classic oracle also exercises the optional main-thread target pool on a transparent window with a scratch surface. It checks ordered tracking and invalidation, not HD rendering. The pool starts disabled; configuring a byte budget and backend axis limit enables lazy allocation. A missing physical write keeps the target invalid until a complete overwrite. Shutdown, successful resize or unsafe allocation discards the pool. No physical samples are presented.

## Ordinary scenery (#13)

Linux HD builds: set `ARC_HD_STATIC=1` before selecting HD with an active `ARC_HD_STORE`.
Only single-frame scenery with a verified effective palette, unscaled ordinary draw and optional horizontal flip qualifies.
Queue preflight verifies the group before dispatch. Unsupported raw operations retain the whole-frame fallback.
Run `group.py` and `classic_ref.py` with their respective probes. The diagonal join is synthetic; tile support deferred.
No hardware, private pack or visual sign-off is implied.

## One actor action (#14)

Set `ARC_HD_ACTOR=1` independently of `ARC_HD_STATIC=1` before selecting HD on Linux.
Only the ordered primary draw of a critter, monster or unique NPC using a verified
ordinary unscaled palette qualifies. Up to 64 object pins retain complete v1 sequences
through ART eviction; changing the action or palette selects a new sequence.
Run `group.py` for actual ART/PNG dispatch and `classic_ref.py` for the injected
actor's picker, action marker, synthetic NPC turn debit and final presentation.

## Live-store smoke (synthetic only, Linux x64)

Run from a disposable checkout, with the Linux build prerequisites and Python 3.10+.
No installation, external assets, settings or window server are needed. Do not mount
the player installation, saves, or a real pack. The two build trees must be distinct.

```sh
cmake -S source -B build/engine -DARC_HD_SLICE=ON -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
cmake --build build/engine --target check-hd-group
cmake -S tools/worlded -B build/source-plan -DBUILD_TESTING=OFF
cmake --build build/source-plan --target arc-hd
python3 -B tests/hd_slice/store_smoke.py build/source-plan/arc-hd.py build/engine/first_party/tig/check-hd-group
```

The runner writes original test ART and uses the stock editor recipe to build,
verify and activate a private v1 store. Only the probe process gets its path in
`ARC_HD_STORE`. It draws a brown 32×24 scenery marker, switches to a 64×48
cyan/magenta diagonal pattern, then returns to Classic. A separate copy with a
corrupt PNG must present Classic with `HD_PACK`. Each run checks all six frames
via the real TIG window, flip and pre-present SDL software readback, not a mode bit.

Expect exit 0 and one stdout JSON object with `event=synthetic_store_pass`,
a version, `valid=["classic","detail","classic"]` and
`corrupt=["classic","pack-fallback","classic"]`. For nonzero exit inspect
stderr, including the failing probe condition. Append `--out NEW_DIRECTORY`
outside installations to retain the generated fixture (use a fresh directory
after a failed run); otherwise it is discarded. Do **not** activate this store
in the game. It matches only the generated source, not a map, and says nothing
about device performance, actual route coverage or visual acceptance.

### F1 / MRV-778: independently switched outdoor tint (Linux HD slice)

Use the regular HD slice, not a special PoC or route build. No game files or GPU
are needed for the synthetic test:

```sh
cmake -S source -B build/ambient -DARC_HD_SLICE=ON -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
cmake --build build/ambient --target arcanum-ce check-hd-group
python3 -B tests/hd_slice/ambient.py build/ambient/first_party/tig/check-hd-group
```

Exit 0 and `ambient_synthetic_pass` mean the temporary v1 store was exercised
through TIG, a window and software presentation. A test callback replaces the
game hook. The fixture checks masked animation and scenery, changing light,
ORIGINAL, white, early and late overrides, blend, damaged/stale/untrusted
palettes and recovery. With HD enabled, absent, off, off again and malformed
settings must match byte for byte; the on result differs only inside the two
sprites. A Classic round trip bypasses the setting without losing it.

Only `ARC_HD_AMBIENT=1` opts in at a full HD mode boundary. The existing active
store, static/actor switches, verified source and sequence pins still apply.
The outdoor callback stamps the effective palette at creation/refresh;
generation and all 256 entries are checked before pinning and drawing. Apply
Classic's integer `floor(channel * tint / 255)` to straight sRGB samples before
compositing. Never tint alpha, ORIGINAL or adjusted indexed foreground twice.
No inferred light, palette-override support, remaps or new pack fields.

#### Short Deck development check (not acceptance or a benchmark)

Use only the authorized isolated Deck SDK/test installation and separate fresh
offline layers. Record the exact unmerged PR head (`git rev-parse HEAD`), clean
checkout, binary SHA-256, display, zoom, renderer, lighting and save/pack
identities. Build via `tools/deck/bench-package.sh` in the prepared SDK; verify
the HD slice, executable and local corners pack before launch. Do not mix in
route4, use a stale pinned binary or install into the player's game.

Set `graphics.mode=hd` only in the layer's modern-ui/settings.ini, point
`ARC_HD_STORE` at the verified temporary active store and set
`ARC_HD_STATIC=1 ARC_HD_ACTOR=1 ARC_HD_AMBIENT_STATS=1`. Reproduce the same
lit outdoor view (save 317, object at 1:east, matching calibrated geometry)
with the setting absent, then `ARC_HD_AMBIENT=0`, then `=1`. Keep camera,
light, layers and cursor fixed, and record the inclusive serial range of the
actual scene, not menu/loading. Return off vs absent differing pixels only
for comparable captures, otherwise N/A. Keep all private data local.

Each successful TIG present emits one stderr JSON line with
`event=ambient_world`. In the fixed interval, sum attempts, rejections by
first failed check, sampled draws (replacement contributed nonzero alpha)
and tinted subset. Count presents by requested/hd/reason (HdPublication:
0 Classic, 1 HD, 2 incomplete, 3 rejected, 4 output, 5 texture, 6 reset,
7 held, 8 pack); take maximum peak_backing_bytes (process pool peak).
No receipts, gaps, ambiguous interval or `ambient_invalid` (failed flip or
8192-record cap) invalidate the check. Success needs actual tinted draws
and uninterrupted HD in the lit interval. An override can still reject the
entire frame after sampling: report this, never relax the guard. Do not
infer performance or visual acceptance. Ingest the sanitized report through
a research PR before any cleanup; verify isolation hashes afterwards.
